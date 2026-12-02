"""Collect controlled fault traces. Ground truth comes from experiment controls + DB verification.

No fault-switch flags, request IDs, PII or synthetic logs appear in the model input.
Hold out service IDs between splits in addition to grouping all snapshots by order trace.
"""
import concurrent.futures
import argparse
from collections import Counter
import datetime as dt
import json
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import requests
from agent.workflow import prompt, model_view, rule_diagnosis

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT/".runtime/runtime.json").read_text())
BASE = "http://127.0.0.1:11520"


def api(method, path, admin=False, **kwargs):
    key = "FULFILLMENT_ADMIN_KEY" if admin else "FULFILLMENT_CLIENT_KEY"
    response = requests.request(method, BASE+path, headers={"Authorization":"Bearer "+CFG[key]}, timeout=20, **kwargs)
    response.raise_for_status()
    return response.json()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fresh-holdout',action='store_true');args=parser.parse_args()
    out = ROOT/"model/data"
    out.mkdir(exist_ok=True, parents=True)
    services = api("GET", "/api/catalog?city=010")
    if len(services)<3:
        raise RuntimeError("Need three distinct service IDs for train/validation/test holdouts")
    plans = [("test",services[3]["id"],5)] if args.fresh_holdout else [("train", services[0]["id"], 12), ("validation", services[1]["id"], 3), ("test", services[2]["id"], 5)]
    labels = ["HEALTHY","PUBLISH_FAILURE","CONSUMER_FAILURE","STATE_NOT_ADVANCED"]
    experiments = []
    for split, serve, per_class in plans:
        for label in labels:
            for _ in range(per_class):
                experiments.append((split,serve,label))

    def create(item):
        split, serve, label = item
        body = {"userId": 9600001, "serveId":serve,"requestKey":"dataset-"+str(uuid.uuid4()),"appointmentAt":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=3)).isoformat()}
        path = "/api/orders" if label=="HEALTHY" else "/internal/experiments/orders?fault="+label
        order = api("POST",path,label!="HEALTHY",json=body)
        return split,serve,label,order["id"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        traces = list(pool.map(create,experiments))
    deadline = time.monotonic()+90
    datasets = {name:[] for name,_,_ in plans}
    pending = traces[:]
    while pending and time.monotonic()<deadline:
        for trace in pending[:]:
            split,serve,label,order_id = trace
            data=api("GET",f"/internal/orders/{order_id}/evidence",True)
            observable=rule_diagnosis(data).root_cause
            if observable!=label:
                continue
            view,_=model_view(data)
            answer=rule_diagnosis(view).model_dump()
            row={"trace_id":order_id,"service_id":str(serve),"label":label,"observations":data,
                 "messages":prompt(view)+[{"role":"assistant","content":json.dumps(answer,ensure_ascii=False)}],
                 "label_source":"controlled_injection_verified_by_database_state"}
            datasets[split].append(row)
            pending.remove(trace)
        if pending:time.sleep(.5)
    # Release experimental switches so publisher retries stop; consumer/state cases remain available for diagnosis.
    for split,serve,label,order in traces:
        if label!="HEALTHY":
            api("PUT",f"/internal/faults/{order}",True,json={"type":label,"enabled":False})
    if pending:
        raise RuntimeError(f"{len(pending)} traces did not reach their expected observable state")
    manifest_path=out/'manifest.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf-8')) if args.fresh_holdout and manifest_path.exists() else {"splits":{}}
    manifest.update({"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"limitations":"Small controlled dataset, four classes, few fault templates. Service context and trace IDs are held out. This is an in-domain laboratory evaluation, not evidence of generalization to unseen fault mechanisms."})
    for name,rows in datasets.items():
        (out/f"{name}.jsonl").write_text("\n".join(json.dumps(row,ensure_ascii=False,default=str) for row in rows)+"\n",encoding="utf-8")
        manifest["splits"][name]={"count":len(rows),"classes":dict(Counter(row["label"] for row in rows)),"service_ids":sorted({row["service_id"] for row in rows})}
    # Rebuild existing train/validation prompts with exactly the same privacy-preserving model view.
    if args.fresh_holdout:
        for split in ['train','validation']:
            path=out/f'{split}.jsonl'
            records=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            for row in records:
                view,_=model_view(row['observations'])
                row['messages']=prompt(view)+[{'role':'assistant','content':json.dumps(rule_diagnosis(view).model_dump(),ensure_ascii=False)}]
            path.write_text('\n'.join(json.dumps(row,ensure_ascii=False) for row in records)+'\n',encoding='utf-8')
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__=="__main__":main()
