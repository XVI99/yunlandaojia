# 家政履约与 AI 诊断源码阅读大纲

## 阅读范围与方法

- 项目用途：处理家政预约、模拟支付、接单履约，并通过业务证据辅助诊断与受控恢复订单异常。
- 学习目标：能独立解释一笔订单怎样推进、卡住后怎样发现和恢复，再理解优惠券、历史归档与模型训练。
- 版本定位：2026-11-06 当前工作区，未绑定 Git 提交号；包含新增的辅助证据摘要、有界补查与订单列表批量读取。后续改动可能影响路线。
- 前置基础：Java 方法调用、HTTP 请求与响应、SQL 增删改查、事务提交与回滚。Python 部分先掌握字典、列表、函数及异常；线程、消息队列与模型概念在对应课程补充。
- 本轮覆盖：新增履约模块及 Python Agent/模型实验的核心流程。用户与服务方资料管理、服务目录维护、区域缓存、Canal/Elasticsearch 检索同步、前端页面及完整部署配置尚未纳入本轮课程。
- 验证边界：阅读源码及离线测试能够帮助理解机制；新增功能的真实中间件联调、模型 HTTP 对照及性能实验尚未完成。阅读时不自动启动服务或执行实验脚本。

Java 源码根路径记为 `J = jzo2o-code/jzo2o-fulfillment/src/main/java/com/jzo2o/fulfillment/`，资源路径记为 `R = jzo2o-code/jzo2o-fulfillment/src/main/resources/`。下文 `J/OrderService.java` 等路径应按此展开。

每次只学习一课中的一个小问题，固定顺序是：业务现象 → 一组具体输入 → 正常过程 → 数据变化 → 一个失败分支 → 对应代码。先读调用主链，再看辅助实现。遇到不懂的基础概念时先补概念，不要求把整个类读完。

每次结束关掉资料，回答三件事：输入是什么、数据怎样变化、失败后怎么办。能复述后再看代码核对；第二天先回忆上次流程再继续。状态区分为“已读过”“能复述”“能推演异常”，当前所有课程均为“大纲”，不代表已经掌握。

## 01 一次正常下单怎样生成待支付订单

- 状态：大纲。
- 读完能回答：客户端下单成功时存了什么，为什么此时还没有进入派单？
- 主链：点击下单 → `CourseController.place` → 身份读取与 `BusinessService.place` → `OrderService.book` → 参数/服务/幂等检查 → 提交订单及明细 → 返回订单编号。
- 第一遍使用无优惠券、数量为 1 的正常请求；客户端设置 `waitForPayment=true`，订单为 `PENDING_PAYMENT`，不在这一分支立即写履约事件。
- 必读顺序：
  1. `J/CourseController.java::place`：输入请求体与可选请求键；从登录身份取得用户；下一步调用业务服务，输出统一响应。
  2. `J/BusinessService.java::place`：输入请求和身份；校验数量、预约时间、地址归属并准备请求键；输出 `Booking` 并调用 `book`。
  3. `J/OrderService.java::book`、`existing`：输入 `Booking`；区分首次请求、同键同内容重试和同键不同内容；事务保存请求凭据、订单和明细，返回订单。
- 选读证据：`R/schema.sql` 中 `f_order_requests`、`f_orders`、`f_order_details` 的定义。
- 暂缓：优惠券占用交给第 05 课；分片数据源交给第 09 课；模拟支付交给第 02 课。实验入口的 `waitForPayment=false` 单独标注，不能套到客户端流程上。

## 02 模拟支付成功怎样产生履约事件

- 状态：大纲。
- 读完能回答：为什么支付结果、订单状态和待发送事件需要一起提交？
- 主链：发起支付 → `CourseController.pay` → `BusinessService.pay` → 创建模拟支付记录 → `CourseController.simulate` → `BusinessService.confirm` → 同一事务更新支付/明细/订单并插入 Outbox → 订单为 `PENDING`。
- 必读顺序：
  1. `J/CourseController.java::pay`、`simulate`：输入订单编号或交易编号；调用支付创建及模拟确认接口；输出支付信息或确认结果。
  2. `J/BusinessService.java::pay`：输入订单及身份；核对归属和待支付状态；返回已有或新建的模拟交易。
  3. `J/BusinessService.java::confirm`：输入交易、身份和回调编号；检查已支付重入、当前状态，提交支付结果和 `ORDER_CREATED` 待发送事件。
- 选读证据：`R/schema.sql` 中 `f_payments` 与 `f_outbox`；确认函数内事务起止位置。
- 暂缓：事件实际发送与消费交给第 03 课；取消、超时关单、退款是后续独立支线，本课仅标记其状态边界。此处不发生真实渠道扣款。

## 03 一条待发送事件怎样推进订单

- 状态：大纲。
- 读完能回答：为什么发送成功仍可能重复发送，重复消费为什么不应重复创建履约记录？
- 主链：后台定时触发 → `ReliableEvents.dispatch` 认领事件 → RabbitMQ 确认或退回 → 标记发送结果 → 队列监听触发 `consume` → 消费去重、履约记录与状态更新同事务提交 → `PENDING → READY`。
- 必读顺序：
  1. `J/ReliableEvents.java::Topology.queues`：输入交换机/队列/绑定声明；确认 `created` 路由进入履约队列以及死信去向；这是异步连接证据。
  2. `J/ReliableEvents.java::dispatch`：输入数据库待处理事件；认领、设置租约并发送，检查发布确认及不可路由退回；输出 `SENT` 或退避重试/`DEAD`。
  3. `J/ReliableEvents.java::consume`：输入监听器消息；校验事件、锁定订单、插入去重凭据和履约记录、条件推进状态；异常时事务回滚，已取消订单保留消费凭据但不创建履约记录。
- 选读证据：`R/application.yml` 中监听器与发布确认配置；`jzo2o-code/jzo2o-fulfillment/src/test/java/com/jzo2o/fulfillment/ReliabilityIT.java`。
- 暂缓：人工重放与状态修复交给第 07 课。集成测试当前未完成运行验收，不能把已编写测试当成实际消息投递证据。

## 04 服务人员怎样接单并完成服务

- 状态：大纲。
- 读完能回答：哪些人员有资格接单，同一订单和个人接单上限怎样受到约束？
- 主链：查看抢单/派单池 → `CourseController.pool` → `DispatchService.pool` → 城市规则与资格过滤 → `CourseController.accept` → `DispatchService.accept` → 开始/完成服务 → `advance` → `ASSIGNED → SERVING → COMPLETED`。
- 必读顺序：
  1. `J/RegionPolicyService.java::forCity` 与 `Policy`：输入城市配置；读出上限、半径、分流与派单时间规则，配置缺失或无效时拒绝处理；输出有效策略。
  2. `J/DispatchService.java::pool`、`eligible`、`accept`：输入身份和订单；核对城市、技能、距离、接单容量及当前订单状态；成功返回已接单结果。
  3. `J/CourseController.java::advance` 与 `J/DispatchService.java::advance`：输入动作及身份；核对归属与状态，并沿 `OrderService.transition` 推进服务状态。
- 选读证据：`DispatchService.offerNearby`、`offerRound` 的定时派单及轮次记录；`RegionPolicyTest.java`。
- 暂缓：第一遍只跟一位个人服务人员，机构分配 `allocation`、拒绝派单、策略排序之后展开；退款支线不并入本课。

## 05 一张优惠券怎样从受理变成数据库记录

- 状态：大纲。
- 读完能回答：返回 `ACCEPTED` 表示什么，数据库成功而 Redis 清理失败后为什么不会再次扣库存？
- 主链：活动已创建 → `CourseController.claim` → `BusinessService.claim` → `CouponService.claim` → Sentinel → `claim.lua` 原子登记 → 返回受理 → 定时 `synchronize` → 线程池 `flush` → 活动锁与数据库事务 → 成功清理待同步记录/失败保留重试。
- 必读顺序：
  1. `J/CourseController.java::claim`、`J/BusinessService.java::claim`：输入活动及登录身份；检查发放时间；下一步传入活动与用户编号。
  2. `J/CouponService.java::claim` 与 `R/claim.lua`：输入活动、用户和库存/限领/待同步键；完成 Redis 内原子校验及写入，输出受理或拒绝原因；Lua 不操作 MySQL。
  3. `J/CouponService.java::synchronize`、`flush`、`retryFailed`：从待同步用户进入有界线程池任务；使用活动锁、联合主键和条件库存扣减提交数据；按结果清理或保存失败状态。
- 选读证据：`CouponService.receipt`、`failed`，`R/schema.sql` 中领取、有效期及使用记录；`ReliabilityIT.java` 中库存与重复处理用例。
- 暂缓：先学领取再回看第 01 课 `book` 的优惠券占用分支；优惠金额和活动维护的展示转换最后阅读。

## 06 系统怎样收集证据并生成诊断

- 状态：大纲。
- 读完能回答：业务事实、辅助线索和模型候选结论分别来自哪里，证据不足时会发生什么？
- 主链：`POST /incidents` → `agent.app.create` → `build_graph` → `collect` → MCP 只读工具 → Java 业务证据及辅助观测 → `investigate` 有界补查 → `diagnose` → 核验报告及允许的恢复建议。
- 必读顺序：
  1. `agent/app.py::Incident`、`reader`、`create` 与 `agent/workflow.py::build_graph`：输入订单及模式，生成任务编号、准备状态并进入流程；先画节点顺序。
  2. `agent/workflow.py::collect_mcp`、`supplement_mcp` 与 `agent/tools.py`：从工具协议跟到 `J/DiagnosticController.java::evidence`，再区分核心读取失败和辅助工具不可用；输出带采集时间的观测。
  3. `agent/evidence.py::summarize`、`hypotheses` 与 `agent/workflow.py::diagnose`、`model_diagnosis`：把有限辅助信号整理成证据，核对编号和业务条件；输出诊断、待确认原因和受控动作建议。规则模式先学，模型模式后学。
- 选读证据：`tests/test_evidence.py`、`tests/test_grounding.py`、`model/diagnostic_challenges.py`。
- 暂缓：审批、恢复和继续任务交给第 07 课；模型权重怎样得到交给第 08 课。模型未自由选择任意工具，辅助原因也不是已经证明的事故根因。

## 07 诊断建议怎样安全执行并复核

- 状态：大纲。
- 读完能回答：谁能批准恢复，调用超时为什么不等于失败，任务中断后怎样继续？
- 主链：诊断产生动作 → `workflow.approve` 暂停 → 操作员审批 API → `workflow.recover` → Java 再次核验并幂等执行 → `workflow.verify` 重查业务 → 保存当前结果；未审批拒绝写入，恢复超时标记结果不确定。
- 必读顺序：
  1. `agent/app.py::operator`、`approve`、`resume`：输入身份、任务及决定；检查审批权限和当前节点；输出合法工作流继续操作，不能用继续接口绕过审批。
  2. `agent/workflow.py::approve`、`recover` 与 `J/DiagnosticController.java::replay`、`reconcile`：从已批准动作跟到 Java 状态核验、事件重放或状态修复，再查操作编号去重；HTTP 超时进入 `UNKNOWN`，不盲重试写入。
  3. `agent/workflow.py::verify`、`agent/audit.py` 与 `agent/app.py::audit_log`：输入当前任务；重查订单、消费和履约事实，保存验证与审计结果；业务已恢复不能自动归因于这次人工操作。
- 选读证据：`tests/test_agent_api.py`、`tests/test_agent_resilience.py`，`agent/app.py` 的 SQLite 检查点配置。
- 暂缓：SQLite/单进程部署的扩展改造、跨进程调度及生产权限体系属于进一步设计讨论，不能当成当前已实现能力。

## 08 小模型怎样训练、评估并接入诊断

- 状态：大纲。
- 读完能回答：样本与答案从哪里来，LoRA 改了什么，为什么规则核验后的成绩不能算模型成绩？
- 主链：受控业务实验 → `generate_dataset.main` 采集状态并生成规则标签 → `train_lora.rows` / `CompletionDataset` → 加载基座与 LoRA → `Trainer.train` → 原始输出评估 → 已部署推理接口 → `model_diagnosis` 调用及业务核验。
- 必读顺序：
  1. `model/generate_dataset.py::api`、`main`：输入实验规划及访问凭证；创建独立实验订单、确认观察状态、保存划分和对话样本；执行该文件会访问并修改业务实验数据，本次只读。
  2. `model/train_lora.py::rows`、`CompletionDataset`、`main`、`evaluate`：输入已有训练对话；理解 token、答案标签、适配器和评估分母；输出训练产物及实验记录，不在阅读时执行训练。
  3. `model/start-vllm.sh`、`model/evaluate_http.py::main`、`model/evaluate_challenges.py::evaluate`：分别确认服务启动参数、HTTP 原始输出与边界评估；再回到 `agent/workflow.py::model_diagnosis` 理解请求和核验。
- 选读证据：`docs/VERIFICATION.md` 中历史 48/12/20 划分及实验边界；`model/check_prompt_budget.py` 的 tokenizer 检查。
- 暂缓：AWQ 分支、进一步训练方案与强化学习不放入首次阅读。新增提示词尚未完成新版模型对照；规则标注及已知模板小测试不证明真实事故泛化能力。

## 09 订单怎样分表、归档并查回历史

- 状态：大纲。
- 读完能回答：逻辑表怎样落到物理表，历史库写入后为何仍要回读核验，何时才能删除热记录？
- 主链：启动数据源 → 分片规则生效 → 正常订单逻辑表读写 → 管理接口归档完成订单 → 写 TiDB 并回读核对 → MySQL 检查版本/保存标记/删除热记录 → 详情热库查不到时读取历史。
- 必读顺序：
  1. `J/DataSourceConfiguration.java::physicalDataSource`、`dataSource` 与 `R/sharding.yml`：输入配置、物理连接池及原表数据；创建三张同库分表并装载 `user_id % 3` 路由，或关闭分表直接访问单表。
  2. `J/DiagnosticController.java::archive` 与 `J/OrderArchive.java::archive`：输入完成订单编号；检查 TiDB、状态及发送侧事件，写入快照并校验摘要与实际 JSON，热库事务检查版本后移除主记录；失败边界保留或拒绝删除。
  3. `J/OrderService.java::order`、`J/OrderArchive.java::find`、`list` 与 `J/BusinessService.java::page`：输入详情或列表请求；跟随热库/历史库读取与过滤，区分主表快照和仍留在热库的关联资料。
- 选读证据：`J/OrderMapper.java`、`R/schema.sql`；`BusinessServicePageTest.java` 的批量关联查询、身份过滤及分页用例。
- 暂缓：线上增量迁移、跨库原子事务、自动归档策略和无限容量分页不是本课已经证实的实现。当前同一 MySQL 库三表，归档由接口触发；TiDB 部署与性能结论需单独验证。

## 每次阅读的完成标准

1. 能用自己的话讲清本小节的业务问题和正常顺序。
2. 能写出关键数据变化，例如订单状态由什么变成什么。
3. 能区分请求内直接调用与后台异步触发。
4. 能推演一个失败分支，并指出哪些状态会保留、哪些会回滚。
5. 最后才要求在代码中找到对应函数；无法回答时继续追问并缩小到一个概念，不以翻完文件作为完成。
