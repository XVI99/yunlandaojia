"""Provision an isolated database/vhost. Existing course data is read-only.

Set YUNLAN_VM_PASSWORD and YUNLAN_MYSQL_ROOT_PASSWORD in the invoking environment.
Generated application credentials are only written to ignored .runtime/runtime.json.
"""
import json
import os
from pathlib import Path
import re
import secrets
import shlex

import paramiko
import pymysql
import yaml

ROOT = Path(__file__).resolve().parents[1]
HOST = os.environ.get("INFRA_HOST", "192.168.101.68")


def main():
    runtime = ROOT / ".runtime"
    runtime.mkdir(exist_ok=True)
    output = runtime / "runtime.json"
    values = json.loads(output.read_text()) if output.exists() else {}
    backup = json.loads((runtime / "nacos-config-backup.json").read_text(encoding="utf-8"))
    configs = {item["dataId"]: yaml.safe_load(item["content"]) for item in backup["pageItems"]}
    values["INFRA_HOST"] = HOST
    values["REDIS_PASSWORD"] = str(configs["shared-redis-cluster.yaml"]["spring"]["redis"]["password"])
    for key in ["FULFILLMENT_DB_PASSWORD", "FULFILLMENT_MQ_PASSWORD", "FULFILLMENT_CLIENT_KEY",
                "FULFILLMENT_ADMIN_KEY", "FULFILLMENT_DIAGNOSTIC_KEY", "AI_OPERATOR_KEY", "AI_READER_KEY"]:
        values.setdefault(key, secrets.token_urlsafe(32))
    values.update(FULFILLMENT_DB_USER="yunlan_app", FULFILLMENT_MQ_USER="yunlan_app")
    gateway = configs['jzo2o-gateway.yaml']['jzo2o']['token-key']
    values['COURSE_CUSTOMER_JWT_KEY'] = gateway['customer-jwt-tool-key']
    values['COURSE_OPERATION_JWT_KEY'] = gateway['operation-jwt-tool-key']
    values["REDIS_PORT"] = "6380"
    course_redis = configs['shared-redis-cluster.yaml']['spring']['redis']
    values.update(COURSE_REDIS_HOST=course_redis['host'], COURSE_REDIS_PORT=course_redis['port'],
                  COURSE_REDIS_PASSWORD=course_redis['password'])
    db = pymysql.connect(host=HOST, user="root", password=os.environ["YUNLAN_MYSQL_ROOT_PASSWORD"], autocommit=True)
    with db.cursor() as cursor:
        cursor.execute("CREATE DATABASE IF NOT EXISTS `jzo2o-fulfillment` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        cursor.execute("CREATE USER IF NOT EXISTS 'yunlan_app'@'%%' IDENTIFIED BY %s", (values["FULFILLMENT_DB_PASSWORD"],))
        cursor.execute("GRANT ALL PRIVILEGES ON `jzo2o-fulfillment`.* TO 'yunlan_app'@'%'")
        for table in ["serve", "serve_item", "serve_type", "region", "config_region"]:
            cursor.execute(f"GRANT SELECT ON `jzo2o-foundations`.{table} TO 'yunlan_app'@'%'")
        for table in ['address_book','serve_provider_settings','serve_skill']:
            cursor.execute(f"GRANT SELECT ON `jzo2o-customer`.{table} TO 'yunlan_app'@'%'")
        cursor.execute("GRANT SELECT(id,type,name,status,score) ON `jzo2o-customer`.serve_provider TO 'yunlan_app'@'%'")
        cursor.execute("GRANT SELECT(id,institution_id,name,phone,is_deleted) ON `jzo2o-customer`.institution_staff TO 'yunlan_app'@'%'")
        cursor.execute("GRANT SELECT(id,nickname,phone,is_deleted) ON `jzo2o-customer`.common_user TO 'yunlan_app'@'%'")
    db.close()
    ssh = paramiko.SSHClient()
    ssh.load_system_host_keys()
    ssh.connect(HOST, username="root", password=os.environ["YUNLAN_VM_PASSWORD"], look_for_keys=False, allow_agent=False)
    _, stdout, _ = ssh.exec_command("mkdir -p /data/yunlan-fulfillment/redis-data /data/yunlan-fulfillment/config")
    if stdout.channel.recv_exit_status():
        raise RuntimeError("Unable to create isolated Redis persistence directory")
    sftp = ssh.open_sftp()
    with sftp.open("/data/yunlan-fulfillment/config/redis.conf", "w") as file:
        file.write("bind 0.0.0.0\nport 6379\nappendonly yes\nappendfsync always\ndir /data\nrequirepass " + values["REDIS_PASSWORD"] + "\n")
    sftp.chmod("/data/yunlan-fulfillment/config/redis.conf", 0o644)
    sftp.close()
    _, stdout, _ = ssh.exec_command("docker inspect yunlan-redis >/dev/null 2>&1")
    redis_exists = stdout.channel.recv_exit_status() == 0
    commands = [
        "systemctl start docker",
        "docker start sentinel-dashboard",
        "docker exec rabbitmq rabbitmqctl add_vhost /yunlan-fulfillment",
        "docker exec rabbitmq rabbitmqctl add_user yunlan_app " + shlex.quote(values["FULFILLMENT_MQ_PASSWORD"]),
        "docker exec rabbitmq rabbitmqctl set_user_tags yunlan_app management",
        "docker exec rabbitmq rabbitmqctl set_permissions -p /yunlan-fulfillment yunlan_app '.*' '.*' '.*'",
        "docker start yunlan-redis" if redis_exists else "docker run -d --name yunlan-redis --restart unless-stopped -p 6380:6379 -v /data/yunlan-fulfillment/redis-data:/data -v /data/yunlan-fulfillment/config/redis.conf:/usr/local/etc/redis/redis.conf:ro redis:6.2.7 redis-server /usr/local/etc/redis/redis.conf",
    ]
    for command in commands:
        _, stdout, stderr = ssh.exec_command(command, timeout=40)
        status = stdout.channel.recv_exit_status()
        out, err = stdout.read().decode(), stderr.read().decode()
        if status and "already exists" not in out + err:
            raise RuntimeError(re.sub(re.escape(values["FULFILLMENT_MQ_PASSWORD"]), "[redacted]", out + err))
    ssh.close()
    output.write_text(json.dumps(values, indent=2), encoding="utf-8")
    print("Provisioned isolated fulfillment database/vhost. Runtime credentials stored locally; not printed.")


if __name__ == "__main__":
    main()
