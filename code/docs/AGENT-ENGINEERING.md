# 诊断工程化补充（2026-11-06）

本轮补充诊断边界、操作审计、容器配置和隔离集成测试。按用户要求，后续不启动 Docker、虚拟机及项目服务；配置与代码通过检查不等于部署验收完成。

## 采集与模型失败处理

- `agent/workflow.py::collect_mcp`：一次采集默认 40 秒超时预算，可由 `MCP_COLLECTION_TIMEOUT_SECONDS` 覆盖；MCP 会话请求默认 10 秒。退出子进程的清理时间可能额外增加耗时。
- 核心订单证据读取失败时不继续生成诊断；`collect`、`verify` 的现有重试策略对指定可重试异常最多执行 3 次，因此整个接口耗时可能超过一次采集预算。辅助队列、调用链、日志分别失败时记录不可用。
- MCP 子进程只接收必要的系统变量、只读诊断凭证、监控连接信息；关闭私有配置文件自动加载。它仍与 Agent 使用同一系统用户，这只是减少凭证在环境中的传播，不是操作系统安全隔离。
- 模型 HTTP 请求默认 30 秒，可配置 `MODEL_TIMEOUT_SECONDS`。超时、HTTP 错误、无效 JSON、无效引用等返回 `UNDETERMINED`，`proposed_action=NONE`，并保留不含错误原文的 `model_status`。不把规则结果冒充模型结果。
- 规则不再把缺失的消息发送时间默认为已超时；时间证据传入 `model_view`。消费凭据与履约记录不完整、事件关联不符、未知订单状态均要求核查。
- 重放建议保存具体事件编号，按受支持事件的状态选择，避免直接取结果列表的第一条。最终写操作仍由 Java 后端核验。

## 审批、审计与不确定结果

- 原有 LangGraph 检查点与人工审批保留；只读身份不能审批，等待审批的任务不能通过 `/resume` 跳过审批。
- `agent/audit.py` 使用独立 SQLite 文件记录创建、继续、批准、拒绝及复核的请求和结果，记录身份、时间、任务编号、阶段及结构化状态。列表按序号分页。
- 新接口：`GET /incidents/{incident_id}/audit?after=0&limit=100`，需要诊断读取权限，`limit` 最大 200。
- 审计不保存密钥、原始提示词和完整业务证据；完整业务数据仍可能在既有工作流检查点中，应对运行目录做好访问控制。当前审计不是防篡改存储，也没有跨进程的全局任务锁。
- Agent 将已认证的审批身份放入 `X-Approved-By`。Java 管理接口在原有管理凭证校验之后检查身份格式，并将其保存到操作审计。该头是已认证 Agent 的声明，不是独立的用户签名。
- 恢复 HTTP 超时标记 `UNKNOWN`，不立即盲重试写操作；继续读取业务状态。操作员可通过 `GET /internal/audit/{operationId}` 核对 Java 写入结果。进程崩溃后重放同编号请求，仍由 Java 操作编号幂等约束处理。
- 审批后的步骤出错时 API 返回任务编号及 503，可继续保存的检查点；不会把失败当作审批成功及业务恢复成功。

## 边界评估与 LoRA 的作用

`model/diagnostic_challenges.py` 最初包含 17 条边界夹具，本轮扩展为 23 条，增加同一消费症状下的死锁、连接池耗尽、处理异常，以及过期日志、错误订单关联和共享队列积压场景。它们与训练文件分开保存，没有新增训练数据。

```powershell
.\.venv-ai\Scripts\python.exe -m model.evaluate_challenges --mode rules --run-label rules-multisource-v1 --output .runtime/diagnostic-challenges-multisource-rules.json
```

模型服务已经可用后，可分别指定基座和 LoRA 的 HTTP 端点/模型名，再以 `--mode model` 执行，输出到不同文件。评估不启动模型服务。

```powershell
# 仅示例：替换为已经部署的服务，分别评估基座和适配器。
$env:MODEL_BASE_URL = 'http://127.0.0.1:11524/v1'
$env:MODEL_NAME = 'yunlan-diagnostic'
.\.venv-ai\Scripts\python.exe -m model.evaluate_challenges --mode model --output .runtime/diagnostic-challenges-lora.json
```

报告分别保存原始分类、程序核验后的分类、每类 Precision/Recall/F1、宏平均 F1、拒判数量、动作匹配数、模型不可用次数、不该建议写操作的次数和串行调用时间。模型错误计入原始结果失败，不能从分母中剔除。辅助特征到候选原因的规则检查另行计数，不作为模型成绩。不要把程序核验后的正确率当作模型准确率。

每份报告记录数据集及实际提示词的 SHA-256、运行标签和模型采样设置。`--compare 另一份报告.json` 只比较相同数据和提示词，避免样本或提示词变化后直接比较成绩。基座与 LoRA 应分别设置模型名、使用不同的 `--run-label` 和输出路径；保留同一组采样参数及完整原始报告。

这些夹具由开发者结合实现编写，不能当成独立专家标注集或真实故障泛化测试；消费异常标签只表示需要检查消费环节，没有证明具体进程或网络根因。当前模型仅接收下节所述的有界辅助特征，不能宣称它已理解全部日志与调用链。

历史 LoRA 保留测试仍是 48/12/20 条划分，规则与 LoRA 在 20 条已知模板测试中均为 100%。现有证据只支持“小模型学习结构化输出与分类”，不足以证明它比规则更有效。新增时间字段、辅助特征和可选假设字段后尚未重新执行基座/LoRA HTTP 对照，本轮没有训练或生成新的模型成绩。

## 辅助证据与有界补查

当前流程为 `collect → investigate → diagnose → approve/recover → verify`；没有恢复建议时直接进入验证。

- `agent/evidence.py` 从日志提取固定错误码：数据库死锁、锁等待超时、连接池耗尽、消息连接失败、消费者处理异常。只使用关联当前订单、时间在采集前 15 分钟内的记录，允许最多 5 秒时钟偏差。原始日志文本不放入模型提示词；这不代表原始检查点已经完全脱敏。
- 调用链只使用带当前订单标签、15 分钟内的 span；提取错误标记、操作类别和耗时。至少 1 秒的 span 可作为慢调用线索，不能由此断言故障。
- 队列快照要求时间在 30 秒内且 ready/unacked/consumer 字段有效，缺失字段不当成零。共享队列积压不能单独证明某个订单的根因。
- 一次摘要最多保留 6 条日志、5 条 span、1 条队列快照，共 12 条去重事实。进入提示词时使用短证据别名，模型返回后映射回采集证据编号。
- `evidence_analysis` 分别保存事实、采集缺口、规则产生的候选原因，以及模型候选原因是否得到特征支持。所有候选原因均标记为待确认；不支持的模型候选单独保留，不进入核验后的诊断报告。
- 原来的三字段模型 JSON 仍然有效，`hypotheses` 是可选字段。新增提示词不意味着旧 LoRA 已经学会输出和解释这些特征。
- `follow_up_plan` 根据业务不确定状态、不可用或不合格的辅助数据安排一次补查，最多两个工具，只有固定只读允许列表。总等待预算 25 秒，会话单次请求 10 秒；子进程清理可能额外耗时。不会循环调用或让模型自由指定工具及 URL。
- 主业务证据补查失败或订单不匹配时保留原快照，并取消写建议；主证据读取时间与辅助观测时间分开保留。恢复接口仍需人工审批及 Java 当前状态核验。

输入增加后，vLLM 启动脚本默认上下文改为 1536，可由 `MODEL_CONTEXT_LENGTH` 覆盖；Transformers 备用接口对输入加生成预算执行 1536 token 上限。只进行了本地 tokenizer 检查，未重启推理服务，也未验证新上下文的 GPU 显存和延迟。

```powershell
.\.venv-ai\Scripts\python.exe -m model.check_prompt_budget --output .runtime/prompt-budget.json
```

该命令只读取本地 tokenizer，不加载模型权重、不启动推理服务。覆盖边界夹具和一条达到辅助证据数量上限的合成输入，不保证任意长度业务数据都能放入上下文。

## 订单列表批量读取

`BusinessService.page` 将订单明细和按身份隐藏的订单编号改为每批最多 128 个订单读取。先按状态、日期、隐藏条件过滤，再对请求页构建 DTO；单订单详情入口仍保持原有行为。相同更新时间按订单编号稳定排序，大页码通过 long 运算避免乘法溢出。

Mockito 测试中，300 个候选订单对应 1 次候选读取及 3 批各 2 次关联读取，共 7 次查询调用，并且只构建请求页的 10 个 DTO。这是单元测试查询次数证据，不是数据库延迟或吞吐实测。

当前仍保留每来源最多 2000 条候选记录及内存过滤分页；服务人员补充关联订单的路径也未全面重构。没有增加未经执行计划验证的索引，尚未进行 ShardingSphere/TiDB 联调或大数据分页验收。

## 容器配置范围

`compose.yml` 只容器化新增 Java 履约服务和 Python Agent，继续连接已有 MySQL、Redis、RabbitMQ、业务目录库及可选 TiDB；Jaeger、ES、模型服务也使用外部已有地址。它不是包含四个客户端和全部基础设施的独立安装包。

- Java 镜像读取预先构建的 JAR。Agent 镜像固定直接依赖版本，不包含训练模型、LoRA 权重或 GPU 推理进程。
- `.dockerignore` 采用允许列表，不把本地配置、模型和虚拟环境发入构建上下文。
- `ops/prepare-compose.ps1` 将既有私有配置导出到被忽略的 `.runtime/compose-secrets`，不打印值；这些文件需要本机访问控制。不要把它们提交到版本库。
- 密钥通过 Compose secrets 文件挂载。Java 使用配置树，Python 支持 `KEY_FILE`；Python 的显式环境变量优先于文件，文件优先于本地 JSON。
- 宿主机默认端口是 `12520`、`12521`，仅监听回环地址。容器内分别绑定 `0.0.0.0`，Agent 使用服务名访问 Java。
- Agent 的检查点及审计写入同一个命名卷，保持单进程、单 worker。Java 容器本轮未附带 OTel 自动探针，仍保留 Actuator 指标；Python/MCP 包含现有自动埋点入口。
- TiDB URL 未配置时归档保持禁用；配置时使用导出的历史数据源地址、用户和密码。模型端点必须能从容器网络访问，宿主机回环端点不应未经验证直接视为可达。

只准备文件和检查配置，不启动任何服务：

```powershell
.\ops\prepare-compose.ps1
docker compose --env-file .runtime/compose.env config --quiet
```

后续明确需要联调时，先正常构建 JAR，再构建/启动 Compose；本轮尚未执行镜像构建或 Compose 启动。Compose secrets 用法见 [Docker 官方说明](https://docs.docker.com/compose/how-tos/use-secrets/)。

## 测试入口与边界

离线单元与 API 测试不连接实际中间件，也不加载个人配置及正式检查点：

```powershell
.\.venv-ai\Scripts\python.exe -m pytest tests -q
.\mvn-jdk11.cmd -s .mvn/settings.xml -f jzo2o-code/jzo2o-fulfillment/pom.xml test -B -ntp
```

`ReliabilityIT` 编写了 4 项 Testcontainers 集成测试，创建独立 MySQL、Redis、RabbitMQ 容器和随机端口，不复用业务数据库：

1. Outbox 实际确认发送，20 次并发重复调用消费函数只提交一份履约结果。
2. 用数据库触发器制造去重记录插入后的失败，检查事务回滚及同一事件再次处理。
3. 100 次请求争抢 20 张券，并模拟数据库已提交但 Redis 待同步记录未清理的再次执行。
4. 模拟数据库库存不足，检查领取记录回滚、待同步保留及库存恢复后的重试。

其中消费函数测试直接调用服务方法，没有启动 RabbitListener 容器；不能因此声称已经覆盖监听器的确认、重投及死信全部行为。集成测试仅用物理单库，没有在本轮复测订单分片及 TiDB。

后续允许启动测试容器时执行：

```powershell
.\ops\test-integration.ps1
```

脚本使用当前 Docker context 的连接地址并恢复调用前环境，启用 Maven `integration` profile。显式集成验证缺少 Docker 时会报错，不将跳过当作通过。Docker API 版本默认 1.44，可用 Maven 属性 `docker.api.version` 覆盖。
