"""Merge the verified LoRA adapter on CPU before a separate quantization experiment."""
from pathlib import Path
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel
ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    base=ROOT/'models/Qwen2.5-0.5B-Instruct';out=ROOT/'model-output/merged'
    model=AutoModelForCausalLM.from_pretrained(base,torch_dtype=torch.float16,device_map='cpu')
    model=PeftModel.from_pretrained(model,ROOT/'model-output/lora/adapter').merge_and_unload()
    model.save_pretrained(out,safe_serialization=True);AutoTokenizer.from_pretrained(base).save_pretrained(out)
    print('Merged adapter saved:',out)
