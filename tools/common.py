from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_URL = 'https://github.com/iamrice/Proposal-for-Competition-on-Black-box-Consensus-based-Distributed-Optimization.git'
UPSTREAM_REF = '35d670dcbdeaeacb41d1a8df3ad111d591eb294e'
DEFAULT_WORK = ROOT / 'work'
SOURCE_BLOBS = {
    'Benchmarks/default_config.json': 'e0c4e07c4e7c2bf2f98169614d15ffcd55221389',
    'Benchmarks/Benchmarks.cpp': '0c13d4c436377ef509078b30707c163e7fea6a2e',
    'Benchmarks/Benchmarks.h': '3493e5c23a32d0451fcbcec709331e5cffb4ea06',
    'Benchmarks/BaseFunction.h': '7d826eb91fc069085ba2cb2aac4bc8b1726b4b0b',
    'framework/main.cpp': '021e8071770f1f4ddeb9a894f5413e826d79851d',
    'framework/framework.cpp': '8d767735eb3039688f6c23fe22784bd364a5b984',
    'framework/framework.h': 'ce802cdfdb6af80e70075658d9f9e3908a9d6843',
    'TEVC2024-MASOIE/MASOIE.cpp': 'c037d51cfe76ddb86ceb09a9981e6adde28b5c96',
    'TEVC2024-MASOIE/internal_optimizer.h': '9b5ada1f00df57e06b45a72d63eb69b96fb6ed64',
    'Benchmarks/data/R_100D': 'eb7a1e1e4df2fea10e8394a6871bc41316a188bb',
    'Benchmarks/data/xopt_100D': '34693b4a328cdbf00fc4dddcd0f5b6aa70dca4bd',
    'Benchmarks/data/A_20n100D': '84816414358d5b362f5665bc711aeb32e5f6ab6a',
    'Benchmarks/data/W_20n': '1cbc5de3a421a995b78853d6c0b7fa1332d5cdb9',
    'Benchmarks/data/A_40n100D': '6152e2d58a343ac0fb4f1b8a6f6a03973d7e6dd0',
    'Benchmarks/data/W_40n': '76b2ff65b0ea030d22b774af676aa7d68b4d674c',
    'Benchmarks/data/A_81n100D': 'f04eb46909035a6fb1a4fd9497f30af6a64d14dd',
    'Benchmarks/data/W_81n': '5f8a045ec6580a7cd33927e59f8420c8d5716cf1',
}
FIXED_CASES = tuple(f'F{i}' for i in range(1,29))
ALLOWED_TYPES = {'elliptic','rosenbrock','schwefel','griewank','rastrigin','ackley','ellipsoid'}


def git_blob_sha(path: Path) -> str:
    content = path.read_bytes()
    return hashlib.sha1(f'blob {len(content)}\0'.encode() + content).hexdigest()


def verify_source(root: Path) -> None:
    errors = []
    for name, expected in SOURCE_BLOBS.items():
        file = root / name
        if not file.is_file():
            errors.append(f'{name}: missing')
        elif git_blob_sha(file) != expected:
            errors.append(f'{name}: upstream Git blob SHA mismatch')
    if errors:
        raise ValueError('Wrong upstream revision or modified files:\n' + '\n'.join(errors))


def read_configs(benchmark_dir: Path) -> dict:
    config = json.loads((benchmark_dir/'default_config.json').read_text(encoding='utf-8'))['benchmarks']
    return config


def config_lines(config: dict) -> list[str]:
    lines = ['# id n d lower upper rotate shift heterogeneous weight base0 base1']
    for name, v in config.items():
        base = v['base_function'] if v['heterogeneous'] else [v['base_function']]
        if len(base) != (2 if v['heterogeneous'] else 1) or not set(base) <= ALLOWED_TYPES:
            raise ValueError(f'{name}: invalid base function(s): {base}')
        if v['node_num'] < 2 or v['dimension'] < 2 or v['lower_bound'] >= v['upper_bound']:
            raise ValueError(f'{name}: invalid dimensions or bounds')
        lines.append(' '.join(map(str,[name,v['node_num'],v['dimension'],v['lower_bound'],v['upper_bound'],int(v['if_rotate']),int(v['if_shift']),int(v['heterogeneous']),v['weight'],base[0],base[-1]])))
    return lines


def write_manifest(benchmark_dir: Path) -> None:
    (benchmark_dir/'manifest.tsv').write_text('\n'.join(config_lines(read_configs(benchmark_dir)))+'\n',encoding='ascii')


def verify_manifest(benchmark_dir: Path) -> None:
    actual = (benchmark_dir/'manifest.tsv').read_text(encoding='ascii').splitlines()
    if actual != config_lines(read_configs(benchmark_dir)):
        raise ValueError('manifest.tsv does not match default_config.json; rerun prepare')


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8')
