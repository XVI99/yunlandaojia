"""Download the official amd64 image, verifying every registry SHA-256, for an offline VM."""
import concurrent.futures
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import requests
import argparse

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'.runtime/tidb-image'
REPO='pingcap/tidb'
TAG='v7.5.5'


def main():
    global REPO,TAG,OUTPUT
    parser=argparse.ArgumentParser();parser.add_argument('--repo',default=REPO);parser.add_argument('--tag',default=TAG);parser.add_argument('--output',default='tidb-v7.5.5.tar');args=parser.parse_args()
    REPO,TAG=args.repo,args.tag
    OUTPUT=ROOT/'.runtime'/('image-'+REPO.replace('/','-')+'-'+TAG)
    OUTPUT.mkdir(exist_ok=True)
    token=requests.get('https://auth.docker.io/token',params={'service':'registry.docker.io','scope':f'repository:{REPO}:pull'},timeout=20).json()['token']
    headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.docker.distribution.manifest.v2+json,application/vnd.docker.distribution.manifest.list.v2+json'}
    base=f'https://registry-1.docker.io/v2/{REPO}'
    def manifest(ref):
        response=requests.get(base+'/manifests/'+ref,headers=headers,timeout=30);response.raise_for_status();return response.json()
    doc=manifest(TAG)
    if 'manifests' in doc:
        ref=next(x['digest'] for x in doc['manifests'] if x.get('platform',{}).get('architecture')=='amd64' and x.get('platform',{}).get('os')=='linux')
        doc=manifest(ref)
    def download(descriptor):
        digest=descriptor['digest'].split(':')[1]
        path=OUTPUT/digest
        if not path.exists() or hashlib.file_digest(path.open('rb'),'sha256').hexdigest()!=digest:
            with requests.get(base+'/blobs/'+descriptor['digest'],headers=headers,timeout=(20,60),stream=True) as response:
                response.raise_for_status()
                with path.open('wb') as file:
                    for chunk in response.iter_content(1024*1024):file.write(chunk)
            with path.open('rb') as file:
                if hashlib.file_digest(file,'sha256').hexdigest()!=digest:raise RuntimeError('Registry digest verification failed')
        print('Verified',digest[:12],descriptor['size'],flush=True)
        return path
    config=download(doc['config']);config_name=config.name+'.json';shutil.copyfile(config,OUTPUT/config_name)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        blobs=list(pool.map(download,doc['layers']))
    layers=[]
    for blob in blobs:
        layer='layer-'+blob.name+'/layer.tar'
        target=OUTPUT/layer;target.parent.mkdir(exist_ok=True)
        if not target.exists():
            with gzip.open(blob,'rb') as src,target.open('wb') as dst:shutil.copyfileobj(src,dst,length=1024*1024)
        layers.append(layer)
    (OUTPUT/'manifest.json').write_text(json.dumps([{'Config':config_name,'RepoTags':[REPO+':'+TAG],'Layers':layers}]))
    with tarfile.open(ROOT/'.runtime'/args.output,'w') as archive:
        for name in ['manifest.json',config_name]+layers:archive.add(OUTPUT/name,arcname=name)
    print('Docker image archive prepared',flush=True)


if __name__=='__main__':main()
