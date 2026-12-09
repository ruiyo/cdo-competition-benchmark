"""Trusted, bounded case/seed scheduling and signed restart checkpoints.

One submission at a time per Bridge. Separate Bridges require disjoint
operator allocations; this is not a cross-host or cluster scheduler.
"""
from __future__ import annotations

import asyncio
import copy
from concurrent.futures import ThreadPoolExecutor,as_completed
import fcntl
import hashlib
import os
from pathlib import Path
import queue
import stat
import subprocess
import tempfile
import threading
import uuid

from contract import MAX_RECEIPT,canonical,digest,read_json,require,signature
from multi_policy import make_policy,ordered_pairs,aggregate,validate_evaluation,ROW_FIELDS,CONSENSUS_ROW_FIELDS

ROOT=Path(__file__).resolve().parents[1]


def command(*args):
    return subprocess.check_output(args,timeout=30).strip()


def snapshot(root):
    root=Path(root).resolve(strict=True)
    entries=[]
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(),'Evaluation data snapshot contains a symlink')
        if path.is_file():
            h=hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda:stream.read(1024*1024),b''):
                    h.update(block)
            entries.append([path.relative_to(root).as_posix(),h.hexdigest()])
        else:
            require(path.is_dir(),'Evaluation data snapshot contains a special file')
    return digest(canonical(entries))


def runtime_identity(args):
    from rpc_competition import IMAGES
    require(not command('git','-C',str(ROOT),'status','--porcelain','--untracked-files=normal'),
            'Scheduled evaluation requires a clean committed checkout')
    roots=(args.private_provider_dir,args.private_data_dir) if args.dataset_mode=='hidden-private' else (
        args.work/'patched/Benchmarks',)
    return {'commit':command('git','-C',str(ROOT),'rev-parse','HEAD').decode(),
            'images':{k:command('docker','image','inspect','--format','{{.Id}}',v).decode()
                      for k,v in sorted(IMAGES.items())},
            'snapshots':[snapshot(p) for p in roots]}


def private_directory(path):
    raw=Path(path).absolute()
    require(not raw.is_symlink(),'Checkpoint directory must not be a symlink')
    raw.mkdir(parents=True,exist_ok=True,mode=0o700)
    p=raw.resolve(strict=True)
    require(raw==p and p!=ROOT and ROOT not in p.parents and
            p.stat().st_uid==os.getuid() and stat.S_IMODE(p.stat().st_mode)&0o077==0,
            'Checkpoint directory must be owner-only and outside the evaluator')
    return p


def atomic_new(path,data):
    fd,tmp=tempfile.mkstemp(prefix='.pending-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.link(tmp,path)
        dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    finally:
        os.unlink(tmp)


class Stop:
    def __init__(self,external):
        self.external=external
        self.local=threading.Event()
        self.lock=threading.Lock()
        self.failure=None
    def fail(self,error):
        with self.lock:
            if self.failure is None:self.failure=error
            self.local.set()
    def is_set(self):
        return self.local.is_set() or (self.external is not None and self.external.is_set())
    def set(self):
        self.local.set()
    def check(self):
        if self.is_set():
            raise asyncio.CancelledError


class Slots:
    def __init__(self,total):
        self.total=self.free=total
        self.cv=threading.Condition()
    def acquire(self,n,stop):
        with self.cv:
            while self.free<n:
                stop.check()
                self.cv.wait(.2)
            stop.check()
            self.free-=n
    def release(self,n):
        with self.cv:
            self.free+=n
            require(self.free<=self.total,'Resource slot accounting error')
            self.cv.notify_all()


class ScheduledEvaluation:
    def __init__(self,evaluator,worker_factory,store_dir,workers,agent_slots,
                 *,identity_fn=None,residual_fn=None):
        require(type(workers) is int and 1<=workers<=4,'Pair workers must be 1–4')
        require(type(agent_slots) is int and 8<=agent_slots<=512,'Invalid Agent slot allocation')
        self.policy=evaluator.policy
        self.plan=evaluator.plan
        self.args=evaluator.args
        self.nodes={c:evaluator.dataset.case_info(c)['nodes'] for c in self.plan['cases']}
        # A compiler is limited to 1 GiB, versus 128 MiB per Agent.
        # Reserve at least 8 Agent-equivalent slots for each pair.
        require(agent_slots>=max(8,max(self.nodes.values())),'Allocation cannot fit the largest case')
        self.slots=Slots(agent_slots)
        self.worker_count=workers
        self.store=private_directory(store_dir)
        if identity_fn is None:
            roots=[Path(self.args.work).resolve()]
            if self.args.dataset_mode=='hidden-private':
                roots.extend(Path(x).resolve() for x in (self.args.private_data_dir,self.args.private_provider_dir))
            require(all(self.store!=p and p not in self.store.parents and self.store not in p.parents for p in roots),
                    'Checkpoint storage overlaps protected inputs or evaluator work')
        self.identity_fn=identity_fn or (lambda:runtime_identity(self.args))
        self.residual_fn=residual_fn or (lambda label:bool(command('docker','ps','-aq','--filter','label='+label)))
        self.group=digest(str(self.store).encode())
        self.lock_fd=os.open(self.store/'service.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            require(stat.S_ISREG(os.fstat(self.lock_fd).st_mode) and
                    os.fstat(self.lock_fd).st_mode&0o077==0,'Unsafe scheduler lock')
            fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            require(not self.residual_fn('cdo.scheduler='+self.group),
                    'Residual scheduled containers; reconcile before restarting')
            self.identity=self.identity_fn()
            self.public_bytes=command('openssl','pkey','-in',str(self.args.key),'-pubout')
            self.cache_namespace=digest(canonical({'identity':self.identity,
                'policy':self.policy,'verification_key':digest(self.public_bytes)}))
            self.directory=private_directory(self.store/self.cache_namespace)
            self.public_key=self.directory/'verification.pem'
            if not self.public_key.exists():
                atomic_new(self.public_key,self.public_bytes+b'\n')
            require(not self.public_key.is_symlink() and self.public_key.is_file()
                    and self.public_key.stat().st_mode&0o077==0
                    and self.public_key.read_bytes()==self.public_bytes+b'\n','Verification key mismatch')
            self.poisoned=threading.Event()
            # Load independent provider instances before starting any threads.
            # Hidden provider loading manipulates Python's import state.
            self.available=queue.SimpleQueue()
            self.available.put(evaluator)
            for _ in range(workers-1):
                worker=worker_factory()
                require(worker.policy==self.policy,'Worker policy differs')
                self.available.put(worker)
            self.check_inputs()
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.lock_fd is not None:
            os.close(self.lock_fd)
            self.lock_fd=None

    def check_inputs(self):
        require(not self.poisoned.is_set(),'Scheduler requires container reconciliation')
        require(self.identity_fn()==self.identity,'Evaluator images or data changed; restart with a new snapshot')
        require(command('openssl','pkey','-in',str(self.args.key),'-pubout')==self.public_bytes,
                'Signing key changed')

    def verify(self,envelope,policy,payload_sha):
        validate_evaluation(envelope,policy,self.public_key)
        require(envelope['receipt']['submission_sha256']==payload_sha,'Checkpoint source mismatch')

    def verify_cached(self,envelope,payload_sha):
        self.check_inputs()
        self.verify(envelope,self.policy,payload_sha)

    def one(self,case,seed,data,payload_sha,stop):
        stop.check()
        pair_plan={**self.plan,'cases':[case],'seeds':[seed]}
        policy=make_policy(pair_plan,{case:self.nodes[case]})
        binding=digest(canonical({'source':payload_sha,'policy':policy}))
        path=self.directory/(binding+'.json')
        self.check_inputs()
        require(not path.is_symlink(),'Unsafe checkpoint path')
        if path.exists():
            require(path.is_file() and path.stat().st_mode&0o077==0,'Unsafe checkpoint permissions')
            envelope=read_json(path,MAX_RECEIPT)
            self.verify(envelope,policy,payload_sha)
            stop.check()
            return envelope
        weight=max(8,self.nodes[case])
        self.slots.acquire(weight,stop)
        worker=self.available.get()
        pair_tag=digest(uuid.uuid4().bytes)
        try:
            stop.check()
            self.check_inputs()
            pair=copy.copy(worker)
            pair.plan=pair_plan
            pair.policy=policy
            pair.resource_labels=('cdo.scheduler='+self.group,'cdo.pair='+pair_tag)
            envelope=pair.evaluate(data,stop)
            self.verify(envelope,policy,payload_sha)
            self.check_inputs()
            stop.check()
        finally:
            try:
                if self.residual_fn('cdo.pair='+pair_tag):
                    raise ValueError('Residual scheduled containers')
            except BaseException:
                self.poisoned.set()
                raise
            finally:
                self.available.put(worker)
                self.slots.release(weight)
        # Do not persist a pair until its container cleanup is confirmed.
        self.check_inputs()
        stop.check()
        atomic_new(path,canonical(envelope)+b'\n')
        return envelope

    def evaluate(self,data,cancel_event=None):
        self.check_inputs()
        payload_sha=digest(data)
        stop=Stop(cancel_event)
        stop.check()
        pairs=ordered_pairs(self.policy)
        done={}
        def task(case,seed):
            try:
                return self.one(case,seed,data,payload_sha,stop)
            except BaseException as exc:
                # Signal failure before a worker can pick up another queued pair.
                stop.fail(exc)
                raise
        try:
            with ThreadPoolExecutor(max_workers=self.worker_count) as pool:
                futures={pool.submit(task,c,s):(c,s) for c,s in pairs}
                try:
                    for f in as_completed(futures):
                        done[futures[f]]=f.result()
                        print('SCHEDULED_PAIR_PASS completed={}/{}'.format(len(done),len(pairs)),flush=True)
                except BaseException:
                    stop.set()
                    for f in futures: f.cancel()
                    raise
        except BaseException:
            if stop.failure is not None:raise stop.failure
            raise
        stop.check()
        self.check_inputs()
        receipts=[done[p] for p in pairs]
        if len(receipts)==1:
            return receipts[0]
        row_fields=ROW_FIELDS|(CONSENSUS_ROW_FIELDS if self.policy['termination']=='consensus_or_budget' else set())
        rows=[{k:e['receipt'][k] for k in row_fields} for e in receipts]
        first=receipts[0]['receipt']
        fields=('status','submission_sha256','algorithm_id','language','dataset','source_review')
        head={k:first[k] for k in fields}
        require(all(all(e['receipt'][k]==v for k,v in head.items()) for e in receipts),
                'Pair receipt provenance differs')
        receipt={**head,'schema':self.policy['receipt_schema'],
                 'policy_sha256':digest(canonical(self.policy)),
                 'runs':rows,'scores':aggregate(rows,self.policy)}
        envelope={'receipt':receipt,'signature':signature(receipt,self.args.key)}
        self.verify(envelope,self.policy,payload_sha)
        require(len(canonical(envelope))<MAX_RECEIPT-4096,'Complete receipt exceeds transport allowance')
        return envelope
