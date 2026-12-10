#!/usr/bin/env python3
"""Service-side protocol negative/positive checks and native oracle comparison."""
from __future__ import annotations
import argparse
import asyncio
import csv
import math
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from agent_protocol import Session, LegacyLocalOracle, API
from standard_dataset import Legacy2025Dataset

class FakeOracle:
    n=4
    d=2
    W=np.array([[.5,.5,0,0],[.5,0,.5,0],[0,.5,0,.5],[0,0,.5,.5]])
    bounds=(-10,10)
    def neighbor_weights(self,i):
        return {j:float(self.W[i,j]) for j in range(self.n) if j!=i and self.W[i,j]>0}
    def evaluate(self,i,points):
        return [sum(x)+i for x in points]

async def protocol():
    s=Session(FakeOracle(),2026,3,'natural')
    async def call(i,op,**kw):
        return await s.request(i,{'id':1,'op':op,**kw},128)
    async def reject(i,op,**kw):
        try: await call(i,op,**kw)
        except ValueError: return
        raise AssertionError('Forbidden operation accepted: '+op)
    for i in range(4):
        m=await call(i,'hello')
        assert m['api']==API and m['node_id']==i and m['seed']!=0
        assert not {'case','global_topology','objective','rotation','shift'} & set(m)
    await reject(0,'hello')
    await reject(0,'evaluate',points=[[0,0]],node_id=1)
    await reject(0,'global_evaluate',points=[[0,0]])
    await reject(0,'evaluate',points=[[0,0,0]])
    await reject(0,'evaluate',points=[[0,float('nan')]])
    await reject(0,'evaluate',points=[[0,11]])
    await reject(0,'send_vectors',peer=2,tag=0,vectors=[[1,2]])
    await reject(0,'send_vectors',peer=1,tag=0,vectors=[[1,2]],population_count=0)
    await reject(0,'send_scalar',peer=1,tag=0,value=1,sender=3)
    await reject(0,'receive',peer=2,tag=0,block=False)
    await reject(0,'finish',x=[0,0])
    assert s.fes==[0]*4 and s.events==[0]*4
    r=await call(0,'evaluate',points=[[1,2],[3,4],[0,0],[1,1]])
    assert r['values']==[3,7,0,2] and r['fes']==4 and r['budget_reached']
    r=await call(0,'send_vectors',peer=1,tag=42,vectors=[[1,2],[3,4]])
    assert r['sent_events']==1 and r['sent_individuals']==2
    await call(0,'send_scalar',peer=1,tag=43,value=5)
    assert (await call(1,'receive',peer=0,tag=99,block=False))['message'] is None
    r=await call(1,'receive',peer=0,tag=42,block=True)
    assert r['message']['sender']==0 and len(r['message']['vectors'])==2
    r=await call(1,'receive',peer=0,tag=43,block=True)
    assert r['message']['kind']=='scalar' and r['message']['value']==5
    assert s.events[0]==2 and s.population[0]==2
    audit=s.profile['communication_audit']
    assert audit['schema']=='cdo.communication-audit.v1'
    assert audit['events']==2 and audit['events_per_sender']==[2,0,0,0]
    assert audit['chain_sha256']!='0'*64
    assert audit['chain_sha256_per_sender'][0]!='0'*64
    assert audit['chain_sha256_per_sender'][1:] == ['0'*64]*3
    assert audit['events_per_receiver']==[0,2,0,0]
    assert audit['unique_outbound_peers_per_sender']==[1,0,0,0]
    assert audit['unique_inbound_senders_per_receiver']==[0,1,0,0]
    assert audit['max_sender_event_share']==audit['max_receiver_event_share']==1.0
    assert audit['sender_event_hhi']==audit['receiver_event_hhi']==1.0
    assert abs(audit['max_sender_peer_coverage']-1/3)<1e-12
    assert abs(audit['max_receiver_source_coverage']-1/3)<1e-12
    assert not audit['centralization_review_required']
    pending=asyncio.create_task(call(1,'receive',peer=0,tag=99,block=True))
    await asyncio.sleep(0)
    assert not pending.done()
    await call(0,'finish',x=[0,0])
    assert (await asyncio.wait_for(pending,1))=={'message':None,'closed':True}
    assert not (await call(1,'send_scalar',peer=0,tag=2,value=1))['delivered']
    await reject(0,'status')
    b=Session(FakeOracle(),2026,3,'budget')
    await b.request(0,{'id':1,'op':'hello'},100)
    await b.request(0,{'id':2,'op':'evaluate','points':[[0,0]]},100)
    try: await b.request(0,{'id':3,'op':'finish','x':[0,0]},100)
    except ValueError: pass
    else: raise AssertionError('Budget early stop accepted')
    class StarOracle(FakeOracle):
        W=np.array([[0,1,1,1],[1,0,0,0],[1,0,0,0],[1,0,0,0]],dtype=float)
        def neighbor_weights(self,node):
            return {j:float(self.W[node,j]) for j in range(self.n) if j!=node and self.W[node,j]>0}
    async def star_session(sender_hub):
        star=Session(StarOracle(),2026,3,'natural')
        ids=[0]*star.n
        async def star_call(i,op,**kw):
            ids[i]+=1
            return await star.request(i,{'id':ids[i],'op':op,**kw},128)
        for i in range(star.n): await star_call(i,'hello')
        if sender_hub:
            for j in range(1,star.n): await star_call(0,'send_scalar',peer=j,tag=7,value=0)
            for j in range(1,star.n): await star_call(j,'receive',peer=0,tag=7,block=False)
        else:
            for j in range(1,star.n): await star_call(j,'send_scalar',peer=0,tag=7,value=j)
            for j in range(1,star.n): await star_call(0,'receive',peer=j,tag=7,block=False)
        return star.profile['communication_audit']
    receiver_hub=await star_session(False)
    assert receiver_hub['events']==3 and receiver_hub['events_per_receiver']==[3,0,0,0]
    assert receiver_hub['unique_inbound_senders_per_receiver']==[3,0,0,0]
    assert receiver_hub['max_receiver_source_coverage']==1.0 and receiver_hub['max_receiver_event_share']==1.0
    assert receiver_hub['centralization_review_required']
    assert receiver_hub['centralization_review_reasons']==['receiver_hub:0']
    sender_hub=await star_session(True)
    assert sender_hub['events_per_sender']==[3,0,0,0]
    assert sender_hub['unique_outbound_peers_per_sender']==[3,0,0,0]
    assert sender_hub['centralization_review_required']
    assert sender_hub['centralization_review_reasons']==['sender_hub:0']
    print('PROTOCOL_PASS: identity, locality, accounting, hash audit, hub review and budget')

async def consensus_termination():
    s=Session(FakeOracle(),2026,100,'consensus_or_budget',100,1e-3,3)
    ids=[0]*s.n
    async def call(i,op,**kw):
        ids[i]+=1
        return await s.request(i,{'id':ids[i],'op':op,**kw},128)
    for i in range(s.n):
        await call(i,'hello')
        await call(i,'evaluate',points=[[0.0,0.0]])
    for round_id in (1,2):
        results=await asyncio.gather(*[
            call(i,'consensus_check',x=[0.0,0.0],round=round_id)
            for i in range(s.n)])
        assert all(x=={'stop':False} for x in results)
    results=await asyncio.gather(*[
        call(i,'consensus_check',x=[0.0,0.0],round=3)
        for i in range(s.n)])
    assert all(x=={'stop':True} for x in results)
    assert s.consensus_stop and s.consensus_stop_round==3
    assert s.consensus_stable_checks==3 and s.consensus_last_error==0.0
    try:
        await call(0,'evaluate',points=[[0.0,0.0]])
    except ValueError:
        pass
    else:
        raise AssertionError('Evaluation accepted after global stop')
    for i in range(s.n): await call(i,'finish',x=[0.0,0.0])
    assert s.termination_reason=='consensus'

    t=Session(FakeOracle(),2026,100,'consensus_or_budget',100,1e-3,3)
    ids=[0]*t.n
    async def tcall(i,op,**kw):
        ids[i]+=1
        return await t.request(i,{'id':ids[i],'op':op,**kw},128)
    for i in range(t.n):
        await tcall(i,'hello')
        await tcall(i,'evaluate',points=[[0.0,0.0]])
    for round_id in (1,2,3,4):
        xs=[[0.0,0.0] for _ in range(t.n)]
        if round_id==2: xs[-1]=[1.0,0.0]
        results=await asyncio.gather(*[
            tcall(i,'consensus_check',x=xs[i],round=round_id)
            for i in range(t.n)])
        assert not any(x['stop'] for x in results)
    assert t.consensus_stable_checks==2 and not t.consensus_stop
    results=await asyncio.gather(*[
        tcall(i,'consensus_check',x=[0.0,0.0],round=5)
        for i in range(t.n)])
    assert all(x['stop'] for x in results)

    b=Session(FakeOracle(),2026,2,'consensus_or_budget',2,1e-3,3)
    ids=[0]*b.n
    async def bcall(i,op,**kw):
        ids[i]+=1
        return await b.request(i,{'id':ids[i],'op':op,**kw},128)
    for i in range(b.n):
        await bcall(i,'hello')
        await bcall(i,'evaluate',points=[[0.0,0.0],[0.0,0.0]])
    for i in range(b.n): await bcall(i,'finish',x=[0.0,0.0])
    assert b.termination_reason=='budget'

    c=Session(FakeOracle(),2026,1,'consensus_or_budget',1,1e-3,3)
    ids=[0]*c.n
    async def ccall(i,op,**kw):
        ids[i]+=1
        return await c.request(i,{'id':ids[i],'op':op,**kw},128)
    for i in range(c.n):
        await ccall(i,'hello')
        await ccall(i,'evaluate',points=[[0.0,0.0]])
    pending=[asyncio.create_task(ccall(i,'consensus_check',x=[0.0,0.0],round=1))
             for i in range(c.n-1)]
    await asyncio.sleep(0)
    await ccall(c.n-1,'finish',x=[0.0,0.0])
    assert all(x=={'stop':False} for x in await asyncio.wait_for(asyncio.gather(*pending),1))
    for i in range(c.n-1): await ccall(i,'finish',x=[0.0,0.0])
    assert c.termination_reason=='budget'
    # The same mean error passes the old gate but must not pass the
    # formal node-sum gate (four nodes at distance 0.0005 each).
    u=Session(FakeOracle(),2026,100,'consensus_or_budget',100,1e-3,3,'sum')
    async def ucall(i,op,**kw):
        return await u.request(i,{'id':1,'op':op,**kw},128)
    for i in range(u.n):
        await ucall(i,'hello')
        await ucall(i,'evaluate',points=[[0.0,0.0]])
    for r in (1,2,3):
        results=await asyncio.gather(*[
            ucall(i,'consensus_check',x=[0.0005 if i%2==0 else -0.0005,0.0],round=r)
            for i in range(u.n)])
        assert not any(x['stop'] for x in results)
    assert u.consensus_stable_checks==0
    for r in (4,5,6):
        results=await asyncio.gather(*[
            ucall(i,'consensus_check',x=[0.0001 if i%2==0 else -0.0001,0.0],round=r)
            for i in range(u.n)])
        assert all(x['stop']==(r==6) for x in results)
    assert u.consensus_stop_round==6
    for i in range(u.n):
        await ucall(i,'finish',x=[0.0001 if i%2==0 else -0.0001,0.0])
    print('CONSENSUS_TERMINATION_PASS stable_window=true budget_fallback=true barrier_release=true strict_sum_gate=true post_stop_rejected=true')

def native_check(dataset,file):
    cache={};error=0;count=0
    with file.open() as f:
        for case,k,node,actual in csv.reader(f):
            k,node,actual=int(k),int(node),float(actual)
            if case not in cache: cache[case]=LegacyLocalOracle(dataset,case)
            o=cache[case]
            x=[0.0]*o.d if k==0 else [80*math.sin(j*1.23+.3) for j in range(o.d)] if k==1 else [o.bounds[0]]*o.d
            got=o.evaluate(node,[x])[0]
            rel=abs(actual-got)/max(1.0,abs(actual))
            error=max(error,rel);count+=1
            assert rel<1e-8,(case,k,node,actual,got)
    assert count==(20+40+81+40+40)*3,count
    print(f'NATIVE_LOCAL_ORACLE_PASS: {count} evaluations, max relative error {error:.3e}')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--native-csv',type=Path);p.add_argument('--dataset',type=Path)
    a=p.parse_args();asyncio.run(protocol());asyncio.run(consensus_termination())
    if a.native_csv: native_check(Legacy2025Dataset(a.dataset),a.native_csv)
