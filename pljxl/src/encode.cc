// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 QQK
#include "encode.h"

#include <jxl/codestream_header.h>
#include <jxl/color_encoding.h>
#include <jxl/encode.h>
#include <jxl/thread_parallel_runner.h>
#include <jxl/types.h>

#include <cstdio>
#include <cstring>
#include <memory>

#include "pl/exif.h"

namespace pl {
namespace {

// libjxl recommends keeping the parallel runner alive longer than the
// encoder, so declare this before the encoder unique_ptr.
struct RunnerHandle {
  void* runner = nullptr;
  ~RunnerHandle() {
    if (runner) JxlThreadParallelRunnerDestroy(runner);
  }
};

struct EncoderDeleter {
  void operator()(JxlEncoder* enc) const { JxlEncoderDestroy(enc); }
};

const char* EncoderErrorName(JxlEncoderError e) {
  switch (e) {
    case JXL_ENC_ERR_OK:
      return "ok";
    case JXL_ENC_ERR_GENERIC:
      return "generic error";
    case JXL_ENC_ERR_OOM:
      return "out of memory";
    case JXL_ENC_ERR_JBRD:
      return "JPEG reconstruction data error";
    case JXL_ENC_ERR_BAD_INPUT:
      return "bad input";
    case JXL_ENC_ERR_NOT_SUPPORTED:
      return "not supported";
    case JXL_ENC_ERR_API_USAGE:
      return "API usage error";
  }
  return "unknown error";
}

std::string EncoderError(JxlEncoder* enc, const char* what) {
  std::string msg = what;
  msg += " (";
  msg += EncoderErrorName(JxlEncoderGetError(enc));
  msg += ")";
  return msg;
}

bool SetupRunner(JxlEncoder* enc, int threads, RunnerHandle* handle,
                 std::string* err) {
  size_t workers = threads > 0
                       ? (size_t)threads
                       : JxlThreadParallelRunnerDefaultNumWorkerThreads();
  if (workers > 256) workers = 256;
  if (workers == 0) return true;  // single-threaded fallback
  handle->runner = JxlThreadParallelRunnerCreate(nullptr, workers);
  if (!handle->runner) {
    *err = "cannot create libjxl thread runner";
    return false;
  }
  if (JxlEncoderSetParallelRunner(enc, JxlThreadParallelRunner,
                                  handle->runner) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc, "JxlEncoderSetParallelRunner failed");
    return false;
  }
  return true;
}

bool ProcessOutput(JxlEncoder* enc, std::vector<uint8_t>* out,
                   std::string* err) {
  constexpr size_t kChunk = 64 * 1024;
  std::vector<uint8_t> buf(kChunk);
  for (;;) {
    uint8_t* next = buf.data();
    size_t avail = buf.size();
    JxlEncoderStatus st = JxlEncoderProcessOutput(enc, &next, &avail);
    const size_t produced = buf.size() - avail;
    if (produced) out->insert(out->end(), buf.begin(), buf.begin() + produced);
    if (st == JXL_ENC_SUCCESS) return true;
    if (st != JXL_ENC_NEED_MORE_OUTPUT) {
      *err = EncoderError(enc, "JxlEncoderProcessOutput failed");
      return false;
    }
  }
}

}  // namespace

bool IsLossless(const EncodeOptions& opt) {
  if (opt.lossless) return true;
  if (opt.use_quality) return opt.quality >= 100;
  return opt.distance <= 0.0f;
}

float EffectiveDistance(const EncodeOptions& opt) {
  if (IsLossless(opt)) return 0.0f;
  if (opt.use_quality) {
    return JxlEncoderDistanceFromQuality((float)opt.quality);
  }
  return opt.distance;
}

bool IsIccCompatible(const std::vector<uint8_t>& icc, int channels) {
  if (icc.size() < 128 || icc.size() > kMaxIccBytes) return false;
  if (memcmp(icc.data() + 36, "acsp", 4) != 0) return false;
  const uint8_t* cs = icc.data() + 16;  // data colour space signature
  if (channels == 1) return memcmp(cs, "GRAY", 4) == 0;
  if (channels == 3) return memcmp(cs, "RGB ", 4) == 0;
  return false;
}

std::string LibjxlVersionString() {
  const uint32_t v = JxlEncoderVersion();
  char buf[32];
  snprintf(buf, sizeof(buf), "%u.%u.%u", (unsigned)(v / 1000000),
           (unsigned)((v / 1000) % 1000), (unsigned)(v % 1000));
  return buf;
}

bool EncodeJxl(const DecodedImage& img, const EncodeOptions& opt,
               std::vector<uint8_t>* out, std::string* err,
               std::vector<std::string>* warnings) {
  out->clear();
  if (img.width == 0 || img.height == 0 || img.pixels.empty()) {
    *err = "empty image";
    return false;
  }
  if (img.channels != 1 && img.channels != 3) {
    *err = "unsupported channel count";
    return false;
  }
  const size_t bytes_per_sample = img.is_16bit ? 2 : 1;
  const size_t row_bytes =
      (size_t)img.width * img.channels * bytes_per_sample;
  if (img.pixels.size() < row_bytes * img.height) {
    *err = "pixel buffer is smaller than expected";
    return false;
  }

  const bool lossless = IsLossless(opt);
  const int source_bits = img.is_16bit ? 16 : 8;
  // Lossy output defaults to 8-bit even for 16-bit input, so Windows 11
  // Photos/Explorer (whose WIC JPEG XL codec decodes any above-8-bit SDR JXL
  // as half-float) display it correctly. The encoder still receives the
  // original 16-bit pixels, and lossless output always keeps the source bit
  // depth. 8-bit input is always encoded as 8-bit output.
  const int output_bits =
      lossless ? source_bits : (img.is_16bit ? opt.lossy_bits : 8);

  RunnerHandle runner;
  std::unique_ptr<JxlEncoder, EncoderDeleter> enc(JxlEncoderCreate(nullptr));
  if (!enc) {
    *err = "JxlEncoderCreate failed (out of memory)";
    return false;
  }
  if (!SetupRunner(enc.get(), opt.threads, &runner, err)) return false;

  JxlEncoderFrameSettings* fs =
      JxlEncoderFrameSettingsCreate(enc.get(), nullptr);
  if (!fs) {
    *err = "JxlEncoderFrameSettingsCreate failed";
    return false;
  }

  // Frame options.
  if (JxlEncoderFrameSettingsSetOption(fs, JXL_ENC_FRAME_SETTING_EFFORT,
                                       opt.effort) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "invalid encoder effort");
    return false;
  }
  if (opt.progressive) {
    // Same as cjxl -p: spectral progression + progressive DC for VarDCT.
    if (JxlEncoderFrameSettingsSetOption(
            fs, JXL_ENC_FRAME_SETTING_PROGRESSIVE_AC, 1) != JXL_ENC_SUCCESS ||
        JxlEncoderFrameSettingsSetOption(
            fs, JXL_ENC_FRAME_SETTING_PROGRESSIVE_DC, 1) != JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "cannot enable progressive mode");
      return false;
    }
    if (lossless) {
      // Modular lossless: enable progressive/responsive encoding.
      if (JxlEncoderFrameSettingsSetOption(
              fs, JXL_ENC_FRAME_SETTING_RESPONSIVE, 1) != JXL_ENC_SUCCESS) {
        *err = EncoderError(enc.get(), "cannot enable responsive mode");
        return false;
      }
    }
  }
  if (JxlEncoderSetFrameDistance(fs, EffectiveDistance(opt)) !=
      JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderSetFrameDistance failed");
    return false;
  }
  if (lossless && JxlEncoderSetFrameLossless(fs, JXL_TRUE) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderSetFrameLossless failed");
    return false;
  }

  // Prepare the EXIF box ("Exif" + 4 zero bytes for the TIFF header offset,
  // followed by the TIFF structure without the "Exif\0\0" prefix).
  bool have_exif = false;
  std::vector<uint8_t> exif_box;
  bool have_icc = false;
  if (opt.keep_exif && img.exif.size() > 6 &&
      memcmp(img.exif.data(), "Exif\0\0", 6) == 0) {
    const uint8_t* tiff = img.exif.data() + 6;
    const size_t n = img.exif.size() - 6;
    if (n >= 8 && ((tiff[0] == 'I' && tiff[1] == 'I' && tiff[2] == 42 &&
                    tiff[3] == 0) ||
                   (tiff[0] == 'M' && tiff[1] == 'M' && tiff[2] == 0 &&
                    tiff[3] == 42))) {
      exif_box.assign(4 + n, 0);
      memcpy(exif_box.data() + 4, tiff, n);
      have_exif = true;
    }
  }
  if (opt.keep_icc && IsIccCompatible(img.icc, img.channels)) {
    have_icc = true;
  }
  bool have_xmp = false;
  if (opt.keep_xmp && !img.xmp.empty()) {
    if (img.xmp.size() <= kMaxXmpBytes) {
      have_xmp = true;
    } else if (warnings) {
      warnings->push_back("XMP data is too large; XMP was skipped");
    }
  }

  const bool use_boxes = have_exif || have_xmp;
  if (JxlEncoderUseContainer(enc.get(), use_boxes ? JXL_TRUE : JXL_FALSE) !=
      JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderUseContainer failed");
    return false;
  }
  if (have_icc && img.icc.size() > (4u << 20)) {
    // Profiles above the 4 MiB level-5 limit need codestream level 10.
    if (JxlEncoderSetCodestreamLevel(enc.get(), 10) != JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "JxlEncoderSetCodestreamLevel failed");
      return false;
    }
  }

  JxlBasicInfo info;
  JxlEncoderInitBasicInfo(&info);
  info.xsize = img.width;
  info.ysize = img.height;
  info.bits_per_sample = (uint32_t)output_bits;
  info.exponent_bits_per_sample = 0;
  info.num_color_channels = (uint32_t)img.channels;
  info.num_extra_channels = 0;
  info.alpha_bits = 0;
  // Lossy VarDCT uses the internal XYB colour space; lossless modular keeps
  // the original profile exactly.
  info.uses_original_profile = lossless ? JXL_TRUE : JXL_FALSE;
  info.orientation = static_cast<JxlOrientation>(ExifOrientation(img.exif));
  if (JxlEncoderSetBasicInfo(enc.get(), &info) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderSetBasicInfo failed");
    return false;
  }

  if (have_icc) {
    if (JxlEncoderSetICCProfile(enc.get(), img.icc.data(), img.icc.size()) !=
        JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "JxlEncoderSetICCProfile failed");
      return false;
    }
  } else {
    JxlColorEncoding color;
    JxlColorEncodingSetToSRGB(&color,
                              img.channels == 1 ? JXL_TRUE : JXL_FALSE);
    if (JxlEncoderSetColorEncoding(enc.get(), &color) != JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "JxlEncoderSetColorEncoding failed");
      return false;
    }
  }

  if (use_boxes) {
    if (JxlEncoderUseBoxes(enc.get()) != JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "JxlEncoderUseBoxes failed");
      return false;
    }
    if (have_exif &&
        JxlEncoderAddBox(enc.get(), "Exif", exif_box.data(), exif_box.size(),
                         JXL_FALSE) != JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "JxlEncoderAddBox(Exif) failed");
      return false;
    }
    if (have_xmp &&
        JxlEncoderAddBox(enc.get(), "xml ", img.xmp.data(), img.xmp.size(),
                         JXL_FALSE) != JXL_ENC_SUCCESS) {
      *err = EncoderError(enc.get(), "JxlEncoderAddBox(xml) failed");
      return false;
    }
    JxlEncoderCloseBoxes(enc.get());
  }

  JxlPixelFormat pf = {};
  pf.num_channels = (uint32_t)img.channels;
  // Input samples are always passed at the source precision, even when the
  // JXL output itself is 8-bit.
  pf.data_type = img.is_16bit ? JXL_TYPE_UINT16 : JXL_TYPE_UINT8;
  pf.endianness = JXL_NATIVE_ENDIAN;
  pf.align = 0;
  if (JxlEncoderAddImageFrame(fs, &pf, img.pixels.data(),
                              img.pixels.size()) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderAddImageFrame failed");
    return false;
  }
  JxlEncoderCloseInput(enc.get());
  if (!ProcessOutput(enc.get(), out, err)) return false;
  if (output_bits > 8 && warnings) {
    if (lossless) {
      warnings->push_back(
          "16-bit lossless JXL may be displayed with wrong colors by the "
          "Windows 11 Photos/Explorer WIC decoder; use a viewer that uses "
          "libjxl directly");
    } else {
      char buf[256];
      snprintf(buf, sizeof(buf),
               "%d-bit lossy JXL may be displayed with wrong colors by the "
               "Windows 11 Photos/Explorer WIC decoder; set lossy_bits=8 "
               "(default) or use a viewer that uses libjxl directly",
               output_bits);
      warnings->push_back(buf);
    }
  }
  return true;
}

bool EncodeJxlFromJpeg(const std::vector<uint8_t>& jpeg,
                       const EncodeOptions& opt, std::vector<uint8_t>* out,
                       std::string* err) {
  out->clear();
  if (jpeg.size() < 4 || jpeg[0] != 0xFF || jpeg[1] != 0xD8) {
    *err = "not a JPEG bitstream";
    return false;
  }
  if (!opt.keep_exif || !opt.keep_icc || !opt.keep_xmp) {
    *err = "JPEG lossless transcoding keeps all metadata";
    return false;
  }

  RunnerHandle runner;
  std::unique_ptr<JxlEncoder, EncoderDeleter> enc(JxlEncoderCreate(nullptr));
  if (!enc) {
    *err = "JxlEncoderCreate failed (out of memory)";
    return false;
  }
  if (!SetupRunner(enc.get(), opt.threads, &runner, err)) return false;

  JxlEncoderFrameSettings* fs =
      JxlEncoderFrameSettingsCreate(enc.get(), nullptr);
  if (!fs) {
    *err = "JxlEncoderFrameSettingsCreate failed";
    return false;
  }
  if (JxlEncoderFrameSettingsSetOption(fs, JXL_ENC_FRAME_SETTING_EFFORT,
                                       opt.effort) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "invalid encoder effort");
    return false;
  }
  if (JxlEncoderUseContainer(enc.get(), JXL_TRUE) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderUseContainer failed");
    return false;
  }
  if (JxlEncoderStoreJPEGMetadata(enc.get(), JXL_TRUE) != JXL_ENC_SUCCESS) {
    *err = EncoderError(enc.get(), "JxlEncoderStoreJPEGMetadata failed");
    return false;
  }
  if (JxlEncoderAddJPEGFrame(fs, jpeg.data(), jpeg.size()) != JXL_ENC_SUCCESS) {
    const JxlEncoderError e = JxlEncoderGetError(enc.get());
    std::string msg = "JxlEncoderAddJPEGFrame failed (";
    msg += EncoderErrorName(e);
    msg += ")";
    if (e == JXL_ENC_ERR_BAD_INPUT) {
      msg += ": corrupt or unsupported JPEG";
    } else if (e == JXL_ENC_ERR_JBRD) {
      msg += ": JPEG reconstruction data could not be represented";
    }
    *err = msg;
    return false;
  }
  JxlEncoderCloseInput(enc.get());
  return ProcessOutput(enc.get(), out, err);
}

}  // namespace pl
