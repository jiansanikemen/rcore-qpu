# G4 补充实验

这一轮在同一内核和 QEMU 二进制上扩展两个独立的实验集合。原 [五种子试跑](guest.md) 作为短窗口矩阵的第一批原始数据保留。

## 设计和复现

短窗口矩阵沿用试跑的 30 个配置、服务时长、热身和窗口、队列上限及策略。第二次启动 QEMU 回放独立种子 6–10，预先生成 150 条轨迹和 460 个会话。策略次序按全局种子轮换，首个策略索引为 `(seed − 1) mod 策略数`，与试跑种子 1–5 的轮换连贯。合并分析逐个读取两次启动的清单及原始串口，检查每次启动自己的会话编号、退出标记、轨迹摘要、策略选择、结果、IRQ 和排空周期。

在线 B 80/20 扩展使用独立种子 11–26。每档负载预先固定期望 820 个测量窗到达请求，按 4.8s0 的配置平均服务时长和目标 ρ 推导窗口。热身仍为 40s0，等待队列仍为 12，加一个执行槽，SJF+aging 用 20s0。每档 16 个种子、48 个策略会话，分别启动 QEMU。生成阶段先验证每条轨迹最多 1,024 项。每项至多记录接收、派发、完成、回收四个事件，整个会话受 8,192 项内存日志上限约束。

在仓库根目录生成输入。内核、锁文件和 QEMU 的准备方式沿用 [guest 复现说明](guest.md)。

```bash
python3 -B course/experiments/guest_prepare.py course/experiments/out/matrix-610 \
  --profile pilot --first-seed 6 --seeds 5
for rho in 0.95 0.7 1.2 0.3; do
    python3 -B course/experiments/guest_prepare.py "course/experiments/out/long-b-$rho" \
      --profile long-b --rho "$rho" --first-seed 11 --seeds 16
done
for batch in matrix-610 long-b-0.95 long-b-0.7 long-b-1.2 long-b-0.3; do
    directory="course/experiments/out/$batch"
    bash course/tests/run-qpu-kernel.sh "$PATCHED_QEMU" \
      "$directory/guest.serial" qpu-bench "$directory/tape.bin"
done
```

使用以下命令从两批短窗口原始证据重做合并分析。长窗口分析同样按启动批次传入日志和清单。短窗口和长窗口各自生成策略配对。参数也接受未压缩的串口和 JSON 清单。

```bash
archived=course/experiments/guest-evidence
formal=course/experiments/guest-formal-evidence
python3 -B course/experiments/guest_report.py \
  "$archived/pilot.serial.gz" "$archived/pilot-manifest.json.gz" \
  course/experiments/out/matrix-combined --environment qemu-7.0.0-virt-single-hart \
  --additional "$formal/matrix-610.serial.gz" "$formal/matrix-610-manifest.json.gz"
```

配对区间以匹配的种子为单位，清洁配对用两侧均无拒绝、漏发、失败、复位及测量窗接纳集合变化的种子。另导出 `pooled-tails.json`，对每个配置及策略将经核验的测量窗接纳且排空后完成的工作负载逐项取经验 P95/P99。该表排除 D 的占位任务，保留接纳后的选择效应。它与会话分位数的种子均值及清洁配对区间分别使用。

## A–F 短窗口矩阵

两批共 920 个会话逐项通过验证，30 个配置均覆盖种子 1–10。第二批的 460 个会话实际提交 26,508 次、拒绝 1,333 次，完成 IRQ 25,175 次。两批合计实际提交 54,746 次、拒绝 3,230 次，完成 IRQ 51,516 次。窗口截止导致 81 项漏发，另有 10 项实际入队或拒绝时越过截止时刻。两批均无溢出、复位、任务失败或排空后残留。575 个会话符合单次清洁条件。第二批单核 QEMU 加增量构建用时 212.28 秒，用户态 CPU 188.42 秒、内核态 CPU 7.85 秒。 [第二批串口](guest-formal-evidence/matrix-610.serial.gz) · [两批会话表](guest-formal-evidence/matrix-sessions.csv) · [输入清单](guest-formal-evidence/matrix-610-manifest.json.gz) · [校验值](guest-formal-evidence/SHA256SUMS)

| 在线 B 80/20 的目标 ρ | SJF 减 FCFS 平均等待，全样本 10 对（ms） | 清洁配对（ms） |
| --- | ---: | ---: |
| 0.30 | −0.37 [−0.82, +0.09] | 10 对，−0.37 [−0.82, +0.09] |
| 0.70 | −6.17 [−10.56, −1.77] | 8 对，−4.29 [−6.51, −2.08] |
| 0.95 | −12.27 [−15.85, −8.70] | 2 对，−7.66 [−53.54, +38.22] |
| 1.20 | −13.32 [−17.59, −9.05] | 0 对 |

表中括号为配对种子差的 95% t 区间。ρ=0.95 的合池周转 P95/P99 为 FCFS 81.28/109.38 ms、SJF 92.20/145.20 ms、SJF+aging 81.27/109.10 ms。该组 SJF 接纳和完成的样本 684 项，另两种策略各 643 项。平均等待与尾部周转呈不同趋势，应连同任务类别、接纳差异和宽区间解读。 [短窗口配对图](guest-formal-evidence/matrix-overview.svg) · [完整配对](guest-formal-evidence/matrix-paired.json.gz) · [合池尾部统计](guest-formal-evidence/matrix-pooled-tails.json.gz)

A 的低负载同长度组，SJF 相对 FCFS 的等待差为 +0.001 ms，10 对均清洁，95% 区间 [−0.004, +0.005] ms。B 的 80/20 和 50/50 批量组均有 10 对清洁种子，SJF 分别少等 20.02 和 26.25 ms。E 的精确、±25%、±50% 组各有 2 对清洁种子，系统性低估组仅 1 对。全样本中系统性低估的 SJF 减 FCFS 为 +6.34 ms，95% 区间 [+0.53, +12.15] ms，样本接纳差异仍在。

D 中 SJF 的 10 项长任务均未在窗口内完成，20s0 aging 的 10 项均已完成。20s0 的长任务等待均值为 21.23 ms，SJF 为 134.40 ms。相比 SJF，20s0 减少长任务等待 113.17 ms，95% 区间为 [−113.39, −112.94] ms，清洁对照为 0。与此同时，20s0 组多拒绝 141 项短任务。

C 的 270 次突发回放中，6 项和 12 项突发均无拒绝。24 项时，单提交者拒绝 9–11 项，4 个提交者拒绝 9–10 项，8 个提交者拒绝 4–9 项。后者实际到达最晚偏离计划 9.50 ms。C 和 D 的到达脚本形状固定，换种子改变任务随机输入，进程与设备的实际到达相对时序另计。F 的 16 µs 服务组中，三个策略的提交耗时 P95 在种子间取均值为 21.0、22.1、22.0 µs，记录了 81 项漏发和 9 项实际跨截止。该组的到达质量与设备服务处在相近时间尺度。

短矩阵单配置单策略最多 3,207 项测量窗接纳并排空完成。12 项批量在 10 种子下只有 120 项，每个 D 策略按设计只有 10 项待测长任务。C 的突发形状和 F 的短窗口也限定样本量。短窗口结果继续用于原实验问题和跨组核对，主负载的高样本尾部另用独立长窗口。

## 长窗口输入容量

最初用短矩阵的 guest 尝试四档长轨迹时，四次启动都在第一个会话开始前触发用户堆大块分配失败。runner 提交 `00118cd` 将提前载入的请求放入 guest 私有的 1,024 项静态缓冲，完整上限约 20 KiB。输入 tape 的 SHA-256、计划到达、内核二进制、QEMU 二进制和每种策略的配置保持一致。第一轮四份串口记录与重试数据分别归档。复现短矩阵原二进制用 `66e7428`，复现长窗口的 guest 用 `00118cd`。分析及原始输入清单使用本页所在分支的工具和归档。

四档计划测量窗口依 ρ 从低到高为 13.435、5.757、4.242、3.359 秒。16 条轨迹合计每策略计划到达分别为 12,930、12,944、12,960、12,967 项。含热身的单条轨迹最大 882 项，按每项四事件估算最多记录 3,528 项，低于 8,192 项日志上限。 [首轮失败串口](guest-formal-evidence/long-b-first-attempt.serial.tar.gz)

```bash
formal=course/experiments/guest-formal-evidence
output=course/experiments/out/long-b-combined
python3 -B course/experiments/guest_report.py \
  "$formal/long-b-0.95.serial.gz" "$formal/long-b-0.95-manifest.json.gz" \
  "$output" --environment qemu-7.0.0-virt-single-hart \
  --additional "$formal/long-b-0.7.serial.gz" "$formal/long-b-0.7-manifest.json.gz" \
  --additional "$formal/long-b-1.2.serial.gz" "$formal/long-b-1.2-manifest.json.gz" \
  --additional "$formal/long-b-0.3.serial.gz" "$formal/long-b-0.3-manifest.json.gz"
python3 -B course/experiments/guest_figure.py "$output" long-b-overview.svg --long-b
(cd "$formal" && sha256sum -c SHA256SUMS)
```

## B 长窗口结果

四次 QEMU 和 guest 的退出码均为 0，192 个会话逐项通过验证。全会话合计实际提交 156,429 项、拒绝 10,417 项、完成 IRQ 146,012 次。共有 6 次提交的内核接收或拒绝时间跨过截止，漏发、设备失败、复位、日志溢出和排空后残留均为 0。63 个单独会话符合清洁条件。四档串行、低优先级执行加增量构建用时约 30 分钟，合计用户态 CPU 1,574.12 秒。 [运行来源与原始 SHA-256](guest-formal-evidence/long-b-provenance.json) · [逐会话指标](guest-formal-evidence/long-b-sessions.csv) · [诊断](guest-formal-evidence/long-b-diagnostics.json.gz)

长窗口完成后，`00118cd` 在补丁 QEMU 通过 `QPU_TESTS_PASSED`，在原版 QEMU 通过 `Usertests passed!`。11 项 Python 回归通过。使用归档中的压缩串口和输入清单重新运行分析与绘图，输出逐字节一致。

下表各策略单元格为窗口内接纳且排空后完成的样本数，以及同一批样本的合池周转 P95/P99。经验分位数采用 nearest-rank，单位为 ms。

| 目标 ρ | FCFS | SJF | SJF+aging 20s0 |
| --- | ---: | ---: | ---: |
| 0.30 | 12,930 · 30.74 / 46.65 | 12,930 · 22.12 / 41.98 | 12,930 · 27.04 / 44.70 |
| 0.70 | 12,708 · 69.49 / 101.07 | 12,943 · 56.23 / 109.81 | 12,714 · 69.36 / 100.79 |
| 0.95 | 11,788 · 86.78 / 111.37 | 12,673 · 138.82 / 217.41 | 11,786 · 87.86 / 117.50 |
| 1.20 | 10,212 · 95.22 / 121.43 | 11,182 · 219.09 / 255.46 | 10,185 · 100.28 / 124.57 |

四档每种策略均超过 10,000 个完成样本。下表给出每种子先求队列等待均值，再计算 SJF 减 FCFS 的配对差。全样本每档有 16 对，双侧 95% t 区间用 15 个自由度。合池 P99 是逐样本的经验分位数，与该区间估计的种子平均差是两个不同的量。

| 目标 ρ | 全样本 16 对的平均等待差及 95% 区间（ms） | 清洁对数 |
| --- | ---: | ---: |
| 0.30 | −0.86 [−1.05, −0.67] | 16，同左 |
| 0.70 | −7.40 [−8.41, −6.39] | 0 |
| 0.95 | −5.92 [−7.71, −4.12] | 0 |
| 1.20 | +0.16 [−1.76, +2.08] | 0 |

过载 ρ=1.20 的 16 个测量窗内，各策略均实际提交 12,966 项，计划窗内到达每策略 12,967 项，各有 1 项的接收时间越过截止。下表先报告全部请求的接纳、拒绝和截止状态，再列接纳后的延迟。到截止已完成、待排空为窗口接纳队列的状态。

| 策略 | 实际窗内拒绝 | 窗内接纳 / 截止完成 / 待排空 | 漏发 | 种子平均等待（ms） | 合池周转 P99（ms） |
| --- | ---: | ---: | ---: | ---: | ---: |
| FCFS | 2,754 | 10,212 / 10,053 / 159 | 0 | 38.75 | 121.43 |
| SJF | 1,784 | 11,182 / 11,011 / 171 | 0 | 38.91 | 255.46 |
| SJF+aging 20s0 | 2,781 | 10,185 / 10,042 / 143 | 0 | 37.21 | 124.57 |

过载中 SJF 比 FCFS 多接纳 970 项，平均等待差的区间覆盖零，合池周转 P99 增加 134.03 ms。SJF 的长任务合池等待 P99 为 255.62 ms，FCFS 为 110.96 ms。各策略的平均窗内吞吐为 187.96、205.60、187.57 项/秒，BUSY 利用率为 92.09%、97.46%、92.10%。吞吐包含在窗口内完成的热身任务，表内截止完成数只计窗口接纳队列。过载各策略含不同的接纳样本，应结合拒绝和积压解读延迟。 [合池尾部对照图](guest-formal-evidence/long-b-overview.svg) · [合池尾部数据](guest-formal-evidence/long-b-pooled-tails.json.gz) · [种子配对数据](guest-formal-evidence/long-b-paired.json.gz)

ρ≥0.70 的长窗口无清洁策略配对，零拒绝的结论只对应有清洁样本的配置。长窗口的最大实际到达偏差为 3.54 ms，BUSY 起止采样时刻的最大偏差分别为 62.1 和 107.1 µs。短窗口与长窗口采用独立种子和不同的时长，两组统计各自保留。50/50、其他 A–F 配置及类别尾部的样本规模仍受各自设计限制，长窗口的过载结果反映有限时长。 [ρ=0.30 串口](guest-formal-evidence/long-b-0.3.serial.gz) · [ρ=0.70 串口](guest-formal-evidence/long-b-0.7.serial.gz) · [ρ=0.95 串口](guest-formal-evidence/long-b-0.95.serial.gz) · [ρ=1.20 串口](guest-formal-evidence/long-b-1.2.serial.gz)
