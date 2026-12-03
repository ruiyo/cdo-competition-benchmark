#!/usr/bin/env python3
"""Verify measured budget stages and conservatively gate larger runs."""
import argparse
import json
import os
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--budget',type=int,required=True)
    p.add_argument('--next-budget',type=int,default=0)
    p.add_argument('--projected-limit-seconds',type=int,default=0)
    p.add_argument('--require-channel',choices=('stdio','unix'),default='stdio')
    a=p.parse_args()
    summary=json.loads((a.root/'summary.json').read_text())
    record=json.loads((a.root/'F1_2026.evaluation.json').read_text())
    prof=json.loads((a.root/'F1_2026.profile.json').read_text())
    expected=((a.budget+171)//172)*172
    assert summary['status']=='pass' and summary['backend']=='docker' and summary['transport']=='binary'
    assert summary['channel']==prof['channel']==a.require_channel
    assert record['status']=='pass' and record['fes_per_node']==[expected]*20
    assert prof['status']=='pass' and prof['transport']=='binary' and prof['budget']==a.budget
    assert prof['fes_total']==20*expected and prof['wall_seconds']>0
    throughput=prof['fes_total']/prof['wall_seconds']
    projected=20*a.next_budget/throughput if a.next_budget else None
    advance=bool(projected is not None and 1.5*projected<=a.projected_limit_seconds)
    report={'status':'pass','budget_per_node':a.budget,'actual_fes_per_node':expected,
            'nodes':20,'case':'F1','seed':2026,'transport':'binary','channel':a.require_channel,
            'wall_seconds':prof['wall_seconds'],'aggregate_fes_per_second':throughput,
            'wire_bytes':prof['request_bytes']+prof['response_bytes'],
            'next_budget':a.next_budget or None,'illustrative_next_seconds':projected,
            'projected_limit_seconds':a.projected_limit_seconds or None,
            'advance':advance,'formal_budget_tested':a.budget==3000000,
            'scope':'single CCSA-DES reconstruction; not full competition feasibility'}
    (a.root/'budget_gate.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print('BUDGET_STAGE',json.dumps(report),flush=True)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f: f.write('advance='+str(advance).lower()+'\n')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
            f.write(f"### Budget {a.budget:,} FEs/node: PASS\nActual: {expected:,} FEs/node; {prof['wall_seconds']:.2f}s; {throughput:.1f} FE/s.\n\n")
            if a.next_budget: f.write(f"Next stage {a.next_budget:,}: {'eligible' if advance else 'not eligible'} under conservative runtime gate.\n")
if __name__=='__main__':main()
