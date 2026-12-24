# 面向 FPGA-QPU 异构加速器的 rCore 操作系统支持与调度机制

## 摘要

本项目在 rCore-Tutorial-v3 上实现了单设备、单执行槽、不可抢占的 QPU 任务调度。用户进程异步提交任务，可继续执行 CPU 工作，再阻塞等待并回收结果。补丁版 QEMU 通过虚拟 MMIO 和 PLIC 完成了从提交到中断唤醒的端到端验证。QEMU 设备和 FPGA QPU Emulator 的 RTL 核心通过同一组协议向量，AXI4-Lite 从端另经两套模拟器验证。三种调度策略通过固定派发轨迹校验。正式 QEMU guest 实验完成了 A–F 十种子矩阵及 B 80/20 四档长窗口。结果呈现平均等待、拒绝和尾部之间的取舍。实体 FPGA 端到端验收未完成。

## 1. 研究目标与假设

G1 实现 rCore 设备抽象、异步接口与 Job 生命周期。G2 在 QEMU 与 FPGA QPU Emulator 上复用 MMIO/IRQ 协议。G3 在同一队列上实现 FCFS、SJF 和 SJF+aging，比较延迟和公平性。G4 提供可重复的负载、日志与分析流程。逐项验收见[验收矩阵](acceptance.md)。

- **H1** 混合长短任务、队列有竞争且估时较准时，SJF 类策略可能降低平均等待及周转时间。同长度、低负载或长任务已在运行时，收益可能有限。
- **H2** 持续短任务到达时，阈值式 aging 可能减少长任务的最大等待和截止未完成比例，同时增加短任务延迟。效果需按阈值与负载比较。
- **H3** 共享协议应使两后端产生一致的合法状态转换和确定性结果。极短任务可能受提交、调度与中断开销影响，需要同一后端内的计时与短任务负载验证。

设备用可配置服务时长抽象执行过程，以 `SEED XOR JOB_ID` 校对参数锁存和完成归属。研究范围为受控单槽作业调度，量子电路执行、量子态保持、DMA、设备分区及硬件并行均超出原型范围。[共享协议](../protocol/mmio.md)

## 2. 系统设计与实现

```text
用户进程
  submit → 内核验证并入队 → 设备空闲时选择 Job → 写参数并 START
                                                        ↓
  get_result ← wait 返回 ← 内核发布终态并唤醒 ← PLIC ← QPU 完成电平
```

**任务管理。** `qpu_submit` 验证并复制描述符，分配带代际的进程私有句柄。状态路径为 QUEUED → RUNNING → COMPLETED/FAILED → REAPED。排队任务亦可因清理或设备离线而终止。`qpu_query` 直接返回状态。`qpu_wait` 的状态检查、登记等待者和标记阻塞位于同一单核临界区，提前完成时直接返回。`qpu_get_result` 成功复制后回收，复制失败可重试。退出或成功 exec 时释放排队及终态 Job，运行孤儿由完成路径或看门狗收尾。默认等待队列容量 16，可配置 1–32，设备运行槽独立。全局 64 个 Job 表项，每进程未回收 Job 上限 16。完成但未回收的结果仍占配额。[内核接口与配置](kernel.md) · [任务管理源码](../../os/src/qpu/mod.rs) · [用户 ABI](../../user/src/qpu_abi.rs)

**调度。** CPU 就绪队列继续采用 rCore FIFO。QPU 空闲时在有界队列中线性选择。FCFS 按接受顺序，SJF 先比较 `estimated_ticks`，同值按接受顺序。SJF+aging 优先在等待达到阈值的任务中选最早接受者，否则执行 SJF。达到阈值后仍需等待当前运行任务结束，在有限队列、有限服务时长和设备正常推进条件下，后到短任务不能继续无限插队。`actual_ticks` 在派发时配置设备延迟并参与看门狗预算。基准使用受控轨迹约束两种时长的角色，这属于实验设计。[内核调度与恢复](kernel.md)

**完成及恢复。** 设备接收 START 时锁存参数，状态进入 BUSY，延迟计数结束后公布 RESULT 和挂起位，电平由挂起位与 IRQ 使能共同决定。驱动读取终态、JOB_ID、RESULT 和 ERROR_CODE，写设备 ACK，执行 I/O 屏障并完成 PLIC 应答，再发布 Job 终态、唤醒等待者和派发下一项。无挂起位的迟到中断仅应答中断控制器。看门狗将实际设备时长换算为主机 tick 并加通知裕量，超时后关闭设备中断、RESET、验证状态及清理挂起源，复位失败则使设备离线并显式终止待处理任务。[驱动源码](../../os/src/qpu/mmio.rs) · [同步与恢复说明](kernel.md)

**共享设备接口。** 寄存器为小端、32 位、4 字节对齐。偏移从 VERSION `0x00` 到 BUSY 高位 `0x2c`。BUSY 的重复 START 记录错误，保留在运行任务。普通 RESET 清除任务状态并保留累计 BUSY 周期和 IRQ 使能，平台复位清除二者。软件使用高位、低位、高位的顺序读取计数器。补丁 QEMU 以虚拟时间定时器推进，默认 PLIC 的单核 `virt` 上映射 `0x1000_9000` 的 4 KiB 页，PLIC 源 12，设备时钟 1 MHz。rCore 先检查设备树节点兼容串和映射，再探测协议版本。AXI4-Lite 从端使用相对偏移，支持 AW/W 独立握手、B/R 响应背压和完整字节选通检查，`tick_i` 同步于接口时钟。[协议](../protocol/mmio.md) · [设备树记录](../qemu/evidence/qpu-dtb-check.log) · [AXI4-Lite 实现](../rtl/qpu_axi_lite.sv)

## 3. 正确性与实测证据

| 验证层级 | 已观察结果 | 原始依据 |
| --- | --- | --- |
| 原版 rCore，原版 QEMU | 首次通过及离线复跑各 43 例，均为 34 例正常退出和 9 例预期异常退出。两次均有测试通过标记和 init 退出码 0，离线复跑另保存宿主退出状态。 | [首次](toolchain-evidence/usertests-first-pass.log) · [离线](toolchain-evidence/usertests-offline.log) · [状态](toolchain-evidence/usertests-offline.status) |
| 补丁 QEMU，设备层 QTest | 175 条共享操作中的 127 项检查通过，专项覆盖非法访问、精确完成边界、IRQ 保持及 ACK、复位取消与计数进位。hart 0 的 S 模式 claim 源 12，设备 ACK 后 complete，再次 claim 返回 0。 | [QTest](../qemu/evidence/qtest.log) · [平台记录](qemu-validation.md) |
| rCore guest，补丁 QEMU | 异步提交后执行 CPU 工作、阻塞及 PLIC 唤醒、提前完成、跨页复制及失败重试、代际、跨进程隔离、队列与未回收配额、退出清理和三策略通过。测试屏蔽真实设备 IRQ，触发超时复位，随后任务通过真实 IRQ 完成。 | [guest 串口](../tests/kernel-evidence/qpu.log) · [自测源码](../../user/src/bin/qpu_test.rs) |
| 修改后 rCore，原版 QEMU | 无设备分支报告 `QPU_ABSENT_OK`，提交返回 `ENODEV`。上游回归另跑 43 例，34 例正常、9 例预期异常。 | [无设备](../tests/kernel-evidence/absent.log) · [修改后回归](../tests/kernel-evidence/usertests.log) |
| RTL 寄存器仿真 | Icarus、Verilator 各通过 175 条操作中的 127 项检查。Icarus 另有 26 项边沿与选通检查、8 项进位与回绕检查。改错一项 RESULT 后两套入口均失败。 | [仿真日志](../rtl/evidence/simulation.log) · [负控制](../rtl/evidence/wrong-result.log) · [Icarus VCD](../rtl/evidence/iverilog.vcd) · [Verilator VCD](../rtl/evidence/verilator.vcd) |
| RTL AXI4-Lite 仿真 | 两套模拟器各通过 175 条操作中的 495 项总线与寄存器检查，以及 121 项接口专项检查。错值负控制均在预期读响应失败。 | [AXI 日志](../rtl/evidence/axi-simulation.log) · [Icarus VCD](../rtl/evidence/axi-iverilog.vcd) · [Verilator VCD](../rtl/evidence/axi-verilator.vcd) |
| Python 参考调度 | Windows 记录中 11 项单元测试通过。开环生成、单槽选择、事件校验和同种子配对在逻辑时间模型上复跑。 | [运行日志](../experiments/evidence/windows-reference.log) · [参考模型](../experiments/README.md) |

当前正常路径与看门狗恢复已有真实 guest 证据。复位后的独立迟到 IRQ 注入、多等待者竞争、不可恢复设备离线故障的独立端到端验收仍缺。设备故障码 4 为保留能力。详见[验收矩阵](acceptance.md)和[内核验收边界](kernel.md)。

### 3.1 固定轨迹的策略校验

先启动占位任务 31，共用轨迹的其余三项随后排队。任务 32 与 33 的估时相同，33 的实际服务时长更短。SJF 仍先选更早接受的 32。aging 达阈值后按接受顺序选择长任务。[固定输入](../tests/kernel-ordering.json) · [原始串口](../tests/kernel-evidence/qpu.log)

| 策略 | 真实 guest 派发顺序 | 已完成并回收 | 证据 |
| --- | --- | ---: | --- |
| FCFS | 31 → 32 → 33 → 34 | 4 | [事件](../tests/kernel-evidence/fcfs.jsonl) · [摘要](../tests/kernel-evidence/fcfs.summary.json) |
| SJF | 31 → 34 → 32 → 33 | 4 | [事件](../tests/kernel-evidence/sjf.jsonl) · [摘要](../tests/kernel-evidence/sjf.summary.json) |
| SJF+aging | 31 → 32 → 33 → 34 | 4 | [事件](../tests/kernel-evidence/aging.jsonl) · [摘要](../tests/kernel-evidence/aging.summary.json) |

三次的测量窗均为 0.5 s，BUSY 计数均为 185,500 周期，在 1 MHz 下对应 37.1% 的窗口利用率。guest mtime 为 10 MHz，aging 阈值 500,000 mtime tick，即 50 ms。每种策略仅一个四任务批次，结果用于核对行为和事件采集，H1 与 H2 仍需正式负载。[固定实验输入](../tests/kernel-ordering.json) · [三批次验收](kernel.md)

## 4. 正式 QEMU guest 调度实验

以 FCFS 为基线，SJF 用于观察长度排序，SJF+aging 用于比较等待阈值。同一配置保持单 hart、单槽、同一 QEMU 与内核二进制、相同队列上限和同种子轨迹，按种子轮换策略顺序。guest 开环回放预生成的计划到达，分析器保留实际接收时刻，并根据当时队列复算每次选择。设备时钟为 1 MHz，guest mtime 为 10 MHz。短任务基准 s0 为 1,024 µs，长任务为 20s0。等待容量为 12，独立执行槽为 1，常用 aging 为 20s0，D 组另比较 5s0、100s0。短窗口与长窗口各自分析。[负载与环境](../experiments/guest.md) · [正式运行记录](../experiments/guest-formal.md) · [长窗口来源](../experiments/guest-formal-evidence/long-b-provenance.json)

### 4.1 指标与样本

| 组 | 设计 |
| --- | --- |
| A 同长度 | 指数到达，低负载与有排队负载，观察同长度下的策略差异 |
| B 长短混合 | 80/20 和 50/50，包含批量入队后放行与开环在线到达，另对在线 80/20 做四档独立长窗口 |
| C 突发 | 1、4、8 个提交者，以真实调度时序发出 6、12、24 项，观察容量与拒绝 |
| D 饥饿压力 | 占位任务建立积压，持续送入短任务到截止后排空，比较三个 aging 阈值 |
| E 估时误差 | 保留实际时长和计划到达，比较准确估时、±25%、±50% 和系统性低估 |
| F 短任务边界 | 将短服务时长缩至 1,024、256、64、16 µs，比较 syscall、队列选择和 ISR 计时 |

`a` 为接受入队，`d` 为选择派发，`c` 为内核发布完成，`u` 为结果成功复制。等待 W=d−a，周转 T=c−a，用户可见延迟为 u−a，slowdown 为 T 除以配置服务时长。拒绝、漏发、晚到和截止积压单独统计。吞吐含窗口内完成的热身请求，截止完成数则限窗口接纳队列。设备 BUSY 利用率由窗口两端实际快照的周期差和时间跨度计算。对尾部统计，将测量窗内接纳且排空后完成的请求逐项汇入同一配置、策略的样本池，再取经验 P95/P99。D 的占位任务单列。配对统计先对每个种子单独求策略差，再按种子计算均值、样本标准差和双侧 95% t 区间。清洁配对要求两侧均无拒绝、漏发、失败、复位，且测量窗接纳集合与计划集合相同。[采集与统计说明](../experiments/guest.md#指标选择) · [正式合池口径](../experiments/guest-formal.md#设计和复现)

| 实验集合 | 样本与运行结果 |
| --- | --- |
| A–F 短窗口 | 30 配置，种子 1–10，920 会话。共实际提交 54,746 项，拒绝 3,230 项，完成 IRQ 51,516 次，81 项漏发，10 项提交跨截止。无日志溢出、复位、失败或排空后残留。单配置单策略最多有 3,207 个窗口接纳后完成样本。 |
| B 80/20 长窗口 | ρ=0.30、0.70、0.95、1.20，每档种子 11–26，独立开机，总计 192 会话。共实际提交 156,429 项，拒绝 10,417 项，完成 IRQ 146,012 次，6 项提交跨截止，无漏发、失败、复位、溢出或排空后残留。四次 QEMU 与 guest 均退出 0。计划窗口依次为 13.435、5.757、4.242、3.359 s。 |

短矩阵的原版 guest 在长轨迹首次尝试时堆分配失败，调整为 guest 私有静态输入缓冲后完成复跑。四档输入轨迹的 tape 哈希、内核和 QEMU 二进制与失败尝试保持一致。Proposal 的每配置 10 种子要求在短矩阵达到。每策略 10,000 个完成样本仅在 B 80/20 的四档长窗口达到。D 每策略只有 10 项被跟踪的长任务，其他短窗口及分任务类别也有尾部样本局限。[短矩阵](../experiments/guest-formal.md#af-短窗口矩阵) · [失败首轮与修复](../experiments/guest-formal.md#长窗口输入容量) · [运行来源](../experiments/guest-formal-evidence/long-b-provenance.json)

### 4.2 短窗口结果与 aging

**H1 同长度、长短混合与估时。** A 的低负载同长度组在 10 对清洁种子中 SJF 减 FCFS 平均等待为 +0.001 ms，95% 区间 [−0.004, +0.005] ms。B 的 80/20 和 50/50 批量组各有 10 对清洁种子，SJF 分别少等 20.02、26.25 ms。在线 80/20 短窗口中，ρ=0.70 的 8 对清洁种子差值为 −4.29 ms，区间 [−6.51, −2.08] ms。ρ=0.95 及过载应同时查看尾部和接纳。E 的独立误差仍将长短估时分开，系统性低估将长任务估时排在短任务之前，全样本平均等待差变为 +6.34 ms，区间 [+0.53, +12.15] ms，且仅有 1 对清洁种子。这些结果支持按负载与估时条件解读 H1。[短矩阵配对](../experiments/guest-formal-evidence/matrix-paired.json.gz) · [短矩阵合池尾部](../experiments/guest-formal-evidence/matrix-pooled-tails.json.gz)

**H2 长任务与短任务代价。** D 的每行使用相同设计的 10 个种子。等待为先在各会话按任务类别求均值，再对 10 个会话取均值。计数字段为 10 个窗口的合计。

| 策略 | 长任务平均等待（ms） | 短任务平均等待（ms） | 截止未完成（长 / 短） | 短任务拒绝 |
| --- | ---: | ---: | ---: | ---: |
| FCFS | 1.05 | 13.37 | 0 / 121 | 139 |
| SJF | 134.40 | 3.79 | 10 / 67 | 0 |
| SJF+aging 5s0 | 5.36 | 12.97 | 0 / 122 | 139 |
| SJF+aging 20s0 | 21.23 | 11.61 | 0 / 121 | 141 |
| SJF+aging 100s0 | 103.07 | 6.08 | 0 / 120 | 142 |

20s0 相对纯 SJF 的长任务平均等待差为 −113.17 ms，种子级 95% 区间 [−113.39, −112.94] ms，清洁配对 0。阈值较低时，短任务等待上升。三个阈值均让本次窗口内的长任务按期完成，并伴随短任务拒绝。D 使用固定注入脚本，长任务在本次有限窗口的观察说明了延迟与接纳的取舍。[D 会话表](../experiments/guest-formal-evidence/matrix-sessions.csv) · [短窗口图](../experiments/guest-formal-evidence/matrix-overview.svg)

**突发与短任务。** C 的 270 次回放中，6 项和 12 项突发均无拒绝。24 项突发中 1、4、8 提交者的拒绝数分别为 9–11、9–10、4–9 项，多进程组实际到达相对计划的最大偏移为 9.50 ms。F 的 16 µs 短服务组中，FCFS、SJF、SJF+aging 的 submit P95 在种子间平均为 21.0、22.1、22.0 µs，伴随 81 项漏发和 9 项跨截止。提交耗时与短服务处于相近量级，观察到的等待同时受实际到达与排序影响。采样覆盖提交、选择、ISR，设备完成到 ISR 入口的独立通知延迟和 CPU 轮询占用未测。H3 的共享状态转换已有 QEMU 与 RTL 证据，实体 FPGA 的时延与 rCore 联动需独立验证。[C–F 结果](../experiments/guest-formal.md#af-短窗口矩阵) · [C/F 会话字段](../experiments/guest-formal-evidence/matrix-sessions.csv)

### 4.3 B 80/20 长窗口结果

每档 16 个独立配对种子。各策略单元格为窗口接纳后最终完成数，以及同一批样本的合池周转 P95/P99（ms）。SJF 减 FCFS 的平均等待差来自 16 个种子差，自由度为 15。括号为双侧 95% t 区间（ms）。最后一列为两策略的清洁配对数。

| 目标 ρ | FCFS 完成数 · P95/P99 | SJF 完成数 · P95/P99 | Aging 20s0 完成数 · P95/P99 | SJF − FCFS 平均等待 | 清洁配对数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.30 | 12,930 · 30.74 / 46.65 | 12,930 · 22.12 / 41.98 | 12,930 · 27.04 / 44.70 | −0.86 [−1.05, −0.67] | 16 |
| 0.70 | 12,708 · 69.49 / 101.07 | 12,943 · 56.23 / 109.81 | 12,714 · 69.36 / 100.79 | −7.40 [−8.41, −6.39] | 0 |
| 0.95 | 11,788 · 86.78 / 111.37 | 12,673 · 138.82 / 217.41 | 11,786 · 87.86 / 117.50 | −5.92 [−7.71, −4.12] | 0 |
| 1.20 | 10,212 · 95.22 / 121.43 | 11,182 · 219.09 / 255.46 | 10,185 · 100.28 / 124.57 | +0.16 [−1.76, +2.08] | 0 |

过载档区间沿用归档正文的显示，原始配对数据端点约为 −1.763 和 +2.085 ms。ρ=0.30 有清洁样本，等待差与合池尾部均可结合相同的接纳集合解读。ρ≥0.70 的长窗口无清洁策略配对，延迟分布随策略和接纳任务构成变化。ρ=0.95 的 SJF 平均等待降低，合池周转 P99 同时升高。低负载和过载的结果约束了 H1 在在线回放中的适用范围。[长窗口统计](../experiments/guest-formal.md#b-长窗口结果) · [种子配对](../experiments/guest-formal-evidence/long-b-paired.json.gz) · [合池尾部](../experiments/guest-formal-evidence/long-b-pooled-tails.json.gz)

![B 80/20 四档长窗口的合池周转 P99 与长任务等待 P99](../experiments/guest-formal-evidence/long-b-overview.svg)

### 4.4 过载结果的接纳与尾部

ρ=1.20 每种策略计划窗内到达 12,967 项，窗内实际提交 12,966 项，各有 1 项跨截止且无漏发。先比较同一批计划请求的接纳，再读完成样本的延迟。表内截止完成与待排空来自窗口接纳队列。

| 策略 | 窗内拒绝 | 窗内接纳并最终完成 | 截止已完成 | 截止待排空 | 种子平均等待（ms） | 合池周转 P99（ms） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| FCFS | 2,754 | 10,212 | 10,053 | 159 | 38.75 | 121.43 |
| SJF | 1,784 | 11,182 | 11,011 | 171 | 38.91 | 255.46 |
| SJF+aging 20s0 | 2,781 | 10,185 | 10,042 | 143 | 37.21 | 124.57 |

SJF 较 FCFS 多接纳 970 项，平均等待差 +0.16 ms 的种子级区间跨过零。合池周转 P99 同期增加 134.03 ms，反映所接纳并完成的任务中尾部变长。平均吞吐依表中策略顺序为 187.96、205.60、187.57 项/s，BUSY 利用率为 92.09%、97.46%、92.10%。三种策略接纳集合不同，吞吐、拒绝、积压与完成后尾部需要一起报告。答辩时可先展示每条种子的两组等待均值相减，再展示把完成作业放在一起后排序取 P99 的过程。置信区间的输入是 16 个种子差，合池 P99 的输入是完成任务的逐项周转时间。[过载串口](../experiments/guest-formal-evidence/long-b-1.2.serial.gz) · [逐会话表](../experiments/guest-formal-evidence/long-b-sessions.csv) · [过载数据解释](../experiments/guest-formal.md#b-长窗口结果)

## 5. FPGA 集成与边界

共享 RTL 寄存器核心和 AXI4-Lite 从端已通过两套模拟器验收。另在 Vivado/Vitis 2022.2 上完成 Alveo U280 的离线构建，仓库保留封装、构建脚本、宿主测试源码和报告摘录，原 xclbin 与完整工具输出保留在服务器构建目录。[共享 AXI 仿真](../rtl/evidence/axi-simulation.log) · [U280 构建与复现](../hardware/u280/README.md) · [链接与布线证据](../hardware/u280/linked-build-evidence.log)

| U280 离线核查 | 结果 |
| --- | --- |
| xclbin 产物 | 45,676,060 字节，SHA-256 `6bb58944165a276f1d7a817caa1598bf3d3802e031a258d3f8b5a184308a7417` |
| 全设计布线 | WNS +0.016 ns，WHS +0.006 ns，布线错误 0 |
| QPU CU | 布线后 100 MHz 时钟，每 100 拍生成一次逻辑 tick，对应 1 MHz。323 LUT、322 FF、0 BRAM、0 DSP |
| DRC 单项 | 重新打开同一 routed checkpoint，独立检查 HDPR-5，严重级别 Error，发现 0 处违规 |

**电源轨仍有超限。** 原工程使用的 U280 官方平台 `board.xml` 将 0.85 V 的 `Vccint_io` 预算设为 5.000 A。独立只读复算得到 7.643 A，其中动态 6.799 A、静态 0.844 A，裕量 −2.643 A。全芯片估算为 37.348 W，满足 160 W 总预算，单轨超限仍成立。当前无向量估算置信度为 Low。层级动态功耗显示平台 HBM 18.597 W、课程 QPU CU 约 6 mW，9 条高扇出复位或置位告警位于平台。报告缺少层级与电源轨的交叉分解，无法把单轨超限归于某个模块。[复核说明](../hardware/u280/power-review.md) · [独立复算日志](../hardware/u280/power-review-evidence.log)

**实体卡验收状态。** 项目没有向板卡加载镜像，也未运行真机 XRT smoke。真机测试暂停，需由平台管理员核对板卡与 shell 配置的电源轨映射，提供同平台、同 HBM 配置的参考报告或可信活动数据，并在原 5 A 预算下确认通过后再进行获准的测试。按 Proposal 允许的交付边界，本次保留 QEMU guest、RTL 仿真和 U280 离线构建成果，实体 FPGA 端到端和上板性能未验证。[电源轨与上板条件](../hardware/u280/power-review.md#复现与后续)

- **x86 PCIe/XRT 路径。** U280 镜像提供 user-managed AXI4-Lite 控制口，宿主测试程序设计为通过 XRT 读写寄存器、轮询设备内部 `IRQ_STATUS`、读取结果并写 ACK。该镜像没有连接宿主 PCIe IRQ。获准后的真板测试目标包括真实寄存器访问、挂起、结果、ACK 和计数。轮询的宿主可见时间需独立报告。[U280 接口](../hardware/u280/README.md) · [宿主测试源码](../hardware/u280/smoke.cpp)
- **RISC-V 直连路径。** 仍需要能启动 rCore 的 RISC-V SoC 或软核，以及对应的地址窗、互连、时钟和复位、必要的跨域处理、DTB/板级配置和实际 PLIC 路由。真机端到端应记录 START、IRQ、claim、ACK、complete、进程唤醒及回收。QEMU 单 hart `virt` 的地址和中断源来自虚拟平台。[部署拓扑](fpga-hardware.md) · [QEMU 的已验收 PLIC 路径](kernel.md)

## 6. 交付与复现

源码、工具版本和运行入口见[课程 README](../README.md)与[复现清单](reproduce.md)。Proposal 5.3 的逐项交付状态见[验收矩阵](acceptance.md)。[演示流程](demo.md)串联异步提交、CPU 工作、等待、IRQ、回收、策略轨迹和仿真波形，并提供可离线审阅的证据入口。
