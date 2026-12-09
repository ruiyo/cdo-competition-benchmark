#!/usr/bin/env python3
"""Development-only capacity and actual signed-evaluation pressure study.

Run original SDK baselines through the scheduled isolated Bridge evaluator.
Never import formal hidden data into this study or export raw profiles.
"""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from bridge import Evaluation
from build_bundle import make_inner_submission
from contract import canonical,digest,read_json,require
from multi_policy import make_policy,ordered_pairs
from pair_scheduler import ScheduledEvaluation,atomic_new

ROOT=Path(__file__).resolve().parents[1]
MIB=1024**2
GIB=1024**3
LADDER=(100000,1000000,3000000)
DEADLINES={100000:900,1000000:1800,3000000:3600}
BASELINES={'CCSA-DES':('ccsa_des_sdk','baselines/ccsa_des_sdk'),
           'MASOIE':('masoie_sdk','work/submissions/masoie_sdk')}
SAFETY=1.5


def host_admission(available_bytes,daemon_bytes,requested):
    """Conservative cap-based admission, not a reservation or RSS measurement."""
    require(type(available_bytes) is int and type(daemon_bytes) is int and
            available_bytes>0 and daemon_bytes>0,'Invalid memory observation')
    require(type(requested) is int and 8<=requested<=512,'Invalid requested slots')
    capacity=min(available_bytes,daemon_bytes)
    # Keep headroom for the trusted evaluator, Docker, mailboxes and OS.
    reserve=max(2*GIB,(capacity+3)//4)
    slots=min(requested,max(0,(capacity-reserve)//(128*MIB)))
    return {'available_bytes':available_bytes,'daemon_memory_bytes':daemon_bytes,
            'reserved_headroom_bytes':reserve,'admitted_agent_slots':slots,
            'requested_agent_slots':requested}


def host_observation(requested):
    info=subprocess.check_output(['docker','info','--format','{{.MemTotal}} {{.NCPU}}'],
                                 text=True,timeout=30).split()
    require(len(info)==2,'Cannot measure Docker host capacity')
    daemon_memory,daemon_cpus=map(int,info)
    mem={}
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            mem['available']=int(line.split()[1])*1024
    require('available' in mem,'Linux MemAvailable is required')
    # If the evaluator itself has a finite cgroup-v2 memory boundary, be
    # conservative. It may not be the same cgroup as the Docker containers.
    avail=mem['available']
    maximum=Path('/sys/fs/cgroup/memory.max')
    current=Path('/sys/fs/cgroup/memory.current')
    if maximum.is_file() and current.is_file():
        raw=maximum.read_text().strip()
        if raw!='max':
            avail=min(avail,max(0,int(raw)-int(current.read_text().strip())))
    capacity=host_admission(max(1,avail),daemon_memory,requested)
    capacity.update({'docker_cpus':daemon_cpus,
                     'evaluator_affinity_cpus':len(os.sched_getaffinity(0))})
    return capacity


def gate(previous,next_budget,remaining,timeout):
    """Use measured end-to-end time; no extrapolation is marked as a pass."""
    require(previous['status']=='pass' and previous['wall_seconds']>0 and
            previous['actual_fes_per_node_range'][0]>0,'Missing measured prior stage')
    projected=SAFETY*previous['wall_seconds']*next_budget/previous['actual_fes_per_node_range'][0]
    if projected>timeout:
        return False,'projected_timeout',projected
    if remaining<timeout+480:
        return False,'study_wall_limit',projected
    return True,None,projected


def rows(receipt):
    return receipt['runs'] if 'runs' in receipt else [receipt]


def consistent(a,b):
    """Parallel comparison: ignore time-dependent audit hashes, not counters."""
    ra,rb=rows(a),rows(b)
    if len(ra)!=len(rb):return False
    for x,y in zip(ra,rb):
        for k in ('case','seed','fes_per_node','communication_events_total',
                  'communicated_population_total'):
            if x[k]!=y[k]:return False
        for k in ('fitness','disagreement','communication_cost_mean','fes_total'):
            if not math.isclose(x['metrics'][k],y['metrics'][k],rel_tol=1e-10,abs_tol=1e-10):
                return False
    return True


class Observer:
    """Allowlist only. CPU time/RSS of the shared evaluator are not per-pair."""
    def __init__(self):
        self.lock=threading.Lock()
        self.observations=[]
    def __call__(self,root,receipt):
        expected=rows(receipt)
        observed=[]
        for row in expected:
            p=read_json(root/('{}_{:d}.profile.json'.format(row['case'],row['seed'])))
            require(p['status']=='pass' and p['channel']=='unix' and p['transport']=='binary'
                    and p['backend']=='docker' and p['case']==row['case'] and p['seed']==row['seed'],
                    'Profile provenance mismatch')
            require(p['fes_total']==row['metrics']['fes_total'] and p['wall_seconds']>0,
                    'Profile accounting mismatch')
            observed.append({k:p[k] for k in ('wall_seconds','fes_total','request_bytes','response_bytes',
                            'oracle_compute_seconds','max_queued_payload_bytes','min_host_mem_available_kib')})
        with self.lock:self.observations.extend(observed)


def measure(settings,base_plan,case,seeds,nodes,budget,cap,timeout,payload,store,workers,slots,algorithm_id):
    observer=Observer()
    plan={**base_plan,'cases':[case],'seeds':list(seeds),'max_fes_per_node':budget,
          'max_fes_overrun_per_node':cap,'termination':'budget','timeout_seconds':timeout}
    policy=make_policy(plan,{case:nodes})
    def factory():
        evaluator=Evaluation(settings)
        evaluator.plan=plan
        evaluator.policy=policy
        evaluator._profile_observer=observer
        return evaluator
    start=time.monotonic()
    scheduler=ScheduledEvaluation(factory(),factory,store,workers,slots)
    try:
        envelope=scheduler.evaluate(payload)
        scheduler.verify_cached(envelope,digest(payload))
    finally:
        scheduler.close()
    wall=time.monotonic()-start
    receipt=envelope['receipt']
    require(receipt['algorithm_id']==algorithm_id,'Unexpected baseline identity')
    rr=rows(receipt);prof=observer.observations
    require(len(prof)==len(rr)==len(seeds),'Performance study cannot reuse cached observations')
    actual=[v for row in rr for v in row['fes_per_node']]
    total=sum(actual)
    require(budget<=min(actual)<=max(actual)<=budget+cap and
            total==sum(p['fes_total'] for p in prof),'Invalid soft budget accounting')
    memories=[p['min_host_mem_available_kib'] for p in prof
              if p['min_host_mem_available_kib'] is not None]
    out={'status':'pass','budget_per_node':budget,'overrun_cap_per_node':cap,
         'actual_fes_per_node_range':[min(actual),max(actual)],'pair_count':len(rr),
         'wall_seconds':wall,'actual_fes_total':total,
         'aggregate_fes_per_second':total/wall,
         'pair_wall_seconds_sum':math.fsum(p['wall_seconds'] for p in prof),
         'wire_bytes':sum(p['request_bytes']+p['response_bytes'] for p in prof),
         'oracle_compute_seconds_sum':math.fsum(p['oracle_compute_seconds'] for p in prof),
         'peak_pair_queued_payload_bytes':max(p['max_queued_payload_bytes'] for p in prof),
         'min_host_mem_available_kib':min(memories) if memories else None,
         'workers':workers,'agent_slots':slots,'per_pair_timeout_seconds':timeout}
    return out,receipt


def write_report(path,report):
    require(not path.exists() and not path.is_symlink(),'Use a fresh study report')
    require(path.parent.is_dir() and path.parent.stat().st_uid==os.getuid() and
            path.parent.stat().st_mode&0o077==0,'Study report parent must be owner-only')
    atomic_new(path,canonical(report)+b'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset-mode',choices=('legacy2025','hidden-private'),required=True)
    p.add_argument('--work',type=Path,default=ROOT/'work')
    p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--private-provider-dir',type=Path)
    p.add_argument('--private-data-dir',type=Path)
    p.add_argument('--key',type=Path,required=True)
    p.add_argument('--algorithm',choices=tuple(BASELINES),required=True)
    p.add_argument('--nodes',type=int,choices=(20,40,81),required=True)
    p.add_argument('--max-budget',type=int,choices=LADDER,default=3000000)
    p.add_argument('--overrun-cap',type=int,default=3000)
    p.add_argument('--agent-slots',type=int,default=162)
    p.add_argument('--wall-budget-seconds',type=int,default=7200)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    os.umask(0o077)
    require(1500<=a.overrun_cap<=10000,'Use a bounded complete-round allowance')
    require(900<=a.wall_budget_seconds<=14400,'Invalid study wall budget')
    require(not a.output.exists() and not a.output.is_symlink(),'Use a fresh report')
    require(a.output.parent.is_dir() and a.output.parent.stat().st_mode&0o077==0
            and a.output.parent.stat().st_uid==os.getuid(),'Use private report storage')
    output=a.output.resolve()
    require(output!=ROOT and ROOT not in output.parents,'Report must be outside the evaluator')
    if a.dataset_mode=='hidden-private':
        require(a.private_provider_dir is not None and a.private_data_dir is not None,
                'Private development provider and data are required')
        require(all(output!=x.resolve() and x.resolve() not in output.parents
                    for x in (a.private_provider_dir,a.private_data_dir)),'Report overlaps private inputs')
    evaluator=Evaluation(a)
    if a.dataset_mode=='hidden-private':
        require(evaluator.plan['dataset']['version']=='development-calibration-v1',
                'Never run the exportable scale study on official hidden data')
    cases=[c for c in evaluator.plan['cases']
           if evaluator.dataset.case_info(c)['nodes']==a.nodes]
    require(bool(cases) and len(evaluator.plan['seeds'])>=2,'Plan needs a matching case and two seeds')
    case=cases[0];seeds=evaluator.plan['seeds'][:2]
    ident,source=BASELINES[a.algorithm]
    payload=make_inner_submission(ROOT/source)
    observed=host_observation(a.agent_slots)
    slots=observed['admitted_agent_slots']
    report={'schema':'cdo.scale-study.v1','scope':'development-only',
            'dataset_kind':'hidden-development' if a.dataset_mode=='hidden-private' else 'public',
            'algorithm':a.algorithm,'nodes':a.nodes,'host_admission':observed,
            'requested_max_budget':a.max_budget,'formal_budget_tested':False,
            'official_ranking_defined':False,'stages':[],'parallel_probe':None}
    begin=time.monotonic()
    remaining=lambda:a.wall_budget_seconds-(time.monotonic()-begin)
    with tempfile.TemporaryDirectory(prefix='scale-',dir=output.parent) as tmp:
        root=Path(tmp)
        previous=None
        blocked=None
        for budget in LADDER:
            if budget>a.max_budget:break
            timeout=DEADLINES[budget]
            projected=None
            reason=blocked
            if reason is None:
                if slots<max(8,a.nodes):
                    reason='host_capacity'
                elif remaining()<timeout+480:
                    reason='study_wall_limit'
                elif previous is not None:
                    eligible,reason,projected=gate(previous,budget,remaining(),timeout)
            if reason is not None:
                blocked=reason
                report['stages'].append({'status':'not_run','budget_per_node':budget,'reason':reason,
                                         'conservative_projected_seconds':projected})
                print('SCALE_STAGE_NOT_RUN budget={} reason={}'.format(budget,reason),flush=True)
                continue
            result,_=measure(a,evaluator.plan,case,seeds[:1],a.nodes,budget,a.overrun_cap,timeout,
                             payload,root/str(budget),1,slots,ident)
            result['conservative_projected_seconds']=projected
            report['stages'].append(result)
            previous=result
            report['formal_budget_tested']=budget==3000000
            print('SCALE_STAGE_PASS budget={}'.format(budget),flush=True)
        # Same two seeds, independent fresh stores; no cache speedup.
        # Skip the probe if two complete cases cannot be admitted.
        probe_timeout=300 if a.dataset_mode=='hidden-private' else 90
        # Recheck current host memory before an explicitly parallel workload.
        probe_slots=host_observation(a.agent_slots)['admitted_agent_slots']
        if probe_slots<2*max(8,a.nodes):
            report['parallel_probe']={'status':'not_run','reason':'host_capacity'}
        elif remaining()<4*(probe_timeout+480):
            report['parallel_probe']={'status':'not_run','reason':'study_wall_limit'}
        else:
            common=(a,evaluator.plan,case,seeds,a.nodes,10000,a.overrun_cap,probe_timeout,payload)
            serial,sr=measure(*common,root/'serial-probe',1,probe_slots,ident)
            parallel,pr=measure(*common,root/'parallel-probe',2,probe_slots,ident)
            match=consistent(sr,pr)
            report['parallel_probe']={'status':'pass' if match else 'review_required',
                'serial':serial,'parallel':parallel,'matched_metrics_and_counts':match,
                'measured_speedup':serial['wall_seconds']/parallel['wall_seconds']}
            print('SCALE_PARALLEL_PROBE '+('PASS' if match else 'REVIEW_REQUIRED'),flush=True)
        report['status']='measured' if previous is not None else 'blocked'
    write_report(output,report)
    print('SCALE_STUDY_REPORT_READY status='+report['status'],flush=True)

if __name__=='__main__':main()
