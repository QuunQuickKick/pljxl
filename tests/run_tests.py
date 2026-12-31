# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 QQK
"""End-to-end tests for pljxl.exe (run with the project venv).

    .venv\\Scripts\\python.exe tests\\run_tests.py
"""
from __future__ import annotations

import ctypes
import io
import os
import shutil
import struct
import subprocess
import sys
import zlib

from PIL import Image, ImageCms
import numpy as np
import tifffile
import imagecodecs

import make_testdata

XMP = make_testdata.synthetic_xmp()


def xmp_of_size(n):
    head = b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
    tail = b"</x:xmpmeta>"
    return head + b" " * (n - len(head) - len(tail)) + tail


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data")
WORK = os.path.join(ROOT, "tests", "work")
EXE = os.path.join(ROOT, "build", "pljxl", "pljxl.exe")
PROBE = os.path.join(ROOT, "build", "pljxl", "jxlprobe.exe")
INI = os.path.join(ROOT, "pljxl", "pljxl.ini")

passed = 0
failed = 0


def check(cond, msg):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", msg)


def run(args, exe=EXE, cwd=None):
    p = subprocess.run(
        [exe] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd or ROOT,
    )
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    return p.returncode, out, err


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def decode_jxl(path):
    return imagecodecs.jpegxl_decode(read_bytes(path))


def probe_meta(path):
    """Runs jxlprobe and returns basic info plus dumped ICC/EXIF/XMP."""
    icc_path = path + ".icc"
    exif_path = path + ".exif"
    xmp_path = path + ".xmp"
    for p in (icc_path, exif_path, xmp_path):
        if os.path.exists(p):
            os.remove(p)
    p = subprocess.run(
        [PROBE, path, "--icc", icc_path, "--exif", exif_path, "--xmp", xmp_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    meta = {}
    for line in p.stdout.decode("utf-8", "replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            meta[k] = v
    meta["icc"] = read_bytes(icc_path) if os.path.exists(icc_path) else b""
    meta["exif"] = read_bytes(exif_path) if os.path.exists(exif_path) else b""
    meta["xmp"] = read_bytes(xmp_path) if os.path.exists(xmp_path) else b""
    meta["rc"] = p.returncode
    return meta


def profile_desc(icc):
    if not icc:
        return ""
    try:
        return ImageCms.getProfileDescription(
            ImageCms.ImageCmsProfile(io.BytesIO(icc))
        ).strip()
    except Exception:
        return "?"


def tiff_icc(path):
    with tifffile.TiffFile(path) as t:
        for tag in t.pages[0].tags.values():
            if tag.name == "InterColorProfile":
                return tag.value
    return b""


def parse_exif_box(box):
    """Parses an Exif box payload (4-byte offset + TIFF) with Pillow."""
    ex = Image.Exif()
    ex.load(b"Exif\x00\x00" + box[4:])
    return ex


def check_tiff_metadata(ex, label):
    """Checks tags that the direct TIFF EXIF extraction must preserve."""
    check(ex.get(271) == "TestMake", f"{label}: Make missing")
    ifd = ex.get_ifd(0x8769)

    def tag(t, default=None):
        v = ex.get(t)
        return ifd.get(t, default) if v is None else v

    check(tag(18246) == 0, f"{label}: RatingPercent not preserved")
    check(tag(18249) == 4, f"{label}: Rating not preserved")
    check(tag(65000) == make_testdata.RICH_UNKNOWN_TAG,
          f"{label}: unknown IFD0 tag not preserved")
    check(ifd.get(42036) == "Test Lens 50mm f/1.8",
          f"{label}: LensModel not preserved")
    check(ifd.get(37510) == make_testdata.RICH_USER_COMMENT,
          f"{label}: UserComment not preserved")
    check(ifd.get(37500) == make_testdata.RICH_MAKER_NOTE,
          f"{label}: MakerNote not preserved byte-for-byte")
    gps = ex.get_ifd(0x8825)
    check(gps.get(18) == "WGS-84", f"{label}: GPSMapDatum not preserved")


def main():
    if os.path.isdir(WORK):
        shutil.rmtree(WORK)
    os.makedirs(WORK)
    outdir = os.path.join(WORK, "out")
    os.makedirs(outdir)

    # --- Version reporting -------------------------------------------------
    version_file = os.path.join(ROOT, "VERSION")
    check(os.path.exists(version_file), "VERSION file missing")
    expected_version = (
        read_bytes(version_file).decode("utf-8").strip()
        if os.path.exists(version_file) else ""
    )
    rc, out, err = run(["--version"])
    check(rc == 0 and out.startswith(f"pljxl {expected_version} "),
          f"--version should report pljxl {expected_version}: {out!r}")

    # --- Basic matrix of input formats ------------------------------------
    # file, dtype, channels, want_exif, desc_sub, rich_exif
    cases = [
        ("photo_srgb_16.tif", np.uint16, 3, True, "sRGB", True),
        ("photo_srgb_16_lzw.tif", np.uint16, 3, True, "sRGB", True),
        ("photo_srgb_16_deflate.tif", np.uint16, 3, True, "sRGB", True),
        ("photo_srgb_16_adobedeflate.tif", np.uint16, 3, True, "sRGB", True),
        ("photo_srgb_16_packbits.tif", np.uint16, 3, True, "sRGB", True),
        ("photo_srgb_8.tif", np.uint8, 3, True, "sRGB", True),
        ("photo_srgb_16.png", np.uint16, 3, True, "sRGB", True),
        ("photo_srgb_8.png", np.uint8, 3, True, "sRGB", True),
        ("photo_rgba_8.png", np.uint8, 3, False, "sRGB", False),
        ("photo_srgb.jpg", np.uint8, 3, True, "sRGB", True),
        ("photo_noicc_16.tif", np.uint16, 3, True, "sRGB", False),
        ("gray_16.tif", np.uint16, 1, True, "Gra", False),
        ("photo_widegamut_16.tif", np.uint16, 3, True, "", True),
        # Pixel-only input formats: no EXIF/XMP/ICC extraction.
        ("photo_srgb_8.bmp", np.uint8, 3, False, "sRGB", False),
        ("photo_srgb_8.gif", np.uint8, 3, False, "sRGB", False),
    ]
    for name, dtype, ch, want_exif, desc_sub, rich_exif in cases:
        src = os.path.join(DATA, name)
        stem = os.path.splitext(name)[0]
        rc, out, err = run(["-o", outdir, "--suffix", "_t", src])
        dst = os.path.join(outdir, stem + "_t.jxl")
        check(rc == 0, f"{name}: exit code {rc}, stderr={err!r}")
        if not os.path.exists(dst):
            check(False, f"{name}: output {dst} missing")
            continue
        pixel_only = name.endswith((".bmp", ".gif"))
        width, height = (300, 200) if pixel_only else (1800, 1200)
        # Default tuning should be reported in the header.
        if name == "photo_srgb_16.tif":
            for needle in ("distance 1.000", "effort 5", "progressive off",
                           "threads auto", "exif on", "icc on", "xmp on",
                           "jpeg_transcode auto"):
                check(needle in out, f"header lacks {needle!r}: {out.splitlines()[0]!r}")

        data = read_bytes(dst)
        exp_shape = (height, width) if ch == 1 else (height, width, 3)
        # Default lossy output is 8-bit even for 16-bit input (Windows 11
        # Photos/Explorer WIC decoder compatibility).
        exp_dtype = np.uint8
        arr = imagecodecs.jpegxl_decode(data)
        check(arr.shape == exp_shape and arr.dtype == exp_dtype,
              f"{name}: decoded {arr.shape} {arr.dtype} != {exp_shape} {exp_dtype}")
        info = imagecodecs.jpegxl_info(data)
        check(info["shape"] == exp_shape and info["dtype"] == exp_dtype,
              f"{name}: jxl info {info['shape']} {info['dtype']}")

        meta = probe_meta(dst)
        check(meta["rc"] == 0, f"{name}: jxlprobe failed")
        check(int(meta.get("xsize", 0)) == width and int(meta.get("ysize", 0)) == height,
              f"{name}: codestream size {meta.get('xsize')}x{meta.get('ysize')}")
        check(int(meta.get("bits_per_sample", 0)) == 8,
              f"{name}: bits_per_sample {meta.get('bits_per_sample')} (default lossy output should be 8-bit)")
        check(int(meta.get("num_color_channels", 0)) == ch,
              f"{name}: num_color_channels {meta.get('num_color_channels')}")
        check(int(meta.get("num_extra_channels", -1)) == 0,
              f"{name}: alpha/extra channel should be dropped")
        icc = meta["icc"]
        exif = meta["exif"]
        xmp = meta["xmp"]
        want_xmp = name != "photo_rgba_8.png" and not pixel_only
        check(xmp == (XMP if want_xmp else b""),
              f"{name}: XMP mismatch ({len(xmp)} bytes, expected "
              f"{len(XMP) if want_xmp else 0})")
        check(("XMP yes" if want_xmp else "XMP no") in out,
              f"{name}: progress XMP flag incorrect: {out!r}")

        if name == "photo_srgb.jpg":
            # JPEG input is losslessly transcoded by default.
            check(out.count("JPEG lossless transcode") == 1,
                  f"JPEG should use lossless transcode: {out!r}")
            check(int(meta["uses_original_profile"]) == 1,
                  "JPEG transcode should preserve the original profile mode")
            with Image.open(src) as sim:
                src_icc = sim.info.get("icc_profile") or b""
                src_exif = sim.info.get("exif") or b""
            check(icc == src_icc, f"JPEG transcode must keep ICC bytes ({len(icc)} vs {len(src_icc)})")
            check(exif == b"\x00\x00\x00\x00" + src_exif[6:],
                  "JPEG transcode must keep the EXIF box contents")
            rebuilt = imagecodecs.jpegxl_decode_jpeg(data)
            check(rebuilt == read_bytes(src),
                  "JPEG transcode must reconstruct the original JPEG bit-exactly")
            check(len(data) < os.path.getsize(src),
                  "JPEG transcode output should be smaller than the source JPEG")
        else:
            check(int(meta["uses_original_profile"]) == 0,
                  f"{name}: lossy pixel encode should use XYB (uses_original_profile=0)")

        desc = profile_desc(icc)
        if desc_sub:
            check(desc_sub in desc, f"{name}: ICC description {desc!r} lacks {desc_sub!r}")
        if name in ("photo_srgb_16.tif", "photo_srgb_8.tif", "photo_srgb_16.png",
                    "photo_srgb_8.png", "photo_noicc_16.tif"):
            check(icc[:4] == b"\x00\x00\x01\xf8" and desc == "sRGB",
                  f"{name}: expected libjxl sRGB profile, got {desc!r} ({len(icc)} bytes)")
        if name == "photo_widegamut_16.tif":
            src_icc = tiff_icc(src)
            check(len(icc) > 0 and desc != "sRGB" and icc != src_icc,
                  f"wide-gamut lossy: profile should be carried semantically (desc={desc!r})")
        if name == "gray_16.tif":
            # The source carries an RGB ICC profile, which libjxl cannot embed
            # in a 1-channel codestream; grayscale sRGB is used instead.
            src_icc = tiff_icc(src)
            check(icc != src_icc, "RGB ICC must not be embedded in a grayscale JXL")
            check("Gra" in desc, f"gray output should use a grayscale profile: {desc!r}")

        check(bool(exif) == want_exif,
              f"{name}: EXIF presence {bool(exif)} != {want_exif}")
        if rich_exif:
            check(exif[:4] == b"\x00\x00\x00\x00" and exif[4:6] in (b"II", b"MM"),
                  f"{name}: EXIF box layout (4-byte offset + TIFF): {exif[:8].hex()}")
            ex = parse_exif_box(exif)
            dto = ex.get_ifd(0x8769).get(36867)
            check(dto == "2026:12:22 10:00:00", f"{name}: DateTimeOriginal {dto!r}")
            gps = ex.get_ifd(0x8825)
            check(gps.get(1) == "N" and gps.get(3) == "E",
                  f"{name}: GPS tags missing: {dict(gps)!r}")
            if name in ("photo_srgb_16.tif", "photo_srgb_8.tif"):
                check(ex.get(271) == "TestMake" and ex.get(272) == "TestModel",
                      f"{name}: Make/Model missing: {ex.get(271)!r} {ex.get(272)!r}")
                check(ex.get(315) == "Test Photographer",
                      f"{name}: Artist missing: {ex.get(315)!r}")
                check_tiff_metadata(ex, name)
        print(f"ok  {name:32s} -> {os.path.getsize(dst):>9,d} bytes")

    # --- Lossless encoding -------------------------------------------------
    ll = os.path.join(WORK, "lossless")
    os.makedirs(ll)
    src16 = os.path.join(DATA, "photo_srgb_16.tif")
    with tifffile.TiffFile(src16) as t:
        ideal16 = t.pages[0].asarray()
    with tifffile.TiffFile(os.path.join(DATA, "photo_srgb_8.tif")) as t:
        ideal8 = t.pages[0].asarray()

    rc, out, err = run(["-o", ll, "--suffix", "_ll", "--lossless", src16])
    p_ll = os.path.join(ll, "photo_srgb_16_ll.jxl")
    check(rc == 0 and os.path.exists(p_ll), f"lossless 16-bit: rc={rc} {err}")
    a_ll = decode_jxl(p_ll)
    check(a_ll.dtype == np.uint16 and np.array_equal(a_ll, ideal16),
          "lossless 16-bit must be bit-exact")
    m_ll = probe_meta(p_ll)
    check(int(m_ll["uses_original_profile"]) == 1, "lossless uses_original_profile must be 1")
    check(m_ll["icc"] == tiff_icc(src16), "lossless must keep ICC byte-for-byte")
    check(len(m_ll["exif"]) > 0, "lossless must keep EXIF")
    check(m_ll["xmp"] == XMP, "lossless must keep XMP")
    check("| lossless |" in out, f"lossless should be reported in log: {out!r}")
    check(os.path.getsize(p_ll) < os.path.getsize(src16),
          "lossless JXL should be smaller than the TIFF")

    for label, args in (("q100", ["-q", "100"]), ("d0", ["-d", "0"])):
        rc, out, err = run(["-o", ll, "--suffix", "_" + label] + args + [src16])
        p = os.path.join(ll, "photo_srgb_16_" + label + ".jxl")
        check(rc == 0 and os.path.exists(p), f"lossless via {label}: rc={rc} {err}")
        if os.path.exists(p):
            check(np.array_equal(decode_jxl(p), ideal16), f"{label} must be lossless")
        check("lossless" in out, f"{label} should be reported as lossless: {out!r}")

    # 8-bit lossless
    rc, out, err = run(["-o", ll, "--suffix", "_ll8", "--lossless",
                        os.path.join(DATA, "photo_srgb_8.tif")])
    p = os.path.join(ll, "photo_srgb_8_ll8.jxl")
    check(rc == 0 and os.path.exists(p) and np.array_equal(decode_jxl(p), ideal8),
          f"lossless 8-bit: rc={rc} {err}")

    # Lossless ignores lossy_bits and keeps 16-bit output / bit-exact pixels.
    rc, out, err = run(["-o", ll, "--suffix", "_lb8", "--lossless",
                        "--lossy-bits", "8", src16])
    p = os.path.join(ll, "photo_srgb_16_lb8.jxl")
    check(rc == 0 and os.path.exists(p), f"lossless + --lossy-bits 8: rc={rc} {err}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(int(m["bits_per_sample"]) == 16,
              f"lossless must ignore lossy_bits=8 (bits={m['bits_per_sample']})")
        check(np.array_equal(decode_jxl(p), ideal16),
              "lossless + --lossy-bits 8 must stay bit-exact")
    check("lossy_bits 8" in out, f"header should show lossy_bits 8: {out!r}")
    check("16-bit lossless JXL" in out,
          f"lossless 16-bit should emit the Windows WIC note: {out!r}")

    # Wide-gamut ICC in lossless mode is kept byte-for-byte.
    wide = os.path.join(DATA, "photo_widegamut_16.tif")
    rc, out, err = run(["-o", ll, "--suffix", "_wll", "--lossless", wide])
    p = os.path.join(ll, "photo_widegamut_16_wll.jxl")
    check(rc == 0 and os.path.exists(p), f"wide-gamut lossless: rc={rc} {err}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(m["icc"] == tiff_icc(wide), "wide-gamut lossless ICC must be byte-exact")
        check(int(m["uses_original_profile"]) == 1, "wide-gamut lossless uses_original_profile")

    # Progressive lossless stays bit-exact (modular responsive mode).
    rc, out, err = run(["-o", ll, "--suffix", "_llp", "--lossless", "-p", src16])
    p = os.path.join(ll, "photo_srgb_16_llp.jxl")
    check(rc == 0 and os.path.exists(p), f"progressive lossless: rc={rc} {err}")
    if os.path.exists(p):
        check(np.array_equal(decode_jxl(p), ideal16), "progressive lossless must be bit-exact")
    check("progressive on" in out and "| progressive" in out,
          f"progressive lossless options should be reported: {out!r}")

    # 16-bit gradient lossless
    prec = os.path.join(WORK, "precision")
    os.makedirs(prec)
    h, w = 800, 1200
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    r = (xx / (w - 1) * 65535).round().astype(np.uint16)
    g = (yy / (h - 1) * 65535).round().astype(np.uint16)
    b = ((xx + yy) / (w + h - 2) * 65535).round().astype(np.uint16)
    rgb16 = np.dstack([r, g, b])
    rgb8 = (rgb16 >> 8).astype(np.uint8)
    tifffile.imwrite(os.path.join(prec, "grad16.tif"), rgb16, photometric="rgb")
    tifffile.imwrite(os.path.join(prec, "grad8.tif"), rgb8, photometric="rgb")
    rc, _, err = run(["-o", prec, "--suffix", "_ll", "--lossless",
                      os.path.join(prec, "grad16.tif")])
    p = os.path.join(prec, "grad16_ll.jxl")
    check(rc == 0 and os.path.exists(p) and np.array_equal(decode_jxl(p), rgb16),
          f"16-bit gradient lossless must be bit-exact: rc={rc} {err}")

    # --- PhotoLab-style intermediate handling -----------------------------
    naming = os.path.join(WORK, "naming")
    os.makedirs(naming)
    temp_in = os.path.join(naming, "IMG_0001_openWith.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), temp_in)
    rc, out, err = run([temp_in])
    check(rc == 0, f"openWith: exit {rc} {err}")
    check(os.path.exists(os.path.join(naming, "IMG_0001_jxl.jxl")), "openWith: output name")
    check(not os.path.exists(temp_in), "openWith: temp file should be deleted")
    check("temp removed" in out, "openWith: progress should mention temp removed")

    temp_in = os.path.join(naming, "IMG_0002_openWith.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), temp_in)
    rc, out, err = run(["--keep-temp", "--suffix", "", temp_in])
    check(rc == 0 and os.path.exists(temp_in), "keep-temp should keep input")
    check(os.path.exists(os.path.join(naming, "IMG_0002.jxl")), "empty suffix name")

    # Camera-style name: IMG_0003.ARW_openWith.tif -> IMG_0003_jxl.jxl
    temp_in = os.path.join(naming, "IMG_0003.ARW_openWith.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), temp_in)
    rc, out, err = run(["--keep-temp", temp_in])
    check(rc == 0 and os.path.exists(os.path.join(naming, "IMG_0003_jxl.jxl")),
          "RAW-style openWith name handling")

    # Never overwrite the input itself when suffix is empty. The candidate
    # name only collides when the input already carries the .jxl extension
    # (detection is by magic bytes, so TIFF content with a .jxl name works).
    copy_jxl = os.path.join(naming, "photo.jxl")
    shutil.copyfile(os.path.join(DATA, "photo_srgb_16.tif"), copy_jxl)
    before = read_bytes(copy_jxl)
    rc, out, err = run(["--suffix", "", copy_jxl])
    check(rc == 0, f"self-overwrite guard: exit {rc} {err}")
    check(read_bytes(copy_jxl) == before, "input must not be modified")
    check(os.path.exists(os.path.join(naming, "photo_jxl.jxl")),
          "self-overwrite fallback name")

    # Same check through a differently-spelled output directory: "-o ." with a
    # relative input must not overwrite "photo.jxl" with itself.
    alias = os.path.join(WORK, "alias")
    os.makedirs(alias)
    alias_in = os.path.join(alias, "photo.jxl")
    shutil.copyfile(os.path.join(DATA, "photo_srgb_16.tif"), alias_in)
    before = read_bytes(alias_in)
    rc, out, err = run(["-o", ".", "--suffix", "", "photo.jxl"], cwd=alias)
    check(rc == 0, f"alias self-overwrite guard: exit {rc} {err}")
    check(read_bytes(alias_in) == before, "alias: input must not be modified")
    check(os.path.exists(os.path.join(alias, "photo_jxl.jxl")),
          "alias: fallback output name missing")

    # PhotoLab 9 style: NZ6_0001_DxO.tif -> NZ6_0001_jxl.jxl, temp removed.
    temp_in = os.path.join(naming, "NZ6_0001_DxO.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), temp_in)
    rc, out, err = run([temp_in])
    check(rc == 0, f"DxO: exit {rc} {err}")
    check(os.path.exists(os.path.join(naming, "NZ6_0001_jxl.jxl")), "DxO: output name")
    check(not os.path.exists(temp_in), "DxO: temp file should be deleted")
    check("temp removed" in out, "DxO: progress should mention temp removed")

    # PhotoLab may keep the original extension: NZ6_0002.ARW_DxO.tif.
    temp_in = os.path.join(naming, "NZ6_0002.ARW_DxO.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), temp_in)
    rc, out, err = run([temp_in])
    check(rc == 0 and os.path.exists(os.path.join(naming, "NZ6_0002_jxl.jxl")),
          "DxO with original extension: output name")
    check(not os.path.exists(temp_in), "DxO with original extension: temp deleted")

    temp_in = os.path.join(naming, "NZ6_0003_DxO.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), temp_in)
    rc, out, err = run(["--keep-temp", "--suffix", "", temp_in])
    check(rc == 0 and os.path.exists(temp_in), "DxO keep-temp should keep input")
    check(os.path.exists(os.path.join(naming, "NZ6_0003.jxl")), "DxO empty suffix name")

    # --- Overwrite / no-overwrite -----------------------------------------
    src = os.path.join(DATA, "photo_srgb_8.tif")
    ow = os.path.join(WORK, "overwrite")
    os.makedirs(ow)
    rc, _, err = run(["-o", ow, "--no-overwrite", src])
    rc2, _, err2 = run(["-o", ow, "--no-overwrite", src])
    check(rc == 0 and rc2 == 0, f"no-overwrite exits {rc},{rc2} {err} {err2}")
    names = sorted(os.listdir(ow))
    check(names == ["photo_srgb_8_jxl-1.jxl", "photo_srgb_8_jxl.jxl"],
          f"no-overwrite names {names}")
    rc, _, err = run(["-o", ow, "--overwrite", src])
    check(rc == 0 and sorted(os.listdir(ow)) == names,
          "overwrite keeps single set of names")

    # Existing output held open by another process (no delete sharing):
    # overwrite retries briefly, then saves under the next -1, -2 ... name.
    lock_dir = os.path.join(WORK, "locked")
    os.makedirs(lock_dir)
    rc, _, err = run(["-o", lock_dir, "--suffix", "_lk", src])
    check(rc == 0, f"locked setup: rc={rc} {err}")
    locked_out = os.path.join(lock_dir, "photo_srgb_8_lk.jxl")
    check(os.path.exists(locked_out), "locked setup output missing")
    if os.path.exists(locked_out):
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.CreateFileW.argtypes = [
            ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        lock = k32.CreateFileW(locked_out, 0x80000000, 0x1, None, 3, 0, None)
        check(lock not in (None, 0, 0xFFFFFFFFFFFFFFFF), "cannot open lock handle")
        try:
            rc, out, err = run(["-o", lock_dir, "--suffix", "_lk", src])
            check(rc == 0, f"locked overwrite fallback: rc={rc} err={err!r}")
            alt = os.path.join(lock_dir, "photo_srgb_8_lk-1.jxl")
            check(os.path.exists(alt),
                  f"locked overwrite should write -1 name: {os.listdir(lock_dir)}")
            check("could not be replaced" in out,
                  f"locked overwrite note missing: {out!r}")
            check(os.path.exists(locked_out) and
                  os.path.getsize(locked_out) > 0,
                  "locked existing output must be left untouched")
            check("->_lk-1.jxl" in out or "_lk-1.jxl" in out,
                  f"progress should show the fallback name: {out!r}")
            # A second run while the original is still locked must not
            # overwrite -1; it moves on to -2.
            rc, out2, err2 = run(["-o", lock_dir, "--suffix", "_lk", src])
            check(rc == 0, f"second locked fallback: rc={rc} err={err2!r}")
            alt2 = os.path.join(lock_dir, "photo_srgb_8_lk-2.jxl")
            check(os.path.exists(alt2) and os.path.exists(alt),
                  f"second locked fallback should write -2: {os.listdir(lock_dir)}")
            check("->_lk-2.jxl" in out2 or "_lk-2.jxl" in out2,
                  f"second note should show -2: {out2!r}")
        finally:
            k32.CloseHandle(lock)

    # A read-only existing output also falls back to a unique name and is
    # left untouched.
    ro_dir = os.path.join(WORK, "readonly")
    os.makedirs(ro_dir)
    rc, _, err = run(["-o", ro_dir, "--suffix", "_ro", src])
    check(rc == 0, f"readonly setup: rc={rc} {err}")
    ro_base = os.path.join(ro_dir, "photo_srgb_8_ro.jxl")
    check(os.path.exists(ro_base), "readonly setup output missing")
    if os.path.exists(ro_base):
        before = read_bytes(ro_base)
        os.chmod(ro_base, 0o444)
        try:
            rc, out, err = run(["-o", ro_dir, "--suffix", "_ro", src])
            check(rc == 0, f"readonly overwrite fallback: rc={rc} err={err!r}")
            check(os.path.exists(os.path.join(ro_dir, "photo_srgb_8_ro-1.jxl")),
                  f"readonly fallback should write -1: {os.listdir(ro_dir)}")
            check(read_bytes(ro_base) == before,
                  "readonly existing output must be left untouched")
            check("could not be replaced" in out,
                  f"readonly note missing: {out!r}")
        finally:
            os.chmod(ro_base, 0o666)

    # --- Options ------------------------------------------------------------
    opt = os.path.join(WORK, "opt")
    os.makedirs(opt)
    rc, out, err = run(["-o", opt, "--suffix", "", "-q", "85",
                        "--no-exif", "--no-icc", "--no-xmp", src])
    check(rc == 0, f"options: exit {rc} {err}")
    p_opt = os.path.join(opt, "photo_srgb_8.jxl")
    check(os.path.exists(p_opt), "options: output missing")
    if os.path.exists(p_opt):
        m = probe_meta(p_opt)
        check(m["exif"] == b"", "--no-exif should drop EXIF")
        check(m["xmp"] == b"", "--no-xmp should drop XMP")
        check(m["icc"] != tiff_icc(src) and profile_desc(m["icc"]) == "sRGB",
              "--no-icc should not embed the source ICC (sRGB default instead)")
        check(imagecodecs.jpegxl_decode(read_bytes(p_opt)).shape == (1200, 1800, 3),
              "options: decoded shape")
        check("EXIF no" in out and "XMP no" in out and "ICC no" in out,
              f"progress should report metadata skipped: {out!r}")
    check("quality 85" in out, f"quality 85 should be reported: {out!r}")

    # --lossy-bits: default is 8-bit output even for 16-bit input, which the
    # Windows 11 Photos/Explorer WIC decoder requires; 10/12/16 opt into that
    # bit depth for 16-bit input (lossy output).
    rc, out, err = run(["-o", opt, "--suffix", "_lbdef", src16])
    p_lbdef = os.path.join(opt, "photo_srgb_16_lbdef.jxl")
    check(rc == 0 and os.path.exists(p_lbdef),
          f"default lossy 16-bit input: rc={rc} {err}")
    if os.path.exists(p_lbdef):
        m = probe_meta(p_lbdef)
        check(int(m["bits_per_sample"]) == 8,
              f"default lossy 16-bit input should produce 8-bit JXL: {m['bits_per_sample']}")
        a = decode_jxl(p_lbdef)
        check(a.dtype == np.uint8 and a.shape == (1200, 1800, 3),
              f"default lossy 16-bit input should decode as 8-bit RGB: {a.dtype} {a.shape}")
    check("lossy_bits 8" in out, f"header should report lossy_bits 8: {out!r}")
    check("lossy JXL may be displayed" not in out,
          f"8-bit lossy output should not emit the above-8-bit note: {out!r}")

    for bits in (10, 12, 16):
        suffix = f"_lb{bits}"
        rc, out, err = run(["-o", opt, "--suffix", suffix,
                            "--lossy-bits", str(bits), src16])
        p_lb = os.path.join(opt, f"photo_srgb_16{suffix}.jxl")
        check(rc == 0 and os.path.exists(p_lb),
              f"--lossy-bits {bits}: rc={rc} {err}")
        if os.path.exists(p_lb):
            m = probe_meta(p_lb)
            check(int(m["bits_per_sample"]) == bits,
                  f"--lossy-bits {bits} should produce {bits}-bit JXL: {m['bits_per_sample']}")
            a = decode_jxl(p_lb)
            check(a.dtype == np.uint16 and a.shape == (1200, 1800, 3),
                  f"--lossy-bits {bits} should decode as 16-bit RGB: {a.dtype} {a.shape}")
            check(not np.array_equal(a, ideal16),
                  f"--lossy-bits {bits} output is lossy, not bit-exact")
        check(f"lossy_bits {bits}" in out,
              f"header should report lossy_bits {bits}: {out!r}")
        check(f"{bits}-bit lossy JXL" in out,
              f"--lossy-bits {bits} should emit the Windows WIC note: {out!r}")

        # 8-bit input stays 8-bit even when a higher lossy_bits is requested.
        suffix8 = f"_lb{bits}_8"
        rc, out, err = run(["-o", opt, "--suffix", suffix8,
                            "--lossy-bits", str(bits), src])
        p_lb_8 = os.path.join(opt, f"photo_srgb_8{suffix8}.jxl")
        check(rc == 0 and os.path.exists(p_lb_8),
              f"--lossy-bits {bits} with 8-bit input: rc={rc} {err}")
        if os.path.exists(p_lb_8):
            m = probe_meta(p_lb_8)
            check(int(m["bits_per_sample"]) == 8,
                  f"8-bit input must stay 8-bit with --lossy-bits {bits}: {m['bits_per_sample']}")
            check(decode_jxl(p_lb_8).dtype == np.uint8,
                  f"8-bit input should decode as 8-bit with --lossy-bits {bits}")
        check("lossy JXL may be displayed" not in out,
              f"8-bit input with --lossy-bits {bits} should not emit the note: {out!r}")

    for bad in ("7", "9", "14", "18", "abc"):
        rc, out, err = run(["--lossy-bits", bad, src])
        check(rc == 2 and "invalid lossy-bits" in err,
              f"invalid --lossy-bits {bad}: rc={rc} err={err!r}")

    # --no-xmp alone keeps ICC and EXIF.
    rc, out, err = run(["-o", opt, "--suffix", "_nx", "--no-xmp", src])
    p_nx = os.path.join(opt, "photo_srgb_8_nx.jxl")
    check(rc == 0 and os.path.exists(p_nx), f"--no-xmp alone: rc={rc} {err}")
    if os.path.exists(p_nx):
        m = probe_meta(p_nx)
        check(m["xmp"] == b"" and len(m["exif"]) > 0 and len(m["icc"]) > 0,
              "--no-xmp should drop only XMP")
        check("XMP no" in out, f"--no-xmp should be reflected in log: {out!r}")

    # Distance controls size: lower distance -> larger file.
    rc1, _, err1 = run(["-o", opt, "--suffix", "_d05", "-d", "0.5", src])
    rc2, _, err2 = run(["-o", opt, "--suffix", "_d30", "-d", "3.0", src])
    check(rc1 == 0 and rc2 == 0, f"distance runs failed {rc1} {rc2} {err1} {err2}")
    s05 = os.path.getsize(os.path.join(opt, "photo_srgb_8_d05.jxl"))
    s30 = os.path.getsize(os.path.join(opt, "photo_srgb_8_d30.jxl"))
    check(s05 > s30, f"distance 0.5 should be larger than 3.0 ({s05} vs {s30})")

    # Effort: valid values produce decodable files; invalid values are rejected.
    rc1, out1, err1 = run(["-o", opt, "--suffix", "_e1", "-e", "1", src])
    rc2, out2, err2 = run(["-o", opt, "--suffix", "_e10", "-e", "10", src])
    check(rc1 == 0 and rc2 == 0, f"effort runs failed {rc1} {rc2} {err1} {err2}")
    check("effort 1" in out1 and "effort 10" in out2, "effort should be reported")
    for bad in ("0", "11", "x"):
        rc, out, err = run(["-e", bad, src])
        check(rc == 2 and "invalid effort" in err, f"invalid effort {bad}: rc={rc} err={err!r}")

    # Threads: 1, explicit N, auto, invalid.
    rc1, out1, err1 = run(["-o", opt, "--suffix", "_t1", "-j", "1", src])
    rc2, out2, err2 = run(["-o", opt, "--suffix", "_t2", "--threads", "2", src])
    check(rc1 == 0 and rc2 == 0, f"threads runs failed {rc1} {rc2} {err1} {err2}")
    check("threads 1" in out1 and "threads 2" in out2, "threads should be reported")
    if os.path.exists(os.path.join(opt, "photo_srgb_8_t1.jxl")):
        check(imagecodecs.jpegxl_decode(read_bytes(os.path.join(opt, "photo_srgb_8_t1.jxl"))).shape
              == (1200, 1800, 3), "threads=1 output should decode")
    for bad in ("-1", "257", "abc"):
        rc, out, err = run(["-j", bad, src])
        check(rc == 2 and "invalid threads" in err, f"invalid threads {bad}: rc={rc} err={err!r}")

    # Progressive (lossy) and --no-progressive.
    rc, out, err = run(["-o", opt, "--suffix", "_p", "-p", src])
    check(rc == 0 and "progressive on" in out and "| progressive" in out,
          f"progressive lossy: rc={rc} out={out!r} err={err!r}")
    if os.path.exists(os.path.join(opt, "photo_srgb_8_p.jxl")):
        check(imagecodecs.jpegxl_decode(read_bytes(os.path.join(opt, "photo_srgb_8_p.jxl"))).shape
              == (1200, 1800, 3), "progressive lossy output should decode")
    rc, out, err = run(["-o", opt, "--suffix", "_np", "-p", "--no-progressive", src])
    check(rc == 0 and "progressive off" in out, f"--no-progressive: rc={rc} out={out!r}")

    # CLI precedence: last of -d/-q/--lossless wins; -q overrides / -d overrides.
    rc, out, err = run(["-o", opt, "--suffix", "_m1", "-q", "80", "-d", "3.0", src16])
    check(rc == 0 and "distance 3.000" in out, f"-q then -d should use distance: {out!r}")
    rc, out, err = run(["-o", opt, "--suffix", "_m2", "-d", "3.0", "-q", "95", src16])
    check(rc == 0 and "quality 95" in out, f"-d then -q should use quality: {out!r}")
    rc, out, err = run(["-o", opt, "--suffix", "_m3", "--lossless", "-d", "3.0", src16])
    p = os.path.join(opt, "photo_srgb_16_m3.jxl")
    check(rc == 0 and "distance 3.000" in out, f"--lossless then -d should be lossy: {out!r}")
    if os.path.exists(p):
        check(not np.array_equal(decode_jxl(p), ideal16),
              "--lossless then -d should not be bit-exact")
    rc, out, err = run(["-o", opt, "--suffix", "_m4", "-d", "3.0", "--lossless", src16])
    p = os.path.join(opt, "photo_srgb_16_m4.jxl")
    check(rc == 0 and "| lossless |" in out, f"-d then --lossless should be lossless: {out!r}")
    if os.path.exists(p):
        check(np.array_equal(decode_jxl(p), ideal16),
              "-d then --lossless should be bit-exact")

    # Invalid numeric options.
    for flag, bad, needle in (("-q", "101", "invalid quality"),
                              ("-d", "26", "invalid distance"),
                              ("-q", "0", "invalid quality"),
                              ("-d", "-1", "invalid distance")):
        rc, out, err = run([flag, bad, src])
        check(rc == 2 and needle in err, f"{flag} {bad}: rc={rc} err={err!r}")

    # --- JPEG input handling ------------------------------------------------
    jt = os.path.join(WORK, "jpeg")
    os.makedirs(jt)
    jsrc = os.path.join(DATA, "photo_srgb.jpg")
    jsrc_bytes = read_bytes(jsrc)
    with Image.open(jsrc) as jm:
        jsrc_icc = jm.info.get("icc_profile") or b""

    # explicit off: pixel re-encoding, no JPEG reconstruction data
    rc, out, err = run(["-o", jt, "--suffix", "_off", "--jpeg-transcode", "off", jsrc])
    p_off = os.path.join(jt, "photo_srgb_off.jxl")
    check(rc == 0 and os.path.exists(p_off), f"jpeg-transcode off: rc={rc} {err}")
    check("JPEG lossless transcode" not in out and "distance 1.000" in out,
          f"jpeg-transcode off should use pixel encoding: {out!r}")
    if os.path.exists(p_off):
        d_off = read_bytes(p_off)
        m_off = probe_meta(p_off)
        check(int(m_off["uses_original_profile"]) == 0, "pixel encode from JPEG should be XYB")
        check(imagecodecs.jpegxl_decode(d_off).shape == (1200, 1800, 3),
              "jpeg-transcode off should decode")
        try:
            imagecodecs.jpegxl_decode_jpeg(d_off)
            check(False, "jxlprobe: JPEG off output must not contain reconstruction data")
        except Exception:
            check(True, "")

    # explicit on: lossless transcode
    rc, out, err = run(["-o", jt, "--suffix", "_on", "--jpeg-transcode", "on", jsrc])
    p_on = os.path.join(jt, "photo_srgb_on.jxl")
    check(rc == 0 and os.path.exists(p_on), f"jpeg-transcode on: rc={rc} {err}")
    if os.path.exists(p_on):
        check(imagecodecs.jpegxl_decode_jpeg(read_bytes(p_on)) == jsrc_bytes,
              "jpeg-transcode on must reconstruct the source JPEG")
        m_on = probe_meta(p_on)
        check(m_on["icc"] == jsrc_icc, "jpeg-transcode on keeps original ICC")

    # auto + --no-exif: metadata stripping cannot be combined with lossless
    # JPEG reconstruction, so auto falls back to pixel encoding.
    rc, out, err = run(["-o", jt, "--suffix", "_noexif", "--jpeg-transcode", "auto",
                        "--no-exif", jsrc])
    p_ne = os.path.join(jt, "photo_srgb_noexif.jxl")
    check(rc == 0 and os.path.exists(p_ne), f"auto + --no-exif: rc={rc} {err}")
    if os.path.exists(p_ne):
        m = probe_meta(p_ne)
        check(m["exif"] == b"", "auto + --no-exif should drop EXIF")
        check(m["xmp"] == XMP and len(m["icc"]) > 0,
              "auto + --no-exif should keep XMP and ICC")
        check(imagecodecs.jpegxl_decode(read_bytes(p_ne)).shape == (1200, 1800, 3),
              "auto + --no-exif output should decode")

    # auto + --no-icc: pixel fallback, source ICC not embedded
    rc, out, err = run(["-o", jt, "--suffix", "_noicc", "--jpeg-transcode", "auto",
                        "--no-icc", jsrc])
    p_ni = os.path.join(jt, "photo_srgb_noicc.jxl")
    check(rc == 0 and os.path.exists(p_ni), f"auto + --no-icc: rc={rc} {err}")
    if os.path.exists(p_ni):
        m = probe_meta(p_ni)
        check(m["icc"] != jsrc_icc and profile_desc(m["icc"]) == "sRGB",
              "auto + --no-icc should not embed the source ICC")
        check(m["xmp"] == XMP and len(m["exif"]) > 0,
              "auto + --no-icc should keep EXIF and XMP")

    # auto + --no-xmp: pixel fallback; XMP dropped, EXIF/ICC kept
    rc, out, err = run(["-o", jt, "--suffix", "_noxmp", "--jpeg-transcode", "auto",
                        "--no-xmp", jsrc])
    p_nxmp = os.path.join(jt, "photo_srgb_noxmp.jxl")
    check(rc == 0 and os.path.exists(p_nxmp), f"auto + --no-xmp: rc={rc} {err}")
    check("JPEG lossless transcode" not in out and "XMP no" in out,
          f"auto + --no-xmp should use pixel re-encoding: {out!r}")
    if os.path.exists(p_nxmp):
        m = probe_meta(p_nxmp)
        check(m["xmp"] == b"" and len(m["exif"]) > 0 and len(m["icc"]) > 0,
              "auto + --no-xmp should drop only XMP")
        check(imagecodecs.jpegxl_decode(read_bytes(p_nxmp)).shape == (1200, 1800, 3),
              "auto + --no-xmp output should decode")

    # on + --no-exif / --no-icc / --no-xmp: strict transcoding reports an error
    for extra in ("--no-exif", "--no-icc", "--no-xmp"):
        rc, out, err = run(["-o", jt, "--jpeg-transcode", "on", extra, jsrc])
        check(rc == 1 and
              "requires keep_exif=true, keep_icc=true and keep_xmp=true" in err,
              f"on + {extra}: rc={rc} err={err!r}")

    # damaged JPEG with strict transcode fails with a clear message
    bad_jpg = os.path.join(jt, "broken.jpg")
    with open(bad_jpg, "wb") as f:
        f.write(jsrc_bytes[:300])
    rc, out, err = run(["-o", jt, "--jpeg-transcode", "on", bad_jpg])
    check(rc == 1 and "JPEG lossless transcoding failed" in err,
          f"broken JPEG (on): rc={rc} err={err!r}")

    rc, out, err = run(["--jpeg-transcode", "maybe", jsrc])
    check(rc == 2 and "invalid jpeg-transcode" in err,
          f"invalid jpeg-transcode: rc={rc} err={err!r}")

    # CMYK JPEG cannot be losslessly transcoded (no JPEG reconstruction data),
    # so auto falls back to WIC pixel encoding while on reports an error.
    cmyk_dir = os.path.join(WORK, "cmyk")
    os.makedirs(cmyk_dir)
    cmyk_jpg = os.path.join(cmyk_dir, "cmyk.jpg")
    cmyk_rgb = np.zeros((64, 96, 3), np.uint8)
    cmyk_rgb[..., 0] = np.linspace(0, 255, 96, dtype=np.uint8)[None, :]
    cmyk_rgb[..., 1] = 128
    Image.fromarray(cmyk_rgb, "RGB").convert("CMYK").save(cmyk_jpg, quality=90)
    rc, out, err = run(["-o", cmyk_dir, "--suffix", "_auto", cmyk_jpg])
    p_cmyk = os.path.join(cmyk_dir, "cmyk_auto.jxl")
    check(rc == 0 and os.path.exists(p_cmyk), f"CMYK auto fallback: rc={rc} err={err!r}")
    check("re-encoding pixels" in out, f"auto fallback note expected: {out!r}")
    if os.path.exists(p_cmyk):
        a = imagecodecs.jpegxl_decode(read_bytes(p_cmyk))
        check(a.shape == (64, 96, 3) and a.dtype == np.uint8,
              f"CMYK auto fallback should decode as RGB: {a.shape} {a.dtype}")
        check(probe_meta(p_cmyk)["exif"] == b"",
              "CMYK JPEG without EXIF should have no EXIF box")
    rc, out, err = run(["-o", cmyk_dir, "--suffix", "_on", "--jpeg-transcode", "on", cmyk_jpg])
    check(rc == 1 and "JPEG lossless transcoding failed" in err and
          not os.path.exists(os.path.join(cmyk_dir, "cmyk_on.jxl")),
          f"CMYK on should fail cleanly: rc={rc} err={err!r}")

    # --- Config file next to the exe ---------------------------------------
    exetest = os.path.join(WORK, "exetest")
    os.makedirs(exetest)
    shutil.copyfile(EXE, os.path.join(exetest, "pljxl.exe"))
    with open(os.path.join(exetest, "pljxl.ini"), "w", encoding="utf-8") as f:
        f.write(
            "quality=80\neffort=3\nprogressive=true\nthreads=1\nlossy_bits=16\n"
            "suffix=_cfg\n"
            "outdir=cfgout\noverwrite=true\ndelete_temp=false\nkeep_exif=false\n"
            "keep_xmp=false\nlog=false\nprogress=false\n"
        )
    cfg_in = os.path.join(exetest, "IMG_0010_DxO.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), cfg_in)
    exe_cfg = os.path.join(exetest, "pljxl.exe")
    rc, out, err = run([cfg_in], exe=exe_cfg)
    cfg_out = os.path.join(exetest, "cfgout", "IMG_0010_cfg.jxl")
    check(rc == 0, f"ini run exit {rc} {err}")
    check(os.path.exists(cfg_out), "ini outdir/suffix not applied")
    check(os.path.exists(cfg_in), "ini delete_temp=false not applied")
    for needle in ("quality 80", "effort 3", "progressive on", "threads 1",
                   "lossy_bits 16", "exif off", "icc on", "xmp off"):
        check(needle in out, f"ini setting not reflected ({needle}): {out!r}")
    if os.path.exists(cfg_out):
        m_cfg = probe_meta(cfg_out)
        check(m_cfg["exif"] == b"", "ini keep_exif=false not applied")
        check(m_cfg["xmp"] == b"", "ini keep_xmp=false not applied")
        check(len(m_cfg["icc"]) > 0, "ini keep_icc default (on) should keep ICC")
        check(int(m_cfg["bits_per_sample"]) == 16,
              f"ini lossy_bits=16 not applied: {m_cfg['bits_per_sample']}")
    # CLI overrides ini
    rc, out, err = run(["--no-progressive", "-e", "5", "-d", "1.0",
                        "--lossy-bits", "8", "--keep-temp", cfg_in],
                       exe=exe_cfg)
    check(rc == 0, f"ini+cli exit {rc} {err}")
    for needle in ("distance 1.000", "effort 5", "progressive off", "lossy_bits 8"):
        check(needle in out, f"CLI override not applied ({needle}): {out!r}")
    if os.path.exists(cfg_out):
        check(int(probe_meta(cfg_out)["bits_per_sample"]) == 8,
              "CLI --lossy-bits 8 should override ini lossy_bits=16")
    check(os.path.exists(cfg_in), "--keep-temp should keep input")

    # Shipped default ini parses without warnings.
    shipped = os.path.join(WORK, "shipped")
    os.makedirs(shipped)
    rc, out, err = run(["--quiet", "--keep-temp", "-o", shipped, "--suffix", "_ini",
                        "--config", INI, os.path.join(DATA, "photo_srgb_8.tif")])
    check(rc == 0 and os.path.exists(os.path.join(shipped, "photo_srgb_8_ini.jxl")),
          f"shipped ini: rc={rc} {err}")
    check("config:" not in out, f"shipped ini should have no warnings: {out!r}")

    # --- Custom intermediate suffix via ini and CLI ------------------------
    custom = os.path.join(WORK, "custom")
    os.makedirs(custom)
    shutil.copyfile(EXE, os.path.join(custom, "pljxl.exe"))
    with open(os.path.join(custom, "pljxl.ini"), "w", encoding="utf-8") as f:
        f.write("temp_suffixes=_DxO; _MyTemp\nlog=false\n")
    exe_custom = os.path.join(custom, "pljxl.exe")
    ci = os.path.join(custom, "SHOT_0001_MyTemp.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), ci)
    rc, out, err = run([ci], exe=exe_custom)
    check(rc == 0, f"custom suffix ini: exit {rc} {err}")
    check(os.path.exists(os.path.join(custom, "SHOT_0001_jxl.jxl")),
          "custom suffix ini: output name")
    check(not os.path.exists(ci), "custom suffix ini: intermediate should be deleted")
    ci = os.path.join(custom, "SHOT_0002_dxo_MYTEMP.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), ci)
    rc, out, err = run([ci], exe=exe_custom)
    check(rc == 0 and os.path.exists(os.path.join(custom, "SHOT_0002_jxl.jxl")),
          "custom suffix ini: case-insensitive / nested")
    check(not os.path.exists(ci), "custom suffix ini: nested intermediate deleted")
    ci = os.path.join(custom, "SHOT_0003_openWith.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), ci)
    rc, out, err = run(["--keep-temp", ci], exe=exe_custom)
    check(rc == 0 and os.path.exists(os.path.join(custom, "SHOT_0003_openWith_jxl.jxl")),
          "ini temp_suffixes should replace defaults")
    cli_dir = os.path.join(WORK, "cli_suffix")
    os.makedirs(cli_dir)
    ci = os.path.join(cli_dir, "FRAME_0001_XYZ.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), ci)
    rc, out, err = run(["--temp-suffix", "_XYZ", ci])
    check(rc == 0 and os.path.exists(os.path.join(cli_dir, "FRAME_0001_jxl.jxl")),
          "CLI --temp-suffix: output name")
    check(not os.path.exists(ci), "CLI --temp-suffix: intermediate deleted")
    ci = os.path.join(custom, "SHOT_0004_XYZ.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), ci)
    rc, out, err = run(["--temp-suffix", "_XYZ", ci], exe=exe_custom)
    check(rc == 0 and os.path.exists(os.path.join(custom, "SHOT_0004_jxl.jxl")),
          "ini + CLI --temp-suffix: output name")
    check(not os.path.exists(ci), "ini + CLI --temp-suffix: intermediate deleted")

    # --- Multiple inputs & error handling ----------------------------------
    multi = os.path.join(WORK, "multi")
    os.makedirs(multi)
    rc, out, err = run(["-o", multi, "--suffix", "", os.path.join(DATA, "photo_srgb_8.tif"),
                        os.path.join(DATA, "photo_srgb_16.png"),
                        os.path.join(DATA, "photo_srgb.jpg")])
    check(rc == 0, f"multi exit {rc} {err}")
    check(sorted(os.listdir(multi)) == ["photo_srgb.jxl", "photo_srgb_16.jxl", "photo_srgb_8.jxl"],
          f"multi outputs {os.listdir(multi)}")
    check("\r" not in out.replace("\r\n", "\n"),
          "redirected stdout must not contain progress bar characters")

    # Multiple files with parallel input processing. Use one encoder thread
    # per file so sequential and parallel outputs can be compared byte-for-byte.
    par_seq = os.path.join(WORK, "multi_par_seq")
    par = os.path.join(WORK, "multi_parallel")
    os.makedirs(par_seq)
    os.makedirs(par)
    par_inputs = [os.path.join(DATA, "photo_srgb_8.tif"),
                  os.path.join(DATA, "photo_srgb_16.png"),
                  os.path.join(DATA, "photo_srgb.jpg")]
    rc, _, err = run(["--jobs", "1", "--threads", "1", "-o", par_seq, "--suffix", ""] + par_inputs)
    check(rc == 0, f"parallel baseline exit {rc} {err}")
    rc, out, err = run(["--jobs", "4", "--threads", "1", "-o", par,
                        "--suffix", ""] + par_inputs)
    check(rc == 0, f"parallel multi exit {rc} {err}")
    check(sorted(os.listdir(par)) == [
        "photo_srgb.jxl", "photo_srgb_16.jxl", "photo_srgb_8.jxl"
    ], f"parallel multi outputs {os.listdir(par)}")
    for name in ("photo_srgb.jxl", "photo_srgb_16.jxl", "photo_srgb_8.jxl"):
        check(read_bytes(os.path.join(par, name)) ==
              read_bytes(os.path.join(par_seq, name)),
              f"parallel output differs from sequential: {name}")

    # Parallel jobs must still allocate unique names for colliding outputs.
    dupdir = os.path.join(WORK, "multi_parallel_dup")
    os.makedirs(dupdir)
    dup_tif = os.path.join(dupdir, "same_stem.tif")
    dup_png = os.path.join(dupdir, "same_stem.png")
    shutil.copyfile(os.path.join(DATA, "photo_srgb_8.tif"), dup_tif)
    shutil.copyfile(os.path.join(DATA, "photo_srgb_16.png"), dup_png)
    dupe_out = os.path.join(WORK, "multi_parallel_dup_out")
    os.makedirs(dupe_out)
    rc, _, err = run(["--jobs", "4", "--threads", "1", "-o", dupe_out,
                      "--suffix", "", dup_tif, dup_png])
    check(rc == 0 and sorted(os.listdir(dupe_out)) == [
        "same_stem-1.jxl", "same_stem.jxl"
    ], f"parallel duplicate-name: rc={rc} err={err!r} files={os.listdir(dupe_out)}")

    # --no-progress is accepted and leaves redirected output unchanged.
    multi_np = os.path.join(WORK, "multi_np")
    os.makedirs(multi_np)
    rc, out, err = run(["-o", multi_np, "--suffix", "_np", "--no-progress",
                        "--no-exif", "--no-icc", "--no-xmp",
                        os.path.join(DATA, "photo_srgb_8.tif"),
                        os.path.join(DATA, "photo_srgb_16.png")])
    check(rc == 0, f"--no-progress multi exit {rc} {err}")
    check(sorted(os.listdir(multi_np)) == ["photo_srgb_16_np.jxl", "photo_srgb_8_np.jxl"],
          f"--no-progress outputs {os.listdir(multi_np)}")
    check("\r" not in out.replace("\r\n", "\n") and "config:" not in out,
          f"--no-progress output should be plain: {out!r}")

    # Detached (no console inherited) multi-file run: the progress-window path
    # used when launched from PhotoLab must not block or break processing.
    det = os.path.join(WORK, "detached")
    os.makedirs(det)
    p_det = subprocess.run(
        [EXE, "-o", det, "--suffix", "_det", "--no-exif", "--no-icc",
         "--no-xmp", os.path.join(DATA, "photo_srgb_8.tif"),
         os.path.join(DATA, "photo_srgb_16.png")],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=0x00000008)  # DETACHED_PROCESS
    check(p_det.returncode == 0 and
          sorted(os.listdir(det)) == ["photo_srgb_16_det.jxl", "photo_srgb_8_det.jxl"],
          f"detached multi-file run failed: rc={p_det.returncode} {os.listdir(det)}")

    rc, out, err = run([os.path.join(WORK, "does_not_exist.tif")])
    check(rc == 1 and "file not found" in err, f"missing file: rc={rc} err={err!r}")

    bad = os.path.join(WORK, "fake.dng")
    with open(bad, "wb") as f:
        f.write(b"not an image at all")
    rc, out, err = run([bad])
    check(rc == 1 and "cannot decode image" in err, f"unsupported file: rc={rc} err={err!r}")

    rc, out, err = run(["--chroma", "420", src])
    check(rc == 2 and "unknown option" in err, f"removed jpegli option: rc={rc} err={err!r}")

    rc, out, err = run(["--help"])
    check(rc == 0 and "--lossless" in out and "pljxl.exe" in out and
          "--no-progress" in out and "--lossy-bits" in out, "--help output")
    rc, out, err = run(["--version"])
    check(rc == 0 and "pljxl" in out and "libjxl 0.14.0" in out, f"--version output: {out!r}")
    rc, out, err = run([])
    check(rc == 2 and "no input files" in out, f"no input: rc={rc} out={out[:80]!r}")
    rc, out, err = run(["--config", os.path.join(WORK, "missing.ini"), src])
    check(rc == 2 and "cannot read config file" in err,
          f"missing --config: rc={rc} err={err!r}")

    # --- Suffix validation -------------------------------------------------
    rc, out, err = run(["--suffix", "..\\evil", src])
    check(rc == 2 and "invalid suffix" in err, f"invalid CLI suffix: rc={rc} err={err!r}")
    rc, out, err = run(["--suffix", "a/b", src])
    check(rc == 2 and "invalid suffix" in err, f"invalid CLI suffix (slash): rc={rc} err={err!r}")

    badini = os.path.join(WORK, "badini")
    os.makedirs(badini)
    shutil.copyfile(EXE, os.path.join(badini, "pljxl.exe"))
    with open(os.path.join(badini, "pljxl.ini"), "w", encoding="utf-8") as f:
        f.write("suffix=sub/dir\nlossy_bits=14\nlog=false\n")
    bi = os.path.join(badini, "photo_DxO.tif")
    shutil.copyfile(os.path.join(DATA, "IMG_0001_openWith.tif"), bi)
    rc, out, err = run([bi], exe=os.path.join(badini, "pljxl.exe"))
    check(rc == 0, f"invalid ini suffix: exit {rc} {err}")
    check("invalid suffix" in out, "invalid ini suffix should produce a warning")
    check("invalid lossy_bits" in out, "invalid ini lossy_bits should produce a warning")
    check(os.path.exists(os.path.join(badini, "photo_jxl.jxl")),
          "invalid ini suffix should fall back to the default suffix")
    check(not os.path.exists(os.path.join(badini, "sub")),
          "invalid ini suffix must not create subdirectories")

    # --- Robustness against malformed / oversized metadata -----------------
    big = os.path.join(WORK, "big_exif.png")
    bw, bh = 32, 32
    raw = b"".join(b"\x00" + b"\x80" * (bw * 3) for _ in range(bh))

    def png_chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += png_chunk(b"IHDR", struct.pack(">IIBBBBB", bw, bh, 8, 2, 0, 0, 0))
    png += png_chunk(b"eXIf", b"II*\x00" + b"\x00" * 70000)
    png += png_chunk(b"IDAT", zlib.compress(raw))
    png += png_chunk(b"IEND", b"")
    with open(big, "wb") as f:
        f.write(png)
    rc, out, err = run(["-o", WORK, "--suffix", "_big", big])
    p_big = os.path.join(WORK, "big_exif_big.jxl")
    check(rc == 0 and os.path.exists(p_big),
          f"oversized PNG eXIf: exit {rc} {err}")
    if os.path.exists(p_big):
        # JPEG XL can carry EXIF larger than one JPEG APP1 segment.
        big_exif = probe_meta(p_big)["exif"]
        check(big_exif[4:] == b"II*\x00" + b"\x00" * 70000,
              f"eXIf >64KB should be preserved in JXL ({len(big_exif)} bytes)")

    broken = os.path.join(WORK, "broken_exif.tif")
    tif = bytearray(read_bytes(os.path.join(DATA, "photo_srgb_16.tif")))
    bo = "<" if tif[:2] == b"II" else ">"
    ifd0 = struct.unpack_from(bo + "I", tif, 4)[0]
    n = struct.unpack_from(bo + "H", tif, ifd0)[0]
    patched = False
    for i in range(n):
        e = ifd0 + 2 + 12 * i
        if struct.unpack_from(bo + "H", tif, e)[0] == 34665:
            struct.pack_into(bo + "I", tif, e + 8, 0xFFFFFF00)
            patched = True
    with open(broken, "wb") as f:
        f.write(tif)
    rc, out, err = run(["-o", WORK, "--suffix", "_broken", broken])
    p_broken = os.path.join(WORK, "broken_exif_broken.jxl")
    check(patched and rc == 0 and os.path.exists(p_broken),
          f"broken TIFF ExifIFD pointer should not block decoding: rc={rc} err={err!r}")
    if os.path.exists(p_broken):
        check(imagecodecs.jpegxl_decode(read_bytes(p_broken)).shape == (1200, 1800, 3),
              "broken-exif output should decode")

    # --- EXIF orientation is carried into the codestream -------------------
    ori = os.path.join(WORK, "orient")
    os.makedirs(ori)
    ori_tif = os.path.join(ori, "orient6.tif")
    tifffile.imwrite(
        ori_tif,
        np.zeros((32, 48, 3), dtype=np.uint8),
        photometric="rgb",
        extratags=[(274, "H", 1, 6, True), (271, "s", 0, "TestMake", True)],
    )
    rc, out, err = run(["-o", ori, "--suffix", "_o", "--no-icc", ori_tif])
    p_ori = os.path.join(ori, "orient6_o.jxl")
    check(rc == 0 and os.path.exists(p_ori), f"orientation encode: rc={rc} {err}")
    if os.path.exists(p_ori):
        m = probe_meta(p_ori)
        check(int(m.get("orientation", 0)) == 6,
              f"orientation should be carried to the codestream: {m.get('orientation')}")
        if m["exif"]:
            ex = parse_exif_box(m["exif"])
            check(ex.get(274) == 6, f"EXIF Orientation tag should stay 6: {ex.get(274)!r}")

    # --- Output bit depth and 16-bit input precision ------------------------
    # Default lossy output is 8-bit for both 8-bit and 16-bit input (Windows
    # WIC/Photos compatible); the encoder still receives 16-bit pixels.
    for name in ("grad16.tif", "grad8.tif"):
        rc, _, err = run(["-o", prec, "--suffix", "", "-d", "0.3", "--no-exif",
                          os.path.join(prec, name)])
        check(rc == 0, f"precision {name}: rc={rc} {err}")
    a16_default = decode_jxl(os.path.join(prec, "grad16.jxl"))
    a8 = decode_jxl(os.path.join(prec, "grad8.jxl"))
    check(a16_default.dtype == np.uint8 and a8.dtype == np.uint8,
          f"default lossy outputs should be 8-bit: {a16_default.dtype} {a8.dtype}")
    m_def = probe_meta(os.path.join(prec, "grad16.jxl"))
    check(int(m_def["bits_per_sample"]) == 8,
          f"default lossy 16-bit input should have bits_per_sample=8: {m_def['bits_per_sample']}")

    # --lossy-bits 16 keeps a 16-bit lossy output for 16-bit input.
    rc, out, err = run(["-o", prec, "--suffix", "_16", "-d", "0.3", "--no-exif",
                        "--lossy-bits", "16", os.path.join(prec, "grad16.tif")])
    check(rc == 0, f"precision grad16 --lossy-bits 16: rc={rc} {err}")
    p16 = os.path.join(prec, "grad16_16.jxl")
    a16 = decode_jxl(p16)
    check(a16.dtype == np.uint16,
          f"--lossy-bits 16 output should be 16-bit: {a16.dtype}")
    m16 = probe_meta(p16)
    check(int(m16["bits_per_sample"]) == 16,
          f"--lossy-bits 16 should have bits_per_sample=16: {m16['bits_per_sample']}")
    check("16-bit lossy JXL" in out, f"16-bit lossy should emit the WIC note: {out!r}")

    # Compare decoded images in 8-bit units (ideal is the 16-bit source
    # scaled down to 0..255). The 16-bit lossy path should be more accurate
    # than the 8-bit input path.
    ideal = rgb16.astype(np.float64) / 257.0
    a16s = a16.astype(np.float64) / 257.0
    a8s = a8.astype(np.float64)
    mae16 = float(np.abs(a16s - ideal).mean())
    mae8 = float(np.abs(a8s - ideal).mean())
    mae_default = float(np.abs(a16_default.astype(np.float64) - ideal).mean())
    check(mae16 < mae8 and not np.array_equal(a16s, a8s),
          f"16-bit path should beat 8-bit on a 16-bit gradient (mae16={mae16:.3f}, mae8={mae8:.3f})")
    check(mae_default < 2.0,
          f"default 8-bit lossy output from 16-bit input is unexpectedly inaccurate (mae={mae_default:.3f})")
    print(f"ok  output bits: 16-bit MAE={mae16:.3f}, 8-bit input MAE={mae8:.3f}, "
          f"default 8-bit output MAE={mae_default:.3f}")

    # --- XMP metadata handling across formats -------------------------------
    xmpdir = os.path.join(WORK, "xmp")
    os.makedirs(xmpdir)

    # (a) PNG with XMP only (no EXIF, no ICC): xml box only -> container
    xmp_only_png = os.path.join(xmpdir, "xmp_only.png")
    Image.fromarray(np.zeros((48, 64, 3), np.uint8), "RGB").save(xmp_only_png)
    make_testdata.inject_png_itxt(xmp_only_png, "XML:com.adobe.xmp", XMP)
    rc, out, err = run(["-o", xmpdir, "--suffix", "_only", xmp_only_png])
    p = os.path.join(xmpdir, "xmp_only_only.jxl")
    check(rc == 0 and os.path.exists(p), f"XMP-only PNG: rc={rc} {err}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(m["xmp"] == XMP and m["exif"] == b"",
              "XMP-only PNG should carry only the XMP box")
        check(int(m["have_container"]) == 1,
              "XMP-only output must be a container")
        check("XMP yes" in out and "EXIF no" in out, f"XMP-only log: {out!r}")
        arr = imagecodecs.jpegxl_decode(read_bytes(p))
        check(arr.shape == (48, 64, 3) and arr.dtype == np.uint8,
              "XMP-only output decode")

    # (b) PNG with compressed iTXt XMP: inflated and preserved in xml box
    comp_png = os.path.join(xmpdir, "xmp_compressed.png")
    Image.fromarray(np.zeros((48, 64, 3), np.uint8), "RGB").save(comp_png)
    make_testdata.inject_png_itxt(comp_png, "XML:com.adobe.xmp", XMP,
                                  compressed=True)
    rc, out, err = run(["-o", xmpdir, "--suffix", "_comp", comp_png])
    p = os.path.join(xmpdir, "xmp_compressed_comp.jxl")
    check(rc == 0 and os.path.exists(p), f"compressed PNG XMP: rc={rc} {err}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(m["xmp"] == XMP,
              "compressed PNG XMP should be inflated and preserved")
        check("XMP yes" in out, f"compressed XMP log should be XMP yes: {out!r}")
        check("corrupted" not in out, f"valid compressed XMP warned: {out!r}")
        check(imagecodecs.jpegxl_decode(read_bytes(p)).shape == (48, 64, 3),
              "compressed XMP output decode")

    # (c) Large XMP (> 64 KB) in PNG: pljxl keeps the full packet in xml box
    big_xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/">' +
               (b"<!-- padding -->" * 4200) + b"</x:xmpmeta>")
    check(len(big_xmp) > 65504, "test XMP should exceed the JPEG APP1 limit")
    big_png = os.path.join(xmpdir, "xmp_big.png")
    Image.fromarray(np.zeros((48, 64, 3), np.uint8), "RGB").save(big_png)
    make_testdata.inject_png_itxt(big_png, "XML:com.adobe.xmp", big_xmp)
    rc, out, err = run(["-o", xmpdir, "--suffix", "_big", big_png])
    p = os.path.join(xmpdir, "xmp_big_big.jxl")
    check(rc == 0 and os.path.exists(p), f"large XMP: rc={rc} {err}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(m["xmp"] == big_xmp,
              f"pljxl should keep the full 70KB XMP ({len(m['xmp'])} bytes)")
        check("XMP yes" in out, f"large XMP log should be XMP yes: {out!r}")

    # (c2) XMP size boundary for JPEG APP1: pljxl stores both sizes fully
    for n in (65504, 65505):
        xd = xmp_of_size(n)
        bp = os.path.join(xmpdir, f"xmp_{n}.png")
        make_testdata.write_png16(bp, np.zeros((16, 16, 3), np.uint8), b"", b"", xd)
        rc, out, err = run(["-o", xmpdir, "--suffix", f"_{n}", bp])
        p2 = os.path.join(xmpdir, f"xmp_{n}_{n}.jxl")
        check(rc == 0 and os.path.exists(p2), f"XMP boundary {n}: rc={rc} {err}")
        if os.path.exists(p2):
            check(probe_meta(p2)["xmp"] == xd,
                  f"pljxl should keep {n}-byte XMP intact")
            check("too large" not in out, f"pljxl should not warn for {n} bytes")

    # (d) JPEG with an Extended XMP segment: warning, main XMP kept
    ext_jpg = os.path.join(xmpdir, "xmp_extended.jpg")
    shutil.copyfile(os.path.join(DATA, "photo_srgb.jpg"), ext_jpg)
    ext_payload = (b"http://ns.adobe.com/xmp/extension/\x00" + b"0" * 32 +
                   struct.pack(">II", len(XMP), 0) + XMP)
    ext_seg = b"\xff\xe1" + struct.pack(">H", len(ext_payload) + 2) + ext_payload
    jb = read_bytes(ext_jpg)
    with open(ext_jpg, "wb") as f:
        f.write(jb[:2] + ext_seg + jb[2:])
    rc, out, err = run(["-o", xmpdir, "--suffix", "_ext",
                        "--jpeg-transcode", "off", ext_jpg])
    p = os.path.join(xmpdir, "xmp_extended_ext.jxl")
    check(rc == 0 and os.path.exists(p), f"Extended XMP JPEG: rc={rc} {err}")
    check("Extended XMP is not supported; only the main XMP packet was kept" in out,
          f"Extended XMP warning missing: {out!r}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(m["xmp"] == XMP,
              "Extended XMP JPEG should keep the main XMP packet")
        check(len(m["exif"]) > 0, "Extended XMP JPEG should keep EXIF")

    # (e) Big-endian TIFF with tag 700 XMP
    be_tif = os.path.join(xmpdir, "xmp_be.tif")
    be_rgb = np.zeros((32, 48, 3), dtype=np.uint8)
    be_rgb[..., 0] = 200
    tifffile.imwrite(be_tif, be_rgb, photometric="rgb", byteorder=">",
                     extratags=[(700, "B", len(XMP), XMP, True)])
    rc, out, err = run(["-o", xmpdir, "--suffix", "_be", be_tif])
    p = os.path.join(xmpdir, "xmp_be_be.jxl")
    check(rc == 0 and os.path.exists(p), f"big-endian TIFF XMP: rc={rc} {err}")
    if os.path.exists(p):
        m = probe_meta(p)
        check(m["xmp"] == XMP,
              f"big-endian TIFF XMP mismatch ({len(m['xmp'])} bytes)")

    # --- Log file ----------------------------------------------------------
    logp = os.path.join(os.environ.get("LOCALAPPDATA", ""), "pljxl", "pljxl.log")
    check(os.path.exists(logp), f"log file missing: {logp}")
    if os.path.exists(logp):
        with open(logp, encoding="utf-8", errors="replace") as f:
            txt = f.read()
        check("photo_srgb_16.tif" in txt, "log should contain processed files")

    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
