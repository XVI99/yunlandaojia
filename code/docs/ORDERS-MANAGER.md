# 课程订单工程

`/orders-manager/**` 由网关转到 `OrdersManagerApplication:11504`。入口直接使用课程的数字订单号、`Orders` 实体、Mapper、状态机和三库九表；已经移除这个入口中的 UUID 订单适配、扩展地址簿回退和影子分表方案。

## 工程与职责

| 工程 | 当前职责 |
| --- | --- |
| `jzo2o-orders-manager` | 下单、课程券核销、列表、快照详情、支付查询、取消、隐藏、服务状态更新和课程订单定时处理 |
| `jzo2o-orders-base` | 实体、Mapper、状态与事件枚举、订单快照、状态机、事件处理器和分片配置 |
| `jzo2o-statemachine` | 检查源状态、调用处理器、持久化状态、追加快照和清理快照缓存 |
| `jzo2o-redis` | 课程的 `CacheHelper.batchGet`，批量查询缓存并回源补齐缺失项 |
| `jzo2o-market` | 优惠券领取、立即核销、取消退券；订单编号校验只接受正数 Long 范围 |
| `jzo2o-trade` | 调用实际支付渠道，数字订单号直接作为 `productOrderNo` |

订单工程仍引用共享核心包中的身份校验与 JDBC/Seata 封装，但不会扫描其中的 UUID 订单业务组件。函数、规则和验证记录见 [第十章](CHAPTER10.md)。

## 下单调用链

```text
ConsumerOrdersController.place
  → OrdersCreateServiceImpl.placeOrder
      校验登录用户、课程地址归属、上架服务、数量和预约时间
      按课程基础表计算金额，生成数字订单号和 sort_by
      校验请求幂等，取得用户与服务维度的分布式锁
  → Spring 代理 placeOrderLocked（@Lock 成功后保留 30 秒）
  → Spring 代理 saveOrders / saveOrdersWithCoupon
      用券时通过 Feign 调用营销服务核销
      写 orders 与 orders_submission
      OrderStateMachine.start(userId, orderId, snapshot)
      写 state_persister 与 biz_snapshot
      本地事务和 Seata 协调提交或回滚
```

支付成功查询执行 `PAYED`，由 `OrderPayedHandler` 条件更新订单；取消、开始服务、完成服务也经过课程事件。`CourseOrderJobs` 只扫描本应用登记在 `orders_submission` 中的数字订单。

## 启动

先运行虚拟机中的依赖。在 `code` 目录使用 JDK 11：

```powershell
./mvn-jdk11.cmd -o -s .mvn/settings.xml -pl jzo2o-code/jzo2o-orders/jzo2o-orders-manager,jzo2o-code/jzo2o-market -am package
./ops/start-market.ps1
./ops/start-orders.ps1
```

Windows 重新打包前须停止占用目标 JAR 的 Java 进程。IDEA 运行 `OrdersManagerApplication`；私有连接配置保存在 `.runtime`。

## 验证范围

当前前八章综合验收为 `tests/course_eight_live.py`，67 项实际检查通过；新增取消分支、退款结果与竞争场景单元测试为 `OrderCancellationUnitTest`。旧 UUID 存储的检查结果不作为当前版本证据。详情见 [前八章](COURSE-FIRST-EIGHT.md) 与 [第十章](CHAPTER10.md)。

本章没有迁移 AI 诊断、消息可靠性扩展或 TiDB 历史归档，也没有实现后续课程完整的抢单、派单业务。那些扩展仍有旧存储代码，新订单不会回退读取它们，不能宣称整个平台已经迁移完成。

支付调用实际交易服务，本次没有执行资金支付、通知或真实退款联调。状态机单元测试使用测试依赖，不会生成虚构的付款成功结果。
