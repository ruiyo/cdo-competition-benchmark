import time
from cdo_agent import Agent
a=Agent()
x=[0.0]*a.dimension
a.evaluate(x)
if a.node_id==0:
    while True: time.sleep(1)
a.finish(x)
