#!/usr/bin/env python3
"""Compare stdio and per-agent Unix socket channels under the same binary codec."""
import argparse
import json
from pathlib import Path

def load(p): return json.loads(p.read_text())
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--stdio',type=Path,required=True)
    p.add_argument('--unix',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    for root,channel in [(a.stdio,'stdio'),(a.unix,'unix')]:
        s=load(root/'summary.json')
        assert s['status']=='pass' and s['backend']=='docker' and s['transport']=='binary' and s['channel']==channel
    for name in ['test_plan.json','submission.json','dataset.json']:
        assert load(a.stdio/name)==load(a.unix/name),name
    left={(r['case'],r['seed']):r for r in load(a.stdio/'runs.json')}
    right={(r['case'],r['seed']):r for r in load(a.unix/'runs.json')}
    assert left.keys()==right.keys() and left
    rows=[]
    for (case,seed),x in left.items():
        y=right[(case,seed)]
        keys=['metrics','solutions_sha256','fes_per_node','fes_total','fes_overrun_per_node',
              'communication_cost_total','communication_events_total','communicated_population_total']
        for k in keys: assert x[k]==y[k],(case,seed,k,x[k],y[k])
        stem=f'{case}_{seed}.profile.json'
        l=load(a.stdio/stem);r=load(a.unix/stem)
        assert l['requests']==r['requests'] and l['fes_total']==r['fes_total']
        # A final receive may observe a retired peer on a different schedule;
        # the closed boolean can change the metadata length by one byte.
        rows.append({'case':case,'seed':seed,'nodes':l['nodes'],'budget':l['budget'],
                     'fes_total':l['fes_total'],'stdio_seconds':l['wall_seconds'],
                     'unix_seconds':r['wall_seconds'],
                     'speedup':l['wall_seconds']/max(r['wall_seconds'],1e-9),
                     'stdio_fes_per_second':l['evaluations_per_wall_second'],
                     'unix_fes_per_second':r['evaluations_per_wall_second'],
                     'stdio_wire_bytes':l['request_bytes']+l['response_bytes'],
                     'unix_wire_bytes':r['request_bytes']+r['response_bytes'],
                     'stdio_oracle_seconds':l['oracle_compute_seconds'],
                     'unix_oracle_seconds':r['oracle_compute_seconds']})
    report={'status':'pass','pairs':len(rows),'exact_scores_and_counters':True,'runs':rows}
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print('CHANNEL_COMPARISON',json.dumps(report),flush=True)
if __name__=='__main__':main()
