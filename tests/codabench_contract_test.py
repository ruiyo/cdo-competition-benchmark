#!/usr/bin/env python3
import io
import json
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'codabench'))
from contract import *
from build_bundle import build,make_submission

def rejects(fn):
    try:fn()
    except (ValueError,OSError,zipfile.BadZipFile,subprocess.SubprocessError): return
    raise AssertionError('Invalid input accepted')

def archive(items):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for k,v in items:z.writestr(k,v)
    return b.getvalue()

def audit_fixture(n):
    return {'schema':'cdo.communication-audit.v1','events':n,'chain_sha256':'a'*64,
            'events_per_sender':[1]*n,'chain_sha256_per_sender':['b'*64]*n,
            'events_per_receiver':[1]*n,'unique_outbound_peers_per_sender':[1]*n,
            'unique_inbound_senders_per_receiver':[1]*n,
            'max_sender_event_share':1/n,'max_receiver_event_share':1/n,
            'max_sender_peer_coverage':1/(n-1),'max_receiver_source_coverage':1/(n-1),
            'sender_event_hhi':1/n,'receiver_event_hhi':1/n,
            'centralization_review_required':False,'centralization_review_reasons':[]}

def source_review_fixture():
    return {'schema':'cdo.source-review.v1','files_scanned':1,'matches':[],
            'matches_truncated':False,'review_required':False}

def main():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp);key=p/'key';pub=p/'pub'
        subprocess.run(['openssl','genpkey','-algorithm','Ed25519','-out',str(key)],check=True)
        subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
        valid=[('submission.json',b'{"schema":"cdo.submission.v1"}'),('agent.py',b'print(1)')]
        for i,items in enumerate([valid+[('../escape',b'x')],valid+[('/absolute',b'x')],
                  valid+[('C:\\evil',b'x')],valid+[('Agent.py',b'x')],
                  valid+[('agent.py/x',b'x')],valid+[('bad/../x',b'x')],
                  [('nested/submission.json',b'{}')],valid+[('bad',b'x'*(MAX_ZIP+1))],
                  [('submission.json',b'{"x":1,"x":2}')]]):
            rejects(lambda:safe_extract(archive(items),p/f'bad{i}'))
        link=zipfile.ZipInfo('link');link.create_system=3;link.external_attr=(stat.S_IFLNK|0o777)<<16
        rejects(lambda:safe_extract(archive(valid+[(link,b'../../secret')]),p/'badlink'))
        safe_extract(archive(valid),p/'good')
        assert (p/'good/agent.py').read_bytes()==b'print(1)'
        bundle=build(p/'bundle',pub,'cdo-codabench-adapter:0.7','2026-12-03 00:00:00',policy_output=p/'private/policy.json')
        policy=read_json(p/'private/policy.json')
        r={'schema':SCHEMA,'status':'pass','policy_sha256':digest(canonical(policy)),
           'submission_sha256':'1'*64,'algorithm_id':'test','language':'python',
           'dataset':policy['dataset'],'case':'F1','seed':2026,'fes_per_node':[40]*20,
           'communication_events_total':20,'communicated_population_total':40,
           'communication_audit':audit_fixture(20),'source_review':source_review_fixture(),
           'metrics':{'fitness':1.0,'disagreement':0.1,'communication_cost_mean':3.0,'fes_total':800}}
        signed={'receipt':r,'signature':signature(r,key)}
        assert validate_receipt(signed,policy,pub)==r['metrics']
        tampered=json.loads(canonical(signed));tampered['receipt']['metrics']['fitness']=0.0
        rejects(lambda:validate_receipt(tampered,policy,pub))
        bad_audit=json.loads(canonical(r))
        bad_audit['communication_audit']['events_per_receiver'][0]+=1
        rejects(lambda:validate_receipt({'receipt':bad_audit,'signature':signature(bad_audit,key)},policy,pub))
        bad_indicator=json.loads(canonical(r))
        bad_indicator['communication_audit']['centralization_review_required']=True
        rejects(lambda:validate_receipt({'receipt':bad_indicator,'signature':signature(bad_indicator,key)},policy,pub))
        bad_source=json.loads(canonical(r))
        bad_source['source_review']['review_required']=True
        rejects(lambda:validate_receipt({'receipt':bad_source,'signature':signature(bad_source,key)},policy,pub))
        wrong={**policy,'max_fes_per_node':100}
        rejects(lambda:validate_receipt(signed,wrong,pub))
        forged={**r,'fes_per_node':[1]*20}
        rejects(lambda:validate_receipt({'receipt':forged,'signature':signature(forged,key)},policy,pub))
        with zipfile.ZipFile(bundle) as z:
            config=json.loads(z.read('competition.yaml'))
            assert config['version']==2 and not config['auto_run_submissions']
            assert config['leaderboards'][0]['hidden']
            assert 'starting_kit/pilot_policy.json' not in z.namelist()
            assert all(k in z.namelist() for k in ('ingestion.zip','scoring.zip','logo.png','starting_kit/rpc_cpp_search.zip'))
            assert b'PRIVATE KEY' not in z.read('ingestion.zip')
            for name in ('ingestion.zip','scoring.zip'):
                with zipfile.ZipFile(io.BytesIO(z.read(name))) as nested:
                    assert nested.read('public.pem')==pub.read_bytes()
                    assert nested.read('policy.json')==canonical(policy)+b'\n'
                    assert 'metadata.yaml' in nested.namelist()
        # Missing bridge must fail, never synthesize a score.
        print('CODABENCH_CONTRACT_PASS: archive, signed receipt, policy and private bundle')
if __name__=='__main__':main()
