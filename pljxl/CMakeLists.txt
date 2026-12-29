# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 QQK
cmake_minimum_required(VERSION 3.20)
project(pljxl LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

# Match the /MT static CRT used by the libjxl build (JPEGXL_STATIC=ON).
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")

# Paths to the libjxl source checkout and its CMake build tree.
set(LIBJXL_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../libjxl" CACHE PATH "libjxl source dir")
set(LIBJXL_BUILD "${CMAKE_CURRENT_SOURCE_DIR}/../build/libjxl" CACHE PATH "libjxl build dir")
get_filename_component(LIBJXL_ROOT "${LIBJXL_ROOT}" ABSOLUTE)
get_filename_component(LIBJXL_BUILD "${LIBJXL_BUILD}" ABSOLUTE)

find_package(Git QUIET)
set(LIBJXL_GIT_REV "unknown")
if(GIT_FOUND)
  execute_process(
    COMMAND "${GIT_EXECUTABLE}" rev-parse --short HEAD
    WORKING_DIRECTORY "${LIBJXL_ROOT}"
    OUTPUT_VARIABLE LIBJXL_GIT_REV
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET)
  if(LIBJXL_GIT_REV STREQUAL "")
    set(LIBJXL_GIT_REV "unknown")
  endif()
endif()

# The repository-root VERSION file is the single source of truth for the
# version (shared by CMake, build.ps1, the CI workflow and tools/release.ps1).
file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/../VERSION" PLJXL_VERSION LIMIT_COUNT 1)
if(NOT PLJXL_VERSION MATCHES [=[^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$]=])
  message(FATAL_ERROR "Invalid or missing VERSION file: '${PLJXL_VERSION}'")
endif()

# Locate the static libraries produced by the libjxl build tree.
function(pljxl_find_lib out)
  find_library(${out}
    NAMES ${ARGN}
    HINTS
      "${LIBJXL_BUILD}/lib"
      "${LIBJXL_BUILD}/third_party/highway"
      "${LIBJXL_BUILD}/third_party/brotli"
    NO_DEFAULT_PATH)
  if(NOT ${out})
    message(FATAL_ERROR "Required libjxl library not found (${ARGN}) under ${LIBJXL_BUILD}")
  endif()
endfunction()

pljxl_find_lib(JXL_LIBRARY jxl jxl-static)
pljxl_find_lib(JXL_CMS_LIBRARY jxl_cms jxl_cms-static)
pljxl_find_lib(JXL_THREADS_LIBRARY jxl_threads jxl_threads-static)
pljxl_find_lib(HWY_LIBRARY hwy)
pljxl_find_lib(BROTLIENC_LIBRARY brotlienc)
pljxl_find_lib(BROTLIDEC_LIBRARY brotlidec)
pljxl_find_lib(BROTLICOMMON_LIBRARY brotlicommon)

# Canonical BSD-3-Clause common core vendored at a fixed commit. The snapshot
# and pin file are verified by build.ps1 before configuring.
add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/../common/pltools-common" "${CMAKE_CURRENT_BINARY_DIR}/pltools-common")

add_executable(pljxl WIN32
  src/main.cc
  src/win_decode.cc
  src/encode.cc
)

target_compile_definitions(pljxl PRIVATE
  UNICODE _UNICODE NOMINMAX WIN32_LEAN_AND_MEAN
  JXL_STATIC_DEFINE
  PLJXL_VERSION="${PLJXL_VERSION}"
  LIBJXL_GIT_REV="${LIBJXL_GIT_REV}"
)

target_compile_options(pljxl PRIVATE /W4 /utf-8 /permissive-)

target_include_directories(pljxl PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/src"
  "${LIBJXL_BUILD}/lib/include"   # jxl/encode.h, jxl/thread_parallel_runner.h, ...
)

target_link_libraries(pljxl PRIVATE
  plcommon
  "${JXL_LIBRARY}"
  "${JXL_CMS_LIBRARY}"
  "${JXL_THREADS_LIBRARY}"
  "${HWY_LIBRARY}"
  "${BROTLIENC_LIBRARY}"
  "${BROTLIDEC_LIBRARY}"
  "${BROTLICOMMON_LIBRARY}"
)

# Also copy the exe next to the build output for convenience.
add_custom_command(TARGET pljxl POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy_if_different
          "$<TARGET_FILE:pljxl>" "${CMAKE_CURRENT_BINARY_DIR}/pljxl.exe")

# Test helper used by tests/run_tests.py to inspect the generated JPEG XL
# files (original ICC profile, Exif box, codestream header). Not distributed.
add_executable(jxlprobe ../tests/jxl_probe.c)
target_compile_definitions(jxlprobe PRIVATE JXL_STATIC_DEFINE)
target_compile_options(jxlprobe PRIVATE /utf-8)
target_include_directories(jxlprobe PRIVATE "${LIBJXL_BUILD}/lib/include")
target_link_libraries(jxlprobe PRIVATE
  "${JXL_LIBRARY}"
  "${JXL_CMS_LIBRARY}"
  "${HWY_LIBRARY}"
  "${BROTLIENC_LIBRARY}"
  "${BROTLIDEC_LIBRARY}"
  "${BROTLICOMMON_LIBRARY}"
)
