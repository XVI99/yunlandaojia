# 前八章课程实现与验收

范围：第 1～8 章的正文、图示流程及课后实战。使用课程 foundations、customer、publics、orders-manager、trade、market 工程；订单使用数字编号。保留已经实现的订单状态机、分库分表、远程优惠券事务。

| 章节 | 核心链路 | 本轮处理 | 验收报告 |
|---|---|---|---|
| 1 项目入门 | 区域服务的查询、新增、价格、删除、上下架、热门；区域及服务项启禁用校验 | 核对 11 项功能，和后续搜索投影一起验证 | 综合实际测试通过 |
| 2 小程序首页 | 微信 code 登录、高德定位、首页服务、热门、详情、分类、地址簿 | 补地址归属校验、逻辑删除、默认地址并发互斥、参数及定位失败校验 | 首页和地址实际测试通过；高德返回真实城市地址；有效微信 code 登录待验证 |
| 3 首页缓存优化 | 非空永久缓存、空列表 30 分钟、禁用失效、每日零点刷新 | 启用 foundations 的独立 XXL-JOB 执行器，修复提交后缓存删除再次被延迟的问题 | Redis TTL、失效及实际 XXL 刷新通过 |
| 4 搜索下单 | serve_sync → Canal → RabbitMQ → serve_aggregation；数字订单事务 | 恢复本地同步表和课程消费者，明确 UTF-8 解码，修复 Windows 中文乱码 | 实际 binlog 新增/改价/删除与中文检索通过 |
| 5 订单支付 | 30 秒 @Lock 防重、真实 trade 支付渠道、结果查询 | 成功保留锁，失败释放；拒绝线程复用造成的重入 | 防重与订单校验通过；真实付款未通过，支付宝沙箱返回系统异常 |
| 6 订单取消 | 用户、运营、系统取消策略；关闭支付、退款意图、定时退款及超时取消 | 接入 8 种身份/状态策略，改用 XXL-JOB；运营不允许取消待支付订单 | 用户取消和 XXL 超时实际测试通过；退款分支单元测试通过，实际到账待验证 |
| 7 优惠券活动 | CRUD、统计、撤销、状态切换、已领券过期 | 使用导入的 market 工程及独立执行器 | 42/42 实际检查通过 |
| 8 抢券 | Redis 预热、Lua、10 个 Hash 同步队列、SyncManager、逐条数据库事务 | 恢复共享组件和 CommonUserApi，移除每活动自建线程池同步；迁移已受理记录 | 43/43 实际检查通过 |

本轮实际测试共 152 项：前六章综合 67 项、活动管理 42 项、抢券 43 项。独立测试数据均已清理。订单模块另有 10 项单元测试通过，营销模块 10 项单元测试通过；单元测试不等同于第三方联调。

报告分别是 `.runtime/course-eight-live-results.json`、`.runtime/chapter07-market-live-results.json`、`.runtime/chapter08-live-results.json`。本轮构建成功，日志为 `.runtime/course-eight-build.log` 和 `.runtime/course-eight-foundations-build.log`；新增取消分支测试日志为 `.runtime/course-eight-order-tests.log`。

## 关键实现位置

- 搜索业务投影：`CatalogSearchProjection`。所有业务变更与 `serve_sync` 在同一本地事务提交。`ServeCanalDataSyncHandler` 串行消费课程交换机，失败抛出，保留消息重试。ES 的重复写入和重复删除均允许。
- 下单：`OrdersCreateServiceImpl.placeOrder → Spring 代理 placeOrderLocked → saveOrders/saveOrdersWithCoupon`。逻辑锁名为 `ORDERS:CREATE:LOCK:用户:服务`，成功后 30 秒自动到期；相同请求键重放可返回原订单。
- 取消：`OrdersLifecycleService.cancel → OrderCancelStrategyManager.select → OrderCancelStrategy.cancel → finishCancellation`，检查和状态变化在同一事务执行。支付关闭时发现已支付，系统超时任务只保存支付结果，避免按未支付取消。
- 抢券：`ActivityCache.preHeat → CouponClaimService.claim → seizeCouponScript.lua → XxlJobHandler.seizeCouponSyncJob → SyncManager.start → HashSyncThread → SeizeCouponSyncProcessHandler.singleProcess`。事务返回后，组件再删 Redis 待同步字段。

## 对课程样例的必要修正

1. 课程的同步队列如果仅以用户编号为 Hash 字段，同一用户在相同分片领取多个活动时会覆盖。本实现保持 10 个队列和 Redis Hash 结构，字段采用 `活动编号:用户编号`，值仍是活动编号。
2. 普通 Redisson 锁允许同一线程重入。`unlock=false` 的防重锁必须拒绝线程复用造成的重入；方法失败时释放，成功时保留 30 秒。
3. 同步组件仅解锁当前线程持有的锁；HSCAN 每批实际限制 100 条；本轮全失败时停止，留给后续调度，避免无休止重试占住线程。
4. 地址簿需要校验用户归属；默认地址修改锁定用户行，覆盖“此前还没有默认地址”的并发情况。
5. Canal JSON 消息明确使用 UTF-8 解码，不依赖 Windows 默认编码；ES 批量写入接受 201，重复删除接受 404。
6. 在事务提交回调中调用 `evictIfPresent` 立即清理缓存，避免 transactionAware 将普通 evict 再次登记到已经提交的事务。

## 无需 IDEA 的运行方式

在 `code` 目录使用 PowerShell：

本机已经构建并准备好配置后，日常启动只需：

```powershell
.\ops\start-first-eight.ps1 -WithClients
```

脚本检查已记录进程的命令行，复用已运行的课程服务，不启动 AI 模型。首次配置或需要重新构建时才使用下面的步骤。

```powershell
# 基础设施就绪后生成本机私有配置与独立调度任务
python ops/prepare-course-eight.py
python ops/provision-canal.py

# 构建课程工程
.\mvn-jdk11.cmd -o -s .mvn/settings.xml -pl jzo2o-code/jzo2o-foundations,jzo2o-code/jzo2o-customer,jzo2o-code/jzo2o-gateway,jzo2o-code/jzo2o-market,jzo2o-code/jzo2o-orders/jzo2o-orders-manager -am package -B -ntp

.\ops/start-course-services.ps1 -Services jzo2o-foundations,jzo2o-customer,jzo2o-publics,jzo2o-gateway
.\ops/start-trade.ps1
.\ops/start-orders.ps1
.\ops/start-market.ps1
.\ops/start-clients.ps1
```

`prepare-course-eight.py` 需在相关服务停止时执行；旧 Redis 领取数据先保存快照，再转入课程队列，校验完成才删除旧键。不会删除业务订单。

前端 H5 和微信小程序构建均通过，日志为 `.runtime/course-eight-h5-build.log`、`.runtime/course-eight-weixin-build.log`。浏览器已实际走过城市选择、首页、分类、服务详情、地址选择、预约、支付页及取消；运营端创建 10 张券的活动，用户页面领取后由 XXL 自动落库，库存为 9，“我的优惠券”显示名称与有效期。支付页金额来自后端订单。浏览器报告为 `.runtime/course-eight-browser-results.json`，10 项流程检查通过，测试数据已清理；截图位于 `output/playwright/course-eight-*.png`。

经营统计首页当前仍请求后续订单统计模块并报错，该页面不在本轮前八章验收范围，不能据此宣称整个运营端所有菜单已完成。

微信登录必须使用用户自己的小程序 AppID、AppSecret 和有效的 `wx.login` code；当前 API 和浏览器验证使用本地签发的测试身份，未证明真实微信授权成功。真实支付需要相应商户渠道。当前支付宝沙箱创建订单返回 `20000 / aop.ACQ.SYSTEM_ERROR`，见 `.runtime/alipay-sandbox-check.json`；没有执行买家付款、到账退款或公网回调验收，不能将其写成已联调完成。
