# 支付宝沙箱配置与验证

本地继续使用资料支付工程的 `NativePayServiceImpl`、支付宝 Handler 和 `trading` 表。沙箱配置与生产示例商户分开保存。

## 本地准备

将应用私钥与支付宝公钥分别放在 `code/.runtime/alipay-sandbox-private-key.txt` 和 `code/.runtime/alipay-sandbox-public-key.txt`。`.runtime` 已排除提交；不要把密钥复制进源码或测试报告。

从 `code` 目录执行，使用自己的沙箱应用编号和绑定商家 PID：

```powershell
python ops/prepare-alipay-sandbox.py --app-id <沙箱APPID> --seller-id <沙箱商家PID>
```

脚本解析 RSA 密钥，转换为 SDK 需要的 PKCS8 和公钥格式，创建独立的 `pay_channel` 配置，保留已有商户和交易。仅重复更新本脚本管理的沙箱配置；遇到编号冲突会停止。

脚本同步 `.runtime/runtime.json`、`trade-local.properties` 和订单应用的 IDEA 私有配置。启用沙箱调用，限制通道为支付宝及 `openapi-sandbox.dl.alipaydev.com`。当前无公网通知地址，`notify_url` 留空，公开通知接口保持关闭。

## 启动和复验

```powershell
./ops/stop-services.ps1 -Service trade
./ops/start-trade.ps1
./ops/stop-services.ps1 -Service jzo2o-orders-manager
./ops/start-orders.ps1
./ops/stop-services.ps1 -Service fulfillment
./ops/start-fulfillment.ps1
python ops/verify-alipay-sandbox.py
```

首次修改源码后需先完成支付模块构建。Windows 启动脚本与 IDEA 均指定 `-Dfile.encoding=UTF-8`；否则当前 Tea 依赖可能按 Windows 默认字符集解码响应，引发中文乱码和验签失败。

复验脚本调用本地支付服务创建 **0.01 元沙箱二维码**，重复创建检查同一笔交易，再查单并核对数据库。脚本保留专用业务编号，重复运行时复用；不会扫码、付款、退款、关单或直接修改付款状态。

结果保存在 `.runtime/alipay-sandbox-check.json`。成功生成二维码时，图片保存到 `.runtime/alipay-sandbox-qr.png`。交易不存在或等待买家付款均保持未支付；网关系统异常会报告失败，不转换为待付款查询成功。

## 当前验证边界

- 支付模块 13 项单元测试通过，包括重复创建的既有检查、沙箱通道限制、关闭通知，以及未支付、系统异常、订单号和金额不一致的查单处理。
- 本地密钥格式检查通过；独立请求的支付宝响应签名验证通过。
- 2026-11-08，实际沙箱下单和查单返回 `20000 / aop.ACQ.SYSTEM_ERROR`。指定 UTF-8 后，项目 SDK 能正确读出该错误。当前尚未生成二维码，不能声称沙箱下单、业务订单支付或付款确认已联调通过。
- 已从网关创建临时订单并请求支付宝支付，6 项失败处理检查通过：错误向调用方返回，订单和支付意图保持待付款，没有付款流水或履约事件，查询业务结果仍为未支付。临时订单、地址及用户均已清理；记录在 `.runtime/alipay-sandbox-order-boundary.json`。
- 本次没有执行买家付款、退款和公网通知测试。后续应先让沙箱预下单及查单通过，再由用户使用沙箱买家客户端扫码，验证订单服务确认支付结果。

SDK 的公钥配置与二维码接口用法参见[支付宝官方 Easy SDK Java 说明](https://github.com/alipay/alipay-easysdk/tree/master/java)。
