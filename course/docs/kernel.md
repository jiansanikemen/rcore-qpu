# rCore QPU 内核接口和验收

QEMU `virt` 单核配置使用 0x1000_9000 的 4 KiB MMIO 页、PLIC 源 12 和 1 MHz 设备时钟。内核 MMIO 映射没有用户访问权限。只有在设备树的 `/soc/qpu@10009000` 节点声明 `rcore,course-qpu` 后才读取 VERSION。原版 QEMU 启动时设备不可用，提交返回 `ENODEV`。

## 用户态接口

应用从 `user_lib::qpu` 引入以下接口。固定宽度 ABI 定义在 [qpu_abi.rs](../../user/src/qpu_abi.rs)。

| 接口 | 成功结果 |
| --- | --- |
| `qpu_submit(&desc)` | 正整数句柄。内核复制描述符，排队成功后返回 |
| `qpu_query(handle)` | QUEUED、RUNNING、COMPLETED 或 FAILED |
| `qpu_wait(handle)` | COMPLETED 或 FAILED。未完成时阻塞线程 |
| `qpu_get_result(handle)` | 成功复制 `JobResult` 后回收；失败任务的 `error` 是负 errno |
| `qpu_configure(policy, threshold, capacity)` | 空设备时设置策略、mtime tick 阈值、等待队列容量 |
| `qpu_info()` | 时钟、设备和队列状态、BUSY 周期、确认完成 IRQ、复位、阻塞及唤醒计数 |
| `qpu_trace_start/read/stop` | 空设备时启动采样、读取一条记录、排空后结束 |

描述符须满足 n_qubits 1–64，depth 与 shots 各 1–2²⁰，estimated_ticks 为正 u32，actual_ticks 为 1–1,000,000 个设备 tick。actual_ticks 只用于 START 参数和看门狗预算。句柄低 8 位定位 Job 表槽位，高位保存本次接受的单调编号。同一编号也写入 JOB_ID，编号耗尽返回 `EOVERFLOW`。所有权按进程实例比较，fork 的子进程不能访问父进程的 Job。线程共享进程所有权；每个 Job 的终态结果只能被成功接收一次。

等待队列默认 16 个任务，可配置 1–32，另有一个设备运行槽。全局 64 个 Job 表项，每进程最多 16 个尚未回收的 Job。队列已满返回 `EAGAIN`，表项或每进程配额耗尽返回 `ENOSPC`。未就绪的结果返回 `EAGAIN`；格式或参数错误返回 `EINVAL`；无效或回收后句柄返回 `ESTALE`；针对另一进程当前句柄返回 `EPERM`。读写失败返回 `EFAULT`，结果未被回收。固定大小缓冲区允许跨页，内核验证整个范围的有效、用户和读写权限后才复制。

## 同步和恢复

- 同一个单核中断屏蔽临界区保护 Job 状态、等待者和设备运行槽。wait 在同一次借用内检查状态、登记当前线程并标记 Blocked，随后解除借用并切换。提前到达的完成会直接被 wait 看到，解除借用后及时到达的完成也能把已经标记 Blocked 的线程放回就绪队列。CPU 就绪队列仍采用原来的 FIFO。
- FCFS 选择最早接受的任务。SJF 先比较 estimated_ticks，再按接受顺序。Aging 在派发时优先选择等待超过或等于阈值的最早任务，其余按 SJF。比较使用记录的选取时间，事件中的 `queued` 是选取前等待任务数。
- IRQ 处理先检查 IRQ_STATUS，再读终态、JOB_ID、RESULT 和 ERROR_CODE。在 QPU ACK 和 I/O 屏障之后完成 PLIC claim。完成核对、状态公布、唤醒和下一次 START 在 PLIC complete 后进行。无挂起位的迟到中断只完成 PLIC，不向设备写 ACK。设备报告错误或 JOB_ID 不符时输出失败。
- 派发后将实际设备周期按 DTB 的 mtime 时钟向上取整换算，另加 50 ms。原 rCore 100 Hz 定时器检查截止时间，超时为 `ETIMEDOUT`。超时时关闭设备 IRQ、RESET 并核验 IDLE 与 IRQ_STATUS，再启用设备 IRQ。如果 PLIC 仍显示挂起，等待旧源确认再派发。复位或清除挂起失败时设备离线，已有排队 Job 失败。设备 RESET 保留 BUSY 累计计数。
- 进程退出或成功 exec 时释放该所有者的排队和已完成资源，运行任务继续占用硬件槽直到完成或超时。该任务释放时不会唤醒退出进程的线程。没有就绪线程时 CPU 执行 WFI。

## Linux 上运行

先启用有 RISC-V 目标的隔离 Rust 工具链。将 QEMU 路径替换为对应的 7.0.0 构建。每条命令独立保存构建和串口原始输出。

```bash
bash course/tests/run-qpu-kernel.sh /path/to/patched/qemu-system-riscv64 qpu.log qpu
bash course/tests/run-qpu-kernel.sh /path/to/original/qemu-system-riscv64 absent.log absent
bash course/tests/run-qpu-kernel.sh /path/to/original/qemu-system-riscv64 usertests.log usertests
```

QPU 模式从 `os/Makefile` 真实启动内核和补丁 QEMU。它通过 `TEST=qpu` 选择自测为 init 进程，并通过 `QPU_TEST=1` 启用专用测试入口。超时测试屏蔽下一项真实 QPU 任务的设备 IRQ，检查看门狗复位、其后任务的真实 PLIC IRQ 和 BUSY 计数。默认内核的测试调用返回 `ENOSYS`。常规应用等待使用 `qpu_wait`。

自测末尾的三组 `QPU_EVT` 可作为固定的队列选择实验输入。mtime 与设备时钟皆取实测配置；`units_per_tick` 为 mtime 频率除以 1 MHz。派发耗时在选择前后采样，ISR 耗时从确认源后的设备读到 PLIC complete 后发布终态，唤醒和串口格式化不计入。批次的 BUSY 周期是测量窗口内全部四项任务累计执行周期。队列日志缓冲上限 8192 条并保留独立的 END，溢出计数非零时分析器拒收。应用层 `QPU_WINDOW` 单独声明窗口 BUSY 周期，避免将收尾排空期计入利用率。

```bash
python3 course/tests/normalize-qpu-log.py course/tests/kernel-ordering.json qpu.log aging.jsonl \
  --policy aging --environment qemu-7.0.0-virt-single-hart
python3 course/experiments/experiment.py analyze course/tests/kernel-ordering.json aging.jsonl
```

原始串口文件用于核对时间、状态序列和过滤规则。固定测试批次覆盖 FCFS 顺序、SJF 同估时下的接受顺序、actual_ticks 与 estimated_ticks 逆序时的选择、以及超过 aging 阈值的最早任务优先。

## 实测验收记录

Linux 隔离环境使用 Rust 1.100.1、`riscv64gc-unknown-none-elf`、RustSBI 0.3.1 和 QEMU 7.0.0。验收的内核与用户程序来自 `7dc55df`。每次运行使用单 hart，保留 virtio 设备、关闭宿主网络转发。两份 QEMU 二进制 SHA-256 如下。

| QEMU | SHA-256 |
| --- | --- |
| 课程补丁 | `012f274d6ab861f8e7d8c675767b0b727f1160bc9be57785d662f691ed207561` |
| 原版 | `3518b56fdec3a70f25308448c79856dc7b321ef1ed14b4701d3a4fedf2d209d3` |

| 验收 | 结果 | 原始记录 |
| --- | --- | --- |
| 课程补丁 QEMU | rCore 识别 MMIO 与 IRQ 12；异步提交、阻塞和 IRQ 唤醒、早完成、权限、跨页与失败复制、代际、额度、退出清理、三种策略和超时恢复通过。宿主和 guest 退出码均为 0 | [qpu.log](../tests/kernel-evidence/qpu.log) |
| 原版 QEMU | `QPU_ABSENT_OK`，提交返回 `ENODEV`；宿主和 guest 退出码均为 0 | [absent.log](../tests/kernel-evidence/absent.log) |
| 原版 QEMU 上游回归 | 34 个正常用例和 9 个预期失败用例通过，宿主和 guest 退出码均为 0 | [usertests.log](../tests/kernel-evidence/usertests.log) |

固定轨迹中的四个任务在各策略下均完成及回收。三个日志通过 `experiment.py analyze`，QEMU 设备 BUSY 计数均为 185,500，0.5 秒窗口的利用率为 37.1%。主机 mtime 为 10 MHz、设备为 1 MHz，老化阈值为 500,000 mtime tick，即 50 ms。

| 策略 | 实际派发顺序 | 分析器输入和输出 |
| --- | --- | --- |
| FCFS | 31 → 32 → 33 → 34 | [JSONL](../tests/kernel-evidence/fcfs.jsonl) · [统计](../tests/kernel-evidence/fcfs.summary.json) |
| SJF | 31 → 34 → 32 → 33 | [JSONL](../tests/kernel-evidence/sjf.jsonl) · [统计](../tests/kernel-evidence/sjf.summary.json) |
| SJF+aging | 31 → 32 → 33 → 34 | [JSONL](../tests/kernel-evidence/aging.jsonl) · [统计](../tests/kernel-evidence/aging.summary.json) |

其中任务 32 和 33 的估时相同，33 的实际执行时间更短，SJF 仍先派发 32。该固定批次验证队列选择和事件格式。样本仅含每种策略一次固定批次，不能支持关于一般负载或统计显著性的结论。超时测试验证真实设备复位与紧随其后的真实 IRQ，QEMU PLIC 会随设备中断线撤销尚未 claim 的挂起，因而该测试没有在复位后独立强制触发迟到 IRQ。实体 FPGA 未用于这些验收。

固定种子、多负载的 G4 guest 回放、窗口采样和策略比较见 [rCore QPU 负载回放](../experiments/guest.md)。
