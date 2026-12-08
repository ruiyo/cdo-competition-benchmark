"""Versioned multi-run private pilot policy and signed evaluation receipts.

No cross-case fitness aggregation or official leaderboard weights. The policy
is owned by the organizer; complete case/seed coverage is mandatory.
"""
from __future__ import annotations
import math
import re
from contract import SCHEMA,METRICS,canonical,digest,require,signature,validate_receipt,validate_communication_audit,validate_source_review

MULTI_SCHEMA='cdo.codabench.receipt.v2'
DATASET={'id':'cdo-2025','version':'35d670dcbdeaeacb41d1a8df3ad111d591eb294e+f11-fix'}
CASE_NODES={f'F{i}':20 if i<=8 else 40 if i<=16 or i>=25 else 81 for i in range(1,29)}
PLAN_FIELDS={'schema','dataset','cases','seeds','max_fes_per_node','termination','timeout_seconds'}
RUNTIME={'backend':'docker','transport':'binary','channel':'unix'}
ROW_FIELDS={'case','seed','fes_per_node','communication_events_total','communicated_population_total','communication_audit','metrics'}

def make_policy(plan,actual_nodes=None):
    require(isinstance(plan,dict) and set(plan)==PLAN_FIELDS and plan['schema']=='cdo.test-plan.v1' and plan['dataset']==DATASET,'Invalid pilot plan')
    cases=plan['cases'];seeds=plan['seeds']
    require(isinstance(cases,list) and 1<=len(cases)<=4 and all(isinstance(c,str) and c in CASE_NODES for c in cases) and len(set(cases))==len(cases),'Invalid pilot case list')
    require(isinstance(seeds,list) and 1<=len(seeds)<=2 and all(type(s) is int and 0<=s<2**64 for s in seeds) and len(set(seeds))==len(seeds),'Invalid pilot seeds')
    require(type(plan['max_fes_per_node']) is int and 0<plan['max_fes_per_node']<=10000 and plan['termination'] in ('budget','natural'),'Pilot budget or termination invalid')
    n={c:CASE_NODES[c] for c in cases}
    require(actual_nodes is None or actual_nodes==n,'Public case metadata mismatch')
    single=len(cases)==len(seeds)==1
    require(type(plan['timeout_seconds']) is int and 0<plan['timeout_seconds']<=(300 if single else 90),'Pilot timeout exceeds limit')
    if single: return {**plan,'nodes':n[cases[0]],**RUNTIME}
    return {**plan,'nodes_by_case':n,'receipt_schema':MULTI_SCHEMA,**RUNTIME}

def validate_policy(policy):
    require(isinstance(policy,dict),'Invalid policy')
    require(PLAN_FIELDS<=set(policy),'Missing plan fields')
    expected=make_policy({k:policy[k] for k in PLAN_FIELDS})
    require(policy==expected,'Invalid or unsupported policy')
    return expected

def ordered_pairs(policy):
    return [(c,s) for c in policy['cases'] for s in policy['seeds']]

def wait_seconds(policy):
    # Per-run timeout + isolated compilation (180s) + startup/cleanup allowance.
    validate_policy(policy)
    if 'receipt_schema' not in policy: return 750
    return len(ordered_pairs(policy))*policy['timeout_seconds']+300

def score_columns(policy):
    base=[('Fitness','fitness',8),('Consensus error','disagreement',12),
          ('Mean communication cost','communication_cost_mean',3),('Total FEs','fes_total',0)]
    if 'receipt_schema' not in policy: return base
    cols=[]
    for case in policy['cases']:
        for label,key,precision in base:
            title=f'{case} {label}' + (' (sum over seeds)' if key=='fes_total' else ' (mean over seeds)')
            cols.append((title,case.lower()+'_'+key,precision))
    return cols

def check_row(row,policy):
    require(isinstance(row,dict) and set(row)==ROW_FIELDS,'Invalid run fields')
    case=row['case'];seed=row['seed']
    require(isinstance(case,str) and case in policy['cases'] and type(seed) is int and seed in policy['seeds'],'Unexpected case or seed')
    n=policy['nodes_by_case'][case] if 'nodes_by_case' in policy else policy['nodes']
    f=row['fes_per_node']
    require(isinstance(f,list) and len(f)==n and all(type(v) is int and 0<v<2**31 for v in f),'Invalid per-node FE counts')
    if policy['termination']=='budget': require(min(f)>=policy['max_fes_per_node'],'Budget not reached')
    m=row['metrics']
    require(isinstance(m,dict) and set(m)==set(METRICS),'Invalid metric fields')
    require(all(type(v) in (int,float) and math.isfinite(v) for v in m.values()),'Non-finite metric')
    e,p=row['communication_events_total'],row['communicated_population_total']
    require(type(e) is int and type(p) is int and e>=0 and p>=0,'Invalid communication counts')
    validate_communication_audit(row['communication_audit'],n,e)
    require(type(m['fes_total']) is int and m['fes_total']==sum(f),'FE sum mismatch')
    require(m['disagreement']>=0 and m['communication_cost_mean']==(e+p)/n,'Communication or consensus mismatch')
    return case,seed

def aggregate(rows,policy):
    validate_policy(policy)
    require(isinstance(rows,list) and len(rows)==len(ordered_pairs(policy)),'Incomplete evaluation')
    keys=[check_row(r,policy) for r in rows]
    require(keys==ordered_pairs(policy),'Duplicate, missing or out-of-order run')
    if 'receipt_schema' not in policy: return dict(rows[0]['metrics'])
    scores={}
    for case in policy['cases']:
        metrics=[r['metrics'] for r in rows if r['case']==case]
        for k in METRICS:
            vals=[m[k] for m in metrics]
            value=sum(vals) if k=='fes_total' else math.fsum(v/len(vals) for v in vals)
            require(math.isfinite(value),'Non-finite aggregate')
            scores[case.lower()+'_'+k]=value
    return scores

def make_receipt(data,manifest,summary,records,policy):
    validate_policy(policy)
    require(summary['status']=='pass' and summary['dataset']==policy['dataset'] and
            all(summary[k]==v for k,v in RUNTIME.items()) and
            summary['algorithm_id']==manifest['algorithm_id'] and summary['language']==manifest['language'] and
            summary['passed_runs']==summary['total_runs']==len(ordered_pairs(policy)),'Missing trusted complete evaluation')
    require(isinstance(records,list) and len(records)==len(ordered_pairs(policy)),'Invalid or incomplete records')
    source_review=records[0]['source_review']
    validate_source_review(source_review)
    require(all(r.get('source_review')==source_review for r in records),'Source review changed between runs')
    rows=[]
    for r in records:
        require(r['status']=='pass' and r['dataset']==policy['dataset'] and
                r['algorithm_id']==manifest['algorithm_id'] and r['trust_model']=='docker_isolated_prototype','Wrong run provenance')
        rows.append({'case':r['case'],'seed':r['seed'],'fes_per_node':r['fes_per_node'],
                     'communication_events_total':r['communication_events_total'],
                     'communicated_population_total':r['communicated_population_total'],
                     'communication_audit':r['communication_audit'],
                     'metrics':{'fitness':r['metrics']['fitness'],'disagreement':r['metrics']['disagreement'],
                                'communication_cost_mean':r['communication_cost_mean'],'fes_total':r['fes_total']}})
    scores=aggregate(rows,policy)
    head={'schema':policy.get('receipt_schema',SCHEMA),'status':'pass',
          'policy_sha256':digest(canonical(policy)),'submission_sha256':digest(data),
          'algorithm_id':manifest['algorithm_id'],'language':manifest['language'],'dataset':policy['dataset'],
          'source_review':source_review}
    return {**head,'runs':rows,'scores':scores} if 'receipt_schema' in policy else {**head,**rows[0]}

def validate_evaluation(envelope,policy,key):
    validate_policy(policy)
    if 'receipt_schema' not in policy: return validate_receipt(envelope,policy,key)
    require(isinstance(envelope,dict) and set(envelope)=={'receipt','signature'},'Invalid signed envelope')
    r=envelope['receipt']
    require(isinstance(r,dict) and set(r)=={'schema','status','policy_sha256','submission_sha256','algorithm_id','language','dataset','source_review','runs','scores'},'Invalid multi-run receipt fields')
    signature(r,key,envelope['signature'])
    require(r['schema']==MULTI_SCHEMA and r['status']=='pass' and r['dataset']==policy['dataset'] and r['policy_sha256']==digest(canonical(policy)),'Receipt policy mismatch')
    require(isinstance(r['submission_sha256'],str) and re.fullmatch(r'[a-f0-9]{64}',r['submission_sha256']),'Invalid submission digest')
    require(isinstance(r['algorithm_id'],str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',r['algorithm_id']) and r['language'] in ('python','cpp'),'Invalid submission identity')
    validate_source_review(r['source_review'])
    computed=aggregate(r['runs'],policy)
    require(isinstance(r['scores'],dict) and set(r['scores'])==set(computed) and all(type(v) in (int,float) for v in r['scores'].values()) and r['scores']==computed,'Signed aggregate mismatch')
    return computed
