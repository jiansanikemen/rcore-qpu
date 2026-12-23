# 构建和测试课程 QPU

补丁以 QEMU 7.0.0 的官方发布包为基线。补丁包含 SysBus 设备、RISC-V `virt` 接线、Meson 集成和设备树节点。查阅 [MMIO 协议](../protocol/mmio.md) 和 [内核接入参数](../docs/qemu-platform.md)。

## 构建与启动

需要 Linux 上的 QEMU 7.0.0 构建依赖和 Python 3。环境分支已准备官方源码归档、Pixman 和用户态构建配置。共享服务器上应与工具链任务错开编译。已有补丁版 `qemu-system-riscv64` 时可直接进入下一节。

使用独立源码目录应用补丁。下例假定工具链目录为 `$HOME/ecnu-rcore-tc`，在课程仓库根目录执行。需要独立构建时才执行 configure 和 make。

```sh
course_repo=$(pwd)
tc="$HOME/ecnu-rcore-tc"
qpu_work="$HOME/ecnu-rcore-qpu"
mkdir -p "$qpu_work"
tar -xf "$tc/downloads/qemu-7.0.0.tar.xz" -C "$qpu_work"
qemu_src="$qpu_work/qemu-7.0.0"
patch="$course_repo/course/qemu/qemu-7.0.0-course-qpu.patch"
git -C "$qemu_src" apply --check --whitespace=error "$patch"
git -C "$qemu_src" apply --whitespace=error "$patch"

mkdir -p "$qpu_work/build"
(
    cd "$qpu_work/build"
    export PKG_CONFIG_PATH="$tc/prefix/lib/pkgconfig"
    "$qemu_src/configure" --target-list=riscv64-softmmu \
        --meson=internal --enable-fdt=internal --enable-slirp=internal \
        --disable-docs --disable-werror --disable-tools --disable-gtk --disable-sdl \
        --extra-ldflags="-Wl,-rpath,$tc/prefix/lib"
    nice -n 15 ninja -j1 qemu-system-riscv64
)
```

补丁后的普通 `-machine virt` 在默认 PLIC 模式下自动接入 QPU，原 rCore 的 QEMU 启动参数可继续使用。生成的设备树包含 `/soc/qpu@10009000`，兼容字符串为 `rcore,course-qpu`。自定义 DTB 时须自行描述节点。选择 APLIC 或 IMSIC 时保持原机器配置。

## QTest

```sh
set -o pipefail
python3 course/qemu/qtest_course_qpu.py \
    "$HOME/ecnu-rcore-qpu/build/qemu-system-riscv64" 2>&1 | tee qemu-qpu-qtest.log
```

传入工具链组提供的补丁版二进制路径亦可。脚本启动真实 QEMU 进程，以本地 Unix 套接字向 QTest 发送访存和时钟命令，以 QMP 请求整机复位。覆盖无效命令、地址、访问宽度和对齐、任务参数锁存、完成前后边界、错误码、IRQ 屏蔽、PLIC S 模式 claim 与 complete、零延时、ACK 和两类复位、最大任务时长及 BUSY 计数跨 32 位。退出码为 0 时全部断言通过。设备线是否送达 PLIC 通过 pending 和 claim 观测。rCore ISR 和系统调用还需端到端测试。检查记录见 [验证证据](../docs/qemu-validation.md)。

QTest 默认直接读取同一检出的 `course/rtl/vectors.txt`。独立设备分支可以从已验收的版本提取向量，并通过 `--vectors` 传入。

```sh
vectors=$(mktemp)
git show a602806:course/rtl/vectors.txt > "$vectors"
python3 course/qemu/qtest_course_qpu.py --vectors "$vectors" \
    "$HOME/ecnu-rcore-qpu/build/qemu-system-riscv64" 2>&1 | tee qemu-qpu-qtest.log
```

向量中的读写使用 32 位 QTest 访存，逻辑 tick 乘以 1000 ns 后推进虚拟时间，平台复位使用 QMP。IRQ 检查读取尚未 claim 的 PLIC 源 12 挂起位。固定向量包含 175 条操作和 127 项检查。回放结束后脚本执行整机复位，再进行 QEMU 专项测试。向量不符时错误消息包含文件、行号和操作。

## 虚拟时间与复位

START 起每满 1000 ns 虚拟时间经历一个设备周期。设备用一个虚拟定时器派发完成事件。BUSY 期间读计数器会加上已过去的整周期，完成回调同时累计最后一拍、公布结果和置位挂起。长时长只调度一次完成回调。整机暂停时设备时钟随 QEMU 虚拟时间暂停。

MMIO 命令按 QEMU 处理该命令时的状态判定。完成回调之前收到的 RESET 取消完成，并保留已过去的 BUSY 周期。QTest 完成 `clock_step` 后再发送的命令属于后续事件，无法取消已经执行的回调。CONTROL 读零，IRQ_ENABLE 写入仅取 bit0。最新的协议错误覆盖旧码，普通成功完成保留已有错误码，直到 ACK 或 RESET 清除。协议预留的执行故障码 4 未接入测试钩子。
