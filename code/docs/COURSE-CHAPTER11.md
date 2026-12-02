# 第十一章 服务端基础功能验收

2026-11-10，按第十一章图文及用户补充的实现材料核对。

## 实现范围

- 个人手机号验证码登录、机构注册及密码登录沿用课程客户服务。
- 个人和机构银行账户新增、修改、当前账户查询；运营端读取账户。
- 个人和机构认证提交、最新驳回原因、运营端分页筛选和通过/驳回。
- 状态表保留当前认证状态，审核表保留历次申请，允许驳回后重新提交。
- 申请和审核更新在数据库事务中完成；锁定服务提供者记录，防止并发重复申请、重复审核。
- 使用 IBankAccountService / BankAccountServiceImpl、IWorkerCertificationAuditService / WorkerCertificationAuditServiceImpl、IAgencyCertificationAuditService / AgencyCertificationAuditServiceImpl；驳回原因使用 RejectReasonResDTO。
- 审核接口使用 PUT /customer/operation/{worker|agency}-certification-audit/audit/{id}，审核参数在 query 中。
- 修复技能更新缺少当前用户条件、接单状态枚举比较错误；检查开启接单的认证、技能、坐标前提。
- 修复机构银行账户首次打开、数据回显及重复打开时直接修改父级表单的问题。
- 图片上传失败不再返回伪成功地址，个人及机构账户页面检查上传业务结果。

## 验证

- tests/chapter11_live.py：52 项真实网关、Feign、MySQL 操作检查通过，包含实际验证码登录及机构注册、账户保存和修改、驳回重提、历史记录、角色权限和并发控制。使用独立测试账号，正常结束自动清理。
- 客户服务及相关 Maven 模块打包通过。
- 机构前端 production build、个人前端 H5 build 通过。
- 浏览器：个人账户回显并修改保存；运营端搜索认证记录，点击通过并核对数据库；机构基础设置状态、账户回显和保存。
- 浏览器截图保存在 output/playwright/chapter11-*.png。截图的附件使用测试占位 URL，不代表 OSS 图片已经上传成功。

## OSS 实际联调

2026-11-10 已接入用户本地 `.runtime/oss-local.yml`，未将密钥写入源码或打印。启动脚本只向 publics 子进程传入 OSS 环境变量并在父进程恢复环境，环境覆盖不受 Nacos 旧配置优先级影响。

- 使用用户授权的北京私有 Bucket，未修改 ACL。
- 本机代理 DNS 无法正常连接 Bucket 外网域名，使用显式开启的 `regionalTransport`：由 OSS SDK 生成请求签名，通过 HTTPS 区域 Endpoint 发送，保留 Bucket Host。TLS 证书验证保持开启，不跟随重定向。
- 上传返回 15 分钟有效的本地预览签名链接；浏览器从 publics 获取图片，服务端鉴权签名后访问私有 OSS。
- 银行账户和实名认证图片在数据库保存 `oss://bucket/key` 稳定引用，适配原有 varchar(100)，不会持久化会过期的签名参数。
- 客户服务查询这些资料时通过内部 Feign 接口刷新预览链接。
- `tests/oss_upload_live.py` 已通过 9 项真实 OSS 检查，包含实际上传、字节核对、伪造与过期签名拒绝、过期链接恢复、资料回显、运营审核图片和匿名 OSS 拒绝访问。
- 验证只使用色块图片；因 RAM 仅授予上传、读取权限，测试图片保留在 Bucket 中，没有申请删除权限。

当前预览基址为本机 `http://127.0.0.1:11503/publics/storage/preview`，适用于本机 H5 和 PC 联调；手机真机、其他机器或正式部署时必须设置客户端能访问的 HTTPS 地址，并配置相应路由。

短信使用课程测试实现，没有完成真实短信运营商接入。个人端验证为浏览器 H5，没有验证原生 APP 打包。机构工作台收入、退款和订单统计中仍有课程静态展示内容。

## 启动

在项目 code 目录执行：

```powershell
.\ops\start-chapter11.ps1 -WithClients
```

前提：VMware 网络、虚拟机 Docker 及 MySQL、Redis、Nacos 等依赖正常运行。

- 个人服务端：http://127.0.0.1:5176
- 机构端：http://127.0.0.1:6001
- 运营端：http://127.0.0.1:3000

银行账户属于资料维护，不涉及真实银行卡校验、转账或结算。
