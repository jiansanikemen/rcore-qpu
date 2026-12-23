# 工具链准备记录（2026-12-23，UTC+8）

基于 feat/toolchain 起点 ea1530f。仅完成材料准备，未安装工具链、编译、启动或运行 usertests。无系统配置或硬件操作。

## 已核实

16:44，服务器普通帐号 UID 1020，64 个逻辑 CPU 可见，1 分钟负载 11.70，可用内存 143 GiB，swap 已满，/home 余 329 GiB，使用率 96%。当时 ss -lntu 未见 6200/6201 监听。未见 srun、qsub 或 /etc/motd 资源说明，未取得管理员额外授权。项目私有目录 ~/ecnu-rcore-tc 权限 0700，含 downloads、tmp、logs 和已解压的 qemu-7.0.0，16:45:56 共约 1000 MiB。

Windows 用户目录 AppData/Local/Temp/ecnu-rcore-tc-ea1530f 存放 git archive 导出的 209476f27359b47cd6534ebb91afc5d01692b429 和两个公开 GitHub 仓库的 bare clone、git bundle create --all 结果。SCP 会话 48210 退出码 0。下列三份文件经 Windows Get-FileHash 与服务器 downloads 下 sha256sum 对照一致。

```text
06ab1b00f5a0fde281bf3b0f37c98eb746956c4959b547ed1426358810ab0019  baseline.tar.gz
016fe4de1ccea7d139fc4879fd4d182386580b623919d5c13d5e4787b545c021  lose-net-stack.bundle
f318046a60527110d0c727f69bde716e15d9cafc41eb7282c18a9eb98939d3fd  virtio-drivers.bundle
```

os/Cargo.toml 中短 rev 对应的 Windows 本地 Git 解析结果如下。

- https://github.com/yfblock/lose-net-stack → db4238008f0bb97f0b82550ef949c9a32ead59d2
- https://github.com/rcore-os/virtio-drivers → 4ee80e50babd681869f428ee026167bc12dc6856

服务器官方 HTTPS 下载所得 SHA-256（本次文件指纹，未单独验证上游签名）。

```text
f6b375c7951f728402798b0baabb2d86478ca53d44cedbefabbe1c46bf46f839  qemu-7.0.0.tar.xz
6d200dec3740d9ec4ec8d1180e25779c00bc749f94278c8b9021f5534db223fc  pixman-0.40.0.tar.gz
```

来源为 https://download.qemu.org/qemu-7.0.0.tar.xz 和 https://www.cairographics.org/releases/pixman-0.40.0.tar.gz 。系统 Meson 0.53.2、Ninja 1.11.1.git.kitware.jobserver-1，缺 /usr/include/libfdt*，QEMU 源包有 dtc，configure 支持 --meson=internal --enable-fdt=internal --enable-slirp=internal。

## 交接

下载会话 13527 交接前最后一次轮询仍在执行，16:45:56 时 rustup-init 为 6.3 MiB。命令在 curl 完成后自动执行 sha256sum -c rustup-init.sha256。若会话不能恢复，先查账号本人的下载进程及实际哈希，再决定是否补下载。

1. 先检查在途会话与文件状态。在 ~/ecnu-rcore-tc/downloads 中执行 sha256sum -c rustup-init.sha256，未通过前不要运行。不要覆盖在写文件。Rustup 官方地址 https://static.rust-lang.org/rustup/dist/x86_64-unknown-linux-gnu/rustup-init ，对应 .sha256 预期 dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13。
2. 复查资源后使用独立 RUSTUP_HOME、CARGO_HOME、TMPDIR、prefix、PATH 和 PKG_CONFIG_PATH，仅用户目录，nice -n 15，串行安排构建，每次最多 -j2。按 rust-toolchain.toml 的 stable、riscv64gc-unknown-none-elf 及组件，安装 README 的 cargo-binutils 0.3.3 并留版本。用 git clone --bare 从 bundle 恢复并验证上述 commit，Cargo 通过进程级 Git insteadOf 和 CARGO_NET_GIT_FETCH_WITH_CLI 取本地镜像，避免改原版源码或全局 Git。
3. 编译 Pixman 和 QEMU 7.0.0 riscv64-softmmu，保留 virtio 和 user 网络支持。解包独立 baseline，先运行 os/Makefile 的版本检查、构建和 TEST=1 测试，按原启动参数仅把 -netdev 改成 user,id=net0,restrict=on 并去掉所有 hostfwd，限时记录原始日志。核对 34 个正常用例、9 个预期异常用例与 Usertests passed!。将复现脚本、版本和实际证据保存到 course/scripts 及 course/docs/toolchain*。

