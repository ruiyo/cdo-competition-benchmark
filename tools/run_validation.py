#!/usr/bin/env python3
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import os
import signal
import shutil
import subprocess
import time
from pathlib import Path
import numpy as np
from common import DEFAULT_WORK, FIXED_CASES, write_json
from audit import Reference, audit, require

PREFIX='CDO_RESULT_JSON '
REPRESENTATIVE=('F1','F9','F17','F25','F11')


def parse_result(text: str) -> dict:
    lines=[line[len(PREFIX):] for line in text.splitlines() if line.startswith(PREFIX)]
    require(len(lines)==1,f'Expected exactly one result line, got {len(lines)}')
    r=json.loads(lines[0],parse_constant=lambda s: (_ for _ in ()).throw(ValueError('Non-finite JSON '+s)))
    require(r.get('schema')==2 and r.get('status')=='ok','Invalid result schema/status')
    return r


def validate_record(r,case,n,d,seed,budget,termination,reference: Reference,solutions: Path,algo):
    for key,v in [('problem',case),('nodes',n),('dimension',d),('seed',seed),('max_fes',budget),('termination',termination)]:
        require(r[key]==v,f'Result mismatch {key}')
    for key in ('fitness','global_mean_local','disagreement','communication_cost_mean','elapsed_seconds'):
        require(isinstance(r[key],(int,float)) and math.isfinite(r[key]),f'Non-finite metric {key}')
    require(r['disagreement']>=0 and r['elapsed_seconds']>=0,'Invalid error/runtime')
    counters=[('fes_per_node','fes_total'),('fes_overrun_per_node','fes_overrun_total'),('cost_per_node','communication_cost_total'),('events_per_node','communication_events_total'),('population_per_node','communicated_population_total'),('control_messages_per_node','control_messages_total')]
    for key,total in counters:
        a=r[key];require(len(a)==n and all(type(v) is int and v>=0 for v in a),f'Invalid {key}');require(sum(a)==r[total],f'{total} mismatch')
    fes=r['fes_per_node'];overrun=[max(0,v-budget) for v in fes]
    require(min(fes)==r['fes_min'] and max(fes)==r['fes_max'],'FE counter mismatch')
    require(r['fes_overrun_per_node']==overrun and r['fes_overrun_max']==max(overrun),'FE overrun mismatch')
    require(r['cost_per_node']==[m+p for m,p in zip(r['events_per_node'],r['population_per_node'])],'Logical communication cost mismatch')
    require(math.isclose(r['communication_cost_mean'],r['communication_cost_total']/n,rel_tol=1e-10),'Mean communication cost mismatch')
    x=np.loadtxt(solutions,delimiter=',',ndmin=2)
    scores=reference.score_solutions(case,x)
    for k,v in scores.items():
        require(math.isclose(v,r[k],rel_tol=1e-8,abs_tol=1e-6),f'Independent scorer mismatch: {k}: {v} != {r[k]}')
    if algo=='masoie':
        require(all(v>=1800 and v%300==0 for v in fes),'MASOIE full-population iteration mismatch')
        # Diagnostic guard for this known baseline, not a hard evaluation cap.
        # One original full iteration costs at most (4+1)*300 FEs.
        require(max(overrun)<=1500,'MASOIE exceeded one complete iteration past the budget')
        require(r['population_per_node']==[300*m for m in r['events_per_node']],'MASOIE transmitted population count mismatch')
        if termination=='budget':require(all(v>=budget for v in fes),'MASOIE budget-only termination before threshold')
        if budget==1919 and termination=='budget':require(fes==[3300]*n,'MASOIE last complete iteration was truncated')
    elif algo in ('protocol_probe','retirement_probe'):
        W=reference.data(case)[2]; deg=(W>0).sum(axis=1)-(np.diag(W)>0)
        if algo=='protocol_probe':
            require(fes==[2]*n and overrun==[1]*n,'Probe soft-budget counter incorrect')
            require(r['events_per_node']==(2*deg).tolist() and r['population_per_node']==(2*deg).tolist() and r['cost_per_node']==(4*deg).tolist() and r['control_messages_per_node']==[0]*n,'Logical communication accounting incorrect')
        else:
            require(fes==[1]*n,'Retirement probe FE count incorrect')
            msgs=[];control=[]
            for i in range(n):
                rounds=[min(1+i%4,1+j%4) for j in range(n) if i!=j and W[i,j]>0]
                msgs.append(sum(rounds));control.append(sum(k+1 for k in rounds))
            require(r['events_per_node']==msgs and r['cost_per_node']==msgs and r['population_per_node']==[0]*n and r['control_messages_per_node']==control,'Retirement handshake logical accounting incorrect')
        require(np.array_equal(x,np.zeros((n,d))) and r['disagreement']==0,'Probe solution mismatch')
    return hashlib.sha256(solutions.read_bytes()).hexdigest()


def run_process(cmd,env,cwd,log: Path,timeout):
    log.parent.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    with log.open('w',encoding='utf-8') as f:
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,env=env,cwd=cwd,start_new_session=True)
        try: rc=p.wait(timeout=timeout); timed_out=False
        except subprocess.TimeoutExpired:
            timed_out=True
            try: os.killpg(p.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            try: p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try: os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                p.wait()
            rc=p.returncode
    return rc,timed_out,time.monotonic()-start


def make_env(root):
    env=os.environ.copy();env.update({'CDO_BENCHMARK_DIR':str(root),'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'})
    if hasattr(os,'geteuid') and os.geteuid()==0:env.update({'OMPI_ALLOW_RUN_AS_ROOT':'1','OMPI_ALLOW_RUN_AS_ROOT_CONFIRM':'1'})
    return env


def run_suite(a):
    work=a.work.resolve();root=work/'patched/Benchmarks';reports=a.output.resolve() if a.output else work/'reports/validation';reports.mkdir(parents=True,exist_ok=True)
    summary_path=reports/'summary.json'
    write_json(summary_path,{'status':'running','native_mpi_verified':False})
    result=[]; failures=[]; ref=Reference(root); env=make_env(root)
    ar=audit(root);write_json(reports/'audit.json',ar)
    for exe in ('oracle_check','masoie','protocol_probe','retirement_probe'):
        require((work/'bin'/exe).is_file(),f'Binary missing: {exe}; run tools/build.py')
    require(shutil.which(a.mpiexec),'Missing OpenMPI launcher')
    launcher=[a.mpiexec,'--oversubscribe','--bind-to','none']
    rc,timeout,sec=run_process([str(work/'bin/oracle_check')],env,work,reports/'oracle_check.log',a.timeout)
    require(rc==0 and not timeout and 'ORACLE_PASS' in (reports/'oracle_check.log').read_text(), 'Native C++ oracle failed; see oracle_check.log')
    write_json(reports/'native_oracle.json',{'status':'pass','log':'oracle_check.log','seconds':sec})
    # Negative control: wrong rank count must be rejected (not timed out).
    rc,timeout,_=run_process(launcher+['-np','2',str(work/'bin/protocol_probe'),'F1','--max-fes','1'],env,work,reports/'rank_mismatch.log',a.timeout)
    require(rc!=0 and not timeout and 'MPI rank count does not match' in (reports/'rank_mismatch.log').read_text(), 'Wrong rank count was not safely rejected')
    print('PASS native oracle and rank-count rejection',flush=True)
    def one(algo,case,seed,budget,term,label):
        stem=f'{algo}_{case}_{seed}_{label}';log=reports/(stem+'.log');sol=reports/(stem+'.csv');sol.unlink(missing_ok=True)
        cfg=ref.config[case];n,d=cfg['node_num'],cfg['dimension']
        cmd=launcher+['-np',str(n),str(work/'bin'/algo),case,'--seed',str(seed),'--max-fes',str(budget),'--termination',term,'--solutions',str(sol)]
        rc,timed_out,wall=run_process(cmd,env,work,log,a.timeout)
        entry={'algorithm':algo,'problem':case,'seed':seed,'label':label,'max_fes':budget,'termination':term,'nodes':n,'dimension':d,'wall_seconds':wall,'log':log.name,'status':'fail'}
        try:
            require(not timed_out,'TIMEOUT');require(rc==0,f'Exit code {rc}')
            r=parse_result(log.read_text(errors='replace'));digest=validate_record(r,case,n,d,seed,budget,term,ref,sol,algo)
            entry.update(r);entry.update({'algorithm':algo,'label':label,'wall_seconds':wall,'log':log.name,'solutions':sol.name,'solutions_sha256':digest,'status':'pass'})
            write_json(reports/(stem+'.json'),entry)
            print(f'PASS {stem}: fitness={r["fitness"]:.6g}, disagreement={r["disagreement"]:.6g}, FE={r["fes_max"]}',flush=True)
        except Exception as e:
            entry['error']=str(e);failures.append(stem+': '+str(e));print('FAIL',stem,e,flush=True)
        result.append(entry);return entry
    # Test trusted wrappers on every supported graph size before testing MASOIE.
    for case in ('F1','F9','F17'):
        one('protocol_probe',case,a.seed,1,'budget','interface')
        one('retirement_probe',case,a.seed,1,'budget','retirement')
    one('masoie','F1',a.seed,1919,'budget','soft_budget_regression')
    cases=tuple(a.cases) if a.cases else (('F1',) if a.profile=='smoke' else REPRESENTATIVE if a.profile=='representative' else FIXED_CASES)
    for case in cases:
        for j in range(a.repeats):one('masoie',case,a.seed+j,a.max_fes,a.termination,f'rep{j}')
    # A repeat of exactly the same binary/case/seed is a reproducibility regression.
    first=next((r for r in result if r['algorithm']=='masoie' and r['status']=='pass' and r['label'].startswith('rep')),None)
    if first:
        again=one('masoie',first['problem'],first['seed'],a.max_fes,a.termination,'determinism')
        if again['status']=='pass':
            deterministic_keys=['solutions_sha256','fitness','disagreement','fes_per_node','cost_per_node','events_per_node','population_per_node','control_messages_per_node']
            if any(first[k]!=again[k] for k in deterministic_keys):failures.append('Exact same-seed reproducibility check failed')
    else:failures.append('No successful MASOIE run for reproducibility check')
    write_json(reports/'runs.json',result)
    fields=['algorithm','problem','seed','label','status','nodes','dimension','max_fes','termination','fitness','disagreement','fes_min','fes_max','fes_total','fes_overrun_max','fes_overrun_total','communication_cost_mean','communication_cost_total','communication_events_total','communicated_population_total','control_messages_total','elapsed_seconds','wall_seconds','solutions_sha256','error','log']
    with (reports/'runs.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(result)
    good=sum(r['status']=='pass' for r in result);gate=not failures and good==len(result)
    status={'status':'pass' if gate else 'fail','native_mpi_verified':gate,'phase1_acceptance_pass':bool(gate and set(REPRESENTATIVE)<=set(cases) and a.repeats>=2 and a.max_fes>=1800),'profile':a.profile,'cases':cases,'repeats':a.repeats,'max_fes_per_node':a.max_fes,'budget_policy':'soft_complete_iteration','communication_policy':'events_plus_individuals','termination':a.termination,'total_runs':len(result),'passed_runs':good,'failures':failures,'scientific_performance_validated':False,'note':'Engineering validation, not a final contest ranking; run a separate formal performance study.'}
    write_json(summary_path,status); print(json.dumps(status,indent=2));return 0 if gate else 1


def main():
    p=argparse.ArgumentParser();p.add_argument('--work',type=Path,default=DEFAULT_WORK);p.add_argument('--output',type=Path);p.add_argument('--profile',choices=['smoke','representative','full'],default='representative');p.add_argument('--cases',nargs='+',choices=FIXED_CASES);p.add_argument('--max-fes',type=int,default=6000);p.add_argument('--repeats',type=int,default=2);p.add_argument('--seed',type=int,default=2026);p.add_argument('--termination',choices=['natural','budget'],default='natural');p.add_argument('--timeout',type=int,default=900);p.add_argument('--mpiexec',default='mpirun');a=p.parse_args()
    if not (300<=a.max_fes<=2147482147) or a.repeats<1 or a.seed<0 or a.seed+a.repeats-1>2**64-1 or a.timeout<1:p.error('Require 300 <= max-fes <= INT_MAX - 1500, repeats >= 1, valid uint64 seeds and timeout >= 1')
    try:return run_suite(a)
    except Exception as e:
        dest=a.output.resolve() if a.output else a.work.resolve()/'reports/validation';write_json(dest/'summary.json',{'status':'fail','native_mpi_verified':False,'error':str(e)});print('FAIL:',e);return 1

if __name__=='__main__':raise SystemExit(main())
