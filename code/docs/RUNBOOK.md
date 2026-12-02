# 分布式家政履约与 AI 故障诊断平台：运行手册

本地实验版复用原云岚到家的服务目录、区域价格、地址和服务方资料，新增履约、可靠消息和 AI 诊断模块。新增业务写入独立数据库、RabbitMQ 虚拟主机和 Redis 实例，原课程资料采用受限只读账号。支付、退款为 SIMULATOR，不发生真实扣款。

## 运行入口

| 入口 | 地址 | 用途 |
| --- | --- | --- |
| 运营端 | http://127.0.0.1:3000/ | 订单、统计、AI 诊断菜单 |
| 机构端 | http://127.0.0.1:6001/ | 接单、员工分配、履约 |
| 用户 H5 | http://127.0.0.1:5175/ | 预约、模拟支付、订单 |
| 服务人员 H5 | http://127.0.0.1:5176/ | 抢单、服务和历史订单 |
| 诊断工作台 | http://127.0.0.1:11521/ | 证据、审批与恢复复核 |
| 诊断 API | http://127.0.0.1:11521/docs | FastAPI 文档 |
| 履约健康检查 | http://127.0.0.1:11520/actuator/health | 应返回 UP |
| 本地模型 | http://127.0.0.1:11524/health | WSL vLLM，FP16 + LoRA |
| 网关 | http://127.0.0.1:11500 | 原课程鉴权与业务路由 |
| 基础服务 | http://127.0.0.1:11509/foundations/doc.html | 服务目录及区域管理 |
| 客户服务 | http://127.0.0.1:11502/customer/doc.html | 用户与服务方管理 |
| Grafana | http://192.168.101.68:3001/d/yunlan-reliability | 8 个实际指标面板 |
| Jaeger | http://192.168.101.68:16686/ | Java、Agent、MCP、模型调用链 |

## 启动和停止

在 F:\_JavaProject\yunlandaojia\code 执行。先启动 VMware 中的课程虚拟机和 Docker。虚拟机当前 IP 为 192.168.101.68；地址变化需更新私有运行配置和原课程 Nacos 配置。

~~~powershell
# 当前进程设置 YUNLAN_VM_PASSWORD 后，可启动 SSH 监控转发
.\ops\start-project.ps1 -WithCourseServices -WithClients -WithObservability
.\.venv-ops\Scripts\python.exe ops\check-project.py
# 将操作员密钥复制到剪贴板并打开工作台
.\ops\open-console.ps1
# 只停止本项目脚本登记的进程，不关闭虚拟机和中间件
.\ops\stop-services.ps1 -Service all
~~~

故障注入默认关闭，实验时显式开启：

~~~powershell
.\ops\stop-services.ps1 -Service fulfillment
.\ops\start-fulfillment.ps1 -EnableFaultInjection
.\.venv-ops\Scripts\python.exe ops\create-demo.py
~~~

订单编号在 .runtime/demo.json。脚本创建专用实验订单并清除注入开关；工作台输入编号、选择规则基线或模型，检查证据后批准恢复。恢复以业务状态复查为准；已恢复的订单不再表示故障，重复演示请重新创建。

四端采用原课程 JWT 的签名、有效期和角色校验。微信/短信服务未配置，可用隔离的本地验收身份：

~~~powershell
.\.venv-ops\Scripts\python.exe ops\create-client-session.py consumer
# worker、agency、operation 同理，令牌文件在 .runtime，1 小时失效
~~~

通过开发者工具将令牌文件内容写入对应站点的 localStorage，用户与服务人员使用 token，运营与机构使用 xzb，再进入业务页面。未新增公开的免密登录接口。测试用户 9911001、服务人员 9922001、机构 9923000；测试地址、员工由业务验收脚本建立。原客户端部分导航要求浏览器城市选择状态。

私有配置在已忽略的 .runtime/runtime.json，含服务密钥和 Grafana 密码；Grafana 账号 admin。密钥和浏览器会话不应进入公开交付文件。

## 已实现的业务

订单取消与退款的启动、角色限制、退款状态、XXL-JOB 配置及本轮验收详见 `CHAPTER06.md`。本轮使用 `python ops/prepare-order-jobs.py --enable` 配置本应用执行器：退款每 5 秒扫描、支付超时每 30 秒扫描，执行器端口 11526。修改主机地址后应重新配置并重启履约服务。`app.jobs.scheduler=xxl` 与本地同类扫描互斥；不要再手工额外开启相同定时器。

1. 预约：数据库区域价格快照、数量和未来预约时间校验、地址所有权、持久化请求幂等。
2. 支付：待支付订单、金额校验、锁定与幂等模拟回调，支付和 Outbox 同事务；15 分钟未付关闭、取消、优惠券占用/释放、退款重试与人工补偿。
3. 履约：城市、技能、距离和容量筛选，竞争接单唯一胜出，机构分配所属员工后开始服务；完成和取消审计、角色独立隐藏。历史查询衔接未归档终态订单与 TiDB，员工可查看所属履约。
4. 消息：Outbox 租约、Publisher Confirms、路由返回检查、退避重试；发送失败最多 5 次保留异常。消费去重、履约和状态推进同事务；有限重试后死信，支持受控重放。
5. 抢券：Redis Lua 原子限领、扣库存和登记待同步条目；202 仅表示受理，数据库领取凭据表示持久化完成。Redisson 活动级互斥、JUC 有界池，失败 5 次保留异常，人工可重试；Sentinel 的 429 与售罄、重复领取分开处理。
6. 数据：独立 Redis 6380，AOF always；ShardingSphere-JDBC 按用户取模路由同一 MySQL 实例的三张订单表。TiDB 归档逐字段读回及摘要校验后删热数据，保留请求幂等映射。
7. 检索：基础服务在业务事务内写入搜索同步记录，Canal 订阅 ROW binlog，经 RabbitMQ 更新 yunlan_services_v2；IK 中文分词、城市分类筛选、版本约束、删除标记及存量重放。当前依赖同一 MySQL 实例内两个 schema 的本地事务。索引更新后删除相关服务缓存，下单价格仍查数据库，详见 [CHAPTER04.md](CHAPTER04.md)。
8. 统计：日期筛选、订单趋势/金额/状态、XLSX 导出，交易金额明确标记为模拟。

## AI 与可观测性

LangGraph 经 MCP stdio 收集订单、Outbox、消费及履约证据，补充队列、Jaeger 与脱敏日志，完成分类、人工审批、受控恢复和复核。SQLite Checkpoint 支持进程重启续跑。证据源失败保留错误，不把缺失数据当作确定故障。

保留模型原始输出，使用业务前置条件核对分类；证据不足、分类冲突或不支持的故障转人工。报告使用已验证事实模板，不将报告正确性归因于模型生成解释。规则与模型分别标记，业务不依赖模型可用性。

OTel 连接 Java、Agent、MCP 和模型，Outbox 传播 trace context。Prometheus 通过 SSH 反向转发抓取履约、诊断和 vLLM 三路指标。Grafana 提供 8 个面板，ES 收集脱敏运行日志。Jaeger 为最多保留 500 条 trace 的内存存储，重启不保留历史。最近模型调用链检查前应先执行一次模型诊断；无近期请求或历史被淘汰时，链路检查失败不等于服务健康检查失败。模型启动会检查并校准超过 5 秒的 WSL 时差，避免 trace 时间在宿主机查询范围之外。

## 构建与测试

运营端手动失效缓存：`PUT /foundations/operation/region/refreshRegionRelateCaches/{id}`。校验运营身份及区域存在后清理共享的已开通区域列表及该区域首页分类、热门服务、服务类型缓存；下一次读取按现有读取逻辑重建。不会清空其他区域、不会重建 ES。2026-10-29 已补齐并部署，缓存代理/HTTP 测试见 `RegionCacheRefreshTest`，真实网关及 Redis 测试为 `tests/region_cache_refresh.py`；结果在 `.runtime/region-cache-results.json`。课程服务通过私有 `COURSE_REDIS_*` 配置明确连接虚拟机 Redis，避免误连宿主机默认实例。

Windows 会锁定运行中的 JAR，重新打包前先停止对应进程。

~~~powershell
.\ops\stop-services.ps1 -Service fulfillment
.\mvn-jdk11.cmd -pl jzo2o-code/jzo2o-fulfillment -am package -DskipTests
.\ops\start-fulfillment.ps1 -EnableFaultInjection
.\.venv-ai\Scripts\python.exe -m pytest tests\test_workflow.py tests\test_grounding.py -q
.\.venv-ops\Scripts\python.exe tests\integration.py
.\.venv-ops\Scripts\python.exe tests\business_flow.py
.\.venv-ops\Scripts\python.exe tests\business_edges.py
.\.venv-ops\Scripts\python.exe tests\region_cache_refresh.py
& 'C:/Program Files/nodejs/node.exe' --experimental-vm-modules tests/client_contracts.cjs
.\.venv-ops\Scripts\python.exe tests\model_agent_live.py
# 下列脚本需要当前进程的 YUNLAN_VM_PASSWORD
.\.venv-ops\Scripts\python.exe tests\cdc_monitoring.py
.\.venv-ops\Scripts\python.exe tests\redis_restart.py
~~~

测试只新增隔离实验库的数据；模拟支付退款，建立本地地址和机构员工。Redis 重启实验只重启新建的 yunlan-redis。Checkpoint 复现：

~~~powershell
.\.venv-ops\Scripts\python.exe tests\checkpoint_resume.py before
.\ops\stop-services.ps1 -Service agent
.\ops\start-agent.ps1
.\.venv-ops\Scripts\python.exe tests\checkpoint_resume.py after
~~~

四端源码在 jzo2o-front；运营、机构运行 npm run build，用户与服务人员运行 npm run build:h5。若本机 npm 包装脚本忽略目录，改用 Node 执行 C:/Program Files/nodejs/node_modules/npm/bin/npm-cli.js，并明确进入客户端目录。真实 API 模块通过网关的契约验证与浏览器主页面检查已执行，不等于所有课程页面均通过端到端验收。

## 模型实验

训练：Python 3.12、torch 2.5.1+cu118、Transformers 4.46.3、PEFT 0.14.0。推理：WSL Ubuntu-24.04、vLLM 0.8.5、torch 2.6；精确推理依赖在 model/requirements-vllm-lock.txt。

~~~powershell
.\ops\stop-vllm.ps1
.\ops\stop-services.ps1 -Service model
.\.venv-ai\Scripts\python.exe model\train_lora.py --epochs 12
.\ops\start-vllm.ps1
.\.venv-ops\Scripts\python.exe model\evaluate_http.py
~~~

48/12/20 条训练/验证/测试，按轨迹和服务隔离，规范化输入精确交集 0。仅回答计损失，LoRA r=4、alpha=8、q_proj/v_proj，batch=1、梯度累积=4、FP16、梯度检查点。四类已知模板不能代表未知故障泛化能力。

model/merge_adapter.py、model/quantize_awq.py 保留合并与量化实验。两组 AWQ 仅使用训练集校准，分别为 8 条/group128、16 条均衡/group32，均未通过当前结构化输出契约，默认保留 FP16 + LoRA；失败产物和评估仍保留。备用 Windows Transformers 服务端口 11523，切换前停止 Agent、vLLM 和旧模型，再使用 start-project.ps1 -UseTransformers。

## 部署边界

TiDB 为单节点 Unistore，订单为单实例内三表，列表查询有 2000 行读取上限。真实微信支付/退款、短信登录、外部地图及媒体存储未接入。派单已接入区域接单量、半径、分流/抢单超时、每轮间隔及策略；轮次持久化，扫描粒度为 5 秒，每次扫描最多 100 个 READY 订单，尚未进行大容量公平性验证。课程评价等页面未做全面重验。本机 4GB 显存，模型 max-model-len=768、max-num-seqs=1，未验证高并发推理。

区域配置逻辑测试：`mvn-jdk11.cmd -pl jzo2o-code/jzo2o-fulfillment -am -Dtest=RegionPolicyTest test`。缓存代理测试：`mvn-jdk11.cmd -pl jzo2o-code/jzo2o-foundations -am -Pregion-cache-check test`。区域策略实测脚本 `tests/region_policy_live.py` 需要 `YUNLAN_MYSQL_ROOT_PASSWORD`，会临时修改北京区域配置并在 finally 恢复，仅用于本地且不要与其他配置编辑并行；结果在 `.runtime/region-policy-results.json`。

环境入口为 ops/bootstrap.py、provision-tidb.py、provision-canal.py、provision-monitoring.py，通过进程环境提供管理口令，使用本地 Nacos 私有备份；已有环境无需重复初始化。实测口径与结果见 VERIFICATION.md。


## 第四章验收

`python tests/chapter04_live.py` 使用隔离数据验证网关、搜索同步、预约及故障回滚，结果保存在 `.runtime/chapter04-live-results.json`。脚本会在本地数据库临时创建只匹配本次数据的失败触发器，并在结束时清理。完整流程见 [CHAPTER04.md](CHAPTER04.md)。
