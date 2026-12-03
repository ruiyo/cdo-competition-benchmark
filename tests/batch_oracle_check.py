#!/usr/bin/env python3
"""Compare batched evaluations with the unchanged row-wise NumPy oracle."""
from __future__ import annotations
import argparse
import sys
import time
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from standard_dataset import Legacy2025Dataset
from common import FIXED_CASES, write_json
from reference_batch_oracle_v061 import base_batch as previous_batch

def row_values(o,node,points):
    z=(np.asarray(points,dtype=np.float64)-o.shift)@o.R.T
    result=[]
    for row in z:
        value,y=o.reference.base(o.kinds[node%len(o.kinds)],row)
        result.append(float(value+o.config['weight']*np.dot(o.A[node],y)))
    return np.asarray(result)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dataset',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    ds=Legacy2025Dataset(a.dataset)
    rng=np.random.RandomState(2026)
    count=0;max_abs=0.;max_scaled=0.;cases=[]
    for case in FIXED_CASES:
        o=ds.create_local_oracle(case)
        lo,hi=o.bounds
        pts=np.vstack([np.zeros(o.d),o.shift,np.full(o.d,lo),np.full(o.d,hi),
                       np.clip(o.shift+1e-7*rng.randn(o.d),lo,hi),
                       rng.uniform(lo,hi,size=(123,o.d))])
        nodes=sorted({0,1,o.n//2,o.n-1})
        for node in nodes:
            want=row_values(o,node,pts)
            z=(np.asarray(pts,dtype=np.float64)-o.shift)@o.R.T
            v,y=previous_batch(o.kinds[node%len(o.kinds)],z)
            previous=v+o.config['weight']*(y@o.A[node])
            got=np.asarray(o.evaluate(node,pts.tolist()))
            np.testing.assert_array_equal(got,previous)
            np.testing.assert_allclose(got,want,rtol=1e-8,atol=1e-7)
            max_abs=max(max_abs,float(np.max(np.abs(want-got))))
            max_scaled=max(max_scaled,float(np.max(np.abs(want-got)/np.maximum(1,np.abs(want)))))
            count+=len(pts)
        cases.append(case)
    timings=[]
    for case in ('F1','F11','F25'):
        o=ds.create_local_oracle(case)
        points=rng.uniform(*o.bounds,size=(300,o.d)).tolist()
        repeats=20
        # Compare equal work with identical list inputs; exclude dataset load.
        o.evaluate(0,points);row_values(o,0,points)
        t=time.perf_counter()
        for _ in range(repeats): row_values(o,0,points)
        row=time.perf_counter()-t
        t=time.perf_counter()
        for _ in range(repeats): o.evaluate(0,points)
        batch=time.perf_counter()-t
        timings.append({'case':case,'points_per_batch':300,'repeats':repeats,
                        'row_seconds':row,'batch_seconds':batch,'kernel_speedup':row/max(batch,1e-12)})
    report={'status':'pass','cases':len(cases),'evaluations_compared':count,
            'max_absolute_difference':max_abs,'max_scaled_difference':max_scaled,
            'previous_batch_exact':True,
            'timing_scope':'oracle kernel only, excludes JSONL, agent and container startup',
            'kernel_timings':timings}
    write_json(a.output,report)
    print('BATCH_ORACLE_PASS',report)
if __name__=='__main__':main()
