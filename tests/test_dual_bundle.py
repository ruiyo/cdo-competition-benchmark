#!/usr/bin/env python3
"""Dual-phase package, signed-score isolation, and privacy regression."""
from __future__ import annotations
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'codabench'))
from build_dual_bundle import build_dual, ROUTES, VALIDATION_PLAN
from contract import canonical, signature, make_bridge_request, digest, MAX_RECEIPT
from multi_policy import make_policy, make_receipt, validate_evaluation, ordered_pairs, wait_seconds
from codabench_multi_test import audit_fixture, source_review_fixture

def rejects(fn):
    try:
        fn()
    except (ValueError, subprocess.CalledProcessError):
        return
    raise AssertionError('Unsafe dual-phase operation accepted')

def keypair(root,name):
    key=root/(name+'.key'); pub=root/(name+'.pub')
    subprocess.run(['openssl','genpkey','-algorithm','Ed25519','-out',str(key)],check=True)
    key.chmod(0o600)
    subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
    return key,pub

def signed_fixture(policy,key):
    rows=[]
    for i,(case,seed) in enumerate(ordered_pairs(policy)):
        n=policy['nodes_by_case'][case] if 'nodes_by_case' in policy else policy['nodes']
        f=policy['max_fes_per_node']
        row={'status':'pass','dataset':policy['dataset'],'algorithm_id':'dual_fixture',
             'trust_model':'docker_isolated_prototype','case':case,'seed':seed,
             'fes_per_node':[f]*n,'fes_total':f*n,'communication_events_total':2*n,
             'communicated_population_total':3*n,'communication_cost_mean':5.,
             'communication_audit':audit_fixture(n),'source_review':source_review_fixture(),
             'metrics':{'fitness':float(i+10),'disagreement':.01}}
        if policy['termination']=='consensus_or_budget':
            row.update({'termination_reason':'budget','consensus_error':None,
                        'consensus_stable_checks':0,'consensus_stop_round':None})
        rows.append(row)
    summary={'status':'pass','dataset':policy['dataset'],'backend':'docker',
             'transport':'binary','channel':'unix','algorithm_id':'dual_fixture',
             'language':'python','passed_runs':len(rows),'total_runs':len(rows)}
    receipt=make_receipt(b'trusted-fixture',{'algorithm_id':'dual_fixture','language':'python'},
                         summary,rows,policy)
    return {'receipt':receipt,'signature':signature(receipt,key)}

def main():
    with tempfile.TemporaryDirectory(prefix='cdo-dual-regression-') as tmp:
        root=Path(tmp)
        vk,vp=keypair(root,'validation')
        tk,tp=keypair(root,'test')
        hidden={'schema':'cdo.test-plan.v1','dataset':{'id':'cdo-hidden-dual-fixture',
                'version':'synthetic-1'},'cases':['SYNTHETIC_PRIVATE_CASE_X','SYNTHETIC_PRIVATE_CASE_Y'],
                'seeds':[987654321,987654322],'max_fes_per_node':40,'termination':'consensus_or_budget',
                'consensus_tolerance':0.001,'consensus_stable_window':3,'consensus_error_mode':'sum',
                'timeout_seconds':90,'max_fes_overrun_per_node':0}
        hp=root/'hidden.json';np=root/'nodes.json'
        hp.write_bytes(canonical(hidden));hp.chmod(0o600)
        np.write_bytes(canonical({c:4 for c in hidden['cases']}));np.chmod(0o600)
        schedule=('2027-01-01 00:00:00','2027-02-01 00:00:00',
                  '2027-02-01 00:00:00','2027-02-02 00:00:00')
        image='cdo-codabench-adapter:0.7'
        rejects(lambda:build_dual(root/'bad-date',vp,tp,image,
            schedule[0],schedule[2],schedule[0],schedule[3],hp,np))
        rejects(lambda:build_dual(root/'same-key',vp,vp,image,*schedule,hp,np))
        # Formal candidate metadata only: no actual 3-million-FE run here.
        formal=ROOT/'test_plans/codabench_validation_formal_candidate.json'
        formal_policy=make_policy(json.loads(formal.read_text()))
        assert len(ordered_pairs(formal_policy))==84
        assert formal_policy['max_fes_per_node']==3000000
        assert formal_policy['max_fes_overrun_per_node']==3000
        envelope=signed_fixture(formal_policy,vk)
        assert len(canonical(envelope))<MAX_RECEIPT-4096
        validate_evaluation(envelope,formal_policy,vp)
        limit=wait_seconds(formal_policy)+600
        rejects(lambda:build_dual(root/'formal-no-limit',vp,tp,image,*schedule,hp,np,
                                  validation_plan=formal))
        rejects(lambda:build_dual(root/'formal-no-queue',vp,tp,image,*schedule,hp,np,
                                  validation_plan=formal,validation_execution_seconds=limit))
        formal_bundle=build_dual(root/'formal',vp,tp,image,*schedule,hp,np,
                         validation_plan=formal,validation_execution_seconds=limit,
                         queue='synthetic-approved-queue')
        with zipfile.ZipFile(formal_bundle) as z:
            conf=json.loads(z.read('competition.yaml'))
            assert conf['phases'][0]['execution_time_limit']==limit
            assert conf['phases'][1]['execution_time_limit']==7200
            assert json.loads(z.read('starting_kit/validation_plan.json'))==json.loads(formal.read_text())
        hp.chmod(0o644)
        rejects(lambda:build_dual(root/'unsafe-plan',vp,tp,image,*schedule,hp,np))
        hp.chmod(0o600)
        bundle=build_dual(root/'bundle',vp,tp,image,*schedule,hp,np)
        assert bundle.stat().st_mode&0o077==0 and bundle.parent.stat().st_mode&0o077==0
        assert wait_seconds(make_policy(json.loads(VALIDATION_PLAN.read_text())))<=7200
        policies={}
        with zipfile.ZipFile(bundle) as z:
            assert z.testzip() is None
            conf=json.loads(z.read('competition.yaml'))
            assert conf['auto_run_submissions'] and not conf['registration_auto_approve']
            assert not conf['make_programs_available'] and not conf['make_input_data_available']
            assert not conf['enable_detailed_results']
            assert [x['tasks'] for x in conf['phases']]==[[0],[1]]
            assert conf['phases'][0]['end']<=conf['phases'][1]['start']
            assert conf['phases'][1]['max_submissions']==1
            assert not conf['phases'][1]['auto_migrate_to_this_phase']
            assert not conf['leaderboards'][0]['hidden'] and conf['leaderboards'][1]['hidden']
            for ph in conf['phases']:
                assert ph['hide_output'] and ph['hide_prediction_output'] and ph['hide_score_output']
                assert not ph['accepts_only_result_submissions']
            assert not {'ingestion.zip','scoring.zip'} & set(z.namelist())
            for name in z.namelist():
                if name.startswith('starting_kit/') or name.startswith('pages/') or name=='competition.yaml':
                    raw=z.read(name)
                    assert all(c.encode() not in raw for c in hidden['cases'])
                    assert all(str(s).encode() not in raw for s in hidden['seeds'])
                    assert b'BEGIN PRIVATE KEY' not in raw
                assert not any(x in name for x in ('cdo_private_dataset.py','hidden.json','nodes.json','private.pem'))
            for i,phase in enumerate(('validation','test')):
                for kind in ('ingestion','scoring'):
                    name=conf['tasks'][i][kind+'_program']
                    assert name==phase+'_'+kind+'.zip'
                    with zipfile.ZipFile(io.BytesIO(z.read(name))) as sub:
                        assert sub.testzip() is None
                        pol=json.loads(sub.read('policy.json'))
                        if phase in policies: assert pol==policies[phase]
                        policies[phase]=pol
                        assert sub.read('public.pem')==(vp if phase=='validation' else tp).read_bytes()
                        assert (ROUTES[phase] if kind=='ingestion' else '--score-phase '+phase) in sub.read('metadata.yaml').decode()
                        assert 'private.pem' not in sub.namelist()
                        if kind=='scoring':
                            sub.extractall(root/(phase+'-scoring'))
        val,test=policies['validation'],policies['test']
        assert len(val['cases'])==28 and len(ordered_pairs(val))==56
        assert test['cases']==hidden['cases']
        assert digest(canonical(val))!=digest(canonical(test))
        assert make_bridge_request('evaluate',val,b'same')['job_id']!=make_bridge_request('evaluate',test,b'same')['job_id']
        ve,te=signed_fixture(val,vk),signed_fixture(test,tk)
        for phase,policy,pub,envelope,wrong in [('validation',val,vp,ve,te),('test',test,tp,te,ve)]:
            metrics=validate_evaluation(envelope,policy,pub)
            rejects(lambda:validate_evaluation(wrong,policy,pub))
            report=root/(phase+'-prediction');report.mkdir()
            (report/'evaluation.json').write_bytes(canonical(envelope))
            score=root/(phase+'-score')
            prog=root/(phase+'-scoring')
            cmd=[sys.executable,str(prog/'scoring.py'),'--program',str(prog),'--input',str(report)]
            subprocess.run(cmd+['--output',str(score),'--score-phase',phase],check=True)
            result=json.loads((score/'scores.json').read_text())
            assert result=={phase+'_'+k:v for k,v in metrics.items()}
            assert set(result)=={c['key'] for c in conf['leaderboards'][0 if phase=='validation' else 1]['columns']}
            denied=root/(phase+'-wrong-namespace')
            proc=subprocess.run(cmd+['--output',str(denied),'--score-phase',
                         'test' if phase=='validation' else 'validation'],capture_output=True)
            assert proc.returncode!=0 and not (denied/'scores.json').exists()
            if phase=='test':
                for file in score.glob('*.json'):
                    raw=file.read_text()
                    assert all(c not in raw for c in hidden['cases'])
                    assert all(str(s) not in raw for s in hidden['seeds'])
        rejects(lambda:build_dual(root/'bundle',vp,tp,image,*schedule,hp,np))
    print('DUAL_BUNDLE_CONTRACT_PASS public_cases=28 hidden_phase=isolated signed_score_namespaces=true')
if __name__=='__main__':
    main()
