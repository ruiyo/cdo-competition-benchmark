#!/usr/bin/env python3
"""Quality-aware scoring uses fixed, organizer-controlled references."""
import copy
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from ranking_core_test import study
from hidden_ranking import quality_reference,quality_rank

def main():
    a=study('masoie_sdk',20,30,1e-6)
    b=study('ccsa_des_sdk',10,40,1e-6)
    fixed={'X':30.,'Y':30e9}
    r=quality_reference([a,b],fixed)
    stuck=study('fixed_consensus',30,0,0)
    independent=study('nonconsensus',-50,0,1.)
    scores=quality_rank([a,b,stuck,independent],r,1e-5,.8,.01)['ranking']
    by={x['algorithm_id']:x for x in scores}
    assert by['fixed_consensus']['consensus_count']==6
    assert by['fixed_consensus']['joint_success_count']==0
    assert by['nonconsensus']['quality_count']==6
    assert by['nonconsensus']['joint_success_count']==0
    assert scores[0]['algorithm_id']=='ccsa_des_sdk'
    # Adding a case-dependent objective offset or positive scaling must not
    # change quality gain for ordinary non-degenerate spans.
    def transform(s):
        s=copy.deepcopy(s)
        for x in s['runs']:
            scale=4 if x['case']=='X' else 2
            offset=100 if x['case']=='X' else 1e12
            x['fitness']=scale*x['fitness']+offset
        return s
    transformed=[transform(x) for x in (a,b,stuck,independent)]
    r2=quality_reference(transformed[:2],{'X':220.,'Y':1060e9})
    q=quality_rank(transformed,r2,1e-5,.8,.01)['ranking']
    assert [x['algorithm_id'] for x in scores]==[x['algorithm_id'] for x in q]
    for x,y in zip(scores,q):
        assert abs(x['mean_normalized_gain']-y['mean_normalized_gain'])<1e-12
        assert abs(x['mean_combined_loss']-y['mean_combined_loss'])<1e-12
    assert quality_rank([a,b],r,1e-5,.8,.01)['official_ranking_defined'] is False
    print('HIDDEN_QUALITY_RANK_PASS joint_success=true affine_invariance=true candidate_only=true')

if __name__=='__main__':main()
