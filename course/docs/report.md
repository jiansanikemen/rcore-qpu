# 面向 FPGA-QPU 异构加速器的 rCore 操作系统支持与调度机制

## 摘要

本项目在 rCore-Tutorial-v3 上实现了单设备、单执行槽、不可抢占的 QPU 任务调度。用户进程异步提交任务，可继续执行 CPU 工作，再阻塞等待并回收结果。补丁版 QEMU 通过虚拟 MMIO 和 PLIC 完成了从提交到中断唤醒的端到端验证。QEMU 设备和 FPGA QPU Emulator 的 RTL 核心通过同一组协议向量，AXI4-Lite 从端另经两套模拟器验证。三种调度策略通过固定派发轨迹校验。已归档五种子的真实 QEMU 负载试跑，正式扩展结果待回填。实体 FPGA 端到端验收未完成。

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

## 4. 正式调度实验与分析（数据待回填）

同一配置下以 FCFS 为性能基线，SJF 区分长度排序效果，SJF+aging 用于阈值消融。保持单 hart、单槽、同一设备模型、相同队列配置、同种子轨迹和日志口径。分开记录计划到达与实际接收，分析器以实际入队序列复算每次选择。原版 rCore 的用户测试作为功能回归基线。

### 4.1 负载与指标

| 组 | Proposal 配置及用途 | 当前正式 QEMU 数据 |
| --- | --- | --- |
| A 同长度 | 比较低负载和排队场景的策略开销 | 试跑已覆盖，正式扩展待归档 |
| B 长短混合 | 批量或在线到达，比较长度排序及队首阻塞 | 试跑已覆盖，正式扩展待归档 |
| C 突发 | 改变提交进程数和突发量，观察容量、背压和拒绝 | 试跑已覆盖，正式扩展待归档 |
| D 饥饿压力 | 占位任务建立积压，持续送入短任务并在截止后排空，比较长任务尾部 | 试跑已覆盖，正式扩展待归档 |
| E 估时误差 | 对齐实际服务时长及计划到达，改变估时准确度 | 试跑已覆盖，正式扩展待归档 |
| F 短任务边界 | 缩短服务时长，比较系统开销和排序收益 | 试跑已覆盖，正式扩展待归档 |

主机时间戳 `a` 为接受入队，`d` 为派发，`c` 为内核完成，`u` 为用户成功取得结果。报告 W=d−a、T=c−a、用户可见延迟 u−a、slowdown=T/配置服务时长及分位数。以固定半开窗口计算完成吞吐、拒绝和设备 BUSY 利用率。窗口结束后继续排空，报告未完成、积压与分任务类别结果。D 组占位任务单列。设备周期先按其频率换算，guest mtime 与宿主墙钟分别记录。设备完成到 ISR 入口的通知延迟需要可校准的采样，缺采样时标为未测。当前固定轨迹的 ISR 计时范围是设备状态读取到 PLIC complete 后发布终态，含义以该版本实现和日志为准。[指标与口径](../experiments/README.md) · [guest 采样口径](kernel.md)

### 4.2 已归档的 QEMU guest 试跑

在 QEMU 7.0.0 单 hart 的 rCore guest 上完成 460 个 pilot 会话，覆盖 A–F 的 30 个配置、5 个种子和 150 条固定轨迹。28,238 次实际提交中，26,341 项完成，1,897 项拒绝，另有 38 项计划请求在截止前未发出。日志溢出、设备复位、失败及排空后残留均为零。短任务基准为 1,024 µs，长任务为 20 倍，等待容量 12，常用 aging 阈值 20s0，D 组另测 5s0 与 100s0。单配置单策略最多有 1,579 项测量窗内入队并在排空后完成，低于 Proposal 规划的尾部样本目标。来源为 `a07cd8a:course/experiments/guest.md` 及同提交下 `course/experiments/guest-evidence/` 的 `provenance.json`、`pilot-diagnostics.json.gz`、`pilot-sessions.csv` 和 `pilot-paired.json.gz`。

| 观察点 | QEMU guest 试跑结果 | 适用边界 |
| --- | --- | --- |
| H1 同长度与批量混合 | 同长度低负载中，SJF 减 FCFS 的平均等待差为 −0.002 ms，5 对清洁种子的 95% 区间为 [−0.011, +0.007] ms。80/20 与 50/50 批量分别为 −20.47 ms 和 −26.99 ms，均有 5 对清洁种子，区间分别为 [−24.66, −16.28] 和 [−34.97, −19.02] ms。 | 清洁配对要求两边无拒绝、漏发、失败或复位，且窗口接纳集合均与计划集合一致。批量结果适用于先全部入队再放行的条件。 |
| H2 持续到达与阈值 | D 组每策略观察 5 项长任务。纯 SJF 有 5 项到截止仍未完成，aging 的三个阈值均为 0。20s0 相对 SJF 的长任务等待差为 −113.08 ms，5 对运行的 95% 区间为 [−113.51, −112.64] ms。两者的短任务平均等待分别为 11.58 ms 和 3.79 ms。 | 20s0 与 SJF 的短任务拒绝分别为 70 和 0，清洁配对为 0。结论同时受队列接纳变化与固定注入模式影响。 |
| H3 短任务开销 | 最短服务时长为 16 µs 时，三个策略的 submit P95 按种子平均为 21–24 µs，select 约为 1.3 µs，ISR 约为 4.2 µs。 | 该组伴随拒绝、晚到和漏发。测量层级为 QEMU guest，独立设备完成通知时延和实体 FPGA 开销未测。 |

表中统计见同一版本的 `pilot-paired.json.gz`、`pilot-sessions.csv` 和 `guest.md`。在 E 组，独立 ±25% 与 ±50% 估时扰动仍保留长短排序，而系统性低估改变排序。这些配置缺清洁配对，估时效果需连同接纳差异解释。C 组多进程的实际到达会在调度中展开，解读背压时需结合实际入队时刻。试跑的原始串口、配对对照图和校验值可用[复现清单](reproduce.md)中的 Git 命令离线审阅。

### 4.3 正式结果表图位置

| 正式结果表 | 待回填字段 |
| --- | --- |
| 表 1 配置、运行范围与样本 | 代码提交、工具与时钟、实际负载取值、策略顺序、种子数、每策略累计完成数、热身与窗口、日志溢出、排空情况 |
| 表 2 延迟与估时误差 | 同种子差值、均值、离散度、95% 置信区间，按可比较的共同无拒绝子集报告等待与周转 |
| 表 3 公平性与开销 | 长短任务最大等待、P95/P99、截止未完成比例、接收／拒绝／完成、吞吐及 BUSY、submit／select／ISR 耗时和未测项 |

图 1 预留同种子平均等待差值与区间，按负载与估时误差分组。图 2 预留不同 aging 阈值下长任务最大等待或截止未完成比例与短任务平均延迟。图 3 预留服务时长缩短时的提交、选择及 ISR 开销。结果来自正式 QEMU guest 原始记录和对应配对汇总。未执行的配置或缺测指标随表标明。Proposal 的规划目标为每配置至少 10 个独立种子、每策略累计至少 10,000 个完成任务，尾部统计的局限以实到样本为准。参考模型可以解释选择行为和校验计算过程，正式结果按真实后端分别录入。

**H1 与 H2 已有上述受控试跑的条件性观察**，完整结论待正式扩展及样本审计。**H3 的共同协议子问题已有 QEMU 与 RTL 仿真证据**，QEMU 短任务已有 guest 开销试跑，设备迁移后的端到端一致性及硬件开销仍待测量。单槽服务总量相同的情况下，吞吐或利用率差异须结合派发空隙、拒绝及窗口边界分析。

## 5. FPGA 集成与边界

已完成平台中立寄存器 RTL、AXI4-Lite 从端、测试平台和仿真波形。服务器早期清点确认 x86_64 U280 PCIe/XRT 平台，首次查找未定位 Vivado/Vitis。项目协调后续确认实验板可用，XRT 只读状态显示板卡就绪且空闲，已确认 Vivado、Vitis、Vitis HLS 2022.2 和 XRT 可用。硬件任务正在编译，最终构建、镜像加载及板级测试记录待归档。实体 FPGA 的正式 MMIO/IRQ、rCore 唤醒及负载性能仍未验收。[部署核查与接口](fpga-hardware.md)

- **RISC-V 直连。** 需要能启动 rCore 的 RISC-V SoC 或软核，明确 CPU 可见地址窗、互连、时钟及复位、必要的跨域处理、电平 IRQ 到 PLIC 的映射及 DTB/板级配置。用真实总线和串口记录核对 START、IRQ、claim、ACK、complete、唤醒、回收。
- **x86 PCIe/XRT。** 需要获准使用的 U280、与平台兼容的 Vivado/Vitis、许可证、RTL kernel 封装及链接，确定寄存器窗口和板到宿主的 IRQ 通知机制。由 x86 宿主的真实 PCIe 路径验收，rCore 直连需另建通路。QEMU 的虚拟地址和 PLIC 源属于虚拟机配置。

## 6. 交付与复现

源码、工具版本和运行入口见[课程 README](../README.md)与[复现清单](reproduce.md)。Proposal 5.3 的逐项交付状态见[验收矩阵](acceptance.md)。[演示流程](demo.md)串联异步提交、CPU 工作、等待、IRQ、回收、策略轨迹和仿真波形，并提供可离线审阅的证据入口。
