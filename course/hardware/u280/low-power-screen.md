# U280 降电流方案筛查

**当前平台尚无经过验证、能把 `Vccint_io` 降到 5 A 内的候选方案。** 本次对照了 AMD 官方平台的原始块设计、链接后的块设计，以及 Vitis 2022.2 实际提供的选项。原实现和镜像继续留档，实体卡验收暂停。[筛查原始证据](low-power-screen-evidence.log) · [5 A 来源及离线复算](power-review.md)

## 目标量级和供电域

原报告中 `Vccint_io` 为 7.643 A，超出 5.000 A 预算 2.643 A，按报告的 0.850 V 计算约需削减 2.247 W。AMD 的 UltraScale+ 供电域表将 HBM 的 AXI switch、控制器、PHY、时钟与读写 I/O，以及部分高速 I/O 资源归入 `VCCINT_IO`；CLB、布线和通用时钟树主要列在 `VCCINT`。报告中的 18.597 W 是整块 `hmss_0` 的层级动态功耗估算，缺少按模块和电源轨交叉分解的依据。[AMD UltraScale+ 供电域表](https://docs.amd.com/r/2026.1-English/ug1556-power-design-manager/UltraScale-Power-Domains) · [U280 器件电源规范](https://docs.amd.com/r/en-US/ds923-virtex-ultrascale-plus/Power-On/Off-Power-Supply-Sequencing)

在冻结平台估算的量级比较中，即使把 QPU CU 报告中的全部 0.006 W 动态功耗都计入目标电源轨并全部消除，也只相当于约 0.007 A。当前 CU 的 323 LUT、322 FF 和分频计数器没有可覆盖 2.643 A 缺口的估算功耗。Vivado 的 `power_opt_design` 通过寄存器使能等手段降低逻辑动态功耗，这类优化可作用于用户逻辑，无法通过 CU 逻辑修改去掉平台 HBM 控制器与 PHY。[Vivado 2022.2 逻辑功耗优化命令](https://docs.amd.com/r/2022.2-English/ug835-vivado-tcl-commands/power_opt_design)

## 候选方案

| 方案 | 已核对的证据 | 结论 |
| --- | --- | --- |
| 取消 CU 的 HBM 映射 | QPU 已只有 AXI4-Lite 从口。镜像的 41 个内存条目均未分给 CU。官方 XSA 的原始 `ulp.bd` 和链接后的 `ulp.bd` 均包含 `hmss_0`。链接器保留 HBM 参考与工作时钟、管理 AXI、初始化完成和温度保护连接。现有工具的 `--connectivity.sp` 只映射 CU 端口，`spalloc` 用于额外 BRAM/URAM 分配 | 现有 CU 已用尽这条可控路径。未找到可从 kernel 链接选项关闭该平台 HBM 子系统的受支持方式 |
| 关停未绑定 QPU 的时钟或降低 CU 频率 | QPU 的 `ap_clk` 使用 ID 2 的固定 100 MHz 时钟，内部除以 100。已链接设计中的 300/500 MHz 时钟仍连接平台复位模块，HBM 工作时钟和参考时钟也有平台消费者 | `--clock.id` 和 `--clock.freqHz` 选择 CU 的时钟连接。现有 QPU 独立降频或门控无法解决平台 HBM 电源轨，平台时钟不作删改 |
| 换用兼容的轻量开发平台 | 已安装 XPFM、部署分区元数据及现有镜像均对应 `xilinx_u280_gen3x16_xdma_1_202211_1`，匹配的接口 UUID 为 `fb2b2c5a19ed63593fea95f51fbc8eb9`。检查了系统平台目录、Vitis 平台目录和官方 U280 发行资料 | 本次未发现同接口 UUID 的官方无 HBM 或低功耗版本。另一套 shell 需匹配部署环境和接口，平台名或板卡型号相同不足以确认兼容 |

[Vitis 2022.2 连接选项](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/connectivity-Options) · [Vitis 2022.2 平台时钟](https://docs.amd.com/r/2022.2-English/ug1393-vitis-application-acceleration/Identifying-Platform-Clocks) · [AMD U280 平台标识](https://docs.amd.com/r/en-US/ug1120-alveo-platforms/U280-Gen3x16-XDMA-base_1-Platform) · [XRT 2022.2 分区兼容规则](https://xilinx.github.io/XRT/2022.2/html/platforms_partitions.html)

## 复核和验收

筛查只读取现有构建文件和安装包，执行了 `v++ --link --help` 读取选项，没有启动链接。原 XO、xclbin 和 SHA-256 均已复验，沿用原仿真、时序和 DRC 证据。当前没有硬件拓扑候选进入新构建，也没有运行实体卡。

在服务器使用以下路径复核两个块设计。在导出的 JSON 中对照 `components`、`nets` 和 `interface_nets`，尤其是 `hmss_0`、`ulp_ucs_aclk_kernel_00`、`ulp_ucs_aclk_kernel_01` 和 `qpu_u280_1`。原日志提供两个块设计的 SHA-256。

```sh
out="$HOME/rcore-qpu-u280.IIYe1Uvj/out"
xsa=/opt/xilinx/platforms/xilinx_u280_gen3x16_xdma_1_202211_1/hw/hw.xsa
board_bd=bd/202211_1_dev.srcs/sources_1/bd/ulp/ulp.bd
unzip -p "$xsa" "$board_bd" | sha256sum
sha256sum "$out/link/link/vivado/vpl/prj/prj.srcs/my_rm/bd/ulp/ulp.bd"
(cd "$out" && sha256sum -c SHA256SUMS)
```

下一步由平台管理员确认是否有**兼容当前部署分区且经验证可降低 HBM 供电负载的官方 XSA**，或提供明确分配的另一套合规平台。若目标是判定当前配置的实际安全裕量，则需要经平台方验证的同配置参考功耗或覆盖初始化和运行工况的活动数据。候选获批后，才在独立目录构建一次，依次验证 AXI-Lite／1 MHz 协议 tick、布线时序、DRC 和原 5 A 预算，再决定是否上板。
