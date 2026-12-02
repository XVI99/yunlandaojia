# 第十章：订单优化实现与验收

本章使用课程数字订单号、状态机组件、实体和物理表。已移除本次新增的 UUID 状态适配、影子表和迁移路由，正常订单请求不做 UUID 兼容读取。

## 状态机

| 内容 | 函数或类型 | 行为 |
| --- | --- | --- |
| 状态 | `OrderStatusEnum implements StatusDefine` | 待支付、派单中、待服务、服务中、完成、取消、关闭 |
| 事件 | `OrderStatusChangeEventEnum implements StatusChangeEvent` | 定义源状态、目标状态和事件名称 |
| 快照 | `OrderSnapshotDTO extends StateMachineSnapshot` | 保存订单字段，实现快照编号与状态的读写 |
| 支付动作 | `OrderPayedHandler.handler` | 按待支付条件更新订单，失败则抛异常 |
| 状态机 | `OrderStateMachine extends AbstractStateMachine<OrderSnapshotDTO>` | 名称 `order`，初始状态 `NO_PAY` |
| 初始化 | `OrdersCreateServiceImpl.saveOrders / saveOrdersWithCoupon` | 使用用户编号作为分库键，在订单事务内调用 `start` |
| 支付 | `OrdersLifecycleService.applyPayResult` | 校验真实交易查询结果后执行 `PAYED` |
| 取消 | `OrdersLifecycleService.cancel` | 选择取消或对应的关闭事件 |
| 服务 | `OrdersLifecycleService.advance` | 同一事务更新服务单并执行开始/完成事件 |

`state_persister` 保存当前状态，`biz_snapshot` 追加状态与订单数据。事件源状态不匹配或订单条件更新失败时，不继续保存目标状态。

保留课程组件结构，补充了同秒快照排序、事务内查询数据库快照、提交后清理详情及列表缓存。普通快照更新也会清理列表缓存。这里是缓存最终一致方案，不声称 Redis 与 Seata 构成强一致事务。

## 三库九表

数据库为 `jzo2o-orders-0`、`jzo2o-orders-1`、`jzo2o-orders-2`；每库有 `orders_0..2`、`orders_serve_0..2`、`biz_snapshot_0..2`。当前三库处于同一个本地 MySQL 实例，不是三台服务器。

配置：`jzo2o-orders-base/src/main/resources/shardingsphere-jdbc-dev.yml`。

| 逻辑表 | 分库 | 分表 |
| --- | --- | --- |
| `orders` | `user_id % 3` | `floor(id % 10000000000 / 15000000)` |
| `orders_serve` | `serve_provider_id % 3` | 同上 |
| `biz_snapshot` | `db_shard_id % 3`，调用时传用户编号 | 将 `biz_id` 转 Long 后使用相同编号范围 |

保留课程广播表，另外增加 `orders_submission` 保存请求幂等和所用券编号。旧 UUID 数据没有复制到课程表，也没有双写。

`ops/prepare-course-orders.py` 为已有课程库补充索引和请求记录表。本次废弃的影子表已经清除，准备脚本不再包含旧方案的迁移与兼容分支。私有连接信息不写入源码。

## 查询优化

| 查询 | 函数 | 实现 |
| --- | --- | --- |
| 详情 | `OrdersManagerServiceImpl.getDetail` | 当前状态快照 → `OrderSnapshotDTO` → `OrderResDTO` |
| 详情缓存 | `getCurrentSnapshotCache` | `JZ_STATE_MACHINE:order:{id}`，30 分钟 |
| 用户列表 | `consumerQueryList` | 用户、`display=1`、可选状态、`sort_by < 游标`，降序最多十条 |
| 补齐列表 | `CacheHelper.batchGet` | 先查 ID，再批量读 Hash，只对缺失 ID 批量查库，保持 ID 顺序 |
| 列表缓存 | `CACHE_ORDERS:PAGE_QUERY:PAGE_{userId}` | 每个订单一个 Hash 字段，600 秒 |
| 页面 | `subPages/order/index.vue` | 触底续查、切换标签重置游标及滚动位置，忽略过期响应与重复项 |

九张订单表均有两组索引：

```sql
CREATE INDEX query_index_0 ON orders_0
    (orders_status, user_id, display, sort_by DESC);
CREATE INDEX query_index_1 ON orders_0
    (user_id, display, sort_by DESC);
```

示例中的表名依次替换为每库的三张订单表。用户列表不使用页码或 COUNT；运营后台仍使用普通分页。

## 业务衔接

- 地址只读取课程 `jzo2o-customer.address_book`，检查用户归属和删除标记。
- 价格来自上架且启用的课程基础数据，前端不能覆盖用户身份和金额。
- 数字订单通过 Feign 调用营销核销、退券，通过 Seata 协调事务。
- `CourseOrderJobs.cancelOverTimePayOrder` 取消超时订单并退券；`handleRefundOrders` 读取退款记录并调用实际交易服务。
- 支付页只接收订单编号，重新查询后端的总额、优惠和待付金额。

退款代码已接入，资金结果尚未完成真实通道联调，下单/退券检查不能替代付款和资金退款验收。

## 验证证据

2026-11-08，独立样本经真实网关、课程订单工程、营销工程、MySQL、Redis、Seata 验证。

| 检查 | 结果 |
| --- | --- |
| Maven | 订单入口及状态机 6 项、营销 10 项通过 |
| 实际接口与数据库 | `tests/chapter10_live.py`，45 项通过，测试数据已清理；结果 `.runtime/chapter10-live-results.json` |
| 三库九表 | 九个路由样本经 HTTP 更新状态，核对对应订单和快照；服务单按服务人员编号分库 |
| 回滚 | 快照插入故障后，订单、状态和请求记录一起回滚；删除故障后可重试 |
| 远程回滚 | 隔离观察表确认营销已核销，再让快照失败；Seata 恢复券与核销记录 |
| 缓存和分页 | 10+3 游标分页、运营页条数与总数、状态筛选、隐藏、部分缓存缺失补齐、顺序、九表两组索引覆盖能力 |
| 超时退券 | 对隔离订单设置支付超时，等待实际扫描完成取消与退券 |
| 浏览器 | 9 项通过；首屏十条、触底续查、标签重置、数字详情和支付金额，无未捕获 JavaScript 异常 |
| 前端构建 | 消费者 H5 生产构建通过 |

浏览器脚本为 `tests/chapter10_browser.js`，结果为 `.runtime/chapter10-browser-results.json`，截图位于 `output/playwright/chapter10-*.png`。测试样本、触发器和临时浏览器身份在完成后清理。

本次未伪造支付成功。支付处理器由单元测试验证，没有发起资金付款或退款。

## 范围

本章完成课程订单优化。AI 诊断、消息可靠性扩展和 TiDB 归档仍有旧存储实现，尚未接管数字订单；完整抢单与派单属于后续课程。新订单不回退读取旧存储，不能把本章通过解读为整个平台全部迁移或真实支付已经验收。
