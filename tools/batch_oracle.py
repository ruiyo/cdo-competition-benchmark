"""Vectorized legacy objective kernel for the trusted evaluator only.

Same definitions, including the mutated coordinate vector used in the local
linear conflict term, as audit.Reference.base. Keep that independent row
oracle unchanged for cross-checking. All calculations use float64.
"""
from __future__ import annotations
import numpy as np
from functools import lru_cache

@lru_cache(maxsize=16)
def coefficients(d):
    idx=np.arange(d,dtype=np.float64)
    den=d-1
    arrays=(idx,np.power(1e6,idx/den),np.sqrt(idx+1),
            np.power(10,.5*idx/den),.2*idx[None,:]/den)
    for a in arrays:a.flags.writeable=False
    return arrays

def base_batch(kind,z):
    y=np.array(z,dtype=np.float64,copy=True)
    d=y.shape[1]
    idx,elliptic_weights,griewank_scale,axis_scale,asymmetry=coefficients(d)
    if kind in ('elliptic','schwefel','ackley','rastrigin'):
        nz=y!=0
        h=np.zeros_like(y)
        h[nz]=np.log(np.abs(y[nz]))
        c1=np.where(y>0,10.0,5.5)
        c2=np.where(y>0,7.9,3.1)
        y=np.sign(y)*np.exp(h+.049*(np.sin(c1*h)+np.sin(c2*h)))
    if kind in ('schwefel','ackley','rastrigin'):
        pos=y>0
        exponent=1+asymmetry*np.sqrt(np.maximum(y,0))
        y[pos]=np.power(y[pos],exponent[pos])
    if kind in ('ackley','rastrigin'):
        y*=axis_scale
    if kind=='elliptic':
        v=np.sum(elliptic_weights*y*y,axis=1)
    elif kind=='schwefel':
        v=np.sum(np.cumsum(y,axis=1)**2,axis=1)
    elif kind=='rosenbrock':
        v=np.sum(100*(y[:,:-1]**2-y[:,1:])**2+(y[:,:-1]-1)**2,axis=1)
    elif kind=='griewank':
        v=np.sum(y*y,axis=1)/4000-np.prod(np.cos(y/griewank_scale),axis=1)+1
    elif kind=='rastrigin':
        v=np.sum(y*y-10*np.cos(2*np.pi*y)+10,axis=1)
    elif kind=='ackley':
        v=-20*np.exp(-.2*np.sqrt(np.mean(y*y,axis=1)))-np.exp(np.mean(np.cos(2*np.pi*y),axis=1))+20+np.e
    elif kind=='ellipsoid':
        v=np.sum((idx+1)*y*y,axis=1)
    else:
        raise ValueError('Unknown base function: '+kind)
    return v,y
