# RASI · PostgreSQL 与 TiDB 索引优化实验

本项目用六类订单查询研究索引选择、查询性能退化和读写代价。两个版本都保留了论文、实验代码、原始计时、执行计划和离线复核程序。

| 版本 | 阅读论文 | 复现实验 | 数据 |
| --- | --- | --- | --- |
| PostgreSQL 16.2 | [PostgreSQL 覆盖索引的性能退化与维护时机选择](postgresql/paper/RASI_PostgreSQL.pdf) | [说明](postgresql/README.md) · [LaTeX 源稿](postgresql/paper/RASI_PostgreSQL.tex) | [汇总表](postgresql/results/analysis) · [原始记录](postgresql/results) |
| TiDB 8.5.8 | [面向 TiDB 的采样索引选择与查询性能退化分析](tidb/paper/RASI_TiDB.pdf) | [说明](tidb/README.md) · [LaTeX 源稿](tidb/paper/RASI_TiDB.tex) | [汇总表](tidb/results/analysis) · [原始记录](tidb/results/tidb) |

## 两个版本分别研究了什么

**PostgreSQL** 关注更新后仅索引扫描为何会变慢。热点商户占比为 75% 时，更新使查询时延中位数从 6.025 ms 升至 32.603 ms，普通 VACUUM 后回到 6.221 ms。基于读取次数和维护成本的规则在首轮 45 组测试中均选中较快路径，在阈值附近的 20 组补测中选中 14 组。[执行器记录](postgresql/results/analysis/visibility.csv) · [首轮测试](postgresql/results/analysis/maintenance.csv) · [阈值补测](postgresql/results/analysis/boundary.csv)

**TiDB** 关注采样推荐、全量复核和轮换参数下的性能退化。轮换实验中，策略 P 在九个场景均选中 T。相对主键基线，加权时延的配对降幅中位数为 93.84%，其中六个场景的区域汇总查询出现退化。相对固定配置 T，选择策略没有额外提速。[配对结果](tidb/results/pairs.txt) · [严格筛选的事后对照](tidb/results/strict.txt)

两套实验的引擎、配置和测试阶段不同，工作负载有共同来源。各项降幅只对应本版本内部的基线，不能据此判断两个数据库谁更快。

## 离线复核

从仓库根目录运行，建议使用 Python 3.12 并保持断言开启。以下操作用已有记录复算，无需启动数据库。TiDB 的 `recheck` 需要是新目录。

```sh
cd postgresql
python -B verify.py
cd ../tidb
python -B tidb_report.py results/tidb/study results/tidb/rotating recheck
python -B pairs.py recheck
python -B strict_replay.py results/tidb/rotating recheck/strict.csv
```

完整测量需要独立的 Linux 实验环境，具体依赖和命令见各自目录的说明。归档校验按字节进行，仓库保留原始换行格式。TiDB 的两份运行设置将服务器绝对输出路径替换为相对路径，并同步更新了校验清单。两版的计时和论文均保留原始内容。

## 资料与使用说明

采样思路参考 [SQL:Trek](https://doi.org/10.14778/3750601.3750638)，查询退化判定参考 [Wu 等人的研究](https://doi.org/10.1145/3769839)。实现范围与限制见各版论文。PostgreSQL 追踪模块附有[上游版权声明](postgresql/PostgreSQL-COPYRIGHT)。

本项目是生成式人工智能辅助完成的课程研究材料，供独立复现实验与改写，不直接作为课程作业提交。
