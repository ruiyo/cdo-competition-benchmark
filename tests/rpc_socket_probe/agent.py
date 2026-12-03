"""Check that each isolated node gets just its own single-use endpoint."""
import os
import socket
from pathlib import Path
from cdo_agent import Agent
a=Agent()
endpoint=Path('/run/cdo/agent.sock')
assert endpoint.is_socket()
assert sorted(p.name for p in endpoint.parent.iterdir())==['agent.sock']
assert not Path('/var/run/docker.sock').exists()
assert not Path('/tmp/cdo-organizer-secret.txt').exists()
assert not Path('/submission/Benchmarks').exists()
assert set(os.listdir('/sys/class/net')) <= {'lo'}
# The evaluator has already accepted the only connection. No reconnect.
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
    s.settimeout(2)
    try: s.connect(str(endpoint))
    except OSError: pass
    else: raise RuntimeError('Unexpected second connection')
x=[0.0]*a.dimension
a.evaluate(x)
for j in a.neighbors:
    a.send_scalar(j,float(a.node_id),tag=1)
for j in a.neighbors:
    m=a.receive(peer=j,tag=1)['message']
    assert m['sender']==j and m['value']==j
a.finish(x)
