#!/usr/bin/env python3
from __future__ import annotations
import argparse
import math
from pathlib import Path
import numpy as np
from common import DEFAULT_WORK, FIXED_CASES, SOURCE_BLOBS, git_blob_sha, read_configs, verify_manifest, write_json


def require(cond, msg):
    if not cond: raise ValueError(msg)


class Reference:
    """Independent NumPy oracle for the exact 2025 scoring semantics.

    The upstream base functions can mutate the rotated vector; the local linear
    term is applied to the mutated vector, not the pre-transformation vector.
    """
    def __init__(self, benchmark_dir: Path):
        self.root=benchmark_dir; self.config=read_configs(benchmark_dir); self.cache={}

    def matrix(self, filename, shape):
        if filename not in self.cache:
            m=np.loadtxt(self.root/'data'/filename,ndmin=2,dtype=np.float64)
            require(m.shape==shape and np.isfinite(m).all(),f'{filename}: invalid shape or values')
            self.cache[filename]=m
        return self.cache[filename]

    def data(self, case):
        c=self.config[case]; n,d=c['node_num'],c['dimension']
        A=self.matrix(f'A_{n}n{d}D',(n,d)); W=self.matrix(f'W_{n}n',(n,n))
        R=self.matrix(f'R_{d}D',(d,d)) if c['if_rotate'] else np.eye(d)
        shift=self.matrix(f'xopt_{d}D',(1,d))[0] if c['if_shift'] else np.zeros(d)
        return c,A,W,R,shift

    @staticmethod
    def base(kind,z):
        y=np.array(z,dtype=np.float64,copy=True); d=y.size; idx=np.arange(d,dtype=np.float64)
        if kind in ('elliptic','schwefel','ackley','rastrigin'):
            nz=y!=0; h=np.zeros(d); h[nz]=np.log(np.abs(y[nz])); c1=np.where(y>0,10.0,5.5);c2=np.where(y>0,7.9,3.1)
            y=np.sign(y)*np.exp(h+.049*(np.sin(c1*h)+np.sin(c2*h)))
        if kind in ('schwefel','ackley','rastrigin'):
            pos=y>0; y[pos]=np.power(y[pos],1+.2*idx[pos]/(d-1)*np.sqrt(y[pos]))
        if kind in ('ackley','rastrigin'): y*=np.power(10,.5*idx/(d-1))
        if kind=='elliptic': v=np.sum(np.power(1e6,idx/(d-1))*y*y)
        elif kind=='schwefel': v=np.sum(np.cumsum(y)**2)
        elif kind=='rosenbrock': v=np.sum(100*(y[:-1]**2-y[1:])**2+(y[:-1]-1)**2)
        elif kind=='griewank': v=np.sum(y*y)/4000-np.prod(np.cos(y/np.sqrt(idx+1)))+1
        elif kind=='rastrigin': v=np.sum(y*y-10*np.cos(2*np.pi*y)+10)
        elif kind=='ackley': v=-20*np.exp(-.2*np.sqrt(np.mean(y*y)))-np.exp(np.mean(np.cos(2*np.pi*y)))+20+np.e
        elif kind=='ellipsoid': v=np.sum((idx+1)*y*y)
        else: raise ValueError(f'Unknown function: {kind}')
        return float(v),y

    def values(self,case,x):
        c,A,W,R,shift=self.data(case); x=np.asarray(x,dtype=float)
        require(x.shape==(c['dimension'],) and np.isfinite(x).all() and (x>=c['lower_bound']).all() and (x<=c['upper_bound']).all(),'Invalid point')
        z=R@(x-shift); base=c['base_function']; n=c['node_num']
        kinds=base if c['heterogeneous'] else [base]
        vals=[self.base(kind,z) for kind in kinds]
        local=np.array([vals[i%len(kinds)][0]+c['weight']*np.dot(A[i],vals[i%len(kinds)][1]) for i in range(n)])
        score=float(np.mean(local)) if c['heterogeneous'] else vals[0][0]
        require(np.isfinite(local).all() and math.isfinite(score),f'{case}: non-finite oracle value')
        return score,local

    def score_solutions(self,case,x):
        c=self.config[case]; x=np.asarray(x,dtype=float)
        require(x.shape==(c['node_num'],c['dimension']),f'{case}: wrong final solution shape {x.shape}')
        require(np.isfinite(x).all() and (x>=c['lower_bound']).all() and (x<=c['upper_bound']).all(),'Invalid final solutions')
        center=x.mean(axis=0); score,local=self.values(case,center)
        return {'fitness':score,'global_mean_local':float(local.mean()),'disagreement':float(np.linalg.norm(x-center,axis=1).mean())}


def audit(root: Path) -> dict:
    verify_manifest(root)
    # Verify the organizer's original matrices are byte-for-byte unchanged.
    for path,sha in SOURCE_BLOBS.items():
        if path.startswith('Benchmarks/data/'):
            require(git_blob_sha(root/path.removeprefix('Benchmarks/'))==sha,f'Original data changed: {path}')
    ref=Reference(root)
    require(set(ref.config)==set(FIXED_CASES),'Expected exactly the 28 available cases')
    require(ref.config['F11']['base_function']=='schwefel','F11 not repaired')
    graphs={}; max_orth=0; max_rel=0; points=0; samples={}
    for case in FIXED_CASES:
        c,A,W,R,shift=ref.data(case); n,d=c['node_num'],c['dimension']
        require(np.all(W>=0),f'{case}: negative W')
        require(np.allclose(W.sum(axis=1),1,rtol=0,atol=1e-8),f'{case}: W row sums')
        require(np.array_equal(W>0,W.T>0),f'{case}: one-way edge not supported')
        seen={0}; q=[0]
        for i in q:
            for j in np.flatnonzero(W[i]>0):
                if int(j) not in seen: seen.add(int(j)); q.append(int(j))
        require(len(seen)==n,f'{case}: disconnected graph')
        require(np.max(np.abs(A.sum(axis=0)))<1e-8,f'{case}: A columns do not cancel')
        deg=(W>0).sum(axis=1)-(np.diag(W)>0)
        graphs[str(n)]={'nodes':n,'degree_min':int(deg.min()),'degree_max':int(deg.max()),'column_sum_min':float(W.sum(axis=0).min()),'column_sum_max':float(W.sum(axis=0).max()),'row_stochastic':True,'reciprocal':True,'connected':True,'doubly_stochastic':bool(np.allclose(W.sum(axis=0),1,rtol=0,atol=1e-8))}
        max_orth=max(max_orth,float(np.max(np.abs(R@R.T-np.eye(d)))))
        for x in (shift,np.zeros(d),80*np.sin(np.arange(d)*1.23+.3),np.full(d,c['upper_bound']),np.full(d,c['lower_bound'])):
            v,locals_=ref.values(case,x); err=abs(v-float(locals_.mean()))/max(1,abs(v)); max_rel=max(max_rel,err);points+=1
            require(err<1e-8,f'{case}: mismatch between global and mean-local')
        if case in ('F1','F9','F11','F17','F25'):
            samples[case]=ref.values(case,np.zeros(d))[0]
    require(max_orth<1e-6,'Rotation matrix not orthogonal')
    require(abs(samples['F11']-13685.294653977413)<1e-3,'F11 independent oracle mismatch')
    require(abs(samples['F1']-45424358.467089705)<.1,'F1 independent oracle mismatch')
    return {'status':'pass','case_count':len(ref.config),'point_checks':points,'rotation_max_error':max_orth,'global_mean_relative_max_error':max_rel,'graphs':graphs,'zero_point_fitness':samples,'scoring':'upstream mean of local objectives, not sum','data_unchanged':True}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--work',type=Path,default=DEFAULT_WORK);a=p.parse_args();out=a.work/'reports/audit.json';r=audit(a.work/'patched/Benchmarks');write_json(out,r);print(f'PASS: {r["point_checks"]} original-data numerical checks; {out}')
