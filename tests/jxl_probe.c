/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026 QQK */
/*
 * Test helper: inspects a JPEG XL file with libjxl's decoder API.
 * Prints basic metadata to stdout and optionally dumps the original ICC
 * profile, the Exif box and the XMP ("xml ") box contents to files.
 * Not part of the distribution.
 *
 * Usage: jxlprobe FILE [--icc OUT] [--exif OUT] [--xmp OUT]
 */
#include <jxl/codestream_header.h>
#include <jxl/color_encoding.h>
#include <jxl/decode.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
  uint8_t* data;
  size_t size;
  size_t cap;
  int active;
} Capture;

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

static const size_t kBoxChunk = 65536;

static void CaptureRelease(JxlDecoder* dec, Capture* c) {
  size_t remaining;
  if (!c->active) return;
  remaining = JxlDecoderReleaseBoxBuffer(dec);
  c->size = c->cap >= remaining ? c->cap - remaining : 0;
  c->active = 0;
}

static void CaptureBegin(JxlDecoder* dec, Capture* c) {
  CaptureRelease(dec, c);
  free(c->data);
  c->data = (uint8_t*)malloc(kBoxChunk);
  c->cap = c->data ? kBoxChunk : 0;
  c->size = 0;
  c->active = 0;
  if (c->data &&
      JxlDecoderSetBoxBuffer(dec, c->data, c->cap) == JXL_DEC_SUCCESS) {
    c->active = 1;
  }
}

static int CaptureMore(JxlDecoder* dec, Capture* c) {
  size_t remaining;
  size_t filled;
  uint8_t* grown;
  if (!c->active) return 0;
  remaining = JxlDecoderReleaseBoxBuffer(dec);
  filled = c->cap >= remaining ? c->cap - remaining : 0;
  if (c->cap + kBoxChunk > ((size_t)64 << 20)) {
    c->active = 0;
    return 0;
  }
  grown = (uint8_t*)realloc(c->data, c->cap + kBoxChunk);
  if (!grown) {
    c->active = 0;
    return 0;
  }
  c->data = grown;
  c->cap += kBoxChunk;
  if (JxlDecoderSetBoxBuffer(dec, c->data + filled, c->cap - filled) !=
      JXL_DEC_SUCCESS) {
    c->active = 0;
    return 0;
  }
  return 1;
}

int main(int argc, char** argv) {
  const char* input;
  const char* icc_path = NULL;
  const char* exif_path = NULL;
  const char* xmp_path = NULL;
  size_t size = 0;
  uint8_t* data;
  JxlDecoder* dec;
  JxlBasicInfo info;
  int have_basic = 0;
  uint8_t* icc = NULL;
  size_t icc_size = 0;
  Capture exif = {0};
  Capture xmp = {0};
  Capture* active = NULL;
  int i;

  if (argc < 2) {
    fprintf(stderr, "usage: jxlprobe FILE [--icc OUT] [--exif OUT] [--xmp OUT]\n");
    return 2;
  }
  input = argv[1];
  for (i = 2; i < argc; ++i) {
    if (strcmp(argv[i], "--icc") == 0 && i + 1 < argc) {
      icc_path = argv[++i];
    } else if (strcmp(argv[i], "--exif") == 0 && i + 1 < argc) {
      exif_path = argv[++i];
    } else if (strcmp(argv[i], "--xmp") == 0 && i + 1 < argc) {
      xmp_path = argv[++i];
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
      if (active) {
        CaptureRelease(dec, active);
        active = NULL;
      }
      if (JxlDecoderGetBoxType(dec, type, JXL_TRUE) == JXL_DEC_SUCCESS) {
        if (memcmp(type, "Exif", 4) == 0) {
          active = &exif;
        } else if (memcmp(type, "xml ", 4) == 0) {
          active = &xmp;
        }
        if (active) CaptureBegin(dec, active);
      }
    } else if (st == JXL_DEC_BOX_NEED_MORE_OUTPUT) {
      if (!active || !CaptureMore(dec, active)) {
        fprintf(stderr, "box buffer error\n");
        JxlDecoderDestroy(dec);
        free(data);
        free(icc);
        free(exif.data);
        free(xmp.data);
        return 1;
      }
    } else if (st == JXL_DEC_BOX_COMPLETE) {
      if (active) {
        CaptureRelease(dec, active);
        active = NULL;
      }
    } else if (st == JXL_DEC_SUCCESS) {
      if (active) CaptureRelease(dec, active);
      break;
    } else if (st == JXL_DEC_ERROR || st == JXL_DEC_NEED_MORE_INPUT) {
      fprintf(stderr, "decode error (%d)\n", (int)st);
      JxlDecoderDestroy(dec);
      free(data);
      free(icc);
      free(exif.data);
      free(xmp.data);
      return 1;
    }
  }
  JxlDecoderDestroy(dec);
  free(data);

  if (!have_basic) {
    fprintf(stderr, "no basic info\n");
    free(icc);
    free(exif.data);
    free(xmp.data);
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
  printf("exif_size=%zu\n", exif.size);
  printf("xmp_size=%zu\n", xmp.size);

  if ((icc_path && !WriteFile(icc_path, icc, icc_size)) ||
      (exif_path && !WriteFile(exif_path, exif.data, exif.size)) ||
      (xmp_path && !WriteFile(xmp_path, xmp.data, xmp.size))) {
    fprintf(stderr, "cannot write output file\n");
    free(icc);
    free(exif.data);
    free(xmp.data);
    return 1;
  }
  free(icc);
  free(exif.data);
  free(xmp.data);
  return 0;
}
