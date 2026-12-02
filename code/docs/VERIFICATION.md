# 实测验收记录

## 第六章订单取消：本轮追加验收

以下为本轮实际执行结果；后续各节保留原有测量时间与口径，不代表本轮重测了模型或全仓库。功能、数据表及真实支付边界见 `CHAPTER06.md`。

| 检查 | 结果 |
| --- | --- |
| 履约 / 支付模块构建及单元测试 | 24 + 8 项通过，0 失败、0 跳过 |
| 取消、退款、权限、超时、事务与调度集成检查 | 37/37 通过，隔离夹具清理完成 |
| 支付全流程回归 | 41/41 通过，隔离夹具清理完成 |
| 并发取消 | 20 个请求，只生成 1 条取消记录及 1 条退款记录 |
| 实际调度 | XXL-JOB 的退款与超时取消 Handler 均触发、执行成功 |
| 用户前端构建 | H5、微信小程序均通过 |
| 浏览器 | 实际取消未付款订单、取消已付款订单、观察退款处理中自动转完成；控制台 0 条错误 |

订单状态、退款记录与待处理任务均在真实服务中核对。支付通道为 SIMULATOR，未进行真实微信扣款、退款或手机退款通知验收。初次并行构建曾耗尽本机可提交内存；限制 Node 堆并串行构建后重新启动、重新验收，失败运行没有计为通过。报告为 `.runtime/chapter06-live-results.json`、`.runtime/chapter05-live-results.json`、`.runtime/chapter06-browser-results.json`，截图在 `output/playwright/chapter06-*.png`。

以下为既有验收记录，初始生成时间：2026-10-29T15:10:33+08:00。

## 构建与环境

- 根 Maven 聚合工程 22 个模块构建成功，日志：`build-delivery.log`；最新履约历史查询修改见 `build-history.log`。跳过原课程测试，不是 22 组测试通过。
- 工作流与证据约束逻辑测试 14 项通过，日志：`.runtime/unit-delivery.log`；Python 依赖一致性检查通过。
- 运营、机构、用户 H5 和服务人员 H5 构建通过，日志：`.runtime/*-build-delivery.log`；保留原依赖的样式弃用和大包警告。
- Java 11 / Spring Boot 2.7.10；VMware CentOS 7，8 核 / 8 GB；MySQL 8.0.26、RabbitMQ 3.9.17、Redis 6.2.7。
- 新增 Redis 独立端口 6380、AOF always；TiDB 7.5.5 为单节点 Unistore 实验配置。
- 原课程基础、客户及网关服务已成功启动，并在 Nacos 注册。

## 真实中间件集成验证

| 场景 | 验证结果 | 本次用时 |
| --- | --- | --- |
| 重复下单 | {"requests": 24, "unique_orders": 1, "conflicting_key_status": 409} | 1.187 秒 |
| 竞争接单并履约 | {"competing_providers": 20, "successful_accepts": 1, "final_status": "COMPLETED"} | 0.203 秒 |
| 重复消息消费 | {"redeliveries": 20, "fulfillment_records": 1, "final_status": "COMPLETED"} | 2.125 秒 |
| TiDB 归档 | {"read_back_verified": true, "booking_idempotency_preserved": true, "hot_row_archived": true} | 0.125 秒 |
| 分片路由 | {"physical_tables": 3, "verified_routes": [1, 2, 0], "databases": 1} | 0.485 秒 |
| 抢券 | {"requests": 500, "workers": 100, "stock": 100, "accepted": 100, "duplicate_receipts": 0, "remaining": 0, "throttled_requests": 169} | 2.609 秒 |
| 领券持久化失败 | {"automatic_attempts": 5, "failed_entry_retained": true, "operator_retry_persisted": true} | 5.688 秒 |
| 发送失败诊断与恢复 | {"diagnosis_backend": "rules", "unauthorized_approval_status": 403, "recovered": true, "recovery_seconds": 18.25} | 30.515 秒 |
| 消费失败诊断与恢复 | {"diagnosis_backend": "rules", "unauthorized_approval_status": 403, "recovered": true, "recovery_seconds": 16.235} | 27.985 秒 |
| 状态不一致诊断与恢复 | {"diagnosis_backend": "rules", "unauthorized_approval_status": 403, "recovered": true, "recovery_seconds": 15.578} | 24.187 秒 |

抢券口径为 500 个请求、100 个工作线程，其中包含重复用户和 Sentinel 返回的 429；不能表述为 500 个同时成功的并发请求，也没有由此得到 500 QPS。

额外的独立 Redis 重启实验：通过，受理记录及限领信息保留，恢复后成功落库。
诊断进程重启实验：通过，审批检查点保留，重启后可完成授权恢复。

## 原客户端业务与边界

业务流程 8 项通过：JWT 签名/过期/角色、优惠券占用与所有权、12 次模拟支付回调仅 1 个事件、城市技能距离筛选和竞争接单、归档前后历史、未付取消、退款 5 次失败后人工恢复、机构员工分配和履约。

边界检查 6 项通过：角色独立隐藏、消费者历史保留、取消退款审计、有效 XLSX、历史分页不重叠、日期筛选及非法日期拒绝。

四端 API 模块经真实网关 4 组通过，另验收统计接口及服务人员第二页参数。该测试不是浏览器全流程测试。

浏览器检查覆盖运营首页、诊断审批恢复、用户/服务人员主要列表和机构入口；诊断恢复截图为 output/playwright/diagnosis-recovered.png，未声称所有课程页面已验收。

## CDC、监控与真实模型闭环

服务检索同步表 ROW binlog 经真实 Canal → RabbitMQ → ES：通过。单次首次插入可见耗时 1.516 秒；同时验证旧事件不倒灌、重建、删除墓碑及更新后缓存删除。

单次观察不是 P95；原课程目录变化还先经 3 秒扫描，因此不能将该数值当作课程目录到 ES 的端到端时延。
Grafana 8 个实际面板；就绪检查 16 项通过，包括履约、诊断、vLLM 三路 Prometheus up=1，以及 Java、诊断和模型最近调用链。报告：.runtime/readiness-results.json（2026-10-28T06:33:35.693465+00:00）。Jaeger 最多保留 500 条 trace，最近调用链检查需要刚执行一次模型诊断。

发现 WSL 时钟比 Windows 快约 30 秒，导致模型 trace 落在即时查询结束时间之后；已校准，并在 vLLM 启动脚本中检查超过 5 秒的时差。

真实 vLLM + LoRA → MCP → 人工批准 → 业务恢复复核：通过；实际证据包括 1 条 trace 和 3 条脱敏日志。

## 本机 LoRA 训练与保留测试

基础模型：Qwen2.5-0.5B-Instruct；设备：NVIDIA GeForce RTX 3050 Ti Laptop GPU；随机种子：42。
训练 / 验证 / 测试：48 / 12 / 20 条。轨迹与服务项目隔离，三对数据划分的规范化输入精确交集均为 0。

| 方法 | 根因 Top-1 | JSON 有效率 | 引用标识存在率 | 推理 P95 |
| --- | --- | --- | --- | --- |
| 规则基线 | 100% | 100% | 100% | 未在本轮模型计时中测量 |
| 基础模型 | 25% | 100% | 100% | 2.36 秒 |
| LoRA | 100% | 100% | 100% | 2.609 秒 |

训练用时 145.27 秒；CUDA 峰值分配 1.45 GiB。

测试仅覆盖正常状态、发送失败、消费失败、消费后状态未推进四类实验模板。引用标识存在率只检查标识存在，不能解释为文字结论具备语义正确性；测试数量及场景有限，不能作为真实生产诊断准确率。
服务上下文不同使划分之间没有精确重复输入，但故障机制仍属于已知模板。规则基线、模型与人工审批分别保留，写操作以业务前置条件和事后查询为准。

## vLLM 与量化对照

同一保留测试集 20 条，temperature=0、max_tokens=180，使用未经规则修正的原始 HTTP 输出。接口契约要求 JSON 对象，不接受数组；分类值正确但外层结构不符合时仍判失败。

| 部署 | 分类契约通过率 | JSON 契约通过率 | 中位延迟 | P95 |
| --- | --- | --- | --- | --- |
| FP16 + LoRA（默认） | 100% | 100% | 3.258 秒 | 3.875 秒 |
| AWQ 4bit，group128 | 0% | 0% | 1.031 秒 | 1.219 秒 |
| AWQ 4bit，group32/均衡校准 | 0% | 0% | 1.141 秒 | 1.36 秒 |

AWQ 仅用训练集校准。两组均未通过当前输出契约，保留失败产物与原始输出，默认使用 FP16 + LoRA。第二组常输出单元素数组；0% 表示当前对象契约下的通过率，不能解释为数组内部所有分类值均错误。

## 证据文件

- 核心：.runtime/integration-results.json；业务：business-results.json；边界：business-edge-results.json。
- 四端：client-contract-results.json；CDC：cdc-monitoring-results.json；就绪：readiness-results.json。
- 重启：redis-restart-results.json、checkpoint-restart-results.json；模型闭环：model-agent-results.json。
- 训练：model-output/lora/evaluation.json；vLLM/AWQ：model-output/vllm-*-evaluation.json。

## 交付范围

已交付本地可复现的家政履约、模拟支付退款、可靠消息、抢券、分表归档、检索同步、四端主要接口、监控和模型诊断恢复闭环。支付渠道、短信、地图等真实外部服务未配置；TiDB 单节点、MySQL 单实例三表、列表读取容量有限。详细边界见 RUNBOOK.md，不用简历讨论中的示例数字替代实测。


## 2026-10-29：区域缓存与配置补充验收

上述核心/模型表格保留各自来源的测量时间；本节是新增区域功能验收，不代表重新执行了全部模型和监控实验。

- RegionCacheRefreshTest：4 项真实 Spring 缓存代理/HTTP 测试通过；RegionPolicyTest：7 项逻辑测试通过，均未跳过。
- 真实网关与 Redis 缓存测试：2026-10-29T07:09:16.753971+00:00；运营权限、四类缓存失效、其他区域保留、无效编号不清理、重复刷新及读取重建通过。
- 区域策略实测：2026-10-29T07:08:13.670329+00:00；个人/机构默认值、半径限制、并发接单上限、分流、抢单超时、持久化轮次和无需重启读取配置共 8 项通过。
- 预约、模拟支付退款、抢单、机构分配及归档历史 8 项业务流程回归通过；6 项历史/审计边界回归通过。
- 实测临时修改北京配置后已在 finally 恢复，当前北京分流间隔为 180 分钟；120 分钟是新建默认值。
- 基础服务启动脚本显式绑定课程虚拟机 Redis，避免误连宿主机默认实例。
- 派单扫描频率 5 秒，单次最多 100 个 READY 订单；已排定轮次保持原截止时间，新轮次采用最新间隔。未进行大容量公平性或多节点压力验证。

## 2026-11-06：诊断工程化与离线验证

本轮新增采集超时预算、最小化 MCP 子进程环境、模型错误的保守处理、任务操作审计、审批身份传递及重放事件选择。详细入口与限制见 AGENT-ENGINEERING.md。

| 检查 | 本轮结果 | 口径 |
| --- | --- | --- |
| Python 单元/API 测试 | 48 项通过，0 失败 | `python -m pytest tests -q`；包含真实 LangGraph/SQLite 流程，HTTP 业务调用采用替身；使用临时运行目录 |
| Java 单元测试及测试编译 | 7 项通过，0 跳过；新增集成测试编译通过 | 履约模块 Maven `test`，不是全仓库回归 |
| 诊断边界夹具 | 17/17 符合预设分类及动作检查 | 人工编写夹具，规则方式；不该建议写操作的场景均未给出写建议；不是模型准确率 |
| Compose | `config --quiet` 通过 | 本地密钥文件已准备；配置解析无需 Docker 引擎；没有构建镜像及部署 |
| Testcontainers | 未通过运行验收 | 首次尝试在 Docker 连接识别阶段失败；未执行到 4 项测试的业务断言，随后按用户要求停止启动尝试 |

规则夹具原始结果保存在 `.runtime/diagnostic-challenges-rules.json`，记录时间 `2026-11-06T14:55:23.923484+00:00`。48 项 Python 测试包含上述 17 条夹具，不重复累计测试数量。Java 测试报告位于履约模块 `target/surefire-reports`；先前失败的容器尝试位于 `target/failsafe-reports`。

本轮没有执行基座/LoRA 推理对照、重新训练或容器部署。没有新增模型准确率、吞吐量及生产可靠性指标。用户反馈的 Docker/WSL 日志显示启动过程以 `0xc00000fd` 退出；当前只记录该环境故障，不将其归因为项目业务代码。

## 2026-11-06：辅助证据分析与订单查询优化追加验证

本节覆盖新增辅助证据摘要、有界只读补查、模型对照报告及订单列表批量读取。沿用“只写代码，不启动服务”的要求；下列测试没有启动项目服务、Docker、WSL 或虚拟机。

| 检查 | 本次结果 | 口径 |
| --- | --- | --- |
| Python 单元/API 测试 | 81 项通过，0 失败 | 临时运行目录，HTTP/MCP 使用替身；包括时间与订单关联、原始日志排除、辅助数据无效、别名映射、候选原因支持检查、补查失败及报告比较 |
| Java 履约模块 | 13 项通过，0 跳过；编译成功 | 原 7 项区域策略测试，加 6 项订单查询测试；不启动 Spring 服务或数据库 |
| 规则边界夹具 | 23/23 分类及动作匹配，0 个不应出现的写建议 | 人工构造用例；包含在上述 Python 测试总数中，不是模型成绩 |
| 辅助特征规则检查 | 6/6 符合夹具预设 | 相同业务症状下区分死锁、连接池耗尽、消费者异常；过期、错误关联和共享队列指标不被直接认定为订单根因 |
| 订单关联查询 | 300 个候选订单，共 7 次查询调用 | Mockito 记录：1 次候选读取 + 3 批明细/可见性读取；请求页只构建 10 个 DTO，不代表实际 SQL 延迟 |
| 输入 token 预算 | 24 条输入均在 1536 内；最大输入 724，加 256 生成预算为 980 | 仅本地 Qwen tokenizer；23 条夹具及 1 条辅助证据数量上限样例；没有加载模型权重，不保证任意业务输入或显存预算 |

规则报告：`.runtime/diagnostic-challenges-multisource-rules.json`，记录时间 `2026-11-06T15:20:12.560970+00:00`。数据集 SHA-256 为 `ed3a483b4960833abfb71409f48f77fa8a623ac8b49a6a7e4ce3442b97270408`；报告同时记录提示词指纹，数据或提示词变化时拒绝直接比较。输入预算记录：`.runtime/prompt-budget.json`。

本次没有重新训练、运行模型 HTTP 对照或中间件联调。vLLM 默认上下文从 768 调整为 1536，尚未重启验证；历史模型准确率、显存及延迟不能直接用于新版提示词。订单列表仍有候选数量上限和内存过滤，未增加未经执行计划检查的索引。具体函数及边界见 [诊断工程化说明](AGENT-ENGINEERING.md)。
