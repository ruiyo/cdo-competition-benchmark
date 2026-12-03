#!/usr/bin/env python3
"""Stage the ordinary SDK submission using the pinned, verified original LLSO."""
from __future__ import annotations
import argparse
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
if __name__=='__main__': main()
