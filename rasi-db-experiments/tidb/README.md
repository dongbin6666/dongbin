# RASI · TiDB 实验复核包

论文采用 IEEEtran 期刊双栏模板，共 8 页。四幅矢量图已改为适合黑白印刷的样式。先读 `paper/RASI_TiDB.pdf`。论文源文件和矢量图在同一目录。项目名称 RASI 用来标识课程中的组合实验。采样筛选引自 SQL:Trek，连接风险检测参考 Wu 等人的模式检测，消融、反馈与轮换选择属于本次实现。请先独立复跑，结合实际观察自行组织课程报告。不得将生成稿直接提交。

## 本轮实测结论

- 在单机、单副本的 TiDB 8.5.8 中，新完成 9 个固定参数主场景、25 个新种子验证组合、9 个轮换参数组合。后 9 个复用主实验数据种子。正式测试读取合计 22,554 次，另有 1,074 对 EXPLAIN ANALYZE 与 TRACE。未计入调优、预热、附加写入与 CPU 采样。
- 固定参数下，原策略 E 在 34 个场景全部保留或回退到主键。QPR 提示没有改变选择。受益来自避开少数不利配置，不能声称 QPR 独立提升。
- 轮换参数时，P 在 9 个场景均选 T。与主键及逐条官方建议聚合组相比，场景内加权时延的配对降幅中位数分别为 93.84% 和 63.72%。相比固定使用 T，P 没有额外性能收益。6 个场景的 Q4 退化。
- R 是事后离线对照，只按校准集排除含退化模板的候选。7 次选 W、2 次选 T，测试记录中退化为 0/9。与固定 W 相比，加权时延配对降幅中位数为 0。R 仍需新数据前瞻验证。
- K 与 W 对照共 162 笔事务、162,000 次行更新、3,240 次读取。W 的更新时延相对 K 配对增加 30.79%，整批耗时下降 10.38%。使用相同的权重、参数和规模复测才有可比性。
- 复核顺序建议从 results/full_audit.txt、results/pairs.txt、results/strict.txt 和 results/tests_v3.txt 开始。主机负载采样从主实验后半段开始，未覆盖整个实验。临时实例已停止，原数据集可由固定种子重新生成。

## 个人复核的三个入口

1. 进入 `results/analysis/latency.csv`。按 stage、seed、hot 和 group 查找结果。L 是先逐模板取中位数、再按频率求加权平均的毫秒数。mean 和 p95 按权重展开每条计时再计算。bad 使用同场景主键组及双阈值判定。physical 为实际索引，pk 表示主键。不要将相同配置的逻辑标签当作独立实验。
2. 对照 `results/analysis/qpr.csv` 找到连接方式、风险标志、基线与校准延迟及 E、V 决策。`results/analysis/trace.csv` 中的 labels 指复用同一份记录的逻辑组，rpc 是 TRACE 内 tikv.RPC 事件数，table_scan、row_id、index_range 分别累加指定扫描算子的 actRows。cop_hits 列出含命中率的算子读数。没有观测的字段保留为空。算子输出行数和请求事件都不能直接当作物理 I/O。
3. 定位原始 JSON。在 `results/tidb/study/matrix` 选择 `run_41_0.3.json`，查看 validation、test、diagnostics。holdout 使用 mapping 查找 physical，rotating 使用 mapping 查找 test。ms、checksums 存逐次计时或校验信息。diagnostics 下的 actual 来自 EXPLAIN ANALYZE，trace 来自另一次 TRACE。参数轮换组使用独立的第 31 号参数采诊断。CPU 文件位于 rotating 目录，原始采样可由 go tool pprof 读取。

## 离线复算

在解压后的 RASI 根目录打开终端。Python 3.12，复算 TiDB 数据无需连接服务器，也无需安装 PyMySQL。请使用全新输出目录。自动化单测还依赖 Python 同版本的 SQLite 动态库、dbstat 与序列化接口。

```sh
python -B tidb_report.py results/tidb/study results/tidb/rotating recheck
python -B pairs.py recheck
python -B strict_replay.py results/tidb/rotating recheck/strict.csv
python -B -m unittest -v
python -B audit.py results/sqlite
python -B validate_results.py results/holdout
python -B write_cost.py results/holdout results/write --audit
```

`tidb_report.py` 会检查正式实验清单、参数分区、配置、计时、输出摘要、原始 CSV 与反馈算法重算结果，并调用 `check_rotating.py` 核对参数轮换和配对写入。写入复核包含重建主键序列、行值总和与加权和、变动行数、最终全表校验、读结果配对以及计时间隔。离线复算不会重跑历史 SQL。CPU 栈的 inclusive 列允许同一样本计入多个调用帧，不能直接求和。

## 在独立 Linux 实例复跑

需要可用的 Linux x86-64 机器、Python 3.12、PyMySQL 1.1.1、taskset，以及 TiDB Community 8.5.8 的 pd-server、tikv-server、tidb-server 三个可执行文件。运行前准备充足的临时磁盘与内存，确认回环端口 15413–15418 空闲。应在受信任、隔离的测试环境下运行。实验使用新建的临时实例和随机数据库名，实验库会在退出时销毁。不要连接现有业务库。

```sh
python3 -m pip install PyMySQL==1.1.1
BIN_DIR=/absolute/path/to/binaries PY=python3 bash reproduce.sh rerun-01
```

脚本复制二进制到独立临时目录，启动 PD、TiKV 和 TiDB 各一个进程。按两次冒烟、九个主场景、二十五个验证场景、九个轮换场景执行。退出时只停止本次启动的进程。临时目录在终端打印并保留，供检查日志。运行数十分钟以上属正常情况。先核对 study/FINISHED 为 full，再看 rotating/COMPLETE 与 summary.txt。时延、推荐结果和决策会随机器、缓存和背景负载改变。

### 各组怎样比较

- 主实验在每个场景分别测 A/B/C/D/E/F/G/V。A 仅主键，B 手工单列，C 为逐查询使用官方建议后按频率聚合，D 采样，E 采样与反馈，F 样本中直接开放覆盖候选，G 禁止覆盖替换，V 不用计划告警。
- 验证实验使用 A/C/D/E/F/H/J/V，去重后测量。H 主动比较覆盖索引，J 要求先收到商户索引相关的样本告警。V 与 E 共享观测，不能把两者的调优成本当作独立测量。
- 轮换实验从主实验读取 A/C/D/E 的实际索引，增加 K/W/T/U。P 是在 A/E/K/W/T 中按独立校准评分选择的组，U 是买家索引删除金额后的对照。运行前只读取主实验配置，选择程序不使用主实验测试计时。新候选是在观察固定参数现象后设计的。轮换使用原种子和新参数，未对未见数据验证。
- 更新实验只比较 K 与 W。每个事务使用单条 UPDATE 给 1,000 个不同主键加一，随后按权重执行 20 次读取。原 SQLite 更新采用逐行语句，不能跨引擎直接比较数值。
- 预实验数据保存在 results/sqlite、results/holdout、results/write。history 中的早期稿与历史说明仅用于复核，遇到与新稿不一致的进度描述以本目录 README 和新稿为准。

## 排版与资料

当前作者栏使用“分布式数据库课程项目”作为占位。可在源文件开头的 `\projectauthor` 定义中补充实际姓名和单位。作者或正文变更后，请同步复核末页参考文献的位置。

Windows 上使用 Tectonic 或 XeLaTeX 编译 paper/RASI_TiDB.tex。需要 IEEEtran、xeCJK、amsmath、booktabs、url、宋体、黑体、楷体、Times New Roman 和 Consolas。保留同目录的四份矢量图（method、sqlite、templates、paired）。使用 XeLaTeX 时请在 paper 目录运行两遍。若从原始数据重绘图表，请确认 Windows 已安装宋体与 Times New Roman（含斜体）字体，先在 Python 环境中安装 ReportLab 并执行 `python figures.py results/analysis/latency.csv`。论文中的组名与 CSV 中的英文标记一一对应。

[SQL:Trek 原文](https://www.vldb.org/pvldb/vol18/p5210-lightstone.pdf) · [QPR Detection 原文](https://wentaowu.github.io/papers/sigmod26-qpr-detection.pdf) · [TiDB Index Advisor](https://docs.pingcap.com/zh/tidb/stable/index-advisor/) · [TiDB TRACE](https://docs.pingcap.com/zh/tidb/stable/sql-statement-trace/) · [下推计算结果缓存](https://docs.pingcap.com/zh/tidb/stable/coprocessor-cache/)

## 插图数据与统计口径

- 图 1 展示采样、校准和测试阶段的逻辑关系。虚线框内的风险检测在 V 组中关闭。
- 图 2 读取 results/holdout 中 25 份 SQLite 记录。各档热点占比取 5 个种子的中位数。页缓存访问次数为 hits 与 misses 之和，纵轴取对数。
- 图 3 读取 results/analysis/latency.csv 的 holdout 数据。左图标示各模板的场景中位数、最小值和最大值。右图在相同种子和热点占比下计算配对变化率，点的纵向偏移仅用于减少重叠。退化次数按原始双阈值统计。
- 图 4 来自同一 CSV 的 rotating 数据。左图的加权时延按对数刻度标示，右图将 P 的 Q4 与同场景 A 比较。每行对应同一种子和热点占比。

## 硬件和复跑说明

本次实际操作用 lab.py 启停实例，tidb_validate.py 和 rotating.py 分阶段运行，随后在本机执行离线核验。reproduce.sh 将同一套步骤串联，便于在另一台 Linux 主机上重跑，未在第二台主机做端到端复测。CPU 数据来自单个种子的 TiDB 进程，无法代表整机或 TiKV 的 CPU。重现 Linux 环境时请使用单独的测试机器或受信任的容器命名空间。不要对共享生产实例发起实验。
