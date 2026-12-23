#!/usr/bin/env python3
"""Exercise the course QPU and SiFive PLIC on a patched QEMU 7.0.0 virt."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
from string import hexdigits
import subprocess
import tempfile
import time

BASE = 0x10009000
VERSION, STATUS, CONTROL, JOB_ID, EXEC_TICKS, SEED, RESULT, IRQ_STATUS, \
    ERROR_CODE, IRQ_ENABLE, BUSY_LO, BUSY_HI = range(0, 0x30, 4)
IDLE, BUSY, DONE, ERROR = range(4)
START, ACK, RESET = 1, 2, 4
TICK_NS = 1000
SOURCE = 12
PLIC = 0x0C000000
PRIORITY = PLIC + 4 * SOURCE
PENDING = PLIC + 0x1000
S_ENABLE = PLIC + 0x2080
S_THRESHOLD = PLIC + 0x201000
S_CLAIM = S_THRESHOLD + 4


def expect(label, actual, wanted):
    if actual != wanted:
        raise AssertionError(f"{label}: got {actual:#x}, expected {wanted:#x}")


def connect(path, process):
    deadline = time.monotonic() + 10
    conn = socket.socket(socket.AF_UNIX)
    conn.settimeout(10)
    try:
        while True:
            try:
                conn.connect(os.fspath(path))
                return conn
            except (FileNotFoundError, ConnectionRefusedError):
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)
    except BaseException:
        conn.close()
        raise


class Virt:
    def __init__(self, qtest, qmp):
        self.qtest = qtest
        self.qmp = qmp
        greeting = json.loads(qmp.readline())
        if "QMP" not in greeting:
            raise RuntimeError(f"Missing QMP greeting: {greeting}")
        self.qmp_cmd("qmp_capabilities")

    def qmp_cmd(self, command, event=None):
        self.qmp.write((json.dumps({"execute": command}) + "\n").encode())
        reply = False
        seen_event = event is None
        while not (reply and seen_event):
            line = self.qmp.readline()
            if not line:
                raise RuntimeError(f"QMP disconnected: {command}")
            obj = json.loads(line)
            if "error" in obj:
                raise RuntimeError(f"{command}: {obj['error']}")
            reply |= "return" in obj
            seen_event |= obj.get("event") == event

    def cmd(self, line):
        self.qtest.write((line + "\n").encode())
        reply = self.qtest.readline().decode().split()
        if not reply or reply[0] != "OK":
            raise RuntimeError(f"qtest {line!r}: {reply}")
        return int(reply[1], 0) if len(reply) > 1 else None

    def write(self, reg, value, width="l"):
        self.cmd(f"write{width} {BASE + reg:#x} {value:#x}")

    def check(self, reg, value, width="l"):
        expect(f"MMIO offset {reg:#04x}", self.cmd(
            f"read{width} {BASE + reg:#x}"), value)

    def plic(self, addr, value):
        self.cmd(f"writel {addr:#x} {value:#x}")

    def pending(self, asserted):
        pending = self.cmd(f"readl {PENDING:#x}")
        expect("PLIC pending bit 12", (pending >> SOURCE) & 1, int(asserted))

    def claim(self, source):
        expect("PLIC hart 0 S claim", self.cmd(f"readl {S_CLAIM:#x}"), source)

    def step(self, ns):
        self.cmd(f"clock_step {ns}")

    def start(self, job, ticks, seed):
        self.write(JOB_ID, job)
        self.write(EXEC_TICKS, ticks)
        self.write(SEED, seed)
        self.write(CONTROL, START)

    def cycles(self, value):
        self.check(BUSY_HI, value >> 32)
        self.check(BUSY_LO, value & 0xFFFFFFFF)
        self.check(BUSY_HI, value >> 32)


def read_vectors(path):
    vectors = []
    for line_no, line in enumerate(path.read_text(encoding="ascii").splitlines(), 1):
        fields = line.split()
        if not fields or fields[0].startswith("#"):
            continue
        where = f"{path}:{line_no}"
        if len(fields) != 3 or fields[0] not in {"P", "W", "R", "T", "I"}:
            raise ValueError(f"{where}: expected P, W, R, T or I and two operands")
        op, first, second = fields
        if any(len(word) > 8 or any(c not in hexdigits for c in word)
               for word in (first, second)):
            raise ValueError(f"{where}: expected unsigned 32-bit hex operands")
        addr, value = int(first, 16), int(second, 16)
        if (op in {"P", "T", "I"} and addr != 0 or
                op == "P" and value != 0 or op == "I" and value not in (0, 1)):
            raise ValueError(f"{where}: invalid {op} operands")
        if op in {"W", "R"} and addr > 0xFFC:
            raise ValueError(f"{where}: 32-bit MMIO access crosses the QPU page")
        vectors.append((where, op, addr, value))
    if not any(op in {"R", "I"} for _, op, _, _ in vectors):
        raise ValueError(f"{path}: no checks in vector file")
    return vectors


def replay_vectors(virt, vectors):
    checks = 0
    for where, op, addr, value in vectors:
        try:
            if op == "P":
                virt.qmp_cmd("system_reset", event="RESET")
            elif op == "W":
                virt.write(addr, value)
            elif op == "R":
                virt.check(addr, value)
                checks += 1
            elif op == "T":
                virt.step(value * TICK_NS)
            elif op == "I":
                # Without claiming on this fresh controller context, the
                # SiFive PLIC pending bit follows the QPU input line.
                virt.pending(value)
                checks += 1
        except (AssertionError, RuntimeError, OSError) as exc:
            raise RuntimeError(f"{where}: {op} {addr:x} {value:x}: {exc}") from exc
    return len(vectors), checks

def test(virt):
    v = virt
    v.check(VERSION, 0x00010000)
    for reg in (STATUS, CONTROL, JOB_ID, EXEC_TICKS, SEED, RESULT,
                IRQ_STATUS, ERROR_CODE, IRQ_ENABLE):
        v.check(reg, 0)
    v.cycles(0)
    v.plic(PRIORITY, 1)
    v.plic(S_ENABLE, 1 << SOURCE)
    v.plic(S_THRESHOLD, 0)
    v.claim(0)

    v.write(CONTROL, ACK)
    v.check(ERROR_CODE, 2)
    v.write(CONTROL, START | RESET)
    v.check(ERROR_CODE, 1)
    v.write(VERSION, 9)
    v.check(ERROR_CODE, 5)
    v.write(CONTROL, 0)
    v.check(ERROR_CODE, 1)
    v.check(0xFFC, 0)
    v.check(ERROR_CODE, 1)
    v.write(0x30, 9)
    v.check(ERROR_CODE, 5)
    for width in ("b", "w", "q"):
        v.write(CONTROL, 0)
        v.check(CONTROL, 0, width)
        v.check(ERROR_CODE, 1)
        v.write(CONTROL, START, width)
        v.check(ERROR_CODE, 5)
        v.check(STATUS, IDLE)
    v.write(CONTROL, 0)
    v.check(CONTROL + 1, 0)
    v.check(ERROR_CODE, 1)
    v.write(CONTROL + 1, START)
    v.check(ERROR_CODE, 5)
    v.check(VERSION, 0x00010000)
    v.pending(False)
    print("PASS invalid commands, offsets, widths and read-only writes")

    v.write(IRQ_ENABLE, 0xFFFFFFFE)
    v.check(IRQ_ENABLE, 0)
    v.start(0x11223344, 3, 0xDEADBEEF)
    v.check(STATUS, BUSY)
    v.check(ERROR_CODE, 0)
    v.cycles(0)
    v.step(2 * TICK_NS)
    v.cycles(2)
    v.step(TICK_NS - 1)
    v.check(STATUS, BUSY)
    v.cycles(2)
    v.write(CONTROL, START)
    v.write(JOB_ID, 77)
    v.write(EXEC_TICKS, 88)
    v.write(SEED, 99)
    v.check(ERROR_CODE, 2)
    v.check(EXEC_TICKS, 3)
    v.check(SEED, 0xDEADBEEF)
    v.check(JOB_ID, 0x11223344)
    v.check(RESULT, 0)
    v.check(IRQ_STATUS, 0)
    v.pending(False)
    v.step(1)
    v.check(STATUS, DONE)
    v.check(RESULT, 0xDEADBEEF ^ 0x11223344)
    v.check(ERROR_CODE, 2)
    v.check(IRQ_STATUS, 1)
    v.cycles(3)
    v.pending(False)
    v.claim(0)
    v.write(IRQ_ENABLE, 3)
    v.check(IRQ_ENABLE, 1)
    v.pending(True)
    v.write(IRQ_ENABLE, 0)
    v.check(IRQ_STATUS, 1)
    v.pending(False)
    v.write(IRQ_ENABLE, 1)
    v.pending(True)
    v.claim(SOURCE)
    v.write(CONTROL, START)
    v.check(STATUS, DONE)
    v.check(IRQ_STATUS, 1)
    v.write(CONTROL, ACK)
    v.plic(S_CLAIM, SOURCE)
    v.claim(0)
    v.pending(False)
    v.check(STATUS, IDLE)
    v.check(IRQ_STATUS, 0)
    v.check(ERROR_CODE, 0)
    v.check(RESULT, 0)
    v.check(JOB_ID, 0x11223344)
    v.check(EXEC_TICKS, 3)
    v.check(SEED, 0xDEADBEEF)
    v.cycles(3)
    print("PASS exact completion deadline, frozen parameters, level IRQ and PLIC ACK")

    v.start(42, 0, 7)
    v.check(STATUS, ERROR)
    v.check(ERROR_CODE, 3)
    v.check(JOB_ID, 42)
    v.check(RESULT, 0)
    v.check(IRQ_STATUS, 1)
    v.cycles(3)
    v.pending(True)
    v.claim(SOURCE)
    v.write(CONTROL, ACK)
    v.plic(S_CLAIM, SOURCE)
    v.claim(0)
    v.check(STATUS, IDLE)
    v.check(ERROR_CODE, 0)
    v.check(JOB_ID, 42)
    v.write(CONTROL, START)
    v.check(STATUS, ERROR)
    v.pending(True)
    v.write(CONTROL, RESET)
    v.pending(False)
    v.check(IRQ_ENABLE, 1)
    v.check(ERROR_CODE, 0)
    v.check(JOB_ID, 0)
    v.check(EXEC_TICKS, 0)
    v.check(SEED, 0)

    v.start(8, 4, 2)
    v.step(4 * TICK_NS - 1)
    v.cycles(6)
    v.write(CONTROL, RESET)
    v.step(10 * TICK_NS)
    v.check(STATUS, IDLE)
    v.check(IRQ_STATUS, 0)
    v.check(IRQ_ENABLE, 1)
    v.pending(False)
    v.cycles(6)
    print("PASS zero-delay error and RESET cancellation one ns before completion")

    v.start(3, 0xFFFFFFFF, 5)
    v.step(0xFFFFFFFF * TICK_NS)
    v.check(STATUS, DONE)
    v.check(RESULT, 6)
    v.cycles(0x100000005)
    v.claim(SOURCE)
    v.write(CONTROL, ACK)
    v.plic(S_CLAIM, SOURCE)
    v.claim(0)
    print("PASS maximum delay and BUSY counter carry into upper word")

    v.start(9, 5, 4)
    v.step(2 * TICK_NS)
    v.qmp_cmd("system_reset", event="RESET")
    v.step(10 * TICK_NS)
    v.check(STATUS, IDLE)
    v.check(IRQ_ENABLE, 0)
    v.check(IRQ_STATUS, 0)
    v.check(JOB_ID, 0)
    v.check(EXEC_TICKS, 0)
    v.check(SEED, 0)
    v.cycles(0)
    v.pending(False)
    print("PASS platform reset clears IRQ enable, timer and BUSY counter")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qemu", type=Path, help="patched qemu-system-riscv64")
    parser.add_argument(
        "--vectors", type=Path,
        default=Path(__file__).resolve().parent.parent / "rtl" / "vectors.txt",
        help="shared RTL vector file (default: course/rtl/vectors.txt)",
    )
    args = parser.parse_args()
    try:
        vectors = read_vectors(args.vectors)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    qemu = args.qemu.resolve(strict=True)
    subprocess.run([qemu, "--version"], check=True)
    with tempfile.TemporaryDirectory(prefix="qpu-") as temp:
        qtest, qmp, log = (Path(temp, name) for name in ("qt", "qm", "stderr"))
        with log.open("wb") as err, subprocess.Popen([
            qemu, "-machine", "virt,aia=none", "-accel", "qtest",
            "-smp", "1", "-m", "128M", "-bios", "none", "-display", "none",
            "-serial", "none", "-monitor", "none",
            "-qtest", f"unix:{qtest},server=on,wait=off",
            "-qmp", f"unix:{qmp},server=on,wait=off",
        ], stdin=subprocess.DEVNULL, stderr=err) as process:
            try:
                with ExitStack() as stack:
                    qt_conn = stack.enter_context(connect(qtest, process))
                    qm_conn = stack.enter_context(connect(qmp, process))
                    qt_stream = stack.enter_context(qt_conn.makefile("rwb", 0))
                    qm_stream = stack.enter_context(qm_conn.makefile("rwb", 0))
                    virt = Virt(qt_stream, qm_stream)
                    operations, checks = replay_vectors(virt, vectors)
                    print(f"PASS shared vectors: {operations} operations, {checks} checks")
                    virt.qmp_cmd("system_reset", event="RESET")
                    test(virt)
            except Exception:
                print(log.read_text(errors="replace"), flush=True)
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    main()
