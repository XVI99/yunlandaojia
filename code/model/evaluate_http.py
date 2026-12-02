"""Evaluate a deployed model on unchanged held-out traces. Raw model results, no rule correction."""
import argparse,json,time,statistics,datetime as dt
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--name',default='yunlan-diagnostic');p.add_argument('--output',default='vllm-evaluation.json');a=p.parse_args()
    predictions=[];start=time.monotonic()
    for line in (ROOT/'model/data/test.jsonl').read_text(encoding='utf-8').splitlines():
        row=json.loads(line);begin=time.monotonic();r=requests.post('http://127.0.0.1:11524/v1/chat/completions',json={'model':a.name,'messages':row['messages'][:-1],'temperature':0,'max_tokens':180},timeout=120);r.raise_for_status();raw=r.json()['choices'][0]['message']['content'];expected=json.loads(row['messages'][-1]['content'])
        try:value=json.loads(raw);valid=isinstance(value.get('evidence_ids'),list) and isinstance(value.get('explanation'),str);correct=value.get('root_cause')==expected['root_cause']
        except (ValueError,AttributeError):value={};valid=correct=False
        predictions.append({'expected':expected['root_cause'],'predicted':value.get('root_cause'),'correct':correct,'valid_json_schema':valid,'seconds':round(time.monotonic()-begin,3),'raw_output':raw})
    n=len(predictions);times=sorted(x['seconds'] for x in predictions);result={'model':a.name,'count':n,'root_cause_accuracy':sum(x['correct'] for x in predictions)/n,'valid_json_schema_rate':sum(x['valid_json_schema'] for x in predictions)/n,'latency_median_seconds':statistics.median(times),'latency_p95_seconds':times[max(0,__import__('math').ceil(n*.95)-1)],'elapsed_seconds':round(time.monotonic()-start,3),'scope':'Four controlled fault templates; raw outputs before programmatic guardrails, not semantic explanation accuracy or generalization.','generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'predictions':predictions}
    (ROOT/'model-output'/a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k!='predictions'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
