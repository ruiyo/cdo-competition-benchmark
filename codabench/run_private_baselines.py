#!/usr/bin/env python3
"""Run trusted baselines against the organizer-only hidden function suite.

This command must run on the trusted Bridge host. It writes a private report
containing opaque case IDs and per-run results; never publish that report.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import statistics

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'codabench'))
from bridge import Evaluation
from build_bundle import make_submission
from multi_policy import validate_evaluation
from standard_dataset import load_private_dataset


def require(ok,message):
    if not ok:
        raise ValueError(message)


def write_private_json(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    data=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        os.write(fd,data)
    finally:
        os.close(fd)
    os.chmod(path,0o600)


def parse_algorithm(value):
    require('=' in value,'Algorithm must use NAME=SUBMISSION_DIRECTORY')
    name,path=value.split('=',1)
    require(name and path,'Algorithm must use NAME=SUBMISSION_DIRECTORY')
    return name,Path(path).resolve(strict=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--provider-dir',type=Path,required=True)
    p.add_argument('--data-dir',type=Path,required=True)
    p.add_argument('--private-key',type=Path,required=True)
    p.add_argument('--public-key',type=Path,required=True)
    p.add_argument('--work',type=Path,default=ROOT/'work')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--algorithm',action='append',type=parse_algorithm,required=True,
                   help='Repeat NAME=SUBMISSION_DIRECTORY, e.g. CCSA-DES=baselines/ccsa_des_sdk')
    a=p.parse_args()

    provider_arg=Path(a.provider_dir);data_arg=Path(a.data_dir)
    private_key_arg=Path(a.private_key);public_key_arg=Path(a.public_key)
    output_arg=Path(a.output)
    require(not provider_arg.is_symlink() and not data_arg.is_symlink() and
            not private_key_arg.is_symlink() and not public_key_arg.is_symlink() and
            not output_arg.is_symlink(),'Private paths must not be symlinks')
    provider_dir=provider_arg.resolve(strict=True)
    data_dir=data_arg.resolve(strict=True)
    private_key=private_key_arg.resolve(strict=True)
    public_key=public_key_arg.resolve(strict=True)
    output=output_arg.resolve()
    require(ROOT not in provider_dir.parents and ROOT not in data_dir.parents,
            'Private provider/data must remain outside the public repository')
    require(private_key.is_file() and private_key.stat().st_mode&0o077==0,
            'Private signing key must be owner-only')
    require(public_key.is_file(),'Public verification key is missing')
    require(ROOT not in output.parents and output!=ROOT and not output.exists(),
            'Private report must be new and outside the public repository')
    require(len(a.algorithm)>=2,'At least two baselines are required for a comparison')
    names=[name for name,_ in a.algorithm]
    require(len(names)==len(set(names)),'Duplicate baseline names')

    dataset=load_private_dataset(provider_dir,data_dir)
    args=argparse.Namespace(dataset_mode='hidden-private',private_provider_dir=provider_arg,
        private_data_dir=data_arg,plan=data_dir/'test_plan.json',work=Path(a.work).resolve(),
        key=private_key)
    evaluator=Evaluation(args)
    per_algorithm={}
    per_case={}
    for display_name,submission_dir in a.algorithm:
        manifest=json.loads((submission_dir/'submission.json').read_text(encoding='utf-8'))
        payload=make_submission(submission_dir)
        envelope=evaluator.evaluate(payload)
        aggregate=validate_evaluation(envelope,evaluator.policy,public_key)
        receipt=envelope['receipt']
        require(receipt['algorithm_id']==manifest['algorithm_id'],'Baseline identity mismatch')
        runs=[]
        for row in receipt['runs']:
            info=dataset.case_info(row['case'])
            item={'algorithm':display_name,'algorithm_id':manifest['algorithm_id'],
                  'case':row['case'],'family':info.get('family','unspecified'),
                  'nodes':info['nodes'],'seed':row['seed'],
                  'fitness':row['metrics']['fitness'],
                  'disagreement':row['metrics']['disagreement'],
                  'communication_cost_mean':row['metrics']['communication_cost_mean'],
                  'fes_total':row['metrics']['fes_total']}
            runs.append(item)
            per_case.setdefault((row['case'],row['seed']),[]).append(item)
        family_summary={}
        for family in sorted({r['family'] for r in runs}):
            group=[r for r in runs if r['family']==family]
            family_summary[family]={
                'case_count':len({r['case'] for r in group}),
                'run_count':len(group),
                'fitness_median':statistics.median(r['fitness'] for r in group),
                'fitness_mean':statistics.fmean(r['fitness'] for r in group),
                'disagreement_mean':statistics.fmean(r['disagreement'] for r in group),
                'communication_cost_mean':statistics.fmean(r['communication_cost_mean'] for r in group),
            }
        per_algorithm[display_name]={
            'algorithm_id':manifest['algorithm_id'],
            'run_count':len(runs),
            'aggregate_score_keys':sorted(aggregate),
            'family_summary':family_summary,
            'runs':runs,
        }

    comparisons=[]
    for (case,seed),items in sorted(per_case.items()):
        ordered=sorted(items,key=lambda x:(x['fitness'],x['algorithm']))
        best=ordered[0]['fitness']
        for rank,item in enumerate(ordered,1):
            comparisons.append({'case':case,'seed':seed,'algorithm':item['algorithm'],
                                'rank_within_case_seed':rank,
                                'relative_gap_to_best':(item['fitness']-best)/max(abs(best),1e-12)})
    report={
        'schema':'cdo.hidden-baseline-comparison.v1',
        'dataset':dataset.identity,
        'algorithm_count':len(per_algorithm),
        'case_count':len(evaluator.policy['cases']),
        'seeds_per_case':len(evaluator.policy['seeds']),
        'paired_runs_per_algorithm':len(evaluator.policy['cases'])*len(evaluator.policy['seeds']),
        'per_algorithm':per_algorithm,
        'within_case_seed_comparisons':comparisons,
        'cross_family_raw_fitness_aggregation':False,
        'interpretation':'Fitness is summarized within each hidden family and compared only within the same case/seed. Do not rank algorithms by a raw cross-family fitness average.',
    }
    write_private_json(output,report)
    print('PRIVATE_HIDDEN_BASELINES_PASS algorithms={} cases={} paired_runs_per_algorithm={} report_written_owner_only'.format(
        len(per_algorithm),len(evaluator.policy['cases']),len(evaluator.policy['cases'])*len(evaluator.policy['seeds'])),flush=True)


if __name__=='__main__':
    main()
