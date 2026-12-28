// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 QQK
//
// JPEG XL encoding for pljxl.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "common.h"

namespace pl {

// Encodes `img` as JPEG XL using libjxl. Returns false and fills `err` on
// failure. Non-fatal issues (for example an oversized XMP packet that was
// skipped) are appended to `warnings` when non-null.
bool EncodeJxl(const DecodedImage& img, const EncodeOptions& opt,
               std::vector<uint8_t>* out, std::string* err,
               std::vector<std::string>* warnings = nullptr);

// Losslessly transcodes a JPEG bitstream into JPEG XL (JxlEncoderAddJPEGFrame
// with reconstruction metadata). `opt.keep_exif`, `opt.keep_icc` and
// `opt.keep_xmp` must be true; all JPEG metadata is carried over by libjxl.
bool EncodeJxlFromJpeg(const std::vector<uint8_t>& jpeg,
                       const EncodeOptions& opt, std::vector<uint8_t>* out,
                       std::string* err);

// True if `opt` selects lossless encoding (explicit lossless, quality 100, or
// distance 0).
bool IsLossless(const EncodeOptions& opt);

// Butteraugli distance that will be used for encoding (0 for lossless).
float EffectiveDistance(const EncodeOptions& opt);

// True if the ICC profile can be embedded by libjxl for the given channel
// count (RGB profiles need 3 channels, GRAY profiles need 1).
bool IsIccCompatible(const std::vector<uint8_t>& icc, int channels);

// Human-readable libjxl version, e.g. "0.13.0".
std::string LibjxlVersionString();

}  // namespace pl
