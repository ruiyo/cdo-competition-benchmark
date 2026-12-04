#!/usr/bin/env python3
"""Run an organizer-trusted algorithm submission on ordinary Codabench workers."""
from __future__ import annotations
import argparse
import asyncio
import json
import platform
import shutil
import tempfile
import time
from pathlib import Path
from trusted_runtime import ROOT,TRUST,np,runner,dataset_and_plan,require,read_archive,safe_extract,digest
from common import write_json
from competition import evaluate
from agent_protocol import Session

async def progress(session):
    while True:
        await asyncio.sleep(30)
        print('CDO_PROGRESS',json.dumps({'fes_min':min(session.fes),'fes_max':max(session.fes),
              'fes_total':sum(session.fes),'budget_per_node':session.budget,
              'finished_nodes':sum(x is not None for x in session.final)}),flush=True)

async def optimize(ds,plan,root,manifest,temp,out):
    stage=temp/'staged'
    runner.stage_submission(root,stage)
    artifact=None
    if manifest['language']=='cpp':
        print('CDO_COMPILING_CPP',manifest['algorithm_id'],flush=True)
        artifact=await runner.compile_cpp(stage,manifest,temp,'process',out/'compile.log')
    case=plan['cases'][0];seed=plan['seeds'][0]
    # Important: construct Session inside the running loop for Python 3.7.
    session=Session(ds.create_local_oracle(case),seed,plan['max_fes_per_node'],plan['termination'])
    p=asyncio.create_task(progress(session))
    started=time.monotonic()
    print('CDO_OPTIMIZATION_START',json.dumps({'case':case,'seed':seed,'nodes':session.n,
          'dimension':session.d,'budget_per_node':session.budget,'algorithm':manifest['algorithm_id'],
          'python':platform.python_version(),'numpy':np.__version__,'trust_model':TRUST}),flush=True)
    try:
        await runner.execute(session,stage,manifest,artifact,'process',out/'node_logs',
                             plan['timeout_seconds'],'binary','stdio')
    finally:
        p.cancel()
        await asyncio.gather(p,return_exceptions=True)
    elapsed=time.monotonic()-started
    native=runner.make_record(ds,case,seed,plan,session,elapsed,out/'solutions.csv')
    verified=evaluate(ds,plan,case,seed,native,out/'solutions.csv')
    write_json(out/'native.json',native)
    write_json(out/'evaluation.json',verified)
    write_json(out/'profile.json',{'wall_seconds':elapsed,'nodes':session.n,'fes_total':sum(session.fes),**session.profile})
    print('CDO_OPTIMIZATION_PASS',json.dumps({'metrics':verified['metrics'],'fes_total':verified['fes_total'],
          'fes_per_node_min':min(verified['fes_per_node']),'fes_per_node_max':max(verified['fes_per_node']),
          'communication_cost_mean':verified['communication_cost_mean'],'elapsed_seconds':elapsed}),flush=True)
    return verified

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--submission',type=Path,default=Path('/app/ingested_program'))
    p.add_argument('--output',type=Path,default=Path('/app/output'))
    a=p.parse_args()
    ds,plan=dataset_and_plan()
    # The outer ZIP has one nested archive. The worker may add metadata.
    names={x.name for x in a.submission.iterdir()}
    nested='submission.zip' in names
    if nested:
        require(names<={'submission.zip','metadata'},'Nested upload must contain only submission.zip')
        data=read_archive(a.submission/'submission.zip')
    else:
        require('submission.json' in names,'Upload a ZIP with submission.json and algorithm sources at its root')
        data=None
    out=a.output/'evaluation'
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/'plan.json',plan)
    write_json(out/'summary.json',{'status':'running','trust_model':TRUST})
    try:
        with tempfile.TemporaryDirectory(prefix='cdo-trusted-') as tmp:
            temp=Path(tmp);root=temp/'source'
            if nested:
                safe_extract(data,root)
            else:
                runner.stage_submission(a.submission,root)
                metadata=root/'metadata'
                if metadata.is_file(): metadata.unlink()
            source_digest=digest(json.dumps([[p.relative_to(root).as_posix(),digest(p.read_bytes())] for p in sorted(root.rglob('*')) if p.is_file()],separators=(',',':')).encode())
            root,manifest=runner.load_submission(root)
            write_json(out/'submission.json',manifest)
            r=asyncio.run(optimize(ds,plan,root,manifest,temp,out))
            write_json(out/'summary.json',{'schema':'cdo.hosted-development.v1','status':'pass',
                        'trust_model':TRUST,'dataset':ds.identity,'case':r['case'],'seed':r['seed'],
                        'algorithm_id':manifest['algorithm_id'],'language':manifest['language'],
                        'submission_sha256':digest(data) if nested else None,'source_tree_sha256':source_digest,
                        'upload_layout':'nested' if nested else 'direct','budget_per_node':plan['max_fes_per_node'],
                        'python_version':platform.python_version(),'numpy_version':np.__version__,
                        'official_ranking_defined':False,'node_isolation_certified':False})
    except Exception as e:
        write_json(out/'summary.json',{'status':'fail','trust_model':TRUST,'error':str(e)})
        # Trusted development only; emit bounded diagnostics from compile/agents.
        logs=[out/'compile.log']+list((out/'node_logs').glob('*.stderr.log'))[:4]
        for path in logs:
            if path.is_file():
                with path.open('rb') as f:
                    print('CDO_DIAGNOSTIC',path.name,f.read(8192).decode('utf-8','replace'),flush=True)
        raise

if __name__=='__main__':main()
