# QPU 寄存器核心

`qpu_regs.sv` 实现 [MMIO/IRQ 协议](../protocol/mmio.md) 的单槽设备。成功结果为 32 位 `SEED ^ JOB_ID`。模块将执行状态、延迟计数、协议错误、完成挂起位和 IRQ 暴露给总线适配器。

| 端口 | 接法 |
| --- | --- |
| `clk_i` | 寄存器核心时钟，所有写入和复位均在上升沿处理 |
| `rst_i` | 同步高有效平台复位，清除 IRQ 使能和累积 BUSY 计数 |
| `tick_i` | 同步时钟使能，每个有效上升沿代表一个设备 tick。每拍一个 tick 时可接高电平 |
| `addr_i` | 32 位设备相对字节偏移。保留低两位和高位供非法偏移检测 |
| `wr_i`、`wdata_i`、`wstrb_i` | 每笔接受的写入在一个上升沿置 `wr_i`。对齐 32 位小端写使用 `wstrb_i = 4'hf`，其余选通记录 BAD_ACCESS |
| `rdata_o` | 组合读取当前地址，CONTROL 和非法偏移读零。适配器负责检查读访问宽度 |
| `irq_o` | 高有效电平，等于终态挂起位与 IRQ_ENABLE.bit0 的与值 |

START 边沿锁定 JOB_ID、EXEC_TICKS 和 SEED。从下一次有效 tick 起计数，第 EXEC_TICKS 个 tick 同时更新 BUSY 计数、STATUS、RESULT 和挂起位。零延迟 START 在接受该写入时进入 ERROR。忙时和终态禁止改写任务参数，ACK 后保留这些寄存器的值供下一次 START 使用。

同拍写入按边沿前的 STATUS 判定。平台复位优先于 RESET，RESET 优先于 tick。其他写入与 BUSY tick 独立处理，因此最后一拍收到非法 ACK 时仍会进入 DONE 并记录 BAD_STATE。最新协议错误覆盖旧码，正常完成保留该错误码，合法 START、ACK 和复位清除旧错误。IRQ_ENABLE 仅保留 bit0。BUSY 周期计数按 64 位回绕，软件用高位、低位、高位的顺序读取，高位不一致时重试。

板卡适配需要确定总线、基地址、IRQ 路径、时钟频率和跨时钟域同步方案。当前验证覆盖平台中立核心。综合布局布线、物理板和 rCore 实际 MMIO/IRQ 链路待验证。保留的执行故障码 4 需要可选的注入机制，当前核心没有故障注入端口。

## 运行仿真

在安装 GNU Make、Icarus Verilog、Verilator 和 C++ 编译器的 Linux 环境，从仓库根目录运行。

```sh
make -C course/rtl lint test
```

可以独立运行 `test-iverilog` 和 `test-verilator`。两者均生成 `course/rtl/build/` 下的 VCD，预期不符时以失败状态退出。用 GTKWave 打开 `build/iverilog.vcd` 或 `build/verilator.vcd`，查看 `tick_i`、`state`、`remaining`、`busy_cycles`、`pending` 和 `irq_o`。波形时标为仿真驱动设定的时间，协议比较使用逻辑 tick。验收记录在 [rtl-validation.md](../docs/rtl-validation.md)。

## 共用向量

[向量文件](vectors.txt) 由两个仿真入口共同消费。每条非空行由操作码和两个空白分隔的 32 位十六进制数构成，十六进制数省略 `0x`。首个非空白字符为 `#` 的行是注释。

| 格式 | 含义 |
| --- | --- |
| `P 0 0` | 平台复位 |
| `W offset value` | 写入相对字节偏移处的 32 位寄存器 |
| `R offset expected` | 检查读值 |
| `T 0 ticks` | 推进指定数量的逻辑 tick |
| `I 0 level` | 检查 IRQ 电平，值为 0 或 1 |

命令按顺序执行，只有 T 推进逻辑时间。QEMU 适配器可以根据其设备频率将 T 换成受控的虚拟时钟步进，W 和 R 使用 MMIO，I 采样设备中断线。当前两套 RTL 仿真均已消费该向量，QEMU 对同一文件的回放待联调。Icarus 还运行 RTL 专用场景，覆盖同拍写入、部分写选通、时钟停步、计数器进位和 64 位回绕。进位和回绕用 testbench 预置计数器后再经正常 tick 和寄存器接口检查，无需运行数十亿拍。

## AXI4-Lite 从端

`qpu_axi_lite.sv` 提供 32 位 AXI4-Lite 从端，内部继续使用 `qpu_regs.sv`。`make -C course/rtl lint test` 会跑寄存器回归和两套接口仿真。单独运行接口测试可选 `test-axi-iverilog` 或 `test-axi-verilator`。Verilator 运行有时序延迟的接口测试平台时需要支持 C++20 协程的 C++ 编译器。

接口接线、服务器 PCIe/XRT 拓扑、仿真日志和上板前置条件见 [FPGA 接入与验收记录](../docs/fpga-hardware.md)。
