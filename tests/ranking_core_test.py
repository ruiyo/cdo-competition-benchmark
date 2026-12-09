#!/usr/bin/env python3
"""Candidate ranking tests: synthetic fixtures only, never calibration results."""
import copy
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ranking_core import build_reference,rank,policy,score,paired_diagnostics,digest,validate_study

def study(algo,f,comm,error):
    plan={'schema':'cdo.test-plan.v1','dataset':{'id':'fixture','version':'test'},
          'cases':['X','Y'],'seeds':[1,2,3],'termination':'budget',
          'max_fes_per_node':100,'timeout_seconds':60}
    rows=[]
    for c,n,scale in [('X',2,1),('Y',3,1e9)]:
        for seed in plan['seeds']:
            rows.append({'case':c,'seed':seed,'fitness':f*scale,'disagreement':error,
                         'communication_cost_mean':float(comm),'fes_per_node':[102]*n,'fes_total':102*n,
                         'fes_overrun_max':2,'communication_events_total':comm*n,
                         'communicated_population_total':0})
    return {'schema':'cdo.ranking-study.v1','algorithm_id':algo,'source_sha256':'a'*64,
            'evaluator_commit':'b'*40,'runtime':{'backend':'docker','channel':'unix','transport':'binary'},
            'plan':plan,'nodes_by_case':{'X':2,'Y':3},'runs':rows}

def rejects(fn):
    try:fn()
    except (ValueError,TypeError,KeyError):return
    raise AssertionError('Invalid study/policy accepted')

def main():
    a=study('masoie_sdk',20,30,1e-6);b=study('ccsa_des_sdk',10,40,1e-6)
    ref=build_reference([a,b]);p=policy(1e-5,.8)
    assert digest(ref)==digest(build_reference([b,a]))
    assert not ref['formal_budget'] and not ref['official_ranking_defined']
    s=score(a,ref,p)
    assert s['runs'][0]['fitness_loss']==s['runs'][3]['fitness_loss']
    better=study('better',5,20,1e-6)
    bad=study('no_consensus',-1e10,0,1e-3)
    assert score(better,ref,p)['mean_combined_loss']<s['mean_combined_loss']
    ranking=rank([a,b,better,bad],ref,p)['ranking']
    assert ranking[0]['algorithm_id']=='better' and ranking[-1]['algorithm_id']=='no_consensus'
    assert ranking[-1]['failed_runs']==6
    before=score(a,ref,p)
    rank([a,b,bad,better],ref,p)
    assert score(a,ref,p)==before
    tied=copy.deepcopy(a);tied['algorithm_id']='tie'
    assert [r['rank'] for r in rank([a,tied],ref,p)['ranking']]==[1,1]
    zero=build_reference([study('masoie_sdk',0,0,0),study('ccsa_des_sdk',0,0,0)])
    assert zero['anchors']['X']['fitness_scale']>0
    assert score(study('negative',-1,0,0),zero,p)['mean_fitness_loss']<.5
    assert score(study('positive',1,0,0),zero,p)['mean_fitness_loss']>.5
    boundary=study('boundary',10,40,1e-5)
    assert score(boundary,ref,p)['failed_runs']==0
    assert score(boundary,ref,policy(1e-7,.8))['failed_runs']==6
    pair=paired_diagnostics([a,b])[0]['by_case']['X']
    assert pair['fitness']['a_better']==0 and pair['fitness']['b_better']==3
    assert pair['communication_cost_mean']['a_better']==3
    for mutation in [
        lambda s:s['runs'].pop(),
        lambda s:s['runs'].__setitem__(1,copy.deepcopy(s['runs'][0])),
        lambda s:s['runs'][0]['fes_per_node'].__setitem__(0,99),
        lambda s:s['runs'][0].__setitem__('communication_cost_mean',0),
        lambda s:s['runs'][0].__setitem__('fes_total',0),
        lambda s:s['runs'][0].__setitem__('fitness',float('nan')),
        lambda s:s['runs'][0].__setitem__('disagreement',-1),
        lambda s:s['runs'][0].__setitem__('fes_overrun_max',0),
        lambda s:s['runtime'].__setitem__('backend','process'),
    ]:
        bad_study=copy.deepcopy(a);mutation(bad_study)
        rejects(lambda:validate_study(bad_study))
    # The strict-budget engineering pair is distinct from the legacy references.
    exact=[]
    for source,ident in ((a,'masoie_exact_sdk'),(b,'ccsa_des_exact_sdk')):
        item=copy.deepcopy(source);item['algorithm_id']=ident
        item['plan']['max_fes_overrun_per_node']=0
        for row in item['runs']:
            n=len(row['fes_per_node']);row['fes_per_node']=[100]*n
            row['fes_total']=100*n;row['fes_overrun_max']=0
        exact.append(item)
    exact_ref=build_reference(exact)
    assert exact_ref['plan']['max_fes_overrun_per_node']==0
    assert {x['algorithm_id'] for x in exact_ref['references']}=={'masoie_exact_sdk','ccsa_des_exact_sdk'}
    assert not exact_ref['official_ranking_defined']
    rejects(lambda:build_reference([a,exact[1]]))
    uncapped=copy.deepcopy(exact)
    for x in uncapped:x['plan'].pop('max_fes_overrun_per_node')
    rejects(lambda:build_reference(uncapped))
    mismatched=copy.deepcopy(b);mismatched['evaluator_commit']='c'*40
    rejects(lambda:build_reference([a,mismatched]))
    rejects(lambda:rank([a,a],ref,p))
    rejects(lambda:policy(0,.8))
    rejects(lambda:policy(1e-5,1))
    print('RANKING_CORE_PASS: scale, negative/zero values, consensus priority, cohort invariance, ties and invalid studies')
if __name__=='__main__':main()
