#!/usr/bin/env python3
"""Organizer-side engineering report. No official budget or ranking claims."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True)
    root=p.parse_args().root
    root.mkdir(parents=True,exist_ok=True)
    rows=[]
    for group in ('scale','medium','long'):
        folder=root/group
        for f in sorted(folder.glob('*.profile.json')):
            r=json.loads(f.read_text())
            rows.append({'group':group,'case':r['case'],'nodes':r['nodes'],'budget':r['budget'],
                         'status':r['status'],'fes_total':r['fes_total'],'wall_seconds':r['wall_seconds'],
                         'evaluations_per_wall_second':r['evaluations_per_wall_second'],
                         'organizer_cpu_seconds':r['organizer_cpu_seconds'],
                         'oracle_compute_seconds':r['oracle_compute_seconds'],
                         'json_decode_seconds':r['json_decode_seconds'],'json_encode_seconds':r['json_encode_seconds'],
                         'request_bytes':r['request_bytes'],'response_bytes':r['response_bytes'],
                         'max_queued_payload_bytes':r['max_queued_payload_bytes'],
                         'min_host_mem_available_kib':r['min_host_mem_available_kib'],
                         'organizer_peak_rss_kib_since_process_start':r['organizer_peak_rss_kib_since_process_start']})
    required={('scale','F1',173),('scale','F9',173),('scale','F17',173),('medium','F1',1720),('long','F1',8600)}
    good={(r['group'],r['case'],r['budget']) for r in rows if r['status']=='pass'}
    negative=root/'negative_checks.json'
    negative_ok=negative.is_file() and json.loads(negative.read_text()).get('status')=='pass'
    ok=required<=good and negative_ok
    extrapolation=None
    long=next((r for r in rows if r['group']=='long' and r['status']=='pass'),None)
    if long and long['evaluations_per_wall_second']>0:
        extrapolation={'case':long['case'],'nodes':long['nodes'],'assumed_fes_per_node':3000000,
                       'linear_throughput_hours':long['nodes']*3000000/long['evaluations_per_wall_second']/3600,
                       'warning':'Illustrative linear extrapolation of one CCSA-DES run; not a measured full-budget runtime or a Codabench feasibility claim.'}
    result={'status':'pass' if ok else 'fail','required_positive_runs':len(required),
            'passed_positive_runs':len(required&good),'missing_or_failed':sorted(required-good),
            'negative_checks_passed':negative_ok,'formal_budget_tested':False,
            'public_security_certified':False,'measurements':rows,
            'illustrative_extrapolation':extrapolation}
    (root/'resource_summary.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    if rows:
        with (root/'resource_summary.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print('RESOURCE_STUDY',json.dumps(result,allow_nan=False))
    return 0 if ok else 1
if __name__=='__main__': raise SystemExit(main())
