"""Heuristic static review of participant sources for non-local access paths.

Findings are review signals only: the scanner never rejects an algorithm by
itself and cannot prove that an implementation is distributed.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

SOURCE_SUFFIXES={'.py','.c','.cc','.cpp','.cxx','.h','.hpp'}
MAX_SOURCE_FILES=2048
MAX_SOURCE_BYTES=32*1024*1024
MAX_FILE_BYTES=4*1024*1024
MAX_MATCHES=128

PROTECTED_ROOTS=('/app','/opt','/run','/proc','/sys','/var','/etc','/dev',
                 '/home','/root','/mnt','/workspace')
IMPORT_RULES={
    'socket':'network_or_ipc',
    'subprocess':'process_control',
    'multiprocessing':'process_control',
    'ctypes':'dynamic_loading',
    'mmap':'shared_memory',
    'posix_ipc':'shared_memory',
    'sysv_ipc':'shared_memory',
    'mpi4py':'mpi_runtime',
    'importlib':'dynamic_loading',
}
CPP_RULES=(
    (re.compile(r'\bMPI_[A-Za-z0-9_]*\b|\bmpi\.h\b'),'mpi_runtime'),
    (re.compile(r'\b(socket|connect|sendto|recvfrom|bind|listen|accept)\s*\('),'network_or_ipc'),
    (re.compile(r'\b(fork|vfork|exec[a-z]*|system|popen)\s*\('),'process_control'),
    (re.compile(r'\b(shm_open|mmap|munmap)\s*\('),'shared_memory'),
    (re.compile(r'\b(getenv)\s*\('),'environment_introspection'),
    (re.compile(r'\b(dlopen|dlsym)\s*\('),'dynamic_loading'),
    (re.compile(r'\b(?:node_id|nodeId)\s*==\s*\d+\b|\b\d+\s*==\s*(?:node_id|nodeId)\b'),'leader_role_specialization'),
    (re.compile(r'#\s*include\s*[<"](?:sys/socket.h|arpa/inet.h|netinet/in.h)[>"]'),'network_or_ipc'),
    (re.compile(r'#\s*include\s*[<"](?:sys/mman.h|sys/shm.h|sys/ipc.h)[>"]'),'shared_memory'),
)

def _protected_path(value):
    if not isinstance(value,str):
        return False
    value=value.replace('\\','/')
    if value.startswith('../') or '/../' in value:
        return True
    return any(value==root or value.startswith(root+'/') for root in PROTECTED_ROOTS)

def scan_submission(root: Path) -> dict:
    root=Path(root).resolve()
    if not root.is_dir():
        raise ValueError('Source review root is not a directory')
    matches=[]
    seen=set()
    total_bytes=0
    files_scanned=0
    truncated=False

    def add(path,line,rule):
        nonlocal truncated
        item={'file':path,'line':max(1,int(line or 1)),'rule':rule}
        key=(item['file'],item['line'],item['rule'])
        if key in seen:
            return
        seen.add(key)
        if len(matches)<MAX_MATCHES:
            matches.append(item)
        else:
            truncated=True

    candidates=sorted(p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES)
    if len(candidates)>MAX_SOURCE_FILES:
        candidates=candidates[:MAX_SOURCE_FILES]
        truncated=True
    for path in candidates:
        rel=path.relative_to(root).as_posix()
        size=path.stat().st_size
        total_bytes+=size
        if size>MAX_FILE_BYTES or total_bytes>MAX_SOURCE_BYTES:
            add(rel,1,'source_scan_size_limit')
            truncated=True
            continue
        raw=path.read_bytes()
        text=raw.decode('utf-8','replace')
        files_scanned+=1
        if path.suffix.lower()=='.py':
            try:
                tree=ast.parse(text,filename=rel)
            except SyntaxError as exc:
                add(rel,exc.lineno or 1,'source_parse_error')
                continue
            def node_id_expr(expr):
                return ((isinstance(expr,ast.Name) and expr.id in ('node_id','nodeId')) or
                        (isinstance(expr,ast.Attribute) and expr.attr in ('node_id','nodeId')))
            for node in ast.walk(tree):
                if isinstance(node,ast.Compare):
                    left_match=node_id_expr(node.left)
                    right_match=any(node_id_expr(x) for x in node.comparators)
                    numeric=(any(isinstance(x,ast.Constant) and type(x.value) is int for x in node.comparators) or
                             (isinstance(node.left,ast.Constant) and type(node.left.value) is int))
                    if (left_match or right_match) and numeric:
                        add(rel,node.lineno,'leader_role_specialization')
                elif isinstance(node,ast.Import):
                    for alias in node.names:
                        top=alias.name.split('.')[0]
                        rule=IMPORT_RULES.get(top)
                        if rule:
                            add(rel,node.lineno,rule)
                elif isinstance(node,ast.ImportFrom):
                    module=(node.module or '').split('.')[0]
                    rule=IMPORT_RULES.get(module)
                    if rule:
                        add(rel,node.lineno,rule)
                elif isinstance(node,ast.Attribute):
                    if isinstance(node.value,ast.Name) and node.value.id=='os':
                        if node.attr in ('environ','getenv'):
                            add(rel,node.lineno,'environment_introspection')
                        elif node.attr in ('system','popen','fork','vfork') or node.attr.startswith(('exec','spawn')):
                            add(rel,node.lineno,'process_control')
                        elif node.attr in ('open','listdir','scandir','walk','readlink'):
                            add(rel,node.lineno,'host_filesystem_api')
                elif isinstance(node,ast.Call):
                    fn=node.func
                    if isinstance(fn,ast.Name) and fn.id=='__import__':
                        add(rel,node.lineno,'dynamic_loading')
                    if isinstance(fn,ast.Attribute) and isinstance(fn.value,ast.Name):
                        if fn.value.id=='os' and fn.attr in ('system','popen','fork','vfork'):
                            add(rel,node.lineno,'process_control')
                    if node.args and isinstance(node.args[0],ast.Constant) and _protected_path(node.args[0].value):
                        add(rel,node.lineno,'protected_path_reference')
                elif isinstance(node,ast.Constant) and _protected_path(node.value):
                    add(rel,getattr(node,'lineno',1),'protected_path_reference')
        else:
            # Strip ordinary comments before scanning C/C++ tokens.
            clean=re.sub(r'/\*.*?\*/',' ',text,flags=re.S)
            clean=re.sub(r'//[^\n]*',' ',clean)
            for line_no,line in enumerate(clean.splitlines(),1):
                for pattern,rule in CPP_RULES:
                    if pattern.search(line):
                        add(rel,line_no,rule)
                for match in re.finditer(r"""["'](/[^"']+)["']""",line):
                    if _protected_path(match.group(1)):
                        add(rel,line_no,'protected_path_reference')

    matches.sort(key=lambda item:(item['file'],item['line'],item['rule']))
    return {'schema':'cdo.source-review.v1','files_scanned':files_scanned,
            'matches':matches,'matches_truncated':truncated,
            'review_required':bool(matches) or truncated}
