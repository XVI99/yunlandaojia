# 第四章：搜索下单
当前使用课程的 foundations、customer、orders-manager 工程；订单编号为 Long。前端经过网关调用这些服务。

## 搜索同步
```text
运营上架、改价、修改项目或分类
→ CatalogSearchProjection（与业务修改处于同一本地事务）
→ jzo2o-foundations.serve_sync
→ MySQL ROW binlog → Canal → RabbitMQ
→ ServeCanalDataSyncHandler → ES serve_aggregation
→ ServeSearchService → 用户搜索页面
```

- 上架插入完整聚合记录，修改更新聚合记录，下架删除聚合记录；消息重复写入和重复删除均允许。
- 消费者明确按 UTF-8 解码，避免 Windows 默认编码使中文变成乱码。
- 消费失败抛出异常并重试；每个队列只有一个活动消费者，按消息顺序应用更新。
- 业务事务提交后立即清理区域首页、热门及分类缓存。事务感知缓存不能在提交回调中再次延迟删除。
- 索引字段使用下划线命名；名称采用 IK 分词；城市编码保留字符串；结果按项目排序、编号排序。
- 部署脚本记录初始 binlog 位点，准备索引并补齐存量。正常业务更新必须经过 Canal，验收不会直接写 ES 代替同步。

## 接口
| 用途 | 接口 |
|---|---|
| 搜索列表 | GET /foundations/customer/serve/search |
| 分页搜索 | GET /foundations/customer/serve/search/page |
| 服务内部详情 | GET /foundations/inner/serve/{id} |
| 地址内部详情 | GET /customer/inner/address-book/{id} |
| 数字订单下单 | POST /orders-manager/consumer/orders/place |

搜索参数为 cityCode（必填）、keyword、serveTypeId；分页接口另接收 pageNo、pageSize，单页最多 100 条，查询窗口最多 10000 条。

## 下单与事务
OrdersCreateServiceImpl 校验用户身份、地址归属、服务上架状态、数量和预约时间，按数据库售价计算金额。通过 Spring 代理进入事务方法，保存订单、提交记录和状态快照；用券时调用营销服务并由 Seata 协调事务。

## 验收
当前报告为 .runtime/course-eight-live-results.json，67 项综合检查全部通过，包括真实 Canal 新增、改价、删除、中文搜索、数据库投影回滚、地址权限、数字订单和超时取消。入口为 tests/course_eight_live.py。详细范围见 [前八章验收](COURSE-FIRST-EIGHT.md)。
