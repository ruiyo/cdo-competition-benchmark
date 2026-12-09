#!/usr/bin/env python3
"""Run trusted baselines against the organizer-only hidden function suite.

This command must run on the trusted Bridge host. It writes a private report
containing opaque case IDs and per-run results; never publish that report.
"""
from __future__ import annotations
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import statistics
import subprocess
import stat
import math
import tempfile
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'codabench'))
from bridge import Evaluation
from build_bundle import make_inner_submission
from multi_policy import validate_evaluation,make_policy,ordered_pairs,aggregate as aggregate_rows,ROW_FIELDS,CONSENSUS_ROW_FIELDS
from contract import digest,canonical,read_json,MAX_RECEIPT,signature
from rpc_competition import IMAGES
from ranking_core import validate_study,build_reference,policy,rank as rank_studies,paired_diagnostics
from standard_dataset import load_private_dataset
from hidden_ranking import quality_reference,quality_rank


def require(ok,message):
    if not ok:
        raise ValueError(message)


def write_private_json(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    data=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
    # Publish a complete, owner-only receipt atomically, never overwrite.
    fd,tmp=tempfile.mkstemp(prefix='.pending-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.link(tmp,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        os.unlink(tmp)


def private_directory(path):
    path=Path(path)
    require(not path.is_symlink(),'Checkpoint directory must not be a symlink')
    path.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=path.resolve(strict=True)
    require(ROOT not in path.parents and path!=ROOT and
            stat.S_IMODE(path.stat().st_mode)&0o077==0,
            'Checkpoint directory must be private and outside the repository')
    return path


def snapshot_digest(*roots):
    entries=[]
    for index,root in enumerate(roots):
        for p in sorted(root.rglob('*')):
            require(not p.is_symlink(),'Private input contains a symlink')
            if p.is_file():
                entries.append([index,p.relative_to(root).as_posix(),digest(p.read_bytes())])
    return digest(canonical(entries))


def runtime_provenance():
    # Clean, committed evaluator and exact runtime image identities, not just tags.
    def cmd(*args):
        return subprocess.check_output(args,text=True,timeout=30).strip()
    require(not cmd('git','-C',str(ROOT),'status','--porcelain','--untracked-files=normal'),
            'Use a clean committed evaluator checkout')
    return {'evaluator_commit':cmd('git','-C',str(ROOT),'rev-parse','HEAD'),
            'image_ids':{k:cmd('docker','image','inspect','--format','{{.Id}}',v)
                         for k,v in sorted(IMAGES.items())},
            'runtime':{'backend':'docker','transport':'binary','channel':'unix'}}


def verified_checkpoint(path,policy,public_key,manifest,payload):
    require(not path.is_symlink(),'Unsafe checkpoint path')
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_mode&0o077==0,'Unsafe checkpoint permissions')
    envelope=read_json(path,MAX_RECEIPT)
    verify_baseline(envelope,policy,public_key,manifest,payload)
    return envelope


def verify_baseline(envelope,policy,public_key,manifest,payload):
    validate_evaluation(envelope,policy,public_key)
    receipt=envelope['receipt']
    require(receipt['algorithm_id']==manifest['algorithm_id'] and
            receipt['language']==manifest['language'] and
            receipt['submission_sha256']==digest(payload),'Baseline identity mismatch')


def evaluate_pairs(evaluator,payload,manifest,public_key,checkpoint,binding,check_inputs):
    """Keep each signed pair independently; never publish a partial study."""
    pairs=ordered_pairs(evaluator.policy)
    pair_dir=private_directory(checkpoint/'pairs')
    receipts=[]
    for index,(case,seed) in enumerate(pairs,1):
        # The private plan and provider are already validated by Evaluation.
        # Change only the frozen case/seed scope for this local invocation.
        single=copy.copy(evaluator)
        single.plan={**evaluator.plan,'cases':[case],'seeds':[seed]}
        single.policy=make_policy(single.plan,{case:evaluator.dataset.case_info(case)['nodes']})
        pair_binding=digest(canonical({'study_binding':binding,'pair_policy':single.policy}))
        path=pair_dir/(pair_binding+'.json')
        check_inputs()
        envelope=verified_checkpoint(path,single.policy,public_key,manifest,payload)
        cached=envelope is not None
        if not cached:
            envelope=single.evaluate(payload)
            verify_baseline(envelope,single.policy,public_key,manifest,payload)
            check_inputs()
            write_private_json(path,envelope)
        receipts.append(envelope)
        # No case IDs, seeds, hashes, paths or scores in progress output.
        print('PRIVATE_BASELINE_PAIR_PASS index={}/{} cached={}'.format(index,len(pairs),str(cached).lower()),flush=True)
    if len(receipts)==1:
        return receipts[0]
    row_fields=ROW_FIELDS|(CONSENSUS_ROW_FIELDS if evaluator.policy['termination']=='consensus_or_budget' else set())
    rows=[{k:e['receipt'][k] for k in row_fields} for e in receipts]
    first=receipts[0]['receipt']
    require(all(e['receipt']['source_review']==first['source_review'] for e in receipts),
            'Source review changed between pairs')
    # All rows were verified against single-run policies and the same source;
    # sign a new complete receipt against the full study policy.
    head={k:first[k] for k in ('status','submission_sha256','algorithm_id','language','dataset','source_review')}
    receipt={**head,'schema':evaluator.policy['receipt_schema'],
             'policy_sha256':digest(canonical(evaluator.policy)),
             'runs':rows,'scores':aggregate_rows(rows,evaluator.policy)}
    envelope={'receipt':receipt,'signature':signature(receipt,evaluator.args.key)}
    verify_baseline(envelope,evaluator.policy,public_key,manifest,payload)
    return envelope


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
    p.add_argument('--plan',type=Path,help='Alternative organizer-only plan inside the private data directory')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--checkpoint-dir',type=Path,help='Owner-only directory for verified complete baseline receipts')
    p.add_argument('--pair-checkpoints',action='store_true',help='Resume each independently signed case/seed pair on a persistent private host')
    p.add_argument('--calibrate',action='store_true',help='Generate candidate-only frozen baseline scales and sensitivity rankings')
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
        private_data_dir=data_arg,plan=a.plan or data_dir/'test_plan.json',work=Path(a.work).resolve(),
        key=private_key)
    evaluator=Evaluation(args)
    require(evaluator.plan['termination']=='budget','Baseline study requires budget mode')
    provenance=runtime_provenance()
    private_snapshot=snapshot_digest(provider_dir,data_dir)
    provenance['private_snapshot_sha256']=private_snapshot
    checkpoint=private_directory(a.checkpoint_dir or output.parent/(output.stem+'-receipts'))
    require(all(checkpoint!=p and p not in checkpoint.parents and checkpoint not in p.parents
                for p in (provider_dir,data_dir)), 'Checkpoint storage must be separate from private inputs')
    require(all(output!=p and p not in output.parents for p in (provider_dir,data_dir,checkpoint)),
            'Report must be separate from private inputs and checkpoints')
    def check_inputs():
        require(snapshot_digest(provider_dir,data_dir)==private_snapshot and
                runtime_provenance()=={k:v for k,v in provenance.items() if k!='private_snapshot_sha256'},
                'Private inputs or evaluator changed during study')
    studies=[]
    # Organizer-only diagnostic, not a participant evaluation or optimum.
    fixed_reference={}
    for case in evaluator.plan['cases']:
        info=dataset.case_info(case)
        zero=float(np.clip(0.0,info['lower_bound'],info['upper_bound']))
        vectors=np.full((info['nodes'],info['dimension']),zero,dtype=float)
        metrics=dataset.score_solutions(case,vectors)
        require(math.isfinite(float(metrics['fitness'])) and
                abs(float(metrics['disagreement']))<=1e-12,
                'Invalid fixed-consensus diagnostic')
        fixed_reference[case]=float(metrics['fitness'])
    per_algorithm={}
    per_case={}
    for display_name,submission_dir in a.algorithm:
        manifest=json.loads((submission_dir/'submission.json').read_text(encoding='utf-8'))
        payload=make_inner_submission(submission_dir)
        binding=digest(canonical({'policy':evaluator.policy,'source':digest(payload),
                                  'provenance':provenance,'fixed_consensus_reference_private':fixed_reference,
                                  'verification_key':digest(public_key.read_bytes())}))
        receipt_path=checkpoint/(binding+'.json')
        envelope=verified_checkpoint(receipt_path,evaluator.policy,public_key,manifest,payload)
        if envelope is None:
            if a.pair_checkpoints:
                envelope=evaluate_pairs(evaluator,payload,manifest,public_key,checkpoint,binding,check_inputs)
            else:
                envelope=evaluator.evaluate(payload)
        verify_baseline(envelope,evaluator.policy,public_key,manifest,payload)
        aggregate=validate_evaluation(envelope,evaluator.policy,public_key)
        receipt=envelope['receipt']
        check_inputs()
        if not receipt_path.exists():
            write_private_json(receipt_path,envelope)
        runs=[]
        for row in receipt.get('runs',[receipt]):
            info=dataset.case_info(row['case'])
            item={'algorithm':display_name,'algorithm_id':manifest['algorithm_id'],
                  'case':row['case'],'family':info.get('family','unspecified'),
                  'nodes':info['nodes'],'seed':row['seed'],
                  'fitness':row['metrics']['fitness'],
                  'disagreement':row['metrics']['disagreement'],
                  'communication_cost_mean':row['metrics']['communication_cost_mean'],
                  'fes_total':row['metrics']['fes_total'],
                  'fes_per_node':row['fes_per_node'],
                  'communication_events_total':row['communication_events_total'],
                  'communicated_population_total':row['communicated_population_total']}
            runs.append(item)
            per_case.setdefault((row['case'],row['seed']),[]).append(item)
        family_summary={}
        for family in sorted({r['family'] for r in runs}):
            group=[r for r in runs if r['family']==family]
            family_summary[family]={
                'case_count':len({r['case'] for r in group}),
                'run_count':len(group),
                # No raw fitness averaging across differently scaled instances.
                'per_case_fitness_median':{c:statistics.median(r['fitness'] for r in group if r['case']==c)
                                           for c in sorted({r['case'] for r in group})},
                'disagreement_mean':statistics.fmean(r['disagreement'] for r in group),
                'communication_cost_mean':statistics.fmean(r['communication_cost_mean'] for r in group),
            }
        study={'schema':'cdo.ranking-study.v1','algorithm_id':manifest['algorithm_id'],
               'language':manifest['language'],'evaluator_commit':provenance['evaluator_commit'],
               'source_sha256':digest(payload),'runtime':provenance['runtime'],'plan':evaluator.plan,
               'nodes_by_case':{c:dataset.case_info(c)['nodes'] for c in evaluator.plan['cases']},
               'runs':[{**{k:r[k] for k in ('case','seed','fitness','disagreement','communication_cost_mean','fes_per_node','fes_total','communication_events_total','communicated_population_total')},
                        'fes_overrun_max':max(r['fes_per_node'])-evaluator.plan['max_fes_per_node']} for r in runs]}
        studies.append(validate_study(study))
        gains=[(fixed_reference[r['case']]-r['fitness'])/
               max(abs(fixed_reference[r['case']]),abs(r['fitness']),1e-12) for r in runs]
        per_algorithm[display_name]={
            'algorithm_id':manifest['algorithm_id'],
            'submission_sha256':digest(payload),
            'run_count':len(runs),
            'actual_fes_per_node_range':[min(min(r['fes_per_node']) for r in runs),max(max(r['fes_per_node']) for r in runs)],
            'max_relative_fe_overrun':max(max(r['fes_per_node'])/evaluator.plan['max_fes_per_node']-1 for r in runs),
            'fixed_consensus_diagnostic':{
                'better_runs':sum(v>0 for v in gains),'equal_runs':sum(v==0 for v in gains),
                'worse_runs':sum(v<0 for v in gains),
                'median_symmetric_scaled_gain':statistics.median(gains),
                'near_fixed_reference_runs':sum(abs(v)<=1e-5 for v in gains),
                'near_reference_threshold_provisional':1e-5,
                'interpretation':'Organizer diagnostic only, not an automatic disqualification.'},
            'aggregate_score_keys':sorted(aggregate),
            'family_summary':family_summary,
            'runs':runs,
        }

    comparisons=[]
    for (case,seed),items in sorted(per_case.items()):
        ordered=sorted(items,key=lambda x:(x['fitness'],x['algorithm']))
        best=ordered[0]['fitness']
        last=None;case_rank=0
        for index,item in enumerate(ordered,1):
            if last is None or item['fitness']!=last:
                case_rank=index;last=item['fitness']
            comparisons.append({'case':case,'seed':seed,'algorithm':item['algorithm'],
                                'rank_within_case_seed':case_rank,
                                'fitness_difference_to_best':item['fitness']-best})
    report={
        'schema':'cdo.hidden-baseline-comparison.v1',
        'dataset':dataset.identity,
        'provenance':provenance,
        'fixed_consensus_reference_private':fixed_reference,
        'policy':evaluator.policy,
        'policy_sha256':digest(canonical(evaluator.policy)),
        'algorithm_count':len(per_algorithm),
        'case_count':len(evaluator.policy['cases']),
        'seeds_per_case':len(evaluator.policy['seeds']),
        'paired_runs_per_algorithm':len(evaluator.policy['cases'])*len(evaluator.policy['seeds']),
        'per_algorithm':per_algorithm,
        'within_case_seed_comparisons':comparisons,
        'cross_family_raw_fitness_aggregation':False,
        'interpretation':'Fitness is summarized within each case and compared only within the same case/seed. Do not rank algorithms by a raw cross-family fitness average.',
    }
    require(len({s['algorithm_id'] for s in studies})==len(studies),'Duplicate algorithm identities')
    if a.calibrate:
        reference=build_reference(studies)
        quality_ref=quality_reference(studies,fixed_reference)
        report['candidate_calibration']={'reference':reference,
            'sensitivity':[rank_studies(studies,reference,policy(t,w)) for t in (1e-3,1e-5,1e-7) for w in (.8,.95)],
            'paired_diagnostics':paired_diagnostics(studies),'official_ranking_defined':False,
            'quality_reference':quality_ref,
            'joint_quality_sensitivity':[quality_rank(studies,quality_ref,t,w,g)
                                         for t in (1e-3,1e-5,1e-7) for w in (.8,.95)
                                         for g in (.001,.01)],
            'budget_fairness_review_required':any(a['max_relative_fe_overrun']>.01 for a in per_algorithm.values()),
            'budget_review_threshold_provisional':.01}
    report['official_ranking_defined']=False
    write_private_json(output,report)
    print('PRIVATE_HIDDEN_BASELINES_PASS algorithms={} cases={} paired_runs_per_algorithm={} report_written_owner_only'.format(
        len(per_algorithm),len(evaluator.policy['cases']),len(evaluator.policy['cases'])*len(evaluator.policy['seeds'])),flush=True)


if __name__=='__main__':
    main()
