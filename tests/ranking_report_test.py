#!/usr/bin/env python3
"""Use a genuine calibration artifact to test organizer-side rejection."""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ranking_study import report_rows,read
from standard_dataset import Legacy2025Dataset
from competition import load_plan

def main():
    p=argparse.ArgumentParser();p.add_argument('--report',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    a=p.parse_args();ds=Legacy2025Dataset(ROOT/'work/patched/Benchmarks');plan=load_plan(a.plan,ds)
    assert len(report_rows(a.report,ds,plan)[2])==12
    with tempfile.TemporaryDirectory() as tmp:
        dst=Path(tmp)/'copy';shutil.copytree(a.report,dst)
        path=dst/'runs.json';original=path.read_bytes()
        def reject():
            try:report_rows(dst,ds,plan)
            except (ValueError,KeyError,FileNotFoundError):return
            raise AssertionError('Invalid report accepted')
        rows=read(path);rows.pop();path.write_text(json.dumps(rows));reject()
        path.write_bytes(original)
        rows=read(path);rows[0]['metrics']['fitness']+=max(100,abs(rows[0]['metrics']['fitness'])*.01)
        path.write_text(json.dumps(rows))
        stem=f"{rows[0]['case']}_{rows[0]['seed']}"
        (dst/(stem+'.evaluation.json')).write_text(json.dumps(rows[0]))
        reject()
        path.write_bytes(original)
        row=read(path)[0];(dst/(stem+'.evaluation.json')).write_text(json.dumps(row))
        solution=dst/(stem+'.csv')
        lines=solution.read_text().splitlines();v=lines[0].split(',')
        v[0]=str(float(v[0])+1);lines[0]=','.join(v);solution.write_text('\n'.join(lines)+'\n')
        reject()
    print('RANKING_REPORT_REJECTION_PASS: incomplete rows, forged fitness and modified solution')
if __name__=='__main__':main()
