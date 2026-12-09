#!/usr/bin/env python3
"""Regression tests for capped FE plans, oracle-side enforcement and signed receipts."""
import asyncio
import copy
import subprocess
import tempfile
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'codabench')]
from agent_protocol import Session
from contract import SCHEMA,digest,canonical,signature
from multi_policy import make_policy,validate_policy,validate_evaluation,aggregate,MULTI_SCHEMA
from rpc_protocol_test import FakeOracle
from test_hidden_dataset_provider import zero_audit

def reject(fn):
    try: fn()
    except ValueError: return
    raise AssertionError('Invalid capped budget accepted')

class CountOracle(FakeOracle):
    def __init__(self): self.called=0
    def evaluate(self,i,points):
        self.called+=len(points)
        return super().evaluate(i,points)

async def test_session():
    for cap in (0,1):
        o=CountOracle()
        s=Session(o,1,4,'budget',cap)
        async def call(op,**kw):
            return await s.request(0,{'id':1,'op':op,**kw},128)
        await call('hello')
        await call('evaluate',points=[[0,0]]*3)
        try: await call('evaluate',points=[[0,0]]*(2+cap))
        except ValueError: pass
        else: raise AssertionError('Oversized FE batch accepted')
        assert o.called==s.fes[0]==3
        await call('evaluate',points=[[0,0]]*(1+cap))
        assert o.called==s.fes[0]==4+cap
        try: await call('evaluate',points=[[0,0]])
        except ValueError: pass
        else: raise AssertionError('Oracle called above cap')
        assert o.called==4+cap
        await call('finish',x=[0,0])
    reject(lambda:Session(CountOracle(),1,4,'budget',True))
    reject(lambda:Session(CountOracle(),1,4,'natural',0))
    # Legacy behavior is unchanged when cap is absent.
    o=CountOracle();s=Session(o,1,4,'budget')
    await s.request(0,{'id':1,'op':'hello'},128)
    await s.request(0,{'id':2,'op':'evaluate','points':[[0,0]]*6},128)
    assert o.called==6

def test_receipts():
    base={'schema':'cdo.test-plan.v1','dataset':{'id':'cdo-hidden-fixture','version':'v1'},
          'cases':['X'],'seeds':[1],'max_fes_per_node':4,'termination':'budget','timeout_seconds':30,
          'max_fes_overrun_per_node':1}
    for bad in (-1,True,5,1.5,None):
        reject(lambda:make_policy({**base,'max_fes_overrun_per_node':bad},{'X':4}))
    reject(lambda:make_policy({**base,'termination':'natural'},{'X':4}))
    with tempfile.TemporaryDirectory() as tmp:
        key=Path(tmp)/'key.pem';pub=Path(tmp)/'pub.pem'
        subprocess.run(['openssl','genpkey','-algorithm','Ed25519','-out',str(key)],check=True)
        subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
        for seeds in ([1],[1,2]):
            policy=make_policy({**base,'seeds':seeds},{'X':4})
            assert validate_policy(policy)==policy
            rows=[{'case':'X','seed':seed,'fes_per_node':[5]*4,'communication_events_total':0,
                   'communicated_population_total':0,'communication_audit':zero_audit(4),
                   'metrics':{'fitness':1.,'disagreement':0.,'communication_cost_mean':0.,'fes_total':20}}
                  for seed in seeds]
            head={'schema':policy.get('receipt_schema',SCHEMA),'status':'pass',
                  'dataset':policy['dataset'],'policy_sha256':digest(canonical(policy)),
                  'submission_sha256':'a'*64,'algorithm_id':'fixture','language':'python',
                  'source_review':{'schema':'cdo.source-review.v1','files_scanned':1,'matches':[],
                                   'matches_truncated':False,'review_required':False}}
            valid={**head,**rows[0]} if len(seeds)==1 else {**head,'runs':rows,'scores':aggregate(rows,policy)}
            envelope={'receipt':valid,'signature':signature(valid,key)}
            validate_evaluation(envelope,policy,pub)
            forged=copy.deepcopy(valid)
            row=forged if len(seeds)==1 else forged['runs'][0]
            row['fes_per_node'][0]=6;row['metrics']['fes_total']+=1
            # The receipt is correctly signed, but exceeds the organizer's cap.
            reject(lambda:validate_evaluation({'receipt':forged,'signature':signature(forged,key)},policy,pub))
    print('FE_CAP_PASS before_oracle=true single_and_multi_receipts=true legacy_soft_budget_unchanged=true')

if __name__=='__main__':
    asyncio.run(test_session());test_receipts()
