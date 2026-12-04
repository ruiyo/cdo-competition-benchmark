#!/usr/bin/env python3
"""Organizer-only study runner, verified report collection and candidate ranking."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from common import ROOT, DEFAULT_WORK
from standard_dataset import Legacy2025Dataset
from competition import load_plan,evaluate
from rpc_competition import load_submission, IMAGES
from ranking_core import require,digest,pairs,validate_study,build_reference,policy,rank,paired_diagnostics

RUNTIME={'backend':'docker','transport':'binary','channel':'unix'}
BASELINES={'masoie_sdk','ccsa_des_sdk'}

def read(path):
    def unique(pairs):
        obj={}
        for k,v in pairs:
            require(k not in obj,'Duplicate JSON key')
            obj[k]=v
        return obj
    def constant(x): raise ValueError('Non-finite JSON')
    return json.loads(Path(path).read_text(encoding='utf-8'),object_pairs_hook=unique,parse_constant=constant)

def write(path,value):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x',encoding='utf-8') as f:
        json.dump(value,f,indent=2,allow_nan=False);f.write('\n')

def file_sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def source_sha(root):
    rows=[]
    for p in sorted(root.rglob('*')):
        require(not p.is_symlink(),'Submission contains a symlink')
        if p.is_file():
            rows.append([p.relative_to(root).as_posix(),p.stat().st_size,file_sha(p)])
    return digest(rows)

def command_output(*cmd):
    return subprocess.check_output(cmd,text=True,timeout=30).strip()

def run(a):
    ds=Legacy2025Dataset(a.work.resolve()/'patched/Benchmarks')
    plan=load_plan(a.plan,ds)
    if a.case:
        require(a.case in plan['cases'],'Case not in plan')
        plan['cases']=[a.case]
    if a.seed is not None:
        require(a.seed in plan['seeds'],'Seed not in plan')
        plan['seeds']=[a.seed]
    require(plan['termination']=='budget','Calibration requires budget mode')
    root,manifest=load_submission(a.submission)
    out=a.output.resolve()
    require(not out.exists(),'Use a fresh output directory')
    require(out!=root and root not in out.parents,'Report must be outside source directory')
    before=source_sha(root)
    revision=command_output('git','-C',str(ROOT),'rev-parse','HEAD')
    image=IMAGES[manifest['language']]
    inspect=json.loads(command_output('docker','image','inspect',image))[0]
    provenance={'schema':'cdo.study-provenance.v1','evaluator_commit':revision,'source_sha256':before,
                'algorithm_id':manifest['algorithm_id'],'language':manifest['language'],'runtime':RUNTIME,
                'image_tag':image,'image_id':inspect['Id'],'image_repo_digests':inspect.get('RepoDigests') or [],
                'host':{'platform':platform.platform(),'cpu_count':os.cpu_count(),
                        'docker_server':command_output('docker','version','--format','{{.Server.Version}}')},
                'plan_sha256':digest(plan),'official_ranking_defined':False}
    out.parent.mkdir(parents=True,exist_ok=True)
    import tempfile
    with tempfile.TemporaryDirectory(prefix='cdo-study-plan-') as tmp:
        plan_path=Path(tmp)/'plan.json';write(plan_path,plan)
        cmd=[sys.executable,str(ROOT/'tools/rpc_competition.py'),'--work',str(a.work.resolve()),
             '--submission',str(root),'--plan',str(plan_path),'--output',str(out),
             '--backend','docker','--transport','binary','--channel','unix']
        rc=subprocess.run(cmd,check=False).returncode
    require(source_sha(root)==before,'Submission changed during study')
    out.mkdir(parents=True,exist_ok=True)
    provenance['runner_exit_code']=rc
    write(out/'provenance.json',provenance)
    return rc

def report_rows(path,ds,target):
    path=Path(path)
    plan=load_plan(path/'test_plan.json',ds)
    require(set(plan)==set(target) and all(plan[k]==target[k] for k in target if k not in ('cases','seeds')),'Report plan mismatch')
    require(set(plan['cases'])<=set(target['cases']) and set(plan['seeds'])<=set(target['seeds']),'Report contains unexpected case or seed')
    prov=read(path/'provenance.json');summary=read(path/'summary.json');manifest=read(path/'submission.json')
    require(prov['schema']=='cdo.study-provenance.v1' and prov['runner_exit_code']==0 and prov['plan_sha256']==digest(plan),'Unverified run provenance')
    require(prov['runtime']==RUNTIME and all(summary[k]==v for k,v in RUNTIME.items()),'Wrong runner')
    require(re.fullmatch(r'[0-9a-f]{40}',prov['evaluator_commit']) and re.fullmatch(r'[0-9a-f]{64}',prov['source_sha256']),'Missing revision or source digest')
    require(re.fullmatch(r'sha256:[0-9a-f]{64}',prov['image_id']) and prov['image_tag']==IMAGES[manifest['language']],'Missing runtime image identity')
    algo=manifest['algorithm_id']
    require(summary['schema']=='cdo.evaluation.v1' and summary['status']=='pass' and summary['trust_model']=='docker_isolated_prototype' and summary['dataset']==ds.identity,'Incomplete or untrusted report')
    require(prov['algorithm_id']==summary['algorithm_id']==algo and prov['language']==summary['language']==manifest['language'],'Submission identity mismatch')
    require(read(path/'dataset.json')==ds.public_catalog(),'Dataset catalog mismatch')
    rows=read(path/'runs.json')
    expected=pairs(plan)
    require(summary['passed_runs']==summary['total_runs']==len(expected) and [(r['case'],r['seed']) for r in rows]==expected,'Missing or duplicate run')
    clean=[]
    for r in rows:
        c,s=r['case'],r['seed'];stem=f'{c}_{s}'
        require(r==read(path/(stem+'.evaluation.json')) and r['algorithm_id']==algo and r['trust_model']=='docker_isolated_prototype','Evaluation record mismatch')
        native_path=path/(stem+'.native.json');solution=path/(stem+'.csv')
        native=read(native_path)
        # Recompute actual objective and consensus from the saved final node vectors,
        # and validate native per-node FE and communication counters independently.
        computed=evaluate(ds,plan,c,s,native,solution)
        for key,v in computed.items():
            if key=='metrics':
                require(set(r['metrics'])==set(v),'Metric field mismatch')
                for name,value in v.items():
                    # Separate Runner CPUs/BLAS can produce tiny roundoff differences.
                    # Preserve the authoritative original report after verification.
                    require(math.isclose(r['metrics'][name],value,rel_tol=1e-10,abs_tol=1e-8),
                            'Independent metric mismatch: '+name)
                    require(math.isclose(r['metrics'][name],native[name],rel_tol=1e-10,abs_tol=1e-8),
                            'Native metric mismatch: '+name)
            elif key!='trust_model': require(r.get(key)==v,'Independent evaluation mismatch: '+key)
        clean.append({'case':c,'seed':s,'fitness':r['metrics']['fitness'],
                      'disagreement':r['metrics']['disagreement'],
                      'communication_cost_mean':computed['communication_cost_mean'],
                      'fes_per_node':computed['fes_per_node'],'fes_total':computed['fes_total'],
                      'fes_overrun_max':computed['fes_overrun_max'],
                      'communication_events_total':computed['communication_events_total'],
                      'communicated_population_total':computed['communicated_population_total'],
                      'elapsed_seconds':computed['elapsed_seconds'],
                      'solutions_sha256':computed['solutions_sha256'],'native_sha256':file_sha(native_path)})
    return prov,manifest,clean

def collect(a):
    ds=Legacy2025Dataset(a.work.resolve()/'patched/Benchmarks')
    plan=load_plan(a.plan,ds)
    rows={};provenances=[];identity=None
    for path in a.report:
        p,m,rs=report_rows(path,ds,plan)
        key=(m['algorithm_id'],m['language'],p['evaluator_commit'],p['source_sha256'])
        if identity is None: identity=key
        require(identity==key,'Report shards disagree on source or evaluator revision')
        provenances.append(p)
        for r in rs:
            k=(r['case'],r['seed']);require(k not in rows,'Overlapping report shards')
            rows[k]=r
    expected=pairs(plan)
    require(set(rows)==set(expected),'Incomplete study; no reference library may be emitted')
    algo,lang,revision,source=identity
    study={'schema':'cdo.ranking-study.v1','algorithm_id':algo,'language':lang,
           'evaluator_commit':revision,'source_sha256':source,'runtime':RUNTIME,'plan':plan,
           'nodes_by_case':{c:ds.case_info(c)['nodes'] for c in plan['cases']},
           'provenance':provenances,'runs':[rows[k] for k in expected]}
    validate_study(study);write(a.output,study)
    print('RANKING_STUDY_PASS',algo,len(expected),digest(study),flush=True)
    return 0

def leaderboard(a):
    refs=[read(p) for p in a.baseline]
    reference=build_reference(refs)
    grid=read(a.policies)
    require(set(grid)=={'schema','status','consensus_tolerances','fitness_weights','official'} and grid['schema']=='cdo.ranking-policy-grid.v1' and grid['status']=='candidate_only' and grid['official'] is False,'Only candidate policies allowed')
    candidates=[*refs,*[read(p) for p in a.candidate]]
    require(len(set(grid['consensus_tolerances']))==len(grid['consensus_tolerances']) and len(set(grid['fitness_weights']))==len(grid['fitness_weights']),'Duplicate policies')
    policies=[policy(t,w) for t in grid['consensus_tolerances'] for w in grid['fitness_weights']]
    require(0<len(policies)<=100,'Invalid policy grid')
    # Validate all candidates before producing any output.
    rankings=[rank(candidates,reference,p) for p in policies]
    diag=paired_diagnostics(candidates)
    out=a.output
    require(not out.exists(),'Use a fresh ranking directory')
    out.mkdir(parents=True)
    write(out/'reference.json',reference)
    write(out/'sensitivity.json',{'schema':'cdo.ranking-sensitivity.v1','status':'candidate_only','reference_sha256':digest(reference),
                                  'official_ranking_defined':False,'rankings':rankings})
    write(out/'paired_diagnostics.json',{'status':'descriptive_only','inference_performed':False,'comparisons':diag})
    with (out/'rankings.csv').open('x',newline='',encoding='utf-8') as f:
        fields=['consensus_tolerance','fitness_weight','rank','algorithm_id','failed_runs','consensus_rate','mean_fitness_loss','mean_communication_loss','mean_combined_loss','mean_consensus_violation']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for result in rankings:
            for r in result['ranking']:
                w.writerow({k:result['policy'][k] if k in result['policy'] else r[k] for k in fields})
    result={'status':'pass','official_ranking_defined':False,'formal_budget':reference['formal_budget'],
            'cases':reference['plan']['cases'],'seeds':reference['plan']['seeds'],'budget':reference['plan']['max_fes_per_node'],
            'baseline_count':len(refs),'studies':len(candidates),'runs_per_study':len(pairs(reference['plan'])),
            'candidate_policies':len(rankings),'reference_sha256':digest(reference)}
    write(out/'summary.json',result);print('RANKING_CANDIDATE_PASS',json.dumps(result),flush=True)
    return 0

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    r=sub.add_parser('run')
    r.add_argument('--work',type=Path,default=DEFAULT_WORK);r.add_argument('--submission',type=Path,required=True)
    r.add_argument('--plan',type=Path,required=True);r.add_argument('--case');r.add_argument('--seed',type=int)
    r.add_argument('--output',type=Path,required=True);r.set_defaults(fn=run)
    c=sub.add_parser('collect')
    c.add_argument('--work',type=Path,default=DEFAULT_WORK);c.add_argument('--plan',type=Path,required=True)
    c.add_argument('--report',type=Path,action='append',required=True);c.add_argument('--output',type=Path,required=True)
    c.set_defaults(fn=collect)
    l=sub.add_parser('leaderboard')
    l.add_argument('--baseline',type=Path,action='append',required=True);l.add_argument('--candidate',type=Path,action='append',default=[])
    l.add_argument('--policies',type=Path,default=ROOT/'ranking/candidate_policies.json');l.add_argument('--output',type=Path,required=True)
    l.set_defaults(fn=leaderboard)
    a=p.parse_args();return a.fn(a)
if __name__=='__main__':raise SystemExit(main())
