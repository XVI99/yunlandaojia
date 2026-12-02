# 云岚到家本地开发

第八章抢券已接入营销服务，包含 Redis 预热、Lua 原子领取、线程池落库和失败重试；功能、运行与验收见 [第八章实现说明](docs/CHAPTER08.md)。

第九章已接入我的优惠券分页、订单查询可用券、下单立即核销及取消退券。订单与营销通过 Feign 调用，使用 Seata AT 协调两端事务；实际页面下单、退券及故障回滚已验证，见 [第九章实现与验收](docs/CHAPTER09.md)。

订单工程已接管 `/orders-manager/**`：请求经网关进入 `OrdersManagerApplication:11504`，由 `ConsumerOrdersController → OrdersCreateServiceImpl` 执行下单。订单、查询、支付适配及取消接口在订单服务内执行；消息任务和诊断接口仍由履约进程运行，共用 `jzo2o-orders-core` 与现有 UUID 订单数据。启动与验证见 [订单工程接入说明](docs/ORDERS-MANAGER.md)。

支付工程已直接使用资料中的 `jzo2o-trade.zip`，自编模拟支付已删除；服务端口为 `11505`。源码来源、订单工程导入状态和当前验证边界见 [源码导入核对](docs/COURSE-SOURCE-IMPORT.md)。支付宝沙箱密钥已接入，当前预下单和查单仍返回沙箱系统异常，尚未完成支付联调；配置、重试方式与验证边界见 [支付宝沙箱说明](docs/ALIPAY-SANDBOX.md)。

第七章营销主页面已接入 `jzo2o-market`，入口为 `http://127.0.0.1:3000/#/coupon/couponList`。用户领取及订单用券共用营销数据，已有 UUID 优惠券保持兼容。当前课程券在下单时核销、取消时退回；真实资金付款与退款仍需渠道联调。首次准备和当前服务边界见 [营销接入与验收](jzo2o-code/jzo2o-market/IMPORT.md)。

新增的履约可靠性、AI 诊断及 LoRA 实验入口见 [运行手册](docs/RUNBOOK.md)、[实测记录](docs/VERIFICATION.md)。目前为核心实验版本，完整课程和扩展方案的未完成项在手册中单独列出。

2026-11-06 诊断超时、审批审计、辅助证据分析、有界补查、模型对照评估、订单批量查询、Compose 与 Testcontainers 补充见 [诊断工程化说明](docs/AGENT-ENGINEERING.md)。容器配置已准备，容器部署与新增功能联调尚待执行。

在 IntelliJ IDEA 中打开本目录，使用根目录的 `pom.xml` 加载全部后端 Maven 模块。

## 目录

- `jzo2o-code/`：API、认证与客户服务（jzo2o-customer）、基础服务、网关、公共服务。
- `jzo2o-framework/`：父 POM 和 14 个框架模块。
- `jzo2o-front/`：现有四个前端项目。
- `pom.xml`：统一聚合入口，不改变各业务模块的父项目。
- `.mvn/settings.xml`：项目专用 Maven 设置。
- `F:\_JavaProject\yunlandaojia\repository-jzo2o`：课程提供的 Maven 本地仓库。

## JDK 与 Maven

项目 SDK、语言级别、Maven 导入器和 Maven Runner 均使用已注册的 SDK `11`。

JDK 路径：`F:\_JavaProject\ruoyi\jdkDownload\jdk-11.0.27_windows-x64_bin\jdk-11.0.27`。

Maven 路径：`E:\MavenApplication\apache-maven-3.9.4`。

终端推荐使用下面的入口，它为本次命令设置 JDK 11，并读取项目的 Maven 配置，不修改系统 Java 环境变量。

```powershell
Set-Location 'F:\_JavaProject\yunlandaojia\code'
.\mvn-jdk11.cmd -version
```

## 安装框架和 API（跳过测试编译及执行）

按顺序执行，第一条成功后再执行第二条：

```powershell
.\mvn-jdk11.cmd -f .\jzo2o-framework\jzo2o-parent\pom.xml '-Dmaven.test.skip=true' install
.\mvn-jdk11.cmd -f .\jzo2o-code\jzo2o-api\pom.xml '-Dmaven.test.skip=true' install
```

父项目命令会递归安装 14 个框架模块，包括 API 所依赖的 `jzo2o-common`。

如需编译全部后端模块：

```powershell
.\mvn-jdk11.cmd '-Dmaven.test.skip=true' package
```

运行服务前仍需按课程配置虚拟机内的数据库、Nacos 等基础服务。虚拟机固定连接地址为 `192.168.101.68`。

## 在 IDEA 中启动履约服务

选择 `FulfillmentApplication` 运行消息任务与诊断接口，选择 `OrdersManagerApplication` 运行订单接口。这两个入口通过 Spring 配置导入读取 `.runtime/fulfillment-idea.properties`，无需复制访问密钥。不要新建带 `-local (1)` 后缀的重复启动项。终端分别运行 `ops/start-fulfillment.ps1` 和 `ops/start-orders.ps1`；`ops/start-project.ps1` 已包含订单服务。

直接运行原来的 `FulfillmentApplication` 启动项时，需要自行提供这些环境变量，否则会出现 `Could not resolve placeholder 'FULFILLMENT_DB_USER'`。本地配置文件不存在时，应按 `docs/RUNBOOK.md` 配置环境；不要填写虚构的账号或密码。

终端也可使用已有入口（与 IDEA 启动二选一，避免占用相同端口）：

```powershell
.\ops\start-fulfillment.ps1
```
