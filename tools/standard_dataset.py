"""Organizer-side dataset provider and private hidden-suite loader.

Public development data and private competition data implement the same
DatasetProvider contract. Hidden provider code/data must live outside this
repository and outside every participant container.
"""
from __future__ import annotations
import importlib.util
import math
import numbers
import re
import stat
import sys
from pathlib import Path
from typing import Protocol, TYPE_CHECKING
if TYPE_CHECKING:
    from agent_protocol import LocalOracle
from audit import Reference, require
from common import FIXED_CASES, UPSTREAM_REF, verify_manifest, ROOT

DATASET_ID = 'cdo-2025'
DATASET_VERSION = UPSTREAM_REF + '+f11-fix'
DATASET_SCHEMA = 'cdo.dataset.v1'

class DatasetProvider(Protocol):
    identity: dict
    def case_info(self, case: str) -> dict: ...
    def public_catalog(self) -> dict: ...
    def score_solutions(self, case: str, x) -> dict: ...
    def create_local_oracle(self, case: str) -> LocalOracle: ...

def validate_provider(dataset, hidden=False):
    require(isinstance(getattr(dataset,'identity',None),dict),'Dataset identity missing')
    identity=dataset.identity
    require(set(identity)=={'id','version'} and
            isinstance(identity['id'],str) and re.fullmatch(r'cdo-[a-z0-9-]{2,63}',identity['id']) and
            isinstance(identity['version'],str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,95}',identity['version']),
            'Invalid dataset identity')
    for name in ('case_info','public_catalog','score_solutions','create_local_oracle'):
        require(callable(getattr(dataset,name,None)),'Dataset provider missing '+name)
    catalog=dataset.public_catalog()
    require(isinstance(catalog,dict) and catalog.get('schema')==DATASET_SCHEMA and
            catalog.get('dataset')==identity,'Invalid public dataset catalog')
    if hidden:
        # A hidden catalog deliberately exposes no case IDs, function names,
        # seeds, instances, matrices, optima or generator parameters.
        require(identity['id'].startswith('cdo-hidden-') and
                set(catalog)=={'schema','dataset','track'} and
                catalog['track']=='hidden-private',
                'Private dataset catalog exposes hidden test metadata')
    return dataset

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

def validate_local_oracle(oracle, info):
    """Validate provider metadata and graph semantics without consuming FEs."""
    require(isinstance(info,dict) and
            all(k in info for k in ('nodes','dimension','lower_bound','upper_bound')),
            'Incomplete private case metadata')
    n=info['nodes'];d=info['dimension']
    require(type(n) is int and 2<=n<=128 and type(d) is int and 2<=d<=10000,
            'Invalid private case dimensions')
    require(type(getattr(oracle,'n',None)) is int and oracle.n==n and
            type(getattr(oracle,'d',None)) is int and oracle.d==d,
            'Local oracle dimensions disagree with dataset metadata')
    bounds=getattr(oracle,'bounds',None)
    require(isinstance(bounds,(tuple,list)) and len(bounds)==2 and
            all(isinstance(v,numbers.Real) and not isinstance(v,bool) for v in bounds) and
            math.isfinite(float(bounds[0])) and math.isfinite(float(bounds[1])) and
            bounds[0]<bounds[1] and
            math.isclose(float(bounds[0]),float(info['lower_bound']),rel_tol=0,abs_tol=1e-12) and
            math.isclose(float(bounds[1]),float(info['upper_bound']),rel_tol=0,abs_tol=1e-12),
            'Local oracle bounds disagree with dataset metadata')
    require(callable(getattr(oracle,'evaluate',None)) and
            callable(getattr(oracle,'neighbor_weights',None)),
            'Local oracle interface is incomplete')
    graph=[]
    for i in range(n):
        row=oracle.neighbor_weights(i)
        require(isinstance(row,dict) and row,'Every node must have at least one neighbor')
        clean={}
        for j,w in row.items():
            require(type(j) is int and 0<=j<n and j!=i and
                    isinstance(w,numbers.Real) and not isinstance(w,bool) and math.isfinite(float(w)) and w>0,
                    'Invalid local neighbor metadata')
            clean[j]=float(w)
        neighbor_sum=math.fsum(clean.values())
        # The public protocol omits a possible diagonal/self weight; neighbor
        # weights therefore sum to at most one, not necessarily exactly one.
        require(0<neighbor_sum<=1.0+1e-8,
                'Local neighbor weights exceed the stochastic row budget')
        graph.append(clean)
    for i,row in enumerate(graph):
        for j in row:
            require(i in graph[j],'Hidden communication graph must be reciprocal')
    seen={0};queue=[0]
    for i in queue:
        for j in graph[i]:
            if j not in seen:
                seen.add(j);queue.append(j)
    require(len(seen)==n,'Hidden communication graph must be connected')
    return oracle

def _validate_private_tree(root, label):
    for item in root.rglob('*'):
        require(not item.is_symlink(),label+' tree must not contain symlinks')
        mode=item.lstat().st_mode
        require(stat.S_ISDIR(mode) or stat.S_ISREG(mode),
                label+' tree contains a non-regular entry')
        require(stat.S_IMODE(mode)&0o077==0,
                label+' tree entries must not be group/world accessible')

def _private_directory(path, label):
    p=Path(path)
    require(not p.is_symlink(),label+' directory must not be a symlink')
    p=p.resolve(strict=True)
    require(p.is_dir() and p!=ROOT and ROOT not in p.parents,
            label+' directory must be outside the public repository')
    require(stat.S_IMODE(p.stat().st_mode)&0o077==0,
            label+' directory must not be accessible to group or other users')
    _validate_private_tree(p,label)
    return p

def load_private_dataset(provider_dir: Path, data_dir: Path):
    """Load the organizer-only provider from a permission-restricted location.

    The public repository contains only this loader and the provider contract.
    The actual cdo_private_dataset.py and hidden function data are installed
    separately on the trusted Bridge host.
    """
    provider_root=_private_directory(provider_dir,'Provider')
    data_root=_private_directory(data_dir,'Hidden data')
    require(provider_root!=data_root and provider_root not in data_root.parents and
            data_root not in provider_root.parents,'Provider and data directories must be separate')
    provider_file=provider_root/'cdo_private_dataset.py'
    require(provider_file.is_file() and not provider_file.is_symlink(),
            'Private dataset provider is unavailable')
    require(stat.S_IMODE(provider_file.stat().st_mode)&0o077==0,
            'Private dataset provider file must not be group/world accessible')
    spec=importlib.util.spec_from_file_location('_cdo_private_dataset',provider_file)
    require(spec is not None and spec.loader is not None,'Invalid private dataset provider')
    module=importlib.util.module_from_spec(spec)
    old=sys.modules.get(spec.name)
    old_bytecode=sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode=True
        sys.modules[spec.name]=module
        sys.path.insert(0,str(provider_root))
        spec.loader.exec_module(module)
        factory=getattr(module,'create_dataset',None)
        require(callable(factory),'Private dataset provider factory missing')
        dataset=factory(data_root)
        return validate_provider(dataset,hidden=True)
    except Exception:
        raise ValueError('Private hidden dataset provider failed validation') from None
    finally:
        if sys.path and sys.path[0]==str(provider_root):
            sys.path.pop(0)
        sys.dont_write_bytecode=old_bytecode
        if old is None:
            sys.modules.pop(spec.name,None)
        else:
            sys.modules[spec.name]=old
