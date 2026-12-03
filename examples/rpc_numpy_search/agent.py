"""NumPy and cross-language conformance fixture; not a competitive baseline."""
import numpy as np
from cdo_agent import Agent
a=Agent()
x=np.full(a.dimension,a.node_id%7-3,dtype=np.float32)
y=x+1
tag=0
while not a.budget_reached:
    f=a.evaluate_batch(np.stack([x,y,x,y,x]))
    assert len(f)==5 and f[0]==f[2]==f[4] and f[1]==f[3]
    for peer in a.neighbors:
        assert a.send_vectors(peer,np.stack([x,y]),tag=tag)
        assert a.send_scalar(peer,np.int64(a.node_id),tag=tag+1)
    for peer in a.neighbors:
        m=a.receive(peer=peer,tag=tag)['message']
        assert m['sender']==peer and m['kind']=='vectors'
        assert np.array_equal(m['vectors'],np.stack([np.full(a.dimension,peer%7-3),np.full(a.dimension,peer%7-2)]))
        s=a.receive(peer=peer,tag=tag+1)['message']
        assert s['kind']=='scalar' and s['value']==peer
    tag+=2
a.finish(x)
