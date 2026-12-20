# 天猫商家与用户运营离线数仓

本项目使用天猫真实公开竞赛数据，帮助商家与用户运营人员回答谁来互动、谁购买、谁再次回访，以及有标签样本的复购表现。系统以Kimball维度建模组织两类事实和共享维度，以ODS、DWD、DWS、ADS分层加工，使用Superset进行多维分析。

## 系统能做什么

- 按商家、日期和月份查看活跃人数及购买用户占比，保留精确跨日去重。
- 比较商家内的脱敏类目、品牌，按年龄组和性别分析用户。
- 计算完整窗口内的7日回访，并单独展示复购标签样本比例。
- 展示教学KPI的值、历史参考、目标、状态和趋势，回查源记录。
- 通过Airflow观察分阶段加工、质量验收、重试和发布。

这是历史竞赛样本的离线数仓，分析范围不代表天猫全平台。数据不包含订单号和金额，不计算GMV、客单价或严格漏斗转化。

## 架构

CSV → Python接入 → ODS → DIM/DWD → DWS → ADS → Superset。ClickHouse执行SQL转换和存储；Airflow调度同一入口；PostgreSQL保存Superset配置；Docker Compose管理容器，DBeaver供SQL查询。

![总体数据流](docs/figures/layers-report.png)

## 快速开始

准备Python3.11以上及Docker，按[官方入口](https://tianchi.aliyun.com/dataset/42)下载原始数据。目录应包含：

```text
天猫电商用户行为与复购数据/data_format1/data_format1/
  user_log_format1.csv
  user_info_format1.csv
  train_format1.csv
```

```powershell
python scripts/init_env.py
docker compose up -d clickhouse
python warehouse.py --scope sample
python warehouse.py --scope full
docker compose -f compose.yaml -f compose.bi.yaml up -d --build
docker compose -f compose.yaml -f compose.airflow.yaml up -d
```

样本行为40748行，基础画像和训练标签各自全量。成功全量发布到tmall_ads；样本发布到独立的tmall_sample_ads，不覆盖全量看板。访问[Superset](http://127.0.0.1:18088)和[Airflow](http://127.0.0.1:18080)，账户说明见部署手册。

## 代码分工

| 路径 | 职责 |
|---|---|
| warehouse.py | 命令入口，支持完整或单阶段运行 |
| warehouse_core/io.py | ClickHouse HTTP连接、CSV读取、源校验和运行锁 |
| warehouse_core/pipeline.py | 接入、模型、汇总、KPI和质量阶段 |
| warehouse_core/publication.py | 隔离样本通道、维护窗口发布与回退 |
| sql/01至05 | ODS、DIM/DWD、DWS、分桶回访及ADS的SQL |
| config/kpi.json | 教学目标、历史对比窗口及责任角色 |
| airflow/tmall.py | 9个有依赖、可重试的任务 |
| superset/ | 连接、数据集、图表和看板初始化 |
| scripts/ | 独立核对、明细回查和证据导出 |
| docs/ | 面向使用者的说明、逻辑表和可编辑图示 |
| management/ | 课程要求对照、阶段交接与验收记录 |
| evidence/ | 本版本实际运行与校验证据 |
| opendesign/、deliverables/ | 汇报源文件、PPTX、报告和录屏操作清单 |

详细说明见[文档导航](docs/README.md)。配置与原CSV不提交Git，不需要宿主机安装pandas、Spark或ClickHouse服务。旧tmall-course与本仓库tmall-warehouse是不同部署，两者端口相同，详见[部署手册](docs/部署与运维手册.md)。

## 已验证的规模与示例

全量源日志54,925,330条；54,925,284条有效记录进入DWD，46条超出观察范围的记录隔离。七个物理维度和两类事实共享业务键，9阶段Airflow支持质量检查及失败恢复。商家3828在0511有272条日志、184位活跃用户和70位购买用户。

[需求与手册](docs/README.md)、[报告](deliverables/期末大作业报告.docx)、[答辩PPT](deliverables/期末答辩-厦大深蓝版.pptx)、[翻页讲稿](deliverables/翻页讲稿-厦大深蓝版.md)、[录屏清单](deliverables/录屏操作清单.md)及[实际验证证据](evidence/)均在本仓库。HTML演示源见[OpenDesign说明](opendesign/README.md)。
