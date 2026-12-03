#!/usr/bin/env python3
from __future__ import annotations
import argparse
import os
import shutil
import subprocess
from pathlib import Path
from common import ROOT, DEFAULT_WORK, verify_manifest


def build(work: Path, eigen: Path, mpicxx='mpic++', cxx='g++'):
    source=work/'patched'; out=work/'bin'; out.mkdir(parents=True,exist_ok=True)
    verify_manifest(source/'Benchmarks')
    if not (eigen/'Eigen/Dense').is_file():
        raise RuntimeError('Eigen headers missing; install libeigen3-dev or pass --eigen PATH')
    for compiler in (mpicxx,cxx):
        if not shutil.which(compiler): raise RuntimeError(f'Missing compiler {compiler}; install OpenMPI and g++')
    # The native oracle is independent of MPI. The upstream BaseFunction.h and LLSO remain unchanged.
    # Test source includes are relative to the patched layout.
    tests=source/'native_tests'; tests.mkdir(exist_ok=True)
    for p in (ROOT/'native_tests').glob('*.cpp'): shutil.copyfile(p,tests/p.name)
    core=source/'Benchmarks/Benchmarks.cpp'
    flags=['-std=c++11','-O2','-g','-DNDEBUG']
    cmds=[
        [cxx,*flags,str(tests/'oracle_check.cpp'),str(core),'-o',str(out/'oracle_check')],
        [mpicxx,*flags,'-I'+str(eigen),str(source/'TEVC2024-MASOIE/MASOIE.cpp'),str(source/'framework/framework.cpp'),str(source/'framework/main.cpp'),str(core),'-o',str(out/'masoie')],
        [mpicxx,*flags,str(tests/'protocol_probe.cpp'),str(source/'framework/framework.cpp'),str(source/'framework/main.cpp'),str(core),'-o',str(out/'protocol_probe')],
        [mpicxx,*flags,str(tests/'retirement_probe.cpp'),str(source/'framework/framework.cpp'),str(source/'framework/main.cpp'),str(core),'-o',str(out/'retirement_probe')],
    ]
    for cmd in cmds:
        print('+',' '.join(cmd),flush=True); subprocess.run(cmd,check=True)
    print('Native OpenMPI binaries built:',out)

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--work',type=Path,default=DEFAULT_WORK); ap.add_argument('--eigen',type=Path,default=Path(os.environ.get('EIGEN_INCLUDE','/usr/include/eigen3'))); ap.add_argument('--mpicxx',default='mpic++'); ap.add_argument('--cxx',default='g++'); a=ap.parse_args(); build(a.work.resolve(),a.eigen.resolve(),a.mpicxx,a.cxx)
