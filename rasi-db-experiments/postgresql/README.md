# PostgreSQL 覆盖索引的性能退化与维护时机选择

分布式数据库课程研究稿及复现实验包　｜　2026 年 12 月

论文位于 `paper/RASI_PostgreSQL.pdf`，双栏排版，8 页。可编辑源文件为同目录的 `RASI_PostgreSQL.tex`。文稿和程序使用生成式人工智能辅助，供独立复核、实验和改写。作者栏为课程项目占位。课程要求成员自行完成报告，不能直接提交生成稿。正式报告需按实际成员贡献填写姓名及排序。

## 一、在本地离线复核

解压后，在本目录使用 Python 3.12 运行以下命令。离线复算只依赖标准库，不需要数据库、GPU、网络或服务器账号。请保留源码原始换行符并启用断言，避免使用 `-O`。

```sh
python -B verify.py
python -B summary.py
```

第一条命令先校验 `SHA256SUMS.txt`，再从 114 份压缩实测记录重建七张 CSV 和计数文件，逐字节比对，最后核对论文表 IV 至 IX、部分关键配对降幅和两批维护测试的总时间。校验使用新的临时目录。第二条命令按数据集显示明细统计。若想保留复算表，可依次执行下列命令，其中 `recomputed` 需为新目录。

```sh
python -B audit.py results recomputed
python -B maintenance.py results recomputed
python -B check_tables.py recomputed
python -B summary.py recomputed
```

`verify.py` 与 `check_tables.py` 用于核对本版归档和论文。新测量会产生新的时延与决策，不应用本版摘要数值约束新实验。

## 二、实验记录与图表对应关系

| 位置 | 数据及用途 |
| --- | --- |
| `workload.py`、`experiment.py` | 合成订单、六个查询模板、采样、装载、固定和轮换回放、配对更新 |
| `policy.py` | 索引定义、候选筛选、执行计划配对、退化判定及配置选择 |
| `cluster.py`、`auto_explain.c` | 启停私有实例，编译并在独立诊断连接上加载追踪模块 |
| `results/study/w0` 至 `w2` | 9 个主场景和 25 个验证场景，每个场景一份 JSON.GZ 记录。包含查询参数对应的逐次时延、哈希、调度顺序、索引、追踪计划与主场景的读写批次 |
| `visibility.py`、`results/visibility` | 种子 201 到 205，共 15 个场景，三阶段读取、HOT 计数与维护计时 |
| `decision.py`、`test_policy.py`、`results/holdback` | 根据前一组估计三个阈值，锁定后使用种子 301 到 305 做 45 组对照 |
| `boundary.py`、`results/boundary` | 首轮测试后另选种子 401 到 405，在阈值附近补测 20 组，沿用相同估计量 |
| `results/analysis/latency.csv`、`decisions.csv` | 表 III 至 V、图 3 的计时、所选配置与索引大小。表 III 统计时按物理配置去重 |
| `results/analysis/plans.csv` | 图 2 及算子分析。完整计划见 `results/study/w0/run_101_300.json.gz` 中的 `rotating.trace`，按 `mapping` 定位 U 和 T 的 Q4 |
| `results/analysis/writes.csv` | 表 VI 的 243 个更新事务与提交后读取统计 |
| `results/analysis/visibility.csv` | 表 VII、VIII 和图 4 的时延、堆访问、更新计数及维护耗时 |
| `results/analysis/maintenance.csv`、`boundary.csv` | 图 5、表 IX 和两轮维护测试的配对耗时。`selected` 是事先选定路径的实测耗时，`oracle` 是事后两路径的较小值 |
| `results/analysis/counts.json` | 只读回放、追踪、写入、三阶段实验的计数。维护路径测试另外由 `maintenance.py` 统计 |

每份正式运行目录包含环境、协议、完成和停机记录。`protocol.json` 保存实验顺序及关键源码校验值。两个维护测试目录的 `locked.json` 保存相同的参数和估计数据来源校验值。记录中的 `hot` 场景参数为商户 1 接单概率，0.001 表示 0.1%。时间默认以毫秒计。

### 如何解释结果

- 只读实验共有 54,180 次正式计时和 2,580 份对应的诊断计划。每个场景先计算各模板时延中位数，再按权重 8、1、5、3、2、1 加权。相对降幅先在相同场景内计算，再对场景取中位数。追踪时延与常规计时分开。
- 在 25 个验证场景中，P 比采样基线 D 的加权时延配对降幅中位数为 76.58%，相对固定 X 为零。P 在 21 个场景直接采用 X。没有证据表明风险惩罚本身带来加速。
- 读写实验的 WAL 增量为日志插入位置之差，可能包含同一实例的后台活动。原始读写批次中 `write.batches[].results.*.hot` 是事务内诊断读数，部分读数跨批累计，不可当作单批 HOT 次数相加。表中 HOT 结论只采用独立三阶段实验刷新统计后的 `pg_stat_user_tables` 计数。`visibility.csv` 中相同表的累计更新次数会在每个阶段和查询行重复，不能再次相加。
- 维护规则只针对一轮更新后、下轮更新前预计重复的 Q2 查询，比较执行一次普通 VACUUM 后读取与直接读取。两条路径都包含第一个请求。比较不含双方共有的装载与更新成本，也不包含在线预测成本。校准阶段的 1,386 次是外推值，未经该次数附近的实测。
- 45 组常规配对和 20 组阈值补测分别汇总。它们选中较快路径的次数分别为 45 和 14。补测中有 16 组先测直接读取。相同种子和热点占比下，不同读取次数复用了更新序列。结论限于所测负载和环境，不宜把累计降幅直接当作线上收益。

## 三、在 Linux 上重新测量

原环境使用 A40 主机的 CPU、Linux x86_64、CPython 3.12.8、PostgreSQL 16.2、psycopg2 2.9.10。服务器有三个独立实验实例并行处理不同场景，分别绑定逻辑 CPU 0–1、2–3、4–5。后续阶段单实例绑定 6–7。实验不占用 GPU，不连接外部数据库。正式实验结束后私有实例均已停止。

准备普通用户、可执行临时文件的 `/tmp`、gcc、系统开发头文件、Bash、taskset、realpath 和 Python 3.12。每实例设置 384 MiB 共享缓冲区并另需数据与 WAL 临时空间。首次安装需要访问 PyPI 或本地预先下载对应 wheel。`wheels.json` 列出了精确文件名、来源和校验值。`pgserver` 仅提供 PostgreSQL 二进制及头文件，代码不调用它的 Python 管理接口。

```sh
python3.12 -m pip install --no-deps --only-binary=:all: --require-hashes --target ./deps -r requirements-pg.txt
bash reproduce.sh "$PWD/run01"
```

脚本拒绝使用已有输出目录。默认采用三个进程，至少需要六个可用逻辑处理器。只有两个逻辑处理器时可用 `WORKERS=1 bash reproduce.sh "$PWD/run02"` 串行运行。新环境的并发、缓存、存储和系统负载会改变结果。若 Python 命令名不同，可设置 `PYTHON`。如使用自行安装的 PostgreSQL 16，设置 `PGBIN` 指向包含 postgres、pg_ctl、initdb、pg_config 的目录，确保服务端头文件可用，并记录版本变化。

每个实例均由 `cluster.py` 在 `/tmp` 私有目录中创建，只用 Unix 套接字，关闭 TCP 监听。实验设置仅用于新建临时实例。完成后正常停机并清理该实例的临时数据目录。脚本依次执行小规模检查、索引与读写实验、三阶段维护实验、两轮配对测试和离线复算。单独的冒烟运行不计入论文数据。正式记录保存在新目录下的 `study`、`visibility`、`holdback`、`boundary` 和 `analysis`。实验期间关闭自动清理，用于控制测量时点，常规数据库仍应保留必要的维护机制。

## 四、图表和论文

`paper` 中已附五张矢量 PDF，可直接用于编译。Windows 上重新绘图需 ReportLab 4.4.9、Times New Roman 和宋体。绘图脚本读取本版 `results`，其中计划图使用种子 101、热点占比 30% 的原始追踪，其他数据图按组计算。图 1 表示实验设计。图 2 使用单次追踪的根节点累计时间，和表中的独立客户端计时分开。

```sh
python -B figures.py
cd paper
tectonic RASI_PostgreSQL.tex
```

也可使用 XeLaTeX 连续编译两次。排版依赖 IEEEtran、xeCJK、amsmath、booktabs、url、宋体、黑体、楷体、Times New Roman 和 Consolas。作者字段为源文件中的 `\projectauthor`。请在副本中编辑，保留原包用于核验。

## 五、来源

- [SQL:Trek](https://doi.org/10.14778/3750601.3750638) 及 [Wu 等关于索引调优退化检测的研究](https://doi.org/10.1145/3769839) 是采样与计划复核的参考。论文说明了本项目针对固定模板、四个索引名额和双表连接作的简化。
- `auto_explain.c` 取自 [PostgreSQL REL_16_2](https://github.com/postgres/postgres/blob/REL_16_2/contrib/auto_explain/auto_explain.c)，随附 `PostgreSQL-COPYRIGHT`。数据库原生机制和其余资料见论文参考文献。
- 查询模板和生成器由本项目先前的 TiDB 版本迁移。归档中的执行计划、时延、空间和维护记录全部来自此次 PostgreSQL 实验。原 TiDB 结果没有混入本包。
