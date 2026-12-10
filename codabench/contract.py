"""Shared private-pilot archive, framing and receipt contract (stdlib only)."""
from __future__ import annotations
import base64
import hashlib
import json
import math
import re
import secrets
import stat
import struct
import time
import subprocess
import tempfile
import zipfile
from pathlib import Path

MAX_ZIP=32*1024*1024
MAX_FILES=2048
MAX_RECEIPT=4*1024*1024  # Bounded complete 28-case / 3-seed audit envelope
MAX_METADATA=16*1024
MAX_MANIFEST=65536
HEADER=struct.Struct('!I')
SCHEMA='cdo.codabench.receipt.v1'
METRICS=('fitness','disagreement','communication_cost_mean','fes_total')
COMPONENT=re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z')
AUDIT_FIELDS={'schema','events','chain_sha256','events_per_sender','chain_sha256_per_sender',
              'events_per_receiver','unique_outbound_peers_per_sender',
              'unique_inbound_senders_per_receiver','max_sender_event_share',
              'max_receiver_event_share','max_sender_peer_coverage',
              'max_receiver_source_coverage','sender_event_hhi','receiver_event_hhi',
              'centralization_review_required','centralization_review_reasons'}
SOURCE_REVIEW_RULES={'network_or_ipc','process_control','dynamic_loading','shared_memory',
                     'mpi_runtime','environment_introspection','host_filesystem_api',
                     'protected_path_reference','source_parse_error','source_scan_size_limit',
                     'leader_role_specialization'}
SOURCE_REVIEW_FIELDS={'schema','files_scanned','matches','matches_truncated','review_required'}

def require(ok,msg):
    if not ok: raise ValueError(msg)

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def unique(pairs):
    result={}
    for k,v in pairs:
        require(k not in result,'Duplicate JSON key')
        result[k]=v
    return result

def invalid_constant(x): raise ValueError('Invalid JSON constant')

def decode(data):
    return json.loads(data,object_pairs_hook=unique,parse_constant=invalid_constant)

def bridge_job_id(policy,submission_sha256):
    require(isinstance(submission_sha256,str) and
            re.fullmatch(r'[a-f0-9]{64}',submission_sha256) is not None,
            'Invalid submission digest')
    policy_sha256=digest(canonical(policy))
    return digest(canonical({'policy_sha256':policy_sha256,
                             'submission_sha256':submission_sha256}))


def make_bridge_request(action,policy,payload):
    require(action in ('evaluate','cancel'),'Invalid Bridge action')
    submission_sha256=digest(payload)
    policy_sha256=digest(canonical(policy))
    metadata={'schema':'cdo.bridge.request.v1','action':action,
              'job_id':bridge_job_id(policy,submission_sha256),
              'nonce':secrets.token_hex(32),'issued_at':int(time.time()),
              'policy_sha256':policy_sha256,
              'submission_sha256':submission_sha256,
              'payload_bytes':len(payload)}
    return metadata


def read_json(path,limit=MAX_RECEIPT):
    require(path.is_file() and not path.is_symlink(),'Expected regular JSON file')
    with path.open('rb') as f: data=f.read(limit+1)
    require(len(data)<=limit,'JSON file too large')
    return decode(data)

def write_json(path,obj):
    with path.open('xb') as f: f.write(canonical(obj)+b'\n')

def read_archive(path):
    require(path.is_file() and not path.is_symlink(),'Missing regular submission.zip')
    with path.open('rb') as f: data=f.read(MAX_ZIP+1)
    require(0<len(data)<=MAX_ZIP,'Archive size exceeds limit')
    return data

def unwrap_submission(data):
    """Return the exact inner ZIP bytes used for Bridge job/receipt identity."""
    import io
    require(0<len(data)<=MAX_ZIP,'Outer archive size exceeds limit')
    with zipfile.ZipFile(io.BytesIO(data),'r') as archive:
        entries=archive.infolist()
        require(len(entries)==1,'Outer ZIP must contain only submission.zip')
        info=entries[0]
        require(info.orig_filename==info.filename=='submission.zip' and not info.is_dir()
                and not info.flag_bits&1
                and stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG)
                and info.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)
                and 0<info.file_size<=MAX_ZIP,'Invalid outer submission entry')
        with archive.open(info) as stream:
            inner=stream.read(MAX_ZIP+1)
        require(len(inner)==info.file_size and len(inner)<=MAX_ZIP,'Invalid inner archive length')
    return inner

def safe_extract(data,target):
    """Bound both compressed and expanded bytes; validate before copying."""
    import io
    require(0<len(data)<=MAX_ZIP,'Archive size exceeds limit')
    target=Path(target)
    require(not target.exists(),'Extraction directory must be new')
    with zipfile.ZipFile(io.BytesIO(data),'r') as z:
        entries=z.infolist()
        require(0<len(entries)<=MAX_FILES,'Archive entry limit')
        seen={};spellings={};total=0;files=[]
        for info in entries:
            name=info.orig_filename
            require(name==info.filename and len(name)<=512 and not info.flag_bits&1,'Invalid archive filename or encrypted entry')
            parts=name.rstrip('/').split('/')
            require(1<=len(parts)<=12 and all(COMPONENT.fullmatch(p) for p in parts),'Unsafe archive path')
            for i in range(1,len(parts)+1):
                spelling='/'.join(parts[:i]);folded=spelling.casefold()
                require(spellings.setdefault(folded,spelling)==spelling,'Case-colliding path component')
            key='/'.join(parts).casefold()
            require(key not in seen,'Duplicate or case-colliding archive path')
            is_dir=info.is_dir()
            mode=info.external_attr>>16
            require(stat.S_IFMT(mode) in (0,stat.S_IFDIR if is_dir else stat.S_IFREG),'Symlink or special file rejected')
            require(info.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED),'Unsupported ZIP compression')
            seen[key]=is_dir
            require(not is_dir or info.file_size==0,'Directory entry contains data')
            total+=info.file_size
            require(total<=MAX_ZIP,'Expanded archive exceeds limit')
            if not is_dir: files.append((info,parts))
        require(seen.get('submission.json') is False,'Missing root submission.json')
        for key in seen:
            parts=key.split('/')
            require(all(seen.get('/'.join(parts[:i])) is not False for i in range(1,len(parts))),'File/directory collision')
        target.mkdir(mode=0o700)
        written=0
        for info,parts in files:
            dst=target.joinpath(*parts)
            dst.parent.mkdir(parents=True,exist_ok=True)
            size=0
            with z.open(info) as src,dst.open('xb') as out:
                while True:
                    chunk=src.read(65536)
                    if not chunk: break
                    size+=len(chunk);written+=len(chunk)
                    require(size<=info.file_size and written<=MAX_ZIP,'Expanded archive exceeds limit')
                    out.write(chunk)
            require(size==info.file_size,'Archive length mismatch')
        manifest=read_json(target/'submission.json',MAX_MANIFEST)
        require(isinstance(manifest,dict),'Invalid submission manifest')
        # The existing standard runner checks exact language-specific fields.
        return manifest

def recv_exact(sock,n):
    chunks=bytearray()
    while len(chunks)<n:
        data=sock.recv(min(65536,n-len(chunks)))
        require(bool(data),'Incomplete bridge message')
        chunks.extend(data)
    return bytes(chunks)

def receive(sock,limit):
    n=HEADER.unpack(recv_exact(sock,HEADER.size))[0]
    require(0<n<=limit,'Bridge frame exceeds limit')
    return recv_exact(sock,n)

def send(sock,data,limit):
    require(0<len(data)<=limit,'Bridge frame exceeds limit')
    sock.sendall(HEADER.pack(len(data)))
    sock.sendall(data)

def signature(receipt,key,verify=None):
    """Ed25519 using organizer-installed OpenSSL, no private key in bundle."""
    with tempfile.TemporaryDirectory(prefix='cdo-sign-') as tmp:
        p=Path(tmp);(p/'msg').write_bytes(canonical(receipt))
        cmd=['openssl','pkeyutl','-rawin','-inkey',str(Path(key).resolve()),'-in',str(p/'msg')]
        if verify is None:
            subprocess.run(cmd+['-sign','-out',str(p/'sig')],check=True,capture_output=True,timeout=10)
            return base64.b64encode((p/'sig').read_bytes()).decode('ascii')
        sig=base64.b64decode(verify,validate=True)
        require(len(sig)==64,'Invalid signature size')
        (p/'sig').write_bytes(sig)
        result=subprocess.run(cmd+['-verify','-pubin','-sigfile',str(p/'sig')],capture_output=True,timeout=10)
        require(result.returncode==0,'Invalid evaluation signature')

def validate_communication_audit(audit,nodes,expected_events):
    """Validate broker counters and conservative centralization-review hints."""
    require(type(nodes) is int and nodes>0 and type(expected_events) is int and expected_events>=0,
            'Invalid audit dimensions')
    require(isinstance(audit,dict) and set(audit)==AUDIT_FIELDS,'Invalid communication audit fields')
    require(audit['schema']=='cdo.communication-audit.v1','Unsupported communication audit schema')
    require(type(audit['events']) is int and audit['events']==expected_events,'Audit event count mismatch')
    zero='0'*64
    def valid_hash(value):
        return isinstance(value,str) and re.fullmatch(r'[a-f0-9]{64}',value) is not None
    require(valid_hash(audit['chain_sha256']),'Invalid global audit digest')
    require((audit['chain_sha256']==zero)==(expected_events==0),'Global audit digest/count mismatch')
    arrays=('events_per_sender','events_per_receiver','unique_outbound_peers_per_sender',
            'unique_inbound_senders_per_receiver')
    for name in arrays:
        values=audit[name]
        require(isinstance(values,list) and len(values)==nodes and
                all(type(v) is int and v>=0 for v in values),'Invalid audit counter array: '+name)
    senders=audit['events_per_sender'];receivers=audit['events_per_receiver']
    outbound=audit['unique_outbound_peers_per_sender'];inbound=audit['unique_inbound_senders_per_receiver']
    require(sum(senders)==expected_events and sum(receivers)==expected_events,'Audit counters do not reconcile')
    require(all(outbound[i]<=min(senders[i],nodes-1) for i in range(nodes)) and
            all(inbound[i]<=min(receivers[i],nodes-1) for i in range(nodes)),
            'Audit peer coverage exceeds event counts')
    hashes=audit['chain_sha256_per_sender']
    require(isinstance(hashes,list) and len(hashes)==nodes and all(valid_hash(v) for v in hashes),
            'Invalid per-sender audit digests')
    require(all((hashes[i]==zero)==(senders[i]==0) for i in range(nodes)),
            'Per-sender audit digest/count mismatch')
    total=max(1,expected_events)
    sender_shares=[v/total for v in senders]
    receiver_shares=[v/total for v in receivers]
    def concentration(shares):
        return max(shares,default=0.0),math.fsum(x*x for x in shares)
    max_sender,hhi_sender=concentration(sender_shares)
    max_receiver,hhi_receiver=concentration(receiver_shares)
    max_out=max(outbound,default=0)/max(1,nodes-1)
    max_in=max(inbound,default=0)/max(1,nodes-1)
    expected={'max_sender_event_share':max_sender,
              'max_receiver_event_share':max_receiver,
              'max_sender_peer_coverage':max_out,
              'max_receiver_source_coverage':max_in,
              'sender_event_hhi':hhi_sender,
              'receiver_event_hhi':hhi_receiver}
    for name,value in expected.items():
        actual=audit[name]
        require(type(actual) in (int,float) and math.isfinite(actual) and
                math.isclose(actual,value,rel_tol=1e-12,abs_tol=1e-12),
                'Communication audit summary mismatch: '+name)
    reasons=[]
    if nodes>=4 and expected_events:
        threshold=nodes//2
        for node in range(nodes):
            if inbound[node]>=threshold and receiver_shares[node]>=0.5:
                reasons.append(f'receiver_hub:{node}')
            if outbound[node]>=threshold and sender_shares[node]>=0.5:
                reasons.append(f'sender_hub:{node}')
    require(type(audit['centralization_review_required']) is bool and
            audit['centralization_review_required']==bool(reasons) and
            audit['centralization_review_reasons']==reasons,
            'Centralization review indicators do not match audit counters')
    return audit


def validate_source_review(report):
    """Validate the signed, bounded static source-review summary."""
    require(isinstance(report,dict) and set(report)==SOURCE_REVIEW_FIELDS,
            'Invalid source review fields')
    require(report['schema']=='cdo.source-review.v1','Unsupported source review schema')
    require(type(report['files_scanned']) is int and 0<=report['files_scanned']<=2048,
            'Invalid source review file count')
    matches=report['matches']
    require(isinstance(matches,list) and len(matches)<=128,'Invalid source review matches')
    seen=set()
    for item in matches:
        require(isinstance(item,dict) and set(item)=={'file','line','rule'},
                'Invalid source review finding')
        name=item['file']
        require(isinstance(name,str) and 0<len(name)<=512 and chr(0) not in name and
                chr(92) not in name and not name.startswith('/') and
                all(part not in ('','.','..') for part in name.split('/')),
                'Invalid source review path')
        require(type(item['line']) is int and item['line']>0,'Invalid source review line')
        require(isinstance(item['rule'],str) and item['rule'] in SOURCE_REVIEW_RULES,
                'Unknown source review rule')
        key=(name,item['line'],item['rule'])
        require(key not in seen,'Duplicate source review finding')
        seen.add(key)
    require(type(report['matches_truncated']) is bool and type(report['review_required']) is bool,
            'Invalid source review flags')
    require(report['review_required']==(bool(matches) or report['matches_truncated']),
            'Source review flag mismatch')
    return report


def consensus_satisfied(mean_error,n,policy):
    """The signed error is a mean; formal plans use the strict 2025 sum gate."""
    if mean_error is None:
        return False
    mode=policy.get('consensus_error_mode','mean')
    require(mode in ('mean','sum'),'Invalid consensus error mode')
    return (n*mean_error<policy['consensus_tolerance'] if mode=='sum'
            else mean_error<=policy['consensus_tolerance'])

def validate_receipt(envelope,policy,key):
    require(isinstance(envelope,dict) and set(envelope)=={'receipt','signature'},'Invalid signed envelope')
    r=envelope['receipt']
    require(isinstance(r,dict),'Invalid receipt')
    signature(r,key,envelope['signature'])
    base_fields={'schema','status','policy_sha256','submission_sha256','algorithm_id','language','dataset','case','seed','fes_per_node','communication_events_total','communicated_population_total','communication_audit','source_review','metrics'}
    consensus_fields={'termination_reason','consensus_error','consensus_stable_checks','consensus_stop_round'}
    expected=base_fields|(consensus_fields if policy['termination']=='consensus_or_budget' else set())
    require(set(r)==expected,'Unexpected receipt fields')
    require(r['schema']==SCHEMA and r['status']=='pass' and r['policy_sha256']==digest(canonical(policy)),'Receipt policy mismatch')
    require(isinstance(r['submission_sha256'],str) and re.fullmatch(r'[a-f0-9]{64}',r['submission_sha256']),'Invalid submission digest')
    require(isinstance(r['algorithm_id'],str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}',r['algorithm_id']) and r['language'] in ('python','cpp'),'Invalid submission identity')
    require(r['dataset']==policy['dataset'] and r['case']==policy['cases'][0] and r['seed']==policy['seeds'][0],'Receipt task mismatch')
    f=r['fes_per_node']
    require(isinstance(f,list) and len(f)==policy['nodes'] and all(type(x) is int and 0<x<2**31 for x in f),'Invalid evaluation counters')
    if policy['termination']=='budget':
        require(min(f)>=policy['max_fes_per_node'],'Budget not reached')
    if policy['termination']=='consensus_or_budget':
        reason=r['termination_reason'];error=r['consensus_error']
        stable=r['consensus_stable_checks'];stop_round=r['consensus_stop_round']
        require(reason in ('consensus','budget') and type(stable) is int and stable>=0,
                'Invalid termination evidence')
        require(error is None or (type(error) in (int,float) and math.isfinite(error) and error>=0),
                'Invalid consensus error')
        require(stop_round is None or (type(stop_round) is int and stop_round>0),
                'Invalid consensus stop round')
        if reason=='consensus':
            require(consensus_satisfied(error,policy['nodes'],policy)
                    and stable>=policy['consensus_stable_window'] and stop_round is not None
                    and stop_round>=policy['consensus_stable_window'],
                    'Consensus termination threshold not demonstrated')
        else:
            require(min(f)>=policy['max_fes_per_node'] and stable<policy['consensus_stable_window']
                    and stop_round is None,'Budget termination evidence mismatch')
        if error is None: require(stable==0,'Stable checks require a measured consensus error')
    if 'max_fes_overrun_per_node' in policy:
        require(max(f)<=policy['max_fes_per_node']+policy['max_fes_overrun_per_node'],
                'FE overrun cap exceeded')
    m=r['metrics']
    require(isinstance(m,dict) and set(m)==set(METRICS),'Invalid score fields')
    require(all(type(v) in (int,float) and math.isfinite(v) for v in m.values()),'Invalid score')
    e,p=r['communication_events_total'],r['communicated_population_total']
    require(type(e) is int and type(p) is int and e>=0 and p>=0,'Invalid communication counters')
    validate_communication_audit(r['communication_audit'],policy['nodes'],e)
    validate_source_review(r['source_review'])
    require(m['fes_total']==sum(f) and m['disagreement']>=0 and m['communication_cost_mean']==(e+p)/len(f),'Score/counter mismatch')
    if policy['termination']=='consensus_or_budget' and r['termination_reason']=='consensus':
        require(math.isclose(m['disagreement'],r['consensus_error'],rel_tol=1e-9,abs_tol=1e-10),
                'Final solution disagreement differs from consensus stop check')
    return m
