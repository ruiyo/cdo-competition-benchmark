"""Organizer-side dataset provider and public metadata contract.

The current native provider implements the pinned legacy 2025 dataset only.
Participant code receives per-node metadata through Framework, not this provider.
"""
from __future__ import annotations
from pathlib import Path
from typing import Protocol, TYPE_CHECKING
if TYPE_CHECKING:
    from agent_protocol import LocalOracle
from audit import Reference, require
from common import FIXED_CASES, UPSTREAM_REF, verify_manifest

DATASET_ID = 'cdo-2025'
DATASET_VERSION = UPSTREAM_REF + '+f11-fix'
DATASET_SCHEMA = 'cdo.dataset.v1'

class DatasetProvider(Protocol):
    identity: dict
    def case_info(self, case: str) -> dict: ...
    def public_catalog(self) -> dict: ...
    def score_solutions(self, case: str, x) -> dict: ...
    def create_local_oracle(self, case: str) -> LocalOracle: ...

class Legacy2025Dataset:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        verify_manifest(self.root)
        self.reference = Reference(self.root)
        require(set(self.reference.config) == set(FIXED_CASES), 'Unexpected legacy case set')
        self.identity = {'id': DATASET_ID, 'version': DATASET_VERSION}

    def case_info(self, case: str) -> dict:
        require(case in self.reference.config, 'Unknown dataset case: ' + case)
        c = self.reference.config[case]
        return {'id': case, 'nodes': c['node_num'], 'dimension': c['dimension'],
                'lower_bound': c['lower_bound'], 'upper_bound': c['upper_bound']}

    def public_catalog(self) -> dict:
        return {'schema': DATASET_SCHEMA, 'dataset': self.identity,
                'cases': [self.case_info(k) for k in FIXED_CASES]}

    def score_solutions(self, case: str, x) -> dict:
        return self.reference.score_solutions(case, x)

    def create_local_oracle(self, case: str):
        from agent_protocol import LegacyLocalOracle
        return LegacyLocalOracle(self,case)
