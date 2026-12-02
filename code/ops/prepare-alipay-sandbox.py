"""Import local sandbox keys into a dedicated channel; retain all existing merchants."""
import argparse
import base64
import datetime as dt
import json
import pathlib
import secrets
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.venv-ops/Lib/site-packages'))

import pymysql
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

HOST = 'openapi-sandbox.dl.alipaydev.com'
MARKER = 'Local Alipay sandbox; managed by ops/prepare-alipay-sandbox.py'


def load_keys():
    private_data = (ROOT / '.runtime/alipay-sandbox-private-key.txt').read_bytes().strip()
    public_data = (ROOT / '.runtime/alipay-sandbox-public-key.txt').read_bytes().strip()
    private = (serialization.load_pem_private_key(private_data, password=None)
               if private_data.startswith(b'-----BEGIN') else
               serialization.load_der_private_key(base64.b64decode(private_data), password=None))
    public = (serialization.load_pem_public_key(public_data)
              if public_data.startswith(b'-----BEGIN') else
              serialization.load_der_public_key(base64.b64decode(public_data)))
    if not isinstance(private, rsa.RSAPrivateKey) or not isinstance(public, rsa.RSAPublicKey):
        raise ValueError('Both files must contain RSA keys')
    if min(private.key_size, public.key_size) < 2048:
        raise ValueError('RSA2 requires keys of at least 2048 bits')
    if private.public_key().public_numbers() == public.public_numbers():
        raise ValueError('The public file must contain the Alipay public key, not the application public key')
    # Easy SDK expects single-line PKCS8 / SubjectPublicKeyInfo base64 strings.
    return (
        base64.b64encode(private.private_bytes(serialization.Encoding.DER,
                         serialization.PrivateFormat.PKCS8, serialization.NoEncryption())).decode('ascii'),
        base64.b64encode(public.public_bytes(serialization.Encoding.DER,
                         serialization.PublicFormat.SubjectPublicKeyInfo)).decode('ascii'),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-id', required=True)
    parser.add_argument('--seller-id', required=True)
    args = parser.parse_args()
    if not args.app_id.isdigit() or not args.seller_id.isdigit():
        raise ValueError('App ID and sandbox seller PID must contain digits only')
    private, public = load_keys()
    runtime = ROOT / '.runtime/runtime.json'
    config = json.loads(runtime.read_text(encoding='utf-8-sig'))
    backup = json.loads((ROOT / '.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
    admin = next(yaml.safe_load(item['content'])['spring']['datasource']
                 for item in backup['pageItems'] if item['dataId'] == 'shared-mysql.yaml')
    enterprise_id = int(args.seller_id)
    connection = pymysql.connect(host=config['INFRA_HOST'], user=admin['username'],
                                 password=str(admin['password']), database='jzo2o-trade', charset='utf8mb4')
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT id, remark FROM pay_channel WHERE enterprise_id=%s '
                           'AND channel_label=%s FOR UPDATE', (enterprise_id, 'ALI_PAY'))
            rows = cursor.fetchall()
            if len(rows) > 1 or (rows and rows[0][1] != MARKER):
                raise ValueError('An unmanaged merchant channel uses this enterprise ID; no row overwritten')
            channel_id = rows[0][0] if rows else secrets.randbelow(8_000_000_000_000_000_000) + 1
            values = ('Alipay local sandbox', 'ALI_PAY', HOST, args.app_id, public, private,
                      json.dumps({'environment': 'sandbox', 'seller_id': args.seller_id}),
                      MARKER, 'YES', enterprise_id)
            if rows:
                cursor.execute('UPDATE pay_channel SET channel_name=%s,channel_label=%s,domain=%s,'
                               'app_id=%s,public_key=%s,merchant_private_key=%s,other_config=%s,'
                               'remark=%s,enable_flag=%s,enterprise_id=%s,notify_url=NULL,encrypt_key=NULL '
                               'WHERE id=%s', values + (channel_id,))
            else:
                cursor.execute('INSERT INTO pay_channel(channel_name,channel_label,domain,app_id,'
                               'public_key,merchant_private_key,other_config,remark,enable_flag,'
                               'enterprise_id,id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                               values + (channel_id,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    runtime_backup = ROOT / '.runtime/alipay-sandbox-runtime.before.json'
    if not runtime_backup.exists():
        shutil.copy2(runtime, runtime_backup)
    config.update(TRADE_ENTERPRISE_ID=enterprise_id, TRADE_PAYMENTS_ENABLED=True,
                  TRADE_SANDBOX_ONLY=True, TRADE_CALLBACKS_ENABLED=False)
    runtime.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
    subprocess.run([sys.executable, str(ROOT / 'ops/prepare-trade.py')], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    metadata = {'environment': 'sandbox', 'gateway_host': HOST, 'app_id': args.app_id,
                'seller_id': args.seller_id, 'enterprise_id': enterprise_id,
                'channel_id': channel_id, 'callbacks_enabled': False,
                'configured_at': dt.datetime.now(dt.timezone.utc).isoformat()}
    (ROOT / '.runtime/alipay-sandbox-setup.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print('Dedicated Alipay sandbox channel configured. Existing merchants retained.')
    print('Callbacks disabled. Restart trade, orders-manager and fulfillment before verification.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not emit SQL, SDK request bodies, or key material in console diagnostics.
        print('Sandbox configuration failed: ' + type(exc).__name__, file=sys.stderr)
        sys.exit(1)
