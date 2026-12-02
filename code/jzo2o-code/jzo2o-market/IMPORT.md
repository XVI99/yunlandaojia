# 课程营销工程导入记录

源压缩包：

`F:/BaiduNetdiskDownload/9.阶段九 互联网分布式项目（云岚到家）/06-云岚到家课程资料/云岚到家/代码/jzo2o-market.zip`

SHA256：`32F22036CFC242EE78FA210AA9393C7E83E1E36CB0363E2D024C0627831F7DFB`

正式目录：`code/jzo2o-code/jzo2o-market`。压缩包的 51 个文件作为导入基线，保留原有实体、DTO、Mapper、工具类和依赖体系，再补齐第七章代码。根 `code/pom.xml` 已添加此模块。

## 第七章已实现范围

| 入口 | 作用 |
| --- | --- |
| POST /market/operation/activity/save | 新增、编辑未开始的活动，校验业务规则并初始化库存 |
| GET /market/operation/activity/page | 条件分页、排序，批量统计领取和核销数量 |
| GET /market/operation/activity/{id} | 活动详情和统计 |
| GET /market/operation/coupon/page | 指定活动的领取记录分页 |
| POST /market/operation/activity/revoke/{id} | 事务内撤销活动和作废未使用券，保留已使用券 |
| XXL-JOB: updateActivityStatus | 待生效活动开始、到期活动失效；作废活动不重新激活 |
| XXL-JOB: processExpireCoupon | 未使用且到期的券变为已过期 |

补充修正：必填参数的 `@Null` 改为正确校验；编辑不能重置进行中活动；数据库行锁协调编辑与撤销；分页排序使用白名单；空分页仍返回真实总数；认证验证运营令牌及其有效期，并忽略伪造身份头。

课程数据库的折扣率以百分比保存：80 表示八折。接口按讲义接收并返回 8，服务负责换算，保持 `CouponUtils` 的计价单位一致。

## 本地运行

在 `code` 目录执行：

```powershell
python ops/prepare-market.py
python ops/prepare-market-integration.py
python ops/prepare-chapter08.py
.\mvn-jdk11.cmd -s .mvn/settings.xml -f jzo2o-code/jzo2o-market/pom.xml package -B -ntp
.\ops/start-market.ps1
# 服务正常启动后启用本地营销执行器的四个任务
python ops/prepare-market.py --enable-jobs
```

使用已经配置了 ops 依赖的 Python；私有配置生成到 `.runtime/market-local.properties`，不提交、不发到浏览器。数据库为现有 `jzo2o-market`，不清空课程记录；新增领取凭据表及用户资料只读视图，专用账号按准备脚本获得相应表和列的权限。

IDEA 对根 Maven 工程执行重新加载后，可使用共享运行配置 `MarketApplication`。脚本和 IDEA 二选一启动，避免端口冲突。

- HTTP：`127.0.0.1:11510`，context path：`/market`。
- 接口文档：`http://127.0.0.1:11510/market/doc.html`。
- XXL-JOB 执行器：`jzo2o-market-local`，端口 `11511`。
- 停止：`.\ops/stop-services.ps1 -Service jzo2o-market`。执行器停止后，按需在 XXL-JOB 控制台暂停其四个任务。

本地 profile 不加载 Nacos 共享配置；dev/test/prod 的课程配置保留。营销工程已启用单元测试，当前 10 项通过。独立真实验收脚本为 `tests/chapter07_market_live.py`，包含 42 项检查，结果在 `.runtime/chapter07-market-live-results.json`，并自动清理独立样本。

## 主页面与订单用券接入

运营前端 `http://127.0.0.1:3000/#/coupon/couponList` 经网关访问 `MarketApplication:11510`，新增、编辑、查询、领取记录及撤销直接使用 `jzo2o-market` 数据库。

活动列表、领取和我的优惠券由营销服务承接。`OrdersManagerApplication:11504` 处理订单请求，通过 `CouponApi` Feign 接口获取可用券、下单立即核销、取消订单退券。`FulfillmentApplication:11520` 运行消息与超时任务，超时取消也进入同一退券链路。消费者领取得到的 `coupon.id` 才是用券编号；`activity.id` 用于领取活动。Long 编号以字符串传给前端。

| 数据 | 存储及用途 |
| --- | --- |
| `activity` | 活动规则及真实发放库存 |
| `coupon` | 已领取券及规则快照；下单时变为已使用 |
| `coupon_claim_receipt` | 异步落库的活动与用户唯一领取凭据 |
| `coupon_reservation` | 订单使用凭据，保存 USED/RELEASED 与订单金额；保留历史 RESERVED 兼容 |
| `coupon_write_off` | 创建订单时生成的核销记录，订单号支持 UUID |
| `coupon_use_back` | 取消订单时的退券记录 |
| `undo_log` | Seata AT 分支撤销日志 |

当前两个业务库在同一 MySQL 实例。新增课程券写入通过两个 Java 服务、独立连接及 Seata AT 分支协调，不再由订单连接直接写营销视图。旧视图仍供兼容读取及切换前订单使用；用户资料只读视图也保留，仍存在数据库耦合。没有把本次验收描述成已经在独立 MySQL 主机部署。

已有 UUID 优惠券的兼容代码和数据保留；新活动管理及用户页面统一使用课程营销库。当前行为：

- 领取返回 `ACCEPTED` 表示 Redis 已受理，数据库券由线程池稍后生成。
- 同一活动每人限领一次；限量和不限量活动均支持。
- 用户服务端身份、有效期和门槛必须通过校验；折扣按分计算。
- 创建订单时核销；营销核销或订单保存任一失败，Seata 协调整体回滚。
- 取消订单时先退券再修改订单状态，失败回滚；重复取消不重复生成退券记录。
- 退回时重新判断过期和撤销，分别恢复未使用、已过期或已作废。
- 已受理订单保留优惠快照，后续撤销活动不改变订单金额。
- 领取落库失败五次进入 Redis 失败集合，内部管理接口支持查询和重试。
- 营销库 DATETIME 按北京时间解释，订单库保留 UTC 配置。
- 使用资料中的交易服务；当前支付宝沙箱异常尚未完成支付闭环，不伪造付款成功。

新增准备步骤 `python ops/prepare-chapter09.py` 在第七、八章准备之后执行，配置内部凭证、Seata 日志与元数据。构建、服务启动和逐函数调用顺序见 [第九章实现与验收](../../docs/CHAPTER09.md)；抢券实现见 [第八章](../../docs/CHAPTER08.md)。IDEA 与脚本二选一启动，不能只启动一个进程就覆盖所有页面链路。

## 当前验收与历史材料

2026-11-08 最新真实验收：

- `tests/chapter08_live.py`：42 项通过，覆盖预热、限领、并发、异步事务及补偿。
- `tests/chapter09_live.py`：42 项通过，覆盖我的券、可用券、立即核销、退券、并发、全局回滚及超时自动退券。
- `tests/orders_manager_live.py`：36 项通过，覆盖订单服务归属、下单、取消、消息履约及诊断衔接。
- 营销单元测试 10 项、订单共享核心 30 项、订单入口 6 项通过；消费者 H5 生产构建通过。
- 浏览器真实下单总额 1000 元、优惠 20 元、待付款 980 元，创建时券变已使用；随后页面取消，券退回未使用。没有点击支付或创建商户交易。

结果见 `.runtime/chapter08-live-results.json`、`.runtime/chapter09-live-results.json`、`.runtime/orders-manager-live-results.json`、`.runtime/chapter09-browser-results.json`。测试样本按唯一编号和标签清理；检查之间存在重叠，不累加成互不重复的覆盖数。

`chapter07_integrated_live.py`、早期第五/六章的模拟支付报告及 `market-*.png` 是交易服务切换前的历史证据，不能作为当前真实付款、资金退款或最新核销时机的验收。最新页面截图为 `output/playwright/chapter09-*.png`。
