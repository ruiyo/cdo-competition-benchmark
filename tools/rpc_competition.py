#!/usr/bin/env python3
"""Organizer runner for isolated, independently executing JSONL agent nodes.

Docker is the default. The explicit process backend is ONLY for trusted local
development: it does not provide filesystem or process isolation.
"""
from __future__ import annotations
import argparse
import asyncio
import csv
import json
import math
import os
import resource
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
import numpy as np
from common import ROOT, DEFAULT_WORK, write_json
from competition import load_plan, evaluate, read_json
from standard_dataset import Legacy2025Dataset,validate_local_oracle
from agent_protocol import API, MAX_FRAME, Session, require
from source_compliance import scan_submission
sys.path.insert(0,str(ROOT/'sdk/python'))
import cdo_wire as wire

IMAGES = {'python':'cdo-agent-python:0.6.2','cpp':'cdo-agent-cpp:0.6.2'}
MAX_BINARY_BYTES = 32 * 1024 * 1024
COMPILE_TIMEOUT = 180
MAX_SUBMISSION_BYTES = 32 * 1024 * 1024
MAX_LOG_BYTES = 65536

def load_submission(directory):
    root=Path(directory).resolve()
    require(root.is_dir(), 'Submission directory missing')
    s=read_json(root/'submission.json')
    require(isinstance(s,dict) and s.get('language') in IMAGES,'Unsupported submission runtime')
    lang=s['language']
    expected={'schema','api','algorithm_id','language'}|({'entrypoint'} if lang=='python' else {'sources'})
    require(set(s)==expected,'Unexpected submission manifest fields')
    require(s['schema']=='cdo.submission.v1' and s['api']==API,'Unsupported submission API')
    require(isinstance(s['algorithm_id'],str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}',s['algorithm_id']),'Invalid algorithm_id')
    if lang=='python':
        entry=s['entrypoint']
        require(isinstance(entry,str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*\.py',entry),'Entrypoint must be a root-level .py file')
        require((root/entry).is_file(),'Entrypoint not found')
    else:
        sources=s['sources']
        require(isinstance(sources,list) and 1<=len(sources)<=128,'Invalid C++ source list')
        for rel in sources:
            require(isinstance(rel,str) and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',p) for p in rel.split('/')),
                    'Invalid C++ source path')
            p=(root/rel).resolve()
            require(root in p.parents and p.is_file() and p.suffix in ('.cpp','.cc','.cxx'),'Invalid C++ source file')
        require(len(set(sources))==len(sources),'Duplicate C++ sources')
    return root,s

def stage_submission(root,target):
    """Copy only regular files and directories; no symlinks, devices or sockets."""
    total=0; count=0
    target.mkdir(mode=0o755)
    for p in sorted(root.rglob('*')):
        rel=p.relative_to(root)
        mode=p.lstat().st_mode
        require(not stat.S_ISLNK(mode),'Submission symlinks are prohibited')
        dst=target/rel
        if stat.S_ISDIR(mode):
            dst.mkdir(mode=0o755,exist_ok=True)
            dst.chmod(0o755)  # Docker runs as UID 65534, independent of host umask.
        else:
            require(stat.S_ISREG(mode),'Non-regular submission file')
            count+=1;total+=p.stat().st_size
            require(total<=MAX_SUBMISSION_BYTES and count<=2048,'Submission exceeds staging limits')
            dst.parent.mkdir(parents=True,exist_ok=True)
            # Only staged submission directories are traversable, never the host private root.
            for parent in dst.parents:
                if parent==target: break
                parent.chmod(0o755)
            shutil.copyfile(p,dst);dst.chmod(0o644)
    target.chmod(0o755)

def docker_limits(name,memory,pids,scratch,resource_labels=()):
    return ['docker','run','--rm','--pull','never','-i','--name',name,
            '--network','none','--ipc','private','--read-only','--cap-drop','ALL',
            '--security-opt','no-new-privileges','--user','65534:65534',
            '--pids-limit',str(pids),'--memory',memory,'--memory-swap',memory,
            '--cpus','1','--ulimit','nofile=64:64',
            '--tmpfs',f'/tmp:rw,noexec,nosuid,nodev,size={scratch},mode=1777',
            '-e','OMP_NUM_THREADS=1','-e','OPENBLAS_NUM_THREADS=1',
            '-e','MKL_NUM_THREADS=1','-e','NUMEXPR_NUM_THREADS=1',
            *[v for label in resource_labels for v in ('--label',label)]]

def command(backend,stage,submission,artifact,name,transport,socket_dir=None,resource_labels=()):
    lang=submission['language']
    if backend=='docker':
        prefix=docker_limits(name,'128m',32,'16m',resource_labels)+['-e','CDO_TRANSPORT='+transport,
            '--mount',f'type=bind,src={stage},dst=/submission,readonly',
            '--workdir','/submission']
        if lang=='python':
            executable='/usr/local/bin/python3'
            argv=['-B','-u','/submission/'+submission['entrypoint']]
        else:
            prefix+=['--mount',f'type=bind,src={artifact},dst=/agent,readonly']
            executable='/agent'
            argv=[]
        if socket_dir is not None:
            # Mount only this node's endpoint; no shared socket directory.
            prefix+=['--mount',f'type=bind,src={socket_dir},dst=/run/cdo,readonly']
            return prefix+['--entrypoint','/opt/cdo/socket-launcher',IMAGES[lang],executable,*argv]
        return prefix+['--entrypoint',executable,IMAGES[lang],*argv]
    if lang=='python': return [sys.executable,'-B','-u',str(stage/submission['entrypoint'])]
    return [str(artifact)]

async def compile_cpp(stage,submission,temp,backend,log,resource_labels=()):
    # The untrusted C++ source is compiled inside a separate restricted
    # container, never with an organizer-side compiler in Docker mode.
    build=temp/'build';build.mkdir(mode=0o777);build.chmod(0o777)
    name='cdo-build-'+uuid.uuid4().hex[:16]
    if backend=='docker':
        cmd=docker_limits(name,'1g',64,'256m',resource_labels)+[
            '--ulimit','fsize=33554432:33554432',
            '--mount',f'type=bind,src={stage},dst=/submission,readonly',
            '--mount',f'type=bind,src={build},dst=/output',
            '--workdir','/submission','--entrypoint','g++',IMAGES['cpp'],
            '-std=c++17','-O2','-DNDEBUG','-I/opt/cdo/sdk','-I/usr/include/eigen3','-I/submission',
            *('/submission/'+p for p in submission['sources']),'-o','/output/agent']
    else:
        require(shutil.which('g++'),'Trusted local C++ compiler missing')
        cmd=['g++','-std=c++17','-O2','-DNDEBUG','-I'+str(ROOT/'sdk/cpp'),'-I/usr/include/eigen3','-I'+str(stage),
             *(str(stage/p) for p in submission['sources']),'-o',str(build/'agent')]
    proc=await asyncio.create_subprocess_exec(*cmd,stdin=asyncio.subprocess.DEVNULL,stdout=asyncio.subprocess.PIPE,
              stderr=asyncio.subprocess.STDOUT,cwd=stage,start_new_session=True,
              env=child_env() if backend=='process' else None)
    drain=asyncio.create_task(drain_stderr(proc.stdout,log))
    try:
        await asyncio.wait_for(asyncio.gather(proc.wait(),drain),timeout=COMPILE_TIMEOUT)
        require(proc.returncode==0,'C++ compilation failed; see compile.log')
    finally:
        if not drain.done(): drain.cancel()
        await asyncio.gather(drain,return_exceptions=True)
        await clean([proc],[name] if backend=='docker' else [],backend)
    source=build/'agent'
    st=source.lstat()
    require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=MAX_BINARY_BYTES,'Invalid compiled executable')
    artifact=temp/'agent'
    shutil.copyfile(source,artifact)
    artifact.chmod(0o555)
    return artifact

def child_env(transport='jsonl'):
    # This is hygiene, not isolation; process mode can still read host files.
    return {'PATH':os.environ.get('PATH','/usr/bin:/bin'),'LANG':'C.UTF-8',
            'HOME':'/tmp','PYTHONPATH':str(ROOT/'sdk/python'),'CDO_TRANSPORT':transport,
            'PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1',
            'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}

def reject_constant(x):
    raise ValueError('Invalid JSON constant: '+x)

def unique_keys(pairs):
    d={}
    for k,v in pairs:
        require(k not in d,'Duplicate JSON key')
        d[k]=v
    return d

async def drain_stderr(stream,path):
    kept=0
    with path.open('wb') as f:
        while True:
            data=await stream.read(8192)
            if not data: break
            if kept<MAX_LOG_BYTES:
                data=data[:MAX_LOG_BYTES-kept];f.write(data);kept+=len(data)

def json_array_default(x):
    if isinstance(x,np.ndarray): return x.tolist()
    if isinstance(x,np.generic): return x.item()
    raise TypeError('Unexpected object in response')

async def read_request(stream,session,transport):
    if transport=='binary':
        try:
            header=await stream.readexactly(wire.HEADER.size)
        except asyncio.IncompleteReadError as e:
            if not e.partial: return None
            raise ValueError('Incomplete binary header') from None
        m,p=wire.lengths(header)
        try:
            raw=await stream.readexactly(m)
            payload=await stream.readexactly(p)
        except asyncio.IncompleteReadError:
            raise ValueError('Incomplete binary frame') from None
        start=time.perf_counter()
        request=wire.request(*wire.unpack(header,raw,payload),session.d)
        session.profile['binary_decode_seconds']+=time.perf_counter()-start
        size=len(header)+m+p
    else:
        line=await stream.readline()
        if not line: return None
        require(len(line)<=MAX_FRAME and line.endswith(b'\n'),'Oversized or incomplete protocol frame')
        start=time.perf_counter()
        request=json.loads(line,parse_constant=reject_constant,object_pairs_hook=unique_keys)
        session.profile['json_decode_seconds']+=time.perf_counter()-start
        size=len(line)
    session.profile['request_bytes']+=size
    return request,size

def encode_response(response,session,transport):
    start=time.perf_counter()
    if transport=='binary':
        encoded=wire.pack(*wire.response_parts(response))
        session.profile['binary_encode_seconds']+=time.perf_counter()-start
    else:
        encoded=(json.dumps(response,allow_nan=False,separators=(',',':'),default=json_array_default)+'\n').encode()
        session.profile['json_encode_seconds']+=time.perf_counter()-start
    require(len(encoded)<=MAX_FRAME,'Response exceeds frame limit')
    session.profile['response_bytes']+=len(encoded)
    return encoded

async def serve_io(reader,writer,node,session,transport):
    expected_id=1
    while True:
        incoming=await read_request(reader,session,transport)
        if incoming is None: break
        req,size=incoming
        require(isinstance(req,dict) and type(req.get('id')) is int and req['id']==expected_id,
                'Requests must have sequential integer ids starting at 1')
        expected_id+=1
        try:
            result=await session.request(node,req,size)
            ops=session.profile['requests'];op=req['op'];ops[op]=ops.get(op,0)+1
            response={'id':req['id'],'ok':True,'result':result}
        except ValueError as e:
            # A protocol violation invalidates the whole run.
            writer.write(encode_response({'id':req['id'],'ok':False,'error':str(e)},session,transport))
            await writer.drain()
            raise
        writer.write(encode_response(response,session,transport))
        await writer.drain()

async def serve(proc,node,session,log_path,transport,endpoint=None):
    stderr=asyncio.create_task(drain_stderr(proc.stderr,log_path))
    writer=None
    exited=None
    try:
        if endpoint is not None:
            # Fail promptly if startup/exec failed before connecting.
            exited=asyncio.create_task(proc.wait())
            done,_=await asyncio.wait((endpoint,exited),return_when=asyncio.FIRST_COMPLETED)
            require(endpoint in done and not endpoint.cancelled(),
                    f'Agent {node} exited before connecting')
            reader,writer=endpoint.result()
            await serve_io(reader,writer,node,session,transport)
        else:
            writer=proc.stdin
            await serve_io(proc.stdout,writer,node,session,transport)
        rc=await proc.wait()
        require(rc==0,f'Agent {node} exited with code {rc}')
        require(session.final[node] is not None,f'Agent {node} exited without submitting a solution')
    finally:
        if writer is not None: writer.close()
        if exited is not None:
            if not exited.done(): exited.cancel()
            await asyncio.gather(exited,return_exceptions=True)
        if proc.returncode is not None and not stderr.done():
            try:
                await asyncio.wait_for(asyncio.shield(stderr),timeout=1)
            except asyncio.TimeoutError:
                pass
        if not stderr.done():
            stderr.cancel()
        await asyncio.gather(stderr,return_exceptions=True)

async def private_endpoint(root,node):
    # Each container receives only its own isolated endpoint directory.
    path=root/str(node)
    path.mkdir(mode=0o755)
    path.chmod(0o755)  # Per-node bind mount, not its private host parent.
    sock=path/'agent.sock'
    connected=asyncio.get_running_loop().create_future()
    server=None
    def accept(reader,writer):
        if connected.done():
            writer.close()
            return
        connected.set_result((reader,writer))
        server.close()  # one connection for the whole agent lifetime
    options={'cleanup_socket':False} if sys.version_info>=(3,13) else {}
    server=await asyncio.start_unix_server(accept,path=str(sock),limit=MAX_FRAME+1,**options)
    sock.chmod(0o666)
    return path,server,connected

def remove_named_containers(names, attempts=12, pause=.25, run=subprocess.run, sleep=time.sleep):
    """Wait for exact owned container names to disappear, including --rm races."""
    wanted=set(names)
    if not wanted:
        return
    empty_polls=0
    last_error=''
    remaining=set(wanted)
    for _ in range(attempts):
        try:
            listed=run(['docker','ps','-a','--format','{{.Names}}'],
                       capture_output=True,text=True,timeout=10,check=True)
            remaining=wanted.intersection(listed.stdout.splitlines())
            if remaining:
                empty_polls=0
                run(['docker','rm','-f',*sorted(remaining)],capture_output=True,
                    text=True,timeout=30,check=False)
            else:
                empty_polls+=1
                if empty_polls>=2:
                    return
        except (OSError,subprocess.SubprocessError) as exc:
            empty_polls=0
            last_error=str(exc)
        sleep(pause)
    raise RuntimeError(f'Docker cleanup not confirmed for {sorted(wanted)}; '
                       f'last remaining={sorted(remaining)}; {last_error}')

async def clean(procs,names,backend):
    for proc in procs:
        if proc.returncode is None:
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
    # Reap the Docker clients before checking daemon-side container state.
    if procs:
        try: await asyncio.wait_for(asyncio.gather(*(p.wait() for p in procs),return_exceptions=True),timeout=10)
        except asyncio.TimeoutError: pass
    if backend=='docker' and names:
        # Auto-removal can be asynchronous. Never silently accept residual containers.
        await asyncio.to_thread(remove_named_containers,names)

async def sample_host_memory(session):
    # Host-wide MemAvailable, not per-container RSS or a guarantee of cgroup headroom.
    while True:
        try:
            for line in Path('/proc/meminfo').read_text().splitlines():
                if line.startswith('MemAvailable:'):
                    value=int(line.split()[1]); prev=session.profile['min_host_mem_available_kib']
                    session.profile['min_host_mem_available_kib']=value if prev is None else min(prev,value)
                    break
        except (OSError,ValueError):
            pass
        await asyncio.sleep(.5)

async def execute(session,stage,submission,artifact,backend,logdir,timeout,transport,channel='stdio',cancel_event=None,resource_labels=()):
    procs=[];names=[];tasks=[];endpoints=[]
    token='cdo-'+uuid.uuid4().hex[:16]
    logdir.mkdir(parents=True,exist_ok=True)
    sockets=tempfile.TemporaryDirectory(prefix='cdo-sock-') if channel=='unix' else None
    async def run():
        for node in range(session.n):
            if cancel_event is not None and cancel_event.is_set():
                raise asyncio.CancelledError
            name=f'{token}-{node}'
            socket_dir=None
            connected=None
            if sockets is not None:
                socket_dir,server,connected=await private_endpoint(Path(sockets.name),node)
                endpoints.append((server,connected))
            if backend=='docker': names.append(name)
            p=await asyncio.create_subprocess_exec(*command(backend,stage,submission,artifact,name,transport,socket_dir,resource_labels),
                  stdin=asyncio.subprocess.DEVNULL if sockets is not None else asyncio.subprocess.PIPE,
                  stdout=asyncio.subprocess.DEVNULL if sockets is not None else asyncio.subprocess.PIPE,
                  stderr=asyncio.subprocess.PIPE,limit=MAX_FRAME+1,cwd=stage,
                  env=child_env(transport) if backend=='process' else None,start_new_session=True)
            procs.append(p)
            tasks.append(asyncio.create_task(serve(p,node,session,logdir/f'node_{node:03d}.stderr.log',transport,connected)))
        await asyncio.gather(*tasks)
    async def wait_for_cancel():
        while cancel_event is not None and not cancel_event.is_set():
            await asyncio.sleep(0.1)
    monitor=asyncio.create_task(sample_host_memory(session))
    run_task=asyncio.create_task(run())
    cancel_task=asyncio.create_task(wait_for_cancel()) if cancel_event is not None else None
    try:
        if cancel_task is None:
            await asyncio.wait_for(run_task,timeout=timeout)
        else:
            done,_=await asyncio.wait((run_task,cancel_task),timeout=timeout,
                                      return_when=asyncio.FIRST_COMPLETED)
            if not done:
                raise asyncio.TimeoutError
            if run_task in done:
                cancel_task.cancel()
                await run_task
            elif cancel_task in done and cancel_event.is_set():
                raise asyncio.CancelledError
            else:
                cancel_task.cancel()
                await run_task
    finally:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
        if not run_task.done():
            run_task.cancel()
        await asyncio.gather(run_task,return_exceptions=True)
        if cancel_task is not None:
            await asyncio.gather(cancel_task,return_exceptions=True)
        monitor.cancel()
        await asyncio.gather(monitor,return_exceptions=True)
        for t in tasks:
            if not t.done(): t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        for server,connected in endpoints:
            server.close()
            if connected.done() and not connected.cancelled():
                connected.result()[1].close()
            else: connected.cancel()
        await clean(procs,names,backend)
        for server,_ in endpoints:
            try: await asyncio.wait_for(server.wait_closed(),timeout=2)
            except asyncio.TimeoutError: pass
        if sockets is not None: sockets.cleanup()

def make_record(dataset,case,seed,plan,session,seconds,solutions):
    n=session.n; x=np.asarray(session.final,dtype=np.float64)
    np.savetxt(solutions,x,delimiter=',',fmt='%.17g')
    # The organizer, not the submitted code, computes scores and counters.
    scores=dataset.score_solutions(case,x)
    over=[max(0,v-session.budget) for v in session.fes]
    costs=[e+p for e,p in zip(session.events,session.population)]
    record={'schema':2,'status':'ok','problem':case,'seed':seed,'nodes':n,
            'dimension':session.d,'max_fes':session.budget,'termination':plan['termination'],
            **scores,'elapsed_seconds':seconds,
            'fes_per_node':session.fes,'fes_total':sum(session.fes),
            'fes_min':min(session.fes),'fes_max':max(session.fes),
            'fes_overrun_per_node':over,'fes_overrun_total':sum(over),'fes_overrun_max':max(over),
            'events_per_node':session.events,'communication_events_total':sum(session.events),
            'population_per_node':session.population,'communicated_population_total':sum(session.population),
            'cost_per_node':costs,'communication_cost_total':sum(costs),'communication_cost_mean':sum(costs)/n,
            'control_messages_per_node':[0]*n,'control_messages_total':0}
    if plan['termination']=='consensus_or_budget':
        record.update({'termination_reason':session.termination_reason,
                       'consensus_error':session.consensus_last_error,
                       'consensus_stable_checks':session.consensus_stable_checks,
                       'consensus_stop_round':session.consensus_stop_round})
    return record

def failure_code(message):
    """Bounded organizer diagnostic category; never echo participant text."""
    if message=='TIMEOUT': return 'timeout'
    if re.fullmatch(r'Agent [0-9]+ exited before connecting',message): return 'agent_startup'
    if re.fullmatch(r'Agent [0-9]+ exited with code -?[0-9]+',message): return 'agent_exit'
    if re.fullmatch(r'Agent [0-9]+ exited without submitting a solution',message): return 'missing_solution'
    if message=='FE overrun cap exceeded': return 'fe_cap'
    if message=='C++ compilation failed; see compile.log': return 'compile'
    if message.startswith('Docker cleanup not confirmed'): return 'cleanup'
    if message in ('Local oracle returned an invalid value count',
                   'Local oracle returned a non-finite or non-numeric value'):
        return 'oracle_output'
    return 'evaluation_error'


def test(args,dataset=None,cancel_event=None):
    require(args.channel=='stdio' or args.backend=='docker','Unix channel is available only for isolated Docker agents')
    root,submission=load_submission(args.submission)
    resource_labels=getattr(args,'resource_labels',())
    require(all(re.fullmatch(r'cdo\.(scheduler|pair)=[a-f0-9]{64}',label) for label in resource_labels),
            'Invalid trusted resource labels')
    # The public development default is unchanged. The trusted Bridge may inject
    # an organizer-only DatasetProvider loaded outside the public repository.
    dataset=dataset or Legacy2025Dataset(args.work.resolve()/'patched/Benchmarks')
    plan=load_plan(args.plan,dataset)
    out=args.output.resolve()
    require(not out.exists() or (out.is_dir() and not any(out.iterdir())),'Use a new empty report directory')
    # Avoid recursively copying the report or the organizer's work directory.
    require(out!=root and root not in out.parents,'Reports must be outside submission')
    require(args.work.resolve()!=root and root not in args.work.resolve().parents,'Organizer work must be outside submission')
    out.mkdir(parents=True,exist_ok=True)
    trust='docker_isolated_prototype' if args.backend=='docker' else 'trusted_process_development_only'
    write_json(out/'summary.json',{'status':'running','trust_model':trust})
    rows=[]
    try:
        if args.backend=='docker':
            require(shutil.which('docker'),'Docker is required (no automatic fallback)')
            subprocess.run(['docker','image','inspect',IMAGES[submission['language']]],stdout=subprocess.DEVNULL,check=True,timeout=30)
        write_json(out/'dataset.json',dataset.public_catalog())
        write_json(out/'test_plan.json',plan)
        write_json(out/'submission.json',submission)
        with tempfile.TemporaryDirectory(prefix='cdo-submission-') as tmp:
            temp=Path(tmp)
            stage=temp/'submission'
            stage_submission(root,stage)
            source_review=scan_submission(stage)
            write_json(out/'source_review.json',source_review)
            artifact=asyncio.run(compile_cpp(stage,submission,temp,args.backend,out/'compile.log',resource_labels)) if submission['language']=='cpp' else None
            for case in plan['cases']:
                for seed in plan['seeds']:
                    if cancel_event is not None and cancel_event.is_set():
                        raise asyncio.CancelledError
                    stem=f'{case}_{seed}'
                    entry={'algorithm_id':submission['algorithm_id'],'case':case,'seed':seed,'status':'fail'}
                    session=None
                    start=time.monotonic();cpu_start=time.process_time()
                    try:
                        oracle=validate_local_oracle(dataset.create_local_oracle(case),dataset.case_info(case))
                        session=Session(oracle,seed,plan['max_fes_per_node'],plan['termination'],plan.get('max_fes_overrun_per_node'),plan.get('consensus_tolerance'),plan.get('consensus_stable_window'),plan.get('consensus_error_mode','mean'))
                        asyncio.run(execute(session,stage,submission,artifact,args.backend,out/(stem+'.logs'),plan['timeout_seconds'],args.transport,args.channel,cancel_event,resource_labels))
                        record=make_record(dataset,case,seed,plan,session,time.monotonic()-start,out/(stem+'.csv'))
                        write_json(out/(stem+'.native.json'),record)
                        entry.update(evaluate(dataset,plan,case,seed,record,out/(stem+'.csv')))
                        entry['trust_model']=trust
                    except asyncio.TimeoutError:
                        entry['error']='TIMEOUT'
                    except Exception as e:
                        entry['error']=str(e) or type(e).__name__
                    if session is not None:
                        wall=time.monotonic()-start
                        profile={'schema':'cdo.profile.v1','algorithm_id':submission['algorithm_id'],
                                 'case':case,'seed':seed,'nodes':session.n,'budget':session.budget,
                                 'backend':args.backend,'transport':args.transport,'channel':args.channel,'status':entry['status'],'wall_seconds':wall,
                                 'organizer_cpu_seconds':time.process_time()-cpu_start,
                                 'organizer_peak_rss_kib_since_process_start':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                 'fes_total':sum(session.fes),'evaluations_per_wall_second':sum(session.fes)/max(wall,1e-12),
                                 **session.profile}
                        audit=session.profile['communication_audit']
                        require(audit['events']==sum(session.events) and
                                audit['events_per_sender']==session.events and
                                sum(audit['events_per_receiver'])==audit['events'],
                                'Communication audit counters do not reconcile')
                        entry['communication_audit']=audit
                        entry['source_review']=source_review
                        write_json(out/(stem+'.profile.json'),profile)
                    write_json(out/(stem+'.evaluation.json'),entry)
                    rows.append(entry)
                    if entry['status']=='fail':
                        print('CDO_EVALUATION_FAILURE code='+failure_code(entry.get('error','')),flush=True)
                    print(entry['status'].upper(),submission['algorithm_id'],stem,entry.get('error',entry.get('metrics')),flush=True)
        write_json(out/'runs.json',rows)
        fields=['algorithm_id','case','seed','status','fitness','disagreement','communication_cost_mean','communication_cost_total','fes_total','fes_overrun_max','elapsed_seconds','error']
        with (out/'runs.csv').open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');writer.writeheader()
            for r in rows: writer.writerow({**r,**r.get('metrics',{})})
        count=sum(r['status']=='pass' for r in rows)
        ok=count==len(plan['cases'])*len(plan['seeds'])
        write_json(out/'summary.json',{'schema':'cdo.evaluation.v1','status':'pass' if ok else 'fail',
                   'algorithm_id':submission['algorithm_id'],'dataset':dataset.identity,
                   'backend':args.backend,'transport':args.transport,'channel':args.channel,'language':submission['language'],'trust_model':trust,'passed_runs':count,'total_runs':len(rows),
                   'scientific_performance_validated':False})
        return 0 if ok else 1
    except Exception as e:
        print('CDO_EVALUATION_FAILURE code='+failure_code(str(e)),flush=True)
        write_json(out/'summary.json',{'status':'fail','error':str(e),'trust_model':trust})
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,default=DEFAULT_WORK)
    p.add_argument('--submission',type=Path,required=True)
    p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--backend',choices=('docker','process'),default='docker')
    p.add_argument('--transport',choices=('jsonl','binary'),default='jsonl',help='Organizer-selected codec; JSONL remains the compatibility default')
    p.add_argument('--channel',choices=('stdio','unix'),default='stdio',help='Docker-only private Unix socket channel, or compatibility stdio')
    return test(p.parse_args())

if __name__=='__main__': raise SystemExit(main())
