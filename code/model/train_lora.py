"""Small-GPU, completion-only supervised LoRA. Report results, including regressions.

Uses the independent test traces only for before/after reporting, never for optimization.
"""
import argparse
from collections import Counter
import datetime as dt
import json
import hashlib
import math
from pathlib import Path
import random
import time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments, set_seed

ROOT = Path(__file__).resolve().parents[1]


def rows(split):
    return [json.loads(line) for line in (ROOT/f"model/data/{split}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def parse_output(text):
    text=text.strip()
    if text.startswith("```"):
        text=text.split("\n",1)[1].rsplit("```",1)[0]
    return json.loads(text)


def evaluate(model, tokenizer, data, name):
    model.eval()
    model.config.use_cache=True
    predictions=[]
    correct=valid=grounded=0
    started=time.monotonic()
    for row in data:
        encoded=tokenizer.apply_chat_template(row["messages"][:-1],add_generation_prompt=True,return_tensors="pt").to(model.device)
        start=time.monotonic()
        with torch.inference_mode():
            output=model.generate(encoded,attention_mask=torch.ones_like(encoded),max_new_tokens=180,do_sample=False,pad_token_id=tokenizer.pad_token_id)
        text=tokenizer.decode(output[0,encoded.shape[-1]:],skip_special_tokens=True)
        answer=None
        try:
            answer=parse_output(text)
            assert isinstance(answer,dict) and isinstance(answer.get('evidence_ids'),list) and isinstance(answer.get('explanation'),str)
            assert answer.get('root_cause') in {'HEALTHY','PUBLISH_FAILURE','CONSUMER_FAILURE','STATE_NOT_ADVANCED','UNDETERMINED'}
            valid+=1
            correct+=answer['root_cause']==row['label']
            allowed=set(json.loads(row['messages'][-2]['content'])['allowed_evidence_ids'])
            grounded+=bool(answer['evidence_ids']) and set(answer['evidence_ids']).issubset(allowed)
        except (ValueError,AssertionError,TypeError,KeyError):pass
        predictions.append({'trace_id':row['trace_id'],'expected':row['label'],'output':text,'parsed':answer,'latency_seconds':round(time.monotonic()-start,3)})
        print(name,len(predictions),'/',len(data),flush=True)
    n=len(data)
    latency=sorted(p['latency_seconds'] for p in predictions)
    return {'name':name,'samples':n,'root_cause_top1':correct/n,'structured_output_validity':valid/n,
            'grounding_definition':'Only checks referenced identifiers exist; does not establish that the explanation is factually supported.',
            'grounded_output_rate':grounded/n,'p95_latency_seconds':latency[max(0,math.ceil(n*.95)-1)],
            'total_seconds':round(time.monotonic()-started,3),'predictions':predictions}


class CompletionDataset(torch.utils.data.Dataset):
    def __init__(self,data,tokenizer):
        self.items=[]
        for row in data:
            prefix=tokenizer.apply_chat_template(row['messages'][:-1],add_generation_prompt=True,tokenize=True)
            full=tokenizer.apply_chat_template(row['messages'],tokenize=True)
            if len(full)>768:raise ValueError('Sample exceeds 768 tokens; shorten evidence rather than truncating the answer')
            if full[:len(prefix)]!=prefix:raise ValueError('Chat template prefix mismatch')
            self.items.append({'input_ids':full,'labels':[-100]*len(prefix)+full[len(prefix):]})
    def __len__(self):return len(self.items)
    def __getitem__(self,index):return self.items[index]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--epochs',type=float,default=3);parser.add_argument('--skip-baseline',action='store_true');args=parser.parse_args()
    set_seed(42)
    if not torch.cuda.is_available():raise RuntimeError('CUDA unavailable: do not silently switch to unbounded CPU training')
    model_dir=ROOT/'models/Qwen2.5-0.5B-Instruct'
    output=ROOT/'model-output/lora';output.mkdir(parents=True,exist_ok=True)
    tokenizer=AutoTokenizer.from_pretrained(str(model_dir),local_files_only=True)
    tokenizer.pad_token=tokenizer.eos_token
    model=AutoModelForCausalLM.from_pretrained(str(model_dir),torch_dtype=torch.float16,device_map={'':0},low_cpu_mem_usage=True,local_files_only=True,attn_implementation='sdpa')
    train,validation,test=rows('train'),rows('validation'),rows('test')
    splits=[{r['trace_id'] for r in data} for data in [train,validation,test]]
    assert not (splits[0]&splits[1] or splits[0]&splits[2] or splits[1]&splits[2])
    fingerprints=[{hashlib.sha256(json.dumps(row['messages'][:-1],sort_keys=True,ensure_ascii=False).encode()).hexdigest() for row in data} for data in [train,validation,test]]
    assert not (fingerprints[0]&fingerprints[1] or fingerprints[0]&fingerprints[2] or fingerprints[1]&fingerprints[2]),'Model inputs overlap across splits'
    report={'started_at':dt.datetime.now(dt.timezone.utc).isoformat(),'model':'Qwen2.5-0.5B-Instruct','seed':42,
            'device':torch.cuda.get_device_name(0),'train_count':len(train),'validation_count':len(validation),'test_count':len(test),'cross_split_exact_prompt_overlap':0,
            'limitations':'Four controlled fault/healthy classes with few distinct observation patterns. Results measure this laboratory task, not general incident-diagnosis ability.'}
    if not args.skip_baseline:
        report['baseline']=evaluate(model,tokenizer,test,'baseline')
        (output/'evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    model=get_peft_model(model,LoraConfig(task_type='CAUSAL_LM',r=4,lora_alpha=8,lora_dropout=.05,target_modules=['q_proj','v_proj']))
    model.enable_input_require_grads();model.gradient_checkpointing_enable();model.config.use_cache=False
    model.print_trainable_parameters()
    def collate(items):
        width=max(len(item['input_ids']) for item in items)
        return {'input_ids':torch.tensor([item['input_ids']+[tokenizer.pad_token_id]*(width-len(item['input_ids'])) for item in items]),
                'attention_mask':torch.tensor([[1]*len(item['input_ids'])+[0]*(width-len(item['input_ids'])) for item in items]),
                'labels':torch.tensor([item['labels']+[-100]*(width-len(item['labels'])) for item in items])}
    trainer=Trainer(model=model,args=TrainingArguments(output_dir=str(output/'checkpoints'),num_train_epochs=args.epochs,
        per_device_train_batch_size=1,per_device_eval_batch_size=1,gradient_accumulation_steps=4,learning_rate=2e-4,
        fp16=True,gradient_checkpointing=True,logging_steps=1,save_strategy='epoch',eval_strategy='epoch',
        load_best_model_at_end=True,metric_for_best_model='eval_loss',greater_is_better=False,save_total_limit=2,
        report_to=[],dataloader_num_workers=0,optim='adamw_torch',seed=42),
        train_dataset=CompletionDataset(train,tokenizer),eval_dataset=CompletionDataset(validation,tokenizer),data_collator=collate)
    result=trainer.train()
    model.save_pretrained(str(output/'adapter'));tokenizer.save_pretrained(str(output/'adapter'))
    model.gradient_checkpointing_disable()
    report['training']=result.metrics
    report['peak_gpu_memory_bytes']=torch.cuda.max_memory_allocated()
    report['lora']=evaluate(model,tokenizer,test,'lora')
    report['completed_at']=dt.datetime.now(dt.timezone.utc).isoformat()
    (output/'evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ['baseline','lora']},ensure_ascii=False,indent=2))
    for name in ['baseline','lora']:
        if name in report:print(name,{k:v for k,v in report[name].items() if k!='predictions'})


if __name__=='__main__':main()
