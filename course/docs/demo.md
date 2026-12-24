# 课程答辩演示流程

建议用约 7 分钟演示软件链路、策略选择、正式数据、RTL 波形与验收边界。Linux 上已有工具链与 QEMU 时可实跑。普通教学电脑只需 Python 即可复查归档的真实 guest 轨迹，仿真波形也可离线打开。

## 1. 异步任务与真实中断

打开[架构图](report.md#2-系统设计与实现)。沿着提交、派发、IRQ 及回收指出 CPU 线程与 QPU 任务的两条状态线。补丁 QEMU 下的 guest 测试会确认提交后执行 CPU 工作，等待调用记录一次阻塞，设备 IRQ 触发一次唤醒，随后校对结果。

现场有已构建的补丁 QEMU 和隔离 Rust 时，先准备 [Linux 环境变量](reproduce.md#3-linux-上的-qemu-与-guest-完整复跑)，在仓库根目录运行以下命令。

```bash
bash course/tests/run-qpu-kernel.sh "$qp" "$run_dir/qpu.log" qpu
```

若现场采用归档证据，展示下面命令筛出的通过标记。表达为“真实 rCore guest 的已有运行记录”。该命令同样可读取本次现场日志。

```bash
grep -aE '^QPU PASS|^QPU_TESTS_PASSED' course/tests/kernel-evidence/qpu.log
```

在 PowerShell 中可运行以下命令。

```powershell
Select-String -Path course/tests/kernel-evidence/qpu.log -Pattern '^QPU PASS','^QPU_TESTS_PASSED' |
    ForEach-Object { $_.Line }
```

依次指出 `async submit, CPU work, blocked wait and PLIC wakeup`、`completion before wait`、`concurrent owner isolation` 以及 `timeout reset, next IRQ completed`。需要进一步说明阻塞与唤醒证据时，打开[测试源码](../../user/src/bin/qpu_test.rs)，给出 IRQ 完成、阻塞及唤醒计数的断言，以及真实设备屏蔽 IRQ 后的看门狗恢复。

## 2. 策略对比与独立复算

先展示[固定输入](../tests/kernel-ordering.json)，再展示[报告的派发顺序](report.md#31-固定轨迹的策略校验)。占位任务 31 建立共同的排队起点。FCFS 是 31→32→33→34，SJF 是 31→34→32→33，SJF+aging 是 31→32→33→34。任务 32 与 33 估时相同，SJF 保持实际接受顺序。aging 在派发点使用等待阈值。三种时序均来自真实 guest 的[原始记录](../tests/kernel-evidence/qpu.log)。

在仓库根目录执行这条分析命令。

```sh
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/sjf.jsonl
```

输出中的 `source` 为 `qemu`，该次窗口完成四项且溢出为零。分析器从实际接收事件独立复算每次选择，并检查任务终态、结果及回收。可用同一命令换为另外两份日志。[SJF 归档](../tests/kernel-evidence/sjf.jsonl) · [摘要](../tests/kernel-evidence/sjf.summary.json) · [三组复查命令](reproduce.md#2-离线复查)

## 3. 正式数据与答辩解释

打开[长窗口图](../experiments/guest-formal-evidence/long-b-overview.svg)和[过载对照表](report.md#44-过载结果的接纳与尾部)。先交代 A–F 短矩阵为 920 会话、10 种子，B 80/20 长窗口为 192 会话，每档 16 个配对种子，四档每策略均超过 10,000 个窗口接纳后完成样本。其他短矩阵配置仍有尾部样本限制。[正式实验范围](../experiments/guest-formal.md)

- **问平均等待差是否说明过载时 SJF 更好。** 先看同一 ρ=1.20 的 16 个种子。每个种子求 SJF 和 FCFS 的平均等待，再相减。两种策略的种子平均等待是 38.91 和 38.75 ms，种子差的均值约 +0.16 ms，95% t 区间约 [−1.76, +2.08] ms，包含零。区间的自由度为 15。
- **问为什么 P99 变大。** 合池 P99 把所有窗口接纳且最终完成的作业周转时间放在一起排序，得到 SJF 255.46 ms、FCFS 121.43 ms。它衡量作业个体的尾部。前一个区间衡量种子级平均等待差。
- **问吞吐为何上涨。** 两侧各有 12,966 项在窗内提交，各有 1 项跨截止且无漏发。SJF 拒绝 1,784 项、FCFS 拒绝 2,754 项，截止完成为 11,011 对 10,053。两者最终完成队列分别为 11,182 和 10,212，清洁配对为 0。吞吐、接纳与尾部一起说明这次过载中的取舍。[过载原始结果](../experiments/guest-formal.md#b-长窗口结果)
- **问 aging 对谁有利。** 在 D 的 [10 种子短矩阵](report.md#42-短窗口结果与-aging)，20s0 aging 将长任务到截止未完成从 10 降到 0，与纯 SJF 相比多拒绝 141 项短任务，短任务平均等待由 3.79 升至 11.61 ms。这是持续注入、固定窗口与实际接纳共同作用下的观察。

可预先按[离线重算命令](reproduce.md#41-从归档重做统计和图)生成统计，用 `paired.json` 和 `pooled-tails.json` 分别回答上述两个统计问题。现场展示归档图或筛选后的数据，串口归档留作复现。

## 4. 共享协议与 AXI 波形

展示 [QTest 输出](../qemu/evidence/qtest.log)的 `175 operations, 127 checks` 和 PLIC ACK 专项，通过[共享向量](../rtl/vectors.txt)中的写 START、推进时间、读 RESULT、确认电平和写 ACK 串起来。打开[AXI Icarus VCD](../rtl/evidence/axi-iverilog.vcd)，选取 `tb_qpu_axi_lite.dut.regs` 下的 `state`、`remaining`、`busy_cycles`、`pending` 与 `irq_o`。跟随一个任务从 BUSY 到 DONE，确认挂起及 IRQ 保持到 ACK。若现场无查看器，展示[AXI 仿真日志](../rtl/evidence/axi-simulation.log)中的正向检查与错值负控制。

```text
START → BUSY / remaining 递减 → DONE / pending=1 / IRQ=高
                                                 ↓
                                ACK → IDLE / pending=0 / IRQ=低
```

## 5. 验收边界

以[验收矩阵](acceptance.md)收尾。原版 QEMU 有两次完整的原版 rCore 回归记录，修改后内核也通过原版 QEMU 的无设备和回归测试。QEMU 设备验证、rCore guest 及 RTL 仿真均有可追溯日志。U280 xclbin 已完成离线构建和时序核查。指出全芯片估算 37.348 W 低于总预算，原板卡模型的 Vccint_io 仍由 7.643 A 超出 5.000 A 预算，所以现场演示使用 QEMU 和 RTL。实体卡没有加载镜像，也没有运行真机 XRT smoke。QEMU guest 已验证 PLIC 中断唤醒，RTL 可在仿真中展示 IRQ 电平。U280 镜像的后续 x86 验收计划使用 PCIe/XRT 轮询和 ACK，由实际 RISC-V 执行 MMIO 并将 IRQ 送达 rCore 的路径仍需独立平台。项目执行的是可配置时延和确定性结果的 QPU 行为模型。[原始回归汇总](toolchain.md) · [U280 离线结果](../hardware/u280/README.md#离线构建结果) · [电源轨复核](../hardware/u280/power-review.md)
