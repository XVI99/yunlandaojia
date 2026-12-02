# 分布式家政履约与 AI 故障诊断平台：实施记录

更新日期：2026-10-28。原课程缺失订单、营销和支付业务服务实现源码，本轮保留原基础、客户和网关工程，新增独立履约模块以兼容主要客户端接口。没有把原课程全部功能视为本轮开发成果。

## 模块

| 模块 | 实际实现 | 主要入口 |
| --- | --- | --- |
| 预约与支付 | 价格快照、所有权、幂等、优惠券、模拟支付退款 | OrderService、BusinessService、CourseController |
| 派单及履约 | 城市/技能/距离/容量、唯一接单、机构员工分配 | DispatchService、AdminBusinessController |
| 可靠消息 | 事务 Outbox、租约、确认、去重、重试、死信、重放 | ReliableEvents |
| 并发抢券 | Lua、Sentinel、Redisson、JUC、落库及异常保留 | CouponService |
| 分片及归档 | 同实例三表、TiDB 读回校验、幂等映射、冷热历史衔接 | OrderArchive、BusinessService |
| 检索及缓存 | 同步表、Canal/MQ/ES、版本约束、墓碑、重建、缓存失效 | SearchSyncService、SearchController |
| 统计及审计 | 日期筛选、趋势、XLSX、角色隐藏、取消退款审计 | StatisticsController、BusinessService |
| 身份与客户端 | JWT 验签/过期/角色、网关路由、四端构建及列表契约适配 | CourseIdentity、原 JwtTool/TokenFilter、jzo2o-front |
| AI 诊断 | 多源 MCP、LangGraph、审批、前置条件、恢复复核、Checkpoint | agent/workflow.py、tools.py、app.py |
| 模型实验 | completion-only LoRA、基线评估、vLLM、两组 AWQ | model/、model-output/ |
| 可观测性 | OTel、Jaeger、Prometheus、Grafana、ES 脱敏日志 | ops/provision-monitoring.py、telemetry-tunnel.py、log-collector.py |

Java 订单共享逻辑现位于 `jzo2o-code/jzo2o-orders/jzo2o-orders-core/src/main/java/com/jzo2o/orders/core`；下单入口位于 `jzo2o-orders-manager`，履约工程保留任务启动入口。变更与验证见 `docs/ORDERS-MANAGER.md`。

## 关键取舍

- Outbox 保证业务和待发事件原子写入，MQ 允许重投，消费端事务去重；没有声称端到端严格恰好一次。
- 独立 Redis 使用 AOF always，抢券返回受理状态；落库失败保留记录，重试耗尽不静默丢弃。
- 归档先写 TiDB 并逐字段读回，再检查订单版本删除热数据；请求幂等映射持续保留。
- 服务目录修改与搜索同步记录在同一 MySQL 连接的本地事务中提交，之后由 Canal、RabbitMQ 更新 ES；部署要求基础库和履约库处于同一实例。第四章补齐与本轮验收见 [CHAPTER04.md](CHAPTER04.md)。
- 模型诊断与恢复授权分开，原始输出保留，分类须通过确定性业务条件核对；证据不足、分类冲突转人工。生成解释尚未进行语义正确性标注。
- 两次 AWQ 可部署但未经约束输出未通过 JSON 对象契约，默认保留已验证的 FP16 + LoRA。

## 验证

Java 根聚合 22 模块构建通过；最新履约修改另行构建通过。四前端构建通过。已执行核心中间件、业务、边界、客户端 API、CDC、Redis 重启、Checkpoint 重启和真实模型审批恢复验证。浏览器覆盖运营、诊断恢复、用户/服务人员主要列表和机构入口，未覆盖全部课程页面。

实测结果由 ops/write-verification.py 从保留的 JSON 生成到 docs/VERIFICATION.md；端口、命令和环境要求在 docs/RUNBOOK.md。

## 边界

支付退款为 SIMULATOR。真实微信、短信、地图等外部服务未配置。TiDB 单节点 Unistore，MySQL 单实例三表，Jaeger 内存上限 500 条 trace，列表读取存在实验容量上限。没有生产高可用、全部课程业务验收或未知故障泛化结论。

## 2026-10-29：补齐手动刷新区域缓存

原 `operation.RegionController.refreshRegionRelateCaches(id)` 占位接口已接入 `IRegionService.refreshRegionRelateCaches(id)`。服务层先校验区域存在，正常返回后清理已开通区域列表、指定区域的首页服务图标、热门服务和服务类型缓存，不清空其他区域或全局服务项目资料。无缓存时可重复调用；无效区域不触发清理。

刷新采用缓存失效、后续读取按需重建，没有在接口中预热或新增空值占位。热门服务和服务类型当前读取方法仍直接查数据库，清理其已定义的缓存命名空间不等于新增了读取缓存。该操作不刷新 Elasticsearch 或新增履约模块的服务缓存，也不提供并发读写强一致保证。

新增 `RegionCacheRefreshTest` 的 4 项测试以实际 Spring 缓存代理和内存 CacheManager 验证 HTTP 委托、角色权限、区域隔离、非法编号不清理及重复刷新。课程父 POM 将测试 skip 硬编码为 true，新增模块专用 profile `region-cache-check` 显式运行该测试，不改变其他课程测试的默认行为。

`tests/region_cache_refresh.py` 经真实网关及 Redis 检查清理、其他区域/服务项目保留、非法编号、角色权限、重复刷新及首页缓存按需重建。初次联调发现基础服务实际连接宿主机 localhost Redis，启动脚本已使用私有运行配置显式绑定课程虚拟机 Redis（密码从环境变量读取），并完成重新部署验证。测试会恢复原有缓存内容及剩余有效期。

## 2026-10-29：区域配置接入履约

新增 `RegionPolicyService.forCity(city)`，每次操作读取原课程区域配置，缺失或非法配置拒绝处理，不再静默使用独立实验默认值。新增只读授权限于区域配置表和服务方评分列。

- 接单量：区分个人与机构，对未完成的 ASSIGNED/SERVING 订单计数，在服务方行锁内检查；有效上限取区域限制与个人档案限制的较小值。
- 半径：区分个人和机构，有效半径取区域半径与档案半径的较小值；支持机构原配置的 200 公里半径。
- 分流：按下单时刻至预约开始的时间差判断，短间隔订单进入直接派单，不能绕过派单邀请抢单；其余进入抢单池。
- 抢单超时：从付款时刻计算，实验免支付订单回退至履约入池时刻；超过区域分钟数后，抢单和派单同步进行。
- 派单轮次：新增 `f_dispatch_rounds` 记录下一轮时间，在订单行锁下推进并过期旧邀请，按秒数控制间隔，拒单者排除、到期后可轮换候选人。扫描频率仍为 5 秒，因此有扫描调度粒度。
- 派单策略：读取配置中的距离优先、评分优先或当前在手订单量优先，稳定排序后选择候选人。

区域参数实时从库读取，修改后后续操作使用新配置；已排定派单轮次沿用持久化截止时间，下一轮采用新的间隔。个人档案可以设置更小的半径与容量。原课程的意向范围文本没有作为多边形地理围栏解析。配置初始化默认值不等于现有区域实际值，例如北京当前分流间隔为 180 分钟。

`RegionPolicyTest` 7 项逻辑测试通过；`tests/region_policy_live.py` 验证两类默认参数、半径、并发接单量、近预约分流、轮次截止时间、抢单超时及配置修改无需重启。实测临时调整北京区域参数后在 finally 恢复原值，新增订单和服务方均为隔离实验数据。该脚本只在本地无并行配置编辑时执行，通过环境变量提供管理口令。


## 2026-11-07：第四章搜索下单

补齐事务内搜索资料更新、IK 新索引与存量重放、数组/分页搜索接口、服务和地址内部查询，以及订单项目分类快照。真实网关、Canal、RabbitMQ、ES 与数据库故障回滚检查均通过。具体实现、测试口径和部署前提见 [CHAPTER04.md](CHAPTER04.md)。
