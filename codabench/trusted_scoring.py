#!/usr/bin/env python3
"""Re-evaluate final node solutions; do not run the submission in scoring."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from trusted_runtime import ROOT,TRUST,dataset_and_plan,require
from competition import read_json,evaluate
from common import write_json

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,default=Path('/app/input/res'))
    p.add_argument('--output',type=Path,default=Path('/app/output'))
    a=p.parse_args()
    ds,plan=dataset_and_plan()
    root=a.input/'evaluation'
    summary=read_json(root/'summary.json')
    require(summary['schema']=='cdo.hosted-development.v1' and summary['status']=='pass' and summary['trust_model']==TRUST,'Optimization did not complete')
    require(read_json(root/'plan.json')==plan and summary['dataset']==ds.identity,'Plan or dataset mismatch')
    case,seed=plan['cases'][0],plan['seeds'][0]
    require(summary['case']==case and summary['seed']==seed and summary['budget_per_node']==plan['max_fes_per_node'],'Run identity mismatch')
    native=read_json(root/'native.json')
    r=evaluate(ds,plan,case,seed,native,root/'solutions.csv')
    original=read_json(root/'evaluation.json')
    for k,v in r.items():
        if k=='metrics':
            require(set(original[k])==set(v) and all(math.isclose(original[k][m],x,rel_tol=1e-8,abs_tol=1e-6) for m,x in v.items()),'Independent metric mismatch')
        else: require(original.get(k)==v,'Evaluation mismatch: '+k)
    scores={'fitness':r['metrics']['fitness'],'disagreement':r['metrics']['disagreement'],
            'communication_cost_mean':r['communication_cost_mean'],'fes_total':r['fes_total'],
            'fes_min':min(r['fes_per_node']),'fes_max':max(r['fes_per_node']),
            'elapsed_seconds':r['elapsed_seconds']}
    require(scores['fes_min']>=plan['max_fes_per_node'],'Incomplete budget')
    require(not (a.output/'scores.json').exists(),'Use fresh scoring output')
    a.output.mkdir(parents=True,exist_ok=True)
    write_json(a.output/'optimization_report.json',{'status':'pass','summary':summary,'scores':scores,
               'evaluation':r,'plan':plan,'formal_budget_completed':plan['max_fes_per_node']==3000000,
               'trust_model':TRUST,'public_security_certified':False})
    write_json(a.output/'scores.json',scores)
    print('CDO_HOSTED_SCORING_PASS',json.dumps(scores),flush=True)

if __name__=='__main__':main()
