"""Versioned multi-run private evaluation policy and signed receipts.

Public pilot metadata remains fixed. An organizer-only hidden provider may
supply its own dataset identity, opaque case IDs and actual node counts. The
hidden provider and test plan are never included in participant packages.
"""
from __future__ import annotations
import math
import re
from contract import SCHEMA,METRICS,canonical,digest,require,signature,validate_receipt,validate_communication_audit,validate_source_review,consensus_satisfied

MULTI_SCHEMA='cdo.codabench.receipt.v2'
DATASET={'id':'cdo-2025','version':'35d670dcbdeaeacb41d1a8df3ad111d591eb294e+f11-fix'}
CASE_NODES={f'F{i}':20 if i<=8 else 40 if i<=16 or i>=25 else 81 for i in range(1,29)}
PLAN_FIELDS={'schema','dataset','cases','seeds','max_fes_per_node','termination','timeout_seconds'}
RUNTIME={'backend':'docker','transport':'binary','channel':'unix'}
ROW_FIELDS={'case','seed','fes_per_node','communication_events_total','communicated_population_total','communication_audit','metrics'}
CONSENSUS_FIELDS={'consensus_tolerance','consensus_stable_window'}
CONSENSUS_ROW_FIELDS={'termination_reason','consensus_error','consensus_stable_checks','consensus_stop_round'}

def make_policy(plan,actual_nodes=None):
    allowed={frozenset(PLAN_FIELDS),
             frozenset(PLAN_FIELDS|{'max_fes_overrun_per_node'}),
             frozenset(PLAN_FIELDS|CONSENSUS_FIELDS|{'max_fes_overrun_per_node'}),
             frozenset(PLAN_FIELDS|CONSENSUS_FIELDS|{'max_fes_overrun_per_node','consensus_error_mode'})}
    require(isinstance(plan,dict) and frozenset(plan) in allowed and plan['schema']=='cdo.test-plan.v1',
            'Invalid test plan')
    dataset=plan['dataset']
    require(isinstance(dataset,dict) and set(dataset)=={'id','version'} and
            isinstance(dataset['id'],str) and re.fullmatch(r'cdo-[a-z0-9-]{2,63}',dataset['id']) and
            isinstance(dataset['version'],str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,95}',dataset['version']),
            'Invalid dataset identity')
    hidden=dataset['id'].startswith('cdo-hidden-')
    if not hidden:
        require(dataset==DATASET,'Unsupported public dataset version')
    cases=plan['cases'];seeds=plan['seeds']
    require(isinstance(cases,list) and 1<=len(cases)<=(32 if hidden else 28) and
            all(isinstance(c,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',c) for c in cases) and
            len(set(cases))==len(cases),'Invalid case list')
    require(isinstance(seeds,list) and 1<=len(seeds)<=3 and
            all(type(s) is int and 0<=s<2**64 for s in seeds) and len(set(seeds))==len(seeds),
            'Invalid seed list')
    budget_limit=3000000
    require(type(plan['max_fes_per_node']) is int and 0<plan['max_fes_per_node']<=budget_limit and
            plan['termination'] in ('budget','natural','consensus_or_budget'),'Invalid FE budget or termination')
    if plan['termination']=='consensus_or_budget':
        require(plan.get('consensus_error_mode','mean') in ('mean','sum'),'Invalid consensus error mode')
        require(CONSENSUS_FIELDS<=set(plan) and 'max_fes_overrun_per_node' in plan
                and type(plan['consensus_tolerance']) in (int,float)
                and math.isfinite(plan['consensus_tolerance'])
                and 0<plan['consensus_tolerance']<=1e6
                and type(plan['consensus_stable_window']) is int
                and 1<=plan['consensus_stable_window']<=100,
                'Invalid consensus stopping policy')
    else:
        require(not ((CONSENSUS_FIELDS|{'consensus_error_mode'}) & set(plan)),
                'Consensus fields require consensus_or_budget mode')
    if 'max_fes_overrun_per_node' in plan:
        cap=plan['max_fes_overrun_per_node']
        require(plan['termination'] in ('budget','consensus_or_budget') and type(cap) is int and
                0<=cap<=plan['max_fes_per_node'] and plan['max_fes_per_node']+cap<2**31,
                'Invalid FE overrun cap')
    if actual_nodes is None:
        require(not hidden and all(c in CASE_NODES for c in cases),
                'Private hidden node counts must come from the trusted dataset provider')
        nodes={c:CASE_NODES[c] for c in cases}
    else:
        require(isinstance(actual_nodes,dict) and set(actual_nodes)==set(cases) and
                all(type(n) is int and 2<=n<=128 for n in actual_nodes.values()),
                'Invalid actual node-count map')
        nodes=dict(actual_nodes)
        if not hidden:
            require(nodes=={c:CASE_NODES[c] for c in cases},'Public case metadata mismatch')
    single=len(cases)==len(seeds)==1
    timeout_limit=86400 if plan['max_fes_per_node']>10000 else (7200 if hidden else (300 if single else 90))
    require(type(plan['timeout_seconds']) is int and 0<plan['timeout_seconds']<=timeout_limit,
            'Invalid per-run timeout')
    if single:
        return {**plan,'nodes':nodes[cases[0]],**RUNTIME}
    return {**plan,'nodes_by_case':nodes,'receipt_schema':MULTI_SCHEMA,**RUNTIME}

def validate_policy(policy):
    require(isinstance(policy,dict) and PLAN_FIELDS<=set(policy),'Invalid policy')
    plan={k:policy[k] for k in PLAN_FIELDS}
    for field in ('max_fes_overrun_per_node','consensus_error_mode',*CONSENSUS_FIELDS):
        if field in policy: plan[field]=policy[field]
    if 'nodes_by_case' in policy:
        actual_nodes=policy['nodes_by_case']
    else:
        require(len(policy.get('cases',[]))==1 and type(policy.get('nodes')) is int,
                'Invalid single-run node count')
        actual_nodes={policy['cases'][0]:policy['nodes']}
    expected=make_policy(plan,actual_nodes)
    require(policy==expected,'Invalid or unsupported policy')
    return expected

def ordered_pairs(policy):
    return [(c,s) for c in policy['cases'] for s in policy['seeds']]

def wait_seconds(policy):
    # Sum all per-run timeouts plus compilation/startup/cleanup allowance.
    validate_policy(policy)
    if policy['max_fes_per_node']>10000:
        # Conservative serial ceiling, including per-pair compilation,
        # startup and teardown. Parallel scheduling never reduces this bound.
        return len(ordered_pairs(policy))*(policy['timeout_seconds']+480)+300
    if 'receipt_schema' not in policy: return 750 if not policy['dataset']['id'].startswith('cdo-hidden-') else policy['timeout_seconds']+480
    return len(ordered_pairs(policy))*policy['timeout_seconds']+300

def _case_key(policy,index,case):
    if policy['dataset']['id'].startswith('cdo-hidden-'):
        return f'hidden_{index:02d}'
    return case.lower()

def score_columns(policy):
    base=[('Fitness','fitness',8),('Consensus error','disagreement',12),
          ('Mean communication cost','communication_cost_mean',3),('Total FEs','fes_total',0)]
    if 'receipt_schema' not in policy: return base
    cols=[]
    for index,case in enumerate(policy['cases'],1):
        hidden=policy['dataset']['id'].startswith('cdo-hidden-')
        label=f'Hidden case {index:02d}' if hidden else case
        prefix=_case_key(policy,index,case)
        for metric,key,precision in base:
            title=f'{label} {metric}' + (' (sum over seeds)' if key=='fes_total' else ' (mean over seeds)')
            cols.append((title,prefix+'_'+key,precision))
    return cols

def check_row(row,policy):
    expected=ROW_FIELDS|(CONSENSUS_ROW_FIELDS if policy['termination']=='consensus_or_budget' else set())
    require(isinstance(row,dict) and set(row)==expected,'Invalid run fields')
    case=row['case'];seed=row['seed']
    require(isinstance(case,str) and case in policy['cases'] and type(seed) is int and seed in policy['seeds'],
            'Unexpected case or seed')
    n=policy['nodes_by_case'][case] if 'nodes_by_case' in policy else policy['nodes']
    f=row['fes_per_node']
    require(isinstance(f,list) and len(f)==n and all(type(v) is int and 0<v<2**31 for v in f),
            'Invalid per-node FE counts')
    if policy['termination']=='budget':
        require(min(f)>=policy['max_fes_per_node'],'Budget not reached')
    if policy['termination']=='consensus_or_budget':
        reason=row['termination_reason'];error=row['consensus_error']
        stable=row['consensus_stable_checks'];stop_round=row['consensus_stop_round']
        require(reason in ('consensus','budget') and type(stable) is int and stable>=0,
                'Invalid termination evidence')
        require(error is None or (type(error) in (int,float) and math.isfinite(error) and error>=0),
                'Invalid consensus error')
        require(stop_round is None or (type(stop_round) is int and stop_round>0),
                'Invalid consensus stop round')
        if reason=='consensus':
            require(consensus_satisfied(error,n,policy)
                    and stable>=policy['consensus_stable_window'] and stop_round is not None
                    and stop_round>=policy['consensus_stable_window'],
                    'Consensus termination threshold not demonstrated')
        else:
            require(min(f)>=policy['max_fes_per_node'] and stable<policy['consensus_stable_window']
                    and stop_round is None,'Budget termination evidence mismatch')
        if error is None: require(stable==0,'Stable checks require a measured consensus error')
    if 'max_fes_overrun_per_node' in policy:
        require(max(f)<=policy['max_fes_per_node']+policy['max_fes_overrun_per_node'],
                'FE overrun cap exceeded')
    m=row['metrics']
    require(isinstance(m,dict) and set(m)==set(METRICS),'Invalid metric fields')
    require(all(type(v) in (int,float) and math.isfinite(v) for v in m.values()),'Non-finite metric')
    e,p=row['communication_events_total'],row['communicated_population_total']
    require(type(e) is int and type(p) is int and e>=0 and p>=0,'Invalid communication counts')
    validate_communication_audit(row['communication_audit'],n,e)
    require(type(m['fes_total']) is int and m['fes_total']==sum(f),'FE sum mismatch')
    require(m['disagreement']>=0 and m['communication_cost_mean']==(e+p)/n,
            'Communication or consensus mismatch')
    if policy['termination']=='consensus_or_budget' and row['termination_reason']=='consensus':
        require(math.isclose(m['disagreement'],row['consensus_error'],rel_tol=1e-9,abs_tol=1e-10),
                'Final solution disagreement differs from consensus stop check')
    return case,seed

def aggregate(rows,policy):
    validate_policy(policy)
    require(isinstance(rows,list) and len(rows)==len(ordered_pairs(policy)),'Incomplete evaluation')
    keys=[check_row(r,policy) for r in rows]
    require(keys==ordered_pairs(policy),'Duplicate, missing or out-of-order run')
    if 'receipt_schema' not in policy:
        return dict(rows[0]['metrics'])
    scores={}
    for index,case in enumerate(policy['cases'],1):
        metrics=[r['metrics'] for r in rows if r['case']==case]
        prefix=_case_key(policy,index,case)
        for key in METRICS:
            values=[m[key] for m in metrics]
            value=sum(values) if key=='fes_total' else math.fsum(v/len(values) for v in values)
            require(math.isfinite(value),'Non-finite aggregate')
            scores[prefix+'_'+key]=value
    return scores

def make_receipt(data,manifest,summary,records,policy):
    validate_policy(policy)
    require(summary['status']=='pass' and summary['dataset']==policy['dataset'] and
            all(summary[k]==v for k,v in RUNTIME.items()) and
            summary['algorithm_id']==manifest['algorithm_id'] and summary['language']==manifest['language'] and
            summary['passed_runs']==summary['total_runs']==len(ordered_pairs(policy)),
            'Missing trusted complete evaluation')
    require(isinstance(records,list) and len(records)==len(ordered_pairs(policy)),
            'Invalid or incomplete records')
    source_review=records[0]['source_review']
    validate_source_review(source_review)
    require(all(r.get('source_review')==source_review for r in records),
            'Source review changed between runs')
    rows=[]
    for record in records:
        require(record['status']=='pass' and record['dataset']==policy['dataset'] and
                record['algorithm_id']==manifest['algorithm_id'] and
                record['trust_model']=='docker_isolated_prototype','Wrong run provenance')
        row={'case':record['case'],'seed':record['seed'],
             'fes_per_node':record['fes_per_node'],
             'communication_events_total':record['communication_events_total'],
             'communicated_population_total':record['communicated_population_total'],
             'communication_audit':record['communication_audit'],
             'metrics':{'fitness':record['metrics']['fitness'],
                        'disagreement':record['metrics']['disagreement'],
                        'communication_cost_mean':record['communication_cost_mean'],
                        'fes_total':record['fes_total']}}
        if policy['termination']=='consensus_or_budget':
            row.update({k:record[k] for k in CONSENSUS_ROW_FIELDS})
        rows.append(row)
    scores=aggregate(rows,policy)
    head={'schema':policy.get('receipt_schema',SCHEMA),'status':'pass',
          'policy_sha256':digest(canonical(policy)),'submission_sha256':digest(data),
          'algorithm_id':manifest['algorithm_id'],'language':manifest['language'],
          'dataset':policy['dataset'],'source_review':source_review}
    return {**head,'runs':rows,'scores':scores} if 'receipt_schema' in policy else {**head,**rows[0]}

def validate_evaluation(envelope,policy,key):
    validate_policy(policy)
    if 'receipt_schema' not in policy:
        return validate_receipt(envelope,policy,key)
    require(isinstance(envelope,dict) and set(envelope)=={'receipt','signature'},
            'Invalid signed envelope')
    receipt=envelope['receipt']
    require(isinstance(receipt,dict) and set(receipt)=={
        'schema','status','policy_sha256','submission_sha256','algorithm_id','language',
        'dataset','source_review','runs','scores'},'Invalid multi-run receipt fields')
    signature(receipt,key,envelope['signature'])
    require(receipt['schema']==MULTI_SCHEMA and receipt['status']=='pass' and
            receipt['dataset']==policy['dataset'] and
            receipt['policy_sha256']==digest(canonical(policy)),'Receipt policy mismatch')
    require(isinstance(receipt['submission_sha256'],str) and
            re.fullmatch(r'[a-f0-9]{64}',receipt['submission_sha256']),'Invalid submission digest')
    require(isinstance(receipt['algorithm_id'],str) and
            re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',receipt['algorithm_id']) and
            receipt['language'] in ('python','cpp'),'Invalid submission identity')
    validate_source_review(receipt['source_review'])
    computed=aggregate(receipt['runs'],policy)
    require(isinstance(receipt['scores'],dict) and set(receipt['scores'])==set(computed) and
            all(type(v) in (int,float) for v in receipt['scores'].values()) and
            receipt['scores']==computed,'Signed aggregate mismatch')
    return computed
