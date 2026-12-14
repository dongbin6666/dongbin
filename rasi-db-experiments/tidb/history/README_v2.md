# RASI 第二轮实验与复核说明

**本版新增 25 个新种子与分布的组合、450 份原生语句追踪、45 万次合成金额更新。TiDB 实验入口已编写，尚未在 TiDB 上运行。**

请先看 `paper/RASI_v2.pdf` 的第 VIII 至 X 节。第 XI 节是目标验证方案。对应的 `paper/RASI_v2.tex` 为可编辑源文件。原版 `paper/RASI.pdf` 和 `paper/RASI.tex` 留作复核。课程禁止直接提交由大模型生成的作业。小组应独立复跑、检查论文来源、核对真实环境和结论，并自行组织最终报告。

## 主要结果

- 第一轮 6,804 次正式读取保留在 `results/sqlite`。第二轮 9,450 次正式读取、450 份动态诊断保留在 `results/holdout`。两轮分开报告。
- 在 25 个场景中，单列索引选择组 D 的热点查询有 13 次相对主键基线退化，样本警报组 J 有 3 次，全量校准组 E 有 1 次，主动比较组 H 和直接开放覆盖索引组 F 均为 0 次。不同场景复用五个数据种子，不能视作 25 份独立生产工作负载。
- H 的选择由样本内代价决定。H 与 F 在 20 个场景选择相同配置，其余 5 个场景都在 0.1% 热点下，H 保留单列商户索引。F 在这 5 个场景的纯读加权时延中位数更低。没有证据声称 H 纯读性能全面优于 F。
- `results/write` 记录 450 个写密集事务和 9,000 次读取。0.1% 热点下，窄索引相对宽索引的配对整批降幅中位数为 24.49%。其余四档覆盖索引更快。这是同一批已知数据的探索性追加实验，不能推断出精确的切换阈值。
- `results/cohort_audit.txt`、`results/write_audit.txt` 和 `results/tests_v2.txt` 分别是二轮汇总、写入汇总和 18 项测试日志。`SHA256SUMS.txt` 为包内校验清单。

## 一键复算

解压后在包含 README 的目录运行。计时环境使用 Python 3.12.16、SQLite 3.53.1 和 Windows 11。复算无需访问服务器或安装数据库。推荐先运行下面的命令。

```sh
python -B audit.py results/sqlite
python -B validate_results.py results/holdout
python -B write_cost.py results/holdout results/write --audit
```

第二轮检查 25 个场景、150 行逻辑分组、75 个不同物理配置、9,450 次计时读取和 450 份动态诊断。写入核验会重新生成数据并检查主键序列、金额总和、加权金额校验值、最终状态摘要、计时关系及 CSV。所有摘要都在原始运行时做过组间核对，离线扫描不会重新执行历史 SQL。

## 复跑第二轮 SQLite 实验

使用带有 dbstat、serialize、反序列化和追踪接口的 SQLite 版本。原生诊断通过公开的 C 接口在只读快照上执行。Windows 使用与 `_sqlite3.pyd` 同目录的 `sqlite3.dll`。Linux 使用系统共享库。源版本必须与 Python SQLite 一致，否则程序停止以避免混合版本。所有测试仅操作独立内存数据库。

```sh
python -B -m unittest -v
python -B validation.py --engine sqlite --out rerun-cohort
python -B validate_results.py rerun-cohort
python -B write_cost.py rerun-cohort rerun-write
python -B write_cost.py rerun-cohort rerun-write --audit
```

每次生成新目录，拒绝覆盖旧结果。可以先给 `validation.py` 增加 `--smoke` 进行小规模流程检查。若重跑后 D 与 F 除了商户索引之外还有不同，写入比较会主动停止，避免混入其他索引变化。不同机器的查询计划及延迟可能不同。

### 如何定位原始证据

1. 打开 `results/holdout/summary.csv`，选择 seed、hot 和 group。所有延迟单位为 ms，调优用时为 s。
2. 在同场景 `run_*.json` 内查看 `mapping`，以其值进入 `physical` 下的对应配置。`ms.Q2` 为 21 次主计时，`plans.Q2` 是访问计划，`trace.Q2` 包含原生事件和计数。页访问按每次诊断的 `hits + misses` 计算，然后取五个种子的中位数。它不能当作物理 I/O 数或处理器缓存缺失数。
3. `sample_policy` 表示 H 与 J 的样本判断。H 在无新增退化模板且原退化集合严格缩小，或集合相同且时延下降至少 10% 时接受覆盖配置。J 额外要求使用该索引的查询已经在样本中退化。H、J 共用观测，未单独测量 J 的成本。`calibration` 表示 E 的完整数据判断。
4. `results/write/summary.csv` 每行是该组该种子 9 轮的中位数。按同种子先计算 100 × (1 − D/F)，再取 5 个比值的中位数。不要直接拿表 VIII 两列的中位数计算。样本的 H 没有学习写入比例。

## TiDB 正式运行入口

在有权限使用的独立 TiDB 测试实例所在主机运行。先使用 `RASI_PORT`、`RASI_USER` 和 `RASI_PASSWORD` 设置连接，详见下方第一轮说明。默认回环端口 4000。只在确认实验实例的实际端口后运行。程序将在独立临时数据库内建表、创建和删除测试索引、刷新统计信息、生成单查询推荐，最后清理自身创建的临时数据库。建议在独立测试账号和专用实例中执行。无需使用旧项目数据。

```sh
python -m pip install -r requirements.txt
python -B tidb_validate.py tidb-study --full
```

去掉 `--full` 仅做两项小规模检查。完整入口先执行两套冒烟检查，成功后顺序运行第一轮矩阵和第二轮验证，保存服务版本、可获取的组件数量、命令记录、摘要与校验清单。检查 `FINISHED` 是否为 `full`。失败时保留日志和已有记录。TiDB 写入代价尚未实现，`write_cost.py` 仅支持 SQLite。

重点复核 Q2 是否仍出现回表热点，Q4 是否发生满足条件的连接计划变化，以及 E 和 V 是否选择不同物理配置。TiDB 下同时保存 `EXPLAIN ANALYZE` 和 `TRACE` 结果。构造计划单测、官方文档示例和既有项目日志均不作为新运行的证据。

## 追踪参考

- [SQLite Trace Event Codes](https://www.sqlite.org/c3ref/c_trace.html)
- [SQLite 语句统计计数](https://www.sqlite.org/c3ref/c_stmtstatus_counter.html)
- [SQLite 连接计数](https://www.sqlite.org/c3ref/c_dbstatus_options.html)
- [TiDB 连接计划](https://docs.pingcap.com/zh/tidb/stable/explain-joins/) 和 [TRACE](https://docs.pingcap.com/zh/tidb/stable/sql-statement-trace/)

---

## 第一轮研究记录

本项目研究一个具体问题。若一条索引让频繁访问的普通商户变快，却让低频访问的大商户变慢，能否保留前者收益并修复后者的退化？

**当前交付是研究原型和可复算的 SQLite 本地预实验。TiDB 路径尚未完成真实实例验证。** 报告是辅助研究初稿。请小组成员核对原文、运行目标实验，再用自己的分析改写。不能把初稿直接作为课程作业提交。

## 先读哪几个文件

| 文件 | 内容 |
|---|---|
| `paper/RASI.pdf`、`paper/RASI.tex` | 8 页中文初稿、可编辑 LaTeX 源码。结果和待验证协议分别标示 |
| `results/sqlite/summary.csv` | 54 行主实验结果，按引擎、种子、热点比例和配置分组 |
| `results/sqlite/run_41_0.75.json` | 论文举例使用的完整样本筛选、校准、独立回放数据 |
| `results/sqlite/run_*.json` | 九次场景记录，含逐次延迟、SQL、计划、结果摘要、配置和诊断 |
| `results/audit.txt`、`results/details.txt`、`results/case_study.txt` | 数据核验、分组结果、权重临界值和校准记录 |
| `engine.py`、`run.py`、`plans.py` | 合成数据与数据库接口、索引筛选与反馈、受限的连接计划分析 |
| `test_rasi.py`、`results/tests.txt` | 12 项单元和本地流程测试及原始日志 |
| `tidb_check.py`、`requirements.txt` | 目标库冒烟检查与正式矩阵入口、TiDB 驱动依赖 |
| `SHA256SUMS.txt` | 交付文件校验和，覆盖清单自身以外的包内文件 |

## 原论文和项目改动

- Lightstone 和 Wang 的 [SQL:Trek Automated Index Design at Airbnb](https://www.vldb.org/pvldb/vol18/p5210-lightstone.pdf)，PVLDB 18(12)，2025，DOI 10.14778/3750601.3750638。采用采样建库、筛除未使用索引、按实测收益排序和复测。使用固定的候选列清单，最多保留四个次级索引，不包括通用 SQL 解析和企业级部署。
- Wu 等人的 [Understanding and Detecting Query Performance Regression in Practical Index Tuning](https://wentaowu.github.io/papers/sigmod26-qpr-detection.pdf)，PACMMOD 3(6)，2025 年 12 月，SIGMOD 2026，DOI 10.1145/3769839。借鉴计划配对、基数低估和代价重估。仅 Q4 的双表连接使用这一适配，缺少依据时输出未知。构造计划只用于验证计算。
- RASI 是项目组合策略的名称。项目在采样入选的索引上比较保持、撤销、回退和覆盖替换，按退化模板数、加权时延和索引数量选择。未宣称首创上述论文算法。原论文的生产数据、完整工具和性能数字均未复现。

## 复算与复跑

解压后在 RASI 目录下运行。实验使用 Python 3.12.16、SQLite 3.53.1、Windows 11。SQLite 需提供 dbstat 虚拟表。校验已有记录只需 Python 标准库。

```sh
python -B -m unittest -v
python -B audit.py results/sqlite
python -B details.py results/sqlite
python -B case_study.py results/sqlite
```

核验程序检查完成标志、参数分组、配置来源、计时次数、中位数、查询结果摘要一致性及 CSV 和 JSON 的对应关系。预期最后一行是 `PASS: 54 groups, 6804 timed test queries`。若需在自己的机器重新计时，使用从未创建过的输出目录。

```sh
python -B run.py --engine sqlite --out new-run
python -B audit.py new-run
python -B details.py new-run
python -B case_study.py new-run
```

原始 CSV 中 `wmed_ms` 是六个查询中位数按请求频率的加权平均，`mean_ms` 是全部执行时间的加权平均，`p95_ms` 来自按频率合并的延迟分布。论文按配置和热点比例跨三个种子取中位数。`speedup` 是同一场景的主键组加权时延除以当前组加权时延。计时、计划和筛选结果会随版本、机器、缓存和后台负载变化。不同的运行应分别保留。

### 固定实验条件

- 每个场景生成 12 万笔订单与 1.2 万名买家。样本库保留全部买家和 2 万笔订单。名义抽样率 5%，最低行数使实际比例达到 16.67%。
- 三个种子为 41、42、43。热点订单比例为 0.1%、30%、75%。Q1 至 Q6 的请求权重依次为 8、1、5、3、2、1。样本和全量校准各运行 9 轮，最终回放 21 轮。每轮打乱查询次序。三套参数不同，数据来源相同。
- 基线和候选在每个阶段比较结果摘要。诊断在计时循环外执行。6,804 次仅包括最终测试，不含预热、筛选、校准和诊断。所有 SQL 使用合成数据。
- 同时慢于主键基线 10% 以上且绝对差超过 0.2 ms 时计为某一模板退化。相同退化模板数下，只有加权时延降低超过 3% 才修改配置。结论受固定阈值和给定工作负载限制。

| 组别 | 含义 | 本地记录 |
|---|---|---|
| A | 主键，无次级索引 | 有 |
| B | 手工四个单列索引 | 有 |
| C | TiDB 对每条调优查询的内置推荐，项目按权重聚合 | 待验证 |
| D | 采样筛选，默认候选不含商户金额覆盖索引 | 有 |
| E | 反馈组，TiDB 另允许计划风险扩展备选项 | 仅实测反馈 |
| F | 采样阶段就允许商户金额覆盖索引 | 有 |
| G | 反馈只允许删除或回退 | 有 |
| V | 关闭计划风险，只依赖实测退化 | 仅 TiDB 单列此组 |

### 读懂结果

在 75% 热点条件下，Q2 延迟的跨种子中位数从 D 的 11.2377 ms 降至 E 的 4.3416 ms。F 的 4.2845 ms 对应同一最终索引集合。30% 热点条件下 E 未触发替换，F 的总体加权时延更低。这一对照支持覆盖索引的作用，尚无证据将改进归于连接计划风险模块。混合 P95 可能掩盖仅有 5% 权重的 Q2。

按照 `case_study.py` 输出对照表 II 和公式（7）、（8）。`validation.options` 是选择前的校准测量，`test` 是冻结后的测试记录。`D.steps` 和 `F.steps` 是样本阶段的候选变化。诊断中的 `vm_steps_rounded_down` 是独立运行时按 100 条虚拟机指令回调的近似计数，不代表 CPU 时间或分布式追踪。

## TiDB 目标实验

在获准使用的独立测试实例所在主机运行，避免生产库和共享业务实例。建议先核对 TiDB v8.5.8 的兼容性。脚本仅连接 127.0.0.1。通过会话环境变量 `RASI_PORT`、`RASI_USER`、`RASI_PASSWORD` 设置测试连接，默认端口 4000、用户 root、空密码。请使用专用测试账号，不把密码写入代码、命令日志或报告。

脚本检查服务类型，创建随机命名的 `rasi_lab_` 临时数据库，装载合成数据，反复建删测试索引并更新统计信息。正常结束和受控退出时回收自身创建的临时数据库。进程被强制终止可能留下测试库。原生推荐可能保存系统侧的建议记录。运行前确认测试权限和资源配额。无需使用旧项目的数据库。

```sh
python -m pip install -r requirements.txt
python -B tidb_check.py tidb-new --full
```

去掉 `--full` 只运行 2.4 万行、单种子的冒烟检查。加上该选项会先做同一检查，通过后再运行 8 组矩阵。报告正式数据时只使用 `tidb-new/matrix`。如有错误，保留错误信息和未完成的目录，先核对版本、SQL 支持、权限及计划列名。新一次尝试应换用新目录。没有 `COMPLETE` 标志的记录不可当作完整实验。当前压缩包没有 TiDB 实测文件。

1. 记录实际版本、部署和拓扑、资源配额、并发和后台负载。检查六条模板的原始推荐记录。C 组是单条建议加频率聚合，不能代表原生全局历史工作负载优化。
2. 逐一核对 `test.<组>.diagnostics.Q2` 和 Q4 下的 `actual`、`trace` 及 `plans`。比较访问路径、耗时、扫描行数与远程请求。TiDB 的成本单位不等于毫秒。按课程对动态追踪的具体口径，必要时另做系统级热点采样。
3. 检查 `validation.qpr.reason`、`validation.suspects` 和 `validation.chosen`。若 Q4 没有受到支持的计划转换，或 E、V 得到相同索引，不能据此宣称风险模块带来收益。若 F 已达到相近时延，应同时报告空间、建议生成开销和校准成本。
4. 逐轮归档测试、追踪和校验结果。组员独立核对论文及分析，补全实际运行环境、成员分工和排序，再决定报告结论。

## 论文排版

论文按 IEEEtran 单栏期刊类排版，文献内嵌。使用支持 XeTeX 的 Tectonic 或 XeLaTeX，在 paper 目录编译 RASI.tex。依赖 IEEEtran、xeCJK、amsmath、booktabs、url，以及 Times New Roman、Consolas、SimSun、SimHei 和 KaiTi。替换字体后需检查分页与表格。
