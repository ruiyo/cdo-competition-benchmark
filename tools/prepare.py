#!/usr/bin/env python3
from __future__ import annotations
import argparse
import shutil
import subprocess
from pathlib import Path
from common import ROOT, DEFAULT_WORK, UPSTREAM_URL, UPSTREAM_REF, SOURCE_BLOBS, FIXED_CASES, verify_source, read_configs, write_manifest, write_json


def prepare(source: Path, target: Path) -> None:
    source, target = source.resolve(), target.resolve()
    if source == target or source in target.parents or target in source.parents:
        raise ValueError('Source and patched target must be disjoint directories')
    verify_source(source)
    config = read_configs(source/'Benchmarks')
    if set(config) != set(FIXED_CASES) or config['F11']['base_function'] != 'schewefel':
        raise ValueError('Unexpected upstream configuration; refuse to change its semantics')
    target.mkdir(parents=True,exist_ok=True)
    # Copy only the files needed for this baseline, keeping the original checkout untouched.
    for rel in SOURCE_BLOBS:
        dst=target/rel
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/rel,dst)
    for rel in ['util/json.hpp','util/utils.h','user_implement/user_implement.cpp']:
        if (source/rel).is_file():
            dst=target/rel
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/rel,dst)
    f=target/'Benchmarks/default_config.json'
    raw=f.read_text(encoding='utf-8')
    if raw.count('"schewefel"') != 1:
        raise ValueError('F11 patch anchor changed')
    f.write_text(raw.replace('"schewefel"','"schwefel"'),encoding='utf-8')
    for src in (ROOT/'overlay').rglob('*'):
        if src.is_file():
            dst=target/src.relative_to(ROOT/'overlay')
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,dst)
    write_manifest(target/'Benchmarks')
    write_json(target/'provenance.json',{'upstream_url':UPSTREAM_URL,'upstream_ref':UPSTREAM_REF,'verified_original_blobs':SOURCE_BLOBS,'config_change':{'F11':'schewefel -> schwefel'},'unchanged_data':True,'patch_version':'phase1-v0.2'})
    print(f'Prepared verified upstream {UPSTREAM_REF} -> {target}')


def main():
    p=argparse.ArgumentParser(description='Pin and patch the 2025 CDO benchmark without touching upstream')
    p.add_argument('--source',type=Path,help='Existing checkout or extracted archive of the exact upstream revision')
    p.add_argument('--work',type=Path,default=DEFAULT_WORK)
    args=p.parse_args(); work=args.work.resolve(); work.mkdir(parents=True,exist_ok=True)
    source=args.source.resolve() if args.source else work/'upstream'
    if args.source is None and not source.exists():
        subprocess.run(['git','clone','--no-checkout',UPSTREAM_URL,str(source)],check=True)
        subprocess.run(['git','-C',str(source),'checkout','--detach',UPSTREAM_REF],check=True)
    prepare(source,work/'patched')

if __name__=='__main__': main()
