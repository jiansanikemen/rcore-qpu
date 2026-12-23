# 验收矩阵

下列状态对应当前归档证据。QEMU 设备层、QEMU guest、RTL 仿真和实体 FPGA 各自以实际执行路径验收。验证有边界的项目同时记录本轮缺项。

## 目标 G1–G4

| 目标与验收项 | 状态 | 证据及边界 |
| --- | --- | --- |
| G1 原版构建及回归 | 通过，原版 QEMU | 原版 rCore 首次、离线复跑各 43 例，均为 34 正常、9 预期异常。离线宿主 Make 和日志写入退出码 0。[首次](toolchain-evidence/usertests-first-pass.log) · [离线](toolchain-evidence/usertests-offline.log) · [状态](toolchain-evidence/usertests-offline.status) |
| G1 异步提交、阻塞与唤醒 | 通过，rCore guest | 提交后执行 CPU 工作，等待线程阻塞，PLIC IRQ 后唤醒与成功回收。提前完成时 wait 立即返回。[自测](../tests/kernel-evidence/qpu.log) · [断言](../../user/src/bin/qpu_test.rs) |
| G1 并发、边界与异常 | 已覆盖主要路径，部分用例待验收 | 真 guest 覆盖跨进程句柄、跨页复制、失败复制重试、代际、队列与个人配额、退出清理、屏蔽 IRQ 触发超时和复位后下一次真实 IRQ。独立的复位后迟到 IRQ、多个等待者竞争、不可恢复离线故障尚缺端到端注入记录。[内核验收](kernel.md) · [串口](../tests/kernel-evidence/qpu.log) |
| G1 无设备与修改后回归 | 通过，原版 QEMU 上的修改后 rCore | 无设备时 `ENODEV`。回归 43 例，34 正常、9 预期异常。[无设备](../tests/kernel-evidence/absent.log) · [回归](../tests/kernel-evidence/usertests.log) |
| G2 QEMU 共享向量与 PLIC | 通过，真实 QEMU 进程 | 175 条操作中 127 项共享检查通过，专项含 S 模式 claim 源 12、设备 ACK、PLIC complete，再次 claim 为空。[QTest](../qemu/evidence/qtest.log) · [DTB](../qemu/evidence/qpu-dtb-check.log) |
| G2 RTL 寄存器与总线接口 | 通过，两套 RTL 模拟器 | 两套寄存器仿真各 127 项共享检查，Icarus 另有 26 项边沿与选通、8 项进位与回绕。AXI 两套各有 495 项共享流程检查和 121 项接口专项检查。寄存器和 AXI 层均有错值负控制。[寄存器](../rtl/evidence/simulation.log) · [寄存器负控制](../rtl/evidence/wrong-result.log) · [AXI](../rtl/evidence/axi-simulation.log) |
| G2 FPGA 上板及 IRQ | 未完成，待实际验收 | 服务器存在 x86 PCIe U280/XRT 平台。早期清点后已确认可用板与 Vivado/Vitis 2022.2。最终构建及部署证据待归档，真实 FPGA 总线与 rCore 唤醒尚未验收。[部署记录](fpga-hardware.md) |
| G3 策略实现与轨迹复算 | 通过，rCore guest 固定批次 | FCFS 按接受顺序，SJF 遵从估时及接受顺序，aging 阈值条件触发。每种策略一批，共用四任务输入。[固定轨迹](../tests/kernel-ordering.json) · [FCFS](../tests/kernel-evidence/fcfs.jsonl) · [SJF](../tests/kernel-evidence/sjf.jsonl) · [aging](../tests/kernel-evidence/aging.jsonl) |
| G4 负载与采集框架 | 可复查，参考模型及固定 guest 批次 | Python 生成负载、模拟和配对，采用逻辑时间。已归档 guest 串口可转换为 JSONL 并分析与验证派发。[参考](../experiments/README.md) · [转换器](../tests/normalize-qpu-log.py) · [复现命令](reproduce.md) |
| G4 正式负载及实验比较 | QEMU 试跑已归档，正式扩展待回填，FPGA 未验收 | 真实 guest 试跑含 A–F、5 种子、460 会话。正式扩展需要记录覆盖范围、有效种子、样本量、尾部、公平性、估时误差、开销及配对统计。试跑来源为 `a07cd8a:course/experiments/guest.md` 及同版本的归档。[报告第 4 节](report.md#4-正式调度实验与分析数据待回填) |

## 假设 H1–H3

| 假设 | 所需证据 | 当前判定 |
| --- | --- | --- |
| H1 长短混合与估时质量影响 SJF 平均延迟 | A/B/E 中相同轨迹、相同实际服务时长及实际接收条件下的 FCFS 与 SJF 差值 | 已验证队列选择符合规则。试跑在含排队竞争的批量混合见平均等待改善，在低负载同长的区间包含零。完整估时分析待正式扩展。 |
| H2 aging 的长任务尾部改善及短任务代价 | D 组持续短任务压力，分长短类报告最大等待、截止未完成及短任务延迟，比较多个 aging 阈值 | 固定批次观察到达到阈值后的顺序切换。D 组试跑观察到有限窗口内长任务等待和未完成下降，同时短任务等待与拒绝上升。正式扩展需核对阈值与接纳差异。 |
| H3 协议一致性及短任务开销 | QEMU 与 FPGA 的状态及结果、实际总线及中断送达、各自后端的短任务开销记录 | 共用协议已有 QEMU 与两套 RTL 仿真证据。QEMU 短任务已做 guest 级开销试跑。真实 FPGA 端到端及双后端开销待测。 |

## Proposal 5.3 交付物

| 项 | 交付物 | 位置与状态 |
| --- | --- | --- |
| 1 | rCore 扩展源码 | [队列、生命周期、驱动](../../os/src/qpu/mod.rs) · [MMIO](../../os/src/qpu/mmio.rs) · [系统调用](../../os/src/syscall/qpu.rs) · [PLIC](../../os/src/drivers/plic.rs)。真 guest 验收通过。 |
| 2 | FCFS、SJF、SJF+aging 及配置 | [实现](../../os/src/qpu/mod.rs) · [用户调用](../../user/src/qpu.rs) · [固定轨迹结果](report.md#31-固定轨迹的策略校验)。策略正确性已验收，正式性能结果待回填。 |
| 3 | QEMU 设备源码、补丁与构建配置 | [7.0.0 设备补丁](../qemu/qemu-7.0.0-course-qpu.patch) · [独立构建参数及 QTest](../qemu/README.md)。补丁包含 SysBus 驱动、virt 和 Meson 接线。 |
| 4 | FPGA HDL、测试平台、波形、约束及工程 | [寄存器 HDL](../rtl/qpu_regs.sv) · [AXI HDL](../rtl/qpu_axi_lite.sv) · [寄存器 testbench](../rtl/tb_qpu_regs.sv) · [AXI testbench](../rtl/tb_qpu_axi_lite.sv) · [复现入口](../rtl/Makefile) · [波形与部署](fpga-hardware.md)。板级约束、工程和 bitstream 尚未交付。 |
| 5 | 单任务、多进程、压力与故障用例 | [guest 自测与断言](../../user/src/bin/qpu_test.rs) · [runner](../tests/run-qpu-kernel.sh) · [事件](../tests/kernel-evidence/qpu.log)。有并发、额度与看门狗故障路径，独立故障覆盖见 G1。 |
| 6 | 负载生成、种子轨迹、参考、日志与分析 | [生成](../experiments/workloads.py) · [参考调度](../experiments/model.py) · [固定轨迹](../tests/kernel-ordering.json) · [原始事件](../tests/kernel-evidence/qpu.log) · [CLI](../experiments/experiment.py)。主线 `a07cd8a` 含试跑的输入、原始日志与统计，正式扩展待补。 |
| 7 | 对比实验报告 | [中文技术报告](report.md)。假设、控制变量、口径与试跑观察已整理，正式扩展样本和结论待回填。 |
| 8 | README 与复现清单 | [课程入口](../README.md) · [版本与运行](reproduce.md) · [协议](../protocol/mmio.md) · [平台连线](fpga-hardware.md)。 |
| 9 | 端到端演示及验收记录 | [演示流程](demo.md) · [真实 guest](../tests/kernel-evidence/qpu.log) · [RTL 与 AXI](../rtl/evidence/axi-simulation.log)。实体 FPGA 记录待完成。 |
