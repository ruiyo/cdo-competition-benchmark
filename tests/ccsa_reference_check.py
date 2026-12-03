#!/usr/bin/env python3
"""Replay the actual archived v3 reference on a shared, round-aligned plan.

The historical runner used a centralized RNG and global logging. Replace only
the experiment harness with a test fixture that supplies the same node RNG
streams, original contest graph/oracle and round-aligned FE budget as the SDK.
Do not run or expose this reference inside a participant container.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import sys
import types
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from standard_dataset import Legacy2025Dataset
from agent_protocol import seed_for
from competition import load_plan
from common import write_json

REFERENCE=ROOT/'baselines/reference/ccsa_des_v3.py'
REFERENCE_SHA256='b756b47a262a15baada15aafbcae6814e9268fe853aff15b0e64b8305ad64acc'

class ReplayEnvironment:
    def __init__(self,oracle,budget):
        self.oracle=oracle
        self.n_nodes,self.dim=oracle.n,oracle.d
        self.lb,self.ub=oracle.bounds
        self.max_fes_per_node=budget
        self.fes=np.zeros(oracle.n,dtype=int)
        self.mix_matrix=oracle.W.copy()
        self.connect_matrix=(oracle.W>0).astype(int)
        np.fill_diagonal(self.connect_matrix,1)
    def clip(self,x): return np.clip(x,self.lb,self.ub)
    def mask_delta(self,i,x): return x
    def can_evaluate(self,i,count): return self.fes[i]+count<=self.max_fes_per_node
    def eval_local(self,i,x):
        a=np.asarray(x)
        points=a if a.ndim==2 else a[None,:]
        assert self.can_evaluate(i,len(points))
        result=self.oracle.evaluate(i,points.tolist())
        self.fes[i]+=len(points)
        return np.asarray(result) if a.ndim==2 else result[0]
    def exhausted(self): return bool(np.all(self.fes>=self.max_fes_per_node))

class NodeStreams:
    def __init__(self,seed,n,interval):
        self.streams=[np.random.RandomState(seed_for(seed,i)&0xffffffff) for i in range(n)]
        self.interval=interval
        self.n=n
        self.calls=0
    def normal(self,*,size):
        i=(self.calls//self.interval)%self.n
        self.calls+=1
        return self.streams[i].normal(size=size)

def install(name,**attrs):
    mod=types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name]=mod
    return mod

def load_reference(env,seed):
    assert hashlib.sha256(REFERENCE.read_bytes()).hexdigest()==REFERENCE_SHA256
    for pkg in ('recovered','recovered.algorithms','recovered.core'):
        install(pkg,__path__=[])
    install('recovered.algorithms.base',DistributedOptimizer=object)
    install('recovered.core.problem',DistributedProblemAdapter=lambda problem:env)
    install('recovered.core.metrics',consensus_error=lambda x:0,record_metrics=lambda *a,**kw:kw)
    install('recovered.core.result',RunResult=types.SimpleNamespace)
    install('recovered.core.communication',communication_event_rows=lambda *a,**kw:[])
    name='recovered.algorithms.ccsa_des'
    spec=importlib.util.spec_from_file_location(name,REFERENCE)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    streams=NodeStreams(seed,env.n_nodes,5)
    class NumpyProxy:
        random=types.SimpleNamespace(RandomState=lambda ignored:streams)
        def __getattr__(self,name): return getattr(np,name)
    mod.np=NumpyProxy()
    return mod,streams

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dataset',type=Path,required=True)
    p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--runs',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    ds=Legacy2025Dataset(a.dataset)
    plan=load_plan(a.plan,ds)
    budget=plan['max_fes_per_node']
    assert budget%172==0 and plan['termination']=='budget'
    rows=[]
    for case in plan['cases']:
        for seed in plan['seeds']:
            env=ReplayEnvironment(ds.create_local_oracle(case),budget)
            ref,streams=load_reference(env,seed)
            cfg=ref.CCSADESConfig.paper_like()
            assert cfg.termination_mode=='budget'
            expected=ref.CCSA_DES(cfg).run(None,seed).final_solutions
            actual=np.loadtxt(a.runs/f'{case}_{seed}.csv',delimiter=',',ndmin=2)
            assert streams.calls==env.n_nodes*(budget//172)*5
            assert np.all(env.fes==budget)
            # Different summation orders in neighborhood mixing may cause
            # roundoff; use a tight mixed tolerance on the actual node states.
            np.testing.assert_allclose(actual,expected,rtol=5e-5,atol=1e-10)
            r={'case':case,'seed':seed,'nodes':env.n_nodes,'fes_per_node':budget,
               'max_absolute_solution_difference':float(np.max(np.abs(actual-expected))),
               'reference_metrics':ds.score_solutions(case,expected),
               'sdk_metrics':ds.score_solutions(case,actual)}
            rows.append(r);print('CCSA_REFERENCE_PASS',r,flush=True)
    write_json(a.output,{'status':'pass','reference_sha256':REFERENCE_SHA256,
                         'cases':len(rows),'comparison':'same per-node RNG streams and aligned round budget',
                         'author_original_verified':False,'runs':rows})
if __name__=='__main__':main()
