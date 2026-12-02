"""Real vLLM + LoRA -> MCP observability -> LangGraph approval -> verified recovery."""
import json,time
from pathlib import Path
import requests
import integration as i
ROOT=Path(__file__).resolve().parents[1];C=i.C
def main():
    serve=i.call('GET','/api/catalog?city=010')[0]['id']
    order=i.call('POST','/internal/experiments/orders?fault=PUBLISH_FAILURE','ADMIN',json=i.booking(serve))['id']
    i.wait(lambda:i.evidence(order)['events'][0]['attempts']>=1)
    response=requests.post(i.AI+'/incidents',headers={'Authorization':'Bearer '+C['AI_READER_KEY']},json={'order_id':order,'mode':'model'},timeout=100);response.raise_for_status();incident=response.json();state=incident['state']
    assert state['model_output']['root_cause']=='PUBLISH_FAILURE',state['model_output']
    assert state['grounding']['root_supported'] and incident['awaiting_approval']
    obs=state['observations']['observability'];assert all('unavailable' not in value for value in obs.values()),obs
    assert obs['get_queue_metrics']['consumers']>=1
    i.call('PUT',f'/internal/faults/{order}','ADMIN',json={'type':'PUBLISH_FAILURE','enabled':False})
    response=requests.post(i.AI+'/incidents/'+incident['incident_id']+'/approval',headers={'Authorization':'Bearer '+C['AI_OPERATOR_KEY']},json={'approved':True},timeout=80);response.raise_for_status()
    i.wait(lambda:i.evidence(order)['order']['status']=='READY')
    result=requests.post(i.AI+'/incidents/'+incident['incident_id']+'/verify',headers={'Authorization':'Bearer '+C['AI_READER_KEY']},timeout=60).json();assert result['state']['verification']['recovered']
    report={'order_id':order,'incident_id':incident['incident_id'],'vllm_lora_diagnosis':True,'mcp_queue_trace_logs_tools':list(obs),'programmatic_evidence_guard':True,'approval_and_verified_recovery':True,'trace_count':len(obs['get_order_trace']['traces']),'log_count':len(obs['search_service_logs']['logs'])}
    (ROOT/'.runtime/model-agent-results.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':main()
