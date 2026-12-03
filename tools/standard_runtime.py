"""Shared, algorithm-independent native process utilities."""
from __future__ import annotations
import os
import signal
import subprocess
import time
from pathlib import Path

def run_process(cmd,env,cwd,log: Path,timeout):
    log.parent.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    with log.open('w',encoding='utf-8') as f:
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,env=env,cwd=cwd,start_new_session=True)
        try: rc=p.wait(timeout=timeout); timed_out=False
        except subprocess.TimeoutExpired:
            timed_out=True
            try: os.killpg(p.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            try: p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try: os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                p.wait()
            rc=p.returncode
    return rc,timed_out,time.monotonic()-start


def make_env(root):
    env=os.environ.copy();env.update({'CDO_BENCHMARK_DIR':str(root),'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'})
    if hasattr(os,'geteuid') and os.geteuid()==0:env.update({'OMPI_ALLOW_RUN_AS_ROOT':'1','OMPI_ALLOW_RUN_AS_ROOT_CONFIRM':'1'})
    return env


