"""Quantize merged weights using training prompts only; never calibrate on the test split."""
import argparse,json,time
from pathlib import Path
from awq import AutoAWQForCausalLM
from transformers import AutoTokenizer
ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--balanced',action='store_true');args=parser.parse_args()
    source=ROOT/'model-output/merged';out=ROOT/'model-output'/('awq-balanced' if args.balanced else 'awq');started=time.monotonic()
    tokenizer=AutoTokenizer.from_pretrained(source)
    data=[json.loads(line) for line in (ROOT/'model/data/train.jsonl').read_text().splitlines()]
    selected=data[:8]
    if args.balanced:
        labels=sorted({json.loads(row['messages'][-1]['content'])['root_cause'] for row in data})
        selected=[row for label in labels for row in [r for r in data if json.loads(r['messages'][-1]['content'])['root_cause']==label][:4]]
    calibration=[tokenizer.apply_chat_template(row['messages'],tokenize=False) for row in selected]
    model=AutoAWQForCausalLM.from_pretrained(str(source),safetensors=True,device_map='cpu',low_cpu_mem_usage=True)
    group=32 if args.balanced else 128
    model.quantize(tokenizer,quant_config={'zero_point':True,'q_group_size':group,'w_bit':4,'version':'GEMM'},calib_data=calibration,max_calib_samples=len(selected),max_calib_seq_len=768,n_parallel_calib_samples=1)
    model.save_quantized(str(out));tokenizer.save_pretrained(str(out))
    report={'method':'AWQ','bits':4,'group_size':group,'calibration_split':'train','calibration_samples':len(selected),'class_balanced':args.balanced,'seconds':round(time.monotonic()-started,3),'bytes':sum(p.stat().st_size for p in out.rglob('*') if p.is_file())}
    (ROOT/'model-output'/('awq-balanced-calibration.json' if args.balanced else 'awq-calibration.json')).write_text(json.dumps(report,indent=2));print(json.dumps(report))
