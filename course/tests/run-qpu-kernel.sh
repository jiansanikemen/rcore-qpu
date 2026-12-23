#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 && ! ( $# == 4 && $3 == qpu-bench ) ]]; then
    echo "Usage: $0 QEMU LOG qpu|absent|usertests, or $0 QEMU LOG qpu-bench TAPE" >&2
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
serial=stdio

case "$mode" in
    qpu) test_app=qpu; qpu_test=1; passed=QPU_TESTS_PASSED ;;
    qpu-bench)
        test_app=qpu-bench; qpu_test=1; passed=QPB_PASSED
        tape=$(realpath -e "${4:?missing workload tape}")
        test ! -e "$log" && test ! -e "$log.build"
        serial="file:$log"
        ;;
    absent) test_app=qpu; qpu_test=; passed=QPU_ABSENT_OK ;;
    usertests) test_app=1; qpu_test=; passed='Usertests passed!' ;;
    *) echo "Unknown test mode: $mode" >&2; exit 2 ;;
esac

args=(
    -machine virt -smp 1 -bios ../bootloader/rustsbi-qemu.bin
    -display none -serial "$serial" -monitor none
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
if [[ $mode == qpu-bench ]]; then
    # Keep raw serial bytes separate from the build output.
    export CARGO_BUILD_JOBS=2
    timeout --kill-after=15s 10m nice -n 15 make -j1 build "TEST=$test_app" \
        "QPU_TEST=$qpu_test" "QPU_TAPE=$tape" >"$log.build" 2>&1
    timeout --kill-after=15s 20m nice -n 15 "$qemu" "${args[@]}" </dev/null 2>>"$log.build"
else
    timeout --kill-after=15s 20m nice -n 15 make -j1 run "TEST=$test_app" \
        "QPU_TEST=$qpu_test" "QEMU_NAME=$qemu" "QEMU_ARGS=${args[*]}" \
        </dev/null 2>&1 | tee "$log"
fi
grep -aFq "$passed" "$log"
grep -aFq 'Idle process exit with exit_code 0' "$log"
if [[ $mode == qpu ]]; then
    grep -aFq 'timeout reset, next IRQ completed' "$log"
fi
