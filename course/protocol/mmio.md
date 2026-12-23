# Course QPU device protocol v0.1

Owner: course project. Implements Proposal register table; this is the software-visible contract shared by QEMU and RTL, not a quantum simulator. All registers are 32-bit little-endian, aligned. Bus-specific base address, IRQ and frequency are platform parameters; QEMU task must confirm an unused virt MMIO region and PLIC source against QEMU 7.0.0 and provide the values before kernel integration.

| Offset | Name | Access/semantics |
|---|---|---|
| 0x00 | VERSION | RO 0x00010000 |
| 0x04 | STATUS | RO IDLE=0 BUSY=1 DONE=2 ERROR=3 |
| 0x08 | CONTROL | WO START=1 ACK=2 RESET=4; exactly one supported command |
| 0x0c | JOB_ID | RW staging in IDLE; active ID held while BUSY/DONE/ERROR |
| 0x10 | EXEC_TICKS | RW staging in IDLE, active delay held otherwise; positive 32-bit |
| 0x14 | SEED | RW staging in IDLE, active seed held otherwise |
| 0x18 | RESULT | RO active result, SEED XOR JOB_ID on success |
| 0x1c | IRQ_STATUS | RO bit0 pending completion/error |
| 0x20 | ERROR_CODE | RO 0 none, 1 bad command, 2 bad state, 3 bad delay, 4 execution fault (reserved for tests), 5 bad access |
| 0x24 | IRQ_ENABLE | RW bit0, allowed in any state |
| 0x28 | BUSY_CYCLES_LO | RO low 32 bits |
| 0x2c | BUSY_CYCLES_HI | RO high 32 bits |

- Platform reset clears everything, including 64-bit wrapping busy counter and IRQ enable.
- START in IDLE latches parameters, clears result/error/pending; positive ticks enters BUSY. One device tick advances busy counter exactly once, completion at EXEC_TICKS ticks after START. Done sets result and pending in same tick, holds terminal status until ACK. Zero ticks enters ERROR with code 3 and pending, no busy ticks.
- START while BUSY/DONE/ERROR, ACK outside DONE/ERROR, or write staging registers outside IDLE: leave active state/result/pending/ID intact and set protocol code 2. Unsupported CONTROL bits: code 1; invalid or RO writes: code 5. No completion IRQ caused by these protocol mistakes. READs of invalid offsets return 0; they do not mutate active state. Register adapter may separately report bus errors but must not corrupt device state.
- ACK in DONE/ERROR returns IDLE, clears pending, result and error; staging job/seed/ticks remain until overwritten. CONTROL RESET in any state returns IDLE, clears staging and active state, result, error and pending; retains IRQ_ENABLE and accumulated busy cycles. RESET wins over a simultaneous device tick; ordinary protocol errors do not cancel a tick. Platform reset wins over all.
- IRQ is level = IRQ_STATUS.bit0 AND IRQ_ENABLE.bit0. IRQ toggling enable does not clear pending. Software must read result/status/ID before ACK, then acknowledge interrupt controller. Counter read hi-lo-hi retry on rollover.
- Cross-backend test vectors must use logical device ticks, not host wall clock. QEMU virtual clock and RTL clock conversion documented separately. A test-only execution-fault hook is optional, but timeout/recovery must be tested at OS level. No hardware programming without allocated hardware permission.
