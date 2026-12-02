"""Isolated Canal instance: MySQL ROW binlog -> dedicated RabbitMQ vhost -> catalog consumer."""
import json,os,re,secrets,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".venv-ops/Lib/site-packages"))
import paramiko,pymysql,yaml,requests
ROOT=Path(__file__).resolve().parents[1];PATH=ROOT/'.runtime/runtime.json'
def main():
    cfg=json.loads(PATH.read_text());cfg.setdefault('CANAL_DB_PASSWORD',secrets.token_urlsafe(24));PATH.write_text(json.dumps(cfg,indent=2))
    backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))['pageItems']
    mysql=yaml.safe_load(next(x['content'] for x in backup if x['dataId']=='shared-mysql.yaml'))['spring']['datasource']
    db=pymysql.connect(host=cfg['INFRA_HOST'],user=mysql['username'],password=str(mysql['password']),autocommit=True)
    with db.cursor() as cur:
        cur.execute("SHOW VARIABLES LIKE 'binlog_format'");assert cur.fetchone()[1]=='ROW'
        cur.execute("CREATE USER IF NOT EXISTS 'yunlan_canal'@'%%' IDENTIFIED WITH mysql_native_password BY %s",(cfg['CANAL_DB_PASSWORD'],))
        cur.execute("GRANT REPLICATION SLAVE, REPLICATION CLIENT ON *.* TO 'yunlan_canal'@'%'")
        cur.execute("GRANT SELECT ON `jzo2o-foundations`.serve_sync TO 'yunlan_canal'@'%'")
        cur.execute('SHOW MASTER STATUS');master=cur.fetchone()
    client=paramiko.SSHClient();client.load_system_host_keys();client.connect(cfg['INFRA_HOST'],username='root',password=os.environ.get('YUNLAN_VM_PASSWORD') or (ROOT/'.runtime/vm-ssh-password.txt').read_text().strip(),look_for_keys=False,allow_agent=False)
    def run(command,check=True):
        _,out,err=client.exec_command(command,timeout=40);text=out.read().decode();error=err.read().decode();status=out.channel.recv_exit_status()
        if status and check:raise RuntimeError('Canal provisioning command failed: '+error[:200])
        return status,text
    def properties(text,values):
        for key,value in values.items():
            pattern=r'(?m)^'+re.escape(key)+r'\s*=.*$'
            text=re.sub(pattern,lambda _:key+' = '+str(value),text) if re.search(pattern,text) else text+'\n'+key+' = '+str(value)+'\n'
        return text
    _,server=run('docker exec canal cat /home/admin/canal-server/conf/canal.properties')
    _,instance=run('docker exec canal cat /home/admin/canal-server/conf/example/instance.properties')
    (ROOT/f'.runtime/canal-server-before-{time.time_ns()}.properties').write_text(server,encoding='utf8')
    (ROOT/f'.runtime/canal-instance-before-{time.time_ns()}.properties').write_text(instance,encoding='utf8')
    server=properties(server,{'canal.id':113355,'canal.destinations':'yunlan','canal.serverMode':'rabbitMQ','canal.auto.scan':'false','canal.mq.flatMessage':'true','rabbitmq.host':cfg['INFRA_HOST'],'rabbitmq.virtual.host':'/yunlan-fulfillment','rabbitmq.exchange':'exchange.canal-jzo2o','rabbitmq.username':cfg['FULFILLMENT_MQ_USER'],'rabbitmq.password':cfg['FULFILLMENT_MQ_PASSWORD'],'canal.instance.tsdb.enable':'false'})
    instance=properties(instance,{'canal.instance.mysql.slaveId':113355,'canal.instance.master.address':cfg['INFRA_HOST']+':3306','canal.instance.master.journal.name':master[0],'canal.instance.master.position':master[1],'canal.instance.dbUsername':'yunlan_canal','canal.instance.dbPassword':cfg['CANAL_DB_PASSWORD'],'canal.instance.filter.regex':r'jzo2o-foundations\.serve_sync','canal.mq.topic':'canal-mq-jzo2o-foundations','canal.instance.tsdb.enable':'false'})
    base='/data/yunlan-fulfillment/canal'
    run('mkdir -p '+base+'/yunlan')
    sftp=client.open_sftp()
    for file,text in [('canal.properties',server),('yunlan/instance.properties',instance)]:
        with sftp.open(base+'/'+file,'w') as output:output.write(text)
    sftp.close()
    if run('docker inspect yunlan-canal',check=False)[0]:
        run('docker run -d --name yunlan-canal --restart unless-stopped --memory=512m -e canal.auto.scan=false -e canal.destinations=yunlan -e canal.serverMode=rabbitMQ -p 11121:11111 -v '+base+'/canal.properties:/home/admin/canal-server/conf/canal.properties -v '+base+'/yunlan:/home/admin/canal-server/conf/yunlan canal/canal-server:latest')
    else:run('docker restart yunlan-canal')
    # Existing index is preserved; refresh authoritative projection rows after the stream is connected.
    url='http://'+cfg['INFRA_HOST']+':9200/serve_aggregation'
    if requests.head(url,timeout=10).status_code==404:
        fields={'id':{'type':'keyword'},'city_code':{'type':'keyword'},'serve_type_id':{'type':'keyword'},'serve_item_id':{'type':'keyword'},'price':{'type':'double'},'is_hot':{'type':'short'},'hot_time_stamp':{'type':'long'},'serve_item_sort_num':{'type':'integer'},'serve_type_sort_num':{'type':'integer'},'unit':{'type':'integer'}}
        for field in ['serve_item_name','serve_type_name']:fields[field]={'type':'text','analyzer':'ik_max_word','search_analyzer':'ik_smart'}
        for field in ['detail_img','serve_item_icon','serve_item_img','serve_type_icon','serve_type_img']:fields[field]={'type':'text','index':False}
        requests.put(url,json={'mappings':{'properties':fields}},timeout=15).raise_for_status()
    with db.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute('SELECT * FROM `jzo2o-foundations`.serve_sync');rows=cur.fetchall()
    if rows:
        body=''.join(json.dumps({'index':{'_index':'serve_aggregation','_id':str(row['id'])}})+'\n'+json.dumps(row,default=str)+'\n' for row in rows)
        result=requests.post('http://'+cfg['INFRA_HOST']+':9200/_bulk?refresh=true',data=body.encode(),headers={'Content-Type':'application/x-ndjson'},timeout=30);result.raise_for_status();assert not result.json()['errors']
    db.close();client.close();print('Isolated Canal configured with a recorded ROW-binlog start position; credentials not printed.')
if __name__=='__main__':main()
