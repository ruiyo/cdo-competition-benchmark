#!/usr/bin/env python3
"""Validate an organizer-only hidden DatasetProvider without revealing its cases.

Run only on the trusted Bridge host. The output is a compact owner-only
summary and intentionally omits case IDs, seeds, objective parameters and
reference values.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'tools'
if str(TOOLS) not in sys.path:
    sys.path.insert(0,str(TOOLS))
from standard_dataset import load_private_dataset,validate_local_oracle


def require(ok,message):
    if not ok:
        raise ValueError(message)


def load_private_plan(path,dataset):
    plan=json.loads(Path(path).read_text(encoding='utf-8'))
    expected={'schema','dataset','cases','seeds','max_fes_per_node','termination','timeout_seconds'}
    require(isinstance(plan,dict) and set(plan) in (expected,expected|{'max_fes_overrun_per_node'}) and
            plan['schema']=='cdo.test-plan.v1','Invalid private test plan')
    require(plan['dataset']==dataset.identity,'Private plan dataset/version mismatch')
    if 'max_fes_overrun_per_node' in plan:
        cap=plan['max_fes_overrun_per_node'];budget=plan['max_fes_per_node']
        require(plan['termination']=='budget' and type(budget) is int and
                type(cap) is int and 0<=cap<=budget and budget+cap<2**31,
                'Invalid FE overrun cap')
    cases=plan['cases'];seeds=plan['seeds']
    require(isinstance(cases,list) and 1<=len(cases)<=32 and
            all(isinstance(c,str) and c for c in cases) and len(set(cases))==len(cases),
            'Invalid private case list')
    for case in cases:
        dataset.case_info(case)
    require(isinstance(seeds,list) and 1<=len(seeds)<=3 and
            all(type(seed) is int and 0<=seed<2**64 for seed in seeds) and
            len(set(seeds))==len(seeds),'Invalid private seed list')
    require(type(plan['max_fes_per_node']) is int and 0<plan['max_fes_per_node']<2**31 and
            plan['termination'] in ('natural','budget') and
            type(plan['timeout_seconds']) is int and plan['timeout_seconds']>0,
            'Invalid private budget or timeout')
    return plan


def write_private_json(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    data=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    try:
        os.write(fd,data)
    finally:
        os.close(fd)
    os.chmod(path,0o600)


def validate(provider_dir:Path,data_dir:Path,strict_first_suite=False):
    dataset=load_private_dataset(provider_dir,data_dir)
    catalog=dataset.public_catalog()
    require(set(catalog)=={'schema','dataset','track'} and
            catalog['schema']=='cdo.dataset.v1' and
            catalog['dataset']==dataset.identity and
            catalog['track']=='hidden-private',
            'Private provider public catalog is not opaque')
    forbidden={'cases','functions','seeds','parameters','matrices','optima','instances'}
    require(not (forbidden & set(catalog)),'Private provider catalog exposes test metadata')

    plan=load_private_plan(Path(data_dir)/'test_plan.json',dataset)
    nodes=json.loads((Path(data_dir)/'nodes.json').read_text(encoding='utf-8'))
    require(set(nodes)==set(plan['cases']),'Private node map and plan differ')
    require(len(plan['cases'])==len(set(plan['cases'])),'Duplicate private cases')
    family_counts={}
    node_counts={}
    signatures=[]
    for index,case in enumerate(plan['cases']):
        info=dataset.case_info(case)
        require(info.get('id')==case,'Private case identity mismatch')
        require(type(info.get('nodes')) is int and type(info.get('dimension')) is int,
                'Invalid private case dimensions')
        require(nodes[case]==info['nodes'],'Private node count mismatch')
        oracle=validate_local_oracle(dataset.create_local_oracle(case),info)
        n,d=oracle.n,oracle.d
        family=info.get('family','unspecified')
        family_counts[family]=family_counts.get(family,0)+1
        node_counts[n]=node_counts.get(n,0)+1
        rng=np.random.default_rng(20261209+index)
        points=rng.uniform(oracle.bounds[0],oracle.bounds[1],size=(4,d))
        selected=sorted(set((0,n//2,n-1)))
        for node in selected:
            values=oracle.evaluate(node,points)
            again=oracle.evaluate(node,points)
            require(len(values)==len(points) and
                    all(type(v) in (int,float) and np.isfinite(v) for v in values),
                    'Invalid local objective values')
            require(values==again,'Hidden local oracle is not deterministic')
        final=rng.uniform(oracle.bounds[0],oracle.bounds[1],size=(n,d))
        score=dataset.score_solutions(case,final)
        score_again=dataset.score_solutions(case,final)
        require(isinstance(score,dict) and set(score)=={'fitness','global_mean_local','disagreement'},
                'Invalid independent hidden scorer fields')
        require(all(type(v) in (int,float) and np.isfinite(v) for v in score.values()) and
                score['disagreement']>=0,'Invalid independent hidden scores')
        require(score==score_again,'Hidden scorer is not deterministic')
        signatures.append((round(float(score['fitness']),10),round(float(score['disagreement']),10)))

    require(len(signatures)==len(plan['cases']),'Not all hidden cases were checked')
    if strict_first_suite:
        require(len(plan['cases'])==32 and len(plan['seeds'])==2,
                'Hidden suite must contain 32 cases and two paired seeds')
        require(family_counts=={'single_function':12,'hybrid_composition':8,
                                'heterogeneous':8,'extension':4},
                'Hidden suite family composition mismatch')
        require(node_counts=={20:10,40:12,81:10},
                'Hidden suite node-count distribution mismatch')
        require(all(dataset.case_info(case)['dimension']==100 for case in plan['cases']),
                'Hidden suite must use 100 dimensions')
        require(plan['max_fes_per_node']==2000 and plan['timeout_seconds']==240,
                'Hidden suite manifest budget/timeout mismatch')

    return {
        'schema':'cdo.private-dataset-validation.v1',
        'status':'pass',
        'dataset':dataset.identity,
        'case_count':len(plan['cases']),
        'seeds_per_case':len(plan['seeds']),
        'paired_runs':len(plan['cases'])*len(plan['seeds']),
        'dimension_min':min(dataset.case_info(c)['dimension'] for c in plan['cases']),
        'dimension_max':max(dataset.case_info(c)['dimension'] for c in plan['cases']),
        'node_count_histogram':{str(k):node_counts[k] for k in sorted(node_counts)},
        'family_case_counts':family_counts,
        'local_oracle_finite_and_deterministic':True,
        'graph_reciprocal_connected_and_bounded':True,
        'independent_scorer_finite_and_deterministic':True,
        'public_catalog_opaque':True,
        'case_ids_and_seeds_omitted':True,
        'objective_parameters_and_reference_values_omitted':True,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--provider-dir',type=Path,required=True)
    p.add_argument('--data-dir',type=Path,required=True)
    p.add_argument('--output',type=Path)
    p.add_argument('--require-first-suite',action='store_true')
    a=p.parse_args()
    report=validate(a.provider_dir,a.data_dir,a.require_first_suite)
    output=a.output or (a.data_dir/'validation.json')
    output=Path(output).resolve()
    require(ROOT not in output.parents and output!=ROOT,
            'Validation report must remain outside the public repository')
    write_private_json(output,report)
    print('PRIVATE_DATASET_VALIDATION_PASS cases={} seeds_per_case={} paired_runs={}'.format(
        report['case_count'],report['seeds_per_case'],report['paired_runs']),flush=True)


if __name__=='__main__':
    main()
