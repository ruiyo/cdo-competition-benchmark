#!/usr/bin/env python3
"""Trusted, read-only Codabench worker probe. No participant code is executed."""
import argparse
import json
import os
import platform
import resource
import shutil
import socket
import stat
import subprocess
import sys
from pathlib import Path

MARKER = b'CDO_WORKER_PROBE_V081\n'


def read_small(path):
    try:
        with open(path, 'r') as f:
            return f.read(256).strip()
    except (OSError, ValueError):
        return None


def positive_limit(value):
    try:
        n = int(value)
        return n if 0 < n < 2**60 else None
    except (TypeError, ValueError):
        return None


def probe():
    # These are limits visible at standard container cgroup paths, not a
    # guaranteed allocation. Parent cgroups can impose tighter limits.
    quota = read_small('/sys/fs/cgroup/cpu.max')
    cores = None
    if quota:
        parts = quota.split()
        if len(parts) == 2:
            q, p = map(positive_limit, parts)
            if q and p:
                cores = q / p
    else:
        q = positive_limit(read_small('/sys/fs/cgroup/cpu/cpu.cfs_quota_us'))
        p = positive_limit(read_small('/sys/fs/cgroup/cpu/cpu.cfs_period_us'))
        if q and p:
            cores = q / p
    mem = positive_limit(read_small('/sys/fs/cgroup/memory.max') or
                         read_small('/sys/fs/cgroup/memory/memory.limit_in_bytes'))
    pids = positive_limit(read_small('/sys/fs/cgroup/pids.max') or
                          read_small('/sys/fs/cgroup/pids/pids.max'))
    try:
        affinity = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        affinity = os.cpu_count()
    unix_ok = False
    # socketpair returns two sockets; close both even on error.
    try:
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with a, b:
            a.settimeout(2); b.settimeout(2)
            a.sendall(b'CDO')
            unix_ok = b.recv(3) == b'CDO'
    except (AttributeError, OSError):
        pass
    child_ok = False
    try:
        r = subprocess.run([sys.executable, '-I', '-c', 'print(314159)'],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=5, check=True, cwd='/tmp')
        child_ok = r.stdout.strip() == b'314159'
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        bridge = stat.S_ISSOCK(os.lstat('/run/cdo-pilot/evaluate.sock').st_mode)
    except OSError:
        bridge = False
    def rlimit(which):
        soft, hard = resource.getrlimit(which)
        return [v if 0 <= v < 2**60 else None for v in (soft, hard)]
    return {
        'schema': 'cdo.worker-probe.v1', 'probe_ok': True,
        'python_version': platform.python_version(), 'system': platform.system(),
        'architecture': platform.machine(), 'visible_logical_cpus': os.cpu_count(),
        'cpu_affinity_count': affinity, 'visible_cpu_quota_cores': cores,
        'visible_memory_limit_mib': mem / 1048576 if mem else None,
        'visible_pids_limit': pids, 'rlimit_nproc': rlimit(resource.RLIMIT_NPROC),
        'rlimit_nofile': rlimit(resource.RLIMIT_NOFILE),
        'tmp_free_mib': shutil.disk_usage('/tmp').free / 1048576,
        'gpp_on_path': shutil.which('g++') is not None,
        'openssl_on_path': shutil.which('openssl') is not None,
        'mpirun_on_path': shutil.which('mpirun') is not None,
        'local_unix_socket_ok': unix_ok, 'fixed_child_process_ok': child_ok,
        'approved_bridge_path_present': bridge,
        'scope': 'scoring container only; visible limits are not guaranteed allocations',
        'nested_docker_tested': False, 'agent_isolation_certified': False,
        'bridge_connectivity_tested': False, 'official_algorithm_evaluated': False,
    }


# New workers mount the original result submission separately. Older workers
# merge it with prediction output, which includes a worker-owned metadata file.
# Never execute, import, or parse accompanying files.
PROBE_REVISION = '0.8.1.1'


def layout(root):
    if not root.is_dir():
        return None
    return {x.name for x in root.iterdir()}


def validate_marker(root, names, allow_metadata):
    allowed = {'probe_request.txt'}
    if allow_metadata:
        allowed.add('metadata')
    if 'probe_request.txt' not in names or not names <= allowed:
        raise ValueError('Invalid probe input at {}: expected probe_request.txt; found {}'.format(
            root, json.dumps(sorted(names)[:20], ensure_ascii=True)[:1024]))
    marker = root / 'probe_request.txt'
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size != len(MARKER):
        raise ValueError('Invalid probe marker file')
    with marker.open('rb') as f:
        if f.read(len(MARKER) + 1) != MARKER:
            raise ValueError('Invalid probe marker contents')
    if 'metadata' in names:
        metadata = root / 'metadata'
        if metadata.is_symlink() or not metadata.is_file():
            raise ValueError('Invalid platform metadata entry')
    return {'probe_revision': PROBE_REVISION, 'marker_directory': str(root),
            'platform_metadata_present': 'metadata' in names}


def select_marker(submission, prediction):
    original = layout(submission)
    legacy = layout(prediction)
    # Log bounded directory names only; never read unrelated files or secrets.
    print('CDO_PROBE_INPUT_LAYOUT', json.dumps({
        'revision': PROBE_REVISION,
        'submission_entries': sorted(original)[:20] if original is not None else None,
        'prediction_entries': sorted(legacy)[:20] if legacy is not None else None,
    }, ensure_ascii=True)[:2048], flush=True)
    if original is not None and 'probe_request.txt' in original:
        # Some workers use locally copied prediction results as the submission
        # mount. In that case the worker-owned metadata may be present here too.
        return validate_marker(submission, original, True)
    if original is not None and original - {'metadata'}:
        # Fail closed on an unexpected original submission rather than accept
        # a stale or unrelated marker in the compatibility directory.
        raise ValueError('Unexpected original probe submission; upload the marker ZIP')
    if legacy is not None:
        return validate_marker(prediction, legacy, True)
    raise ValueError('Probe marker not found in either documented input directory')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--submission', type=Path, default=Path('/app/ingested_program'))
    p.add_argument('--input', type=Path, default=Path('/app/input/res'))
    p.add_argument('--output', type=Path, default=Path('/app/output'))
    a = p.parse_args()
    input_layout = select_marker(a.submission, a.input)
    a.output.mkdir(parents=True, exist_ok=True)
    report = probe()
    report.update(input_layout)
    scores = {'probe_ok': 1, 'cpu_affinity_count': report['cpu_affinity_count'] or -1,
              'visible_cpu_quota_cores': report['visible_cpu_quota_cores'] or -1,
              'visible_memory_limit_mib': report['visible_memory_limit_mib'] or -1,
              'visible_pids_limit': report['visible_pids_limit'] or -1,
              'local_unix_socket_ok': int(report['local_unix_socket_ok']),
              'fixed_child_process_ok': int(report['fixed_child_process_ok']),
              'approved_bridge_path_present': int(report['approved_bridge_path_present'])}
    with (a.output / 'worker_report.json').open('x') as f:
        json.dump(report, f, indent=2, allow_nan=False); f.write('\n')
    with (a.output / 'scores.json').open('x') as f:
        json.dump(scores, f, indent=2, allow_nan=False); f.write('\n')
    print('CDO_WORKER_PROBE_PASS', json.dumps(report, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
