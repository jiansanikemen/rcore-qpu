# 面向 FPGA-QPU 异构加速器的 rCore 操作系统支持与调度机制

课程项目在 rCore-Tutorial-v3 ch9 上增加 QPU 异步接口、设备驱动、Job 生命周期和 FCFS、SJF、SJF+aging 三种策略。它在补丁 QEMU 上完成了真实 guest 的 MMIO、PLIC 中断、进程唤醒与结果回收，在两套模拟器上验证了 FPGA QPU Emulator 的寄存器核心和 AXI4-Lite 从端。

| 阶段 | 当前状态与入口 |
| --- | --- |
| G1 内核支持 | 单核 rCore guest 的自测、无设备行为与上游回归已验收。[内核接口与证据](docs/kernel.md) |
| G2 设备协议 | 真实 QEMU QTest、rCore guest、RTL 与 AXI4-Lite 仿真已有记录。板级综合、部署、实体 FPGA 的 MMIO/IRQ 验收未完成。[协议](protocol/mmio.md) · [QEMU 验证](docs/qemu-validation.md) · [FPGA 接入](docs/fpga-hardware.md) |
| G3 三种策略 | 真实 guest 固定轨迹验证了派发次序、同估时顺序和 aging 阈值行为。[报告第 3 节](docs/report.md#3-正确性与实测证据) |
| G4 负载与采集 | 参考模型、负载生成、事件转换与分析已有可复查入口。已有真实 QEMU guest 的五种子试跑，正式扩展与最终统计待归档。[参考实验](experiments/README.md) · [报告第 4 节](docs/report.md#4-正式调度实验与分析数据待回填) |

## 课程交付入口

- [技术报告](docs/report.md)说明目标、架构、实验口径和研究结论边界。
- [复现清单](docs/reproduce.md)列出版本、校验方法、离线复查和 Linux 完整复跑命令。
- [验收矩阵](docs/acceptance.md)逐项对应 G1–G4、H1–H3 与 Proposal 5.3。
- [演示流程](docs/demo.md)提供 QEMU 实地演示和离线证据演示步骤。

## 快速复查

在仓库根目录使用 Python 3.10 或更新版本。命令读取已归档的真实 QEMU guest 事件，重算固定 SJF 轨迹的校验与摘要，无需启动 QEMU。

```sh
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/sjf.jsonl
```

原版基线是 `209476f27359b47cd6534ebb91afc5d01692b429`（本地标签 `rcore-baseline`）。本文档以已合入内核与 AXI 验收的集成提交 `75ac0f78a7228bb3efe794995706fd9df530d3fb` 为证据基点。当前检出提交用 `git rev-parse HEAD` 记录。旧分支验证文档按当时状态保留，跨后端的当前验收状态以[验收矩阵](docs/acceptance.md)为准。
