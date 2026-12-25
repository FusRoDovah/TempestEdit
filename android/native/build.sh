#!/usr/bin/env bash
# Builds Pillow, pillow-heif and pikepdf for Android, because nobody offers them, and takes PDFium for
# the emulator. The results are Python wheels in android/wheels. Runs in Git Bash on Windows:
#   ANDROID_NDK=E:/.../ndk/30.x WORK=/e/Dev/EditAndroid ./build.sh arm64-v8a
# WORK needs dl/ and src/ with the sources of versions.txt (fetch.sh), and a Python of the same
# version as in app/build.gradle with cmake, ninja and nanobind.
set -euo pipefail
ABI=$1
HERE=$(cd "$(dirname "$0")" && pwd -W)
W=$(cd "$WORK" && pwd -W)
PY=$W/tools/py313/Scripts/python.exe
export PATH="$WORK/tools/py313/Scripts:$PATH"
SRC=$W/src; OUT=$W/build/$ABI; PREFIX=$W/prefix/$ABI
PYTHON_INCLUDE=$SRC/py-$ABI/include/python3.13
PYTHON_LIBRARY=$SRC/py-$ABI/jniLibs/$ABI/libpython3.13.so
mkdir -p "$OUT" "$PREFIX"
JOBS=${JOBS:-8}

cmake_run() {  # name source options...
  local name=$1 source=$2; shift 2
  cmake -G Ninja -S "$source" -B "$OUT/$name" -Wno-dev \
    -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK/build/cmake/android.toolchain.cmake" -DANDROID_ABI=$ABI -DANDROID_PLATFORM=android-26 \
    -DANDROID_STL=c++_static -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_FIND_ROOT_PATH="$PREFIX" \
    -DCMAKE_PREFIX_PATH="$PREFIX" -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_C_FLAGS="-fPIC -ffile-prefix-map=$W=." -DCMAKE_CXX_FLAGS="-fPIC -ffile-prefix-map=$W=." \
    -DBUILD_SHARED_LIBS=OFF "$@" > "$OUT/$name.log" 2>&1 && cmake --build "$OUT/$name" -j "$JOBS" ${TARGET:+--target $TARGET} >> "$OUT/$name.log" 2>&1 \
    || { echo "FAILED $name"; grep -nE "rror" "$OUT/$name.log" | head -20; exit 1; }
}
library() {
  [ -f "$OUT/$1.done" ] && return
  cmake_run "$@"; cmake --install "$OUT/$1/${PART:-}" >> "$OUT/$1.log" 2>&1 || { tail -5 "$OUT/$1.log"; exit 1; }
  touch "$OUT/$1.done"; echo "$1"
}

library jpeg "$SRC/jpeg" -DENABLE_SHARED=OFF -DWITH_TURBOJPEG=OFF -DWITH_TOOLS=OFF -DWITH_TESTS=OFF $([ $ABI = x86_64 ] && echo -DWITH_SIMD=OFF)
library webp "$SRC/webp" -DWEBP_BUILD_{ANIM_UTILS,CWEBP,DWEBP,GIF2WEBP,IMG2WEBP,VWEBP,WEBPINFO,WEBPMUX,EXTRAS}=OFF
library lcms "$SRC/lcms" -DLCMS2_BUILD_{TOOLS,TESTS,JPGICC,TIFICC,TIFFICC}=OFF
library tiff "$SRC/tiff" -Dtiff-{tools,tests,contrib,docs,cxx,opengl}=OFF -D{lzma,zstd,webp,lerc,jbig,libdeflate}=OFF
library freetype "$SRC/freetype" -DFT_DISABLE_{BZIP2,PNG,HARFBUZZ,BROTLI}=ON
# With the detection of the processor: without it the library takes for granted what only the newest phones have, and the app crashes.
library aom "$SRC/aom" -DENABLE_{TESTS,TOOLS,EXAMPLES,DOCS,TESTDATA}=0 $([ $ABI = x86_64 ] && echo -DCONFIG_RUNTIME_CPU_DETECT=0 -DAOM_TARGET_CPU=generic || echo -DCONFIG_RUNTIME_CPU_DETECT=1 -DCMAKE_ASM_COMPILER="$ANDROID_NDK/toolchains/llvm/prebuilt/windows-x86_64/bin/clang.exe")
library avif "$SRC/avif" -DAVIF_CODEC_AOM=SYSTEM -DAVIF_LIBYUV=OFF -DAVIF_BUILD_{APPS,TESTS,EXAMPLES}=OFF -DAOM_INCLUDE_DIR="$PREFIX/include" -DAOM_LIBRARY="$PREFIX/lib/libaom.a"
library de265 "$SRC/de265" -DENABLE_{SDL,DECODER,ENCODER}=OFF
library heif "$SRC/heif" -DWITH_{EXAMPLES,GDK_PIXBUF,X265,KVAZAAR,UVG266,VVDEC,VVENC,DAV1D,AOM_DECODER,AOM_ENCODER,SvtEnc,RAV1E,JPEG_DECODER,JPEG_ENCODER,OpenJPEG_DECODER,OpenJPEG_ENCODER,OPENJPH_ENCODER,OpenH264_DECODER,X264}=OFF \
  -DWITH_LIBDE265=ON -DLIBDE265_INCLUDE_DIR="$PREFIX/include" -DLIBDE265_LIBRARY="$PREFIX/lib/libde265.a" -DBUILD_TESTING=OFF -DBUILD_DOCUMENTATION=OFF -DENABLE_PLUGIN_LOADING=OFF
TARGET=libqpdf PART=libqpdf library qpdf "$SRC/qpdf" -DBUILD_STATIC_LIBS=ON -DBUILD_DOC=OFF -DINSTALL_EXAMPLES=OFF -DUSE_IMPLICIT_CRYPTO=OFF -DREQUIRE_CRYPTO_NATIVE=ON \
  -DLIBJPEG_H_PATH="$PREFIX/include" -DLIBJPEG_LIB_PATH="$PREFIX/lib/libjpeg.a" -DZLIB_LIB_PATH=z

PILLOW=$SRC/pillow; HEIF=$SRC/pillow_heif; PIKEPDF=$SRC/pikepdf
cmake_run modules "$HERE" -DPILLOW="$PILLOW" -DHEIF="$HEIF" -DPREFIX="$PREFIX" -DPYTHON_INCLUDE="$PYTHON_INCLUDE" -DPYTHON_LIBRARY="$PYTHON_LIBRARY" \
  -DPILLOW_VERSION="$(sed -n 's/^pillow \([^ ]*\).*/\1/p' "$HERE/versions.txt")"
echo modules
cmake_run core "$PIKEPDF" -DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=BOTH -DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=BOTH -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=BOTH -Dnanobind_DIR="$("$PY" -m nanobind --cmake_dir | tr -d "\r")" -DPython_EXECUTABLE="$PY" -DPython_INCLUDE_DIR="$PYTHON_INCLUDE" -DPython_LIBRARY="$PYTHON_LIBRARY" \
  -DCMAKE_CXX_FLAGS="-fPIC -ffile-prefix-map=$W=. -I$PREFIX/include" -DCMAKE_CXX_STANDARD_LIBRARIES="$PREFIX/lib/libqpdf.a $PREFIX/lib/libjpeg.a $PYTHON_LIBRARY -lz -llog -latomic -lm" \
  -DCMAKE_MODULE_LINKER_FLAGS="-L$PREFIX/lib"
echo pikepdf
"$PY" "$HERE/wheels.py" "$ABI" "$W" "$ANDROID_NDK"
