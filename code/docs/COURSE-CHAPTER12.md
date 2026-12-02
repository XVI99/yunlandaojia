# 第十二章：抢单和派单

## 实现依据

以课程完整资料 `代码/all/jzo2o-orders.zip` 中的 `jzo2o-orders-seize`、`jzo2o-orders-dispatch` 为基础导入；客户中心采用课程 `ServeProviderHandler`。保留已有订单管理工程，补齐支付确认后的分流调用。

采用课程主线：MySQL 分流表 → Canal → RabbitMQ → ES/Redis；Redis Lua 抢单 → XXL-JOB 同步结果；ES 匹配服务者 → 策略与责任链 → 机器抢单。

| 功能 | 主要代码 |
| --- | --- |
| 支付确认后分流 | `OrdersLifecycleService.applyPayResult()` → `OrdersDiversionCommonServiceImpl.diversion()` |
| 临近预约时间转入派单池 | `SeizeJobHandler.seizeTimeoutIntoDispatchPoolJob()` |
| 抢单池进入 ES、初始化库存 | `OrdersSeizeSyncHandler.batchSave()` |
| 按城市、技能、距离查单 | `OrdersSeizeServiceImpl.queryForList()` |
| 抢单校验、Lua 扣库存和记录同步结果 | `OrdersSeizeServiceImpl.seize()`、`scripts/seizeOrdersScript.lua` |
| 创建服务单、推进订单、删除池记录 | `SeizeSyncProcessHandler.singleProcess()` → `seizeOrdersSuccess()` |
| 服务者配置同步 | 客户中心 `ServeProviderHandler` |
| 接单数量、服务时间同步 | 派单工程 `ServeProviderStateSyncHandler` |
| 派单池进入有序集合 | `OrdersDispatchSyncHandler` |
| 派单调度、线程池、策略与责任链 | `DispatchJobHandler`、`OrdersDispatchServiceImpl`、`strategys`、`rules` |
| 预约超时停止抢单与派单 | 两个工程的 `arriveServeStartTimeStop…Job()` |

## 运行配置

| 服务 | HTTP 端口 | XXL-JOB 执行器端口 |
| --- | --- | --- |
| 订单管理 | 11504 | 11526 |
| 抢单 | 11506 | 11536 |
| 派单 | 11507 | 11537 |

- 网关 `/orders-seize/**`、`/orders-dispatch/**` 通过 Nacos 路由到对应课程服务。
- 订单、服务单沿用课程三库九表；抢单池、派单池及服务者状态同步表按广播表管理。
- 抢单与派单使用相同 Redis 数据库 8，Hash 键保留课程 `{城市尾号}` 格式。
- Canal 使用四个独立 destination，订单广播表只读取 `jzo2o-orders-0`，避免同一业务变更重复采集三遍；客户配置读取 `jzo2o-customer.serve_provider_sync`。
- 新 Canal 容器为 `yunlan-course-orders-canal`；保留原有 Canal 及已有 binlog 位点。首次配置后直接启动 Canal 的 Java 入口，绕过镜像只支持单 destination 的便捷启动脚本。
- RabbitMQ 使用 `/yunlan-fulfillment` 中的课程交换机和四个课程队列。
- ES 索引为 `orders_seize`、`serve_provider_info`，两者位置字段均为 `geo_point`。
- Nacos 三个服务配置允许本地启动参数覆盖，原配置备份保存在私有 `.runtime` 目录。
- 派单轮询间隔配置单位为**秒**；默认 `180`，转换为 ZSET 时间戳时乘 `1000`。

首次准备：

```powershell
cd F:\_JavaProject\yunlandaojia\code
C:/Users/Lyj15/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe ops/provision-chapter12.py --backfill
C:/Users/Lyj15/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe ops/prepare-chapter12-jobs.py --enable
.\ops\start-chapter12.ps1 -WithClients
```

日常启动：

```powershell
F:\_JavaProject\yunlandaojia\code\ops\start-chapter12.ps1 -WithClients
```

## 验证记录（2026-11-10）

- 相关工程编译、打包通过。
- 订单模块 14 项单元测试通过，包含四个分流边界测试。
- 真实分流函数探针通过：调用实际区域/服务接口，写入课程数据库，验证“次日订单只进抢单池”“一小时内订单进两个池”，并验证重复调用不重复插入。探针结束清理测试池记录。
- `tests/chapter12_live.py` 的 32 项检查通过，真实使用网关、三库、Canal、RabbitMQ、ES、Redis、Seata 和 XXL-JOB。
- 20 个并发抢单请求只有一个成功，只生成一张服务单；服务单保存订单编号和用户编号，订单推进到待服务。
- 个人服务单初始为待服务，机构服务单初始为待分配；人工抢单来源为 1，自动派单来源为 2。
- 验证技能、城市、预约时间冲突、接单数量上限、未登录访问，以及成功后的池记录、索引和库存清理。
- 验证自动派单、临近预约转派单池、无匹配者时三分钟重试，以及预约超时清理。
- 第十一章客户功能回归 52 项通过。
- 测试创建的客户、服务者、订单和池记录均清理；服务保持运行。

主要证据位于私有运行目录：

- `.runtime/chapter12-verification.json`
- `.runtime/chapter12-test.log`
- `.runtime/chapter12-unit.log`
- `.runtime/chapter12-diversion-probe.log`
- `.runtime/chapter12-customer-regression.log`

**验证边界：**抢单、派单联调使用独立的已支付订单测试数据；分流另由真实业务函数探针验证。本轮未进行支付宝买家实际付款，不能将这些结果表述为真实支付全链路验收；本轮也未进行浏览器页面验收。

重新执行验证：

```powershell
cd F:\_JavaProject\yunlandaojia\code
.\mvn-jdk11.cmd -pl jzo2o-code/jzo2o-orders/jzo2o-orders-manager -am test '-Dtest=*UnitTest' '-Dsurefire.failIfNoSpecifiedTests=false' '-DskipTests=false'
.\ops\verify-chapter12-diversion.ps1
C:/Users/Lyj15/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe tests/chapter12_live.py
```

凭证由本地私有配置读取；不要将 `.runtime` 的配置、登录状态及日志提交到公开仓库。
