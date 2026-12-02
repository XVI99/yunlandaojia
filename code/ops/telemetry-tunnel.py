"""Expose authenticated local metrics only on the VM's loopback; do not widen application binding."""
import json,os,select,socket,threading,time
from pathlib import Path
import paramiko
ROOT=Path(__file__).resolve().parents[1];C=json.loads((ROOT/'.runtime/runtime.json').read_text())
def bridge(channel,port):
    try:target=socket.create_connection(('127.0.0.1',port),timeout=5)
    except OSError:channel.close();return
    try:
        while True:
            ready,_,_=select.select([channel,target],[],[],30)
            for source in ready:
                data=source.recv(65536)
                if not data:return
                (target if source is channel else channel).sendall(data)
    finally:target.close();channel.close()
while True:
    client=None
    try:
        client=paramiko.SSHClient();client.load_system_host_keys();client.connect(C['INFRA_HOST'],username='root',password=os.environ['YUNLAN_VM_PASSWORD'],look_for_keys=False,allow_agent=False)
        transport=client.get_transport();transport.set_keepalive(15)
        def handler(channel,origin,server):
            if server[1] not in [11520,11521,11524]:channel.close();return
            threading.Thread(target=bridge,args=(channel,server[1]),daemon=True).start()
        for port in [11520,11521,11524]:
            transport.request_port_forward('127.0.0.1',port,handler=handler)
        print('Metrics loopback tunnel ready',flush=True)
        while transport.is_active():
            time.sleep(1)
    except Exception as e:print('Metrics tunnel retry:',type(e).__name__,flush=True)
    finally:
        if client:client.close()
    time.sleep(3)
