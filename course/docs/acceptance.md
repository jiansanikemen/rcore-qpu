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
| G2 U280 硬件实现 | 离线构建完成 | Vitis xclbin 已生成并核验哈希，完成布线和时序核查。原板卡模型的 Vccint_io 估算 7.643 A，高于 5.000 A 预算，实体板卡测试暂停。[布线报告](../hardware/u280/linked-build-evidence.log) · [电源轨复核](../hardware/u280/power-review.md) |
| G2 FPGA 上板及 IRQ | 未执行，暂停上板 | 未加载 FPGA 镜像或运行真机 XRT smoke。后续 x86 测试拟核对真实 PCIe/XRT 寄存器访问、挂起位轮询、结果和 ACK。该镜像未连接宿主 PCIe IRQ。RISC-V 直连的 MMIO、PLIC 与 rCore 唤醒仍缺独立验收。[硬件边界](report.md#5-fpga-集成与边界) |
| G3 策略实现与轨迹复算 | 通过，rCore guest 固定批次 | FCFS 按接受顺序，SJF 遵从估时及接受顺序，aging 阈值条件触发。每种策略一批，共用四任务输入。[固定轨迹](../tests/kernel-ordering.json) · [FCFS](../tests/kernel-evidence/fcfs.jsonl) · [SJF](../tests/kernel-evidence/sjf.jsonl) · [aging](../tests/kernel-evidence/aging.jsonl) |
| G4 负载与采集框架 | 通过，真实 rCore guest | 开环轨迹回放、内存采集、归档串口、策略复算和配对统计均可复查。Python 参考调度在逻辑时间下单独验证。[参考](../experiments/README.md) · [生成器](../experiments/guest_prepare.py) · [分析器](../experiments/guest_report.py) · [复现](reproduce.md#4-g4-正式实验的离线复查与复跑) |
| G4 正式负载及实验比较 | QEMU 完成并归档，硬件负载未验收 | A–F 短矩阵 30 配置、10 种子、920 会话。B 80/20 四档长窗口 16 配对种子、192 会话，每档每策略 10,185–12,943 个窗口接纳后最终完成样本。其他配置或任务类别未达到同等样本量。[正式实验](../experiments/guest-formal.md) · [报告第 4 节](report.md#4-正式-qemu-guest-调度实验) |

## 假设 H1–H3

| 假设 | 所需证据 | 当前判定 |
| --- | --- | --- |
| H1 长短混合与估时质量影响 SJF 平均延迟 | A/B/E 中相同轨迹、相同实际服务时长及实际接收条件下的 FCFS 与 SJF 差值 | 在同长低负载差值接近零，混合批量和低负载 B 长窗口的清洁配对显示 SJF 减少等待。系统性低估或过载中的接纳差异、拒绝和尾部限制了适用范围。[结果](report.md#42-短窗口结果与-aging) |
| H2 aging 的长任务尾部改善及短任务代价 | D 组持续短任务压力，分长短类报告最大等待、截止未完成及短任务延迟，比较多个 aging 阈值 | D 的 10 种子对照中，20s0 aging 减少长任务等待并将长任务截止未完成从 10 降为 0。短任务等待与拒绝增加，对照无清洁配对。[阈值与代价](report.md#42-短窗口结果与-aging) |
| H3 协议一致性及短任务开销 | QEMU 与 FPGA 的状态及结果、实际总线及中断送达、各自后端的短任务开销记录 | 共享协议通过 QEMU 和两套 RTL 仿真。QEMU 短任务已测 submit、选择与 ISR，16 µs 服务组的 submit P95 与服务时长同量级。实体 FPGA 端到端尚未执行，独立设备通知延迟未测。[测试边界](report.md#5-fpga-集成与边界) |

## Proposal 5.3 交付物

| 项 | 交付物 | 位置与状态 |
| --- | --- | --- |
| 1 | rCore 扩展源码 | [队列、生命周期、驱动](../../os/src/qpu/mod.rs) · [MMIO](../../os/src/qpu/mmio.rs) · [系统调用](../../os/src/syscall/qpu.rs) · [PLIC](../../os/src/drivers/plic.rs)。真 guest 验收通过。 |
| 2 | FCFS、SJF、SJF+aging 及配置 | [实现](../../os/src/qpu/mod.rs) · [用户调用](../../user/src/qpu.rs) · [固定轨迹结果](report.md#31-固定轨迹的策略校验)。策略正确性已验收，正式 QEMU 性能有[配对和合池结果](../experiments/guest-formal.md)。 |
| 3 | QEMU 设备源码、补丁与构建配置 | [7.0.0 设备补丁](../qemu/qemu-7.0.0-course-qpu.patch) · [独立构建参数及 QTest](../qemu/README.md)。补丁包含 SysBus 驱动、virt 和 Meson 接线。 |
| 4 | FPGA HDL、测试平台、波形、约束及工程 | [寄存器 HDL](../rtl/qpu_regs.sv) · [AXI HDL](../rtl/qpu_axi_lite.sv) · [寄存器 testbench](../rtl/tb_qpu_regs.sv) · [AXI testbench](../rtl/tb_qpu_axi_lite.sv) · [复现入口](../rtl/Makefile) · [波形与部署](fpga-hardware.md)。[U280 封装与构建](../hardware/u280/README.md) · [布线和 xclbin 来源](../hardware/u280/linked-build-evidence.log)。仓库保留 HDL、封装生成脚本及实现记录，xclbin 保存在服务器。当前板卡未加载，RISC-V 直连的板级约束、工程及镜像仍缺。 |
| 5 | 单任务、多进程、压力与故障用例 | [guest 自测与断言](../../user/src/bin/qpu_test.rs) · [runner](../tests/run-qpu-kernel.sh) · [事件](../tests/kernel-evidence/qpu.log)。有并发、额度与看门狗故障路径，独立故障覆盖见 G1。 |
| 6 | 负载生成、种子轨迹、参考、日志与分析 | [生成](../experiments/workloads.py) · [参考调度](../experiments/model.py) · [固定轨迹](../tests/kernel-ordering.json) · [原始事件](../tests/kernel-evidence/qpu.log) · [CLI](../experiments/experiment.py)。主线 `e11126c` 包含[正式输入、原始串口、诊断、配对与校验值](../experiments/guest-formal.md)。 |
| 7 | 对比实验报告 | [中文技术报告](report.md)。包括样本、种子配对、合池尾部、估时与公平性、过载接纳和硬件证据边界。 |
| 8 | README 与复现清单 | [课程入口](../README.md) · [版本与运行](reproduce.md) · [协议](../protocol/mmio.md) · [平台连线](fpga-hardware.md)。 |
| 9 | 端到端演示及验收记录 | [演示流程](demo.md) · [真实 guest](../tests/kernel-evidence/qpu.log) · [RTL 与 AXI](../rtl/evidence/axi-simulation.log)。U280 只有[离线构建记录](../hardware/u280/linked-build-evidence.log)，实体 FPGA 路径未执行。 |
