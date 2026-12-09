#!/usr/bin/env python3
"""Admin-only, single-job Unix socket bridge to the existing isolated runner."""
from __future__ import annotations
import argparse
import os
import stat
import socketserver
import sys
import tempfile
import traceback
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from common import DEFAULT_WORK
from standard_dataset import Legacy2025Dataset,load_private_dataset
from competition import load_plan
import rpc_competition as runner
from contract import MAX_ZIP,MAX_RECEIPT,SCHEMA,canonical,digest,read_json,require,receive,send,safe_extract,signature

from multi_policy import make_policy,make_receipt

class Evaluation:
    def __init__(self,args):
        self.args=args
        if args.dataset_mode=='hidden-private':
            raw_data_root=Path(args.private_data_dir)
            raw_provider_root=Path(args.private_provider_dir)
            require(not raw_data_root.is_symlink() and not raw_provider_root.is_symlink(),
                    'Private provider/data roots must not be symlinks')
            data_root=raw_data_root.resolve(strict=True)
            provider_root=raw_provider_root.resolve(strict=True)
            plan_path=Path(args.plan) if args.plan else data_root/'test_plan.json'
            require(not plan_path.is_symlink(),'Hidden test plan must not be a symlink')
            plan_path=plan_path.resolve(strict=True)
            require(data_root in plan_path.parents and plan_path.is_file() and
                    stat.S_IMODE(plan_path.stat().st_mode)&0o077==0,
                    'Hidden test plan must be private and inside the hidden data directory')
            ds=load_private_dataset(raw_provider_root,raw_data_root)
        else:
            ds=Legacy2025Dataset(args.work/'patched/Benchmarks')
            plan_path=Path(args.plan) if args.plan else ROOT/'test_plans/codabench_pilot.json'
        plan=load_plan(plan_path,ds)
        self.dataset=ds
        self.plan=plan
        self.policy=make_policy(plan,{c:ds.case_info(c)['nodes'] for c in plan['cases']})
        require(args.key.is_file() and not args.key.is_symlink(),'Missing private signing key')
        require(args.key.stat().st_mode&0o077==0,'Private key must not be group/world accessible')
        # Reject unavailable runtime before listening.
        import subprocess
        key_info=subprocess.run(['openssl','pkey','-in',str(args.key),'-text','-noout'],check=True,capture_output=True,timeout=10).stdout
        require(b'ED25519' in key_info.upper(),'Ed25519 key required')
        subprocess.run(['docker','info'],check=True,capture_output=True,timeout=30)
        for image in runner.IMAGES.values():
            subprocess.run(['docker','image','inspect',image],check=True,capture_output=True,timeout=30)

    def evaluate(self,data):
        with tempfile.TemporaryDirectory(prefix='cdo-pilot-') as tmp:
            p=Path(tmp);sub=p/'submission';out=p/'report'
            safe_extract(data,sub)
            _,manifest=runner.load_submission(sub)
            # Use the in-memory policy snapshot rather than a mutable plan path.
            frozen_plan=p/'plan.json';frozen_plan.write_bytes(canonical(self.plan))
            args=argparse.Namespace(submission=sub,work=self.args.work,plan=frozen_plan,
                                    output=out,backend='docker',transport='binary',channel='unix')
            require(runner.test(args,dataset=self.dataset)==0,'Isolated run failed')
            s=read_json(out/'summary.json')
            rows=read_json(out/'runs.json')
            receipt=make_receipt(data,manifest,s,rows,self.policy)
            return {'receipt':receipt,'signature':signature(receipt,self.args.key)}

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(60)
        try:
            data=receive(self.request,MAX_ZIP)
            result=self.server.evaluator.evaluate(data)
            send(self.request,canonical({'ok':True,'evaluation':result}),MAX_RECEIPT)
        except Exception:
            # Administrator logs only; never relay paths, private data or raw agent logs.
            traceback.print_exc()
            try: send(self.request,canonical({'ok':False,'error':'Submission rejected or isolated evaluation failed'}),MAX_RECEIPT)
            except OSError: pass

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--socket',type=Path,required=True)
    p.add_argument('--key',type=Path,required=True)
    p.add_argument('--work',type=Path,default=DEFAULT_WORK)
    p.add_argument('--plan',type=Path)
    p.add_argument('--dataset-mode',choices=('legacy2025','hidden-private'),default='legacy2025')
    p.add_argument('--private-provider-dir',type=Path,default=Path('/opt/cdo-private/provider'))
    p.add_argument('--private-data-dir',type=Path,default=Path('/var/lib/cdo-private'))
    a=p.parse_args()
    a.socket=a.socket.absolute()
    require(a.socket.parent.is_dir() and not a.socket.exists(),'Use a new socket inside an admin-controlled directory')
    evaluator=Evaluation(a)
    # One active submission; permissions on the socket directory are the admin's trust boundary.
    try:
        with socketserver.UnixStreamServer(str(a.socket),Handler) as server:
            os.chmod(a.socket,0o660)
            server.evaluator=evaluator
            print('BRIDGE_READY',flush=True)
            server.serve_forever(poll_interval=.2)
    finally:
        a.socket.unlink(missing_ok=True)
if __name__=='__main__': main()
