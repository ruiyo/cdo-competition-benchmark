"""Fast regression tests for budget gating and Docker cleanup confirmation."""
from __future__ import annotations
import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]

def check_budget():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        summary=dict(status='pass',backend='docker',transport='binary',channel='unix')
        record=dict(status='pass',fes_per_node=[100104]*20)
        profile=dict(status='pass',transport='binary',channel='unix',budget=100000,
                     fes_total=2002080,wall_seconds=40.648167317,
                     request_bytes=1671446140,response_bytes=98928009)
        for name,doc in [('summary.json',summary),('F1_2026.evaluation.json',record),('F1_2026.profile.json',profile)]:
            (p/name).write_text(json.dumps(doc))
        args=[sys.executable,str(ROOT/'tools/budget_gate.py'),'--root',str(p),
              '--budget','100000','--next-budget','1000000',
              '--projected-limit-seconds','1800','--require-channel','unix']
        subprocess.run(args,check=True,capture_output=True,text=True)
        assert json.loads((p/'budget_gate.json').read_text())['advance'] is True
        profile['wall_seconds']=146.04
        (p/'F1_2026.profile.json').write_text(json.dumps(profile))
        subprocess.run(args,check=True,capture_output=True,text=True)
        assert json.loads((p/'budget_gate.json').read_text())['advance'] is False
        record['fes_per_node'][0]-=1
        (p/'F1_2026.evaluation.json').write_text(json.dumps(record))
        assert subprocess.run(args,capture_output=True).returncode != 0

def check_cleanup():
    # Load the isolated cleanup function without importing optional evaluator dependencies.
    import time
    tree=ast.parse((ROOT/'tools/rpc_competition.py').read_text())
    func=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='remove_named_containers')
    ns={'subprocess':subprocess,'time':time}
    exec(compile(ast.Module(body=[func],type_ignores=[]),'<cleanup>','exec'),ns)
    cleanup=ns['remove_named_containers']
    calls=[]
    listings=iter(['foreign\n','owned\nforeign\n','foreign\n','foreign\n'])
    def fake(cmd,**kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd,0,next(listings) if cmd[1]=='ps' else '','')
    cleanup(['owned'],attempts=6,run=fake,sleep=lambda _:None)
    assert [c for c in calls if c[1]=='rm']==[['docker','rm','-f','owned']]
    def stuck(cmd,**kwargs):
        return subprocess.CompletedProcess(cmd,0,'owned\n' if cmd[1]=='ps' else '','')
    try: cleanup(['owned'],attempts=2,run=stuck,sleep=lambda _:None)
    except RuntimeError: pass
    else: raise AssertionError('Residual container silently accepted')

if __name__=='__main__':
    check_budget()
    check_cleanup()
    print('CI_GATE_TEST_PASS: budget eligibility, invalid counters, delayed cleanup and residual rejection')
