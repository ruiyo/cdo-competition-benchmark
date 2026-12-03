"""Participant SDK for cdo.agent.jsonl.v1 (Python 3, standard library only)."""
from __future__ import annotations
import json
import sys

class ProtocolError(RuntimeError):
    pass

class Agent:
    def __init__(self):
        self._id=0
        info=self._call('hello')
        if info.get('api')!='cdo.agent.jsonl.v1':
            raise ProtocolError('Unsupported agent API')
        self.node_id=info['node_id']
        self.node_count=info['node_count']
        self.dimension=info['dimension']
        self.lower_bound=info['lower_bound']
        self.upper_bound=info['upper_bound']
        self.neighbors=tuple(n['id'] for n in info['neighbors'])
        self.weights={n['id']:n['weight'] for n in info['neighbors']}
        self.seed=info['seed']
        self.max_fes=info['max_fes']
        self.termination=info['termination']
        self.fes=0
        self.sent_events=0
        self.sent_individuals=0

    def _call(self,op,**kwargs):
        self._id+=1
        request={'id':self._id,'op':op,**kwargs}
        sys.stdout.write(json.dumps(request,separators=(',',':'),allow_nan=False)+'\n')
        sys.stdout.flush()
        line=sys.stdin.readline()
        if not line:
            raise ProtocolError('Evaluator closed the connection')
        response=json.loads(line)
        if response.get('id')!=self._id:
            raise ProtocolError('Mismatched response id')
        if not response.get('ok'):
            raise ProtocolError(response.get('error','Unknown error'))
        result=response['result']
        for k in ('fes','sent_events','sent_individuals'):
            if k in result: setattr(self,k,result[k])
        return result

    @property
    def budget_reached(self):
        return self.fes>=self.max_fes

    def evaluate(self,x):
        return self.evaluate_batch([x])[0]

    def evaluate_batch(self,points):
        return self._call('evaluate',points=[[float(v) for v in x] for x in points])['values']

    def status(self):
        return self._call('status')

    def send_vectors(self,peer,vectors,tag=0):
        """One send event plus len(vectors) logical individuals."""
        return self._call('send_vectors',peer=peer,tag=tag,vectors=[[float(x) for x in v] for v in vectors])['delivered']

    def send_scalar(self,peer,value,tag=0):
        """One scalar-only send event, no individuals."""
        return self._call('send_scalar',peer=peer,tag=tag,value=float(value))['delivered']

    def receive(self,peer=None,tag=None,block=True):
        """Return {'message': dict or None, 'closed': bool}."""
        return self._call('receive',peer=peer,tag=tag,block=block)

    def poll(self,peer=None,tag=None):
        return self.receive(peer=peer,tag=tag,block=False)

    def finish(self,x):
        """Submit the node's final decision. Return from your program afterwards."""
        return self._call('finish',x=[float(v) for v in x])

def log(*args,**kwargs):
    print(*args,file=sys.stderr,**kwargs)
