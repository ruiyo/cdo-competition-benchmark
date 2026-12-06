"""Docker-only engineering probe. This is not an optimizer."""
import os
from pathlib import Path
from cdo_agent import Agent, log

a=Agent()
assert os.getuid()!=0
assert 'CDO_BENCHMARK_DIR' not in os.environ
assert not Path('/var/run/docker.sock').exists()
assert not Path('/tmp/cdo-organizer-secret.txt').exists()
assert not Path('/submission/Benchmarks').exists()
assert not Path('/submission/work').exists()
for forbidden in ('/app/program/Benchmarks','/app/input/res/Benchmarks','/opt/cdo/Benchmarks','/workspace/Benchmarks','/run/cdo-pilot','/var/run/secrets'):
    assert not Path(forbidden).exists(), f'Global evaluator path exposed: {forbidden}'
assert 'CDO_DATASET_PATH' not in os.environ
assert not any(Path('/dev/shm').iterdir()) if Path('/dev/shm').is_dir() else True
assert set(os.listdir('/sys/class/net')) <= {'lo'}
assert not Path('/proc/1/root/tmp/cdo-organizer-secret.txt').exists()
try:
    Path('/submission/must-not-write').write_text('x')
except OSError:
    pass
else:
    raise RuntimeError('Submission mount must be read-only')
# Each node writes private scratch and coordinates only through the broker.
private=Path('/tmp')/f'node-{a.node_id}.txt'
private.write_text(str(a.node_id))
x=[0.0]*a.dimension
a.evaluate(x)
for j in a.neighbors:
    assert a.send_scalar(j,a.node_id,tag=11)
for j in a.neighbors:
    m=a.receive(peer=j,tag=11)['message']
    assert m['sender']==j and m['kind']=='scalar' and m['value']==j
    assert not (Path('/tmp')/f'node-{j}.txt').exists()
log('ISOLATION_PROBE_PASS',a.node_id)
a.finish(x)
