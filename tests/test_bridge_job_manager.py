#!/usr/bin/env python3
"""Regression tests for Bridge replay, idempotency and cancellation."""
from __future__ import annotations
import asyncio
import os
import socket
import sys
from types import SimpleNamespace
import tempfile
import threading
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'codabench'))
from bridge import JobManager,Handler,validate_endpoint_directory
from contract import make_bridge_request,digest
from multi_policy import DATASET,make_policy


def rejects(fn):
    try:
        fn()
    except (ValueError,TimeoutError):
        return
    raise AssertionError('Expected request rejection')


class FakeEvaluator:
    def __init__(self,block=False):
        self.policy=make_policy({
            'schema':'cdo.test-plan.v1','dataset':DATASET,
            'cases':['F1'],'seeds':[2026],'max_fes_per_node':40,
            'termination':'budget','timeout_seconds':30})
        self.calls=0
        self.block=block

    def evaluate(self,payload,cancel_event=None):
        self.calls+=1
        if self.block:
            while not cancel_event.wait(0.01):
                pass
            raise asyncio.CancelledError
        return {'receipt':{'submission_sha256':digest(payload)},'signature':'synthetic-signature'}


def main():
    # Verify the Linux Unix-socket peer credential check used by hidden mode.
    assert hasattr(socket,'SO_PEERCRED')
    peer_a,peer_b=socket.socketpair(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        handler=Handler.__new__(Handler)
        handler.request=peer_a
        handler.server=SimpleNamespace(allowed_uid=os.getuid(),allowed_gid=os.getgid())
        handler.verify_peer()
        handler.server.allowed_uid=os.getuid()+1
        rejects(handler.verify_peer)
    finally:
        peer_a.close();peer_b.close()

    with tempfile.TemporaryDirectory(prefix='cdo-bridge-manager-') as tmp:
        endpoint=Path(tmp)/'endpoint';endpoint.mkdir(mode=0o700)
        validate_endpoint_directory(endpoint,os.geteuid(),os.getegid())
        endpoint.chmod(0o770)
        rejects(lambda:validate_endpoint_directory(endpoint,os.geteuid(),os.getegid()))
        endpoint.chmod(0o700)
        rejects(lambda:validate_endpoint_directory(endpoint,os.geteuid()+1,os.getegid()))
        link=Path(tmp)/'endpoint-link';link.symlink_to(endpoint,target_is_directory=True)
        rejects(lambda:validate_endpoint_directory(link,os.geteuid(),os.getegid()))
        store=Path(tmp)/'jobs'
        evaluator=FakeEvaluator()
        manager=JobManager(evaluator,store,max_concurrent_jobs=1)
        payload=b'opaque synthetic submission bytes'
        first=make_bridge_request('evaluate',evaluator.policy,payload)
        result1=manager.evaluate_request(first,payload)
        assert result1['receipt']['submission_sha256']==digest(payload)
        assert evaluator.calls==1

        # A new nonce for the same deterministic job ID returns the persisted receipt.
        retry=make_bridge_request('evaluate',evaluator.policy,payload)
        assert retry['job_id']==first['job_id'] and retry['nonce']!=first['nonce']
        result2=manager.evaluate_request(retry,payload)
        assert result2==result1 and evaluator.calls==1
        completed_cancel=manager.cancel_request(make_bridge_request('cancel',evaluator.policy,payload))
        assert completed_cancel=={'job_found':True,'cancel_requested':False,'already_completed':True}

        # The same nonce cannot be replayed, even if the idempotency cache exists.
        rejects(lambda:manager.evaluate_request(retry,payload))

        # Metadata cannot be reused with a different payload or policy.
        tampered=make_bridge_request('evaluate',evaluator.policy,payload)
        rejects(lambda:manager.evaluate_request(tampered,payload+b'!'))
        stale=make_bridge_request('evaluate',evaluator.policy,payload)
        stale['issued_at']-=1000
        rejects(lambda:manager.evaluate_request(stale,payload))

        # A fresh manager after restart can return the private on-disk cache.
        restarted=JobManager(evaluator,store,max_concurrent_jobs=1)
        rejects(lambda:restarted.evaluate_request(retry,payload))
        restart_retry=make_bridge_request('evaluate',evaluator.policy,payload)
        assert restarted.evaluate_request(restart_retry,payload)==result1
        assert evaluator.calls==1

        # A separate active job can be cancelled by a second Bridge request.
        slow=FakeEvaluator(block=True)
        slow_manager=JobManager(slow,Path(tmp)/'cancel-jobs',max_concurrent_jobs=1)
        slow_payload=b'long running synthetic submission'
        eval_meta=make_bridge_request('evaluate',slow.policy,slow_payload)
        outcome=[]
        def run_job():
            try:
                slow_manager.evaluate_request(eval_meta,slow_payload)
                outcome.append('unexpected_success')
            except asyncio.CancelledError:
                outcome.append('cancelled')
            except BaseException as exc:
                outcome.append(type(exc).__name__)
        thread=threading.Thread(target=run_job,daemon=True)
        thread.start()
        deadline=time.monotonic()+5
        while slow.calls==0 and time.monotonic()<deadline:
            time.sleep(0.01)
        assert slow.calls==1
        cancel_meta=make_bridge_request('cancel',slow.policy,slow_payload)
        cancelled=slow_manager.cancel_request(cancel_meta)
        assert cancelled=={'job_found':True,'cancel_requested':True,'already_completed':False}
        thread.join(timeout=5)
        assert not thread.is_alive() and outcome==['cancelled']
        assert not slow_manager._cache_path(eval_meta['job_id']).exists()

    print('BRIDGE_JOB_MANAGER_PASS replay=blocked idempotency=persistent cancel=cooperative peer_auth=SO_PEERCRED_verified')


if __name__=='__main__':
    main()
