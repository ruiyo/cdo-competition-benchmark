"""Generate an organizer-only dual-phase Codabench engineering bundle.

Validation and test each have their own policy, key, fixed socket and score
namespace. The private provider and data are never packaged.
"""
from __future__ import annotations

import io
import json
from datetime import datetime
from pathlib import Path
import subprocess
import tempfile
import zipfile

from build_bundle import (ROOT, HERE, build, private_output_dir,
                          write_new_private, zip_bytes)
from contract import canonical, require
from multi_policy import make_policy, score_columns, wait_seconds

DUAL_NAME = 'CDO_Codabench_Dual_Phase_Pilot.zip'
VALIDATION_PLAN = ROOT / 'test_plans/codabench_validation_full.json'
ROUTES = {'validation': '/run/cdo-validation/evaluate.sock',
          'test': '/run/cdo-test/evaluate.sock'}
MAX_PHASE_SECONDS = 7200


def dates(start, validation_end, test_start, test_end):
    values = (start, validation_end, test_start, test_end)
    require(all(isinstance(v, str) for v in values),
            'Dual phase requires four explicit UTC date-times')
    try:
        parsed = [datetime.strptime(v, '%Y-%m-%d %H:%M:%S') for v in values]
    except ValueError:
        raise ValueError('Use UTC date-times YYYY-MM-DD HH:MM:SS') from None
    require(parsed[0] < parsed[1] <= parsed[2] < parsed[3],
            'Validation and test must be ordered and non-overlapping')
    return values


def normalized_key(path):
    require(path is not None, 'Both phase verification keys are required')
    pub = subprocess.check_output(['openssl','pkey','-pubin','-in',str(path),
                                   '-pubout'], timeout=10)
    desc = subprocess.check_output(['openssl','pkey','-pubin','-in',str(path),
                                    '-text','-noout'], timeout=10)
    require(b'ED25519' in desc.upper(), 'Ed25519 verification key required')
    return pub


def adapter_pair(policy, public_key, phase):
    require(phase in ROUTES, 'Unknown trusted phase')
    common = {name:(HERE/name).read_bytes() for name in ('contract.py','multi_policy.py')}
    common.update({'policy.json':canonical(policy)+b'\n','public.pem':public_key})
    ingestion = zip_bytes({**common,'ingestion.py':(HERE/'ingestion.py').read_bytes(),
        'metadata.yaml':('command: python3 /app/program/ingestion.py --socket '
                         +ROUTES[phase]+'\n').encode()})
    scoring = zip_bytes({**common,'scoring.py':(HERE/'scoring.py').read_bytes(),
        'metadata.yaml':('command: python3 /app/program/scoring.py --score-phase '
                         +phase+'\n').encode()})
    return ingestion, scoring


def phase_config(index, name, start, end, policy, execution_seconds=MAX_PHASE_SECONDS):
    # Hide raw logs and predictions even during public validation. Public
    # validation metrics are visible on the leaderboard, not in raw receipts.
    return {'index':index,'name':name,'start':start,'end':end,'tasks':[index],
            'execution_time_limit':execution_seconds,'max_submissions':30 if index==0 else 1,
            'max_submissions_per_day':5 if index==0 else 1,'hide_output':True,
            'hide_prediction_output':True,'hide_score_output':True,
            'accepts_only_result_submissions':False,'starting_kit':'starting_kit',
            **({'auto_migrate_to_this_phase':False} if index==1 else {})}


def leaderboard(policy, phase):
    return {'title':'Public validation diagnostics' if phase=='validation' else
                    'Organizer-only test diagnostics (ranking not frozen)',
            'key':phase,'hidden':phase=='test','submission_rule':'Force_Last',
            'columns':[{'title':title,'key':phase+'_'+key,'index':i,
                        'sorting':'asc','precision':precision}
                       for i,(title,key,precision) in enumerate(score_columns(policy))]}


OVERVIEW = """# Distributed Consensus Black-Box Optimization — dual-phase engineering pilot

Validation evaluates public F1–F28 benchmark problems (the selected public
plan may be a smaller engineering subset). Submit one Agent SDK algorithm ZIP,
inspect public validation metrics, and improve your method. The hidden test
phase accepts at most one submission per participant; submit your chosen ZIP
using the same SDK. It runs on independent, organizer-controlled hidden
functions. The hidden per-case metrics and raw receipts are not participant
feedback. No official aggregate ranking has been frozen.

Both phases execute isolated non-root agents through trusted local objective
and neighbor-communication services. The participant cannot choose the dataset,
plan, signing key or Bridge socket. Public problem definitions being known
does not authorize bypassing the local black-box interface. Import and
successful engineering tests are not production security certification.
"""
PARTICIPATE = """# Submit your algorithm

Use the shared Python or C++ Agent SDK. Package your source directory with
`python3 package_submission.py my_algorithm my_algorithm.zip`. The outer ZIP
must contain only submission.zip; the inner ZIP contains submission.json and
your Agent source at the root. See PARTICIPANT_GUIDE_ZH.md and
DISTRIBUTED_COMPLIANCE.md for the interface and constraints.

Choose the currently active phase in My Submissions and upload the same
format of ZIP in either phase. Execution is automatic after registration
approval on an operator-authorized queue. Validation feedback is on the
public diagnostics leaderboard. The test phase accepts one chosen submission;
raw logs, predictions and detailed test scores are hidden. Only organizers
may inspect the test diagnostics until the official ranking rules are frozen.
Do not submit benchmark configuration, global topology or evaluation results.
For consensus_or_budget plans, call Agent.check_consensus(x, round_id) at each completed optimizer iteration. The trusted evaluator returns only a stop boolean; it never exposes the global center or disagreement. Algorithms that do not call this optional API continue to the FE limit. No private test data or signing key is distributed in the Starting Kit.
"""


def build_dual(output, validation_public_key, test_public_key, image,
               start, validation_end, test_start, test_end,
               hidden_plan, hidden_nodes, *, validation_plan=None, queue=None,
               validation_execution_seconds=MAX_PHASE_SECONDS,
               test_execution_seconds=MAX_PHASE_SECONDS):
    start, validation_end, test_start, test_end = dates(
        start,validation_end,test_start,test_end)
    for limit in (validation_execution_seconds,test_execution_seconds):
        require(type(limit) is int and MAX_PHASE_SECONDS<=limit<=1209600,
                'Invalid operator-approved execution limit')
        require(limit==MAX_PHASE_SECONDS or bool(queue),
                'Extended evaluation requires an approved dedicated queue')
    require(hidden_plan is not None and hidden_nodes is not None,
            'Hidden plan and node map are required')
    validation_key = normalized_key(validation_public_key)
    test_key = normalized_key(test_public_key)
    require(validation_key != test_key,'Use distinct signing key pairs per phase')
    plan_path = Path(validation_plan or VALIDATION_PLAN)
    validation_policy = make_policy(json.loads(plan_path.read_text()))
    require(not validation_policy['dataset']['id'].startswith('cdo-hidden-'),
            'Validation must use the public dataset')
    require(validation_policy['termination'] in ('budget','consensus_or_budget') and
            'max_fes_overrun_per_node' in validation_policy,
            'Validation requires an explicitly capped FE plan')
    require(wait_seconds(validation_policy)+(600 if validation_execution_seconds>MAX_PHASE_SECONDS else 0)<=validation_execution_seconds,
            'Validation plan exceeds the phase allowance')
    output = private_output_dir(output)
    names = (DUAL_NAME,'rpc_numpy_search.zip','rpc_cpp_search.zip')
    require(all(not (output/n).exists() and not (output/n).is_symlink() for n in names),
            'Use a fresh dual bundle output directory')

    # Reuse the existing hidden builder and its owner-only input validation;
    # intermediate artifacts remain private and are destroyed immediately.
    with tempfile.TemporaryDirectory(prefix='.dual-',dir=output) as tmp:
        temp = Path(tmp)
        hidden = build(temp/'hidden',Path(test_public_key),image,test_start,
                       queue=queue,profile='hidden',plan_path=Path(hidden_plan),
                       nodes_json=Path(hidden_nodes),hidden_execution_seconds=test_execution_seconds)
        with zipfile.ZipFile(hidden) as z:
            base={name:z.read(name) for name in z.namelist()}
        with zipfile.ZipFile(io.BytesIO(base.pop('ingestion.zip'))) as z:
            test_policy=json.loads(z.read('policy.json'))
            require(z.read('public.pem')==test_key,'Unexpected hidden verification key')
        base.pop('scoring.zip')
        require(test_policy['termination'] in ('budget','consensus_or_budget') and
                'max_fes_overrun_per_node' in test_policy,
                'Test requires an explicitly capped FE plan')
        require(validation_policy['termination']==test_policy['termination'],
                'Validation and Test must use the same termination policy')
        if validation_policy['termination']=='consensus_or_budget':
            require(validation_policy['consensus_tolerance']==test_policy['consensus_tolerance'] and
                    validation_policy['consensus_stable_window']==test_policy['consensus_stable_window'] and
                     validation_policy.get('consensus_error_mode','mean')==test_policy.get('consensus_error_mode','mean'),
                    'Validation and Test must use the same consensus threshold and stable window')
        require(wait_seconds(test_policy)+(600 if test_execution_seconds>MAX_PHASE_SECONDS else 0)<=test_execution_seconds,
                'Test plan exceeds the phase allowance')
        conf=json.loads(base['competition.yaml'])
        conf.update(title='DCBO — validation and hidden test (engineering pilot)',
            description='Public validation and organizer-only hidden test; no official ranking yet.',
            auto_run_submissions=True,registration_auto_approve=False,
            make_programs_available=False,make_input_data_available=False,
            enable_detailed_results=False,
            phases=[phase_config(0,'Validation — public benchmark',start,validation_end,validation_policy,validation_execution_seconds),
                    phase_config(1,'Test — hidden benchmark',test_start,test_end,test_policy,test_execution_seconds)],
            tasks=[{'index':i,'name':label,'ingestion_program':phase+'_ingestion.zip',
                    'scoring_program':phase+'_scoring.zip'}
                   for i,(phase,label) in enumerate((('validation','Public validation'),
                                                     ('test','Hidden test')))],
            leaderboards=[leaderboard(validation_policy,'validation'),leaderboard(test_policy,'test')])
        base['competition.yaml']=json.dumps(conf,indent=2,ensure_ascii=False).encode()
        for phase,policy,key in (('validation',validation_policy,validation_key),
                                 ('test',test_policy,test_key)):
            ing,score=adapter_pair(policy,key,phase)
            base[phase+'_ingestion.zip']=ing
            base[phase+'_scoring.zip']=score
        base['pages/overview.md']=OVERVIEW.encode()
        base['pages/participate.md']=PARTICIPATE.encode()
        base['starting_kit/README.md']=PARTICIPATE.encode()
        # Only public plan is distributable, never the hidden policy.
        base['starting_kit/validation_plan.json']=canonical(
            json.loads(plan_path.read_text()))+b'\n'
        for name in names[1:]:
            write_new_private(output/name,(temp/'hidden'/name).read_bytes())
        path=output/DUAL_NAME
        write_new_private(path,zip_bytes(base))
    print('DUAL_BUNDLE_PREPARED_NOT_LIVE',flush=True)
    return path
