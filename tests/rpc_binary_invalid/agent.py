import struct
import sys
from cdo_agent import Agent
a=Agent()
x=[0.0]*a.dimension
a.evaluate(x)
if a.node_id==0:
    sys.stdout.buffer.write(struct.pack('<4sII',b'CDO1',1,0xffffffff))
    sys.stdout.buffer.flush()
else:
    a.finish(x)
