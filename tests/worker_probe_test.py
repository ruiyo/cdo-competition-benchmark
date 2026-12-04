#!/usr/bin/env python3
"""Check bundle layout, fixed-marker scoring, and negative submissions."""
import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--bundle-dir',type=Path,required=True)
    a=p.parse_args();base=a.bundle_dir.resolve()
    with tempfile.TemporaryDirectory() as t:
        p=Path(t); b=p/'bundle'; b.mkdir()
        with zipfile.ZipFile(base/'CDO_Worker_Probe_v081.zip') as z:
            assert z.testzip() is None;z.extractall(b)
        cfg=json.loads((b/'competition.yaml').read_text())
        assert cfg['version']==2 and 'docker_image' not in cfg and 'queue' not in cfg
        assert cfg['phases'][0]['accepts_only_result_submissions'] and cfg['leaderboards'][0]['hidden']
        assert 'ingestion_program' not in cfg['tasks'][0]
        with zipfile.ZipFile(b/'scoring.zip') as z: z.extractall(p/'program')
        with zipfile.ZipFile(base/'CDO_Probe_Submission.zip') as z: z.extractall(p/'input')
        cmd=[sys.executable,str(p/'program/worker_probe.py'),'--input',str(p/'input'),'--output',str(p/'out')]
        subprocess.run(cmd,check=True)
        scores=json.loads((p/'out/scores.json').read_text())
        assert set(scores)=={x['key'] for x in cfg['leaderboards'][0]['columns']}
        assert scores['probe_ok']==1
        assert scores['local_unix_socket_ok']==scores['fixed_child_process_ok']==1
        report=json.loads((p/'out/worker_report.json').read_text())
        assert not report['agent_isolation_certified'] and not report['official_algorithm_evaluated']
        (p/'input/probe_request.txt').write_text('bad')
        r=subprocess.run(cmd[:-1]+[str(p/'invalid')],capture_output=True)
        assert r.returncode!=0 and not (p/'invalid/scores.json').exists()
        (p/'input/probe_request.txt').write_bytes(b'CDO_WORKER_PROBE_V081\n')
        (p/'input/extra.py').write_text('raise RuntimeError("must not execute")')
        r=subprocess.run(cmd[:-1]+[str(p/'extra')],capture_output=True)
        assert r.returncode!=0 and not (p/'extra/scores.json').exists()
    print('WORKER_PROBE_ACCEPTANCE_PASS: local layout and negative tests; official platform not tested')
if __name__=='__main__':main()
