#!/usr/bin/env python3
"""Generate a private Codabench V2 pilot and double-ZIP example submissions."""
from __future__ import annotations
import argparse
import io
import json
import os
import tempfile
import stat
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path

from contract import canonical,MAX_ZIP,require,safe_extract
from multi_policy import make_policy,score_columns,wait_seconds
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

def make_inner_submission(root):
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
    return inner

def make_submission(root):
    return zip_bytes({'submission.zip':make_inner_submission(root)})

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

def private_output_dir(path):
    path=Path(path)
    require(not path.is_symlink(),'Private output directory must not be a symlink')
    resolved=path.resolve()
    require(resolved!=ROOT and ROOT not in resolved.parents,
            'Private output must be outside the repository')
    path.mkdir(parents=True,exist_ok=True,mode=0o700)
    require(path.is_dir() and path.stat().st_uid==os.getuid() and
            stat.S_IMODE(path.stat().st_mode)&0o077==0,
            'Use an owner-only private output directory (chmod 700)')
    return path.resolve(strict=True)

def write_new_private(path,data):
    path=Path(path)
    require(not path.exists() and not path.is_symlink(),'Use a new private output filename')
    fd,tmp=tempfile.mkstemp(prefix='.cdo-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.link(tmp,path,follow_symlinks=False)
    finally:
        Path(tmp).unlink(missing_ok=True)

def build(output,public_key,image,start,queue=None,profile='single',policy_output=None,plan_path=None,nodes_json=None,*,hidden_execution_seconds=7200):
    require(profile in ('single','multi','hidden'),'Unknown competition profile')
    if profile=='hidden':
        output=private_output_dir(output)
        if policy_output is not None:
            raw=Path(policy_output)
            require(not raw.exists() and not raw.is_symlink(),'Use a new private policy filename')
            policy_output=private_output_dir(raw.parent)/raw.name
        names=('CDO_Codabench_Hidden_Function_Pilot.zip','rpc_numpy_search.zip','rpc_cpp_search.zip')
        require(all(not (output/n).exists() and not (output/n).is_symlink() for n in names),
                'Use a fresh hidden bundle output directory')
        require(policy_output is None or policy_output not in [output/n for n in names],
                'Policy output conflicts with archive filename')
    else:
        output.mkdir(parents=True,exist_ok=True)
    # Normalize public key with OpenSSL, never copy private-key bytes into a bundle.
    pub=subprocess.run(['openssl','pkey','-pubin','-in',str(public_key),'-pubout'],
                       capture_output=True,check=True,timeout=10).stdout
    require(pub.startswith(b'-----BEGIN PUBLIC KEY-----\n'),'Public key required')
    description=subprocess.run(['openssl','pkey','-pubin','-in',str(public_key),'-text','-noout'],
                               capture_output=True,check=True,timeout=10).stdout
    require(b'ED25519' in description.upper(),'Ed25519 key required')
    require(profile in ('single','multi','hidden'),'Unknown competition profile')
    if profile=='hidden':
        require(plan_path is not None and nodes_json is not None,
                'Hidden profile requires an organizer-private plan and node-count map')
        plan_path=Path(plan_path);nodes_json=Path(nodes_json)
        for path,label in ((plan_path,'Hidden plan'),(nodes_json,'Hidden node map')):
            require(not path.is_symlink() and path.is_file(),'Missing or unsafe '+label)
            resolved=path.resolve(strict=True)
            require(ROOT not in resolved.parents and resolved!=ROOT and
                    stat.S_IMODE(resolved.stat().st_mode)&0o077==0,
                    label+' must be outside the repository and private')
        plan=json.loads(plan_path.read_text())
        actual_nodes=json.loads(nodes_json.read_text())
        policy=make_policy(plan,actual_nodes)
        require(policy['dataset']['id'].startswith('cdo-hidden-'),'Hidden profile requires a private dataset identity')
    else:
        plan_name='codabench_multi_pilot.json' if profile=='multi' else 'codabench_pilot.json'
        plan=json.loads((ROOT/'test_plans'/plan_name).read_text())
        policy=make_policy(plan)
    hidden=profile=='hidden'
    # Do not build a one-submission phase whose allowed per-case timeouts
    # exceed the fixed Codabench phase limit. Long scientific studies use
    # organizer-only alternative plans rather than this pilot bundle.
    if hidden:
        require(type(hidden_execution_seconds) is int and 7200<=hidden_execution_seconds<=1209600,
                'Invalid operator-approved execution limit')
        require(hidden_execution_seconds==7200 or bool(queue),
                'Extended evaluation requires an approved dedicated queue')
        require(wait_seconds(policy)<=hidden_execution_seconds,
                'Hidden plan exceeds the approved phase time limit')
    multi='receipt_schema' in policy
    overview=(HERE/'pages/overview.md').read_text()
    if hidden:
        overview=('# Private hidden-function generalization evaluation\n\n'
                  'This competition evaluates algorithms on organizer-controlled hidden function families and private instances. '
                  'Exact objective identities, case IDs, seeds, parameters and reference values are not disclosed. '
                  'All hidden runs must complete. The public F1-F28 development set is not the competition test set.\n')
    elif multi:
        overview=overview.replace('This pilot uses F1, 20 nodes, 100 dimensions, seed 2026, and a soft 38-FE threshold per node. Its hidden diagnostics display fitness, disagreement, mean communication cost and total FEs.',
            'This multi-run pilot uses F1, F9, F17 and F25, 20/40/81 nodes, 100 dimensions, seeds 2026 and 2027, and a soft 38-FE threshold per node. Each case displays the mean fitness, disagreement and communication cost over its two seeds, and the sum of total FEs. All eight runs must pass. No cross-case fitness aggregation is used.')
    name=('Hidden-function family-OOD evaluation' if hidden else
          'Multi-case isolated SDK check' if multi else 'F1 isolated SDK interface check')
    common={'contract.py':(HERE/'contract.py').read_bytes(),'multi_policy.py':(HERE/'multi_policy.py').read_bytes(),'policy.json':canonical(policy)+b'\n','public.pem':pub}
    ingestion=zip_bytes({**common,'ingestion.py':(HERE/'ingestion.py').read_bytes(),
                       'metadata.yaml':b'command: python3 /app/program/ingestion.py\n'})
    scoring=zip_bytes({**common,'scoring.py':(HERE/'scoring.py').read_bytes(),
                      'metadata.yaml':b'command: python3 /app/program/scoring.py\n'})
    samples={}
    for name in ('rpc_numpy_search','rpc_cpp_search'):
        data=make_submission(ROOT/'examples'/name)
        samples[name+'.zip']=data
        if hidden:
            write_new_private(output/(name+'.zip'),data)
        else:
            (output/(name+'.zip')).write_bytes(data)
    kit={'README.md':(HERE/'pages/participate.md').read_bytes(),
         'PARTICIPANT_GUIDE.md':(ROOT/'docs/PARTICIPANT_GUIDE.md').read_bytes(),
         'PARTICIPANT_GUIDE_ZH.md':(ROOT/'docs/PARTICIPANT_GUIDE_ZH.md').read_bytes(),
         'CPP_SDK.md':(ROOT/'docs/CPP_SDK.md').read_bytes(),
         'DISTRIBUTED_COMPLIANCE.md':(ROOT/'docs/DISTRIBUTED_COMPLIANCE.md').read_bytes(),
         'package_submission.py':(HERE/'package_submission.py').read_bytes(),
         'build_bundle.py':(HERE/'build_bundle.py').read_bytes(),
         'contract.py':(HERE/'contract.py').read_bytes(),
         'multi_policy.py':(HERE/'multi_policy.py').read_bytes(),
         'sdk/python/cdo_agent.py':(ROOT/'sdk/python/cdo_agent.py').read_bytes(),
         'sdk/python/cdo_wire.py':(ROOT/'sdk/python/cdo_wire.py').read_bytes(),
         'sdk/cpp/cdo_agent.hpp':(ROOT/'sdk/cpp/cdo_agent.hpp').read_bytes(),
         **samples}
    for name in ('CODABENCH_PILOT.md','BINARY_TRANSPORT.md','DIRECT_CHANNEL.md','RESOURCE_STUDY.md','INTERFACE_SPEC.md'):
        kit[name]=(ROOT/'docs'/name).read_bytes()
    conf={'version':2,'title':'Distributed Consensus Black-Box Optimization — PRIVATE ENGINEERING PILOT',
          'image':'logo.png','terms':'pages/terms.md',
          'description':('Private hidden-function evaluation' if hidden else 'Private multi-case' if multi else 'Private F1')+' engineering pilot. Not a public function catalog or scientific ranking.',
          'docker_image':image,'registration_auto_approve':False,'make_programs_available':False,
          'make_input_data_available':False,'auto_run_submissions':False,
          'can_participants_make_submissions_public':False,'enable_detailed_results':False,
          'pages':[{'title':'Overview','file':'pages/overview.md'},{'title':'Participation','file':'pages/participate.md'}],
          'phases':[{'index':0,'name':'Private engineering pilot','start':start,'tasks':[0],
                     'execution_time_limit':hidden_execution_seconds if hidden else 1200 if multi else 900,'max_submissions':10,'max_submissions_per_day':3,
                     'hide_output':True,'hide_prediction_output':True,'hide_score_output':True,
                     'accepts_only_result_submissions':False,'starting_kit':'starting_kit'}],
          'tasks':[{'index':0,'name':name,'ingestion_program':'ingestion.zip',
                    'scoring_program':'scoring.zip'}],
          'leaderboards':[{'title':'Diagnostics only','key':'main','hidden':True,'submission_rule':'Force_Last',
                          'columns':[{'title':title,'key':key,'index':i,'sorting':'asc','precision':precision}
                                     for i,(title,key,precision) in enumerate(score_columns(policy))]}]}
    if queue:conf['queue']=queue
    # JSON is a YAML 1.2 subset and preserves types unambiguously.
    bundle={'competition.yaml':json.dumps(conf,indent=2,ensure_ascii=False).encode(),
            'logo.png':logo(),'ingestion.zip':ingestion,'scoring.zip':scoring}
    bundle.update({p.relative_to(HERE).as_posix():p.read_bytes() for p in (HERE/'pages').glob('*.md')})
    bundle['pages/overview.md']=overview.encode('utf-8')
    bundle.update({'starting_kit/'+k:v for k,v in kit.items()})
    path=output/('CDO_Codabench_Hidden_Function_Pilot.zip' if hidden else 'CDO_Codabench_Multi_Pilot_v071.zip' if multi else 'CDO_Codabench_Private_Pilot_v07.zip')
    if hidden:
        write_new_private(path,zip_bytes(bundle))
    else:
        path.write_bytes(zip_bytes(bundle))
    if policy_output is not None:
        policy_path=Path(policy_output)
        if hidden:
            write_new_private(policy_path,canonical(policy)+b'\n')
        else:
            policy_path.parent.mkdir(parents=True,exist_ok=True)
            policy_path.write_bytes(canonical(policy)+b'\n')
            policy_path.chmod(0o600)
    print(path,flush=True)
    return path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--public-key',type=Path,required=True)
    p.add_argument('--image',default='cdo-codabench-adapter:0.7')
    p.add_argument('--start',default='2026-12-03 00:00:00')
    p.add_argument('--queue',help='Admin-approved queue vhost, not a name')
    p.add_argument('--profile',choices=('single','multi','hidden','dual'),default='single')
    p.add_argument('--policy-output',type=Path,help='Optional organizer-only policy path; never place this in a public artifact')
    p.add_argument('--plan',type=Path,help='Organizer-private hidden plan; required for hidden profile')
    p.add_argument('--nodes-json',type=Path,help='Organizer-private case-to-node-count map; required for hidden profile')
    p.add_argument('--validation-public-key',type=Path,help='Distinct persistent validation verification key (dual)')
    p.add_argument('--validation-plan',type=Path,help='Optional public validation plan (dual)')
    p.add_argument('--validation-end',help='Validation closing time UTC (dual)')
    p.add_argument('--test-start',help='Hidden test opening time UTC (dual)')
    p.add_argument('--test-end',help='Hidden test closing time UTC (dual)')
    p.add_argument('--validation-execution-seconds',type=int,default=7200,help='Operator-approved dual validation wall limit')
    p.add_argument('--test-execution-seconds',type=int,default=7200,help='Operator-approved dual test wall limit')
    a=p.parse_args()
    if a.profile=='dual':
        from build_dual_bundle import build_dual
        require(a.policy_output is None,'Dual uses two embedded policies; use deployment preflight for their fingerprints')
        return build_dual(a.output,a.validation_public_key,a.public_key,a.image,a.start,
                          a.validation_end,a.test_start,a.test_end,a.plan,a.nodes_json,
                          validation_plan=a.validation_plan,queue=a.queue,
                          validation_execution_seconds=a.validation_execution_seconds,
                          test_execution_seconds=a.test_execution_seconds)
    require(not any((a.validation_public_key,a.validation_plan,a.validation_end,a.test_start,a.test_end)),
            'Dual options require --profile dual')
    require(a.validation_execution_seconds==a.test_execution_seconds==7200,'Extended phase limits require dual profile')
    build(a.output,a.public_key,a.image,a.start,a.queue,a.profile,a.policy_output,a.plan,a.nodes_json)
if __name__=='__main__': main()
