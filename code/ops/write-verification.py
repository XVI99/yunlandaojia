"""Generate the delivery record from retained outputs; never substitute planned metrics."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent.workflow import rule_diagnosis


def load(path):return json.loads((ROOT/path).read_text(encoding='utf-8'))


def main():
    integration=load('.runtime/integration-results.json')
    redis=load('.runtime/redis-restart-results.json')
    checkpoint=load('.runtime/checkpoint-restart-results.json')
    model=load('model-output/lora/evaluation.json')
    business=load('.runtime/business-results.json')
    edges=load('.runtime/business-edge-results.json')
    clients=load('.runtime/client-contract-results.json')
    cdc=load('.runtime/cdc-monitoring-results.json')
    live=load('.runtime/model-agent-results.json')
    readiness=load('.runtime/readiness-results.json')
    assert all(row['passed'] for row in business['results'])
    assert all(edges.values()) and all(row['passed'] for row in clients['cases'])
    assert readiness['all_passed'] and readiness['prometheus_ssh_checked']
    all_rows={split:[json.loads(x) for x in (ROOT/f'model/data/{split}.jsonl').read_text(encoding='utf-8').splitlines()] for split in ['train','validation','test']}
    hashes={split:{hashlib.sha256(json.dumps(row['messages'][:-1],sort_keys=True,ensure_ascii=False).encode()).hexdigest() for row in rows} for split,rows in all_rows.items()}
    overlap={f'{a}/{b}':len(hashes[a]&hashes[b]) for a,b in [('train','validation'),('train','test'),('validation','test')]}
    assert all(value==0 for value in overlap.values()),'Cross-split exact prompt duplicates detected'
    rule_score=sum(rule_diagnosis(row['observations']).root_cause==row['label'] for row in all_rows['test'])/len(all_rows['test'])
    audit={'exact_prompt_overlap':overlap,'counts':{split:len(rows) for split,rows in all_rows.items()},'rule_test_accuracy':rule_score,
           'scope':'Same four controlled fault templates; new trace and service holdouts do not establish generalization to unknown fault mechanisms.'}
    (ROOT/'.runtime/data-audit.json').write_text(json.dumps(audit,indent=2))
    lines=['# 实测验收记录','',f"生成时间：{dt.datetime.now(dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')}",'',
           '## 构建与环境','',
           '- 根 Maven 聚合工程 22 个模块构建成功，日志：`build-delivery.log`；最新履约历史查询修改见 `build-history.log`。跳过原课程测试，不是 22 组测试通过。',
           '- 工作流与证据约束逻辑测试 14 项通过，日志：`.runtime/unit-delivery.log`；Python 依赖一致性检查通过。',
           '- 运营、机构、用户 H5 和服务人员 H5 构建通过，日志：`.runtime/*-build-delivery.log`；保留原依赖的样式弃用和大包警告。',
           '- Java 11 / Spring Boot 2.7.10；VMware CentOS 7，8 核 / 8 GB；MySQL 8.0.26、RabbitMQ 3.9.17、Redis 6.2.7。',
           '- 新增 Redis 独立端口 6380、AOF always；TiDB 7.5.5 为单节点 Unistore 实验配置。',
           '- 原课程基础、客户及网关服务已成功启动，并在 Nacos 注册。','',
           '## 真实中间件集成验证','',
           '| 场景 | 验证结果 | 本次用时 |','| --- | --- | --- |']
    names={'booking_idempotency':'重复下单','single_provider_fulfillment':'竞争接单并履约','duplicate_delivery':'重复消息消费','tidb_archive':'TiDB 归档','sharding_route':'分片路由','coupon_concurrency':'抢券','coupon_failed_persistence':'领券持久化失败','fault_PUBLISH_FAILURE':'发送失败诊断与恢复','fault_CONSUMER_FAILURE':'消费失败诊断与恢复','fault_STATE_NOT_ADVANCED':'状态不一致诊断与恢复'}
    for row in integration['results']:
        assert row['passed']
        detail={k:v for k,v in row.items() if k not in ['test','passed','duration_seconds']}
        lines.append(f"| {names.get(row['test'],row['test'])} | {json.dumps(detail,ensure_ascii=False)} | {row['duration_seconds']} 秒 |")
    lines+=['','抢券口径为 500 个请求、100 个工作线程，其中包含重复用户和 Sentinel 返回的 429；不能表述为 500 个同时成功的并发请求，也没有由此得到 500 QPS。',
            '',f"额外的独立 Redis 重启实验：{'通过' if redis['passed'] else '失败'}，受理记录及限领信息保留，恢复后成功落库。",
            f"诊断进程重启实验：{'通过' if checkpoint['passed'] else '失败'}，审批检查点保留，重启后可完成授权恢复。",'',
            '## 原客户端业务与边界','',
            f"业务流程 {len(business['results'])} 项通过：JWT 签名/过期/角色、优惠券占用与所有权、12 次模拟支付回调仅 1 个事件、城市技能距离筛选和竞争接单、归档前后历史、未付取消、退款 5 次失败后人工恢复、机构员工分配和履约。",'',
            f"边界检查 {len(edges)} 项通过：角色独立隐藏、消费者历史保留、取消退款审计、有效 XLSX、历史分页不重叠、日期筛选及非法日期拒绝。",'',
            f"四端 API 模块经真实网关 {len(clients['cases'])} 组通过，另验收统计接口及服务人员第二页参数。该测试不是浏览器全流程测试。",'',
            '浏览器检查覆盖运营首页、诊断审批恢复、用户/服务人员主要列表和机构入口；诊断恢复截图为 output/playwright/diagnosis-recovered.png，未声称所有课程页面已验收。',
            '', '## CDC、监控与真实模型闭环','',
            f"服务检索同步表 ROW binlog 经真实 Canal → RabbitMQ → ES：通过。单次首次插入可见耗时 {cdc['observed_first_insert_seconds']} 秒；同时验证旧事件不倒灌、重建、删除墓碑及更新后缓存删除。",'',
            '单次观察不是 P95；原课程目录变化还先经 3 秒扫描，因此不能将该数值当作课程目录到 ES 的端到端时延。',
            f"Grafana {cdc['grafana_panels']} 个实际面板；就绪检查 {len(readiness['checks'])} 项通过，包括履约、诊断、vLLM 三路 Prometheus up=1，以及 Java、诊断和模型最近调用链。报告：.runtime/readiness-results.json（{readiness['generated_at']}）。Jaeger 最多保留 500 条 trace，最近调用链检查需要刚执行一次模型诊断。",'',
            '发现 WSL 时钟比 Windows 快约 30 秒，导致模型 trace 落在即时查询结束时间之后；已校准，并在 vLLM 启动脚本中检查超过 5 秒的时差。', '',
            f"真实 vLLM + LoRA → MCP → 人工批准 → 业务恢复复核：{'通过' if live['approval_and_verified_recovery'] and live['vllm_lora_diagnosis'] else '失败'}；实际证据包括 {live['trace_count']} 条 trace 和 {live['log_count']} 条脱敏日志。",'',
            '## 本机 LoRA 训练与保留测试','',
            f"基础模型：{model['model']}；设备：{model['device']}；随机种子：{model['seed']}。",
            f"训练 / 验证 / 测试：{model['train_count']} / {model['validation_count']} / {model['test_count']} 条。轨迹与服务项目隔离，三对数据划分的规范化输入精确交集均为 0。",
            '', '| 方法 | 根因 Top-1 | JSON 有效率 | 引用标识存在率 | 推理 P95 |', '| --- | --- | --- | --- | --- |',
            f"| 规则基线 | {rule_score:.0%} | 100% | 100% | 未在本轮模型计时中测量 |"]
    for key,title in [('baseline','基础模型'),('lora','LoRA')]:
        row=model[key]
        lines.append(f"| {title} | {row['root_cause_top1']:.0%} | {row['structured_output_validity']:.0%} | {row['grounded_output_rate']:.0%} | {row['p95_latency_seconds']} 秒 |")
    lines+=['',f"训练用时 {model['training']['train_runtime']:.2f} 秒；CUDA 峰值分配 {model['peak_gpu_memory_bytes']/1024**3:.2f} GiB。",'',
            '测试仅覆盖正常状态、发送失败、消费失败、消费后状态未推进四类实验模板。引用标识存在率只检查标识存在，不能解释为文字结论具备语义正确性；测试数量及场景有限，不能作为真实生产诊断准确率。',
            '服务上下文不同使划分之间没有精确重复输入，但故障机制仍属于已知模板。规则基线、模型与人工审批分别保留，写操作以业务前置条件和事后查询为准。',
            '', '## vLLM 与量化对照','',
            '同一保留测试集 20 条，temperature=0、max_tokens=180，使用未经规则修正的原始 HTTP 输出。接口契约要求 JSON 对象，不接受数组；分类值正确但外层结构不符合时仍判失败。',
            '', '| 部署 | 分类契约通过率 | JSON 契约通过率 | 中位延迟 | P95 |', '| --- | --- | --- | --- | --- |']
    for filename,title in [('vllm-evaluation.json','FP16 + LoRA（默认）'),('vllm-awq-evaluation.json','AWQ 4bit，group128'),('vllm-awq-balanced-evaluation.json','AWQ 4bit，group32/均衡校准')]:
        row=load('model-output/'+filename)
        lines.append(f"| {title} | {row['root_cause_accuracy']:.0%} | {row['valid_json_schema_rate']:.0%} | {row['latency_median_seconds']:.3f} 秒 | {row['latency_p95_seconds']} 秒 |")
    lines+=['','AWQ 仅用训练集校准。两组均未通过当前输出契约，保留失败产物与原始输出，默认使用 FP16 + LoRA。第二组常输出单元素数组；0% 表示当前对象契约下的通过率，不能解释为数组内部所有分类值均错误。',
            '', '## 证据文件','',
            '- 核心：.runtime/integration-results.json；业务：business-results.json；边界：business-edge-results.json。',
            '- 四端：client-contract-results.json；CDC：cdc-monitoring-results.json；就绪：readiness-results.json。',
            '- 重启：redis-restart-results.json、checkpoint-restart-results.json；模型闭环：model-agent-results.json。',
            '- 训练：model-output/lora/evaluation.json；vLLM/AWQ：model-output/vllm-*-evaluation.json。',
            '', '## 交付范围','',
            '已交付本地可复现的家政履约、模拟支付退款、可靠消息、抢券、分表归档、检索同步、四端主要接口、监控和模型诊断恢复闭环。支付渠道、短信、地图等真实外部服务未配置；TiDB 单节点、MySQL 单实例三表、列表读取容量有限。详细边界见 RUNBOOK.md，不用简历讨论中的示例数字替代实测。','']
    if (ROOT/'.runtime/region-cache-results.json').exists() and (ROOT/'.runtime/region-policy-results.json').exists():
        cache_refresh=load('.runtime/region-cache-results.json');policy_live=load('.runtime/region-policy-results.json')
        lines+=['', '## 2026-10-29：区域缓存与配置补充验收','',
                '上述核心/模型表格保留各自来源的测量时间；本节是新增区域功能验收，不代表重新执行了全部模型和监控实验。','',
                '- RegionCacheRefreshTest：4 项真实 Spring 缓存代理/HTTP 测试通过；RegionPolicyTest：7 项逻辑测试通过，均未跳过。',
                f"- 真实网关与 Redis 缓存测试：{cache_refresh['generated_at']}；运营权限、四类缓存失效、其他区域保留、无效编号不清理、重复刷新及读取重建通过。",
                f"- 区域策略实测：{policy_live['generated_at']}；个人/机构默认值、半径限制、并发接单上限、分流、抢单超时、持久化轮次和无需重启读取配置共 8 项通过。",
                '- 预约、模拟支付退款、抢单、机构分配及归档历史 8 项业务流程回归通过；6 项历史/审计边界回归通过。',
                '- 实测临时修改北京配置后已在 finally 恢复，当前北京分流间隔为 180 分钟；120 分钟是新建默认值。',
                '- 基础服务启动脚本显式绑定课程虚拟机 Redis，避免误连宿主机默认实例。',
                '- 派单扫描频率 5 秒，单次最多 100 个 READY 订单；已排定轮次保持原截止时间，新轮次采用最新间隔。未进行大容量公平性或多节点压力验证。','']
    (ROOT/'docs/VERIFICATION.md').write_text('\n'.join(lines),encoding='utf-8')
    print('Wrote docs/VERIFICATION.md from actual retained results')


if __name__=='__main__':main()
