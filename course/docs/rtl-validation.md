# RTL 仿真验收

在 FPGA 服务器的独立用户目录使用 Icarus Verilog 12.0、Verilator 5.037 和 G++ 9.4 运行。源码和 VCD 的 SHA-256、工具版本、编译命令及模拟器输出均在 [simulation.log](../rtl/evidence/simulation.log)。日志中的工作目录以 `<rtl-workdir>` 代替。仓库内的入口和文件格式见 [RTL README](../rtl/README.md)。

| 验收项 | 实际结果 |
| --- | --- |
| Icarus 共用协议向量 | 175 条操作，127 项读值或 IRQ 检查通过 |
| Icarus 边沿与写选通 | 26 项检查通过，覆盖 START 同拍 tick、停步、部分 RESET 写入、完成同拍 ACK、RESET 和平台复位优先级 |
| Icarus 计数进位与回绕 | 8 项检查通过。testbench 将计数器置于边界，正常 tick 后读取两半寄存器 |
| Verilator | `-Wall` lint 通过，同一份共用向量的 127 项检查通过 |
| 失败路径 | 将成功 RESULT 的预期值改为错误值，两套入口均在该行报告实际值并以非零状态退出 |
| 总线适配、板级布线、真实 FPGA MMIO/IRQ | 待确认分配板卡和接入拓扑后验证 |
| QEMU 同向量回放 | 待联调 |

[波形 Icarus](../rtl/evidence/iverilog.vcd) · [波形 Verilator](../rtl/evidence/verilator.vcd) · [错误预期验证日志](../rtl/evidence/wrong-result.log)

## 复现失败路径

从仓库根目录进入 `course/rtl`，执行以下命令。两次测试应在同一条 RESULT 检查处失败。最后一次测试重新生成通过版本的 VCD。

```sh
cd course/rtl
mkdir -p build
sed 's/^R 18 448833bb$/R 18 448833ba/' vectors.txt > build/wrong-result.txt
make test-iverilog VECTORS=build/wrong-result.txt
make test-verilator VECTORS=build/wrong-result.txt
make test
```
