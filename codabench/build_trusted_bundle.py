#!/usr/bin/env python3
"""Build private, self-contained code-submission bundles for the legacy hosted worker."""
from __future__ import annotations
import argparse
import datetime
import hashlib
import json
import stat
import zipfile
from pathlib import Path
from build_bundle import zip_bytes,logo
from contract import require

ROOT=Path(__file__).resolve().parents[1]
HERE=Path(__file__).resolve().parent
TOOL_NAMES=('common.py','standard_dataset.py','standard_evaluation.py','standard_runtime.py',
            'competition.py','agent_protocol.py','batch_oracle.py','audit.py','rpc_competition.py','source_compliance.py')
COLUMNS=[('Fitness','fitness','asc',8),('Consensus error','disagreement','asc',12),
         ('Mean communication cost','communication_cost_mean','asc',3),
         ('Total FEs','fes_total','asc',0),('Minimum FEs per node','fes_min','desc',0),
         ('Maximum FEs per node','fes_max','asc',0),('Optimization time (seconds)','elapsed_seconds','asc',3)]

def directory_files(root,prefix):
    require(root.is_dir(),'Missing directory: '+str(root))
    result={}
    for p in sorted(root.rglob('*')):
        require(not p.is_symlink(),'Unexpected symlink: '+str(p))
        if p.is_file():
            result[prefix+p.relative_to(root).as_posix()]=p.read_bytes()
    return result

def direct_submission(root):
    files=directory_files(root,'')
    require('submission.json' in files,'Missing submission manifest')
    require(len(files)<=2048 and sum(map(len,files.values()))<=32*1024*1024,'Submission exceeds limit')
    require(not any(k in files for k in ('metadata','metadata.yaml','submission.zip')),'Reserved submission name')
    return zip_bytes(files)

def vendor_numpy(wheel):
    require(wheel.name.startswith('numpy-1.21.6-cp37-cp37m-') and wheel.suffix=='.whl','Expected NumPy 1.21.6 CPython 3.7 wheel')
    files={}
    with zipfile.ZipFile(wheel) as z:
        for i in z.infolist():
            if i.is_dir(): continue
            p=Path(i.filename)
            require(not p.is_absolute() and '..' not in p.parts and not stat.S_ISLNK(i.external_attr>>16),'Unsafe wheel member')
            files['vendor/python/'+i.filename]=z.read(i)
    require('vendor/python/numpy/__init__.py' in files,'NumPy wheel missing package')
    return files

def build(a):
    a.output.mkdir(parents=True,exist_ok=True)
    data=a.work/'patched/Benchmarks'
    require((data/'manifest.tsv').is_file(),'Prepare and audit original data first')
    common={name:(HERE/name).read_bytes() for name in ('contract.py','trusted_runtime.py')}
    common.update({'tools/'+name:(ROOT/'tools'/name).read_bytes() for name in TOOL_NAMES})
    common.update({'sdk/python/'+name:(ROOT/'sdk/python'/name).read_bytes() for name in ('cdo_agent.py','cdo_wire.py')})
    common.update({'Benchmarks/'+name:(data/name).read_bytes() for name in ('default_config.json','manifest.tsv')})
    common.update(directory_files(data/'data','Benchmarks/data/'))
    common.update(vendor_numpy(a.numpy_wheel))
    cpp={'sdk/cpp/cdo_agent.hpp':(ROOT/'sdk/cpp/cdo_agent.hpp').read_bytes()}
    cpp.update(directory_files(a.eigen/'Eigen','sdk/cpp/Eigen/'))
    cpp.update(directory_files(a.nlohmann,'sdk/cpp/nlohmann/'))
    for pkg in ('libeigen3-dev','nlohmann-json3-dev'):
        license=Path('/usr/share/doc')/pkg/'copyright'
        if license.is_file():cpp['licenses/'+pkg+'.txt']=license.read_bytes()
    samples={
        'CCSA_DES_Submission.zip':direct_submission(ROOT/'baselines/ccsa_des_sdk'),
        'MASOIE_Submission.zip':direct_submission(a.work/'submissions/masoie_sdk'),
        'Python_Example_Submission.zip':direct_submission(ROOT/'examples/rpc_numpy_search'),
        'CPP_Example_Submission.zip':direct_submission(ROOT/'examples/rpc_cpp_search')}
    for name,value in samples.items():(a.output/name).write_bytes(value)
    for profile in ('smoke','full'):
        plan=(ROOT/'test_plans'/('hosted_trusted_'+profile+'.json')).read_bytes()
        config=json.loads(plan)
        budget=config['max_fes_per_node']
        # Self-contained ingestion/scoring archives, no runtime downloads.
        shared={**common,'plan.json':plan}
        ingestion=zip_bytes({**shared,**cpp,'trusted_ingestion.py':(HERE/'trusted_ingestion.py').read_bytes(),
                             'metadata.yaml':b'command: python3 /app/program/trusted_ingestion.py\n'})
        scoring=zip_bytes({**shared,'trusted_scoring.py':(HERE/'trusted_scoring.py').read_bytes(),
                           'metadata.yaml':b'command: python3 /app/program/trusted_scoring.py\n'})
        cfg={'version':2,'title':'CDO Private Algorithm Optimization - '+profile.upper(),
             'description':'Organizer-trusted algorithm testing only. F1, seed 2026, '+str(budget)+' FE per node.',
             'image':'logo.png','terms':'pages/terms.md','docker_image':a.image,
             'registration_auto_approve':False,'auto_run_submissions':True,
             'make_programs_available':False,'make_input_data_available':False,
             'can_participants_make_submissions_public':False,'enable_detailed_results':False,
             'pages':[{'title':'Overview','file':'pages/overview.md'},{'title':'Submission','file':'pages/submission.md'}],
             'phases':[{'index':0,'name':'Trusted '+profile+' optimization','description':'Organizer-owned code only',
                         'start':(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=1)).strftime('%Y-%m-%d 00:00:00'),
                         'tasks':[0],'execution_time_limit':900 if profile=='smoke' else 7200,
                         'max_submissions':10,'max_submissions_per_day':3,'accepts_only_result_submissions':False,
                         'hide_output':True,'hide_prediction_output':False,'hide_score_output':False,
                         'starting_kit':'starting_kit'}],
             'tasks':[{'index':0,'name':'F1 '+profile+' optimization','description':'Actual optimization and independent scoring',
                       'ingestion_program':'ingestion.zip','scoring_program':'scoring.zip'}],
             'leaderboards':[{'title':'Private engineering results','key':'main','hidden':True,'submission_rule':'Force_Last',
                              'columns':[{'title':label,'key':key,'index':i,'sorting':sort,'precision':precision}
                                         for i,(label,key,sort,precision) in enumerate(COLUMNS)]}]}
        if a.queue:cfg['queue']=a.queue
        overview=('# Private CDO optimization test\n\nF1, 20 agents, 100 dimensions, seed 2026, '+str(budget)+
                  ' FEs/node (soft complete-iteration threshold). The worker actually runs the submitted algorithm. '
                  'This trusted-process mode is NOT a sandbox and must not be published or opened to external submissions. '
                  'No official ranking is defined.\n').encode()
        files={'competition.yaml':json.dumps(cfg,indent=2).encode(),'logo.png':logo(),'ingestion.zip':ingestion,'scoring.zip':scoring,
               'pages/overview.md':overview,'pages/submission.md':b'# Upload\n\nUpload an algorithm ZIP from the starting kit in My Submissions. A direct ZIP has submission.json and source files at its root. The older nested submission.zip format also works. The organizer runs the algorithm using its fixed budget and computes final metrics. Download prediction and scoring output. Do not upload the competition bundle as an algorithm.\n',
               'pages/terms.md':b'# Private development only\n\nOnly organizer-reviewed, trusted code is permitted. Processes share a worker container and are not a security boundary. Do not publish or approve outside participants.\n'}
        files.update({'starting_kit/'+k:v for k,v in samples.items()})
        files['starting_kit/PARTICIPANT_GUIDE_ZH.md']=(ROOT/'docs/PARTICIPANT_GUIDE_ZH.md').read_bytes()
        path=a.output/('CDO_Trusted_'+profile.capitalize()+'_v082.zip')
        path.write_bytes(zip_bytes(files))
        print('TRUSTED_BUNDLE_BUILT',path,hashlib.sha256(path.read_bytes()).hexdigest(),flush=True)
    (a.output/'BUILD_INFO.json').write_text(json.dumps({'status':'built','image':a.image,'numpy_wheel':a.numpy_wheel.name,
        'numpy_wheel_sha256':hashlib.sha256(a.numpy_wheel.read_bytes()).hexdigest(),
        'trust_model':'trusted_private_process_only','official_worker_tested':False},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--work',type=Path,default=ROOT/'work')
    p.add_argument('--numpy-wheel',type=Path,required=True)
    p.add_argument('--eigen',type=Path,default=Path('/usr/include/eigen3'))
    p.add_argument('--nlohmann',type=Path,default=Path('/usr/include/nlohmann'))
    p.add_argument('--image',default='codalab/codalab-legacy:py37')
    p.add_argument('--queue')
    build(p.parse_args())
