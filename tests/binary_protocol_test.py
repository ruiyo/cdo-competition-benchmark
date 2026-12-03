#!/usr/bin/env python3
"""Codec, malformed frames and common session checks; no private data needed."""
from __future__ import annotations
import asyncio
import json
import struct
import sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'sdk/python')]
import cdo_wire as w
from agent_protocol import Session
from rpc_protocol_test import FakeOracle
from rpc_competition import read_request,encode_response

def reject(fn):
    try: fn()
    except (ValueError,TypeError,OverflowError): return
    raise AssertionError('Invalid frame accepted')

def raw(meta,data=b''):
    m=meta if isinstance(meta,bytes) else json.dumps(meta).encode()
    return w.HEADER.pack(w.MAGIC,len(m),len(data))+m+data

def unpack(frame):
    h=frame[:12];m,p=w.lengths(h)
    return w.unpack(h,frame[12:12+m],frame[12+m:])

def check_codec():
    x=np.array([[0.,-0.,1e-300],[np.pi,-2.7,1e300]],dtype='<f8')
    r=w.pack({'id':2,'op':'evaluate'},'points',x)
    meta,field,a=unpack(r)
    assert field=='points' and a.tobytes()==x.tobytes()
    assert w.request(meta,field,a,3)['points'].tobytes()==x.tobytes()
    reject(lambda:w.lengths(b'CDO2'+struct.pack('<II',1,0)))
    reject(lambda:w.lengths(w.HEADER.pack(w.MAGIC,1,w.MAX_FRAME)))
    reject(lambda:w.lengths(w.HEADER.pack(w.MAGIC,w.MAX_META+1,0)))
    reject(lambda:unpack(raw(b'{"id":1,"id":2}')))
    reject(lambda:unpack(raw({'id':1},b'abc')))
    reject(lambda:unpack(raw({'id':1,'_f64':{'field':'points','shape':[1,2]}},b'\0'*8)))
    reject(lambda:unpack(raw({'_f64':{'field':'points','shape':[True,2]}},b'\0'*16)))
    reject(lambda:unpack(raw({'_f64':{'field':'points','shape':[1,2]}},struct.pack('<dd',float('nan'),0))))
    reject(lambda:w.request({'op':'evaluate','points':[]},'points',x,3))
    reject(lambda:w.request({'op':'evaluate'},'vectors',x,3))
    reject(lambda:w.request({'op':'evaluate'},'points',x,2))
    reject(lambda:w.request({'op':'finish'},'x',x,3))
    reject(lambda:w.request({'op':'evaluate','points':[[0,1]]},None,None,2))
    result={'id':2,'ok':True,'result':{'values':[3.14,-2.0],'fes':2}}
    assert w.restore_response(*unpack(w.pack(*w.response_parts(result))))==result
    msg={'id':2,'ok':True,'result':{'closed':False,'message':{'sender':1,'kind':'vectors','tag':0,'vectors':[[0.,1.]]}}}
    assert w.restore_response(*unpack(w.pack(*w.response_parts(msg))))==msg

async def check_session():
    s=Session(FakeOracle(),2026,3,'natural')
    async def call(i,op,**kw):
        field={'evaluate':'points','send_vectors':'vectors','finish':'x'}.get(op)
        payload=kw.pop(field) if field else None
        frame=w.pack({'id':1,'op':op,**kw},field,payload)
        stream=asyncio.StreamReader()
        stream.feed_data(frame);stream.feed_eof()
        request,size=await read_request(stream,s,'binary')
        result=await s.request(i,request,size)
        return w.restore_response(*unpack(encode_response({'id':1,'ok':True,'result':result},s,'binary')))['result']
    await call(0,'hello');await call(1,'hello')
    r=await call(0,'evaluate',points=[[1,2],[3,4],[0,0],[1,1]])
    assert r['values']==[3,7,0,2] and r['fes']==4 and r['budget_reached']
    r=await call(0,'send_vectors',peer=1,tag=42,vectors=[[1,2],[3,4]])
    assert r['sent_events']==1 and r['sent_individuals']==2
    r=await call(1,'receive',peer=0,tag=42,block=True)
    assert r['message']['vectors']==[[1,2],[3,4]]
    for args in [('evaluate',{'points':[[11,0]]}),('send_vectors',{'peer':2,'tag':0,'vectors':[[0,0]]})]:
        try: await call(0,args[0],**args[1])
        except ValueError: pass
        else: raise AssertionError('Invalid operation accepted')
    assert s.fes[0]==4 and s.events[0]==1
    await call(0,'finish',x=[0,0])
    assert (await call(1,'receive',peer=0,tag=0,block=True))=={'message':None,'closed':True}
    stream=asyncio.StreamReader();stream.feed_data(b'CDO');stream.feed_eof()
    try: await read_request(stream,s,'binary')
    except ValueError: pass
    else: raise AssertionError('Truncated header accepted')

if __name__=='__main__':
    check_codec();asyncio.run(check_session());print('BINARY_PROTOCOL_PASS')
