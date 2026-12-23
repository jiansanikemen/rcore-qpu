# FPGA 接入与验收记录

后续已在服务器共享工具目录确认 Vivado/Vitis 2022.2，U280 镜像流程和验收边界见 [U280 构建说明](../hardware/u280/README.md)。下方清点表保留首次核查的范围和结果。

## 服务器清点

在已授权的 FPGA 服务器账号下，仅检查了系统、已安装文件、PCI sysfs 元数据及设备节点权限。[原始清点日志](../rtl/evidence/fpga-host.log)

| 项目 | 观察结果 |
| --- | --- |
| 主机与平台 | x86_64 Linux，安装了 `xilinx_u280_gen3x16_xdma_1_202211_1` 平台和 `.xpfm` 文件 |
| PCIe 枚举 | 4 组 Xilinx PCI 功能。管理功能 `10ee:500c` 绑定 `xclmgmt`，用户功能 `10ee:500d` 绑定 `xocl`，各自的 BDF 与 render 节点映射见日志 |
| XRT | XRT 2022.2（2.14.354），已有 `xbutil`、`xbmgmt`、`xclbinutil` 可执行文件 |
| 开发工具 | Icarus 和 Verilator 可用。PATH 和所查常见安装根目录未发现 Vivado、Vitis、`v++`、`hw_server`、XSCT、`bootgen` 或 `platforminfo`。其他工具目录、版本与许可证尚待确认 |
| 权限与共享资源 | 各 render 和管理节点的模式为 `0666`，账户的读写权限检查通过。卡的分配、使用窗口和允许加载的镜像未确认。共享 `/home` 使用率为 96% |

清点期间没有打开设备节点、调用 XRT 枚举、运行板级诊断、加载镜像、复位或占用设备。节点权限只描述文件访问，板卡分配需要单独确认。

## 两条部署路径

| 路径 | 所需集成 | 可采集的证据 |
| --- | --- | --- |
| 服务器 U280 | x86 Linux 通过 PCIe/XRT 访问平台中的 AXI4-Lite 控制口。需要匹配的 Vivado/Vitis 工具和许可证，将 RTL 打包并链接到对应 U280 平台，确认寄存器地址窗口和板上至宿主的通知路径 | x86 宿主的真实 AXI 寄存器访问、完成通知、ACK、结果，以及经校准的设备周期与宿主时间 |
| Proposal 的 RISC-V 直连 | 选择能启动 rCore 的 RISC-V SoC 或软核系统，确认 CPU 能访问 FPGA 外设地址，并将电平 IRQ 接到 PLIC。补齐时钟、复位、跨时钟域处理和 rCore 板级配置 | rCore 真实 MMIO 写入、PLIC claim、设备 ACK、PLIC complete、进程唤醒与结果回收 |

AMD 将 U280 列为 PCIe 加速卡。现有 PCIe 枚举及 XRT 软件包提供第一条路径的依据，尚未确认第二条路径的 CPU、互连或 PLIC。QEMU 的 `0x1000_9000` 和 IRQ 12 来自 [virt 平台配置](qemu-platform.md)，只能用于该虚拟平台。[AMD U280 数据手册](https://docs.amd.com/r/en-US/ds963-u280/PCIe-Connector/Data-Rates)

若启动 U280 集成，应先确认平台支持何种 RTL kernel 控制方式与宿主通知机制。标准 XRT 管理核的控制和中断寄存器有额外约定，封装时需为它们保留独立空间或采用平台支持的用户管理方式，以保留课程寄存器偏移及 ACK 语义。当前适配器交付 AXI4-Lite 从端和同域电平 IRQ。[Vivado 与 Vitis 开发流程](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/Differences-between-Vivado-and-Vitis-Development-Flows) · [XRT 管理核中断约定](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/Interrupt)

## AXI4-Lite 接口

[qpu_axi_lite.sv](../rtl/qpu_axi_lite.sv) 将 32 位 AXI4-Lite 总线接到共享协议的 [寄存器模块](../rtl/qpu_regs.sv)。板级互连向从端呈现**相对字节偏移**，含完整高位和低两位。`tick_i` 是与 `aclk` 同步的时钟使能。外部平台需提供频率已知的 tick。`aresetn` 保持低电平跨至少一个时钟上升沿，并同步释放。`AWPROT` 和 `ARPROT` 接入接口，访问权限由上游互连执行。[Arm AMBA AXI 规范](https://documentation-service.arm.com/static/67ab5a186dbc975ccea91734#page=122)

- AW 和 W 独立握手，可同拍到达或任一先到。适配器缓存各一项，只在两项齐备后提交一次写入，保持 B 响应直至握手。
- 读通道可与待回收的 B 响应并行。寄存器端口在写提交拍优先处理写入，其余周期在 AR 握手时采样该边沿前的读值，并保持 R 响应直至握手。
- 所有写入交由寄存器模块执行既有 [MMIO 协议](../protocol/mmio.md)。部分和零 `WSTRB`、未对齐或范围外偏移得到 `SLVERR`，同时记录 `BAD_ACCESS`。合法形状的写入在 AXI 层得到 `OKAY`，协议错误仍由 `ERROR_CODE` 表示。读访问均返回 `OKAY`，非法偏移和 CONTROL 读值为零。
- IRQ 高电平表示 `IRQ_STATUS.bit0 && IRQ_ENABLE.bit0`。响应等待不影响逻辑 tick 或 IRQ。普通设备 RESET 保留累计 BUSY 周期和中断使能，平台复位清除它们并丢弃未完成的 AXI 事务。

## 复现与验收

在具备 Icarus Verilog、Verilator（带 `--binary --timing`）及支持 C++20 协程的编译器的 Linux 环境，从仓库根目录运行：

```sh
nice -n 15 make -j1 -C course/rtl lint test
```

本次服务器默认 G++ 9 缺少协程头文件。使用 Ubuntu 20.04 仓库的 G++ 10.5，在专用目录通过 `apt-get download g++-10 gcc-10 libstdc++-10-dev libgcc-10-dev libstdc++6` 下载并用 `dpkg-deb -x` 解包；没有全局安装。令 `compiler_root` 指向解包目录，使用以下编译器参数：

```sh
nice -n 15 make -j1 -C course/rtl lint test \
  CXX="$compiler_root/usr/bin/g++-10 -B$compiler_root/usr/lib/gcc/x86_64-linux-gnu/10/ -std=c++20 -fcoroutines -static-libstdc++"
```

入口运行原始寄存器回归和 AXI 同一测试平台。AXI 测试通过总线重放 `vectors.txt`，并检查 AW/W 顺序、等待 B/R 期间的信号保留、非法字节选通、读写争用、IRQ、ACK 和未完成事务复位。VCD 由测试目标生成在 `course/rtl/build/`，本次 [仿真日志](../rtl/evidence/axi-simulation.log) 记录了源文件和波形 SHA-256。单独重放接口测试可使用 `test-axi-iverilog` 或 `test-axi-verilator`。

AXI 正向回归中，两套模拟器各通过 175 条共享协议操作（495 项总线与寄存器检查）和 121 项接口专项检查。负向回归只修改一处 RESULT 的期望值，两套模拟器均在同一次读响应退出并报告预期值与实际值。可在 `course/rtl` 目录生成该向量并直接运行已构建的测试程序，以保留正向波形：

```sh
sed 's/^R 18 448833bb$/R 18 448833ba/' vectors.txt > build/wrong-result.txt
vvp build/tb_qpu_axi_lite.vvp +vectors=build/wrong-result.txt
build/obj_axi/Vtb_qpu_axi_lite +vectors=build/wrong-result.txt
```

[通过的 Icarus 波形](../rtl/evidence/axi-iverilog.vcd) · [通过的 Verilator 波形](../rtl/evidence/axi-verilator.vcd)

| 验收层次 | 状态 |
| --- | --- |
| QEMU/rCore | 已有真 guest 的 [内核验收](kernel.md) |
| RTL 与总线接口 | Icarus 和 Verilator 执行共享寄存器向量与 AXI 自测，见仿真日志 |
| 综合、实现、板级时钟、资源和时序 | 待确认可用工具、许可证及目标设计约束 |
| 真实 FPGA 与 G4 硬件负载 | 待授权上板及确认接入拓扑。当前记录无设备时钟、真实中断延时或硬件负载数据 |

最小上板前置条件是确认一张获准使用的卡及其 BDF/使用窗口，明确加载指定用户镜像和运行测试的权限，并提供平台兼容的 Vivado/Vitis 工具与许可证。如果验收要求 rCore 直连，还需指定 RISC-V SoC 或软核系统及 IRQ 路由。先验证单任务的 VERSION、START、IRQ、RESULT 和 ACK，再重复并发、长短混合和 aging 压力用例。分别记录设备 tick 与主机时间，保留原始轨迹供 G4 分析。

### 重放只读服务器清点

在授权账号下执行以下命令并保存输出。它们读取已安装文件、sysfs 和设备节点的权限元数据。

```sh
date -u +%FT%TZ
uname -m
df -hP .
test ! -d /sys/firmware/devicetree/base || printf '%s\n' 'Firmware device tree present'
dpkg-query -W -f='${Package} ${Version}\n' 'xrt*' 'xilinx*' 2>/dev/null || true
find /opt/xilinx/platforms -maxdepth 3 -type f -name '*.xpfm' -printf '%P\n'
for tool in iverilog verilator vivado vitis v++ hw_server xsct bootgen platforminfo \
            yosys squeue sinfo qstat bjobs; do
    command -v "$tool" || printf '%s\n' "$tool: not on PATH"
done
for tool in xbutil xbmgmt xclbinutil; do
    test ! -x "/opt/xilinx/xrt/bin/$tool" || printf '%s\n' "/opt/xilinx/xrt/bin/$tool"
done
printf '%s\n' 'Development tool paths under /opt, /tools, /eda, /software, /usr/local:'
for root in /opt /tools /eda /software /usr/local; do
    if test -d "$root"; then
        find "$root" -maxdepth 4 \( -iname vivado -o -iname vitis -o -name v++ \
          -o -name hw_server -o -name xsct -o -name bootgen -o -name platforminfo \
          -o -name yosys \) -print 2>/dev/null || true
    fi
done
printf '%s\n' 'Xilinx PCI functions from sysfs:'
for pci in /sys/bus/pci/devices/*; do
    if test "$(cat "$pci/vendor")" = 0x10ee; then
        printf '%s %s:%s subsystem=%s driver=%s\n' "${pci##*/}" "$(cat "$pci/vendor")" \
            "$(cat "$pci/device")" "$(cat "$pci/subsystem_device")" \
            "$(basename "$(readlink "$pci/driver")")"
    fi
done
printf '%s\n' 'Render/management node mappings and permissions:'
for entry in /sys/class/drm/renderD*; do
    test -e "$entry/device" || continue
    printf '%s PCI=%s\n' "${entry##*/}" "$(basename "$(readlink -f "$entry/device")")"
done
for node in /dev/dri/renderD* /dev/xclmgmt*; do
    test -c "$node" || continue
    read_access=no
    write_access=no
    if test -r "$node"; then read_access=yes; fi
    if test -w "$node"; then write_access=yes; fi
    stat -c '%n mode=%a group-id=%g' "$node"
    printf 'account read=%s write=%s\n' "$read_access" "$write_access"
done
```
