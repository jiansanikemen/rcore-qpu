# U280 电源轨离线复核

**真机验收暂停。** 对原 routed implementation 的独立只读复算再次得到 `Vccint_io` **7.643 A**，超出平台板卡模型的 **5.000 A** 预算。已生成的 xclbin 哈希通过复验，仍保留在服务器。课程的实体 FPGA 验收和板上性能记录待完成。

## 预算来源与复算

已安装平台为 `xilinx_u280_gen3x16_xdma_1_202211_1`。其 `hw/hw.xsa` 内的 `board/1.3/board.xml` 与 Vitis 解出的板卡文件逐字节一致。原 Vivado 工程使用 `xilinx.com:au280:part0:1.3`，并指向这份解出的文件。XML 的 `SUPPLY_CURRENT_BUDGET` 直接给 `VCCINT_IO` 设定 5 A，同时给全芯片功耗设定 160 W。复算前的 `report_operating_conditions` 再次显示 0.850 V 和 5.000 A。AMD UG907 说明板卡文件通常提供各供电源或电源轨的预算，Vivado 按每一路电流独立核查。[AMD UG907 2022.2 电源轨管理](https://docs.amd.com/r/2022.2-English/ug907-vivado-power-analysis-optimization/Power-Rail-Creation-and-Management)

| Vivado 报告项 | 原链接报告和只读复算 |
| --- | ---: |
| `Vccint_io` 动态电流 | 6.799 A |
| `Vccint_io` 静态电流 | 0.844 A |
| `Vccint_io` 总电流 | 7.643 A |
| `Vccint_io` 预算与裕量 | 5.000 A，−2.643 A，违规 |
| 芯片总功耗与预算 | 37.348 W / 160.000 W，通过 |

## 平台功耗和活动假设

动态功耗层级给出 `level0_wrapper` 27.242 W、基础平台 `blp` 8.482 W 和用户区 `ulp` 18.692 W。用户区中平台的 HBM 子系统 `hmss_0` 为 18.597 W，课程 CU `qpu_u280_1` 为 0.006 W。这些层级值涵盖各供电源，报告未提供层级与单轨的交叉分解，因此无法将 7.643 A 分配给特定模块。

生成的 HBM IP 网表为全部 32 个伪通道配置 40% 读、40% 写，两栈的页命中率为 75%。镜像元数据的 41 个内存条目均为未使用，课程 CU 只接 AXI-Lite 控制口。这些值描述了平台自带 HBM 功耗模型和镜像的连接，实际平台在运行和初始化期间的活动还需独立核实。[AMD UG907 2022.2 HBM 功耗参数](https://docs.amd.com/r/2022.2-English/ug907-vivado-power-analysis-optimization/Power-Analysis-of-Virtex-UltraScale-HBM)

复算使用 Vivado 的无向量传播，报告未加载 SAIF。超过 75% 的输入缺少用户指定活动，内部节点中用户指定活动的比例不足 25%，整体置信度为 Low。以扇出至少 200 筛选，Advisor 的 9 条复位或置位过度告警均在基础平台 `blp` 下。前三项分别是 CMC 和 ERT 的同步复位（扇出 745、725），以及 PCIe 的低有效 `sys_rst_n_sync[3]`（扇出 624）。课程 CU 的低有效 `ap_rst_n` 在模型中高电平概率为 1，翻转率为 0。以上均为模型输出，当前报告无法量化这些平台控制网络对 `Vccint_io` 超限的单独影响。[AMD UG907 2022.2 活动诊断](https://docs.amd.com/r/2022.2-English/ug907-vivado-power-analysis-optimization/Power-Constraints-Advisor)

## 复现与后续

在服务器保存项目源码的目录执行以下命令。复核读取原 `prj.xpr` 的 `impl_1`，将新报告写到独立目录。完整复算报告和活动报告保存在原输出目录下的 `audit-power.HCFueX66/`，原实现报告仍在 `link/link/vivado/vpl/prj/prj.runs/impl_1/runme.log`。[复算日志摘录](power-review-evidence.log) · [执行的 Tcl](review-power.tcl)

```sh
out="$HOME/rcore-qpu-u280.IIYe1Uvj/out"
review_tcl="$PWD/course/hardware/u280/review-power.tcl"
review_dir=$(mktemp -d "$out/audit-power.XXXXXXXX")
cpus=$(python3 -c 'import os; print(",".join(map(str, sorted(os.sched_getaffinity(0))[:2])))')
source /home/tools/Vitis/2022.2/settings64.sh
(
  cd "$review_dir" &&
  nice -n 15 taskset -c "$cpus" vivado -mode batch -nojournal -log review-vivado.log \
    -source "$review_tcl" -tclargs "$out/link/link/vivado/vpl/prj/prj.xpr" > review-console.log 2>&1
)
```

本次复算沿用原电流预算、电压和活动输入，未重新综合或链接。再次链接同一平台与同一活动输入无法确认实际用电。下一步请平台管理员核对该 U280 板卡及 shell 版本的电源轨映射和原 5 A 预算，并提供同平台、同 HBM 配置可比的参考功耗报告，或经验证且覆盖 PCIe、HBM 初始化和拟运行工况的活动数据。在原预算下复核满足要求后，再进行获准的板上 MMIO、`IRQ_STATUS` 和 ACK 测试。
