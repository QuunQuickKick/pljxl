/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026 QQK */
/*
 * Test helper: inspects a JPEG XL file with libjxl's decoder API.
 * Prints basic metadata to stdout and optionally dumps the original ICC
 * profile and the Exif box contents to files. Not part of the distribution.
 *
 * Usage: jxlprobe FILE [--icc OUT] [--exif OUT]
 */
#include <jxl/codestream_header.h>
#include <jxl/color_encoding.h>
#include <jxl/decode.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t* ReadFile(const char* path, size_t* size) {
  FILE* f = fopen(path, "rb");
  long n;
  uint8_t* data;
  if (!f) return NULL;
  if (fseek(f, 0, SEEK_END) != 0) {
    fclose(f);
    return NULL;
  }
  n = ftell(f);
  if (n < 0) {
    fclose(f);
    return NULL;
  }
  rewind(f);
  data = (uint8_t*)malloc(n > 0 ? (size_t)n : 1);
  if (!data) {
    fclose(f);
    return NULL;
  }
  if (n > 0 && fread(data, 1, (size_t)n, f) != (size_t)n) {
    free(data);
    fclose(f);
    return NULL;
  }
  fclose(f);
  *size = (size_t)n;
  return data;
}

static int WriteFile(const char* path, const uint8_t* data, size_t size) {
  FILE* f = fopen(path, "wb");
  int ok;
  if (!f) return 0;
  ok = size == 0 || fwrite(data, 1, size, f) == size;
  fclose(f);
  return ok;
}

int main(int argc, char** argv) {
  const char* input;
  const char* icc_path = NULL;
  const char* exif_path = NULL;
  size_t size = 0;
  uint8_t* data;
  JxlDecoder* dec;
  JxlBasicInfo info;
  int have_basic = 0;
  uint8_t* icc = NULL;
  size_t icc_size = 0;
  uint8_t* exif = NULL;
  size_t exif_size = 0;
  size_t exif_cap = 0;
  int exif_active = 0;  // Exif box currently owns the decoder box buffer
  char cur_type[5] = {0};
  int i;

  if (argc < 2) {
    fprintf(stderr, "usage: jxlprobe FILE [--icc OUT] [--exif OUT]\n");
    return 2;
  }
  input = argv[1];
  for (i = 2; i < argc; ++i) {
    if (strcmp(argv[i], "--icc") == 0 && i + 1 < argc) {
      icc_path = argv[++i];
    } else if (strcmp(argv[i], "--exif") == 0 && i + 1 < argc) {
      exif_path = argv[++i];
    } else {
      fprintf(stderr, "unknown argument: %s\n", argv[i]);
      return 2;
    }
  }

  data = ReadFile(input, &size);
  if (!data) {
    fprintf(stderr, "cannot read %s\n", input);
    return 1;
  }
  dec = JxlDecoderCreate(NULL);
  if (!dec) {
    free(data);
    return 1;
  }
  JxlDecoderSubscribeEvents(dec, JXL_DEC_BASIC_INFO | JXL_DEC_COLOR_ENCODING |
                                     JXL_DEC_BOX | JXL_DEC_BOX_COMPLETE |
                                     JXL_DEC_SUCCESS);
  JxlDecoderSetDecompressBoxes(dec, JXL_TRUE);
  /* Report the orientation stored in the codestream instead of letting the
     decoder silently reorient the image (which resets info.orientation). */
  JxlDecoderSetKeepOrientation(dec, JXL_TRUE);
  JxlDecoderSetInput(dec, data, size);
  JxlDecoderCloseInput(dec);

  memset(&info, 0, sizeof(info));

  for (;;) {
    JxlDecoderStatus st = JxlDecoderProcessInput(dec);
    if (st == JXL_DEC_BASIC_INFO) {
      if (JxlDecoderGetBasicInfo(dec, &info) == JXL_DEC_SUCCESS)
        have_basic = 1;
    } else if (st == JXL_DEC_COLOR_ENCODING) {
      size_t sz = 0;
      if (JxlDecoderGetICCProfileSize(
              dec, JXL_COLOR_PROFILE_TARGET_ORIGINAL, &sz) ==
              JXL_DEC_SUCCESS &&
          sz > 0 && sz <= ((size_t)64 << 20)) {
        uint8_t* buf = (uint8_t*)malloc(sz);
        if (buf &&
            JxlDecoderGetColorAsICCProfile(dec,
                                           JXL_COLOR_PROFILE_TARGET_ORIGINAL,
                                           buf, sz) == JXL_DEC_SUCCESS) {
          free(icc);
          icc = buf;
          icc_size = sz;
        } else {
          free(buf);
        }
      }
    } else if (st == JXL_DEC_BOX) {
      JxlBoxType type;
      if (exif_active) {
        size_t remaining = JxlDecoderReleaseBoxBuffer(dec);
        exif_size = exif_cap >= remaining ? exif_cap - remaining : 0;
        exif_active = 0;
      }
      cur_type[0] = 0;
      if (JxlDecoderGetBoxType(dec, type, JXL_TRUE) == JXL_DEC_SUCCESS) {
        memcpy(cur_type, type, 4);
        cur_type[4] = 0;
        if (strcmp(cur_type, "Exif") == 0) {
          const size_t kChunk = 65536;
          free(exif);
          exif = (uint8_t*)malloc(kChunk);
          exif_size = 0;
          exif_cap = exif ? kChunk : 0;
          if (exif &&
              JxlDecoderSetBoxBuffer(dec, exif, exif_cap) == JXL_DEC_SUCCESS) {
            exif_active = 1;
          }
        }
      }
    } else if (st == JXL_DEC_BOX_NEED_MORE_OUTPUT) {
      if (exif_active) {
        const size_t kChunk = 65536;
        size_t remaining = JxlDecoderReleaseBoxBuffer(dec);
        size_t filled = exif_cap - remaining;
        uint8_t* grown = (uint8_t*)realloc(exif, exif_cap + kChunk);
        if (grown && exif_cap + kChunk <= ((size_t)64 << 20)) {
          exif = grown;
          exif_cap += kChunk;
          if (JxlDecoderSetBoxBuffer(dec, exif + filled,
                                     exif_cap - filled) != JXL_DEC_SUCCESS) {
            exif_active = 0;
          }
        } else {
          exif_active = 0;
        }
      }
    } else if (st == JXL_DEC_BOX_COMPLETE) {
      if (exif_active) {
        size_t remaining = JxlDecoderReleaseBoxBuffer(dec);
        exif_size = exif_cap >= remaining ? exif_cap - remaining : 0;
        exif_active = 0;
      }
    } else if (st == JXL_DEC_SUCCESS) {
      if (exif_active) {
        size_t remaining = JxlDecoderReleaseBoxBuffer(dec);
        exif_size = exif_cap >= remaining ? exif_cap - remaining : 0;
        exif_active = 0;
      }
      break;
    } else if (st == JXL_DEC_ERROR || st == JXL_DEC_NEED_MORE_INPUT) {
      fprintf(stderr, "decode error (%d)\n", (int)st);
      JxlDecoderDestroy(dec);
      free(data);
      free(icc);
      free(exif);
      return 1;
    }
  }
  JxlDecoderDestroy(dec);
  free(data);

  if (!have_basic) {
    fprintf(stderr, "no basic info\n");
    free(icc);
    free(exif);
    return 1;
  }
  printf("xsize=%u\n", info.xsize);
  printf("ysize=%u\n", info.ysize);
  printf("bits_per_sample=%u\n", info.bits_per_sample);
  printf("num_color_channels=%u\n", info.num_color_channels);
  printf("num_extra_channels=%u\n", info.num_extra_channels);
  printf("uses_original_profile=%d\n", (int)info.uses_original_profile);
  printf("orientation=%d\n", (int)info.orientation);
  printf("have_container=%d\n", (int)info.have_container);
  printf("icc_size=%zu\n", icc_size);
  printf("exif_size=%zu\n", exif_size);

  if (icc_path && !WriteFile(icc_path, icc, icc_size)) {
    fprintf(stderr, "cannot write %s\n", icc_path);
    free(icc);
    free(exif);
    return 1;
  }
  if (exif_path && !WriteFile(exif_path, exif, exif_size)) {
    fprintf(stderr, "cannot write %s\n", exif_path);
    free(icc);
    free(exif);
    return 1;
  }
  free(icc);
  free(exif);
  return 0;
}
