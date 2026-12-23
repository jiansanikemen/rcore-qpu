# QEMU 7.0.0 virt 的 QPU 地址和中断分配

适用范围为打上课程设备补丁的 riscv64 单核 virt 机器，使用默认的 SiFive PLIC。寄存器定义遵循 [MMIO 协议](../protocol/mmio.md)。已在补丁版 QEMU 的设备树和 PLIC QTest 中核实以下配置。见 [验证记录](qemu-validation.md)。

| 参数 | 取值 |
| --- | --- |
| MMIO 基址 | 0x1000_9000 |
| 映射大小 | 0x1000 字节，最后一字节为 0x1000_9fff |
| 寄存器访问 | 小端，4 字节对齐的 32 位读写 |
| PLIC 中断源 | 12，高电平有效，hart 0 的 S 模式上下文 |
| 虚拟设备时钟 | 1 MHz，每 tick 为 QEMU 虚拟时间 1 μs，即 1000 ns |

## 核对依据

- [v7.0.0 的 virt.c](https://github.com/qemu/qemu/blob/v7.0.0/hw/riscv/virt.c) 中 virt_memmap 给出 UART 起点 0x10000000、virtio 起点 0x10001000 和步长 0x1000、fw_cfg 起点 0x10100000。机器初始化循环映射八个 virtio 设备，最后一页结束于 0x10008fff。QPU 占紧接着的一页，整体位于 fw_cfg 之前。
- [同版 virt.h](https://github.com/qemu/qemu/blob/v7.0.0/include/hw/riscv/virt.h) 与 virt.c 中的连线给出 virtio 1–8、UART 10、RTC 11、PCIe 32–35。12 处于 PLIC 源范围内，未与上述设备共用。
- [SiFive PLIC 实现](https://github.com/qemu/qemu/blob/v7.0.0/hw/intc/sifive_plic.c) 在 claim 时清除控制器的 pending 位。设备自身的 IRQ_STATUS 须由驱动单独确认。

## rCore 接入

1. [板级文件](../../os/src/boards/qemu.rs) 在基线版本中从 0x10000000 映射 0x9000 字节。追加一页 (0x1000_9000, 0x1000)，或把原长度扩至 0xa000，二者选一。仅供内核访问。
2. 初始化时核对 VERSION 等于 0x00010000。配置 PLIC 源 12 的优先级为 1、hart 0 的 S 模式阈值为 0，启用该源，在 irq_handler 增加对应分支，再开启设备 IRQ_ENABLE。
3. 按顺序写 JOB_ID、EXEC_TICKS、SEED，最后写 START。使用 volatile 访问及适当的 I/O 屏障。以微秒为实验单位时，正整数可直接写入 EXEC_TICKS，须检查 u32 上限。BUSY_CYCLES 按高、低、高重读法采样。
4. claim 到 12 后，核对设备挂起位、终态及任务编号，读取结果和错误码，再写 ACK，最后 complete 源 12。复位后迟到的无效中断仍须 complete，不向 IDLE 写 ACK。下一次派发应在确认上一中断后进行。
