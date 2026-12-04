"""Private hosted development runtime; NOT an adversarial sandbox.

All evaluator and SDK code is the existing standard implementation. The only
runtime adaptation here is the legacy Python 3.7 compatibility bootstrap.
"""
from __future__ import annotations
import os
import sys
import typing
from pathlib import Path

ROOT=Path(__file__).resolve().parent
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
sys.dont_write_bytecode=True
# Protocol is used only as a static type-checking base class in these modules.
# Python 3.7 has no typing.Protocol. It is never used for runtime validation.
if not hasattr(typing,'Protocol'):
    typing.Protocol=object
VENDOR=ROOT/'vendor/python'
if sys.version_info[:2]==(3,7) and VENDOR.is_dir():
    sys.path.insert(0,str(VENDOR))
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'sdk/python'))
import numpy as np
from common import git_blob_sha,SOURCE_BLOBS
from standard_dataset import Legacy2025Dataset
from competition import load_plan,evaluate
from contract import read_archive,safe_extract,digest,require
import rpc_competition as runner

TRUST='trusted_private_process_only'

def dataset_and_plan():
    data=ROOT/'Benchmarks'
    for rel,sha in SOURCE_BLOBS.items():
        if rel.startswith('Benchmarks/data/'):
            require(git_blob_sha(ROOT/rel)==sha,'Original benchmark data changed')
    ds=Legacy2025Dataset(data)
    plan=load_plan(ROOT/'plan.json',ds)
    require(len(plan['cases'])==len(plan['seeds'])==1 and plan['termination']=='budget','Expected one complete budget run')
    return ds,plan

# The child environment must use the same NumPy and SDK as the organizer.
# No credentials, arbitrary shell commands, or dependency installs.
_original_child_env=runner.child_env
def child_env(transport='jsonl'):
    env=_original_child_env(transport)
    if sys.version_info[:2]==(3,7) and VENDOR.is_dir():
        env['PYTHONPATH']=str(ROOT/'sdk/python')+os.pathsep+str(VENDOR)
    return env
runner.child_env=child_env
