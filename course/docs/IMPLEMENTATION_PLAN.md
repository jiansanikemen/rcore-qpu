# rCore FPGA-QPU 课程项目实施计划

## 目标与边界
以 Proposal.md 的 G1–G4 和第 5 节验收条目为准。单核、单设备单槽、不可抢占；设备仅模拟 QPU 任务延迟与确定性结果，不模拟量子门。保留原 Proposal 与小组分工，实际代码、日志和统计均以可复核证据为准。

## 阶段与验收
1. **基线与平台**：固定 rCore 209476f27359b47cd6534ebb91afc5d01692b429；隔离 Rust/RISC-V 与 QEMU 7.0.0 工具链；先启动原内核并跑 usertests；确认 FPGA 板型、PCIe/CPU/IRQ 拓扑、工具和可用资源。
2. **协议**：冻结 0x00–0x2c 寄存器、32 位对齐、IDLE/BUSY/DONE/ERROR、START/ACK/RESET、JOB_ID/IRQ 与 BUSY 计数器；建立共享测试向量及地址/IRQ 分配表。
3. **最小闭环**：QEMU 虚拟设备真实 MMIO + PLIC IRQ；内核驱动、系统调用 submit/query/wait/get_result、FCFS，用户态提交后可继续 CPU 工作，阻塞等待并被 IRQ 唤醒。先完成单任务，再做进程并发。
4. **可靠性**：句柄代际/所有权、限额、无丢唤醒、退出清理、无效指针、重复/迟到 IRQ、超时与复位；独立参考调度器对照实际事件日志。
5. **策略与统计**：只替换设备队列选择；FCFS、SJF、SJF+aging；同一轨迹、固定种子、分别比较等待与周转、P95/P99、利用率、公平性、估时误差与阈值敏感性。记录未完成、拒绝和日志溢出；真实结果而非预期结论。
6. **RTL 与硬件**：同协议 Verilog/SystemVerilog 外设、仿真 testbench、波形和边界检查；在有权限且资源空闲的明确板卡上验证。优先确认可让运行 rCore 的 RISC-V CPU 直接访问真实 MMIO/IRQ 的平台；如只能 x86 PCIe/XRT/桥接，分别实测相应链路，明确不是直接 RISC-V 总线与 PLIC 的端到端证明。
7. **交付**：源码、QEMU 补丁、RTL/TB、测试和复现脚本、原始日志、指标图表、报告、演示、Git 版本与证据索引。每个验收项标记通过、失败或未验证；不覆盖队友已有代码。

## 2026-12-23 环境检查
- Windows：项目目录中原先仅有 Proposal.md，本机可作为源码及成果工作区；WSL 尚没有可用发行版。C 盘约 23.5 GiB、G 盘约 274 GiB 空闲。
- FPGA 服务器：Ubuntu 20.04.6 x86_64；已用新账号验证 SSH。现有 GCC 9.4、QEMU 4.2.1、Icarus Verilog 12.0、Verilator 5.037；无可直接调用的 Rust/Cargo/Rustup。系统识别多张 Xilinx PCIe 加速卡，/opt/xilinx 有 XRT/firmware/platforms；尚未验证具体板型、分配权限与实际设备访问接口。共享 /home 文件系统约 96% 已用；只用独立用户目录、小批量编译，不改系统工具、不占用未分配卡。
- 官方固定基线说明：https://github.com/rcore-os/rCore-Tutorial-v3/tree/209476f27359b47cd6534ebb91afc5d01692b429 （README 建议 QEMU 7.0.0）。
- 尚未运行基线、开发驱动、运行 RTL 或测得任何新性能数据。下一步基线复现，随后协议冻结；正式期限与可用物理硬件仍需核对。
