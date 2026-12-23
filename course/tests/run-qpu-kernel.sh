#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 ]]; then
    echo "Usage: $0 QEMU LOG qpu|absent|usertests" >&2
    exit 2
fi

qemu=$(command -v "$1")
qemu=$(realpath "$qemu")
log=$(realpath -m "$2")
mode=$3
top=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
target=riscv64gc-unknown-none-elf
kernel="target/$target/release/os.bin"
image="../user/target/$target/release/fs.img"

case "$mode" in
    qpu) test_app=qpu; qpu_test=1; passed=QPU_TESTS_PASSED ;;
    absent) test_app=qpu; qpu_test=; passed=QPU_ABSENT_OK ;;
    usertests) test_app=1; qpu_test=; passed='Usertests passed!' ;;
    *) echo "Unknown test mode: $mode" >&2; exit 2 ;;
esac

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

cd "$top/os"
timeout --kill-after=15s 20m nice -n 15 make -j1 run "TEST=$test_app" \
    "QPU_TEST=$qpu_test" "QEMU_NAME=$qemu" "QEMU_ARGS=${args[*]}" \
    </dev/null 2>&1 | tee "$log"
grep -aFq "$passed" "$log"
grep -aFq 'Idle process exit with exit_code 0' "$log"
if [[ $mode == qpu ]]; then
    grep -aFq 'timeout reset, next IRQ completed' "$log"
fi
