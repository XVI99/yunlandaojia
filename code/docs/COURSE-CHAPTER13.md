# 第十三章 订单统计

## 课程实现

本章以课程完整资料 `代码/all/jzo2o-orders.zip` 中的 `jzo2o-orders-history` 工程、历史同步服务和 Excel 模板为基础实现。历史数据源使用课程允许的 MySQL 教学方案，数据库为 `jzo2o-orders-history`。

| 功能 | 主要代码与流程 |
| --- | --- |
| 终结订单同步 | `OrderStateMachine.postProcessor()` → `HistoryOrdersSyncCommonServiceImpl.writeHistorySync()` |
| 数据进入历史服务 | 订单库同步表 → Canal → RabbitMQ → `HistoryOrdersSyncHandler`、`HistoryOrdersServeSyncHandler` |
| 冷热迁移 | `XxlJobHandler.migrateHistoryOrders()` → 历史订单、历史服务单的 `migrate()` 和 `deleteMigrated()` |
| 热表清理 | 订单管理工程 `HistoryXxlJobHandler.deleteFinishedOrders()`、`deleteFinishedOrdersServe()` |
| 日、小时统计 | `statAndSaveDataForDay()` → `StatDayServiceImpl`、`StatHourServiceImpl` → `HistoryOrdersSyncMapper` |
| 经营看板 | `OrdersStatisticsController.homePage()` → `OrdersStatisticsServiceImpl.homePage()` |
| Excel 导出 | `downloadStatistics()`，使用课程 EasyExcel 日、小时模板 |
| 历史查询 | 运营、用户、个人服务者、机构端的历史查询控制器 |

订单在已完成、已取消、已关闭时写入同步表。`sort_time` 为终结时间加 15 天；每日迁移已到期的记录。迁移失败或历史库未确认存在对应记录时，保留热订单。

## 数据表

订单三库中的 `history_orders_sync`、`history_orders_serve_sync` 为广播同步表。Canal 只读取 `jzo2o-orders-0` 的这两张表，避免重复采集三份广播数据。

历史库包含以下六张课程表：

| 表 | 用途 |
| --- | --- |
| `history_orders_sync` | 已终结、尚待归档的订单；提供统计输入 |
| `history_orders_serve_sync` | 尚待归档的服务单 |
| `history_orders` | 到期迁移后的历史订单 |
| `history_orders_serve` | 到期迁移后的历史服务单 |
| `stat_day` | 按日预计算的经营统计 |
| `stat_hour` | 按小时预计算的经营统计 |

统计按下单日期、小时归集。500 为有效订单、600 为取消订单、700 为关闭订单；订单总数为三类数量之和。金额沿用课程 SQL 的 `total_amount` 口径；均价按有效总额除以有效订单数计算，多日查询重新计算均价，避免平均每日均价。

查询支持最多 365 个自然日。同日展示 24 个小时，跨日展示每天；没有数据的时间点补零。导出支持小时明细、按日明细、月小计和空时间段。

## 联调修正

- 接上现有课程状态机与历史同步服务，确保同步表写入参与订单事务。
- 统一服务间日期反序列化，支持 JDBC 返回的 `LocalDateTime` 和 `Timestamp`。
- 修正迁移反连接结果缩小后继续使用 offset 导致的漏迁移；覆盖超过 1000 条的迁移场景。
- 补跑全部到期记录，避免任务某日未执行后永久漏掉早期记录。
- 删除历史库暂存数据时按已迁移的实际 ID、排序时间核对；热表删除前通过课程历史接口确认归档，并检查终态、版本时间及退款处理中状态。
- 修正空数据、跨月日期边界导出，以及金额求和的浮点精度问题。
- 保留运营权限校验和用户、服务者的历史详情归属校验。
- 统计任务完成后清理看板缓存；前端保留已选择日期，并在接口失败时给出提示。
- 将历史路由切到独立课程历史服务。

## 运行

| 项目 | 地址或端口 |
| --- | --- |
| 运营端 | `http://127.0.0.1:3000` |
| 网关 | 11500 |
| 订单管理 | 11504 |
| 历史订单服务 | 11508，路径前缀 `/orders-history` |
| 历史执行器 | 11538 |
| 订单管理执行器 | 由 `.runtime/orders-local.properties` 配置；本次为 11512 |
| Canal 容器 | `yunlan-course-history-canal` |

准备基础设施与定时任务：

```powershell
cd F:\_JavaProject\yunlandaojia\code
C:/Users/Lyj15/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe ops/provision-chapter13.py --enable-jobs
.\ops\start-chapter13.ps1 -WithClients
```

定时任务只注册到对应课程执行器：

| 任务 | 默认时间 |
| --- | --- |
| `statAndSaveData` | 每日 00:00 |
| `migrateHistoryOrders` | 每日 00:10；迁移前再次统计 |
| `deleteFinishedOrders` | 每日 00:20 |
| `deleteFinishedOrdersServe` | 每日 00:25 |

## 验证与边界

2026-11-10 验收结果：第十三章 44 项联调检查通过，订单及历史模块共 19 项单元测试通过；第十二章 32 项联调回归通过，运营端构建通过。1005 条记录分批迁移及迁移后清理验证通过。四个定时任务已启用，服务保持运行。

临时验收订单、历史记录和统计数据已清理并恢复原状，用户下载的 Excel 保留；因此验收结束后页面恢复为 0 是正常结果。

验收脚本为 `tests/chapter13_live.py`。它通过真实下单、取消、服务完成接口触发状态机，通过真实 Canal/MQ 进入历史库，通过 XXL-JOB 触发统计、迁移、删除任务，并检查导出的 XLSX 内容。

其中支付与履约前置状态采用独立测试数据，不表示完成了支付宝实际付款或实际退款；迁移测试会明确调整测试记录的到期时间，避免等待 15 天。

用户已手工确认运营页面：2026-11-09，有效 2 单、取消 1 单、关闭 1 单、有效金额 100.30 元、均价 50.15 元；10 时 3 单、11 时 1 单。用户实际下载的 `2026-11-09 全国经营分析统计.xlsx` 已检查，包含 24 条小时明细和一致的日汇总。

运行结果保存在私有 `.runtime/chapter13-verification.json`、`chapter13-test.log`、`chapter13-final-build.log`、`chapter13-operation-build.log`；不要把包含运行凭证的私有配置提交到公开仓库。

重复验收：

```powershell
cd F:\_JavaProject\yunlandaojia\code
.\mvn-jdk11.cmd -pl jzo2o-code/jzo2o-orders/jzo2o-orders-history,jzo2o-code/jzo2o-orders/jzo2o-orders-manager -am test '-Dtest=*UnitTest' '-Dsurefire.failIfNoSpecifiedTests=false' '-DskipTests=false'
C:/Users/Lyj15/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe tests/chapter13_live.py
```
