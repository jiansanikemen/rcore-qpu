# QPU 调度参考实验

真实 QEMU guest 的负载回放、计时和采集详见 [rCore QPU 负载回放](guest.md)。

这里的 Python 参考模型使用单设备、单执行槽和逻辑时间。它可用于验证 FCFS、SJF 和阈值式 SJF+aging 的队列选择，也可读取后端导出的标准化事件记录。仓库中的演示和测试日志来自 Windows 上运行的参考模型。rCore、QEMU 与 FPGA 的测量需要各自采集事件、设备周期和校准数据。

## 运行方法

在仓库的 `course/experiments` 目录中运行，使用 Python 3.10 或更新版本。所有命令仅依赖标准库。PowerShell 中若 `python` 指向 Microsoft Store 的应用别名，可改用已安装解释器的完整路径。本项目 Windows 验证使用了 Codex 运行时目录中的 Python 3.12.14。

```powershell
python -B -m unittest discover -s tests -v
New-Item -ItemType Directory -Force out | Out-Null
python -B experiment.py generate --case D --seed 1 --capacity 2 --window 120 --out out/d.json
python -B experiment.py simulate out/d.json --policy sjf --out out/d-sjf.jsonl
python -B experiment.py analyze out/d.json out/d-sjf.jsonl --out out/d-sjf.json
python -B experiment.py simulate out/d.json --policy aging --threshold 320 --out out/d-aging.jsonl
python -B experiment.py analyze out/d.json out/d-aging.jsonl --out out/d-aging.json
python -B experiment.py pair out/d-sjf.json out/d-aging.json --out out/d-paired.json
```

`simulate` 输出逐事件 JSONL。`analyze` 校验事件并输出运行摘要，省略 `--out` 时打印到终端。输出文件和 sweep 目录需要使用新路径，以保留已有记录。以下命令分别执行全矩阵短跑和一组 10 种子的在线对照。每次 sweep 留存每个种子的轨迹、各策略 JSONL、单次运行摘要及 `paired.json`。

```powershell
python -B experiment.py sweep --all --seeds 2 --warmup 2 --window 8 --capacity 8 --out out/matrix-smoke
python -B experiment.py sweep --case B --rho 0.95 --long-pct 20 --seeds 10 --out out/b-online
```

## 负载与调度

| 负载 | 轨迹 |
| --- | --- |
| A | 同长任务，服务时长为 s0 |
| B | s0 与 20s0 混合，长任务比例 20% 或 50%，开环在线到达 |
| B-batch | B 的批量变体，同一时刻提交，收集后开始派发，批量等于等待队列容量 |
| C | 1、4、8 个提交者轮流标记同一突发，突发量为容量的 0.5、1、2 倍，向下取整，最少 1 个 |
| D | 先执行占位任务，随后入队长任务与短任务，持续注入短任务直至窗口截止，然后排空 |
| E | B 的 80/20 在线负载，准确估时、均匀 ±25%、均匀 ±50%、长任务系统性低估 |
| F | B 的 80/20 在线负载，服务时长缩为 1、1/4、1/16、1/64，供后端计时校准后测试短任务 |

默认 s0 为 64 逻辑 tick，窗口和热身参数以 s0 的倍数给出。在线组以目标 rho 除以配置的平均服务时长得到到达率，指数间隔在连续时间累加，再将绝对到达时间向下取整为 tick。矩阵覆盖 rho 0.3、0.7、0.95 和有限窗口过载组 1.2。随机到达、任务类别、估时扰动与结果种子分别使用独立随机流。E 组各变体在同一种子下保留任务实际时长和计划到达，扰动后估时取整并限制在正的 uint32 范围内。长任务系统性低估为半个短任务时长，最小取 1 tick。F 组需要后端测得提交与中断开销后，才能判断时长是否达到相同量级。

等待队列容量不含执行槽。参考模型在同一 tick 先完成当前任务，再按轨迹文件顺序接收全部计划到达，最后最多派发一个任务。瞬时批量提交可直接触发排队容量限制。FCFS 按接收顺序选，SJF 按估时再按接收顺序选。Aging 在派发时检查等待是否达到阈值，达到者按接收顺序优先，否则用 SJF。Sweep 测试 5s0、20s0、100s0 三个阈值，并按种子轮换策略顺序。真实服务时长在派发后进入设备计时，其数值不会传入队列选择函数。

## 标准化日志 v1

用 `analyze TRACE LOG` 对照轨迹。后端可先将原始记录转换为此格式，保留原始记录及转换配置。每行一个 JSON 对象，事件按记录次序排列，同一时间戳保留原始入队、派发与完成顺序。下表中的 `id` 是轨迹任务 ID，后端适配器需做好与真实句柄的映射。

| 记录 | 字段 |
| --- | --- |
| header | `event="header"`、`version=1`、`source`、`trace`、`policy={name,threshold}`、`host_hz`、`device_hz`、`units_per_tick`，可选 `origin` 和 `environment` |
| accept | `event="accept"`、`t`、`id`，可选 `submit_ticks` |
| reject | `event="reject"`、`t`、`id`、`reason`，可选 `submit_ticks` |
| dispatch | `event="dispatch"`、`t`、`id`，可选 `queued`、`device_id`、`select_ticks` |
| complete | `event="complete"`、`t`、`id`、`result`，可选 `isr_ticks`、`notify_ticks` |
| fail | `event="fail"`、`t`、`id`、`reason`，可选 `isr_ticks`、`notify_ticks` |
| reap | `event="reap"`、`t`、`id` |
| end | `event="end"`、`t`、`overflow`，可选 `busy_cycles` 和 `cpu_poll_ticks` |

`trace` 为轨迹规范 JSON 的 SHA-256，可从 `generate` 输出或参考 JSONL 首行读取。`source` 取 `reference`、`kernel-test`、`qemu`、`rtl` 或 `fpga`。`environment` 可写入用于同源比较的后端版本、CPU 配置和时钟校准标识。`t` 为统一单调主机时钟 tick。`units_per_tick` 指每个实验 tick 对应的主机 tick 数，取正整数。计划 tick p 对应 `origin + p * units_per_tick`，`origin` 缺省为零。`policy.threshold` 用主机 tick 表达，FCFS 与 SJF 为零。成绩中的等待等时长换算回实验 tick。

每个计划任务在日志中应有且仅有一个接收或拒绝事件。拒绝原因为 `full` 时检查等待队列已满，其他原因原样统计。后端在某次派发时可有晚到任务。校验器从已经观察到的 `accept` 和之前的队列状态复算本次选择，按实际接收顺序处理同时间戳事件。`queued` 是选中任务出队前的等待数。`device_id` 缺省为轨迹 ID，成功结果为 `seed XOR device_id`。排队失败可直接记录 `fail`，运行任务只能产生一个终态，终态后至多回收一次。纯参考模型包含即时回收。真实日志的用户可见时延要求确实记录了用户成功取得结果的时刻。

`busy_cycles` 是对固定测量窗口采样得到的设备 BUSY 计数器差值，转换时先除以设备频率。计数器回绕需在导出时处理。`cpu_poll_ticks` 是测量窗口内 CPU 忙等累计主机 tick。耗时字段同样使用主机 tick。只有设备完成到 ISR 入口在同钟域或可校准时才填写 `notify_ticks`。缺少采样的指标输出空值。溢出、缺失提交结果、错误事件顺序或选择都会使校验返回非零。后端在固定窗口后继续记录排空，日志截止必须覆盖整个测量窗口。

## 统计口径

- 固定窗口采用 `[start,end)`。吞吐量计入窗口内的所有成功完成，包括窗口前接收的任务。BUSY 利用率覆盖设备整个窗口。截止时刻恰好完成的任务计入截止积压，随后计入排空结果。
- 以实际入队落在窗口内为延迟样本。报告 W=d−a、T=c−a、u−a 和 slowdown=T/配置服务时长，并记录尝试、接收、拒绝、失败、未完成及完成数。拒绝不进入延迟样本。窗口末等待统计在派发、排队失败或截止处截断。另报告追踪期间观测到的超阈值比例与排空后仍无终态的数目。
- `groups.all` 覆盖所有流量，`workload` 和短／长类型排除占位任务。`groups.placeholder` 单列 D 的占位任务。P95、P99 使用最近秩法。参考日志中频率 1 仅用于逻辑单位换算，参考吞吐量应读作每逻辑 tick 完成数。
- 配对以同一配置、来源、时钟与环境下的种子为单位。同一个种子必须使用相同轨迹摘要。报告策略减基线的逐种子差值、均值、样本标准差及 Student t 的 95% 区间。超过 31 个样本使用自由度 30 的临界值作保守估计。只有一个配对样本时区间为空。`clean` 子集要求两次运行均无拒绝、失败或终态缺失，宜优先用于比较延迟。过载组仍报告全体配对与各类成功数量，以便判断接收子集变化。
- 配对报告列出每个策略的累计成功样本数和少于 10000 的策略。P95/P99 的配对差来自各个种子内的分位数。短跑中的小样本和 D 的确定性到达只适合验证行为。

## 手算与实跑证据

`fixtures/window.json` 的等待容量为 2，窗口为 [2,7)。SJF 的派发序列为 1@0、3@4、6@6、2@7，拒绝 4、5、7。窗口内完成任务 1 和 3，设备在 5 个窗口 tick 均忙。任务 6 在窗口内入队、恰好在截止时完成，等待 1 tick，最终周转 2 tick。截止积压包含任务 2 和 6。FCFS 与阈值 3 的 aging 派发序列均为 1@0、2@4、3@11、6@13。测试逐项验证这些数值。可直接验证已生成的 [SJF 事件日志](fixtures/window.sjf.jsonl)。

```powershell
python -B experiment.py analyze fixtures/window.json fixtures/window.sjf.jsonl
```

[Windows 运行记录](evidence/windows-reference.log) 保存了解释器版本、单元测试、命令行调用、56 配置短跑和在线负载的同种子配对检查。
