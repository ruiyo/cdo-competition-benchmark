from cdo_agent import Agent
a=Agent()
x=[0.0]*a.dimension
a.evaluate(x)
if a.node_id==0:
    peer=next(j for j in range(a.node_count) if j!=a.node_id and j not in a.neighbors)
    a.send_vectors(peer,[x])
a.finish(x)
