# QEMU 设备验证记录

2026-12-23，Windows，本分支 `feat/qemu-device`。Git 2.54.0.windows.1，Python 3.14.4，GCC tdm64-1 10.3.0。

## 已验证

官方发布包来自 [download.qemu.org](https://download.qemu.org/qemu-7.0.0.tar.xz)。下载通过本机已有的代理，未调整全局配置。包的 SHA-256 与工具链分支记录一致。

```text
f6b375c7951f728402798b0baabb2d86478ca53d44cedbefabbe1c46bf46f839  qemu-7.0.0.tar.xz
601c611e939ca869e1bd988d12ce69e786e8848172be62f3bf9500fd3e0640a1  qemu-7.0.0-course-qpu.patch
03511b37a16aa67677063c36ab1982b24e2b5ba79ca3fff6703c40cfddda0c7f  qtest_course_qpu.py
```

从发布包提取对应源码到本地忽略目录。前向检查、实际应用与反向检查均以退出码 0 完成。实际应用输出如下。

```text
Applied patch course/qemu/.cache/qemu-7.0.0/hw/riscv/virt.c cleanly.
Applied patch course/qemu/.cache/qemu-7.0.0/include/hw/riscv/virt.h cleanly.
Applied patch course/qemu/.cache/qemu-7.0.0/hw/riscv/meson.build cleanly.
Applied patch course/qemu/.cache/qemu-7.0.0/hw/riscv/course-qpu.c cleanly.
Applied patch course/qemu/.cache/qemu-7.0.0/include/hw/riscv/course-qpu.h cleanly.
```

官方 `scripts/checkpatch.pl --no-tree --no-signoff` 检查 424 行，0 个错误和 1 条新增文件的 MAINTAINERS 提醒，退出码 1。此补丁用于课程仓库。`py course/qemu/qtest_course_qpu.py --help` 退出码 0。

另用本地 C 烟雾测试编译实际补丁的寄存器处理与计数逻辑。测试从已应用的 C 文件提取 QOM 初始化前的代码，替换 QEMU 头文件、时钟、定时器和 IRQ API，按指定时间手动调用完成回调。临时文件位于 `course/qemu/.cache/smoke.c`。使用 `gcc -std=c11 -Wall -Wextra -Werror smoke.c -o smoke.exe` 编译，执行退出码 0。

```text
PASS same virtual instant: RESET before callback suppresses final tick
PASS terminal errors, timer range, counter carry, IRQ gating and platform reset
```

## 待验证

尚未使用 QEMU 构建目录编译或链接设备，未在真实 QEMU 进程中运行 QTest。记录时 `feat/toolchain` 的最新提交为 `7e77e49`，文档中的基线运行仍待完成，Windows 上没有可用的补丁版 QEMU。需要工具链基线交接后运行 [构建与测试命令](../qemu/README.md)，采集 QEMU 版本、命令、完整输出与退出码。真实 MMIO、设备树、PLIC 走线及 rCore ISR 端到端状态仍待实测。
