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

def source_review_fixture():
    return {'schema':'cdo.source-review.v1','files_scanned':1,'matches':[],
            'matches_truncated':False,'review_required':False}

def audit_fixture(n):
    return {'schema':'cdo.communication-audit.v1','events':2*n,'chain_sha256':'a'*64,
            'events_per_sender':[2]*n,'chain_sha256_per_sender':['b'*64]*n,
            'events_per_receiver':[2]*n,'unique_outbound_peers_per_sender':[2]*n,
            'unique_inbound_senders_per_receiver':[2]*n,
            'max_sender_event_share':1/n,'max_receiver_event_share':1/n,
            'max_sender_peer_coverage':2/(n-1),'max_receiver_source_coverage':2/(n-1),
            'sender_event_hhi':1/n,'receiver_event_hhi':1/n,
            'centralization_review_required':False,'centralization_review_reasons':[]}

def hub_audit_fixture(n):
    return {'schema':'cdo.communication-audit.v1','events':n-1,'chain_sha256':'c'*64,
            'events_per_sender':[0]+[1]*(n-1),'chain_sha256_per_sender':['0'*64]+['d'*64]*(n-1),
            'events_per_receiver':[n-1]+[0]*(n-1),
            'unique_outbound_peers_per_sender':[0]+[1]*(n-1),
            'unique_inbound_senders_per_receiver':[n-1]+[0]*(n-1),
            'max_sender_event_share':1/(n-1),'max_receiver_event_share':1.0,
            'max_sender_peer_coverage':1/(n-1),'max_receiver_source_coverage':1.0,
            'sender_event_hhi':1/(n-1),'receiver_event_hhi':1.0,
            'centralization_review_required':True,'centralization_review_reasons':['receiver_hub:0']}

def main():
    plan=json.loads((ROOT/'test_plans/codabench_multi_pilot.json').read_text())
    policy=make_policy(plan)
    assert policy['nodes_by_case']=={'F1':20,'F9':40,'F17':81,'F25':40}
    assert len(ordered_pairs(policy))==8 and wait_seconds(policy)==1020
    assert len(score_columns(policy))==16
    # The private evaluator must accept the 28-case core hidden ranking plan
    # while keeping all case IDs opaque to the public leaderboard labels.
    hidden_cases=[f'qhidden{i:02d}' for i in range(28)]
    hidden_plan={'schema':'cdo.test-plan.v1',
                 'dataset':{'id':'cdo-hidden-dcbo-2026','version':'hidden-v2'},
                 'cases':hidden_cases,'seeds':[101,202],
                 'max_fes_per_node':2000,'termination':'budget','timeout_seconds':240}
    hidden_nodes={case:20 for case in hidden_cases}
    hidden_policy=make_policy(hidden_plan,hidden_nodes,hidden=True)
    assert len(ordered_pairs(hidden_policy))==56
    assert len(score_columns(hidden_policy))==112
    assert all('qhidden' not in title+key for title,key,_ in score_columns(hidden_policy))
    rejects(lambda:make_policy({**hidden_plan,'cases':hidden_cases+['qhidden28']*5},
                              {**hidden_nodes,'qhidden28':20},hidden=True))
    manifest={'algorithm_id':'test','language':'python'}
    summary={'status':'pass','dataset':policy['dataset'],'backend':'docker','transport':'binary','channel':'unix',
             'algorithm_id':'test','language':'python','passed_runs':8,'total_runs':8}
    rows=[]
    for i,(case,seed) in enumerate(ordered_pairs(policy)):
        n=policy['nodes_by_case'][case]
        rows.append({'status':'pass','dataset':policy['dataset'],'algorithm_id':'test','trust_model':'docker_isolated_prototype',
                     'case':case,'seed':seed,'fes_per_node':[40]*n,'communication_events_total':2*n,
                     'communicated_population_total':3*n,'communication_cost_mean':5.0,'fes_total':40*n,
                     'communication_audit':audit_fixture(n),'source_review':source_review_fixture(),
                     'metrics':{'fitness':float(100+i),'disagreement':.5+i}})
    receipt=make_receipt(b'archive',manifest,summary,rows,policy)
    assert receipt['scores']['f1_fitness']==100.5 and receipt['scores']['f17_fes_total']==6480
    assert receipt['scores']['f25_disagreement']==7.0
    assert not receipt['runs'][0]['communication_audit']['centralization_review_required']
    assert receipt['source_review']==source_review_fixture()
    flagged_rows=copy.deepcopy(rows)
    flagged={'schema':'cdo.source-review.v1','files_scanned':1,
             'matches':[{'file':'agent.py','line':4,'rule':'network_or_ipc'}],
             'matches_truncated':False,'review_required':True}
    for row in flagged_rows: row['source_review']=flagged
    flagged_receipt=make_receipt(b'archive',manifest,summary,flagged_rows,policy)
    assert flagged_receipt['source_review']['review_required']
    hub_rows=copy.deepcopy(rows)
    hub_n=policy['nodes_by_case'][hub_rows[0]['case']]
    hub_rows[0]['communication_events_total']=hub_n-1
    hub_rows[0]['communicated_population_total']=0
    hub_rows[0]['communication_cost_mean']=(hub_n-1)/hub_n
    hub_rows[0]['communication_audit']=hub_audit_fixture(hub_n)
    hub_receipt=make_receipt(b'archive',manifest,summary,hub_rows,policy)
    assert hub_receipt['runs'][0]['communication_audit']['centralization_review_required']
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
            lambda r:r['runs'][0]['communication_audit'].__setitem__('events_per_receiver',[0]*len(r['runs'][0]['communication_audit']['events_per_receiver'])),
            lambda r:r['runs'][0]['communication_audit'].__setitem__('centralization_review_required',True),
            lambda r:r['source_review'].__setitem__('review_required',True),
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
