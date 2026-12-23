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

## 已验证阶段

Vivado 2022.2 已生成通过完整性检查的 XO。新封装通过 Verilator lint，XRT 2.14 宿主程序已编译并通过帮助及无效设备参数检查。Vitis 的离线链接已完成系统连接和块设计生成，综合许可证已成功签出。[构建检查点](offline-build-checkpoint.log)保存了工具输出、XO 与宿主二进制哈希、源文件哈希和正在综合时的检查点列表。

该记录采集时，平台块级综合仍在后台运行。最终实现、时序、xclbin 哈希与实体卡验收尚待完成。

## 获准后执行板卡测试

该测试会向指定板卡加载镜像。使用已确认的板卡分配与可加载时段，并在临执行前再次确认该卡的占用状态。命令要求完整的 PCI BDF 和明确的镜像路径，并校验镜像哈希。

```sh
(cd "$out" && sha256sum -c SHA256SUMS)
source /opt/xilinx/xrt/setup.sh
"$out/qpu_u280_smoke" --device "$allocated_bdf" --load "$out/qpu_u280.xclbin"
```

宿主测试先校验版本，再提交一个 20,000 tick 的任务，核对任务标识、结果、精确的 BUSY 计数增量、pending 和 ACK。随后提交零 tick 用例，核对错误码、中断状态和计数保留。采集的宿主时间是含 MMIO 与轮询的单次可见延迟，不能用作宿主中断延迟或 G4 的完整负载统计。
