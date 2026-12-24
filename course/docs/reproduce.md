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

## 4. G4 正式实验的离线复查与复跑

短矩阵 A–F 包含两次启动，B 80/20 长窗口包含四次启动。分析器按每次启动匹配各自的串口和清单，校验轨迹摘要、策略、设备结果、IRQ、退出标记和排空。原始串口和清单使用 gzip，归档还提供会话表、统计摘要、诊断、种子配对及合池尾部。[设计与结果](../experiments/guest-formal.md) · [短矩阵来源](../experiments/guest-formal-evidence/provenance.json) · [长窗口来源](../experiments/guest-formal-evidence/long-b-provenance.json)

### 4.1 从归档重做统计和图

从仓库根目录执行以下 Bash 命令。Python 3.10+ 的标准库即可完成统计。绘图另需 ReportLab，已有的 SVG 可直接打开。所有新分析文件写到本次新建的临时目录。

```bash
set -euo pipefail
formal="$PWD/course/experiments/guest-formal-evidence"
pilot="$PWD/course/experiments/guest-evidence"
analysis_dir=$(mktemp -d)
(cd "$pilot" && sha256sum -c SHA256SUMS)
(cd "$formal" && sha256sum -c SHA256SUMS)

python3 -B course/experiments/guest_report.py \
  "$pilot/pilot.serial.gz" "$pilot/pilot-manifest.json.gz" \
  "$analysis_dir/matrix" --environment qemu-7.0.0-virt-single-hart \
  --additional "$formal/matrix-610.serial.gz" "$formal/matrix-610-manifest.json.gz"

python3 -B course/experiments/guest_report.py \
  "$formal/long-b-0.95.serial.gz" "$formal/long-b-0.95-manifest.json.gz" \
  "$analysis_dir/long-b" --environment qemu-7.0.0-virt-single-hart \
  --additional "$formal/long-b-0.7.serial.gz" "$formal/long-b-0.7-manifest.json.gz" \
  --additional "$formal/long-b-1.2.serial.gz" "$formal/long-b-1.2-manifest.json.gz" \
  --additional "$formal/long-b-0.3.serial.gz" "$formal/long-b-0.3-manifest.json.gz"
```

短窗口应显示 920 个有效会话，长窗口 192 个，均为 0 溢出。两个目录都生成 `sessions.csv`、`summaries.json`、`diagnostics.json`、`paired.json` 和 `pooled-tails.json`。CSV 比较时统一换行格式。若要单独核对原始串口，使用 `gzip -dc` 解压后检查 SHA-256，与[运行来源](../experiments/guest-formal-evidence/long-b-provenance.json)逐项对应。按同一种子做差看 `paired.json`，按完成任务合池看 `pooled-tails.json`。

```bash
python3 -B course/experiments/guest_figure.py "$analysis_dir/matrix" "$analysis_dir/matrix.svg"
python3 -B course/experiments/guest_figure.py "$analysis_dir/long-b" "$analysis_dir/long-b.svg" --long-b
```

[短窗口图](../experiments/guest-formal-evidence/matrix-overview.svg) · [长窗口图](../experiments/guest-formal-evidence/long-b-overview.svg) · [长窗口会话数据](../experiments/guest-formal-evidence/long-b-sessions.csv)

### 4.2 在 Linux 重新启动 guest

按[第 3 节](#3-linux-上的-qemu-与-guest-完整复跑)准备专用工具链、已缓存的锁定依赖及补丁 QEMU。保留 `tc` 和 `qp` 的绝对路径。短矩阵 guest 使用 `66e7428` 的源码，长窗口使用 `00118cd` 的静态输入缓冲版本。下面将两版源码各展开到一次性目录，当前检出不变。输入生成和分析使用已合入正式结果的 `e11126c` 或包含它的版本。脚本按低优先级串行启动，长窗口原归档的四档合计约 30 分钟。[正式复现来源](../experiments/guest-formal.md#设计和复现) · [guest 构建依赖](../experiments/guest.md#复现)

```bash
set -euo pipefail
repo=$PWD
bench_dir=$(mktemp -d)
source course/scripts/toolchain-env.sh "$tc"
export CARGO_NET_OFFLINE=true

for rev in 66e7428 00118cd; do
    mkdir "$bench_dir/$rev"
    git archive "$rev" | tar -x -C "$bench_dir/$rev"
    for package in os user easy-fs-fuse; do
        cp "$repo/course/docs/toolchain-evidence/$package.lock" "$bench_dir/$rev/$package/Cargo.lock"
    done
done
python3 -B course/experiments/guest_prepare.py "$bench_dir/matrix-15" \
  --profile pilot --first-seed 1 --seeds 5
python3 -B course/experiments/guest_prepare.py "$bench_dir/matrix-610" \
  --profile pilot --first-seed 6 --seeds 5
for rho in 0.95 0.7 1.2 0.3; do
    python3 -B course/experiments/guest_prepare.py "$bench_dir/long-b-$rho" \
      --profile long-b --rho "$rho" --first-seed 11 --seeds 16
done

for batch in matrix-15 matrix-610; do
    bash "$bench_dir/66e7428/course/tests/run-qpu-kernel.sh" "$qp" \
      "$bench_dir/$batch/guest.serial" qpu-bench "$bench_dir/$batch/tape.bin"
done
for rho in 0.95 0.7 1.2 0.3; do
    batch="long-b-$rho"
    bash "$bench_dir/00118cd/course/tests/run-qpu-kernel.sh" "$qp" \
      "$bench_dir/$batch/guest.serial" qpu-bench "$bench_dir/$batch/tape.bin"
done
```

把第 4.1 节的每个 `.serial.gz` 和 `-manifest.json.gz` 改为本次批次下的 `guest.serial` 和 `manifest.json`，再用新目录运行相同的两次分析。每批的 `guest.serial.build` 保留构建输出，`manifest.json` 和 `tape.bin` 保留输入来源。比较轨迹与已归档配置时可检查 tape 哈希。实际 guest mtime 记录受宿主调度扰动影响，重新启动所得的时间与尾部结果允许变化。分析同份原始串口的结果可按上节校验。

## 5. RTL 及 AXI4-Lite

```bash
nice -n 15 make -j1 -C course/rtl lint test
```

Make 目标运行寄存器核心、AXI4-Lite 两层仿真，各使用 Icarus 和 Verilator。实际工具配置、已有结果及两个层级的错值负控制详见[寄存器验收](rtl-validation.md)和[AXI 验收](fpga-hardware.md#复现与验收)。VCD 输出至 `course/rtl/build/`，可用 GTKWave 离线查看。若未安装仿真器，可直接打开归档[寄存器波形](../rtl/evidence/iverilog.vcd)和[AXI 波形](../rtl/evidence/axi-verilator.vcd)。

## 6. U280 离线构建与物理验收边界

[U280 构建说明](../hardware/u280/README.md#离线构建)从仓库根目录提供 Vivado/Vitis 2022.2 与 XRT 2.14 环境中的独立构建命令。构建依次执行 `package`、`host`、`link`，分别留存 XO、宿主测试程序和 xclbin。XRT 程序的 `--help` 可以在无设备条件下检查入口。Vitis 链接产生 `xclbin.info`、`SHA256SUMS` 和实现报告。仓库中的[摘要证据](../hardware/u280/linked-build-evidence.log)可在本地复查，生成的 xclbin 与完整报告保存在授权的服务器构建目录。

复验已保存的产物时，将环境变量 `out` 指向该次构建的输出目录，再执行以下命令。

```bash
(cd "$out" && sha256sum -c SHA256SUMS)
```

电源轨复算使用原 routed checkpoint 和原 `board.xml`，由 `review-power.tcl` 把新的报告写入独立目录。可按[复核命令](../hardware/u280/power-review.md#复现与后续)重做离线分析。复算记录的 `Vccint_io` 为 7.643 A，原预算 5.000 A，因此上板暂停。平台管理员需核对板卡与 shell，使用同平台可信活动或参考功耗报告复核原预算，确认通过并获准后才执行真机程序。[复算日志](../hardware/u280/power-review-evidence.log)

后续的 x86 U280 验收应检查真实 PCIe/XRT 的 MMIO、设备挂起位轮询、结果与 ACK。当前镜像未连接宿主 PCIe IRQ。RISC-V 直连需另备能够启动 rCore 的硬件、地址窗、时钟复位、约束及实际 PLIC 路由。目前尚未对实体卡加载镜像或执行真机 XRT smoke。[平台与路线](fpga-hardware.md)
