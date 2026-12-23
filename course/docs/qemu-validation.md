# QEMU 设备验证记录

2026-12-23，Windows，本分支 `feat/qemu-device`。Git 2.54.0.windows.1，Python 3.14.4，GCC tdm64-1 10.3.0。

## Windows 补丁与宿主检查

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

## 共享 RTL 向量回放

输入从 `a602806:course/rtl/vectors.txt` 提取。Git blob 为 `eeba4139aa9fa5a219467752bdca7f3004aab2ef`，提取副本的 `git hash-object` 与该值一致。向量包含 37 次写入、109 次读值检查、9 次推进时间、18 次 IRQ 检查及 2 次平台复位。

使用新增的 Python 向量解析器和回放函数，连接由已应用补丁的 C 设备逻辑编译成的本地测试库。GCC 命令为 `gcc -std=c11 -Wall -Wextra -Werror -shared vector-native.c -o vector-native.dll`，缓存中的 `vector-native.py` 通过相同的解析与调度函数调用 C 核心。该次运行用宿主测试桩提供时钟、定时器和 IRQ，未启动 QEMU。

```text
PASS actual QPU C core with host stubs: 175 operations, 127 checks
PASS mismatch reports course\qemu\.cache\vectors-a602806.txt:6
PASS rejects empty, malformed and out-of-page vectors
```

共享向量适配后的 QTest 脚本 SHA-256 为 `ade16c00663e083f9399ab0ae1cb8ec8b28d8fda5917e7d4f3570a36426d26df`。本次 `--help` 和宿主回放命令均退出 0，随后在 Linux 上完成真实 QEMU 回放。

## 真实 QEMU 7.0.0

2026-12-23 17:03:56–17:11:22（UTC+8）在 Linux x86_64 独立用户目录构建和运行。工具链为 GCC 9.4.0、Meson 0.59.3、Ninja 1.11.1、Python 3.8.10 和已安装的 Pixman 0.40.0。构建采用 `riscv64-softmmu`、内置 libfdt 和 slirp、`nice -n 15 ninja -j1 qemu-system-riscv64`。开始前检查了当前用户的编译进程和可用资源，原版 QEMU 的二进制 SHA-256 在构建前后相同。

```text
[1304/1433] Compiling C object libqemu-riscv64-softmmu.fa.p/hw_riscv_virt.c.o
[1305/1433] Compiling C object libqemu-riscv64-softmmu.fa.p/hw_riscv_course-qpu.c.o
[1433/1433] Linking target qemu-system-riscv64
```

使用正式脚本 `python3 -B qtest_course_qpu.py --vectors vectors-a602806.txt build/qemu-system-riscv64` 启动补丁版。退出码 0，检查覆盖全部 175 条 RTL 向量操作中的 127 项断言，以及虚拟时钟完成边界、最大延时 BUSY 进位、非法访问、ACK 和 RESET。PLIC 的专项测试确认 hart 0 S 模式可 claim 源 12，在设备 ACK 后 complete，随后 claim 返回 0。日志见 [QTest 原始输出](../qemu/evidence/qtest.log)。

另用补丁二进制在默认 PLIC 机器上执行 `-machine virt,dumpdtb=logs/qpu-virt.dtb -smp 1 -m 128M -bios none -display none -serial none -monitor none`。解析结果确认 `/soc/qpu@10009000` 的 compatible、窗口、IRQ、频率和 interrupt-parent，父节点为 `/soc/plic@c000000`。导出和检查均退出 0。日志见 [设备树检查输出](../qemu/evidence/qpu-dtb-check.log)。

```text
012f274d6ab861f8e7d8c675767b0b727f1160bc9be57785d662f691ed207561  patched qemu-system-riscv64
3518b56fdec3a70f25308448c79856dc7b321ef1ed14b4701d3a4fedf2d209d3  baseline qemu-system-riscv64
84b61f211f361a83245af72e303b1712326b375bea638221130c5094827773bb  qtest.log
c7db518b6dddb951596287f976fe3aa3a180d3fe5edb4932c6d47cbb1d46320f  qpu-virt.dtb
dd2eb641e8e6067e4fca30eb879e452e00d8152a1b7d8c6da0316f48d09fa803  qpu-dtb-check.log
```

### 待验证

rCore 驱动的 ISR、系统调用和调度路径由内核与集成任务进行端到端验证。
