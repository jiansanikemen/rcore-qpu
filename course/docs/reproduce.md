# 复现清单

从仓库根目录运行下列命令。离线复查只需 Git 与 Python 3.10 或更新版本。完整 QEMU 和 RTL 复跑在 Linux x86_64 用户工作目录进行，原始日志及生成文件保存在本次运行专用目录。

## 1. 版本、输入和环境

| 对象 | 归档记录 |
| --- | --- |
| 上游 rCore-Tutorial-v3 ch9 | `209476f27359b47cd6534ebb91afc5d01692b429`，本地标签 `rcore-baseline`。[工具链记录](toolchain.md) |
| 已验收代码 | 集成基点 `75ac0f78a7228bb3efe794995706fd9df530d3fb`。guest 自测运行源码 `7dc55df3d17187ca60625d9c7f1d24f50922f6b8`。QEMU 验收记录 `06b6e227f4df9228c719e5f79f562ad4f720d85c`。AXI 集成 `64a17fb3d53ba82403358eaa5637bd3a613472c5`。[guest](kernel.md) · [QEMU](qemu-validation.md) · [AXI](fpga-hardware.md) |
| rCore 构建 | Rust/Cargo 1.100.1，rustup 1.29.4，LLVM 23.1.5，cargo-binutils 0.3.3，目标 `riscv64gc-unknown-none-elf`，RustSBI 0.3.1。[工具版本](toolchain-evidence/versions.txt) · [guest 配置](kernel.md) |
| QEMU | 7.0.0 官方源码，两份独立构建，目标 `riscv64-softmmu`。GCC 9.4.0、Meson 0.59.3、Ninja 1.11.1、Python 3.8.10、Pixman 0.40.0。[构建与验收](qemu-validation.md) |
| QEMU 平台 | 单 hart，`virt` 默认 PLIC，QPU `0x1000_9000`、4 KiB、小端 32 位、PLIC 源 12、电平高有效、设备时钟 1 MHz。固定 guest 轨迹记录 mtime 为 10 MHz。[平台配置](qemu-platform.md) · [事件与时钟](../tests/kernel-evidence/aging.jsonl) |
| RTL | Icarus Verilog 12.0、Verilator 5.037。寄存器阶段 G++ 9.4，AXI 延时 testbench 使用支持 C++20 协程的 G++ 10.5。[寄存器仿真](../rtl/evidence/simulation.log) · [AXI 仿真](../rtl/evidence/axi-simulation.log) |
| Python 参考与离线分析 | Python 3.10+，仅使用标准库。已有 Windows 验收版本 Python 3.12.14。[运行日志](../experiments/evidence/windows-reference.log) |

归档 QEMU 二进制的 SHA-256 用于识别已有结果，重建产物同时记录自己的摘要和工具版本。原版为 `3518b56fdec3a70f25308448c79856dc7b321ef1ed14b4701d3a4fedf2d209d3`，补丁版为 `012f274d6ab861f8e7d8c675767b0b727f1160bc9be57785d662f691ed207561`。[原始校验记录](qemu-validation.md)

```sh
git rev-parse HEAD
git rev-parse rcore-baseline
python --version
```

## 2. 离线复查

**读取归档 guest 记录。** 三条分析命令应退出 0，分别输出 `source: qemu` 的 FCFS、SJF、aging 摘要。派发次序应与[报告](report.md#31-固定轨迹的策略校验)一致。配置中的占位任务在总体流量中计入，分组统计时单列。

```sh
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/fcfs.jsonl
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/sjf.jsonl
python -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json course/tests/kernel-evidence/aging.jsonl
```

**本机重做参考校验。** 单元测试从 `course/experiments` 目录运行，随后回到仓库根目录验证手算 fixture。Windows PowerShell 可用 `Push-Location course/experiments` 进入目录，运行 `python -B -m unittest discover -s tests -v` 后用 `Pop-Location` 返回。按实际 Python 路径替换命令。参考运行使用逻辑时间。

```sh
(cd course/experiments && python -B -m unittest discover -s tests -v)
python -B course/experiments/experiment.py analyze course/experiments/fixtures/window.json course/experiments/fixtures/window.sjf.jsonl
```

在 Linux Bash 中运行下面的生成链，`run_dir` 是本轮新建的临时目录。参考全矩阵和配对命令见[参考实验说明](../experiments/README.md)。

```sh
run_dir=$(mktemp -d)
python -B course/experiments/experiment.py generate --case D --seed 1 --capacity 2 --window 120 --out "$run_dir/d.json"
python -B course/experiments/experiment.py simulate "$run_dir/d.json" --policy sjf --out "$run_dir/d-sjf.jsonl"
python -B course/experiments/experiment.py analyze "$run_dir/d.json" "$run_dir/d-sjf.jsonl" --out "$run_dir/d-sjf.json"
```

## 3. Linux 上的 QEMU 与 guest 完整复跑

1. 按[工具链说明](toolchain.md)准备干净的基线快照、隔离 Rust/Cargo、QEMU 官方源码、Pixman 和锁文件。已有完整依赖缓存时可以离线跑原版回归。单独按 [QEMU 构建步骤](../qemu/README.md)从同版源码构建补丁 QEMU。
2. 在 Bash 中将 `tc` 和 `qp` 替换为实际工具链目录和补丁版可执行文件的绝对路径。源代码目录建议使用 Linux 原生文件系统和无空格路径，便于 Make 与加载器传参。给基线和 patched 运行保存各自的证据。
3. 设备级 QTest 应显示共享向量与 PLIC 专项通过。guest 日志分别查找 `QPU_TESTS_PASSED`、`QPU_ABSENT_OK`、`Usertests passed!`，运行脚本已检查 guest init 退出码。基线脚本另保存宿主状态文件。

```bash
set -euo pipefail
tc=/absolute/path/to/toolchain
qp=/absolute/path/to/patched/qemu-system-riscv64
q0="$tc/prefix/bin/qemu-system-riscv64"
run_dir=$(mktemp -d)
source course/scripts/toolchain-env.sh "$tc"

sha256sum "$q0" "$qp" course/qemu/qemu-7.0.0-course-qpu.patch
CARGO_NET_OFFLINE=true bash course/scripts/run-usertests.sh "$tc"
python3 -B course/qemu/qtest_course_qpu.py "$qp" 2>&1 | tee "$run_dir/qtest.log"
"$qp" -machine "virt,dumpdtb=$run_dir/qpu-virt.dtb" -smp 1 -m 128M -bios none -display none -serial none -monitor none
bash course/tests/run-qpu-kernel.sh "$qp" "$run_dir/qpu.log" qpu
bash course/tests/run-qpu-kernel.sh "$q0" "$run_dir/absent.log" absent
bash course/tests/run-qpu-kernel.sh "$q0" "$run_dir/usertests.log" usertests
```

使用 Python 3.10+ 执行以下转换。可将 `$run_dir/qpu.log` 换为已归档的 `course/tests/kernel-evidence/qpu.log`，离线验证从原始串口到摘要的完整入口。对比回放之间的实际时间戳时，保留生成记录的环境和时钟标识。

```bash
for policy in fcfs sjf aging; do
    python3 -B course/tests/normalize-qpu-log.py course/tests/kernel-ordering.json \
      "$run_dir/qpu.log" "$run_dir/$policy.jsonl" \
      --policy "$policy" --environment qemu-7.0.0-virt-single-hart
    python3 -B course/experiments/experiment.py analyze course/tests/kernel-ordering.json \
      "$run_dir/$policy.jsonl" --out "$run_dir/$policy.summary.json"
done
```

该归档输入固定为四任务次序校验。每次复跑还应保留种子、轨迹摘要、运行配置、接收与拒绝事件、结束和溢出状态及设备周期。日志包含构建环境时，答辩展示使用通过标记或标准化事件。

## 4. 已归档的正式负载试跑

主线集成 `a07cd8a` 包含真实 rCore guest 的开环轨迹回放、归档串口、配对统计与图。以下 Git 命令也适用于仅检出报告分支的同一仓库。完整运行另从包含实验程序的版本进入，按该文档设置隔离工具链与两个 QEMU 二进制路径。

```bash
git show a07cd8a:course/experiments/guest.md
git show a07cd8a:course/experiments/guest-evidence/SHA256SUMS
git show a07cd8a:course/experiments/guest-evidence/pilot-overview.svg > "$run_dir/pilot-overview.svg"
```

按该版本的说明先生成 `smoke` 与 `pilot` 轨迹与二进制输入，用 `qpu-bench` 模式启动，再用 guest 分析器核对生命周期、BUSY 周期及派发选择并输出 CSV 与配对摘要。当前归档为五种子试跑。正式扩展运行的提交、配置、数据路径与样本量随结果归档。

## 5. RTL 及 AXI4-Lite

```bash
nice -n 15 make -j1 -C course/rtl lint test
```

Make 目标运行寄存器核心、AXI4-Lite 两层仿真，各使用 Icarus 和 Verilator。实际工具配置、已有结果及两个层级的错值负控制详见[寄存器验收](rtl-validation.md)和[AXI 验收](fpga-hardware.md#复现与验收)。VCD 输出至 `course/rtl/build/`，可用 GTKWave 离线查看。若未安装仿真器，可直接打开归档[寄存器波形](../rtl/evidence/iverilog.vcd)和[AXI 波形](../rtl/evidence/axi-verilator.vcd)。

## 6. 物理硬件的复现前置条件

RISC-V 直连需有 rCore 启动平台、已确定的地址窗、时钟复位、板级约束及 PLIC 路由。x86 PCIe 方案需有获准使用的物理板与镜像、兼容目标平台及带许可的工具、AXI 控制口与通知链路。项目后续协调已确认板卡可用并定位 Vivado/Vitis 2022.2 工具，板级构建和真卡验收记录待归档。两条拓扑的接线与验收要求见[历史部署记录](fpga-hardware.md)。
