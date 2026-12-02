# 第九章：核销优惠券实现与验收

> 第十章已将课程订单入口切换为数字订单与三库九表。下文共享核心函数和验收记录描述切换前版本；当前函数与重新验收结果以 [第十章](CHAPTER10.md) 和 [订单工程说明](ORDERS-MANAGER.md) 为准。营销端核销与退券接口继续使用。

本章已接入资料中的营销、API 和订单工程。用户端经网关访问订单服务，订单服务通过 Feign 调用营销服务；用券发生在创建订单时，取消订单时退券。订单和营销各自提交本地事务，由 Seata AT 协调全局提交或回滚。

## 功能与函数

| 功能 | 入口与调用顺序 | 当前行为 |
| --- | --- | --- |
| 我的优惠券 | `GET /market/consumer/coupon/my` → consumer `CouponController.mine` → `CouponServiceImpl.queryForList` → `CouponLifecycleService.mine` | 读取登录用户，按状态筛选，按领取时间与编号降序，每屏 10 条 |
| 可用券 | `GET /orders-manager/consumer/orders/getAvailableCoupons` → `OrdersCreateServiceImpl.getAvailableCoupons` → `MarketingCouponClient.available` → `CouponApi.getAvailable` → `CouponLifecycleService.available` | 订单服务按实际售价乘数量算总额；营销服务校验归属、期限、门槛、未使用及未撤销，按优惠金额降序 |
| 下单核销 | `ConsumerOrdersController.place` → `OrdersCreateServiceImpl.placeOrder` → `OrderService.book` → `CouponTransactions.execute` → `CourseCoupons.reserve` → `MarketingCouponClient.use` → `CouponLifecycleService.use` | 立即登记已使用、使用时间与订单编号，插入核销记录，返回优惠金额；订单保存优惠和待付金额 |
| 取消退券 | `OrderCancelStrategyManager.cancel` → `CouponTransactions.execute` → `Context.close` → `CourseCoupons.release` → `MarketingCouponClient.useBack` → `CouponLifecycleService.useBack` | 先退券，再关闭订单；同一全局事务内协调两端修改 |
| 支付超时 | `OrdersHandler.cancelOverTimePayOrder` → `BusinessService.expireUnpaid` → `OrderCancelStrategyManager.expireUnpaid` → `cancel` | 定时调用也使用程序式全局事务，退券身份取自订单所属用户 |

这里 `CourseCoupons.reserve` 是保留的共享核心方法名。开启 `REMOTE_COUPONS` 后，它调用营销服务的 **use 核销接口**，不会等到支付成功才核销。

## 接口与身份

| 接口 | 参数 | 返回 |
| --- | --- | --- |
| `GET /market/consumer/coupon/my` | `status`；可选 `lastId` | 当前用户的优惠券列表 |
| `GET /orders-manager/consumer/orders/getAvailableCoupons` | `serveId`、`purNum` | `data.list`，保持现有用户端格式 |
| `GET /market/inner/coupon/getAvailable` | `totalAmount` | 可用券列表 |
| `POST /market/inner/coupon/use` | `id`、`ordersId`、`totalAmount` | 实际优惠金额 |
| `POST /market/inner/coupon/useBack` | `ordersId`、`userId` | 操作结果 |

用户接口验证签名登录令牌，不接受前端用 `userId` 指定他人身份。内部接口由 `InternalCouponFilter` 校验专用服务凭证和委托用户；写调用还传递 `TX_XID`，在营销分支绑定 Seata 上下文。凭证保存于本地私有配置，不返回浏览器。直接拿浏览器令牌或伪造用户头调用内部接口会被拒绝。

内部 `/inner` 路径不经过课程统一响应包装，因此控制器显式返回 `Result`，Feign 按同一结构解析。

订单沿用已有 UUID，公共 DTO 的 `ordersId` 使用字符串。数据库券编号是 Long，对浏览器序列化为字符串，避免 JavaScript 丢失精度。

## 查询与金额

- 我的优惠券支持未使用 1、已使用 2、已过期 3、已作废 4。有效期和作废状态在查询时判断，不需要等待状态任务运行。
- 游标先验证归属，再用 `(create_time, id)` 作联合边界。只用 `id < lastId` 却按时间排序，可能漏数据；当前处理了时间与编号顺序不一致的情况。
- 可用券必须满足 `0 < 优惠金额 < 订单总额`，不允许优惠超过总价或形成零元订单。最终下单时再次校验。
- 折扣在库中以百分比保存，例如 80；接口表示为 8 折。使用 `BigDecimal`，先将折后应付金额四舍五入到分，再计算优惠；订单内部以整数分保存。
- 前端传入的总额、单价、优惠金额和用户编号不能覆盖服务端事实。
- 页面将导航标题置于滚动容器外，为单一滚动容器绑定 `scrolltolower`；加载期间防重复请求，响应带版本检查，切换标签时重置滚动位置和游标并忽略旧响应。标签状态由父页面同步。滚动容器保持挂载，通过 `scroll-top` 重置位置，避免返回缓存页面时重建容器，引发 H5 激活钩子的空引用错误。

## 核销与退回

`CouponLifecycleService.use` 在营销本地事务内按活动、优惠券、凭据的顺序加锁，检查用户、状态和门槛，保存：

1. `coupon_reservation` 的 `USED` 凭据及本次订单总额、优惠金额。
2. `coupon.status=2`、`use_time`、`orders_id`。
3. `coupon_write_off`，包含实际用户资料和订单编号。

同一订单、同一金额重复核销返回原优惠；已使用券不能用于另一订单。下单请求键还会限制重复创建订单。

`CouponLifecycleService.useBack` 根据“订单编号＋用户编号”查询核销记录，从记录取得券编号，避免相信请求指定的券。事务中写退回记录、恢复券状态、明确执行 `orders_id=NULL,use_time=NULL`，释放凭据并删除该订单的核销记录。重复退回没有新的副作用。

| 退回时情况 | 恢复状态 |
| --- | --- |
| 未过期、未撤销 | 1，未使用 |
| 已过期 | 3，已过期 |
| 活动已撤销或删除 | 4，已作废 |

服务人员放弃已接单的服务只释放接单关系，不把客户订单取消，也不退券。

## Seata 与分表

`CouponTransactions.execute` 使用程序式全局边界，覆盖 HTTP 下单、取消以及定时超时调用；不依赖类内调用能触发 AOP。营销侧 `@Transactional` 管理自己的 AT 分支。

订单数据源顺序为：

```text
JdbcTemplate → ShardingSphere → ShardingSeataDataSource → HikariCP → MySQL
```

Seata 代理真实连接，在分表 SQL 改写后处理物理表，避免同时给逻辑数据源再套一层代理。`ShardingSeataDataSource` 提供 ShardingSphere 需要的连接元数据属性。订单侧关闭自动数据源代理，营销侧启用自动代理；两库分别有 `undo_log`。

本地 `seata.lock_table.pk` 原为 36 字符，而订单请求凭据主键由用户编号和最长 80 字符的请求键组成。`prepare-chapter09.py` 将过短的 Seata 主键元数据列扩展到 256，解决合法请求在注册全局锁时失败的问题；不会删除锁、全局会话或业务数据。已有更长字段保持原样。

本次验证中两个业务库仍在同一台 MySQL 上，但两个 Java 进程通过 Feign、各自连接和 Seata 分支协调事务。尚未做不同 MySQL 主机、Seata 故障恢复和容器化部署验收。旧营销视图仍供兼容读取及旧订单使用，新页面用券走远程核销链路。

## 准备、构建与运行

先完成既有课程服务和第七、八章的环境准备。在 `code` 目录执行以下命令，Python 使用已安装 `.venv-ops` 依赖的运行时：

```powershell
python ops/prepare-chapter09.py
# 修改源码后再构建；已运行的相应 JAR 需先用 stop-services.ps1 停止。
./mvn-jdk11.cmd -o -s .mvn/settings.xml -pl jzo2o-code/jzo2o-market,jzo2o-code/jzo2o-orders/jzo2o-orders-manager,jzo2o-code/jzo2o-fulfillment -am package -B -ntp
./ops/start-market.ps1
./ops/start-trade.ps1
./ops/start-orders.ps1
./ops/start-fulfillment.ps1
./ops/start-course-services.ps1
./ops/start-clients.ps1
```

准备脚本创建必要的撤销日志表、补充券凭据金额字段和专用权限，生成或保留服务间凭证，启用远程用券与 Seata；私有配置写入 `.runtime`。虚拟机必须运行，提供 MySQL、Redis、RabbitMQ、Nacos、Seata 等依赖。

| 页面 | 地址 |
| --- | --- |
| 我的优惠券 | `http://127.0.0.1:5175/#/pages/coupon/coupon` |
| 我的订单 | `http://127.0.0.1:5175/#/subPages/order/index` |
| 抢券 | `http://127.0.0.1:5175/#/pages/coupon/index` |
| 营销接口文档 | `http://127.0.0.1:11510/market/doc.html` |

## 验收证据

2026-11-08，通过真实网关、Feign、Seata、MySQL 和 Redis 验证：

- `tests/chapter09_live.py`：42 项通过，包含我的券分页与用户隔离、可用券与折扣、立即核销、请求幂等、退券、并发、撤销与过期、XXL-JOB 超时退券，以及跨服务回滚。结果见 `.runtime/chapter09-live-results.json`。
- 订单写入失败：营销分支已核销后注入错误，Seata 恢复券与核销凭据，订单和请求记录均不残留。
- 取消订单失败：营销分支已退券后注入错误，Seata 恢复已使用券与核销记录，订单维持待支付。两个故障注入使用隔离观察表确认故障确实发生在营销分支提交之后。
- 8 个并发下单请求只生成 1 笔订单和 1 条核销记录。
- 第八章回归 `chapter08_live.py`：42 项通过；订单联动回归 `orders_manager_live.py`：36 项通过。这两套存在重叠，不累加为独立覆盖数。
- Maven：营销 10 项单元测试、订单共享核心 30 项、订单入口 6 项通过；消费者 H5 生产构建通过。
- 浏览器 8 项检查通过：页面下单核销、取消退券、12 张券滚动加载且不重复、已使用及未使用标签、标签切换后继续分页、标题固定，以及从其他页面返回时无 JavaScript 异常。实测订单总额 1000 元、优惠 20 元、待付款 980 元，数据库独立核对状态及凭据；结果见 `.runtime/chapter09-browser-results.json`，截图见 `output/playwright/chapter09-*.png`。

本次复核重新通过第九章 42 项真实接口检查和上述 8 项浏览器检查，修复了优惠券缓存页面再次激活时的滚动组件空引用，并通过消费者 H5 生产构建。第八章及订单回归数量为先前验收记录，本次仅重跑第九章链路和受影响的页面。

所有验收均使用隔离样本并清理。没有发起付款或伪造支付成功；支付宝沙箱系统异常尚待恢复，真实付款、通知和资金退款的联调不包含在本章优惠券通过结果中。
