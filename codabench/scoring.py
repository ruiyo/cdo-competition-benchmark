"""Codabench scoring: verify the trusted receipt before emitting scores.json."""
import argparse
from pathlib import Path
from contract import read_json,validate_receipt,write_json,require
from multi_policy import validate_evaluation

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,default=Path('/app/input/res'))
    p.add_argument('--output',type=Path,default=Path('/app/output'))
    p.add_argument('--program',type=Path,default=Path('/app/program'))
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    scores=a.output/'scores.json'
    require(not scores.exists(),'Use a fresh scoring directory')
    m=validate_evaluation(read_json(a.input/'evaluation.json'),read_json(a.program/'policy.json'),a.program/'public.pem')
    write_json(scores,m)
    print('Pilot scores verified',flush=True)
if __name__=='__main__': main()
