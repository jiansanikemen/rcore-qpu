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

Linux 下将项目根目录下的 `course/scripts` 路径赋给 `scripts`。单独复制脚本时，四个脚本放在同一目录。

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

QEMU 安装二进制位于 `$tc/prefix/bin/qemu-system-riscv64`。构建目录为 `$tc/qemu-build`。开发设备模型的任务可复用源码归档和 Pixman 前缀，单独应用补丁并设置构建目录。QEMU 日志保存在 `$tc/logs/qemu-build.log`，Rust 安装日志在 `$tc/logs/rust-install.log`，基线每次保留独立的 `$tc/logs/usertests.*` 与对应的 `.status` 文件，后者分别记录宿主 Make 和日志写入结果。

### 用相同依赖复跑

在完成工具链安装和基线解包后，把归档的依赖锁文件复制到专用基线副本。已有工具链的服务器可以从这里开始。

```bash
source "$scripts/toolchain-env.sh" "$tc"
evidence="$scripts/../docs/toolchain-evidence"
for package in os user easy-fs-fuse; do
    install -m 600 "$evidence/$package.lock" "$tc/baseline/$package/Cargo.lock"
    (
        cd "$tc/baseline/$package"
        nice -n 15 cargo fetch --locked
    )
done
(
    cd "$tc/baseline/easy-fs-fuse"
    nice -n 15 cargo build --frozen --release --jobs 2
)
CARGO_NET_OFFLINE=true bash "$scripts/run-usertests.sh" "$tc"
```

缓存已完整时可跳过 `cargo fetch`。如 crates.io 索引连接不稳定，可对尚未缓存的包在对应目录运行 `CARGO_HTTP_MULTIPLEXING=false CARGO_HTTP_TIMEOUT=18 CARGO_NET_RETRY=1 nice -n 15 cargo fetch --locked`。复跑仍使用基线 Makefile，保留三份依赖锁文件。

## 实测结果

2026-12-23 在 FPGA 服务器的普通用户目录构建完成 Pixman 0.40.0 和 QEMU 7.0.0。构建使用 riscv64-softmmu、Meson 0.59.3 以及内置 libfdt、slirp。`ldd` 确认 Pixman 来自用户前缀。`-device help` 列出基线所需的 block、GPU、keyboard、mouse 和 net 五个 virtio 设备。`-machine virt,dumpdtb=...` 成功导出 3826 字节设备树。已保存[原始 QEMU 构建日志](toolchain-qemu-build.log)。

上游提交中的 `os/scripts/qemu-ver-check.sh` 使用 CRLF。Linux 的 `sh` 初次运行报 `\r: not found`。复现脚本只在服务器私有基线快照中把该文件转换为 LF，版本检查随后成功，脚本逻辑无修改。

QEMU 二进制 SHA-256 为 `3518b56fdec3a70f25308448c79856dc7b321ef1ed14b4701d3a4fedf2d209d3`。QEMU 原始构建日志在 Windows 和服务器的 SHA-256 均为 `52f4ed62f0cc62d29b7da4c96889f089cc036e79b0b101359cf03ee526a9060c`。

Rustup 1.29.4、Rust/Cargo 1.100.1、LLVM 23.1.5 与 cargo-binutils 0.3.3 已安装到专用目录。Rust 编译器提交为 `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf`。官方下载出现长时间降速时，从镜像取得的 Rust 编译器、Cargo 和主机标准库均用官方发行清单的 SHA-256 校验。中断的安装目录已保留在 `$tc/rustup-interrupted.KGJ1bX`。完整的版本、目标和校验值见[版本记录](toolchain-evidence/versions.txt)及[Rust 安装日志](toolchain-evidence/rust-install.log)。

`easy-fs-fuse` 首次构建因 crates.io 索引超时退出。利用本地索引生成其锁文件后，使用 `cargo fetch --locked` 下载剩余固定版本。复跑前验证 `cargo build --frozen --release` 成功。三份锁文件在完整离线复跑前后的 SHA-256 一致。见[首次构建日志](toolchain-evidence/usertests-index-timeout.log)和[依赖下载日志](toolchain-evidence/fs-fetch.log)。

2026-12-23 的两次基线运行均从 RustSBI 0.3.1 进入单核 rCore，串口输出 `Usertests passed!`。离线复跑中独立统计到 43 项退出记录，其中 34 项正常退出、9 项按预期异常退出。测试 init 退出码为 0，宿主 Make 和日志写入也均返回 0。按上游归档逐字节核对 171 个文件，唯一差异是上述 CRLF 转 LF。见[首次通过的日志](toolchain-evidence/usertests-first-pass.log)、[离线复跑日志](toolchain-evidence/usertests-offline.log)、[宿主退出状态](toolchain-evidence/usertests-offline.status)和[校验清单](toolchain-evidence/SHA256SUMS)。

服务端离线复跑对应的原始路径为 `$tc/logs/usertests.JA0kSj` 与 `$tc/logs/usertests.JA0kSj.status`。验收范围是 QEMU 单核上的原版 rCore，物理 FPGA 和项目 QPU 接入仍待各自验证。
