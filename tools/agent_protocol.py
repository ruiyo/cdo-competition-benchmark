"""Organizer-owned, transport-neutral JSONL agent protocol, version 1.

The process pipe assigns node identity. No participant-supplied FE, population
count, sender identity, final score, topology, or global oracle is accepted.
"""
from __future__ import annotations
import asyncio
import hashlib
import math
import json
import time
from typing import Protocol
from collections import deque
import numpy as np
from batch_oracle import base_batch

API = 'cdo.agent.jsonl.v1'
MAX_FRAME = 2 * 1024 * 1024
MAX_BATCH = 2048
MAX_QUEUE_MESSAGES = 256
MAX_QUEUE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_QUEUE_BYTES = 32 * 1024 * 1024
MAX_FES_COUNTER = 2**31 - 1

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def seed_for(seed, rank):
    mask = 2**64 - 1
    x = (seed + 0x9e3779b97f4a7c15 * (rank + 1)) & mask
    x = ((x ^ (x >> 30)) * 0xbf58476d1ce4e5b9) & mask
    x = ((x ^ (x >> 27)) * 0x94d049bb133111eb) & mask
    return x ^ (x >> 31)

def number(x):
    require(type(x) in (int, float), 'Expected a finite JSON number')
    try:
        f = float(x)
    except (OverflowError, ValueError):
        raise ValueError('Expected a finite JSON number') from None
    require(math.isfinite(f), 'Expected a finite JSON number')
    return f

def tag_value(x):
    require(type(x) is int and 0 <= x <= 2**31-1, 'Tag must be a nonnegative int32')
    return x

def vector(x, d, bounds=None):
    if isinstance(x,np.ndarray):
        require(x.ndim==1 and x.shape[0]==d,'Invalid vector dimension')
        require(np.isfinite(x).all(),'Expected finite numeric payload')
        if bounds: require(np.all((x>=bounds[0]) & (x<=bounds[1])),'Vector outside search bounds')
        return x
    require(isinstance(x, list) and len(x) == d, 'Invalid vector dimension')
    v = [number(t) for t in x]
    if bounds:
        require(all(bounds[0] <= t <= bounds[1] for t in v), 'Vector outside search bounds')
    return v

def population_array(points,d,bounds=None):
    if isinstance(points,np.ndarray):
        require(points.ndim==2 and points.shape[1]==d and 1<=len(points)<=MAX_BATCH,'Invalid batch shape')
        require(np.isfinite(points).all(),'Expected finite numeric payload')
        if bounds: require(np.all((points>=bounds[0]) & (points<=bounds[1])),'Vector outside search bounds')
        return points
    require(isinstance(points,list) and 1<=len(points)<=MAX_BATCH,'Invalid batch size')
    return np.asarray([vector(x,d,bounds) for x in points],dtype=np.float64)

class LocalOracle(Protocol):
    n: int
    d: int
    bounds: tuple[float,float]
    def neighbor_weights(self, node: int) -> dict[int,float]: ...
    def evaluate(self, node: int, points: list[list[float]]) -> list[float]: ...

class LegacyLocalOracle:
    """Trusted adapter for the unchanged 2025 objective definitions."""
    def __init__(self, dataset, case):
        self.reference = dataset.reference
        self.config, self.A, self.W, self.R, self.shift = self.reference.data(case)
        self.n = self.config['node_num']
        self.d = self.config['dimension']
        self.bounds = (self.config['lower_bound'], self.config['upper_bound'])
        self.kinds = self.config['base_function'] if self.config['heterogeneous'] else [self.config['base_function']]

    def neighbor_weights(self, node):
        return {j:float(self.W[node,j]) for j in range(self.n) if j!=node and self.W[node,j]>0}

    def evaluate(self, node, points):
        # The original function may mutate z before its local conflict term.
        z = (np.asarray(points, dtype=np.float64) - self.shift) @ self.R.T
        base, transformed = base_batch(self.kinds[node % len(self.kinds)],z)
        values = base + self.config['weight'] * (transformed @ self.A[node])
        require(np.isfinite(values).all(), 'Non-finite oracle value')
        return values.tolist()

class Session:
    def __init__(self, oracle, seed, budget, termination, max_fes_overrun=None, consensus_tolerance=None, consensus_stable_window=None, consensus_error_mode='mean'):
        self.oracle = oracle
        self.n, self.d = oracle.n, oracle.d
        self.seed, self.budget, self.termination = seed, budget, termination
        require(termination in ('natural','budget','consensus_or_budget'),'Invalid termination mode')
        require(max_fes_overrun is None or
                (termination in ('budget','consensus_or_budget') and type(max_fes_overrun) is int and
                 0<=max_fes_overrun<=budget and budget+max_fes_overrun<=MAX_FES_COUNTER),
                'Invalid FE overrun cap')
        if termination=='consensus_or_budget':
            require(max_fes_overrun is not None and type(consensus_tolerance) in (int,float)
                    and math.isfinite(consensus_tolerance) and 0<consensus_tolerance<=1e6
                    and type(consensus_stable_window) is int and 1<=consensus_stable_window<=100,
                    'Consensus termination requires a tolerance, stable window and FE cap')
        else:
            require(consensus_tolerance is None and consensus_stable_window is None,
                    'Consensus parameters require consensus_or_budget mode')
        self.fe_cap=None if max_fes_overrun is None else budget+max_fes_overrun
        self.consensus_tolerance=float(consensus_tolerance) if consensus_tolerance is not None else None
        require(consensus_error_mode in ('mean','sum') and (termination=='consensus_or_budget' or consensus_error_mode=='mean'),'Invalid consensus error mode')
        self.consensus_error_mode=consensus_error_mode
        self.consensus_stable_window=consensus_stable_window
        self.consensus_last_round=[0]*self.n
        self.consensus_rounds={}
        self.consensus_stop=False
        self.consensus_stop_round=None
        self.consensus_stop_vectors=[None]*self.n
        self.consensus_last_error=None
        self.consensus_stable_checks=0
        self.consensus_checks=0
        self.termination_reason=None
        self.weights = [oracle.neighbor_weights(i) for i in range(self.n)]
        self.neighbors = [tuple(w) for w in self.weights]
        self.fes = [0]*self.n
        self.events = [0]*self.n
        self.population = [0]*self.n
        self.final = [None]*self.n
        self.hello = [False]*self.n
        self.mail = [deque() for _ in range(self.n)]
        self.bytes = [0]*self.n
        self.changed = [asyncio.Event() for _ in range(self.n)]
        self.audit_events=0
        self.audit_head='0'*64
        self.audit_events_per_node=[0]*self.n
        self.audit_events_per_receiver=[0]*self.n
        self.audit_head_per_node=['0'*64 for _ in range(self.n)]
        self.audit_unique_outbound_peers=[set() for _ in range(self.n)]
        self.audit_unique_inbound_senders=[set() for _ in range(self.n)]
        self.profile={'requests':{},'request_bytes':0,'response_bytes':0,
                      'json_decode_seconds':0.0,'json_encode_seconds':0.0,
                      'binary_decode_seconds':0.0,'binary_encode_seconds':0.0,
                      'oracle_compute_seconds':0.0,'max_queued_payload_bytes':0,
                      'min_host_mem_available_kib':None,
                      'communication_audit':{'schema':'cdo.communication-audit.v1',
                          'events':0,'chain_sha256':'0'*64,
                          'events_per_sender':[0]*self.n,
                          'chain_sha256_per_sender':['0'*64 for _ in range(self.n)],
                          'events_per_receiver':[0]*self.n,
                          'unique_outbound_peers_per_sender':[0]*self.n,
                          'unique_inbound_senders_per_receiver':[0]*self.n,
                          'max_sender_event_share':0.0,
                          'max_receiver_event_share':0.0,
                          'max_sender_peer_coverage':0.0,
                          'max_receiver_source_coverage':0.0,
                          'sender_event_hhi':0.0,
                          'receiver_event_hhi':0.0,
                          'centralization_review_required':False,
                          'centralization_review_reasons':[]}}

    def audit_send(self, sender, receiver, tag, kind, individuals, payload_bytes):
        # Hash-chain metadata only; never persist candidate vectors or scalar values.
        event={'sequence':self.audit_events+1,'sender':sender,'receiver':receiver,
               'tag':tag,'kind':kind,'individuals':individuals,
               'payload_bytes':payload_bytes,'monotonic_ns':time.monotonic_ns()}
        encoded=json.dumps(event,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        self.audit_head=hashlib.sha256(bytes.fromhex(self.audit_head)+encoded).hexdigest()
        self.audit_events+=1
        self.audit_events_per_node[sender]+=1
        self.audit_events_per_receiver[receiver]+=1
        self.audit_unique_outbound_peers[sender].add(receiver)
        self.audit_unique_inbound_senders[receiver].add(sender)
        self.audit_head_per_node[sender]=hashlib.sha256(bytes.fromhex(self.audit_head_per_node[sender])+encoded).hexdigest()
        senders=list(self.audit_events_per_node)
        receivers=list(self.audit_events_per_receiver)
        outbound=[len(peers) for peers in self.audit_unique_outbound_peers]
        inbound=[len(peers) for peers in self.audit_unique_inbound_senders]
        total=self.audit_events
        sender_shares=[value/total for value in senders] if total else [0.0]*self.n
        receiver_shares=[value/total for value in receivers] if total else [0.0]*self.n
        reasons=[]
        if self.n>=4:
            threshold=self.n//2
            for node in range(self.n):
                if inbound[node]>=threshold and receiver_shares[node]>=0.5:
                    reasons.append(f'receiver_hub:{node}')
                if outbound[node]>=threshold and sender_shares[node]>=0.5:
                    reasons.append(f'sender_hub:{node}')
        audit=self.profile['communication_audit']
        audit.update({
            'events':total,
            'chain_sha256':self.audit_head,
            'events_per_sender':senders,
            'chain_sha256_per_sender':list(self.audit_head_per_node),
            'events_per_receiver':receivers,
            'unique_outbound_peers_per_sender':outbound,
            'unique_inbound_senders_per_receiver':inbound,
            'max_sender_event_share':max(sender_shares,default=0.0),
            'max_receiver_event_share':max(receiver_shares,default=0.0),
            'max_sender_peer_coverage':max(outbound,default=0)/max(1,self.n-1),
            'max_receiver_source_coverage':max(inbound,default=0)/max(1,self.n-1),
            'sender_event_hhi':math.fsum(x*x for x in sender_shares),
            'receiver_event_hhi':math.fsum(x*x for x in receiver_shares),
            'centralization_review_required':bool(reasons),
            'centralization_review_reasons':reasons,
        })

    def status(self, i):
        return {'fes':self.fes[i], 'max_fes':self.budget,
                'budget_reached':self.fes[i]>=self.budget,
                'sent_events':self.events[i], 'sent_individuals':self.population[i]}

    def peer(self, i, j):
        require(type(j) is int and j in self.neighbors[i], 'Non-neighbor access rejected')
        return j

    def metadata(self, i):
        return {'api':API, 'node_id':i, 'node_count':self.n,
                'dimension':self.d, 'lower_bound':self.oracle.bounds[0],
                'upper_bound':self.oracle.bounds[1],
                'neighbors':[{'id':j,'weight':self.weights[i][j]} for j in self.neighbors[i]],
                'seed':seed_for(self.seed,i), 'max_fes':self.budget,
                'termination':self.termination,
                **({'consensus_tolerance':self.consensus_tolerance,
                    'consensus_stable_window':self.consensus_stable_window}
                   if self.termination=='consensus_or_budget' else {})}

    def closed(self, i, peer):
        sources = self.neighbors[i] if peer is None else (peer,)
        return all(self.final[j] is not None for j in sources)

    def pop(self, i, peer, tag):
        for k, (message, size) in enumerate(self.mail[i]):
            if (peer is None or message['sender']==peer) and (tag is None or message['tag']==tag):
                del self.mail[i][k]
                self.bytes[i] -= size
                return message
        return None

    async def request(self, i, r, frame_size):
        require(isinstance(r,dict) and type(r.get('id')) is int and 0<=r['id']<2**53, 'Invalid request id')
        op = r.get('op')
        fields = {'hello':set(), 'status':set(), 'evaluate':{'points'},
                  'send_vectors':{'peer','tag','vectors'},
                  'send_scalar':{'peer','tag','value'},
                  'receive':{'peer','tag','block'}, 'consensus_check':{'x','round'},
                  'finish':{'x'}}
        require(isinstance(op,str) and op in fields,'Unknown operation')
        require(set(r)=={'id','op'}|fields[op], 'Unexpected or missing request fields')
        if op=='hello':
            require(not self.hello[i], 'Handshake already completed')
            self.hello[i]=True
            return self.metadata(i)
        require(self.hello[i] and self.final[i] is None, 'Agent is not active')
        require(not self.consensus_stop or op in ('status','finish','consensus_check'),
                'Optimization has stopped at consensus')
        if op=='status':
            return self.status(i)
        if op=='consensus_check':
            require(self.termination=='consensus_or_budget',
                    'Consensus checks are not enabled for this run')
            candidate=np.asarray(vector(r['x'],self.d,self.oracle.bounds),dtype=np.float64)
            round_id=r['round']
            require(type(round_id) is int and 1<=round_id<2**31,
                    'Invalid consensus round')
            if self.consensus_stop:
                return {'stop':True}
            if any(x is not None for x in self.final):
                return {'stop':False}
            require(round_id==self.consensus_last_round[i]+1,
                    'Consensus rounds must be sequential per Agent')
            self.consensus_last_round[i]=round_id
            state=self.consensus_rounds.setdefault(round_id,{
                'reports':{},'event':asyncio.Event(),'result':None,'responses':0})
            require(i not in state['reports'],'Duplicate consensus report')
            state['reports'][i]=candidate
            if len(state['reports'])==self.n:
                matrix=np.stack([state['reports'][j] for j in range(self.n)],axis=0)
                center=np.mean(matrix,axis=0)
                error=float(np.mean(np.linalg.norm(matrix-center,axis=1)))
                self.consensus_last_error=error
                self.consensus_checks+=1
                # Preserve the signed mean error metric. Formal v2025 rules
                # use the strict node-sum gate, not the legacy mean gate.
                meets=(self.n*error<self.consensus_tolerance if self.consensus_error_mode=='sum'
                       else error<=self.consensus_tolerance)
                self.consensus_stable_checks=(self.consensus_stable_checks+1 if meets else 0)
                if self.consensus_stable_checks>=self.consensus_stable_window:
                    self.consensus_stop=True
                    self.consensus_stop_round=round_id
                    self.consensus_stop_vectors=[state['reports'][j].copy() for j in range(self.n)]
                state['result']=self.consensus_stop
                state['event'].set()
            elif any(x is not None for x in self.final):
                state['result']=False
                state['event'].set()
            else:
                # Synchronous round barrier. Only a stop bit leaves the trusted host.
                await state['event'].wait()
            result=bool(state['result'])
            state['responses']+=1
            if state['responses']>=len(state['reports']):
                self.consensus_rounds.pop(round_id,None)
            return {'stop':result}
        if op=='evaluate':
            p=r['points']
            points=population_array(p,self.d,self.oracle.bounds)
            require(self.fes[i]+len(points)<=MAX_FES_COUNTER,'FE counter overflow')
            # Reject the entire oversized request before calling the oracle.
            require(self.fe_cap is None or self.fes[i]+len(points)<=self.fe_cap,
                    'FE overrun cap exceeded')
            start=time.perf_counter()
            values=self.oracle.evaluate(i,points)
            self.profile['oracle_compute_seconds']+=time.perf_counter()-start
            require(isinstance(values,(list,tuple)) and len(values)==len(points),
                    'Local oracle returned an invalid value count')
            # NumPy scalar floats/integers are valid oracle outputs too.
            # The public NumPy oracle returns np.float64 values; rejecting them
            # by exact type breaks the native and isolated protocol paths.
            require(all(isinstance(v,(int,float,np.integer,np.floating)) and
                        not isinstance(v,(bool,np.bool_)) and math.isfinite(float(v))
                        for v in values),
                    'Local oracle returned a non-finite or non-numeric value')
            values=[float(v) for v in values]
            self.fes[i]+=len(values)
            return {'values':values,**self.status(i)}
        if op in ('send_vectors','send_scalar'):
            j=self.peer(i,r['peer']); tag=tag_value(r['tag'])
            if op=='send_vectors':
                data=population_array(r['vectors'],self.d)
                message={'sender':i,'tag':tag,'kind':'vectors','vectors':data}
                count=len(data)
            else:
                message={'sender':i,'tag':tag,'kind':'scalar','value':number(r['value'])}
                count=0
            # No delivery and no charge if the target already submitted its final solution.
            if self.final[j] is not None:
                return {'delivered':False,**self.status(i)}
            # Transport-independent logical mailbox quota, not a score.
            # Both codecs store the same float64 arrays in the broker.
            size=128+8*(count*self.d if op=='send_vectors' else 1)
            require(size<=MAX_FRAME-1024,'Message exceeds response frame limit')
            require(len(self.mail[j])<MAX_QUEUE_MESSAGES and self.bytes[j]+size<=MAX_QUEUE_BYTES
                    and sum(self.bytes)+size<=MAX_TOTAL_QUEUE_BYTES,
                    'Receiver mailbox resource limit exceeded')
            self.mail[j].append((message,size));self.bytes[j]+=size
            self.profile['max_queued_payload_bytes']=max(self.profile['max_queued_payload_bytes'],sum(self.bytes))
            self.events[i]+=1;self.population[i]+=count
            self.audit_send(i,j,tag,'vectors' if op=='send_vectors' else 'scalar',count,size)
            self.changed[j].set()
            return {'delivered':True,**self.status(i)}
        if op=='receive':
            peer=r['peer'];tag=r['tag']
            if peer is not None: self.peer(i,peer)
            if tag is not None: tag_value(tag)
            require(type(r['block']) is bool,'block must be boolean')
            while True:
                self.changed[i].clear()
                message=self.pop(i,peer,tag)
                closed=self.closed(i,peer)
                if message is not None or closed or not r['block']:
                    return {'message':message,'closed':closed}
                await self.changed[i].wait()
        if op=='finish':
            x=vector(r['x'],self.d,self.oracle.bounds)
            require(self.fes[i]>0,'At least one valid local evaluation is required')
            if self.termination=='budget':
                require(self.fes[i]>=self.budget,'Budget-mode node stopped early')
            elif self.termination=='consensus_or_budget':
                if self.consensus_stop:
                    require(self.consensus_stop_vectors[i] is not None and
                            np.array_equal(np.asarray(x,dtype=np.float64),self.consensus_stop_vectors[i]),
                            'Final solution must match the consensus-checked candidate')
                    self.termination_reason='consensus'
                else:
                    require(self.fes[i]>=self.budget,'Node stopped before consensus or FE budget')
                    self.termination_reason='budget'
            self.final[i]=x
            for state in self.consensus_rounds.values():
                if state['result'] is None:
                    state['result']=False
                    state['event'].set()
            # This receiver no longer consumes messages.
            self.mail[i].clear();self.bytes[i]=0
            for j in self.neighbors[i]: self.changed[j].set()
            return self.status(i)
        raise AssertionError('unreachable')
