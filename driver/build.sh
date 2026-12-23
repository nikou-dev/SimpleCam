#!/usr/bin/env bash
# Cross-compile on Linux/WSL: apt install g++-mingw-w64
set -e
cd "$(dirname "$0")"
F="-std=c++14 -O3 -Wall -Wextra -Wno-unused-parameter -static -s -DUNICODE -D_WIN32_WINNT=0x0A00"
L="-lstrmiids -lole32 -loleaut32 -luuid -luser32 -ladvapi32"
for a in "x64 x86_64" "x86 i686"; do
  set -- $a
  mkdir -p bin/$1
  C=$2-w64-mingw32-g++-posix
  $C $F -shared -Wl,--enable-stdcall-fixup src/simplecam.cpp src/simplecam.def -o bin/$1/simplecam.dll $L
  $C $F src/check_camera.cpp -o bin/$1/check_camera.exe $L
done
