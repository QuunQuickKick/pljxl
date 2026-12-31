// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 QQK
//
// Shared helpers for pljxl (PhotoLab + libjxl wrapper).
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

// Generic helpers, file limits and wide/UTF-8 conversions come from the
// canonical pltools common core.
#include "pl/file_io.h"
#include "pl/text.h"

namespace pl {

struct DecodedImage {
  uint32_t width = 0;
  uint32_t height = 0;
  bool is_16bit = false;
  int channels = 3;  // 3 = RGB, 1 = grayscale
  std::vector<uint8_t> pixels;  // tightly packed rows, native endian
  std::vector<uint8_t> icc;     // raw ICC profile bytes (may be empty)
  std::vector<uint8_t> exif;    // APP1 payload including "Exif\0\0" (may be empty)
  std::vector<uint8_t> xmp;     // raw XMP packet bytes (may be empty)
  std::wstring format;          // human readable, e.g. "TIFF 16-bit RGB"
};

struct EncodeOptions {
  // Quality mode. `lossless` overrides quality/distance. quality == 100 and
  // distance <= 0 also mean lossless (matching cjxl).
  bool lossless = false;
  bool use_quality = false;  // true: use `quality`, false: use `distance`
  int quality = 90;          // 1..100
  float distance = 1.0f;     // Butteraugli distance 0..25
  int effort = 5;            // 1..10
  bool progressive = false;  // progressive / responsive decoding
  int threads = 0;           // 0 = auto, otherwise worker thread count
  // Bit depth of the JXL output for lossy encoding: 8, 10, 12, or 16.
  // 8-bit output is used even for 16-bit input (the encoder still receives
  // the full 16-bit pixels) because the Windows 11 WIC JPEG XL codec decodes
  // any above-8-bit SDR JXL as half-float and Photos/Explorer show wrong
  // colors. 10/12/16 only apply to 16-bit input; lossless always keeps the
  // source depth.
  int lossy_bits = 8;
  bool keep_exif = true;
  bool keep_icc = true;
  bool keep_xmp = true;
  std::string jpeg_transcode = "auto";  // auto | on | off
};

}  // namespace pl
