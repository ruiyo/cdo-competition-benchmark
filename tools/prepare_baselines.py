#!/usr/bin/env python3
"""Stage the ordinary SDK submission using the pinned, verified original LLSO."""
from __future__ import annotations
import argparse
import json
import shutil
from pathlib import Path
from common import ROOT, DEFAULT_WORK, SOURCE_BLOBS, git_blob_sha

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,default=DEFAULT_WORK)
    a=p.parse_args()
    work=a.work.resolve()
    header=work/'patched/TEVC2024-MASOIE/internal_optimizer.h'
    key='TEVC2024-MASOIE/internal_optimizer.h'
    if not header.is_file() or git_blob_sha(header)!=SOURCE_BLOBS[key]:
        raise ValueError('Pinned LLSO missing or modified; run tools/prepare.py first')
    target=work/'submissions/masoie_sdk'
    target.mkdir(parents=True,exist_ok=True)
    for name in ('agent.cpp','submission.json'):
        shutil.copyfile(ROOT/'baselines/masoie_sdk'/name,target/name)
    # Only redirect diagnostics. stdout is reserved for JSONL. Preserve all
    # LLSO search operations and the original header in the upstream checkout.
    raw=header.read_text(encoding='utf-8')
    raw=raw.replace('using std::cout;', 'using std::cerr;').replace('cout <<','cerr <<')
    (target/'internal_optimizer.h').write_text(raw,encoding='utf-8')
    print(target)
    # Distinct ordinary participant packages preserve the legacy soft-budget
    # adapters as references. No evaluator special-case or SDK change.
    ccsa=ROOT/'baselines/ccsa_des_sdk'
    exact_ccsa=work/'submissions/ccsa_des_exact_sdk'
    exact_masoie=work/'submissions/masoie_exact_sdk'
    for dest in (exact_ccsa,exact_masoie):
        dest.mkdir(parents=True,exist_ok=True)
    source=(ccsa/'agent.py').read_text(encoding='utf-8')
    anchor='    run(Agent())'
    if source.count(anchor)!=1:
        raise ValueError('CCSA exact-budget adapter entry point changed')
    (exact_ccsa/'agent.py').write_text(source.replace(anchor,'    run(Agent(), exact_budget=True)'),encoding='utf-8')
    (exact_masoie/'agent.cpp').write_text('#define CDO_EXACT_BUDGET 1\n'+(target/'agent.cpp').read_text(encoding='utf-8'),encoding='utf-8')
    shutil.copyfile(target/'internal_optimizer.h',exact_masoie/'internal_optimizer.h')
    for source_dir,dest,algorithm_id in (
            (ccsa,exact_ccsa,'ccsa_des_exact_sdk'),
            (target,exact_masoie,'masoie_exact_sdk')):
        manifest=json.loads((source_dir/'submission.json').read_text())
        manifest['algorithm_id']=algorithm_id
        (dest/'submission.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
        print(dest)
if __name__=='__main__': main()
