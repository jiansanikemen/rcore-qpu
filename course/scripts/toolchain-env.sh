#!/usr/bin/env bash
# Source this file with the absolute path of the isolated toolchain directory.
tc_root=$(realpath "$1") || return
export RUSTUP_HOME="$tc_root/rustup"
export CARGO_HOME="$tc_root/cargo"
export TMPDIR="$tc_root/tmp"
export PATH="$tc_root/prefix/bin:$CARGO_HOME/bin:$PATH"
export PKG_CONFIG_PATH="$tc_root/prefix/lib/pkgconfig"
export CARGO_BUILD_JOBS=2
export CARGO_NET_GIT_FETCH_WITH_CLI=true
export GIT_CONFIG_COUNT=2
export GIT_CONFIG_KEY_0="url.file://$tc_root/mirrors/virtio-drivers.git.insteadOf"
export GIT_CONFIG_VALUE_0=https://github.com/rcore-os/virtio-drivers
export GIT_CONFIG_KEY_1="url.file://$tc_root/mirrors/lose-net-stack.git.insteadOf"
export GIT_CONFIG_VALUE_1=https://github.com/yfblock/lose-net-stack
# Reuse the initial stable installation if it is the recorded version.
export RUSTUP_TOOLCHAIN=1.100.1
if [[ $(rustc +stable --version 2>/dev/null) == "rustc 1.100.1 "* ]]; then
    export RUSTUP_TOOLCHAIN=stable
fi
