#!/usr/bin/env python3
"""Compare identical test plans on two codecs using authoritative results."""
import argparse
import json
from pathlib import Path
def load(p): return json.loads(p.read_text())
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--jsonl',type=Path,required=True)
    p.add_argument('--binary',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--require-smaller',action='store_true')
    a=p.parse_args()
    sa=load(a.jsonl/'summary.json');sb=load(a.binary/'summary.json')
    assert sa['status']==sb['status']=='pass' and sa['transport']=='jsonl' and sb['transport']=='binary'
    assert load(a.jsonl/'test_plan.json')==load(a.binary/'test_plan.json')
    assert load(a.jsonl/'submission.json')==load(a.binary/'submission.json')
    left={(r['case'],r['seed']):r for r in load(a.jsonl/'runs.json')}
    right={(r['case'],r['seed']):r for r in load(a.binary/'runs.json')}
    assert left.keys()==right.keys() and left
    rows=[]
    for (case,seed),x in left.items():
        y=right[(case,seed)]
        keys=['metrics','solutions_sha256','fes_per_node','fes_total','fes_overrun_per_node','communication_cost_total','communication_events_total','communicated_population_total']
        for k in keys: assert x[k]==y[k],(case,seed,k,x[k],y[k])
        stem=f'{case}_{seed}'
        j=load(a.jsonl/(stem+'.profile.json'));b=load(a.binary/(stem+'.profile.json'))
        assert j['requests']==b['requests'] and j['fes_total']==b['fes_total']
        jbytes=j['request_bytes']+j['response_bytes']
        bbytes=b['request_bytes']+b['response_bytes']
        if a.require_smaller: assert bbytes<jbytes,(jbytes,bbytes)
        rows.append({'case':case,'seed':seed,'fes_total':j['fes_total'],
                     'jsonl_seconds':j['wall_seconds'],'binary_seconds':b['wall_seconds'],
                     'speedup':j['wall_seconds']/max(b['wall_seconds'],1e-9),
                     'jsonl_bytes':jbytes,'binary_bytes':bbytes,'wire_reduction':1-bbytes/jbytes,
                     'jsonl_codec_seconds':j['json_decode_seconds']+j['json_encode_seconds'],
                     'binary_codec_seconds':b['binary_decode_seconds']+b['binary_encode_seconds']})
    report={'status':'pass','pairs':len(rows),'exact_scores_and_counters':True,'runs':rows}
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print('TRANSPORT_COMPARISON',json.dumps(report),flush=True)
if __name__=='__main__':main()
