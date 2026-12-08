"""Codabench scoring: verify the trusted receipt before emitting scores.json."""
import argparse
from pathlib import Path
from contract import read_json,write_json,require
from multi_policy import validate_evaluation

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,default=Path('/app/input/res'))
    p.add_argument('--output',type=Path,default=Path('/app/output'))
    p.add_argument('--program',type=Path,default=Path('/app/program'))
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    scores=a.output/'scores.json'
    audit_path=a.output/'communication_audit.json'
    require(not scores.exists() and not audit_path.exists(),'Use a fresh scoring directory')
    envelope=read_json(a.input/'evaluation.json')
    policy=read_json(a.program/'policy.json')
    m=validate_evaluation(envelope,policy,a.program/'public.pem')
    receipt=envelope['receipt']
    runs=receipt['runs'] if 'runs' in receipt else [receipt]
    report={'schema':'cdo.communication-audit-report.v1',
            'algorithm_id':receipt['algorithm_id'],'dataset':receipt['dataset'],
            'runs':[{'case':r['case'],'seed':r['seed'],'audit':r['communication_audit']} for r in runs],
            'interpretation':'Centralization indicators are heuristic review signals, not proof of centralized decision-making or automatic grounds for rejection. The audit covers only messages accepted by the evaluator broker.'}
    write_json(audit_path,report)
    write_json(scores,m)
    print('Pilot scores and communication audit verified',flush=True)
if __name__=='__main__': main()
