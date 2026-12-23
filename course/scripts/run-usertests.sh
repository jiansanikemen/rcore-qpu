#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
source "$script_dir/toolchain-env.sh" "$1"
# By default use the snapshot of the specified upstream commit.
# A separate source tree can be supplied when running this regression after changes.
source_tree=$(realpath -e "${2:-$tc_root/baseline}")
target=riscv64gc-unknown-none-elf
kernel="target/$target/release/os.bin"
image="../user/target/$target/release/fs.img"
run_log=$(mktemp "$tc_root/logs/usertests.XXXXXX")
printf 'Log: %s\n' "$run_log"

# Keep the upstream virtio devices and bootloader. The guest can use its
# emulated network, with no host port forwarding and with network restricted.
args=(
    -machine virt -smp 1 -bios ../bootloader/rustsbi-qemu.bin
    -display none -serial stdio -monitor none
    -device "loader,file=$kernel,addr=0x80200000"
    -drive "file=$image,if=none,format=raw,id=x0"
    -device virtio-blk-device,drive=x0
    -device virtio-gpu-device
    -device virtio-keyboard-device
    -device virtio-mouse-device
    -device virtio-net-device,netdev=net0
    -netdev user,id=net0,restrict=on
)
cd "$source_tree/os"
# Preserve the host result alongside the serial log even if SSH disconnects.
set +e
timeout --kill-after=15s 20m nice -n 15 make -j1 run TEST=1 \
    "QEMU_ARGS=${args[*]}" </dev/null 2>&1 | tee "$run_log"
run_status=("${PIPESTATUS[@]}")
set -e
printf 'host_make_exit=%s\nlog_tee_exit=%s\n' "${run_status[@]}" >"$run_log.status"
if (( run_status[0] != 0 )); then
    exit "${run_status[0]}"
fi
if (( run_status[1] != 0 )); then
    exit "${run_status[1]}"
fi
grep -aFq 'Usertests passed!' "$run_log"
grep -aFq 'Idle process exit with exit_code 0' "$run_log"
printf 'usertests passed; logs saved to %s\n' "$run_log"
