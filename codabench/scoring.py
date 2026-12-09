"""Codabench scoring: verify the trusted receipt before emitting scores.json."""
import argparse
from pathlib import Path
from contract import read_json,write_json,require
from multi_policy import validate_evaluation

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,default=Path('/app/input/res'))
    p.add_argument('--output',type=Path,default=Path('/app/output'))
    p.add_argument('--program',type=Path,default=Path('/app/program'))
    p.add_argument('--score-phase',choices=('validation','test'),help='Fixed organizer-owned dual-phase score namespace')
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    scores=a.output/'scores.json'
    audit_path=a.output/'communication_audit.json'
    compliance_path=a.output/'compliance_review.json'
    require(not scores.exists() and not audit_path.exists() and not compliance_path.exists(),
            'Use a fresh scoring directory')
    envelope=read_json(a.input/'evaluation.json')
    policy=read_json(a.program/'policy.json')
    m=validate_evaluation(envelope,policy,a.program/'public.pem')
    receipt=envelope['receipt']
    runs=receipt['runs'] if 'runs' in receipt else [receipt]
    hidden=receipt['dataset']['id'].startswith('cdo-hidden-')
    if a.score_phase is not None:
        require((a.score_phase=='test')==hidden,'Score phase does not match dataset policy')
        m={a.score_phase+'_'+k:v for k,v in m.items()}
    if hidden:
        audit_runs=[{'run_index':i+1,'audit':r['communication_audit']} for i,r in enumerate(runs)]
        hub_flags=[{'run_index':i+1,
                    'review_required':r['communication_audit']['centralization_review_required'],
                    'reasons':r['communication_audit']['centralization_review_reasons']} for i,r in enumerate(runs)]
    else:
        audit_runs=[{'case':r['case'],'seed':r['seed'],'audit':r['communication_audit']} for r in runs]
        hub_flags=[{'case':r['case'],'seed':r['seed'],
                    'review_required':r['communication_audit']['centralization_review_required'],
                    'reasons':r['communication_audit']['centralization_review_reasons']} for r in runs]
    report={'schema':'cdo.communication-audit-report.v1',
            'algorithm_id':receipt['algorithm_id'],'dataset':receipt['dataset'],
            'runs':audit_runs,
            'interpretation':'Centralization indicators are heuristic review signals, not proof of centralized decision-making or automatic grounds for rejection. The audit covers only messages accepted by the evaluator broker.'}
    source_review=receipt['source_review']
    compliance={'schema':'cdo.compliance-review-report.v1',
                'algorithm_id':receipt['algorithm_id'],'dataset':receipt['dataset'],
                'source_review':source_review,'communication_hub_review':hub_flags,
                'interface_compliant':True,'communication_audit_verified':True,
                'sandbox_mode':'docker_isolated_prototype','sandbox_security_certified':False,
                'centralized_behavior_review_required':any(m['rule']=='leader_role_specialization' for m in source_review['matches']) or any(x['review_required'] for x in hub_flags),
                'manual_review_required':source_review['review_required'] or any(x['review_required'] for x in hub_flags),
                'interpretation':'A valid receipt means the standard interface completed without a protocol violation. Static source findings and traffic concentration are manual-review signals only; Docker prototype execution is not a public security certification.'}
    write_json(audit_path,report)
    write_json(compliance_path,compliance)
    write_json(scores,m)
    print('Pilot scores and compliance review verified',flush=True)
if __name__=='__main__': main()
