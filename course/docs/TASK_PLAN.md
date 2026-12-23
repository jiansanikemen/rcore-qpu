# 开发任务图与合并约定

主仓库从原 Proposal 固定 SHA 建立；原始工作目录 rcore-baseline 保持不变。所有开发任务从同一初始提交创建自己的 Git worktree，只提交自己的路径，不合并 main，不推远端；主线程检查 diff、运行证据并合并。个人资料保留在项目目录的 Proposal.md（不纳入源码仓库）。环境记录与实施计划在 course/docs。协议唯一来源 course/protocol/mmio.md；如需变更先报主线程，避免后端不一致。

| 分支 | 工作 | 验收 |
|---|---|---|
| feat/toolchain | 用户态 Rust/QEMU 7.0/Pixman、Git 依赖可复现取得，原版 rCore 启动和 usertests | 独立环境脚本、版本和真实启动/回归日志；低并发、无 sudo；不改系统 |
| feat/qemu-device | QEMU 7.0 virt sysbus MMIO、level IRQ、虚拟定时器、BUSY counter、地址/IRQ 核定 | 可应用补丁与协议测试；先协调 toolchain，不重复构建大环境 |
| feat/rtl | 相同 MMIO 寄存器、时钟状态机、计数及 IRQ；仿真测试 | Icarus/Verilator 真实通过、波形；不上卡 |
| feat/reference | 调度独立参考、负载轨迹、日志分析与统计 | 单元测试、固定 seed、FCFS/SJF/aging 比较；纯参考结果不冒充内核实测 |
| 后续 feat/kernel | 在确认基线和设备地址后接入内核/用户库 | G1: syscall、FCFS、IRQ、并发和资源/退出；三策略对照后端测试 |
| 后续 integration | 统一端到端证据，硬件链路、性能、公平性、最终报告 | G1–G4 按 Proposal 逐项核验，未完成显式记录 |

开发合并顺序：协议 → toolchain/基线证据 + RTL/reference（可并行） → QEMU → kernel → 三策略轨迹评测 → 有权硬件验证 → 报告。所有终端程序优先提供简洁、可复现入口；模拟和真实硬件证据分开。
