#!/usr/bin/env python3
"""A resource gate for one new formal baseline shard, not a scientific result."""
import argparse
import json
import os
from pathlib import Path
from ranking_core import require
from ranking_study import read,write

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--report',type=Path,required=True);p.add_argument('--case',required=True);p.add_argument('--seed',type=int,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--limit-seconds',type=int,default=14400)
    a=p.parse_args()
    r=read(a.report/f'{a.case}_{a.seed}.evaluation.json')
    q=read(a.report/f'{a.case}_{a.seed}.profile.json')
    s=read(a.report/'summary.json')
    plan=read(a.report/'test_plan.json')
    provenance=read(a.report/'provenance.json')
    require(s['status']=='pass' and provenance['runner_exit_code']==0 and r['status']==q['status']=='pass','Stage failed')
    require(plan['cases']==[a.case] and plan['seeds']==[a.seed] and plan['termination']=='budget' and plan['max_fes_per_node']==100000,'Wrong gate stage')
    require(s['backend']=='docker' and s['channel']=='unix' and s['transport']=='binary','Wrong runtime')
    n=len(r['fes_per_node'])
    require(n==q['nodes'] and min(r['fes_per_node'])>=100000 and r['fes_total']==q['fes_total']==sum(r['fes_per_node']) and q['wall_seconds']>0,'Invalid gate counters')
    throughput=r['fes_total']/q['wall_seconds']
    seconds=3000000*n/throughput
    advance=1.5*seconds<=a.limit_seconds
    result={'status':'pass','algorithm_id':s['algorithm_id'],'case':a.case,'seed':a.seed,'actual_fes_total':r['fes_total'],
            'wall_seconds':q['wall_seconds'],'aggregate_fes_per_second':throughput,
            'projected_formal_seconds':seconds,'safety_multiplier':1.5,'limit_seconds':a.limit_seconds,
            'advance':advance,'formal_budget_tested':False}
    write(a.output,result);print('FORMAL_SHARD_GATE',json.dumps(result),flush=True)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('advance='+str(advance).lower()+'\n')
if __name__=='__main__':main()
