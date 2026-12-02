"""Provision the dedicated TiDB laboratory instance. Unistore is not a TiKV cluster."""
import json
import os
from pathlib import Path
import secrets
import time

import paramiko
import pymysql

ROOT=Path(__file__).resolve().parents[1]
PATH=ROOT/'.runtime/runtime.json'


def main():
    cfg=json.loads(PATH.read_text(encoding='utf-8'))
    ssh=paramiko.SSHClient();ssh.load_system_host_keys()
    ssh.connect(cfg['INFRA_HOST'],username='root',password=os.environ['YUNLAN_VM_PASSWORD'],look_for_keys=False,allow_agent=False)
    def run(command,timeout=45,check=True):
        _,stdout,stderr=ssh.exec_command(command,timeout=timeout)
        out=stdout.read().decode();err=stderr.read().decode();status=stdout.channel.recv_exit_status()
        if check and status:raise RuntimeError(err or out)
        return status,out
    if run('docker image inspect pingcap/tidb:v7.5.5',check=False)[0]:
        archive=ROOT/'.runtime/tidb-v7.5.5.tar'
        if not archive.exists():raise RuntimeError('Run ops/fetch-tidb-image.py first')
        run('mkdir -p /data/yunlan-fulfillment')
        sftp=ssh.open_sftp();sftp.put(str(archive),'/data/yunlan-fulfillment/tidb-v7.5.5.tar');sftp.close()
        run('docker load -i /data/yunlan-fulfillment/tidb-v7.5.5.tar',timeout=120)
    if run('docker inspect yunlan-tidb',check=False)[0]:
        run('mkdir -p /data/yunlan-fulfillment/tidb-data')
        run('docker run -d --name yunlan-tidb --restart unless-stopped --memory=1200m -p 4000:4000 -p 10080:10080 -v /data/yunlan-fulfillment/tidb-data:/data pingcap/tidb:v7.5.5 --store=unistore --path=/data -L warn')
    else:run('docker start yunlan-tidb')
    ssh.close()
    cfg.setdefault('TIDB_ROOT_PASSWORD',secrets.token_urlsafe(32))
    cfg.setdefault('TIDB_PASSWORD',secrets.token_urlsafe(32))
    PATH.write_text(json.dumps(cfg,indent=2),encoding='utf-8')
    db=None
    for _ in range(25):
        for password in [cfg['TIDB_ROOT_PASSWORD'],'']:
            try:
                db=pymysql.connect(host=cfg['INFRA_HOST'],port=4000,user='root',password=password,autocommit=True,connect_timeout=2)
                break
            except pymysql.MySQLError:pass
        if db:break
        time.sleep(1)
    if db is None:raise RuntimeError('TiDB did not become available')
    with db.cursor() as cur:
        cur.execute('CREATE DATABASE IF NOT EXISTS yunlan_history')
        cur.execute("CREATE USER IF NOT EXISTS 'yunlan_archive'@'%%' IDENTIFIED BY %s",(cfg['TIDB_PASSWORD'],))
        cur.execute("GRANT ALL PRIVILEGES ON yunlan_history.* TO 'yunlan_archive'@'%'")
        cur.execute("ALTER USER 'root'@'%%' IDENTIFIED BY %s",(cfg['TIDB_ROOT_PASSWORD'],))
        cur.execute('SELECT VERSION()');version=cur.fetchone()[0]
    db.close()
    cfg.update(TIDB_USER='yunlan_archive',TIDB_JDBC_URL=f"jdbc:mysql://{cfg['INFRA_HOST']}:4000/yunlan_history?useUnicode=true&characterEncoding=UTF-8&serverTimezone=UTC")
    PATH.write_text(json.dumps(cfg,indent=2),encoding='utf-8')
    print('TiDB laboratory archive ready:',version,'; credentials retained locally, not printed.')


if __name__=='__main__':main()
