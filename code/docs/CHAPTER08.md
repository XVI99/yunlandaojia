# 第八章：抢券
当前使用课程 jzo2o-market、Lua、10 个 Redis Hash 同步队列、SyncManager 共享组件以及 XXL-JOB。

## 调用流程
```text
XXL 预热 → ACTIVITY:LIST、库存和活动元数据
→ 用户查询活动
→ POST /market/consumer/coupon/seize
→ Lua 校验活动时间、用户限领和库存
→ 原子扣 Redis 库存，登记已领用户和待同步记录
→ XXL seizeCouponSyncJob
→ SyncManager.start → HashSyncThread
→ SeizeCouponSyncProcessHandler.singleProcess
→ 查询 CommonUserApi 用户资料
→ 数据库事务：唯一凭据、优惠券、有效期、库存扣减
→ 提交成功后删除待同步字段，保留已领取标记
```

## Redis 布局
分片号为活动编号取模 10；同一次 Lua 的键使用相同 Hash tag。
| Key | 类型 | 用途 |
|---|---|---|
| ACTIVITY:LIST | String | 活动列表快照 |
| COUPON:ACTIVE | Set | 已准备活动索引 |
| COUPON:RESOURCE:STOCK:{分片号} | Hash | 活动编号 → 库存 |
| COUPON:SEIZE:LIST:活动编号_{分片号} | Hash | 用户编号 → 已受理标记 |
| QUEUE:COUPON:SEIZE:SYNC:{分片号} | Hash | 活动编号:用户编号 → 活动编号 |
| COUPON:ACTIVITY:活动编号:{分片号} | Hash | 时间及撤销元数据 |

同步字段采用“活动编号:用户编号”，修正单独使用用户编号时，同一用户领取同分片的两个活动会相互覆盖的问题。保留课程的 10 个队列与 Hash 结构。

## 线程与事务
- syncThreadPool：核心 1、最大 10、SynchronousQueue、空闲 120 秒、DiscardPolicy。
- 以队列为任务单位，用 Redisson 锁协调多个线程和实例；仅持锁线程解锁。
- HSCAN 每批实际最多读取 100 条；每轮最多 100 批；整批失败时结束本轮，留待后续调度重试。
- 不再运行本地每秒扫描的替代任务，生产调度入口是 XXL-JOB。
- 逐条事务锁活动库存行、检查重复领取、插入凭据和券，再条件扣减库存；失败回滚，待同步项保留。
- MySQL 提交而 Redis 删除失败时会重复执行；已有券和唯一领取凭据阻止重复扣库存。
- 用户资料通过课程 CommonUserApi 获取，不使用跨库用户资料视图。有效期按实际落库时间计算，未配置时 7 天。

## 实际验收
tests/chapter08_live.py 本轮 43 项检查全部通过：110 次请求、100 个工作线程、剩余 99 张券恰好受理 99 次、最终 100 条领取记录且库存零；重复领取和同分片不同活动均验证；数据库故障回滚后由实际 XXL 重试成功；重复同步不再次扣库存。
报告为 .runtime/chapter08-live-results.json，独立测试数据已清理。

教程种子数据中的历史重复记录未被删除。新增 coupon_claim_receipt 约束新领取。当前实际测试使用 Redis 单实例，没有进行 Redis Cluster 集群部署验收。运行与迁移方法见 [前八章验收](COURSE-FIRST-EIGHT.md)。
