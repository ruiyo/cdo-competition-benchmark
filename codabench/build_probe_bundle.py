#!/usr/bin/env python3
"""Produce a private, result-only probe using the platform default image."""
import argparse
import datetime
import io
import json
import struct
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARKER = b'CDO_WORKER_PROBE_V081\n'
KEYS = [('Probe completed','probe_ok'),('CPU affinity count','cpu_affinity_count'),
        ('Visible CPU quota (cores)','visible_cpu_quota_cores'),
        ('Visible memory limit (MiB)','visible_memory_limit_mib'),
        ('Visible PID limit','visible_pids_limit'),('Local Unix socket','local_unix_socket_ok'),
        ('Fixed child process','fixed_child_process_ok'),('Approved bridge path present','approved_bridge_path_present')]


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            z.writestr(name, data)
    return buf.getvalue()


def logo():
    n=96
    raw=bytearray()
    nodes=[(24,24),(72,24),(24,72),(72,72),(48,48)]
    for y in range(n):
        raw.append(0)
        for x in range(n):
            dot=any((x-a)**2+(y-b)**2<=8**2 for a,b in nodes)
            edge=(24<=x<=72 and (abs(y-24)<=1 or abs(y-72)<=1)) or (24<=y<=72 and (abs(x-24)<=1 or abs(x-72)<=1)) or (24<=x<=72 and (abs(x-y)<=1 or abs(x+y-96)<=1))
            raw.extend((30,90,150) if dot else (139,167,196) if edge else (248,250,252))
    def chunk(tag,data):
        return struct.pack('!I',len(data))+tag+data+struct.pack('!I',zlib.crc32(tag+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',n,n,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')


def build(out, image=None):
    out.mkdir(parents=True, exist_ok=True)
    sample=zipped({'probe_request.txt':MARKER})
    scorer=zipped({'worker_probe.py':(HERE/'worker_probe.py').read_bytes(),
                   'metadata.yaml':b'command: python3 /app/program/worker_probe.py\n'})
    cfg={'version':2,'title':'CDO Worker Compatibility Probe - PRIVATE',
         'description':'Organizer-only worker capability check. Not an optimization competition.',
         'image':'logo.png','terms':'pages/terms.md','registration_auto_approve':False,
         'auto_run_submissions':True,'make_programs_available':False,
         'make_input_data_available':False,'can_participants_make_submissions_public':False,
         'enable_detailed_results':False,
         'pages':[{'title':'Overview','file':'pages/overview.md'},{'title':'Evaluation','file':'pages/evaluation.md'}],
         'phases':[{'index':0,'name':'Private worker probe','start':(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=1)).strftime('%Y-%m-%d 00:00:00'),
                    'tasks':[0],'execution_time_limit':120,'max_submissions':5,'max_submissions_per_day':3,
                    'accepts_only_result_submissions':True,'hide_output':True,'hide_score_output':False,
                    'hide_prediction_output':True,'starting_kit':'starting_kit'}],
         'tasks':[{'index':0,'name':'Worker capability report','scoring_program':'scoring.zip'}],
         'leaderboards':[{'title':'Private diagnostics only','key':'main','hidden':True,'submission_rule':'Force_Last',
                          'columns':[{'title':title,'key':key,'index':i,'sorting':'desc','precision':2} for i,(title,key) in enumerate(KEYS)]}]}
    if image: cfg['docker_image']=image
    files={'competition.yaml':json.dumps(cfg,indent=2).encode(), 'logo.png':logo(), 'scoring.zip':scorer,
           'pages/overview.md':b'# Private CDO Worker Probe\n\nOrganizer-only test. Keep unpublished. Uses the platform default queue and, unless configured, its default image. No participant source code is executed.\n',
           'pages/evaluation.md':b'# Evaluation\n\nUpload CDO_Probe_Submission.zip without extracting it. The trusted scoring program measures visible container resources and fixed local IPC. A value of -1 means unknown or unlimited; bridge path presence does not establish connectivity or authorization. A passing probe does not certify node isolation. Download scoring output for worker_report.json. Probe revision 0.8.1.1 supports both original submission and legacy result directories and worker-owned metadata.\n',
           'pages/terms.md':b'# Terms\n\nOnly authorized organizers may use this private engineering test. Do not publish or submit arbitrary code. No formal scores or hidden benchmark data are included.\n',
           'starting_kit/CDO_Probe_Submission.zip':sample}
    (out/'CDO_Worker_Probe_v0811.zip').write_bytes(zipped(files))
    (out/'CDO_Worker_Probe_Scoring_v0811.zip').write_bytes(scorer)
    (out/'CDO_Probe_Submission.zip').write_bytes(sample)
    print('PROBE_BUNDLE_BUILT',out)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--image',help='Optional approved image; omit for actual platform default')
    a=p.parse_args();build(a.output,a.image)
