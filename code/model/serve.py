"""A local Transformers fallback for the 4 GB Windows host. It is not a vLLM deployment."""
from pathlib import Path
import threading
from typing import Literal

import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT=Path(__file__).resolve().parents[1]
app=FastAPI(title='Local diagnostic model')
lock=threading.Lock()
tokenizer=None
model=None


class Message(BaseModel):
    role: Literal['system','user','assistant']
    content: str=Field(max_length=10000)


class Request(BaseModel):
    model: str='yunlan-diagnostic'
    messages:list[Message]=Field(min_length=1,max_length=8)
    max_tokens:int=Field(default=180,ge=1,le=256)
    temperature:float=0


@app.on_event('startup')
def load():
    global model,tokenizer
    path=ROOT/'models/Qwen2.5-0.5B-Instruct'
    tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True)
    base=AutoModelForCausalLM.from_pretrained(path,torch_dtype=torch.float16,device_map={'':0},local_files_only=True,attn_implementation='sdpa')
    model=PeftModel.from_pretrained(base,ROOT/'model-output/lora/adapter').eval()


@app.get('/health')
def health():return {'status':'UP' if model is not None else 'STARTING','backend':'transformers','adapter':'LoRA'}


@app.post('/v1/chat/completions')
def complete(body:Request):
    with lock:
        encoded=tokenizer.apply_chat_template([m.model_dump() for m in body.messages],add_generation_prompt=True,return_tensors='pt').to(model.device)
        if encoded.shape[-1]+body.max_tokens>1536:raise HTTPException(413,'evidence exceeds local model context budget')
        with torch.inference_mode():
            output=model.generate(encoded,attention_mask=torch.ones_like(encoded),max_new_tokens=body.max_tokens,do_sample=False,pad_token_id=tokenizer.eos_token_id)
        content=tokenizer.decode(output[0,encoded.shape[-1]:],skip_special_tokens=True)
        return {'model':'yunlan-diagnostic','choices':[{'index':0,'message':{'role':'assistant','content':content},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':encoded.shape[-1],'completion_tokens':output.shape[-1]-encoded.shape[-1]}}
