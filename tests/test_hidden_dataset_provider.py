#!/usr/bin/env python3
"""Exercise the private DatasetProvider contract without publishing hidden data.

The provider and objective below are synthetic test fixtures only. The real
competition provider and function definitions must remain on the trusted host.
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'codabench'))
import bridge
from standard_dataset import load_private_dataset,validate_provider
from validate_private_dataset import validate as validate_private_dataset
import rpc_competition
from multi_policy import make_policy,validate_policy,score_columns,aggregate,validate_evaluation
from build_bundle import build as build_public_bundle

PROVIDER="""from pathlib import Path
import math
class Oracle:
    def __init__(self,secret):
        self.secret=secret
        self.n=4
        self.d=2
        self.bounds=(-2.0,2.0)
    def neighbor_weights(self,node):
        return {(node-1)%self.n:0.5,(node+1)%self.n:0.5}
    def evaluate(self,node,points):
        target=self.secret+(node-1.5)*0.1
        return [sum((float(v)-target)**2 for v in x)+0.01*node for x in points]
class HiddenDataset:
    identity={'id':'cdo-hidden-smoke','version':'private-test-1'}
    def __init__(self,secret): self.secret=secret
    def case_info(self,case):
        if case!='HIDDEN_FUNCTION_01': raise ValueError('Unknown private case')
        return {'id':case,'nodes':4,'dimension':2,'lower_bound':-2.0,'upper_bound':2.0}
    def public_catalog(self):
        return {'schema':'cdo.dataset.v1','dataset':self.identity,'track':'hidden-private'}
    def create_local_oracle(self,case):
        self.case_info(case)
        return Oracle(self.secret)
    def score_solutions(self,case,x):
        import numpy as np
        self.case_info(case)
        x=np.asarray(x,dtype=float)
        center=x.mean(axis=0)
        local=[sum((float(v)-(self.secret+(i-1.5)*0.1))**2 for v in center)+0.01*i for i in range(4)]
        return {'fitness':float(sum(local)/4),
                'global_mean_local':float(sum(local)/4),
                'disagreement':float(np.linalg.norm(x-center,axis=1).mean())}
def create_dataset(data_root):
    secret=float((Path(data_root)/'secret_seed.txt').read_text().strip())
    return HiddenDataset(secret)
"""

def zero_audit(n):
    zero='0'*64
    return {'schema':'cdo.communication-audit.v1','events':0,'chain_sha256':zero,
            'events_per_sender':[0]*n,'chain_sha256_per_sender':[zero]*n,
            'events_per_receiver':[0]*n,'unique_outbound_peers_per_sender':[0]*n,
            'unique_inbound_senders_per_receiver':[0]*n,
            'max_sender_event_share':0.0,'max_receiver_event_share':0.0,
            'max_sender_peer_coverage':0.0,'max_receiver_source_coverage':0.0,
            'sender_event_hhi':0.0,'receiver_event_hhi':0.0,
            'centralization_review_required':False,'centralization_review_reasons':[]}

def main():
    with tempfile.TemporaryDirectory(prefix='cdo-hidden-provider-test-') as tmp:
        root=Path(tmp)
        provider_dir=root/'provider';data_dir=root/'private-data'
        provider_dir.mkdir(mode=0o700);data_dir.mkdir(mode=0o700)
        (provider_dir/'cdo_private_dataset.py').write_text(PROVIDER,encoding='utf-8')
        (provider_dir/'cdo_private_dataset.py').chmod(0o600)
        (data_dir/'secret_seed.txt').write_text('0.37',encoding='ascii')
        (data_dir/'secret_seed.txt').chmod(0o600)
        ds=load_private_dataset(provider_dir,data_dir)
        oracle_a=ds.create_local_oracle('HIDDEN_FUNCTION_01')
        oracle_b=ds.create_local_oracle('HIDDEN_FUNCTION_01')
        assert oracle_a.evaluate(0,[[0.1,-0.2]])==oracle_b.evaluate(0,[[0.1,-0.2]])
        catalog=json.dumps(ds.public_catalog(),sort_keys=True)
        assert ds.identity['id']=='cdo-hidden-smoke'
        assert 'HIDDEN_FUNCTION_01' not in catalog and 'secret_seed' not in catalog and '0.37' not in catalog
        assert 'cases' not in ds.public_catalog() and 'functions' not in ds.public_catalog()
        # A public bundle must not contain the private provider, plan or secret sentinel.
        key=root/'public-key.pem';private_key=root/'private-key.pem'
        subprocess.run(['openssl','genpkey','-algorithm','Ed25519','-out',str(private_key)],check=True)
        private_key.chmod(0o600)
        subprocess.run(['openssl','pkey','-in',str(private_key),'-pubout','-out',str(key)],check=True)
        bundle=build_public_bundle(root/'public-bundle',key,'cdo-codabench-adapter:0.7',
                                   '2026-12-03 00:00:00')
        def archive_texts(data):
            texts=[]
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for name in z.namelist():
                    raw=z.read(name)
                    if name.lower().endswith('.zip'):
                        texts.extend(archive_texts(raw))
                    else:
                        texts.append(name+' '+raw.decode('utf-8','ignore'))
            return '\\n'.join(texts)
        packaged=archive_texts(bundle.read_bytes())
        for sentinel in ('HIDDEN_FUNCTION_01','0.37','secret_seed.txt',
                         'cdo_private_dataset.py','test_plan.json'):
            assert sentinel not in packaged,sentinel

        info=ds.case_info('HIDDEN_FUNCTION_01')
        assert info['nodes']==4 and info['dimension']==2

        # Run an actual SDK submission against the injected private provider.
        work=root/'work';work.mkdir()
        plan={'schema':'cdo.test-plan.v1','dataset':ds.identity,
              'cases':['HIDDEN_FUNCTION_01'],'seeds':[2026],
              'max_fes_per_node':4,'termination':'budget','timeout_seconds':30}
        plan_path=data_dir/'test_plan.json';plan_path.write_text(json.dumps(plan),encoding='utf-8')
        plan_path.chmod(0o600)
        nodes_path=data_dir/'nodes.json'
        nodes_path.write_text(json.dumps({'HIDDEN_FUNCTION_01':4}),encoding='utf-8')
        nodes_path.chmod(0o600)
        private_validation=validate_private_dataset(provider_dir,data_dir)
        assert private_validation['status']=='pass'
        assert private_validation['case_count']==1 and private_validation['paired_runs']==1
        assert private_validation['public_catalog_opaque'] is True
        bundle_cases=[f'private_case_{i:02d}' for i in range(12)]
        bundle_nodes={case:(20,40,81)[i%3] for i,case in enumerate(bundle_cases)}
        bundle_plan={'schema':'cdo.test-plan.v1','dataset':ds.identity,
                     'cases':bundle_cases,'seeds':[987654321,987654322],
                     'max_fes_per_node':2000,'termination':'budget','timeout_seconds':240}
        bundle_plan_path=data_dir/'bundle_plan.json'
        bundle_plan_path.write_text(json.dumps(bundle_plan),encoding='utf-8')
        bundle_plan_path.chmod(0o600)
        bundle_nodes_path=data_dir/'bundle_nodes.json'
        bundle_nodes_path.write_text(json.dumps(bundle_nodes),encoding='utf-8')
        bundle_nodes_path.chmod(0o600)
        hidden_policy_path=root/'hidden-policy.json'
        hidden_bundle=build_public_bundle(root/'hidden-bundle',root/'public-key.pem',
            'cdo-codabench-adapter:0.7','2026-12-03 00:00:00',profile='hidden',
            policy_output=hidden_policy_path,plan_path=bundle_plan_path,nodes_json=bundle_nodes_path)
        assert hidden_policy_path.is_file() and hidden_policy_path.stat().st_mode&0o077==0
        assert hidden_bundle.stat().st_mode&0o077==0
        assert hidden_bundle.parent.stat().st_mode&0o077==0
        def rejected_hidden_output(output,policy_output=None):
            try:
                build_public_bundle(output,root/'public-key.pem','cdo-codabench-adapter:0.7',
                    '2026-12-03 00:00:00',profile='hidden',policy_output=policy_output,
                    plan_path=bundle_plan_path,nodes_json=bundle_nodes_path)
            except ValueError:
                return
            raise AssertionError('Unsafe hidden output accepted')
        exposed=root/'exposed-output';exposed.mkdir(mode=0o755);exposed.chmod(0o755)
        rejected_hidden_output(exposed)
        rejected_hidden_output(ROOT/'unsafe-hidden-output')
        rejected_hidden_output(hidden_bundle.parent)
        rejected_hidden_output(root/'other-hidden-bundle',exposed/'policy.json')
        link=root/'linked-output';link.symlink_to(exposed,target_is_directory=True)
        rejected_hidden_output(link)
        subprocess.run([sys.executable,str(ROOT/'tests/codabench_privacy_test.py'),
                        '--bundle-dir',str(root/'hidden-bundle')],check=True)
        with zipfile.ZipFile(hidden_bundle) as z:
            config=json.loads(z.read('competition.yaml'))
            assert not config['make_programs_available'] and not config['make_input_data_available']
            assert config['phases'][0]['hide_output'] and config['phases'][0]['hide_prediction_output']
            assert config['phases'][0]['hide_score_output'] and config['leaderboards'][0]['hidden']
            assert config['phases'][0]['execution_time_limit']==7200
            assert len(config['leaderboards'][0]['columns'])==48
            assert 'private_case_00' not in z.read('competition.yaml').decode()
            assert 'private_case_00' not in z.read('pages/overview.md').decode()
            assert '987654321' not in z.read('competition.yaml').decode()
            assert '987654321' not in z.read('pages/overview.md').decode()
            for name in z.namelist():
                if name.startswith('starting_kit/'):
                    raw=z.read(name)
                    if name.lower().endswith('.zip'):
                        assert 'HIDDEN_FUNCTION_01' not in archive_texts(raw)
                    else:
                        visible=raw.decode('utf-8','ignore')
                        assert 'HIDDEN_FUNCTION_01' not in visible
                        assert '987654321' not in visible
                        assert '0.37' not in visible
                        assert 'secret_seed.txt' not in visible
            with zipfile.ZipFile(io.BytesIO(z.read('scoring.zip'))) as scoring:
                private_policy=scoring.read('policy.json').decode()
                assert 'private_case_00' in private_policy
                assert '987654321' in private_policy
                assert 'nodes_by_case' in private_policy
        key_path=private_key
        bridge_args=argparse.Namespace(dataset_mode='hidden-private',private_data_dir=data_dir,
            private_provider_dir=provider_dir,plan=plan_path,work=work,key=key_path)
        if os.environ.get('CDO_HIDDEN_TEST_BACKEND','process')=='docker':
            bridge_evaluation=bridge.Evaluation(bridge_args)
            assert bridge_evaluation.dataset.identity==ds.identity
            inner=io.BytesIO()
            with zipfile.ZipFile(inner,'w',compression=zipfile.ZIP_DEFLATED) as z:
                submission_root=ROOT/'examples/rpc_neighbor_search'
                for source in sorted(submission_root.rglob('*')):
                    if source.is_file():
                        z.write(source,source.relative_to(submission_root).as_posix())
            envelope=bridge_evaluation.evaluate(inner.getvalue())
            metrics=validate_evaluation(envelope,bridge_evaluation.policy,key)
            assert metrics['fes_total']==16 and envelope['receipt']['dataset']==ds.identity
            print('HIDDEN_DATASET_BRIDGE_PASS: private provider, Unix-socket Docker agents, signed hidden receipt')
        else:
            def fake_run(cmd,**kwargs):
                return SimpleNamespace(stdout=b'ED25519' if cmd[0]=='openssl' else b'',returncode=0)
            with patch('subprocess.run',side_effect=fake_run):
                bridge_evaluation=bridge.Evaluation(bridge_args)
            assert bridge_evaluation.dataset.identity==ds.identity
            assert bridge_evaluation.policy['nodes']==4
        out=root/'private-report'
        backend=os.environ.get('CDO_HIDDEN_TEST_BACKEND','process')
        args=argparse.Namespace(work=work,submission=ROOT/'examples/rpc_neighbor_search',
             plan=plan_path,output=out,backend=backend,transport='jsonl',channel='stdio')
        assert rpc_competition.test(args,dataset=ds)==0
        summary=json.loads((out/'summary.json').read_text())
        public_catalog=json.loads((out/'dataset.json').read_text())
        assert summary['status']=='pass' and summary['passed_runs']==1
        assert public_catalog['dataset']==ds.identity
        assert 'HIDDEN_FUNCTION_01' not in json.dumps(public_catalog)
        assert '0.37' not in json.dumps(public_catalog)

        # The hidden policy binds actual provider node counts, while score
        # columns and aggregate keys do not reveal private case identifiers.
        multi_plan={'schema':'cdo.test-plan.v1','dataset':ds.identity,
                    'cases':['HIDDEN_FUNCTION_01','HIDDEN_FUNCTION_02'],
                    'seeds':[2026,2027],'max_fes_per_node':4,
                    'termination':'budget','timeout_seconds':30}
        nodes={'HIDDEN_FUNCTION_01':4,'HIDDEN_FUNCTION_02':8}
        policy=make_policy(multi_plan,nodes)
        assert validate_policy(policy)==policy
        columns=score_columns(policy)
        assert all('HIDDEN_FUNCTION' not in title+key for title,key,_ in columns)
        rows=[]
        for case in multi_plan['cases']:
            n=nodes[case]
            for seed in multi_plan['seeds']:
                rows.append({'case':case,'seed':seed,'fes_per_node':[4]*n,
                    'communication_events_total':0,'communicated_population_total':0,
                    'communication_audit':zero_audit(n),
                    'metrics':{'fitness':1.0,'disagreement':0.0,
                               'communication_cost_mean':0.0,'fes_total':4*n}})
        scores=aggregate(rows,policy)
        assert set(scores)=={
            'hidden_01_fitness','hidden_01_disagreement','hidden_01_communication_cost_mean','hidden_01_fes_total',
            'hidden_02_fitness','hidden_02_disagreement','hidden_02_communication_cost_mean','hidden_02_fes_total'}
        assert 'HIDDEN_FUNCTION' not in json.dumps(scores)

        # Reject public/repository paths, symlinks and a provider catalog that leaks cases.
        try:
            load_private_dataset(ROOT/'tools',data_dir)
            raise AssertionError('Public repository provider path was accepted')
        except ValueError:
            pass
        link=data_dir/'linked-secret'
        link.symlink_to(data_dir/'secret_seed.txt')
        try:
            load_private_dataset(provider_dir,data_dir)
            raise AssertionError('Private data symlink was accepted')
        except ValueError:
            pass
        link.unlink()
        ds.public_catalog=lambda:{'schema':'cdo.dataset.v1','dataset':ds.identity,
                                  'track':'hidden-private','cases':['HIDDEN_FUNCTION_01']}
        try:
            validate_provider(ds,hidden=True)
            raise AssertionError('Leaky public catalog was accepted')
        except ValueError:
            pass
    print('HIDDEN_DATASET_PROVIDER_PASS: private provider load, '+backend+' local-oracle execution, opaque catalog and score identifiers')

if __name__=='__main__':
    main()
