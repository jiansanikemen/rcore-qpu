# 课程答辩演示流程

建议用约 7 分钟完成软件链路、策略选择、RTL 波形和验收边界四段。Linux 上已有工具链与 QEMU 时可实跑。普通教学电脑只需 Python 即可复查归档的真实 guest 轨迹，仿真波形也可离线打开。

## 1. 异步任务与真实中断

打开[架构图](report.md#2-系统设计与实现)。沿着提交、派发、IRQ 及回收指出 CPU 线程与 QPU 任务的两条状态线。补丁 QEMU 下的 guest 测试会确认提交后执行 CPU 工作，等待调用记录一次阻塞，设备 IRQ 触发一次唤醒，随后校对结果。

现场有已构建的补丁 QEMU 和隔离 Rust 时，先准备 [Linux 环境变量](reproduce.md#3-linux-上的-qemu-与-guest-完整复跑)，在仓库根目录运行：

```bash
bash course/tests/run-qpu-kernel.sh "$qp" "$run_dir/qpu.log" qpu
```

若现场采用归档证据，展示下面命令筛出的通过标记。表达为“真实 rCore guest 的已有运行记录”。该命令同样可读取本次现场日志。

```bash
grep -aE '^QPU PASS|^QPU_TESTS_PASSED' course/tests/kernel-evidence/qpu.log
```

PowerShell 可以使用：

```powershell
Select-String -Path course/tests/kernel-evidence/qpu.log -Pattern '^QPU PASS','^QPU_TESTS_PASSED' |
    ForEach-Object { $_.Line }
```

依次指出 `async submit, CPU work, blocked wait and PLIC wakeup`、`completion before wait`、`concurrent owner isolation` 以及 `timeout reset, next IRQ completed`。需要进一步说明阻塞与唤醒证据时，打开[测试源码](../../user/src/bin/qpu_test.rs)，给出 IRQ 完成、阻塞及唤醒计数的断言，以及真实设备屏蔽 IRQ 后的看门狗恢复。

## 2. 策略对比与独立复算

先展示[固定输入](../tests/kernel-ordering.json)，再展示[报告的派发顺序](report.md#31-固定轨迹的策略校验)。占位任务 31 建立共同的排队起点。FCFS 是 31→32→33→34，SJF 是 31→34→32→33，SJF+aging 是 31→32→33→34。任务 32 与 33 估时相同，SJF 保持实际接受顺序。aging 在派发点使用等待阈值。三种时序均来自真实 guest 的[原始记录](../tests/kernel-evidence/qpu.log)。

在仓库根目录现场执行分析入口：

```sh
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/sjf.jsonl
```

输出中的 `source` 为 `qemu`，该次窗口完成四项且溢出为零。分析器从实际接收事件独立复算每次选择，并检查任务终态、结果及回收。可用同一命令换为另外两份日志。[SJF 归档](../tests/kernel-evidence/sjf.jsonl) · [摘要](../tests/kernel-evidence/sjf.summary.json) · [三组复查命令](reproduce.md#2-离线复查)

## 3. 共享协议与 AXI 波形

展示 [QTest 输出](../qemu/evidence/qtest.log)的 `175 operations, 127 checks` 和 PLIC ACK 专项，通过[共享向量](../rtl/vectors.txt)中的写 START、推进时间、读 RESULT、确认电平和写 ACK 串起来。打开[AXI Icarus VCD](../rtl/evidence/axi-iverilog.vcd)，选取 `tb_qpu_axi_lite.dut.regs` 下的 `state`、`remaining`、`busy_cycles`、`pending` 与 `irq_o`。跟随一个任务从 BUSY 到 DONE，确认挂起及 IRQ 保持到 ACK。若现场无查看器，展示[AXI 仿真日志](../rtl/evidence/axi-simulation.log)中的正向检查与错值负控制。

```text
START → BUSY / remaining 递减 → DONE / pending=1 / IRQ=高
                                                 ↓
                                ACK → IDLE / pending=0 / IRQ=低
```

## 4. 研究结果与验收边界

以[验收矩阵](acceptance.md)收尾。原版 QEMU 有两次完整的原版 rCore 回归记录，修改后内核也通过原版 QEMU 的无设备和回归测试。QEMU 设备验证、rCore guest 及 RTL 仿真均有可追溯日志。固定轨迹用于核对派发。已归档的真实 guest 试跑可展示批量混合的平均等待差值及 D 组长短任务的延迟与拒绝代价，注明仅五个种子，正式扩展待归档。实体 FPGA 端到端尚未验收，说明 RISC-V 直连与 x86 PCIe 路径各自的 CPU 总线和 IRQ 条件。[原始回归汇总](toolchain.md) · [上板前置条件](fpga-hardware.md)
