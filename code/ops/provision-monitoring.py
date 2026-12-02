"""Install the downloaded official monitoring images and provision a dashboard on the lab VM."""
import json,os,secrets
from pathlib import Path
import paramiko,yaml
ROOT=Path(__file__).resolve().parents[1];PATH=ROOT/'.runtime/runtime.json'
def main():
    cfg=json.loads(PATH.read_text());cfg.setdefault('GRAFANA_ADMIN_PASSWORD',secrets.token_urlsafe(24));PATH.write_text(json.dumps(cfg,indent=2))
    client=paramiko.SSHClient();client.load_system_host_keys();client.connect(cfg['INFRA_HOST'],username='root',password=os.environ['YUNLAN_VM_PASSWORD'],look_for_keys=False,allow_agent=False)
    def run(cmd,timeout=45,check=True):
        _,out,err=client.exec_command(cmd,timeout=timeout);text=out.read().decode();error=err.read().decode();status=out.channel.recv_exit_status()
        if check and status:raise RuntimeError(error or text)
        return status,text
    base='/data/yunlan-fulfillment/monitoring'
    run('mkdir -p '+base+'/grafana/provisioning/datasources '+base+'/grafana/provisioning/dashboards '+base+'/grafana/dashboards '+base+'/prometheus '+base+'/grafana-data')
    sftp=client.open_sftp()
    def write(path,text):
        with sftp.open(base+'/'+path,'w') as f:f.write(text)
    scrape=[]
    for name,port,path,key in [('fulfillment',11520,'/actuator/prometheus','FULFILLMENT_DIAGNOSTIC_KEY'),('diagnosis',11521,'/metrics','AI_READER_KEY')]:
        write('prometheus/'+name+'.token',cfg[key]+'\n');sftp.chmod(base+'/prometheus/'+name+'.token',0o644)
        scrape.append({'job_name':name,'metrics_path':path,'authorization':{'credentials_file':'/etc/prometheus/'+name+'.token'},'static_configs':[{'targets':['127.0.0.1:'+str(port)]}]})
    scrape.append({'job_name':'vllm','metrics_path':'/metrics','static_configs':[{'targets':['127.0.0.1:11524']}]})
    write('prometheus/prometheus.yml',yaml.safe_dump({'global':{'scrape_interval':'5s'},'scrape_configs':scrape}))
    write('grafana/provisioning/datasources/sources.yml',yaml.safe_dump({'apiVersion':1,'datasources':[{'name':'Yunlan Prometheus','uid':'yunlan-prometheus','type':'prometheus','access':'proxy','url':'http://127.0.0.1:9090','isDefault':True},{'name':'Yunlan Jaeger','uid':'yunlan-jaeger','type':'jaeger','access':'proxy','url':'http://127.0.0.1:16686'}]}))
    write('grafana/provisioning/dashboards/default.yml',yaml.safe_dump({'apiVersion':1,'providers':[{'name':'Yunlan','type':'file','options':{'path':'/etc/grafana/dashboards'}}]}))
    write('grafana/grafana.ini','[server]\nhttp_port = 3001\n[analytics]\nreporting_enabled = false\n')
    panels=[]
    for i,(title,expression) in enumerate([('API request rate','sum(rate(http_server_requests_seconds_count[1m]))'),('API P95','histogram_quantile(0.95,sum(rate(http_server_requests_seconds_bucket[1m])) by (le))'),('Confirmed events','sum(outbox_deliveries_total{result="confirmed"})'),('Delivery failures','sum(outbox_deliveries_total{result="failed"})'),('Consumer deduplication','sum(events_consumed_total{result="duplicate"})'),('Coupon persistence','sum(coupons_sync_total{result="success"})'),('AI diagnoses','sum(yunlan_diagnoses_total)'),('vLLM running requests','sum(vllm:num_requests_running)')]):
        panels.append({'id':i+1,'title':title,'type':'timeseries','datasource':{'type':'prometheus','uid':'yunlan-prometheus'},'gridPos':{'x':(i%2)*12,'y':(i//2)*8,'w':12,'h':8},'targets':[{'expr':expression,'refId':'A'}]})
    dashboard={'uid':'yunlan-reliability','title':'云岚履约与 AI 诊断','schemaVersion':39,'version':1,'refresh':'5s','time':{'from':'now-30m','to':'now'},'panels':panels}
    write('grafana/dashboards/yunlan.json',json.dumps(dashboard,ensure_ascii=False))
    write('grafana/admin-password',cfg['GRAFANA_ADMIN_PASSWORD'])
    for archive,image in [('prometheus.tar','prom/prometheus:v2.53.3'),('grafana.tar','grafana/grafana:11.5.2'),('jaeger.tar','jaegertracing/all-in-one:1.60.0')]:
        if run('docker image inspect '+image,check=False)[0]:
            sftp.put(str(ROOT/'.runtime'/archive),base+'/'+archive);run('docker load -i '+base+'/'+archive,timeout=180)
    sftp.close()
    run('chmod -R a+rX '+base+'/grafana/provisioning '+base+'/grafana/dashboards')
    commands={
      'yunlan-prometheus':f'docker run -d --name yunlan-prometheus --restart unless-stopped --network host --memory=256m -v {base}/prometheus:/etc/prometheus:ro prom/prometheus:v2.53.3 --config.file=/etc/prometheus/prometheus.yml --web.listen-address=127.0.0.1:9090',
      'yunlan-grafana':f'docker run -d --name yunlan-grafana --restart unless-stopped --network host --memory=320m -e GF_SERVER_HTTP_PORT=3001 -e GF_SECURITY_ADMIN_PASSWORD__FILE=/etc/grafana/admin-password -e GF_ANALYTICS_REPORTING_ENABLED=false -v {base}/grafana:/etc/grafana:ro grafana/grafana:11.5.2',
      'yunlan-jaeger':'docker run -d --name yunlan-jaeger --restart unless-stopped --network host --memory=384m -e COLLECTOR_OTLP_ENABLED=true jaegertracing/all-in-one:1.60.0 --memory.max-traces=500 --collector.queue-size=500 --collector.num-workers=10'}
    for name,cmd in commands.items():
        if run('docker inspect '+name,check=False)[0]:run(cmd)
        else:run('docker start '+name)
        print(name,'started',flush=True)
    client.close()
if __name__=='__main__':main()
