#!/usr/bin/env python3
"""Unit tests for non-fatal static source-compliance review signals."""
import json
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from source_compliance import scan_submission

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/'clean.py').write_text('import numpy as np\nx=np.zeros(3)\n',encoding='utf-8')
        clean=scan_submission(root)
        assert clean['schema']=='cdo.source-review.v1'
        assert clean['files_scanned']==1 and clean['matches']==[]
        assert clean['review_required'] is False

        (root/'clean.py').unlink()
        (root/'agent.py').write_text(
            'import socket\nimport subprocess\nimport os\n'
            'os.getenv("CDO_DATASET_PATH")\n'
            'open("/app/program/Benchmarks/manifest.tsv")\n'
            'if a.node_id == 0: pass\n',
            encoding='utf-8')
        python=scan_submission(root)
        rules={x['rule'] for x in python['matches']}
        assert {'network_or_ipc','process_control','environment_introspection',
                'protected_path_reference','leader_role_specialization'} <= rules
        assert python['review_required'] is True
        assert 'CDO_DATASET_PATH' not in json.dumps(python)

        (root/'agent.py').unlink()
        (root/'agent.cpp').write_text(
            '#include <sys/socket.h>\n#include <mpi.h>\n'
            'int main(){ auto p=getenv("HOME"); if (a.node_id == 0) return fork(); }\n',
            encoding='utf-8')
        cpp=scan_submission(root)
        rules={x['rule'] for x in cpp['matches']}
        assert {'network_or_ipc','mpi_runtime','environment_introspection',
                'process_control','leader_role_specialization'} <= rules
        assert cpp['review_required'] is True
    print('SOURCE_COMPLIANCE_PASS: clean source, Python/C++ risk signals, no code excerpts')

if __name__=='__main__':
    main()
