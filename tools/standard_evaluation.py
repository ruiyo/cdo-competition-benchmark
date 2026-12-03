"""Algorithm-independent result validation; the evaluator owns the metric computation."""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path
import numpy as np

def require(cond, msg):
    if not cond:
        raise ValueError(msg)

PREFIX='CDO_RESULT_JSON '

def parse_result(text: str) -> dict:
    lines=[line[len(PREFIX):] for line in text.splitlines() if line.startswith(PREFIX)]
    require(len(lines)==1,f'Expected exactly one result line, got {len(lines)}')
    r=json.loads(lines[0],parse_constant=lambda s: (_ for _ in ()).throw(ValueError('Non-finite JSON '+s)))
    require(r.get('schema')==2 and r.get('status')=='ok','Invalid result schema/status')
    return r

def validate_result(r,case,n,d,seed,budget,termination,reference,solutions: Path):
    for key,v in [('problem',case),('nodes',n),('dimension',d),('seed',seed),('max_fes',budget),('termination',termination)]:
        require(r[key]==v,f'Result mismatch {key}')
    for key in ('fitness','global_mean_local','disagreement','communication_cost_mean','elapsed_seconds'):
        require(isinstance(r[key],(int,float)) and math.isfinite(r[key]),f'Non-finite metric {key}')
    require(r['disagreement']>=0 and r['elapsed_seconds']>=0,'Invalid error/runtime')
    counters=[('fes_per_node','fes_total'),('fes_overrun_per_node','fes_overrun_total'),('cost_per_node','communication_cost_total'),('events_per_node','communication_events_total'),('population_per_node','communicated_population_total'),('control_messages_per_node','control_messages_total')]
    for key,total in counters:
        a=r[key];require(len(a)==n and all(type(v) is int and v>=0 for v in a),f'Invalid {key}');require(sum(a)==r[total],f'{total} mismatch')
    fes=r['fes_per_node'];overrun=[max(0,v-budget) for v in fes]
    require(min(fes)==r['fes_min'] and max(fes)==r['fes_max'],'FE counter mismatch')
    require(r['fes_overrun_per_node']==overrun and r['fes_overrun_max']==max(overrun),'FE overrun mismatch')
    require(r['cost_per_node']==[m+p for m,p in zip(r['events_per_node'],r['population_per_node'])],'Logical communication cost mismatch')
    require(math.isclose(r['communication_cost_mean'],r['communication_cost_total']/n,rel_tol=1e-10),'Mean communication cost mismatch')
    x=np.loadtxt(solutions,delimiter=',',ndmin=2)
    scores=reference.score_solutions(case,x)
    for k,v in scores.items():
        require(math.isclose(v,r[k],rel_tol=1e-8,abs_tol=1e-6),f'Independent scorer mismatch: {k}: {v} != {r[k]}')
    return hashlib.sha256(solutions.read_bytes()).hexdigest()
