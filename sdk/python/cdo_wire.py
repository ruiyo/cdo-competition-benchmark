"""CDO binary transport v1: bounded JSON control metadata + little-endian float64.

The same participant API is used for JSONL and binary transports. Only one
numeric array is allowed per frame. No pickle, compression or executable data.
"""
from __future__ import annotations
import json
import struct
import numpy as np

MAGIC=b'CDO1'
HEADER=struct.Struct('<4sII')
MAX_FRAME=2*1024*1024
MAX_META=65536
MAX_BATCH=2048

def check(ok,msg):
    if not ok: raise ValueError(msg)

def unique(pairs):
    d={}
    for k,v in pairs:
        check(k not in d,'Duplicate JSON key')
        d[k]=v
    return d

def constant(s):
    raise ValueError('Invalid JSON constant: '+s)

def lengths(header):
    check(len(header)==HEADER.size,'Incomplete binary header')
    magic,m,p=HEADER.unpack(header)
    check(magic==MAGIC,'Invalid binary magic')
    check(0<m<=MAX_META and HEADER.size+m+p<=MAX_FRAME,'Binary frame length exceeds limit')
    return m,p

def shape_size(shape):
    check(isinstance(shape,list) and len(shape) in (1,2),'Invalid binary shape')
    check(all(type(v) is int and 0<v<=MAX_FRAME//8 for v in shape),'Invalid binary shape')
    count=1
    for v in shape: count*=v
    check(count<=MAX_FRAME//8,'Binary shape exceeds limit')
    if len(shape)==2: check(shape[0]<=MAX_BATCH,'Binary batch exceeds limit')
    return count

def pack(meta,field=None,values=None):
    meta=dict(meta)
    check('_f64' not in meta,'Reserved binary metadata field')
    payload=b''
    if field is not None:
        a=np.asarray(values,dtype='<f8',order='C')
        shape=list(a.shape)
        shape_size(shape)
        check(np.isfinite(a).all(),'Non-finite binary numeric payload')
        meta['_f64']={'field':field,'shape':shape}
        payload=a.tobytes(order='C')
    raw=json.dumps(meta,allow_nan=False,separators=(',',':')).encode('utf-8')
    header=HEADER.pack(MAGIC,len(raw),len(payload))
    lengths(header)
    return header+raw+payload

def unpack(header,raw,payload):
    m,p=lengths(header)
    check(len(raw)==m and len(payload)==p,'Incomplete binary frame')
    meta=json.loads(raw,object_pairs_hook=unique,parse_constant=constant)
    check(isinstance(meta,dict),'Binary metadata must be an object')
    if '_f64' not in meta:
        check(p==0,'Unexpected binary payload')
        return meta,None,None
    spec=meta.pop('_f64')
    check(isinstance(spec,dict) and set(spec)=={'field','shape'},'Invalid binary array descriptor')
    field=spec['field'];shape=spec['shape']
    check(isinstance(field,str),'Invalid binary array field')
    count=shape_size(shape)
    check(p==count*8,'Binary payload length/shape mismatch')
    a=np.frombuffer(payload,dtype='<f8').reshape(shape)
    check(np.isfinite(a).all(),'Non-finite binary numeric payload')
    return meta,field,a

def request(meta,field,a,dimension):
    op=meta.get('op')
    expected={'evaluate':'points','send_vectors':'vectors','finish':'x','consensus_check':'x'}.get(op) if isinstance(op,str) else None
    check(field==expected,'Unexpected or missing binary array field')
    if field is not None:
        check(field not in meta,'Duplicate binary array field')
        check(a.ndim==(1 if field in ('x','consensus_check') else 2) and a.shape[-1]==dimension,'Invalid binary vector dimension')
        meta[field]=a
    return meta

def response_parts(response):
    """Separate only numeric result arrays; other metadata remains JSON."""
    meta=dict(response)
    if not meta.get('ok'): return meta,None,None
    result=dict(meta['result']);meta['result']=result
    if 'values' in result:
        return meta,'values',result.pop('values')
    message=result.get('message')
    if isinstance(message,dict) and message.get('kind')=='vectors':
        result['message']=dict(message)
        return meta,'message.vectors',result['message'].pop('vectors')
    return meta,None,None

def restore_response(meta,field,a):
    if field is None: return meta
    check(meta.get('ok') is True and isinstance(meta.get('result'),dict),'Invalid binary response')
    result=meta['result']
    if field=='values':
        check(a.ndim==1 and 'values' not in result,'Invalid values response')
        result['values']=a.tolist()
    elif field=='message.vectors':
        message=result.get('message')
        check(a.ndim==2 and isinstance(message,dict) and message.get('kind')=='vectors' and 'vectors' not in message,'Invalid vector response')
        message['vectors']=a.tolist()
    else: raise ValueError('Unexpected binary response array')
    return meta

def read_exact(stream,n,allow_eof=False):
    data=bytearray()
    while len(data)<n:
        part=stream.read(n-len(data))
        if not part:
            if not data and allow_eof: return None
            raise ValueError('Incomplete binary frame')
        data.extend(part)
    return bytes(data)
