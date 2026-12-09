"""Pure, candidate-only ranking logic. Does not define an official contest score."""
from __future__ import annotations
import hashlib
import json
import math
import statistics

SCHEMA='cdo.ranking-reference.v1'
CANDIDATE_SCHEMA='cdo.ranking-candidate.v1'
METRICS=('fitness','disagreement','communication_cost_mean')

def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def finite(x):
    return type(x) in (int,float) and math.isfinite(x)

def pairs(plan):
    return [(c,s) for c in plan['cases'] for s in plan['seeds']]

def validate_study(study):
    require(study['schema']=='cdo.ranking-study.v1','Invalid study')
    plan=study['plan']
    require(plan['schema']=='cdo.test-plan.v1' and plan['termination']=='budget','Budget-mode study required')
    require(bool(plan['cases']) and len(set(plan['cases']))==len(plan['cases']) and bool(plan['seeds']) and len(set(plan['seeds']))==len(plan['seeds']),'Invalid plan')
    require(type(plan['max_fes_per_node']) is int and plan['max_fes_per_node']>0,'Invalid budget')
    require(set(study['nodes_by_case'])==set(plan['cases']),'Missing case metadata')
    require(study['runtime']=={'backend':'docker','transport':'binary','channel':'unix'},'Unverified runtime')
    require(isinstance(study['evaluator_commit'],str) and len(study['evaluator_commit'])==40,'Missing evaluator revision')
    require(isinstance(study['source_sha256'],str) and len(study['source_sha256'])==64,'Missing source digest')
    rows=study['runs']
    require([(r['case'],r['seed']) for r in rows]==pairs(plan),'Incomplete, duplicate or unordered runs')
    for r in rows:
        n=study['nodes_by_case'][r['case']]
        require(type(n) is int and n>0 and type(r['seed']) is int,'Invalid case metadata')
        require(all(finite(r[m]) for m in METRICS),'Non-finite metric')
        require(r['disagreement']>=0 and r['communication_cost_mean']>=0,'Invalid metric')
        f=r['fes_per_node'];e=r['communication_events_total'];p=r['communicated_population_total']
        require(len(f)==n and all(type(x) is int and plan['max_fes_per_node']<=x<2**31 for x in f),'Invalid FE counts')
        require(type(r['fes_total']) is int and r['fes_total']==sum(f),'Invalid FE total')
        require(type(e) is int and type(p) is int and e>=0 and p>=0,'Invalid communication counts')
        require(r['communication_cost_mean']==(e+p)/n,'Communication cost mismatch')
        require(r['fes_overrun_max']==max(f)-plan['max_fes_per_node'],'Overshoot mismatch')
        if 'max_fes_overrun_per_node' in plan:
            cap=plan['max_fes_overrun_per_node']
            require(type(cap) is int and 0<=cap<=plan['max_fes_per_node'] and
                    r['fes_overrun_max']<=cap,'FE overrun cap exceeded')
    return study

def compatible(a,b):
    require(a['plan']==b['plan'] and a['nodes_by_case']==b['nodes_by_case'] and a['runtime']==b['runtime'] and a['evaluator_commit']==b['evaluator_commit'],'Studies use different plan, evaluator or runtime')

def descriptive(values):
    return {'mean':statistics.mean(values),'median':statistics.median(values),
            'sample_std':statistics.stdev(values) if len(values)>1 else None,
            'min':min(values),'max':max(values),'n':len(values)}

def build_reference(studies):
    ids={s['algorithm_id'] for s in studies}
    soft={'masoie_sdk','ccsa_des_sdk'}
    exact={'masoie_exact_sdk','ccsa_des_exact_sdk'}
    require(len(studies)==2 and ids in (soft,exact),'Exactly one matched pair of designated baseline studies required')
    for s in studies: validate_study(s)
    if ids==exact:
        require(all(s['plan'].get('max_fes_overrun_per_node')==0 for s in studies),
                'Exact-budget baseline references require zero FE overrun cap')
    a,b=sorted(studies,key=lambda s:s['algorithm_id']);compatible(a,b)
    anchors={}
    for c in a['plan']['cases']:
        per={}
        for s in (a,b):
            rows=[r for r in s['runs'] if r['case']==c]
            per[s['algorithm_id']]={m:descriptive([r[m] for r in rows]) for m in METRICS}
        f=[v['fitness']['median'] for v in per.values()]
        comm=[v['communication_cost_mean']['median'] for v in per.values()]
        center=statistics.mean(f)
        # No division by a signed objective or dependence on the submitted cohort.
        scale=max(abs(f[0]),abs(f[1]),abs(f[0]-f[1]),1e-12)
        anchors[c]={'fitness_center':center,'fitness_scale':scale,
                    'communication_scale':max(statistics.mean(comm),1.0),'baselines':per}
    return {'schema':SCHEMA,'status':'candidate_only','plan':a['plan'],
            'nodes_by_case':a['nodes_by_case'],'runtime':a['runtime'],'evaluator_commit':a['evaluator_commit'],
            'references':[{'algorithm_id':s['algorithm_id'],'source_sha256':s['source_sha256'],'study_sha256':digest(s)} for s in (a,b)],
            'anchors':anchors,'formal_budget':a['plan']['max_fes_per_node']==3000000,
            'full_formal_matrix':a['plan']['max_fes_per_node']==3000000 and
                a['plan']['cases']==[f'F{i}' for i in range(1,29)] and a['plan']['seeds']==[2026,2027,2028],
            'official_ranking_defined':False}

def validate_reference(ref):
    require(ref['schema']==SCHEMA and ref['status']=='candidate_only' and ref['official_ranking_defined'] is False,'Invalid reference library')
    require(set(ref['anchors'])==set(ref['plan']['cases']),'Missing reference anchors')
    for x in ref['anchors'].values():
        require(all(finite(x[k]) for k in ('fitness_center','fitness_scale','communication_scale')) and x['fitness_scale']>0 and x['communication_scale']>0,'Invalid reference scale')
    return ref

def policy(tolerance,fitness_weight):
    require(finite(tolerance) and tolerance>0 and finite(fitness_weight) and 0<fitness_weight<1,'Invalid candidate parameters')
    return {'schema':CANDIDATE_SCHEMA,'status':'candidate_only','consensus_tolerance':tolerance,
            'fitness_weight':fitness_weight,'communication_weight':1-fitness_weight,
            'ordering':'failed_run_count_then_mean_combined_loss_then_mean_consensus_residual',
            'aggregation':'equal_case_and_seed','official':False}

def score(study,ref,p):
    validate_study(study);validate_reference(ref);compatible(study,ref)
    require(p==policy(p['consensus_tolerance'],p['fitness_weight']),'Invalid candidate policy')
    t=p['consensus_tolerance'];w=p['fitness_weight']
    rows=[]
    for r in study['runs']:
        a=ref['anchors'][r['case']]
        q=.5+math.atan((r['fitness']-a['fitness_center'])/a['fitness_scale'])/math.pi
        cost=r['communication_cost_mean'];cs=a['communication_scale']
        c=1/(1+cs/cost) if cost else 0.
        residual=r['disagreement'];failed=residual>t
        # Bounded exceedance, zero for feasible runs. No arbitrary log of negative fitness.
        violation=1-t/residual if failed else 0.
        rows.append({'case':r['case'],'seed':r['seed'],'consensus_met':not failed,
                     'fitness_loss':q,'communication_loss':c,'consensus_violation':violation,
                     'combined_loss':w*q+(1-w)*c})
    failed=sum(not r['consensus_met'] for r in rows)
    mean=lambda k:statistics.mean(r[k] for r in rows)
    by_case={}
    for case in ref['plan']['cases']:
        raw=[r for r in study['runs'] if r['case']==case]
        rs=[r for r in rows if r['case']==case]
        by_case[case]={**{m:descriptive([r[m] for r in raw]) for m in METRICS},
                       'consensus_rate':sum(r['consensus_met'] for r in rs)/len(rs),
                       'mean_combined_loss':statistics.mean(r['combined_loss'] for r in rs),
                       'actual_fes_per_node_range':[min(min(r['fes_per_node']) for r in raw),max(max(r['fes_per_node']) for r in raw)]}
    return {'algorithm_id':study['algorithm_id'],'study_sha256':digest(study),'failed_runs':failed,
            'consensus_rate':1-failed/len(rows),'mean_fitness_loss':mean('fitness_loss'),
            'mean_communication_loss':mean('communication_loss'),'mean_combined_loss':mean('combined_loss'),
            'mean_consensus_violation':mean('consensus_violation'),'by_case':by_case,'runs':rows}

def rank(studies,ref,p):
    require(bool(studies) and len({s['algorithm_id'] for s in studies})==len(studies),'Duplicate algorithm IDs')
    scores=[score(s,ref,p) for s in studies]
    key=lambda r:(r['failed_runs'],r['mean_combined_loss'],r['mean_consensus_violation'])
    scores.sort(key=lambda r:(key(r),r['algorithm_id']))
    last=None;rank_number=0
    for i,r in enumerate(scores,1):
        k=key(r)
        if k!=last: rank_number=i;last=k
        r['rank']=rank_number
    return {'schema':'cdo.candidate-leaderboard.v1','status':'candidate_only','reference_sha256':digest(ref),
            'policy':p,'policy_sha256':digest(p),'plan':ref['plan'],'official_ranking_defined':False,'ranking':scores}

def paired_diagnostics(studies):
    """Descriptive paired comparisons only; no independence claim across cases."""
    results=[]
    for i,a in enumerate(studies):
        for b in studies[i+1:]:
            compatible(a,b)
            cases={}
            for c in a['plan']['cases']:
                left=[r for r in a['runs'] if r['case']==c];right=[r for r in b['runs'] if r['case']==c]
                cases[c]={}
                for m in METRICS:
                    x=[r[m]-s[m] for r,s in zip(left,right)]
                    cases[c][m]={'a_better':sum(v<0 for v in x),'ties':sum(v==0 for v in x),
                                 'b_better':sum(v>0 for v in x),'paired_difference':descriptive(x)}
            results.append({'a':a['algorithm_id'],'b':b['algorithm_id'],'by_case':cases})
    return results
