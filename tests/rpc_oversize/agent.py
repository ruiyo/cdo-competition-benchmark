import sys
from cdo_agent import Agent
a=Agent()
x=[0.0]*a.dimension
a.evaluate(x)
if a.node_id==0:
    sys.stdout.write(' '*((2*1024*1024)+4096)+'\n')
    sys.stdout.flush()
a.finish(x)
