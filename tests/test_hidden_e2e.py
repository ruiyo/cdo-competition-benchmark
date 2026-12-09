#!/usr/bin/env python3
"""Synthetic hidden multi-case end-to-end test; never uses real hidden data."""
from __future__ import annotations
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'codabench'),str(ROOT/'tools')]
import bridge
from build_bundle import build,make_submission,make_inner_submission,zip_bytes
from contract import unwrap_submission,canonical,digest,read_json,require
from multi_policy import validate_evaluation
from test_hidden_dataset_provider import PROVIDER

def reject(fn):
    try: fn()
    except (ValueError,zipfile.BadZipFile): return
    raise AssertionError('Malformed outer archive accepted')

def main():
    example=ROOT/'examples/rpc_neighbor_search'
    outer=make_submission(example)
    inner=make_inner_submission(example)
    assert unwrap_submission(outer)==inner
    reject(lambda:unwrap_submission(inner))
    reject(lambda:unwrap_submission(zip_bytes({'submission.zip':inner,'extra':b'x'})))
    reject(lambda:unwrap_submission(zip_bytes({'wrong.zip':inner})))
    if os.environ.get('CDO_HIDDEN_TEST_BACKEND')!='docker':
        print('SUBMISSION_WRAPPER_IDENTITY_PASS')
        return
    with tempfile.TemporaryDirectory(prefix='cdo-hidden-e2e-') as tmp:
        r=Path(tmp)
        provider=r/'provider';data=r/'data'
        provider.mkdir(mode=0o700);data.mkdir(mode=0o700)
        def private(path,raw):
            path.write_bytes(raw);path.chmod(0o600)
        code=PROVIDER.replace("if case!='HIDDEN_FUNCTION_01':",
            "if case not in ('HIDDEN_FUNCTION_01','HIDDEN_FUNCTION_02'):")
        code=code.replace('self.d=2','self.d=100').replace("'dimension':2","'dimension':100")
        private(provider/'cdo_private_dataset.py',code.encode())
        private(data/'secret_seed.txt',b'0.37')
        cases=['HIDDEN_FUNCTION_01','HIDDEN_FUNCTION_02']
        seeds=[987654321,987654322]
        plan={'schema':'cdo.test-plan.v1','dataset':{'id':'cdo-hidden-smoke','version':'private-test-1'},
              'cases':cases,'seeds':seeds,'max_fes_per_node':4,'termination':'budget','timeout_seconds':45,
              'max_fes_overrun_per_node':0}
        private(data/'test_plan.json',canonical(plan))
        private(data/'nodes.json',canonical({c:4 for c in cases}))
        key=r/'private.pem';pub=r/'public.pem'
        subprocess.run(['openssl','genpkey','-algorithm','Ed25519','-out',str(key)],check=True)
        key.chmod(0o600)
        subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
        bundle=build(r/'bundle',pub,'cdo-codabench-adapter:0.7','2026-12-03 00:00:00',
                     profile='hidden',plan_path=data/'test_plan.json',nodes_json=data/'nodes.json')
        for kind in ('ingestion','scoring'):
            with zipfile.ZipFile(bundle) as z:
                with zipfile.ZipFile(io.BytesIO(z.read(kind+'.zip'))) as program:
                    program.extractall(r/kind)
        work=r/'work';work.mkdir()
        import argparse
        from pair_scheduler import ScheduledEvaluation
        settings=argparse.Namespace(dataset_mode='hidden-private',
            private_data_dir=data,private_provider_dir=provider,plan=data/'test_plan.json',
            work=work,key=key)
        from run_scale_study import Observer
        observer=Observer()
        def measured_worker():
            worker=bridge.Evaluation(settings)
            worker._profile_observer=observer
            return worker
        evaluator=ScheduledEvaluation(measured_worker(),measured_worker,r/'pair-cache',2,16)
        jobs=bridge.JobManager(evaluator,r/'jobs')
        sock=r/'evaluate.sock'
        with bridge.ThreadingUnixStreamServer(str(sock),bridge.Handler) as server:
            server.jobs=jobs;server.allowed_uid=os.getuid();server.allowed_gid=os.getgid()
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                outer_path=r/'submission-outer.zip';outer_path.write_bytes(outer)
                ingest_input=r/'submission';ingest_input.mkdir()
                (ingest_input/'submission.zip').write_bytes(inner)
                def invoke_ingestion(out):
                    subprocess.run([sys.executable,str(r/'ingestion/ingestion.py'),
                        '--submission',str(ingest_input),'--output',str(out),
                        '--program',str(r/'ingestion'),'--socket',str(sock)],check=True,timeout=300)
                    return read_json(out/'evaluation.json')
                receipt=invoke_ingestion(r/'prediction')
                metrics=validate_evaluation(receipt,evaluator.policy,pub)
                assert len(receipt['receipt']['runs'])==4
                assert receipt['receipt']['submission_sha256']==digest(inner)
                assert all(row['metrics']['fes_total']==16 for row in receipt['receipt']['runs'])
                assert len(observer.observations)==4
                assert sum(x['fes_total'] for x in observer.observations)==64
                assert invoke_ingestion(r/'prediction-retry')==receipt
                pair_files=list(evaluator.directory.glob('*.json'))
                assert len(pair_files)==4
                before_pairs={p:p.read_bytes() for p in pair_files}
                # Remove only the completed-job cache, then recover every signed pair.
                for cached in jobs.store_dir.glob('*.json'):
                    if cached.name!='nonce-cache.json':cached.unlink()
                assert invoke_ingestion(r/'prediction-resume')==receipt
                assert len(observer.observations)==4  # cached pairs are not fresh observations
                assert all(p.read_bytes()==v for p,v in before_pairs.items())
                subprocess.run([sys.executable,str(r/'scoring/scoring.py'),
                    '--input',str(r/'prediction'),'--output',str(r/'score'),
                    '--program',str(r/'scoring')],check=True,timeout=30)
                assert read_json(r/'score/scores.json')==metrics
                for report in (r/'score').glob('*.json'):
                    raw=report.read_text()
                    assert all(c not in raw for c in cases)
                    assert all(str(s) not in raw for s in seeds)
                result=subprocess.check_output([sys.executable,str(ROOT/'codabench/cancel_bridge_job.py'),
                    '--submission',str(outer_path),'--program',str(r/'ingestion'),
                    '--socket',str(sock)],text=True,timeout=20)
                assert 'ALREADY_COMPLETED True' in result and 'JOB_FOUND True' in result
            finally:
                server.shutdown();thread.join(timeout=5);evaluator.close()
        # End-to-end consensus stopping through both Python and C++ Agent SDKs.
        consensus_plan={'schema':'cdo.test-plan.v1','dataset':{'id':'cdo-hidden-smoke','version':'private-test-1'},
            'cases':[cases[0]],'seeds':[seeds[0]],'max_fes_per_node':100,
            'termination':'consensus_or_budget','consensus_tolerance':1e-3,
            'consensus_stable_window':3,'timeout_seconds':120,
            'max_fes_overrun_per_node':100}
        private(data/'consensus_plan.json',canonical(consensus_plan))
        consensus_settings=argparse.Namespace(dataset_mode='hidden-private',
            private_data_dir=data,private_provider_dir=provider,plan=data/'consensus_plan.json',
            work=work,key=key)
        for example in ('rpc_consensus_stop','rpc_consensus_stop_cpp'):
            ce=bridge.Evaluation(consensus_settings)
            payload=make_inner_submission(ROOT/'examples'/example)
            envelope=ce.evaluate(payload)
            validate_evaluation(envelope,ce.policy,pub)
            receipt=envelope['receipt']
            assert receipt['termination_reason']=='consensus'
            assert receipt['consensus_stable_checks']==3 and receipt['consensus_stop_round']==3
            assert receipt['consensus_error']<=1e-3
            assert receipt['fes_per_node']==[3]*4
            assert receipt['metrics']['disagreement']==receipt['consensus_error']
        # The capped hidden round above must finish at exactly the FE threshold.
        # The existing fixed-iteration baseline ports require the soft-budget
        # compatibility plan at this deliberately tiny synthetic threshold.
        soft_plan={k:v for k,v in plan.items() if k!='max_fes_overrun_per_node'}
        private(data/'baseline_plan.json',canonical(soft_plan))
        # Exercise the actual designated SDK baseline packages, not fake scores.
        # Tiny synthetic budgets intentionally allow overshoots; this is a pipeline test.
        args=[sys.executable,str(ROOT/'codabench/run_private_baselines.py'),
              '--provider-dir',str(provider),'--data-dir',str(data),
              '--private-key',str(key),'--public-key',str(pub),
              '--work',str(work),'--plan',str(data/'baseline_plan.json'),'--checkpoint-dir',str(r/'baseline-checkpoints'),
              '--algorithm','CCSA-DES='+str(ROOT/'baselines/ccsa_des_sdk'),
              '--algorithm','MASOIE='+str(ROOT/'work/submissions/masoie_sdk'),'--calibrate','--pair-checkpoints']
        subprocess.run(args+['--output',str(r/'baselines.json')],check=True,timeout=480)
        result=read_json(r/'baselines.json',limit=8*1024*1024)
        assert result['paired_runs_per_algorithm']==4 and result['algorithm_count']==2
        assert result['official_ranking_defined'] is False
        assert len(result['candidate_calibration']['sensitivity'])==6
        assert len(result['candidate_calibration']['joint_quality_sensitivity'])==12
        assert set(result['fixed_consensus_reference_private'])==set(cases)
        assert result['candidate_calibration']['budget_fairness_review_required'] is True
        for alg in result['per_algorithm'].values():
            diag=alg['fixed_consensus_diagnostic']
            assert diag['better_runs']+diag['equal_runs']+diag['worse_runs']==4
            assert -2<=diag['median_symmetric_scaled_gain']<=2
        checkpoint=r/'baseline-checkpoints'
        assert len(list(checkpoint.glob('*.json')))==2
        pair_paths=list((checkpoint/'pairs').glob('*.json'))
        assert len(pair_paths)==8
        before={p:p.read_bytes() for p in pair_paths}
        # Remove complete receipts to simulate interruption just before
        # aggregate publication. The exact signed pairs must be reused.
        for p in checkpoint.glob('*.json'):
            p.unlink()
        subprocess.run(args+['--output',str(r/'baselines-retry.json')],check=True,timeout=90)
        assert read_json(r/'baselines-retry.json',limit=8*1024*1024)==result
        assert all(p.read_bytes()==v for p,v in before.items())
        # Strict budget regression on actual adapted ordinary submissions.
        # 317 exercises a full CCSA round and both final partial batches.
        exact_plan={**plan,'cases':[cases[0]],'seeds':[seeds[0]],
                    'max_fes_per_node':317,'timeout_seconds':120}
        private(data/'exact_plan.json',canonical(exact_plan))
        exact_args=[sys.executable,str(ROOT/'codabench/run_private_baselines.py'),
              '--provider-dir',str(provider),'--data-dir',str(data),
              '--private-key',str(key),'--public-key',str(pub),
              '--work',str(work),'--plan',str(data/'exact_plan.json'),
              '--checkpoint-dir',str(r/'exact-checkpoints'),
              '--algorithm','CCSA-DES-exact='+str(ROOT/'work/submissions/ccsa_des_exact_sdk'),
              '--algorithm','MASOIE-exact='+str(ROOT/'work/submissions/masoie_exact_sdk'),
              '--calibrate','--pair-checkpoints','--output',str(r/'exact.json')]
        subprocess.run(exact_args,check=True,timeout=360)
        exact=read_json(r/'exact.json',limit=8*1024*1024)
        assert exact['candidate_calibration']['budget_fairness_review_required'] is False
        for alg in exact['per_algorithm'].values():
            assert alg['actual_fes_per_node_range']==[317,317]
            assert alg['max_relative_fe_overrun']==0
            assert alg['runs'][0]['fes_total']==317*4
    print('HIDDEN_MULTI_E2E_PASS cases=2 seeds=2 signed_runs=4 retry=verified cancel_identity=verified')
    print('PRIVATE_BASELINE_CALIBRATION_PASS synthetic_runs=8 candidate_policies=6 checkpoint_retry=verified')

if __name__=='__main__':main()
