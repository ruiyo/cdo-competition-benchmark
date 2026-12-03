#!/usr/bin/env python3
"""Validate all-or-nothing receipt coverage, aggregation, and private bundle."""
import copy
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'codabench'))
from contract import canonical,digest,signature,safe_extract
from multi_policy import make_policy,make_receipt,validate_evaluation,aggregate,score_columns,ordered_pairs,wait_seconds
from build_bundle import build
from codabench_contract_test import rejects,archive

def main():
    plan=json.loads((ROOT/'test_plans/codabench_multi_pilot.json').read_text())
    policy=make_policy(plan)
    assert policy['nodes_by_case']=={'F1':20,'F9':40,'F17':81,'F25':40}
    assert len(ordered_pairs(policy))==8 and wait_seconds(policy)==1020
    assert len(score_columns(policy))==16
    manifest={'algorithm_id':'test','language':'python'}
    summary={'status':'pass','dataset':policy['dataset'],'backend':'docker','transport':'binary','channel':'unix',
             'algorithm_id':'test','language':'python','passed_runs':8,'total_runs':8}
    rows=[]
    for i,(case,seed) in enumerate(ordered_pairs(policy)):
        n=policy['nodes_by_case'][case]
        rows.append({'status':'pass','dataset':policy['dataset'],'algorithm_id':'test','trust_model':'docker_isolated_prototype',
                     'case':case,'seed':seed,'fes_per_node':[40]*n,'communication_events_total':2*n,
                     'communicated_population_total':3*n,'communication_cost_mean':5.0,'fes_total':40*n,
                     'metrics':{'fitness':float(100+i),'disagreement':.5+i}})
    receipt=make_receipt(b'archive',manifest,summary,rows,policy)
    assert receipt['scores']['f1_fitness']==100.5 and receipt['scores']['f17_fes_total']==6480
    assert receipt['scores']['f25_disagreement']==7.0
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp);key=p/'key';pub=p/'pub'
        subprocess.run(['openssl','genpkey','-algorithm','Ed25519','-out',str(key)],check=True)
        subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
        def signed(r):return {'receipt':r,'signature':signature(r,key)}
        assert validate_evaluation(signed(receipt),policy,pub)==receipt['scores']
        # Even correctly signed but malformed/incomplete receipts fail.
        for mutate in [
            lambda r:r['runs'].pop(),
            lambda r:r['runs'].__setitem__(1,copy.deepcopy(r['runs'][0])),
            lambda r:r['runs'].reverse(),
            lambda r:r['runs'][0]['fes_per_node'].__setitem__(0,37),
            lambda r:r['runs'][0]['fes_per_node'].pop(),
            lambda r:r['runs'][0]['metrics'].__setitem__('fes_total',1),
            lambda r:r['runs'][0]['metrics'].__setitem__('communication_cost_mean',0),
            lambda r:r['runs'][0].__setitem__('seed',True),
            lambda r:r['runs'][0]['metrics'].__setitem__('disagreement',-1),
            lambda r:r['scores'].__setitem__('f1_fitness',0),
            lambda r:r['scores'].__setitem__('overall_fitness',1),
            lambda r:r.__setitem__('dataset',{}),
            lambda r:r.__setitem__('policy_sha256','0'*64)]:
            bad=copy.deepcopy(receipt);mutate(bad)
            rejects(lambda:validate_evaluation(signed(bad),policy,pub))
        failed=copy.deepcopy(rows);failed[-1]['status']='fail'
        rejects(lambda:make_receipt(b'archive',manifest,summary,failed,policy))
        rejects(lambda:make_receipt(b'archive',manifest,{**summary,'passed_runs':7},rows,policy))
        rejects(lambda:make_policy({**plan,'cases':['F1','F1']}))
        rejects(lambda:make_policy({**plan,'seeds':[2026,2026]}))
        rejects(lambda:make_policy(plan,{**policy['nodes_by_case'],'F17':40}))
        rejects(lambda:make_policy({**plan,'timeout_seconds':91}))
        rejects(lambda:safe_extract(archive([('submission.json',b'{}'),('Foo/a.py',b'x'),('foo/b.py',b'x')]),p/'collision'))
        path=build(p/'bundle',pub,'cdo-codabench-adapter:0.7','2026-12-03 00:00:00',profile='multi')
        with zipfile.ZipFile(path) as z:
            cfg=json.loads(z.read('competition.yaml'))
            cols=cfg['leaderboards'][0]['columns']
            assert cfg['phases'][0]['execution_time_limit']==1200
            assert cfg['leaderboards'][0]['hidden'] and not cfg['auto_run_submissions']
            assert [c['key'] for c in cols]==[k for _,k,_ in score_columns(policy)]
            for name in ['ingestion.zip','scoring.zip']:
                with zipfile.ZipFile(io.BytesIO(z.read(name))) as inner:
                    assert json.loads(inner.read('policy.json'))==policy
                    assert 'multi_policy.py' in inner.namelist()
            assert b'All eight runs must pass' in z.read('pages/overview.md')
    print('CODABENCH_MULTI_CONTRACT_PASS: complete coverage, per-case aggregates, signed negative cases and bundle')
if __name__=='__main__':main()
