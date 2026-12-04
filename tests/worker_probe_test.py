#!/usr/bin/env python3
"""Exercise the probe against both actual Codabench input layouts."""
import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--bundle-dir',type=Path,required=True)
    a=p.parse_args();base=a.bundle_dir.resolve()
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);b=root/'bundle';b.mkdir()
        with zipfile.ZipFile(base/'CDO_Worker_Probe_v0811.zip') as z:
            assert z.testzip() is None;z.extractall(b)
        cfg=json.loads((b/'competition.yaml').read_text())
        assert cfg['version']==2 and 'docker_image' not in cfg and 'queue' not in cfg
        assert cfg['phases'][0]['accepts_only_result_submissions'] and cfg['leaderboards'][0]['hidden']
        assert 'ingestion_program' not in cfg['tasks'][0]
        assert (b/'scoring.zip').read_bytes()==(base/'CDO_Worker_Probe_Scoring_v0811.zip').read_bytes()
        with zipfile.ZipFile(b/'scoring.zip') as z:
            assert set(z.namelist())=={'worker_probe.py','metadata.yaml'}
            z.extractall(root/'program')
        with zipfile.ZipFile(base/'CDO_Probe_Submission.zip') as z:
            assert z.namelist()==['probe_request.txt'];marker=z.read('probe_request.txt')
        assert marker==b'CDO_WORKER_PROBE_V081\n'
        cases=[
            ('legacy_clean',None,{'probe_request.txt':marker},True),
            ('legacy_metadata',None,{'probe_request.txt':marker,'metadata':b'exitCode: 0\n'},True),
            ('modern',{'probe_request.txt':marker},{'metadata':b'exitCode: 0\n','probe_request.txt':marker},True),
            ('modern_local_results',{'probe_request.txt':marker,'metadata':b'exitCode: 0\n'},None,True),
            ('empty_original',{}, {'probe_request.txt':marker,'metadata':b'exitCode: 0\n'},True),
            ('wrong_marker',None,{'probe_request.txt':b'wrong'},False),
            ('extra_code',None,{'probe_request.txt':marker,'extra.py':b'raise RuntimeError()'},False),
            ('wrong_original',{'competition.yaml':b'{}'},{'probe_request.txt':marker},False),
            ('missing_marker',None,{'metadata':b'exitCode: 0\n'},False),
            ('wrong_modern_marker',{'probe_request.txt':b'wrong'},{'probe_request.txt':marker},False),
        ]
        for name,original,pred,ok in cases:
            d=root/name;d.mkdir();orig=d/'original';res=d/'res';out=d/'out'
            for path,items in [(orig,original),(res,pred)]:
                if items is not None:
                    path.mkdir()
                    for k,v in items.items():(path/k).write_bytes(v)
            cmd=[sys.executable,str(root/'program/worker_probe.py'),'--submission',str(orig),'--input',str(res),'--output',str(out)]
            r=subprocess.run(cmd,capture_output=True,text=True)
            assert (r.returncode==0)==ok,(name,r.stdout,r.stderr)
            assert (out/'scores.json').exists()==ok
            assert 'CDO_PROBE_INPUT_LAYOUT' in r.stdout
            if ok:
                report=json.loads((out/'worker_report.json').read_text())
                scores=json.loads((out/'scores.json').read_text())
                assert report['probe_revision']=='0.8.1.1' and report['probe_ok']
                assert not report['agent_isolation_certified'] and not report['official_algorithm_evaluated']
                assert set(scores)=={x['key'] for x in cfg['leaderboards'][0]['columns']}
                assert scores['probe_ok']==1
                assert scores['local_unix_socket_ok']==scores['fixed_child_process_ok']==1
            print(name,'PASS')
    print('WORKER_PROBE_ACCEPTANCE_PASS: ten compatibility and negative tests; official success not yet confirmed')
if __name__=='__main__':main()
