#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(realpath "$1")
cd "$root"
mkdir -p logs tmp baseline mirrors
source "$script_dir/toolchain-env.sh" "$root"
exec > >(tee -a "$root/logs/rust-install.log") 2>&1

if [[ ! -x "$CARGO_HOME/bin/rustup" ]]; then
    (cd downloads && sha256sum -c rustup-init.sha256)
    chmod u+x downloads/rustup-init
    nice -n 15 downloads/rustup-init -y --no-modify-path \
        --profile minimal --default-toolchain none
fi

for dependency in virtio-drivers lose-net-stack; do
    mirror="$root/mirrors/$dependency.git"
    if [[ ! -d "$mirror" ]]; then
        git clone --bare "$root/downloads/$dependency.bundle" "$mirror"
    fi
done
test "$(git --git-dir=mirrors/virtio-drivers.git rev-parse 4ee80e5)" = \
    4ee80e50babd681869f428ee026167bc12dc6856
test "$(git --git-dir=mirrors/lose-net-stack.git rev-parse db42380)" = \
    db4238008f0bb97f0b82550ef949c9a32ead59d2

if [[ ! -f baseline/rust-toolchain.toml ]]; then
    nice -n 15 tar -xf downloads/baseline.tar.gz -C baseline
fi
# This upstream shell script is tracked with CRLF and dash requires LF.
sed -i 's/\r$//' baseline/os/scripts/qemu-ver-check.sh
cd baseline
if [[ $RUSTUP_TOOLCHAIN == stable ]]; then
    nice -n 15 rustup target add --toolchain stable riscv64gc-unknown-none-elf
    nice -n 15 rustup component add --toolchain stable rust-src llvm-tools-preview rustfmt clippy
else
    nice -n 15 rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal --no-self-update \
        --target riscv64gc-unknown-none-elf \
        --component rust-src,llvm-tools-preview,rustfmt,clippy
fi
rustc -Vv
cargo -V
rustup target list --installed
rustup component list --installed
nice -n 15 cargo install cargo-binutils --version '=0.3.3' --locked --jobs 2
rust-objcopy --version
rust-objdump --version
