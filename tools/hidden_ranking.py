"""Organizer-only quality-aware candidate scoring for hidden studies.

No official rank is defined. A fixed feasible common decision is a diagnostic,
not an optimum. Scale is frozen from designated baselines and the fixed
reference; objective offsets do not determine the quality scale.
"""
from __future__ import annotations
import math
import statistics
from ranking_core import require,finite,validate_study,compatible,build_reference,digest


def quality_reference(studies,fixed):
    reference=build_reference(studies)
    require(set(fixed)==set(reference['plan']['cases']) and
            all(finite(v) for v in fixed.values()),'Invalid fixed consensus reference')
    anchors={}
    for case,f0 in fixed.items():
        # Include observed baseline dispersion rather than absolute fitness.
        vals=[r['fitness'] for s in studies for r in s['runs'] if r['case']==case]
        span=max(vals+[f0])-min(vals+[f0])
        require(math.isfinite(span),'Non-finite quality scale')
        anchors[case]={'fixed_fitness':f0,'fitness_scale':max(span,1e-12),
                       'communication_scale':reference['anchors'][case]['communication_scale']}
    return {**reference,'schema':'cdo.hidden-quality-reference.v1',
            'quality_anchors':anchors}


def quality_rank(studies,reference,tolerance,weight,min_gain):
    require(finite(tolerance) and tolerance>0 and finite(weight) and 0<weight<1
            and finite(min_gain) and 0<=min_gain<=1,'Invalid candidate parameters')
    require(reference['schema']=='cdo.hidden-quality-reference.v1' and
            reference['official_ranking_defined'] is False,'Invalid quality reference')
    require(studies and len({s['algorithm_id'] for s in studies})==len(studies),
            'Duplicate or missing studies')
    require(set(reference['quality_anchors'])==set(reference['plan']['cases']),
            'Incomplete quality anchors')
    scores=[]
    for study in studies:
        validate_study(study);compatible(study,reference)
        rows=[]
        for r in study['runs']:
            a=reference['quality_anchors'][r['case']]
            require(all(finite(a[k]) for k in ('fixed_fitness','fitness_scale','communication_scale'))
                    and a['fitness_scale']>0 and a['communication_scale']>0,'Invalid quality anchor')
            gain=(a['fixed_fitness']-r['fitness'])/a['fitness_scale']
            require(math.isfinite(gain),'Invalid normalized quality gain')
            q=.5-math.atan(gain)/math.pi
            cost=r['communication_cost_mean'];scale=a['communication_scale']
            h=1/(1+scale/cost) if cost else 0.
            consensus=r['disagreement']<=tolerance
            quality=gain>=min_gain
            rows.append({'case':r['case'],'seed':r['seed'],
                         'normalized_gain':gain,'consensus_met':consensus,
                         'quality_met':quality,'joint_success':consensus and quality,
                         'combined_loss':weight*q+(1-weight)*h})
        mean=lambda k:statistics.fmean(r[k] for r in rows)
        scores.append({'algorithm_id':study['algorithm_id'],
                       'joint_success_count':sum(r['joint_success'] for r in rows),
                       'consensus_count':sum(r['consensus_met'] for r in rows),
                       'quality_count':sum(r['quality_met'] for r in rows),
                       'run_count':len(rows),'mean_combined_loss':mean('combined_loss'),
                       'mean_normalized_gain':mean('normalized_gain'),'runs':rows})
    key=lambda x:(-x['joint_success_count'],x['mean_combined_loss'])
    scores.sort(key=lambda x:(key(x),x['algorithm_id']))
    previous=None
    for i,row in enumerate(scores,1):
        k=key(row)
        if k!=previous: position=i;previous=k
        row['rank']=position
    return {'schema':'cdo.hidden-quality-ranking.v1','official_ranking_defined':False,
            'reference_sha256':digest(reference),'consensus_tolerance':tolerance,
            'fitness_weight':weight,'minimum_normalized_gain':min_gain,
            'ordering':'joint_success_count_desc_then_mean_combined_loss_asc',
            'ranking':scores}
