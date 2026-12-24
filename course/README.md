# 面向 FPGA-QPU 异构加速器的 rCore 操作系统支持与调度机制

课程项目在 rCore-Tutorial-v3 ch9 上增加 QPU 异步接口、设备驱动、Job 生命周期和 FCFS、SJF、SJF+aging 三种策略。它在补丁 QEMU 上完成了真实 guest 的 MMIO、PLIC 中断、进程唤醒与结果回收，在两套模拟器上验证了 FPGA QPU Emulator 的寄存器核心和 AXI4-Lite 从端。

| 阶段 | 当前状态与入口 |
| --- | --- |
| G1 内核支持 | 单核 rCore guest 的自测、无设备行为与上游回归已验收。[内核接口与证据](docs/kernel.md) |
| G2 设备协议 | 真实 QEMU QTest、rCore guest、RTL 与 AXI4-Lite 仿真已有记录。U280 完成 xclbin 离线构建及布线核查。原板卡模型的电源轨估算超限，上板暂停，实体 MMIO/IRQ 尚未验收。[协议](protocol/mmio.md) · [QEMU 验证](docs/qemu-validation.md) · [U280 构建证据](hardware/u280/README.md#离线构建结果) · [电源轨复核](hardware/u280/power-review.md) |
| G3 三种策略 | 真实 guest 固定轨迹验证了派发次序、同估时顺序和 aging 阈值行为。[报告第 3 节](docs/report.md#3-正确性与实测证据) |
| G4 负载与采集 | 真实 rCore guest 完成 A–F 十种子短矩阵 920 会话，并完成 B 80/20 四档长窗口 192 会话。四档每策略各有 10,185–12,943 个窗口接纳后完成样本。[正式报告](docs/report.md#4-正式-qemu-guest-调度实验) · [原始数据与图表](experiments/guest-formal.md) |

## 课程交付入口

- [中文合订本：技术报告、复现及答辩指引](docs/课程项目报告与复现指引（中文版）.md)可集中阅读全部提交、展示和复现内容。

- [技术报告](docs/report.md)说明目标、架构、实验口径和研究结论边界。
- [复现清单](docs/reproduce.md)列出版本、校验方法、离线复查和 Linux 完整复跑命令。
- [验收矩阵](docs/acceptance.md)逐项对应 G1–G4、H1–H3 与 Proposal 5.3。
- [演示流程](docs/demo.md)提供 QEMU 实地演示和离线证据演示步骤。

## 快速复查

在仓库根目录使用 Python 3.10 或更新版本。命令读取已归档的真实 QEMU guest 事件，重算固定 SJF 轨迹的校验与摘要，无需启动 QEMU。

```sh
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/sjf.jsonl
```

原版基线是 `209476f27359b47cd6534ebb91afc5d01692b429`（本地标签 `rcore-baseline`）。内核与 AXI 证据基点为 `75ac0f7`，正式 QEMU 负载与归档集成于 `e11126c`。正式数据可按[离线重算入口](docs/reproduce.md#41-从归档重做统计和图)复查。当前检出提交用 `git rev-parse HEAD` 记录。旧分支验证文档按当时状态保留，跨后端的当前验收状态以[验收矩阵](docs/acceptance.md)为准。
