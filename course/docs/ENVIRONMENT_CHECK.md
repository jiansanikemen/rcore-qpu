# 环境核查（2026-12-23）

## FPGA 服务器（SSH 实测）
- Ubuntu 20.04.6 x86_64，用户家目录可写。使用 mktemp 创建隔离临时目录，以 GCC 9.4 编译并执行一个最小 C 程序，返回正常；临时文件已清理。没有 sudo 或全局安装。
- 已有 QEMU 4.2.1、GCC/G++、Python3、make、ninja、meson、flex、bison、pkg-config、glib-2.0 2.64.6、zlib 1.2.11、Icarus 12.0、Verilator 5.037。Rust/Cargo/Rustup 不在 PATH，pixman-1 开发库未被 pkg-config 找到。
- 官方 Rust rustup SHA256、QEMU 7.0.0 源码、crates.io 索引、cairographics 的 Pixman 0.40.0 源码 HTTPS HEAD 均 200；服务器直连 GitHub 超时。基线 Cargo.toml 有两个 GitHub Git 依赖（virtio-drivers、lose-net-stack），需通过已验证的 Windows 网络获取并在用户工程中提供离线依赖/源快照；实际构建尚未完成。
- /home 约 330 GiB 共享可用，使用率 96%；64 CPU 可见、约 114 GiB 可用内存、Swap 已满。编译应低并发、限定容量，并遵守管理员的共享资源政策；可写可执行不代表管理员已批准长时间编译。
- 安装平台 xilinx_u280_gen3x16_xdma_1_202211_1，XRT 2022.2 (2.14.354)。平台路径与物理卡枚举相符，但尚未核实板卡分配/操作权限；未运行硬件测试、未编程。x86 PCIe 不等于 RISC-V MMIO/PLIC 直接连接。

## 本机 Linux 备用方案
- VMware Workstation 已装，登记 Ubuntu 虚拟机位于 C:/VM/Ubuntu-24.04/；当前未开机，配置 2 vCPU、4 GiB RAM、NAT。未读取虚拟机内系统或工具链，未修改配置。
- C: 约 23.2 GiB 空余，G: 约 274.1 GiB 空余；若使用 VM，先确认虚拟磁盘和可用空间，避免耗满 C 盘。

## 决策
建议先在 FPGA 服务器 SSH 用户目录建设隔离工具链（Rust、Pixman、QEMU 7.0.0），先处理 GitHub 依赖下载及共享资源许可，低并发。若管理员禁止耗资源构建，或网络/依赖难以解决，则使用现有 VMware Ubuntu 或独立 Linux 环境完成软件端，服务器只负责授权硬件部分。尚未安装、尚未启动 rCore、尚未通过 G1–G4。
