#!/usr/bin/env python3
"""Admin-only Bridge with replay protection, idempotency and cancellation."""
from __future__ import annotations
import argparse
import asyncio
import os
import re
import socket
import socketserver
import stat
import struct
import sys
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from common import DEFAULT_WORK
from standard_dataset import Legacy2025Dataset,load_private_dataset
from competition import load_plan
import rpc_competition as runner
from contract import (MAX_ZIP,MAX_RECEIPT,MAX_METADATA,SCHEMA,canonical,digest,
                      read_json,require,receive,send,safe_extract,signature,decode,
                      bridge_job_id)
from multi_policy import make_policy,make_receipt,wait_seconds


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
        import subprocess
        key_info=subprocess.run(['openssl','pkey','-in',str(args.key),'-text','-noout'],
                                check=True,capture_output=True,timeout=10).stdout
        require(b'ED25519' in key_info.upper(),'Ed25519 key required')
        subprocess.run(['docker','info'],check=True,capture_output=True,timeout=30)
        for image in runner.IMAGES.values():
            subprocess.run(['docker','image','inspect',image],check=True,capture_output=True,timeout=30)

    def evaluate(self,data,cancel_event=None):
        with tempfile.TemporaryDirectory(prefix='cdo-pilot-') as tmp:
            p=Path(tmp);sub=p/'submission';out=p/'report'
            safe_extract(data,sub)
            _,manifest=runner.load_submission(sub)
            frozen_plan=p/'plan.json';frozen_plan.write_bytes(canonical(self.plan))
            args=argparse.Namespace(submission=sub,work=self.args.work,plan=frozen_plan,
                                    output=out,backend='docker',transport='binary',channel='unix',
                                    resource_labels=getattr(self,'resource_labels',()))
            require(runner.test(args,dataset=self.dataset,cancel_event=cancel_event)==0,
                    'Isolated run failed')
            summary=read_json(out/'summary.json')
            rows=read_json(out/'runs.json')
            receipt=make_receipt(data,manifest,summary,rows,self.policy)
            envelope={'receipt':receipt,'signature':signature(receipt,self.args.key)}
            # Optional trusted in-process resource observer for organizer-only
            # studies. It is never set by a submission or Bridge request.
            observer=getattr(self,'_profile_observer',None)
            if observer is not None:
                observer(out,receipt)
            return envelope


class JobManager:
    """Single-resource evaluator with persistent idempotency and cancel signals."""
    def __init__(self,evaluator,store_dir,max_concurrent_jobs=1):
        require(type(max_concurrent_jobs) is int and 1<=max_concurrent_jobs<=4,
                'Invalid Bridge concurrency')
        self.scheduled=hasattr(evaluator,'cache_namespace')
        require(not self.scheduled or max_concurrent_jobs==1,
                'Scheduled Bridge accepts one distinct job at a time')
        raw=Path(store_dir)
        if self.scheduled:
            raw=raw/('completed-'+evaluator.cache_namespace)
        require(not raw.is_symlink(),'Bridge job store must not be a symlink')
        raw.mkdir(parents=True,exist_ok=True,mode=0o700)
        os.chmod(raw,0o700)
        self.store_dir=raw.resolve(strict=True)
        require(self.store_dir.is_dir() and self.store_dir!=ROOT and ROOT not in self.store_dir.parents,
                'Bridge job store must be outside the public repository')
        require(stat.S_IMODE(self.store_dir.stat().st_mode)&0o077==0,
                'Bridge job store must be owner-only')
        self.evaluator=evaluator
        self.policy=evaluator.policy
        self.policy_sha256=digest(canonical(self.policy))
        self.wait_timeout=wait_seconds(self.policy)+60
        self.lock=threading.RLock()
        self.active={}
        self.nonces={}
        self._load_nonces()
        self.semaphore=threading.BoundedSemaphore(max_concurrent_jobs)

    def _atomic_private_write(self,path,data):
        path=Path(path)
        temp=self.store_dir/('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'wb') as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
            os.replace(temp,path)
            os.chmod(path,0o600)
        finally:
            try: temp.unlink(missing_ok=True)
            except OSError: pass

    def _load_nonces(self):
        path=self.store_dir/'nonce-cache.json'
        if not path.exists():
            return
        require(not path.is_symlink() and path.is_file() and
                stat.S_IMODE(path.stat().st_mode)&0o077==0,
                'Bridge nonce cache must be an owner-only regular file')
        cached=read_json(path,limit=8*1024*1024)
        require(isinstance(cached,dict) and set(cached)=={'schema','nonces'} and
                cached['schema']=='cdo.bridge.nonce-cache.v1' and
                isinstance(cached['nonces'],dict),'Invalid Bridge nonce cache')
        now=int(time.time())
        for nonce,stamp in cached['nonces'].items():
            require(isinstance(nonce,str) and re.fullmatch(r'[a-f0-9]{64}',nonce) is not None and
                    type(stamp) is int and stamp<=now+300,
                    'Invalid persisted Bridge nonce')
            if now-stamp<=600:
                self.nonces[nonce]=stamp

    def _persist_nonces(self):
        require(len(self.nonces)<=50000,'Bridge nonce cache capacity reached')
        data=canonical({'schema':'cdo.bridge.nonce-cache.v1','nonces':self.nonces})
        require(len(data)<=8*1024*1024,'Bridge nonce cache too large')
        self._atomic_private_write(self.store_dir/'nonce-cache.json',data)

    def _accept_nonce(self,nonce,issued_at):
        now=int(time.time())
        require(type(issued_at) is int and abs(now-issued_at)<=300,
                'Bridge request timestamp outside allowed window')
        require(isinstance(nonce,str) and re.fullmatch(r'[a-f0-9]{64}',nonce) is not None,
                'Invalid Bridge nonce')
        with self.lock:
            stale=[key for key,stamp in self.nonces.items() if now-stamp>600]
            for key in stale:
                self.nonces.pop(key,None)
            require(nonce not in self.nonces,'Bridge request replay detected')
            require(len(self.nonces)<50000,'Bridge nonce cache capacity reached')
            self.nonces[nonce]=now
            self._persist_nonces()

    def _validate_metadata(self,metadata,action):
        fields={'schema','action','job_id','nonce','issued_at','policy_sha256',
                'submission_sha256','payload_bytes'}
        require(isinstance(metadata,dict) and set(metadata)==fields,
                'Invalid Bridge request metadata')
        require(metadata['schema']=='cdo.bridge.request.v1' and metadata['action']==action,
                'Unsupported Bridge request')
        require(metadata['policy_sha256']==self.policy_sha256,
                'Bridge policy version mismatch')
        require(type(metadata['payload_bytes']) is int and 0<metadata['payload_bytes']<=MAX_ZIP,
                'Invalid Bridge payload length')
        expected=bridge_job_id(self.policy,metadata['submission_sha256'])
        require(metadata['job_id']==expected,'Bridge job identity mismatch')
        self._accept_nonce(metadata['nonce'],metadata['issued_at'])
        return expected,metadata['submission_sha256']

    def _cache_path(self,job_id):
        return self.store_dir/(job_id+'.json')

    def _read_cached(self,job_id,payload_sha256):
        path=self._cache_path(job_id)
        if not path.exists():
            return None
        require(not path.is_symlink() and path.is_file() and
                stat.S_IMODE(path.stat().st_mode)&0o077==0,
                'Bridge idempotency cache entry must be an owner-only regular file')
        cached=read_json(path)
        require(isinstance(cached,dict) and set(cached)=={
            'schema','job_id','payload_sha256','evaluation'},
            'Invalid Bridge idempotency cache entry')
        require(cached['schema']=='cdo.bridge.cache.v1' and
                cached['job_id']==job_id and cached['payload_sha256']==payload_sha256,
                'Bridge idempotency cache mismatch')
        if self.scheduled:
            self.evaluator.verify_cached(cached['evaluation'],payload_sha256)
        return cached['evaluation']

    def _write_cached(self,job_id,payload_sha256,evaluation):
        data=canonical({'schema':'cdo.bridge.cache.v1','job_id':job_id,
                        'payload_sha256':payload_sha256,'evaluation':evaluation})
        require(len(data)<=MAX_RECEIPT,'Bridge idempotency cache entry too large')
        path=self._cache_path(job_id)
        self._atomic_private_write(path,data)

    def evaluate_request(self,metadata,payload):
        job_id,payload_sha256=self._validate_metadata(metadata,'evaluate')
        require(len(payload)==metadata['payload_bytes'] and digest(payload)==payload_sha256,
                'Bridge payload digest/length mismatch')
        cached=self._read_cached(job_id,payload_sha256)
        if cached is not None:
            return cached
        with self.lock:
            cached=self._read_cached(job_id,payload_sha256)
            if cached is not None:
                return cached
            record=self.active.get(job_id)
            if record is not None:
                require(record['payload_sha256']==payload_sha256,'Bridge job ID collision')
                owner=False
            else:
                require(not self.scheduled or not self.active,
                        'Scheduled Bridge busy; dispatch through the approved single-job queue')
                record={'payload_sha256':payload_sha256,'cancel_event':threading.Event(),
                        'done':threading.Event(),'status':'running','evaluation':None}
                self.active[job_id]=record
                owner=True
        if not owner:
            if not record['done'].wait(self.wait_timeout):
                raise TimeoutError('Existing Bridge job did not finish')
            if record['status']=='complete':
                return record['evaluation']
            raise ValueError('Existing Bridge job was cancelled or failed')
        try:
            with self.semaphore:
                if record['cancel_event'].is_set():
                    raise asyncio.CancelledError
                evaluation=self.evaluator.evaluate(payload,record['cancel_event'])
                if record['cancel_event'].is_set():
                    raise asyncio.CancelledError
                require(isinstance(evaluation,dict) and set(evaluation)=={'receipt','signature'},
                        'Evaluator returned an invalid signed receipt')
                self._write_cached(job_id,payload_sha256,evaluation)
                record['evaluation']=evaluation
                record['status']='complete'
                return evaluation
        except asyncio.CancelledError:
            record['status']='cancelled'
            raise
        except Exception:
            record['status']='failed'
            raise
        finally:
            record['done'].set()
            with self.lock:
                self.active.pop(job_id,None)

    def cancel_request(self,metadata):
        job_id,payload_sha256=self._validate_metadata(metadata,'cancel')
        with self.lock:
            record=self.active.get(job_id)
            if record is not None:
                require(record['payload_sha256']==payload_sha256,'Bridge cancel payload mismatch')
                if record['status']=='running' and not record['done'].is_set():
                    record['cancel_event'].set()
                    return {'job_found':True,'cancel_requested':True,'already_completed':False}
                if record['status']=='complete':
                    return {'job_found':True,'cancel_requested':False,'already_completed':True}
        cached=self._read_cached(job_id,payload_sha256)
        if cached is not None:
            return {'job_found':True,'cancel_requested':False,'already_completed':True}
        return {'job_found':False,'cancel_requested':False,'already_completed':False}


class Handler(socketserver.BaseRequestHandler):
    def verify_peer(self):
        uid=self.server.allowed_uid
        gid=self.server.allowed_gid
        if uid is None and gid is None:
            return
        require(uid is not None and gid is not None and hasattr(socket,'SO_PEERCRED'),
                'Bridge peer credential verification unavailable')
        raw=self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i'))
        pid,peer_uid,peer_gid=struct.unpack('3i',raw)
        require(peer_uid==uid and peer_gid==gid,'Unauthorized Bridge caller')

    def handle(self):
        self.request.settimeout(60)
        try:
            self.verify_peer()
            metadata=decode(receive(self.request,MAX_METADATA))
            if metadata.get('action')=='cancel':
                result=self.server.jobs.cancel_request(metadata)
                send(self.request,canonical({'ok':True,'cancellation':result}),MAX_RECEIPT)
                return
            payload=receive(self.request,MAX_ZIP)
            result=self.server.jobs.evaluate_request(metadata,payload)
            send(self.request,canonical({'ok':True,'evaluation':result,'job_id':metadata['job_id']}),MAX_RECEIPT)
        except asyncio.CancelledError:
            try: send(self.request,canonical({'ok':False,'error':'Evaluation cancelled'}),MAX_RECEIPT)
            except OSError: pass
        except Exception:
            traceback.print_exc()
            try: send(self.request,canonical({'ok':False,'error':'Submission rejected or isolated evaluation failed'}),MAX_RECEIPT)
            except OSError: pass


class ThreadingUnixStreamServer(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
    daemon_threads=True
    block_on_close=False


def validate_endpoint_directory(path,allowed_uid,allowed_gid):
    """Check the dedicated host mount before exposing a hidden Bridge socket."""
    path=Path(path).absolute()
    require(path.is_dir() and not path.is_symlink() and path.resolve()==path,
            'Use a dedicated non-symlink endpoint directory')
    st=path.stat()
    require(st.st_uid==os.geteuid() and stat.S_IMODE(st.st_mode)&0o027==0 and
            stat.S_IMODE(st.st_mode)&0o700==0o700,
            'Endpoint directory must be owned by the Bridge and not writable by other users')
    if allowed_uid!=os.geteuid():
        require(st.st_gid==allowed_gid and st.st_mode&0o010,
                'Endpoint directory must be traversable by the approved ingestion group')
    require(type(allowed_uid) is int and type(allowed_gid) is int and
            0<=allowed_uid<2**32-1 and 0<=allowed_gid<2**32-1,
            'Invalid ingestion UID/GID')
    require(os.geteuid()==0 or allowed_gid in {os.getegid(),*os.getgroups()},
            'Bridge service account cannot assign the approved socket group')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--socket',type=Path,required=True)
    p.add_argument('--key',type=Path,required=True)
    p.add_argument('--work',type=Path,default=DEFAULT_WORK)
    p.add_argument('--plan',type=Path)
    p.add_argument('--dataset-mode',choices=('legacy2025','hidden-private'),default='legacy2025')
    p.add_argument('--private-provider-dir',type=Path,default=Path('/opt/cdo-private/provider'))
    p.add_argument('--private-data-dir',type=Path,default=Path('/var/lib/cdo-private'))
    p.add_argument('--job-store-dir',type=Path,default=Path('/var/lib/cdo-bridge-jobs'))
    p.add_argument('--allowed-uid',type=int)
    p.add_argument('--allowed-gid',type=int)
    p.add_argument('--max-concurrent-jobs',type=int,default=1)
    p.add_argument('--pair-workers',type=int,default=0,help='Enable signed pair scheduling with 1–4 workers')
    p.add_argument('--agent-slots',type=int,help='Operator allocated Agent/compile resource slots for this Bridge')
    a=p.parse_args()
    a.socket=a.socket.absolute()
    require(a.socket.parent.is_dir() and not a.socket.exists() and not a.socket.is_symlink(),
            'Use a new socket inside an admin-controlled directory')
    if a.dataset_mode=='hidden-private':
        require(a.allowed_uid is not None and a.allowed_gid is not None,
                'Hidden Bridge mode requires approved ingestion UID and GID')
    if a.allowed_uid is not None or a.allowed_gid is not None:
        require(a.allowed_uid is not None and a.allowed_gid is not None,
                'Credential-bound Bridge requires both approved UID and GID')
        validate_endpoint_directory(a.socket.parent,a.allowed_uid,a.allowed_gid)
    evaluator=Evaluation(a)
    if a.pair_workers:
        from pair_scheduler import ScheduledEvaluation
        require(a.agent_slots is not None and a.max_concurrent_jobs==1,
                'Pair scheduling requires allocated slots and one submitted job at a time')
        evaluator=ScheduledEvaluation(evaluator,lambda:Evaluation(a),
                    a.job_store_dir/'pair-checkpoints',a.pair_workers,a.agent_slots)
    else:
        require(a.agent_slots is None,'Agent slots require pair scheduling')
    jobs=JobManager(evaluator,a.job_store_dir,a.max_concurrent_jobs)
    try:
        with ThreadingUnixStreamServer(str(a.socket),Handler) as server:
            if a.allowed_uid is not None:
                # Do not assume the service's primary group is the ingestion group.
                os.chown(a.socket,-1,a.allowed_gid)
            os.chmod(a.socket,0o660)
            server.evaluator=evaluator
            server.jobs=jobs
            server.allowed_uid=a.allowed_uid
            server.allowed_gid=a.allowed_gid
            print('BRIDGE_READY',flush=True)
            server.serve_forever(poll_interval=.2)
    finally:
        a.socket.unlink(missing_ok=True)


if __name__=='__main__': main()
