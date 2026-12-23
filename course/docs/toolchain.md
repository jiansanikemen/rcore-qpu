# rCore 基线工具链

基线为 rCore `209476f27359b47cd6534ebb91afc5d01692b429`。以下命令在 Linux x86_64 的专用用户目录执行。服务器使用 Ubuntu 20.04.6、GCC 9.4、Python 3.8、GNU Make、Ninja、pkg-config、glib-2.0 和 zlib。QEMU 使用源码包自带的 Meson、libfdt 和 slirp，并链接用户目录内的 Pixman。编译最多两个并行任务，使用 `nice -n 15`。

## 准备输入

在能访问 GitHub、已有基线提交的电脑上准备归档和 Git bundle。以下命令使用 Git Bash。将三个文件用已授权的文件传输方式放入 Linux 工具链目录的 `downloads/` 下。

```bash
git -C rcore-baseline archive --format=tar.gz -o "$PWD/baseline.tar.gz" \
  209476f27359b47cd6534ebb91afc5d01692b429
git clone --bare https://github.com/rcore-os/virtio-drivers virtio-drivers.git
git clone --bare https://github.com/yfblock/lose-net-stack lose-net-stack.git
git -C virtio-drivers.git bundle create "$PWD/virtio-drivers.bundle" --all
git -C lose-net-stack.git bundle create "$PWD/lose-net-stack.bundle" --all
```

Linux 下将本目录旁的 `course/scripts` 设为 `scripts` 的值。单独复制脚本时，四个脚本放在同一目录。

```bash
tc="$HOME/ecnu-rcore-tc"
scripts=/absolute/path/to/course/scripts
umask 077
mkdir -p "$tc/downloads"
(
    cd "$tc/downloads"
    curl -fLO https://download.qemu.org/qemu-7.0.0.tar.xz
    curl -fLO https://www.cairographics.org/releases/pixman-0.40.0.tar.gz
    curl -fLO https://static.rust-lang.org/rustup/dist/x86_64-unknown-linux-gnu/rustup-init
    curl -fLO https://static.rust-lang.org/rustup/dist/x86_64-unknown-linux-gnu/rustup-init.sha256
)
```

[准备记录](toolchain-preparation.md)保存了实际传输的文件指纹和 Git 依赖提交。转换归档或重新打包 Git 历史可能改变字节指纹。构建脚本检查 Git 提交身份。Rustup 安装包另与官方校验值核对。

## 构建并运行

```bash
bash "$scripts/build-rust-toolchain.sh" "$tc"
bash "$scripts/build-qemu-toolchain.sh" "$tc"
bash "$scripts/run-usertests.sh" "$tc"
```

Rust 目标为 `riscv64gc-unknown-none-elf`，使用 `rust-src`、`llvm-tools-preview`、`rustfmt` 和 `clippy`。Rust 构建使用 1.100.1，`cargo-binutils` 固定到 0.3.3。Rust、Cargo、Pixman 和 QEMU 均使用独立路径。让其他任务复用工具链时，可在其 Bash 会话执行 `source "$scripts/toolchain-env.sh" "$tc"`。Git URL 映射只在该会话及子进程内生效。

基线回归入口为原版 `os/Makefile` 的 `make run TEST=1`。启动器设为单核和无图形窗口，关闭 QEMU 监视器，保留原 RustSBI、加载地址和 virtio 设备。虚拟网卡使用 `restrict=on`，移除 UDP 6200 和 TCP 6201 转发。启动器保存构建及串口输出，核对 `Usertests passed!`、init 测试进程退出码 0 和宿主命令成功退出。原版套件有 34 个正常退出用例和 9 个预期异常退出用例。

QEMU 安装二进制位于 `$tc/prefix/bin/qemu-system-riscv64`。构建目录为 `$tc/qemu-build`。开发设备模型的任务可复用源码归档和 Pixman 前缀，单独应用补丁并设置构建目录。QEMU 日志保存在 `$tc/logs/qemu-build.log`，Rust 安装日志在 `$tc/logs/rust-install.log`，基线每次运行都保留独立的 `$tc/logs/usertests.*`。

## 实测结果

2026-12-23 在 FPGA 服务器的普通用户目录构建完成 Pixman 0.40.0 和 QEMU 7.0.0。构建使用 riscv64-softmmu、Meson 0.59.3 以及内置 libfdt、slirp。`ldd` 确认 Pixman 来自用户前缀。`-device help` 列出基线所需的 block、GPU、keyboard、mouse 和 net 五个 virtio 设备。`-machine virt,dumpdtb=...` 成功导出 3826 字节设备树。已保存[原始 QEMU 构建日志](toolchain-qemu-build.log)。

上游提交中的 `os/scripts/qemu-ver-check.sh` 使用 CRLF。Linux 的 `sh` 初次运行报 `\r: not found`。复现脚本只在服务器私有基线快照中把该文件转换为 LF，版本检查随后成功，脚本逻辑无修改。

QEMU 二进制 SHA-256 为 `3518b56fdec3a70f25308448c79856dc7b321ef1ed14b4701d3a4fedf2d209d3`。QEMU 原始构建日志在 Windows 和服务器的 SHA-256 均为 `52f4ed62f0cc62d29b7da4c96889f089cc036e79b0b101359cf03ee526a9060c`。

Rust 和基线回归仍在运行。
