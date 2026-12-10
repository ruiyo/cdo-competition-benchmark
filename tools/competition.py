#!/usr/bin/env python3
"""Standard native competition harness (trusted C++/MPI development track).

The organizer prepares the dataset and owns compilation, launch, scoring and
the test plan. No optimizer-specific name, population size or update rule is
used here. This is not an adversarial sandbox.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
import numpy as np
from common import DEFAULT_WORK, write_json
from standard_dataset import Legacy2025Dataset
from standard_evaluation import parse_result, validate_result, require
from standard_runtime import make_env, run_process

SUBMISSION_SCHEMA = 'cdo.submission.v1'
TEST_SCHEMA = 'cdo.test-plan.v1'
REPORT_SCHEMA = 'cdo.evaluation.v1'
API = 'cdo.native.cpp.v1'

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def load_submission(directory):
    root = Path(directory).resolve()
    s = read_json(root/'submission.json')
    require(s.get('schema') == SUBMISSION_SCHEMA and s.get('api') == API,
            'Unsupported submission schema or native API')
    name = s.get('algorithm_id')
    require(isinstance(name, str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}', name),
            'Invalid algorithm_id')
    require(isinstance(s.get('sources'),list) and len(s['sources']) > 0,'No submission source files')
    sources = []
    for rel in s['sources']:
        require(isinstance(rel,str) and not Path(rel).is_absolute(),'Source path must be relative')
        p = (root/rel).resolve()
        require(root in p.parents and p.is_file() and p.suffix in ('.cpp','.cc','.cxx'),
                'Invalid C++ source path: '+str(rel))
        sources.append(p)
    require(len(set(sources)) == len(sources), 'Duplicate source file')
    return s, root, sources

def build_submission(directory, work, eigen, mpicxx):
    s, root, sources = load_submission(directory)
    base = work/'patched'
    require((base/'framework/framework.h').is_file(), 'Prepare the dataset/runtime first')
    require(shutil.which(mpicxx), 'OpenMPI compiler missing')
    target = work/'competition/bin'/s['algorithm_id']
    target.parent.mkdir(parents=True,exist_ok=True)
    target.unlink(missing_ok=True)
    cmd = [mpicxx,'-std=c++11','-O2','-DNDEBUG','-I'+str(root),
           '-I'+str(base/'framework'),'-I'+str(eigen),
           *map(str,sources),str(base/'framework/framework.cpp'),
           str(base/'framework/main.cpp'),str(base/'Benchmarks/Benchmarks.cpp'),
           '-o',str(target)]
    print('+',' '.join(cmd),flush=True)
    subprocess.run(cmd,check=True)
    return s,target

def load_plan(path, dataset):
    p = read_json(path)
    require(p.get('schema') == TEST_SCHEMA, 'Unsupported test plan')
    require(p.get('dataset') == dataset.identity, 'Test plan dataset/version mismatch')
    require(isinstance(p.get('cases'),list) and bool(p['cases']), 'Empty case list')
    require(all(isinstance(x,str) for x in p['cases']) and len(set(p['cases']))==len(p['cases']), 'Invalid or duplicate cases')
    for x in p['cases']: dataset.case_info(x)
    require(isinstance(p.get('seeds'),list) and bool(p['seeds']), 'Empty seed list')
    require(all(type(x) is int and 0<=x<2**64 for x in p['seeds']) and len(set(p['seeds']))==len(p['seeds']),'Invalid or duplicate seeds')
    require(type(p.get('max_fes_per_node')) is int and 0<p['max_fes_per_node']<2**31, 'Invalid FE budget')
    require(p.get('termination') in ('natural','budget','consensus_or_budget'), 'Invalid termination policy')
    consensus_fields={'consensus_tolerance','consensus_stable_window'}
    if p['termination']=='consensus_or_budget':
        require(p.get('consensus_error_mode','mean') in ('mean','sum'),'Invalid consensus error mode')
        require(consensus_fields<=set(p) and 'max_fes_overrun_per_node' in p
                and type(p.get('consensus_tolerance')) in (int,float)
                and np.isfinite(p['consensus_tolerance']) and 0<p['consensus_tolerance']<=1e6
                and type(p.get('consensus_stable_window')) is int
                and 1<=p['consensus_stable_window']<=100,
                'Consensus termination requires valid tolerance and stable window')
    else:
        require(not ((consensus_fields|{'consensus_error_mode'}) & set(p)),'Consensus parameters require consensus_or_budget mode')
    if 'max_fes_overrun_per_node' in p:
        cap=p['max_fes_overrun_per_node']
        require(p['termination'] in ('budget','consensus_or_budget') and type(cap) is int and
                0<=cap<=p['max_fes_per_node'] and p['max_fes_per_node']+cap<2**31,
                'Invalid FE overrun cap')
    require(type(p.get('timeout_seconds')) is int and p['timeout_seconds']>0,'Invalid timeout')
    return p

def evaluate(dataset, plan, case, seed, record, solutions):
    require(case in plan['cases'] and seed in plan['seeds'],'Run is not in the organizer test plan')
    info = dataset.case_info(case)
    digest = validate_result(record,case,info['nodes'],info['dimension'],seed,
                             plan['max_fes_per_node'],plan['termination'],dataset,solutions)
    if plan['termination']=='budget':
        require(all(f>=plan['max_fes_per_node'] for f in record['fes_per_node']),
                'Budget-only run stopped before reaching budget')
    if plan['termination']=='consensus_or_budget':
        reason=record.get('termination_reason')
        if reason=='consensus':
            require(record.get('consensus_error') is not None and
                    (info['nodes']*record['consensus_error']<plan['consensus_tolerance']
                      if plan.get('consensus_error_mode','mean')=='sum'
                      else record['consensus_error']<=plan['consensus_tolerance']) and
                    record.get('consensus_stable_checks',0)>=plan['consensus_stable_window'] and
                    type(record.get('consensus_stop_round')) is int and
                    record['consensus_stop_round']>=plan['consensus_stable_window'],
                    'Invalid consensus termination evidence')
        else:
            require(reason=='budget' and
                    all(f>=plan['max_fes_per_node'] for f in record['fes_per_node']),
                    'Run stopped before consensus or FE budget')
    if 'max_fes_overrun_per_node' in plan:
        require(max(record['fes_per_node'])<=plan['max_fes_per_node']+plan['max_fes_overrun_per_node'],
                'FE overrun cap exceeded')
    metrics = dataset.score_solutions(case,np.loadtxt(solutions,delimiter=',',ndmin=2))
    return {'schema':REPORT_SCHEMA,'dataset':dataset.identity,'case':case,'seed':seed,
            'status':'pass', 'solutions_sha256':digest, 'metrics':metrics,
            'communication_cost_mean':record['communication_cost_mean'],
            'communication_cost_total':record['communication_cost_total'],
            'communication_events_total':record['communication_events_total'],
            'communicated_population_total':record['communicated_population_total'],
            'fes_total':record['fes_total'],'fes_per_node':record['fes_per_node'],
            'fes_overrun_per_node':record['fes_overrun_per_node'],
            'fes_overrun_max':record['fes_overrun_max'],
            'elapsed_seconds':record['elapsed_seconds'],
            **({k:record[k] for k in ('termination_reason','consensus_error',
                                      'consensus_stable_checks','consensus_stop_round')}
               if plan['termination']=='consensus_or_budget' else {}),
            'trust_model':'organizer_native_harness_trusted_code_only'}

def test_submission(args, dataset):
    p = load_plan(args.plan,dataset)
    require(p['termination']!='consensus_or_budget','Consensus stopping is available only through the isolated Agent SDK')
    require('max_fes_overrun_per_node' not in p,
            'Capped budgets require the isolated RPC evaluator, not the native harness')
    out = args.output.resolve()
    require(not out.exists() or (out.is_dir() and not any(out.iterdir())), 'Use a new empty report directory')
    out.mkdir(parents=True,exist_ok=True)
    write_json(out/'summary.json',{'schema':REPORT_SCHEMA,'status':'running'})
    rows=[]
    try:
        s,exe=build_submission(args.submission,args.work,args.eigen,args.mpicxx)
        require(shutil.which(args.mpiexec),'OpenMPI launcher missing')
        write_json(out/'dataset.json',dataset.public_catalog())
        write_json(out/'test_plan.json',p)
        write_json(out/'submission.json',s)
        env=make_env(dataset.root)
        for case in p['cases']:
            n=dataset.case_info(case)['nodes']
            for seed in p['seeds']:
                stem=f'{case}_{seed}'; log=out/(stem+'.log'); sol=out/(stem+'.csv')
                entry={'algorithm_id':s['algorithm_id'],'case':case,'seed':seed,'status':'fail'}
                try:
                    cmd=[args.mpiexec,'--oversubscribe','--bind-to','none','-np',str(n),str(exe),case,
                         '--seed',str(seed),'--max-fes',str(p['max_fes_per_node']),
                         '--termination',p['termination'],'--solutions',str(sol)]
                    rc,timed_out,wall=run_process(cmd,env,args.work,log,p['timeout_seconds'])
                    require(not timed_out,'TIMEOUT');require(rc==0,f'Process exited {rc}')
                    record=parse_result(log.read_text(errors='replace'))
                    write_json(out/(stem+'.native.json'),record)
                    entry.update(evaluate(dataset,p,case,seed,record,sol))
                    entry['wall_seconds']=wall
                except Exception as e:
                    entry['error']=str(e)
                write_json(out/(stem+'.evaluation.json'),entry)
                rows.append(entry)
                print(entry['status'].upper(),s['algorithm_id'],stem,entry.get('error',entry.get('metrics')),flush=True)
        write_json(out/'runs.json',rows)
        fields=['algorithm_id','case','seed','status','fitness','disagreement','communication_cost_mean',
                'communication_cost_total','fes_total','fes_overrun_max','elapsed_seconds','wall_seconds','error']
        with (out/'runs.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
            w.writeheader()
            for entry in rows: w.writerow({**entry,**entry.get('metrics',{})})
        passed=sum(r['status']=='pass' for r in rows)
        ok=passed==len(p['cases'])*len(p['seeds'])
        write_json(out/'summary.json',{'schema':REPORT_SCHEMA,'status':'pass' if ok else 'fail',
                    'algorithm_id':s['algorithm_id'],'dataset':dataset.identity,'passed_runs':passed,
                    'total_runs':len(p['cases'])*len(p['seeds']),
                    'trust_model':'trusted_native_development','scientific_performance_validated':False})
        return 0 if ok else 1
    except Exception as e:
        write_json(out/'summary.json',{'schema':REPORT_SCHEMA,'status':'fail','error':str(e)})
        raise

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,default=DEFAULT_WORK)
    sub=parser.add_subparsers(dest='command',required=True)
    cat=sub.add_parser('catalog'); cat.add_argument('--output',type=Path)
    def compiler_options(p):
        p.add_argument('--submission',type=Path,required=True)
        p.add_argument('--eigen',type=Path,default=Path(os.environ.get('EIGEN_INCLUDE','/usr/include/eigen3')))
        p.add_argument('--mpicxx',default='mpic++')
    b=sub.add_parser('build');compiler_options(b)
    t=sub.add_parser('test');compiler_options(t)
    t.add_argument('--plan',type=Path,required=True);t.add_argument('--output',type=Path,required=True)
    t.add_argument('--mpiexec',default='mpirun')
    e=sub.add_parser('evaluate')
    e.add_argument('--plan',type=Path,required=True);e.add_argument('--case',required=True)
    e.add_argument('--seed',type=int,required=True);e.add_argument('--record',type=Path,required=True)
    e.add_argument('--solutions',type=Path,required=True);e.add_argument('--output',type=Path,required=True)
    a=parser.parse_args(); a.work=a.work.resolve()
    dataset=Legacy2025Dataset(a.work/'patched/Benchmarks')
    if a.command=='catalog':
        if a.output: write_json(a.output,dataset.public_catalog())
        else: print(json.dumps(dataset.public_catalog(),indent=2))
    elif a.command=='build':
        _,exe=build_submission(a.submission,a.work,a.eigen,a.mpicxx);print(exe)
    elif a.command=='test': return test_submission(a,dataset)
    else:
        p=load_plan(a.plan,dataset)
        write_json(a.output,evaluate(dataset,p,a.case,a.seed,read_json(a.record),a.solutions))
    return 0

if __name__=='__main__':raise SystemExit(main())
