#!/usr/bin/env python3
"""Capacity and stage gates use observations, not invented results."""
import copy
from pathlib import Path
import sys
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'codabench')]
from run_scale_study import host_admission,gate,consistent,GIB

def main():
    assert host_admission(8*GIB,8*GIB,162)['admitted_agent_slots']==48
    assert host_admission(32*GIB,32*GIB,162)['admitted_agent_slots']==162
    assert host_admission(GIB,8*GIB,162)['admitted_agent_slots']==0
    assert host_admission(32*GIB,8*GIB,162)['admitted_agent_slots']==48
    p={'status':'pass','wall_seconds':100.,'actual_fes_per_node_range':[100100,100100]}
    ok,reason,t=gate(p,1000000,3000,1800)
    assert ok and reason is None and 1400<t<1500
    assert gate(p,1000000,3000,1000)[1]=='projected_timeout'
    assert gate(p,1000000,2000,1800)[1]=='study_wall_limit'
    a={'case':'X','seed':1,'fes_per_node':[40,40],'communication_events_total':2,
       'communicated_population_total':0,
       'metrics':{'fitness':10.,'disagreement':.01,'communication_cost_mean':1.,'fes_total':80},
       'communication_audit':{'chain_sha256':'a'}}
    b=copy.deepcopy(a);b['communication_audit']['chain_sha256']='b'
    assert consistent(a,b)
    b['fes_per_node']=[41,39]
    assert not consistent(a,b)
    b=copy.deepcopy(a);b['metrics']['fitness']=11.
    assert not consistent(a,b)
    print('SCALE_STUDY_CONTRACT_PASS capacity_gate=true timeout_gate=true matched_counts=true')

if __name__=='__main__':main()
