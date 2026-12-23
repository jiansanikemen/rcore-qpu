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

使用以下命令从两批短窗口原始证据重做合并分析。长窗口分析同样按启动批次传入日志和清单。它单独生成策略配对，不把短长窗口合成一个统计配置。参数也接受未压缩的串口和 JSON 清单。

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

短矩阵单配置单策略最多 3,207 项测量窗接纳并排空完成。12 项批量在 10 种子下只有 120 项，每个 D 策略按设计只有 10 项待测长任务。C 的突发形状和 F 的短窗口也限定样本量。短窗口结果继续用于原实验问题和跨组核对，主负载的高样本尾部另用独立长窗口。
