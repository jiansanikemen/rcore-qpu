# U280 user-managed QPU

此路径将共享 QPU 寄存器逻辑装入 Alveo U280 的 PCIe 平台，通过 x86 Linux/XRT 访问。`qpu_u280` 只提供 32 位 AXI4-Lite 控制端口，保留 [课程寄存器偏移](../../protocol/mmio.md)。XO 使用 `user_managed` 控制协议，宿主使用 `xrt::ip` 的 32 位寄存器读写，控制语义由 QPU 实现。[AMD 的 user-managed 打包说明](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/Creating-User-Managed-RTL-Kernels) · [XRT 宿主访问](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/Working-with-User-Managed-Kernels)

`platforminfo` 将 U280 `xilinx_u280_gen3x16_xdma_1_202211_1` 的时钟 ID 2 列为 100 MHz，链接时将其分配给 `qpu_u280_1.ap_clk`。RTL 每 100 个时钟周期产生一个逻辑 tick，因而目标 tick 是 1 µs。`BUSY_LO/HI` 计数逻辑 tick，宿主程序另报一次轮询的墙钟耗时。

当前 U280 构建只支持轮询。宿主检查设备内部的 `IRQ_STATUS`，读取结果后写入 ACK，并核对状态和 pending 位清零。安装的 XRT 2.14 头文件包含通用 `xrt::ip::create_interrupt_notify()`，此镜像没有连接该 CU 的 PCIe 中断路径。AMD 的 Vitis 文档将标准 RTL kernel 中断约定用于 XRT 管理核，并在后续版本明确说明 user-managed RTL kernel 的宿主中断限制。RISC-V MMIO/PLIC 直连仍需独立平台。[Vitis 2022.2 中断约定](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/Interrupt) · [AMD 的 user-managed 宿主中断限制](https://docs.amd.com/r/2024.2-English/ug1700-vitis-accelerated-data-center/Interrupt)

## 离线构建

在服务器专用用户目录中准备源文件，保持 `course/rtl` 与 `course/hardware/u280` 的相对路径。当前环境使用共享 Vitis 2022.2 工具、XRT 2.14 和已安装的 U280 平台，本流程不安装系统软件。以下命令从项目根目录运行。

```sh
out=$(mktemp -d "$HOME/qpu-u280-build.XXXXXXXX")
cpus=$(python3 -c 'import os; print(",".join(map(str, sorted(os.sched_getaffinity(0))[:2])))')
df -hP "$out"
nice -n 15 taskset -c "$cpus" bash course/hardware/u280/build.sh package "$out"
nice -n 15 taskset -c "$cpus" bash course/hardware/u280/build.sh host "$out"
source /opt/xilinx/xrt/setup.sh
"$out/qpu_u280_smoke" --help
nice -n 15 taskset -c "$cpus" bash course/hardware/u280/build.sh link "$out" \
  > "$out/link-console.log" 2>&1
```

成功的 `package` 生成 `qpu_u280.xo`。`link` 保留综合和实现过程的报告及临时文件，并在生成镜像后离线读取元数据，保存 `xclbin.info` 和 `SHA256SUMS`。可通过 `tail "$out/link-console.log"`、`df -hP "$out"` 和 `du -sh "$out"` 检查进度和共享空间。构建不需要打开设备。

## 离线构建结果

Vivado 2022.2 生成的 XO 通过完整性检查，新封装通过 Verilator lint，XRT 2.14 宿主程序完成编译并通过无需设备的参数检查。[综合检查点](offline-build-checkpoint.log)

Vitis 的硬件链接于 2026-12-23 17:54:17 UTC 以状态 0 结束，用时 3 小时 33 分 29 秒。已核对 45,676,060 字节的 `qpu_u280.xclbin` 及其 SHA-256。镜像元数据列出 U280 平台 `xilinx_u280_gen3x16_xdma_1_202211_1` 和实例 `qpu_u280_1`。Vitis 报告注明主机可见的 PCIe CU 基址为 `0x800000`，宿主程序通过 XRT 使用相对寄存器偏移。

原始产物保留在服务器的 `~/rcore-qpu-u280.IIYe1Uvj/out`。从该目录执行 `sha256sum -c SHA256SUMS` 可复验 XO 和 xclbin。布线时序见 `reports/link/imp/impl_1_hw_bb_locked_timing_summary_routed.rpt`，原始实现和功耗日志见 `link/link/vivado/vpl/prj/prj.runs/impl_1/runme.log`，最终退出状态见 `build.status`。

| 核查项 | 结果 |
| --- | --- |
| Routed timing，全设计 | WNS +0.016 ns、TNS 0、WHS +0.006 ns、THS 0，报告中的 setup 和 hold 违规端点均为 0；253,540 条可布线网络全部布通，布线错误为 0 |
| QPU CU 时钟 | Routed checkpoint 中 `qpu_u280_1/ap_clk` 属于 `io_clk_freerun_00_clk_p`，周期 10.000 ns（100 MHz）。每 100 个周期产生 1 个逻辑 tick |
| Routed QPU CU 资源 | 323 LUT、322 FF、0 BRAM、0 DSP |
| Routed 完整设计资源（含 U280 平台） | 120,380 LUT、162,344 FF、199.5 BRAM tiles、4 DSP |
| 镜像中的 CU | `IP_LAYOUT` 的 `AP_CTRL_NONE`、`m_int_enable=0` 和基址 `0x800000`；XRT 使用 user-managed 寄存器访问 |

[最终构建与 routed 核查日志](linked-build-evidence.log)保存了原始输出摘录和哈希。离线核查 Tcl 和完整报告位于上述服务器目录的 `audit-routed.lfeyAjkq/`。

**当前镜像暂停上板。** Vivado 布线后功耗分析给出 `Vccint_io` 估算电流 7.643 A，超过该报告配置的 5.000 A 预算。分析采用无向量活动估算，工具标示置信度为 Low，并提示高扇出复位信号的活动设置可能影响精度。报告全芯片功耗预算通过，单电源轨超限仍需按对应平台预算和实际活动模型复核。Vitis 生成的实现脚本将 `HDPR-5` 降为警告。重新打开同一 routed checkpoint 后，该规则的严重级别为 Error，单项复查发现 0 处违规。只读复算从官方平台板卡模型确认了原 5 A 预算，并得到相同的 7.643 A。真机验收仍待电源轨核查通过。[电源轨复核及复现步骤](power-review.md) · [降电流方案筛查](low-power-screen.md)[AMD Vivado 功耗分析的活动输入](https://docs.amd.com/r/2022.2-English/ug907-vivado-power-analysis-optimization/Supported-Inputs)

这些数据来自离线构建和静态分析。实体板卡上的 x86 XRT 轮询、`IRQ_STATUS` 和 ACK 仍待验证，镜像也未提供宿主 PCIe IRQ。课程的 QEMU/rCore PLIC 路径有独立验收记录。[QEMU 验收](../../docs/qemu-validation.md)


## 获准后执行板卡测试

仅在电源轨告警已解决并确认卡位仍空闲且获准使用时执行。该测试会向指定板卡加载镜像。使用已确认的板卡分配与可加载时段，并在临执行前再次确认该卡的占用状态。命令要求完整的 PCI BDF 和明确的镜像路径，并校验镜像哈希。

```sh
(cd "$out" && sha256sum -c SHA256SUMS)
source /opt/xilinx/xrt/setup.sh
"$out/qpu_u280_smoke" --device "$allocated_bdf" --load "$out/qpu_u280.xclbin"
```

宿主测试先校验版本，再提交一个 20,000 tick 的任务，核对任务标识、结果、精确的 BUSY 计数增量、pending 和 ACK。随后提交零 tick 用例，核对错误码、中断状态和计数保留。采集的宿主时间是含 MMIO 与轮询的单次可见延迟，不能用作宿主中断延迟或 G4 的完整负载统计。
