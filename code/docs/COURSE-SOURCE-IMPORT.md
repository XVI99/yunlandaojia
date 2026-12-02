# 资料源码导入核对

本次直接读取并导入用户提供的三个压缩包，核对记录在 `.runtime/course-source-import.json`。

| 压缩包 | 核对前的实际情况 | 当前情况 |
| --- | --- | --- |
| `jzo2o-customer.zip` | 已导入；155 个基线文件中 153 个一致，2 个地址簿文件有修改，另有 2 个新增控制器 | 保留现有认证与地址簿实现，无缺失基线文件 |
| `jzo2o-trade.zip` | 同名目录曾是自编支付实现，并非该压缩包工程 | 删除该实现和编译产物，导入压缩包全部 68 个文件，在其基础上适配本地配置和调用接口 |
| `jzo2o-orders.zip` | 未导入 | 导入全部 124 个文件，并继续补齐下单接口与实现、接通网关；另抽取 `jzo2o-orders-core` 复用现有订单事务和履约能力 |

解压前的工作副本保存在 `code` 上级目录的 `backups/course-source-import-20261108-165122`。订单接入前另备份至 `backups/orders-ownership-20261108-171427`，均不参与 Maven 构建或服务启动。

## 当前请求实际经过哪些模块

- 登录、地址簿：`jzo2o-customer`。
- 服务信息、缓存和检索基础数据：`jzo2o-foundations`。
- 活动创建、活动列表和抢券：`jzo2o-market`。
- 数字订单下单、列表、详情、支付适配、取消：`jzo2o-orders-manager:11504`。
- 原有 Outbox 与 AI 诊断扩展仍在履约工程；当前课程数字订单没有迁移到该扩展，不应把它的验证结果作为新订单已接入 AI 的证明。
- 支付、交易查询、关闭交易和退款：订单服务和履约任务调用导入后的 `jzo2o-trade`，服务端口 `11505`，上下文路径 `/trade`。
- 网关 `/orders-manager/**` 已进入订单工程；客户端 `/trade/**` 交易查询适配也进入订单工程。

`jzo2o-orders.zip` 中的下单类原本为空，现在已在资料工程的 `OrdersCreateServiceImpl` 中实现已认证下单流程，`ConsumerOrdersController` 已接入下单、查询、支付和取消接口。当前入口使用课程 Long 编号、订单实体、状态机、三库九表；用券经 Feign 调用营销工程。订单入口已移除 UUID 适配和影子订单表。结构与验收脚本见 [订单工程接入说明](ORDERS-MANAGER.md) 和 [前八章验收](COURSE-FIRST-EIGHT.md)。

## 支付替换的适配

保留压缩包中的 `NativePayServiceImpl`、`BasicPayServiceImpl`、微信和支付宝 Handler、通知处理及 `trading`、`refund_record`、`pay_channel` 模型。已删除自编 `TradeService`、`TradeController`、`TradeSecurity`、`WechatGateway` 及其模拟支付入口，前端同步移除模拟确认分支。

必要改动：

1. 增加 `bootstrap-local.yml`，沿用现有 MySQL、Redis 和 RabbitMQ。准备脚本不覆盖商户和交易数据。
2. 将支付和退款接口中强行设置 `0.01` 元的教学代码移除，按服务端订单金额传递和校验。
3. 当前数字订单直接使用订单编号作为 `productOrderNo`，不经过旧 UUID 映射。
4. 增加按业务编号查询交易和关闭交易的内部接口，继续使用同一套交易服务。
5. 对内部接口验证专用凭证；前端不能通过模拟接口设置已支付。
6. 获取支付锁后再次查询已有交易，并只在当前线程持锁时解锁。

历史模拟交易保留历史标记，不转成真实付款，也不返回虚构的真实退款成功。

## 启动

从 `code` 目录执行：

```powershell
python ops/prepare-trade.py
./mvn-jdk11.cmd -o -s .mvn/settings.xml -pl jzo2o-code/jzo2o-trade -am package -B -ntp
./ops/start-trade.ps1
```

IDEA 中重新加载根 `pom.xml`，支付服务使用 `TradeApplication` 配置。接口页面为 `http://127.0.0.1:11505/trade/doc.html`。

本地配置默认尚未启用商户通道。需要在 `pay_channel` 中配置自己的有效商户资料，设置相应的 `TRADE_ENTERPRISE_ID`，再显式设置 `TRADE_PAYMENTS_ENABLED=true`。资料库中的示例商户配置不作为已完成真实支付联调的凭证。

## 验证的含义

本次分别检查源码来源、Maven 编译、调用适配单元测试及服务启动。真实微信或支付宝扫码扣款、第三方通知和真实退款需要商户环境验收，不能由历史模拟测试替代。

`tests/chapter05_live.py`、`chapter06_live.py`、`chapter07_integrated_live.py` 是之前的模拟环境验收脚本，带有模式保护，已不适用于当前支付服务。其旧报告不代表这次替换后的支付链路已通过真实商户验收。

本次实际结果：

- 支付模块 7 项单元测试通过；履约模块 30 项单元测试通过，其中新增的 6 项检查调用适配。
- 订单主代码和随包提供的 9 个测试源文件编译通过；后续补齐下单时增加的 6 项单元测试已通过。依赖外部固定环境的随包测试不作为本次自动验收。
- `TradeApplication` 和 `FulfillmentApplication` 已启动，9 项运行检查通过，包括旧模拟接口返回 404、旧端口关闭、内部凭证校验、编号映射表初始化和交易表记录数不变。
- 用户端 H5 构建通过，保留已有 Sass 和组件拆包警告。
- 支付压缩包 68 个基线文件全部存在，其中 62 个字节一致、6 个作了必要适配。订单压缩包导入时 124 个文件全部一致；补齐业务后的差异由 `ops/audit-orders-source.py` 核对，记录在 `.runtime/orders-source-audit.json`，不再宣称修改后仍全部字节一致。

运行检查脚本为 `tests/course_source_live.py`，结果在 `.runtime/course-source-live-results.json`；完整源码比较在 `.runtime/course-source-import.json`。

后续订单接入以 [订单工程接入说明](ORDERS-MANAGER.md) 为准：36 项单元测试、33 项关闭履约服务的独立检查、36 项联动检查通过，并通过用户端真实页面验证详情与取消。源码重新比较确认 124 个基线文件无缺失，115 个一致、9 个适配；测试数据已清理。
