#!/usr/bin/env python3
"""Deterministic scheduler contract checks, with synthetic signed receipts."""
from __future__ import annotations
import argparse
import asyncio
import json
from pathlib import Path
import tempfile
import threading
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'codabench'),str(ROOT/'tools')]
from contract import canonical,digest,signature
from multi_policy import make_policy,ordered_pairs,validate_evaluation
from pair_scheduler import ScheduledEvaluation
from test_dual_bundle import keypair,signed_fixture

class Dataset:
    def case_info(self,case):
        return {'nodes':8}

class State:
    def __init__(self):
        self.lock=threading.Lock()
        self.active=0
        self.peak=0
        self.calls=[]
        self.fail=None
        self.barrier=None
        self.identity={'fixture':'v1'}
        self.residual=False

class Worker:
    def __init__(self,plan,key,state):
        self.args=argparse.Namespace(key=key)
        self.plan=plan
        self.dataset=Dataset()
        self.policy=make_policy(plan,{c:8 for c in plan['cases']})
        self.state=state

    def evaluate(self,data,stop):
        pair=(self.plan['cases'][0],self.plan['seeds'][0])
        state=self.state
        with state.lock:
            state.active+=8
            state.peak=max(state.peak,state.active)
            state.calls.append(pair)
        try:
            if state.barrier is not None:
                state.barrier.wait(timeout=10)
            stop.check()
            if pair==state.fail:
                raise ValueError('Synthetic pair failure')
            assert len(self.resource_labels)==2
            envelope=signed_fixture(self.policy,self.args.key)
            receipt=envelope['receipt']
            receipt['submission_sha256']=digest(data)
            return {'receipt':receipt,'signature':signature(receipt,self.args.key)}
        finally:
            with state.lock: state.active-=8

def reject(fn,kind=ValueError):
    try: fn()
    except kind: return
    raise AssertionError('Invalid scheduler operation accepted')

def main():
    with tempfile.TemporaryDirectory(prefix='cdo-scheduler-contract-') as tmp:
        root=Path(tmp);key,pub=keypair(root,'bridge')
        plan={'schema':'cdo.test-plan.v1','dataset':{'id':'cdo-hidden-fixture','version':'synthetic'},
              'cases':['X','Y'],'seeds':[1,2],'max_fes_per_node':40,
              'max_fes_overrun_per_node':0,'termination':'budget','timeout_seconds':30}
        data=b'synthetic-submission'
        def scheduler(state,name,workers,slots):
            factory=lambda:Worker(plan,key,state)
            return ScheduledEvaluation(factory(),factory,root/name,workers,slots,
                        identity_fn=lambda:dict(state.identity),
                        residual_fn=lambda label:state.residual and label.startswith('cdo.pair='))
        state=State()
        reject(lambda:scheduler(state,'too-small',2,7))
        parallel=scheduler(state,'parallel',2,16)
        try:
            state.barrier=threading.Barrier(2)
            envelope=parallel.evaluate(data)
            state.barrier=None
            assert state.peak==16 and len(state.calls)==4
            assert [(r['case'],r['seed']) for r in envelope['receipt']['runs']]==ordered_pairs(parallel.policy)
            assert validate_evaluation(envelope,parallel.policy,pub)==envelope['receipt']['scores']
            assert parallel.evaluate(data)==envelope and len(state.calls)==4
            reject(lambda:parallel.verify_cached(envelope,digest(b'wrong-submission')))
            state.identity={'fixture':'v2'}
            reject(lambda:parallel.verify_cached(envelope,digest(data)))
        finally: parallel.close()
        # A changed immutable snapshot starts a fresh cache namespace.
        changed=scheduler(state,'parallel',1,8)
        try:
            changed.evaluate(data)
            assert len(state.calls)==8
        finally: changed.close()
        # Sequential injected failure leaves the first successful pair only.
        resumed=State();resumed.fail=('X',2)
        first=scheduler(resumed,'resume',1,8)
        try:
            reject(lambda:first.evaluate(data))
            assert resumed.calls==[('X',1),('X',2)]
            paths=list(first.directory.glob('*.json'))
            assert len(paths)==1
            before=paths[0].read_bytes()
        finally:first.close()
        resumed.fail=None
        second=scheduler(resumed,'resume',1,8)
        try:
            result=second.evaluate(data)
            assert resumed.calls==[('X',1),('X',2),('X',2),('Y',1),('Y',2)]
            assert paths[0].read_bytes()==before
            assert len(result['receipt']['runs'])==4
            assert resumed.peak==8
            cancel=threading.Event();cancel.set()
            reject(lambda:second.evaluate(b'another-submission',cancel),asyncio.CancelledError)
            bad=json.loads(before);bad['receipt']['metrics']['fitness']+=1
            paths[0].write_bytes(canonical(bad)+b'\n')
            reject(lambda:second.evaluate(data))
        finally: second.close()
        # Residual containers prevent checkpoint publication and further work.
        dirty=State()
        broken=scheduler(dirty,'dirty',1,8)
        try:
            dirty.residual=True
            reject(lambda:broken.evaluate(data))
            assert broken.poisoned.is_set()
            assert not list(broken.directory.glob('*.json'))
            reject(lambda:broken.evaluate(data))
        finally:broken.close()
    print('PAIR_SCHEDULER_CONTRACT_PASS bounded_slots=true signed_resume=true tamper_rejected=true residual_fail_closed=true')

if __name__=='__main__': main()
