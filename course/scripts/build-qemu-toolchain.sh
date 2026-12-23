#!/usr/bin/env bash
set -euo pipefail
umask 077

root=$(realpath "$1")
cd "$root"
mkdir -p logs tmp prefix
export TMPDIR="$root/tmp"
export PKG_CONFIG_PATH="$root/prefix/lib/pkgconfig"
exec > >(tee -a "$root/logs/qemu-build.log") 2>&1

printf '%s\n' \
    '6d200dec3740d9ec4ec8d1180e25779c00bc749f94278c8b9021f5534db223fc  downloads/pixman-0.40.0.tar.gz' \
    'f6b375c7951f728402798b0baabb2d86478ca53d44cedbefabbe1c46bf46f839  downloads/qemu-7.0.0.tar.xz' \
    | sha256sum -c

if [[ ! -d pixman-0.40.0 ]]; then
    nice -n 15 tar -xf downloads/pixman-0.40.0.tar.gz
fi
mkdir -p pixman-build
(
    cd pixman-build
    nice -n 15 ../pixman-0.40.0/configure --prefix="$root/prefix" --libdir="$root/prefix/lib"
    nice -n 15 make -j2
    nice -n 15 make -j2 install
)

if [[ ! -d qemu-7.0.0 ]]; then
    nice -n 15 tar -xf downloads/qemu-7.0.0.tar.xz
fi
mkdir -p qemu-build
(
    cd qemu-build
    nice -n 15 ../qemu-7.0.0/configure \
        --prefix="$root/prefix" \
        --target-list=riscv64-softmmu --meson=internal \
        --enable-fdt=internal --enable-slirp=internal \
        --disable-docs --disable-werror --disable-tools --disable-gtk --disable-sdl \
        --extra-ldflags="-Wl,-rpath,$root/prefix/lib"
    nice -n 15 make -j2
    nice -n 15 make -j2 install
)

pkg-config --modversion pixman-1
"$root/prefix/bin/qemu-system-riscv64" --version
ldd "$root/prefix/bin/qemu-system-riscv64"
