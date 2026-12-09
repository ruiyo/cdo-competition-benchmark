#!/usr/bin/env python3
"""Organizer utility to request cancellation of a private Bridge evaluation."""
import argparse
import socket
from pathlib import Path
from contract import MAX_METADATA,MAX_RECEIPT,canonical,decode,read_archive,read_json,receive,send,make_bridge_request,require,unwrap_submission


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--submission',type=Path,required=True,
                   help='The same outer submission ZIP used for the active evaluation')
    p.add_argument('--program',type=Path,required=True,
                   help='Organizer-side ingestion program directory containing policy.json')
    p.add_argument('--socket',type=Path,default=Path('/run/cdo-pilot/evaluate.sock'))
    a=p.parse_args()
    data=unwrap_submission(read_archive(a.submission))
    policy=read_json(a.program/'policy.json')
    metadata=make_bridge_request('cancel',policy,data)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.settimeout(15)
        sock.connect(str(a.socket))
        send(sock,canonical(metadata),MAX_METADATA)
        response=decode(receive(sock,MAX_RECEIPT))
    require(isinstance(response,dict) and response.get('ok') is True,
            'Bridge cancellation request failed')
    result=response.get('cancellation',{})
    print('BRIDGE_CANCEL_REQUESTED',result.get('cancel_requested',False),
          'ALREADY_COMPLETED',result.get('already_completed',False),
          'JOB_FOUND',result.get('job_found',False),flush=True)


if __name__=='__main__':
    main()
