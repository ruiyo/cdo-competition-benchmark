"""Codabench ingestion: only forward nested ZIP; never execute participant code."""
import argparse
import socket
from pathlib import Path
from contract import MAX_ZIP,MAX_RECEIPT,MAX_METADATA,read_archive,receive,send,decode,digest,read_json,validate_receipt,write_json,require,canonical,make_bridge_request

from multi_policy import validate_evaluation,wait_seconds

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--submission',type=Path,default=Path('/app/ingested_program'))
    p.add_argument('--output',type=Path,default=Path('/app/output'))
    p.add_argument('--program',type=Path,default=Path('/app/program'))
    p.add_argument('--socket',type=Path,default=Path('/run/cdo-pilot/evaluate.sock'))
    a=p.parse_args()
    require({x.name for x in a.submission.iterdir()}=={'submission.zip'},'Upload the outer ZIP containing only submission.zip')
    data=read_archive(a.submission/'submission.zip')
    policy=read_json(a.program/'policy.json')
    require(not (a.output/'evaluation.json').exists(),'Use a fresh prediction directory')
    # Fail closed. Never use host processes, nested Docker, or user launch commands.
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(wait_seconds(policy))
        s.connect(str(a.socket))
        metadata=make_bridge_request('evaluate',policy,data)
        send(s,canonical(metadata),MAX_METADATA)
        send(s,data,MAX_ZIP)
        response=decode(receive(s,MAX_RECEIPT))
    require(isinstance(response,dict) and response.get('ok') is True,'Isolated evaluation unavailable or rejected')
    envelope=response['evaluation']
    validate_evaluation(envelope,policy,a.program/'public.pem')
    require(envelope['receipt']['submission_sha256']==digest(data),'Submission digest mismatch')
    a.output.mkdir(parents=True,exist_ok=True)
    write_json(a.output/'evaluation.json',envelope)
    print('Trusted evaluation received',flush=True)
if __name__=='__main__': main()
