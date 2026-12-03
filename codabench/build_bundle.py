#!/usr/bin/env python3
"""Generate a private Codabench V2 pilot and double-ZIP example submissions."""
from __future__ import annotations
import argparse
import io
import json
import stat
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path

from contract import canonical,MAX_ZIP,require,safe_extract
ROOT=Path(__file__).resolve().parents[1]
HERE=Path(__file__).resolve().parent

def zip_bytes(files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for path,data in sorted(files.items()):
            info=zipfile.ZipInfo(path,date_time=(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=(stat.S_IFREG|0o644)<<16
            z.writestr(info,data)
    return buf.getvalue()

def make_submission(root):
    files={}; total=0
    require(root.is_dir() and not root.is_symlink(),'Expected a submission directory')
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(),'Symlinks prohibited')
        if path.is_file():
            require(stat.S_ISREG(path.stat().st_mode),'Special file prohibited')
            total+=path.stat().st_size
            require(total<=MAX_ZIP and len(files)<2048,'Submission exceeds package limits')
            files[path.relative_to(root).as_posix()]=path.read_bytes()
    require('submission.json' in files,'Missing submission.json')
    inner=zip_bytes(files)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp: safe_extract(inner,Path(tmp)/'check')
    return zip_bytes({'submission.zip':inner})

def logo():
    # A simple node/edge mark required by the bundle format.
    size=192; nodes=[(50,50),(142,50),(50,142),(142,142),(96,96)]
    edges=[(0,1),(0,2),(1,3),(2,3),(0,4),(1,4),(2,4),(3,4)]
    def distance(x,y,a,b):
        ax,ay=a;bx,by=b
        t=max(0,min(1,((x-ax)*(bx-ax)+(y-ay)*(by-ay))/((bx-ax)**2+(by-ay)**2)))
        return (x-ax-t*(bx-ax))**2+(y-ay-t*(by-ay))**2
    raw=bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            if any((x-a)**2+(y-b)**2<=12**2 for a,b in nodes): rgb=(30,96,160)
            elif any(distance(x,y,nodes[a],nodes[b])<=2**2 for a,b in edges): rgb=(120,157,191)
            else: rgb=(247,250,252)
            raw.extend(rgb)
    def chunk(tag,data):
        return struct.pack('!I',len(data))+tag+data+struct.pack('!I',zlib.crc32(tag+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',size,size,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')

def build(output,public_key,image,start,queue=None):
    output.mkdir(parents=True,exist_ok=True)
    # Normalize public key with OpenSSL, never copy private-key bytes into a bundle.
    pub=subprocess.run(['openssl','pkey','-pubin','-in',str(public_key),'-pubout'],
                       capture_output=True,check=True,timeout=10).stdout
    require(pub.startswith(b'-----BEGIN PUBLIC KEY-----\n'),'Public key required')
    description=subprocess.run(['openssl','pkey','-pubin','-in',str(public_key),'-text','-noout'],
                               capture_output=True,check=True,timeout=10).stdout
    require(b'ED25519' in description.upper(),'Ed25519 key required')
    plan=json.loads((ROOT/'test_plans/codabench_pilot.json').read_text())
    policy={**plan,'nodes':20,'backend':'docker','transport':'binary','channel':'unix'}
    common={'contract.py':(HERE/'contract.py').read_bytes(),'policy.json':canonical(policy)+b'\n','public.pem':pub}
    ingestion=zip_bytes({**common,'ingestion.py':(HERE/'ingestion.py').read_bytes(),
                       'metadata.yaml':b'command: python3 /app/program/ingestion.py\n'})
    scoring=zip_bytes({**common,'scoring.py':(HERE/'scoring.py').read_bytes(),
                      'metadata.yaml':b'command: python3 /app/program/scoring.py\n'})
    samples={}
    for name in ('rpc_numpy_search','rpc_cpp_search'):
        data=make_submission(ROOT/'examples'/name)
        samples[name+'.zip']=data
        (output/(name+'.zip')).write_bytes(data)
    kit={'README.md':(HERE/'pages/participate.md').read_bytes(),
         'PARTICIPANT_GUIDE.md':(ROOT/'docs/PARTICIPANT_GUIDE.md').read_bytes(),
         'PARTICIPANT_GUIDE_ZH.md':(ROOT/'docs/PARTICIPANT_GUIDE_ZH.md').read_bytes(),
         'CPP_SDK.md':(ROOT/'docs/CPP_SDK.md').read_bytes(),
         'package_submission.py':(HERE/'package_submission.py').read_bytes(),
         'build_bundle.py':(HERE/'build_bundle.py').read_bytes(),
         'contract.py':(HERE/'contract.py').read_bytes(),
         'sdk/python/cdo_agent.py':(ROOT/'sdk/python/cdo_agent.py').read_bytes(),
         'sdk/python/cdo_wire.py':(ROOT/'sdk/python/cdo_wire.py').read_bytes(),
         'sdk/cpp/cdo_agent.hpp':(ROOT/'sdk/cpp/cdo_agent.hpp').read_bytes(),
         **samples}
    for name in ('CODABENCH_PILOT.md','BINARY_TRANSPORT.md','DIRECT_CHANNEL.md','RESOURCE_STUDY.md','INTERFACE_SPEC.md'):
        kit[name]=(ROOT/'docs'/name).read_bytes()
    conf={'version':2,'title':'Distributed Consensus Black-Box Optimization — PRIVATE ENGINEERING PILOT',
          'image':'logo.png','terms':'pages/terms.md',
          'description':'Private F1 engineering pilot. Not a formal competition or scientific ranking.',
          'docker_image':image,'registration_auto_approve':False,'make_programs_available':False,
          'make_input_data_available':False,'auto_run_submissions':False,
          'can_participants_make_submissions_public':False,'enable_detailed_results':False,
          'pages':[{'title':'Overview','file':'pages/overview.md'},{'title':'Participation','file':'pages/participate.md'}],
          'phases':[{'index':0,'name':'Private engineering pilot','start':start,'tasks':[0],
                     'execution_time_limit':900,'max_submissions':10,'max_submissions_per_day':3,
                     'hide_output':True,'hide_prediction_output':True,'hide_score_output':True,
                     'accepts_only_result_submissions':False,'starting_kit':'starting_kit'}],
          'tasks':[{'index':0,'name':'F1 isolated SDK interface check','ingestion_program':'ingestion.zip',
                    'scoring_program':'scoring.zip'}],
          'leaderboards':[{'title':'Diagnostics only','key':'main','hidden':True,'submission_rule':'Force_Last',
                          'columns':[{'title':title,'key':key,'index':i,'sorting':'asc','precision':precision}
                                     for i,(title,key,precision) in enumerate([('Fitness','fitness',8),
                                     ('Consensus error','disagreement',12),('Mean communication cost','communication_cost_mean',3),
                                     ('Total FEs','fes_total',0)])]}]}
    if queue:conf['queue']=queue
    # JSON is a YAML 1.2 subset and preserves types unambiguously.
    bundle={'competition.yaml':json.dumps(conf,indent=2,ensure_ascii=False).encode(),
            'logo.png':logo(),'ingestion.zip':ingestion,'scoring.zip':scoring}
    bundle.update({p.relative_to(HERE).as_posix():p.read_bytes() for p in (HERE/'pages').glob('*.md')})
    bundle.update({'starting_kit/'+k:v for k,v in kit.items()})
    path=output/'CDO_Codabench_Private_Pilot_v07.zip'
    path.write_bytes(zip_bytes(bundle))
    (output/'policy.json').write_bytes(canonical(policy)+b'\n')
    print(path,flush=True)
    return path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--public-key',type=Path,required=True)
    p.add_argument('--image',default='cdo-codabench-adapter:0.7')
    p.add_argument('--start',default='2026-12-03 00:00:00')
    p.add_argument('--queue',help='Admin-approved queue vhost, not a name')
    a=p.parse_args()
    build(a.output,a.public_key,a.image,a.start,a.queue)
if __name__=='__main__': main()
