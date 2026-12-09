#!/usr/bin/env python3
"""Assert the isolated Codabench bundle contains no benchmark internals."""
import argparse
import io
import zipfile
from pathlib import Path

FORBIDDEN_NAMES = (
    'Benchmarks/', 'default_config.json', 'manifest.tsv',
    'A_20n100D', 'A_40n100D', 'A_81n100D',
    'W_20n', 'W_40n', 'W_81n', 'R_100D', 'xopt_100D',
    'trusted_ingestion.py', 'trusted_runtime.py', 'bridge.py',
    'key.pem', 'private.pem', 'pilot_policy.json', 'test_plan.json',\n    'hidden_manifest.json', 'private_test_plan.json', 'cdo_private_dataset.py',\n    'secret_seed.txt', 'hidden_data/',
)

def inspect_zip(data, label):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None, label
        names=z.namelist()
        for name in names:
            low=name.lower()
            assert not any(token.lower() in low for token in FORBIDDEN_NAMES), (label,name)
        return names

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bundle-dir',type=Path,required=True)
    a=p.parse_args()
    bundles=list(a.bundle_dir.glob('CDO_Codabench_*_Pilot_*.zip'))+list(a.bundle_dir.glob('CDO_Codabench_Private_Pilot_*.zip'))+list(a.bundle_dir.glob('CDO_Codabench_Hidden_Function_Pilot.zip'))
    assert bundles, 'No Codabench pilot bundle found'
    for bundle in bundles:
        outer=inspect_zip(bundle.read_bytes(),bundle.name)
        assert 'ingestion.zip' in outer and 'scoring.zip' in outer
        for member in ('ingestion.zip','scoring.zip'):
            names=inspect_zip(zipfile.ZipFile(bundle).read(member),bundle.name+'/'+member)
            assert 'policy.json' in names and 'public.pem' in names
            assert not any(x.startswith('Benchmarks/') for x in names)
        assert not any(x.startswith('starting_kit/Benchmarks/') for x in outer)
        assert not any(x.startswith('starting_kit/') and Path(x).name.lower() in ('pilot_policy.json','test_plan.json','plan.json','hidden_manifest.json') for x in outer)
        print('PRIVATE_DATA_BUNDLE_AUDIT_PASS',bundle.name)
if __name__=='__main__':main()
