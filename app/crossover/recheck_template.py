"""Offline integrity and judgment replay, Python plus pinned NetworkX."""
import hashlib
import json
from pathlib import Path
import sys

root=Path(__file__).resolve().parent
manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
for name,expected in manifest['sha256'].items():
    path=(root/name).resolve()
    if not path.is_relative_to(root):raise SystemExit('Unsafe manifest path')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise SystemExit('Hash mismatch: '+name)
sys.path.insert(0,str(root/'code'))
from app.serialization import digest
from app.crossover.judgment import review,POLICY_HASH
asset=json.loads((root/'research.json').read_text(encoding='utf-8'))
discovery=asset['discovery']
frozen=discovery['input']
if frozen['policy_hash']!=POLICY_HASH:raise SystemExit('Policy mismatch')
if catalog:=discovery['result'].get('field_catalog_receipt'):
    if digest(discovery['result']['field_catalog'])!=catalog['fields_sha256']:
        raise SystemExit('Discipline catalog mismatch')
if branch:=frozen.get('revisit_branch'):
    receipt={key:value for key,value in branch.items() if key!='sha256'}
    frame=frozen['frame']
    if (digest(receipt)!=branch['sha256'] or frame!=asset['frame'] or digest(frame)!=branch['frame_sha256']
        or frame['id']!=branch['frame_id'] or frame['version']!=branch['frame_version']
        or discovery['frame_id']!=branch['frame_id'] or branch['frame_id']==branch['original_frame_id']
        or set(branch['changes']['fields'])<={'domain'}):
        raise SystemExit('Revisit branch receipt mismatch')
    identity={key:frozen[key] for key in ('brief_ref','config','policy_hash')}
    identity.update(frame_ref=frame['id'],revisit_branch_sha256=branch['sha256'])
    if continuation:=frozen.get('continuation'):
        identity['parent_result_hash']=continuation['parent_result_hash']
    if digest(identity)!=discovery['input_hash']:raise SystemExit('Revisit branch input mismatch')
linked_review_count=0
if links:=asset.get('mechanism_link_reviews'):
    from app.crossover.link_scope import check_link, linked_scope

    files=('app/crossover/link_scope.py','app/frame_structure.py','app/evidence.py')
    code={name:(root/'code'/name).read_text(encoding='utf-8') for name in files}
    if digest(code)!=asset['mechanism_link_rule_sha256']:raise SystemExit('Mechanism link rule mismatch')
    for receipt in links:
        link,notice=receipt['link'],receipt['notice']
        body={key:link[key] for key in ('left','right','role_map','scope','reason')}
        if digest(body)!=link['sha256'] or notice['link_sha256']!=link['sha256'] or notice['link_id']!=link['id']:
            raise SystemExit('Mechanism link receipt mismatch')
        check_link(link['left']['graph'],link['right']['graph'],link['role_map'])
        finding=receipt['prior_finding']
        prior=receipt['prior_candidate']
        proof={key:value for key,value in finding.items() if key not in ('id','created','sha256')}
        chosen=next(item for item in asset['candidates'] if item['id']==receipt['candidate_id'])
        if (digest(proof)!=finding['sha256'] or notice['finding_sha256']!=finding['sha256']
            or notice['finding_id']!=finding['id'] or prior['id']!=finding['candidate_id']
            or notice['candidate_id']!=prior['id'] or finding['frame_id']!=receipt['prior_frame']['id']
            or chosen.get('linked_negative_repeat')!=notice or notice['scope']!=link['scope']):
            raise SystemExit('Linked negative record mismatch')
        if asset['package_scope']=='candidate' and digest(notice)!=asset['linked_negative_state_key']:
            raise SystemExit('Linked candidate scope fingerprint mismatch')
        if frame_scope:=notice.get('frame_scope_key'):
            from app.frame_structure import effective_frame

            if effective_frame(asset['frame'])!=frame_scope or effective_frame(receipt['prior_frame'])!=frame_scope:
                raise SystemExit('Linked problem frame mismatch')
        side=notice['side']
        other='right' if side=='left' else 'left'
        current={'sha256':notice['scope_sha256'],'source_key':notice['current_source_key']}
        previous={'sha256':notice['scope_sha256'],'source_key':notice['prior_source_key']}
        if kind:=notice.get('scope_kind'):
            from app.crossover.link_scope import linked_scopes

            current.update(scope_kind=kind,component_id=notice['current_component_id'])
            previous.update(scope_kind=kind,component_id=notice['prior_component_id'])
            verified=(current in linked_scopes(chosen,asset['frame'],link,side) and
                      previous in linked_scopes(prior,receipt['prior_frame'],link,other))
        else:
            verified=(linked_scope(chosen,asset['frame'],link,side)==current and
                      linked_scope(prior,receipt['prior_frame'],link,other)==previous)
        if not verified or current['source_key']==previous['source_key']:
            raise SystemExit('Linked transfer scope mismatch')
        linked_review_count+=1
for candidate in asset['candidates']:
    if candidate.get('native_mechanism'):
        actual=review(candidate['proposal'],asset['sources'],candidate['challenge'],candidate['native_mechanism'],asset['discovery']['result']['target_profile'])
    else:actual=review(candidate['proposal'],asset['sources'],candidate['challenge'])
    expected=candidate['judgment']
    if candidate.get('transfer_version',1)>1 and 'cross_domain' not in actual:
        # A saved, unpublishable revision keeps the original domain affiliation.
        expected={key:value for key,value in expected.items() if key!='cross_domain'}
    if digest(actual)!=digest(expected):raise SystemExit('Judgment mismatch: '+candidate['draft_id'])
transfer_count=0
condition_count=0
composition_direction_count=0
if transfer:=asset.get('transfer'):
    from app.crossover.boundaries import evaluate_transfer

    code=(root/'code/app/crossover/boundaries.py').read_text(encoding='utf-8')
    if digest(code)!=asset['transfer_rule_sha256']:raise SystemExit('Transfer rule mismatch')
    current=transfer['current']
    native=asset['candidates'][0]['native_mechanism']
    reviews=[item for item in transfer['reviews'] if item['id'] in transfer['active_review_ids']]
    frame_binding=transfer['assessment'].get('frame_binding')
    calibration_context={}
    if calibrations:=current.get('calibrations'):
        from app.crossover.boundaries import axis_parameters, reference_direction_proposal

        for axis in calibrations.values():
            def read_point(text):
                return {key:value.strip() if isinstance(value,str) else value for key,value in json.loads(text).items()}

            if axis_parameters(axis['points'])!=axis['parameters'] or any(
                read_point(anchor['quote'])!=point for anchor,point in zip(axis['anchors'],axis['points'],strict=True)
            ):raise SystemExit('Calibration observation mismatch')
        reference=reference_direction_proposal(native,current['proposal'],calibrations)
        checked=review(reference,asset['sources'],None,native,asset['discovery']['result']['target_profile'])
        if digest(checked)!=digest(current['direction_reference']):raise SystemExit('Calibration graph mismatch')
        calibration_context={'calibrations':calibrations,'reference_judgment':checked,
                             'calibration_exclusions':transfer['assessment'].get('calibration_exclusions',[])}
    composition=current['composition']
    direction=(composition or {}).get('direction_check')
    if asset.get('condition_scope_code_sha256'):
        from app.frame_structure import mapping_frame_bindings

        names=['app/evidence.py','app/frame_structure.py']
        if direction:
            names.append('app/crossover/composition.py')
        scope_code={name:(root/'code'/name).read_text(encoding='utf-8') for name in names}
        if digest(scope_code)!=asset['condition_scope_code_sha256']:
            raise SystemExit('Condition scope rule mismatch')
        replayed_binding=mapping_frame_bindings(current['proposal'],asset['frame'])
        if digest(replayed_binding)!=digest(frame_binding):
            raise SystemExit('Condition target role mismatch')
    if direction:
        from app.crossover.composition import composition_directions

        if not asset.get('condition_scope_code_sha256'):
            raise SystemExit('Composition scope rule missing')
        members=composition['components']
        base=next(member for member in members if member['id']==asset['candidate_id'])
        if digest(base['proposal'])!=digest(current['proposal']):
            raise SystemExit('Composition base mapping mismatch')
        actual_direction=composition_directions(members,asset['frame'])
        if digest(actual_direction)!=digest(direction) or digest(actual_direction['conflicts'])!=digest(composition['conflicts']):
            raise SystemExit('Composition direction mismatch')
        composition_direction_count=1
    condition_context={}
    if profile:=transfer.get('condition_profile'):
        body={key:value for key,value in profile.items() if key not in ('sha256','created','version')}
        if (digest([profile['version'],body])!=profile['sha256'] or profile['frame_id']!=asset['frame']['id']
            or profile['frame_version']!=asset['frame']['version'] or profile['domain']!=asset['frame']['domain']):
            raise SystemExit('Condition profile or frame mismatch')
        condition_context={'condition_profile':profile,'condition_exclusions':transfer['assessment']['condition_exclusions']}
        condition_count=len(profile['rules'])
    actual=evaluate_transfer(native,current['proposal'],current['judgment'],native.get('recall_preconditions',[]),
                             current['methods'],reviews,current['composition'],
                             **({'frame_binding':frame_binding} if frame_binding else {}),**calibration_context,**condition_context)
    if digest(actual)!=digest(transfer['assessment']):raise SystemExit('Transfer assessment mismatch')
    transfer_count=1
increment_count=0
if asset.get('increment_rule_sha256'):
    from app.crossover.increment import assess_increment, increment_verdict
    from app.evidence import normalized_text, public_source_key

    allowed={'app/evidence.py','app/crossover/increment.py','app/crossover/publication_identity.py'}
    if set(asset['increment_rule_code'])-allowed:
        raise SystemExit('Prior comparison rule path mismatch')
    code={name:(root/'code'/name).read_text(encoding='utf-8') for name in asset['increment_rule_code']}
    if digest(code)!=asset['increment_rule_sha256']:raise SystemExit('Prior comparison rule mismatch')
    candidate=asset['candidates'][0]
    study=candidate['study']
    plan=study['plan']
    body={key:value for key,value in plan.items() if key not in ('sha256','version','created','mapping_sha256')}
    if digest(body)!=plan['sha256'] or plan['mapping_sha256']!=candidate['transfer_sha256']:
        raise SystemExit('Prior comparison plan mismatch')
    sources={row['id']:row for row in asset['sources']}
    for item in plan['prior_contrasts']:
        evidence=item['evidence']
        work=sources[item['prior_source_id']]
        if (digest(evidence['location_text'])!=evidence['source_text_sha256'] or
            normalized_text(evidence['quote']) not in normalized_text(evidence['location_text']) or
            public_source_key(work)!=evidence['publication_key']):
            raise SystemExit('Prior comparison citation mismatch')
        if identity:=evidence.get('publication_identity'):
            from app.crossover.publication_identity import match_publication

            replay=match_publication(work,evidence['identity_input'],asset['sources'])
            if digest(identity)!=digest(replay) or (identity['related_version'] and len(item['version_note'].strip())<8):
                raise SystemExit('Prior publication identity mismatch')
    actual=assess_increment(candidate['prior_work'],plan['prior_contrasts'],study['predictions'],study['increment_exclusions'])
    review=candidate['transfer_assessment']['methods']['increment_review']
    if (digest(actual)!=digest(study['increment_comparison']) or
        increment_verdict(study,review)!=asset['selection_at_export']['rules']['DN06']):
        raise SystemExit('Prior comparison verdict mismatch')
    increment_count=len(actual['rows'])
joint_count=0
if asset.get('joint_rule_sha256'):
    from app.crossover.joint_design import compile_joint_design

    code=(root/'code/app/crossover/joint_design.py').read_text(encoding='utf-8')
    if digest(code)!=asset['joint_rule_sha256']:raise SystemExit('Joint design rule mismatch')
    for candidate in asset['candidates']:
        study=candidate.get('study') or {}
        if expected:=study.get('joint_plan'):
            plan=study.get('plan') or {}
            actual=compile_joint_design(candidate['composition'],plan.get('joint_design'),plan.get('predictions',[]))
            if digest(actual)!=digest(expected):raise SystemExit('Joint design mismatch')
            joint_count+=1
trial_count=0
if asset.get('trial_rule_sha256'):
    from app.crossover.trial_result import analyze_trial
    from app.serialization import canonical
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    code=(root/'code/app/crossover/trial_result.py').read_text(encoding='utf-8')
    if digest(code)!=asset['trial_rule_sha256']:raise SystemExit('Trial rule mismatch')
    if digest(asset['trials'])!=asset['trial_state_key']:raise SystemExit('Trial snapshot mismatch')
    for receipt in asset['trials']:
        if observation:=receipt['result']:
            setup=receipt['admission']['setup']
            if digest(receipt['admission'])!=observation['admission_sha256']:raise SystemExit('Trial admission mismatch')
            if digest(observation)!=receipt['record_sha256']:raise SystemExit('Trial observation mismatch')
            original=root/'trials'/(receipt['id']+'.txt')
            if original.is_file() and hashlib.sha256(original.read_bytes()).hexdigest()!=observation['evidence']['source_sha256']:
                raise SystemExit('Trial original mismatch')
            actual=analyze_trial(setup['specification'],setup['comparisons'],observation['log']['groups'])
            if digest(actual)!=digest(observation['analysis']):raise SystemExit('Trial comparison mismatch')
            if receipt['signature']:
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(receipt['operator_public_key'])).verify(
                    bytes.fromhex(receipt['signature']),canonical(observation).encode('utf-8'))
            trial_count+=1
native_count=rejected_count=0
result=asset['discovery']['result']
for repair in result.get('repairs',[]):
    if repair.get('kind')!='extra_mapping_slots':continue
    from app.crossover.mapping import compile_mapping, recover_extra_slots

    proposal=repair.get('proposal_at_recovery') or next(row for row in result['proposals'] if row['draft_id']==repair['draft_id'])
    if (proposal['draft_id'],proposal['native_id'])!=(repair['draft_id'],repair['native_id']):
        raise SystemExit('Mapping slot recovery scope mismatch')
    native=next(row for row in result['native_mechanisms'] if row['native_id']==repair['native_id'])
    initial={**proposal}
    for key in ('entity_choices','relation_choices'):
        if proposal[key].keys() & repair['discarded'][key].keys():raise SystemExit('Mapping slot overlap')
        initial[key]={**proposal[key],**repair['discarded'][key]}
    raw=compile_mapping(native,initial)
    if (digest(raw)!=repair['before_sha256'] or digest(proposal)!=repair['after_sha256']
        or digest(recover_extra_slots(native,raw))!=digest(proposal)):
        raise SystemExit('Mapping slot recovery mismatch')
negative_count=0
if asset.get('negative_state_key'):
    if digest(asset['negative_findings'])!=asset['negative_state_key']:raise SystemExit('Negative evidence snapshot mismatch')
    for finding in asset['negative_findings']:
        body={key:value for key,value in finding.items() if key not in ('id','sha256','created','tag','evidence_eligible')}
        if digest(body)!=finding['sha256']:raise SystemExit('Negative evidence record mismatch')
        if finding['kind']=='trial':
            receipt=next((trial for trial in asset.get('trials',[]) if trial['id']==finding['trial_id']),None)
            evidence=finding['evidence']
            if (not receipt or not receipt.get('result') or receipt['record_sha256']!=evidence['result_sha256'] or
                receipt['result']['admission_sha256']!=evidence['admission_sha256'] or
                receipt['result']['data_sha256']!=evidence['dataset_sha256'] or
                receipt['admission']['setup']['study_sha256']!=evidence['plan_sha256'] or
                receipt['result']['analysis']['outcome']!=finding['outcome'] or
                receipt['result']['analysis']['comparisons']!=finding['trial_comparisons']):
                raise SystemExit('Negative trial reference mismatch')
        negative_count+=1
if result.get('discovery_version') in ('source_first_v3_batched','source_first_v4_compiled'):
    from app.crossover.judgment import review_native
    for native in result['native_mechanisms']+result['reference_mechanisms']:
        if digest(review_native(native,asset['sources'],result['target_profile']))!=digest(native['qualification']):
            raise SystemExit('Native judgment mismatch: '+native['native_id'])
        native_count+=1
    for rejected in result['rejected']:
        if rejected.get('error_kind') not in ('mapping_format','mapping_incomplete','semantic_type','evidence_or_structure'):continue
        proposal=rejected['proposal'];native=next((n for n in result['native_mechanisms'] if n['native_id']==proposal['native_id']),None)
        challenge=next((c for c in result['challenges'] if c['draft_id']==proposal['draft_id']),None)
        actual=review(proposal,asset['sources'],challenge,native,result['target_profile'])
        if actual['accepted'] or actual['errors']!=rejected['reasons']:raise SystemExit('Rejection mismatch: '+proposal['draft_id'])
        rejected_count+=1
prerequisites_count=0
if 'app/crossover/public_requirements.py' in asset['rule_code']:
    from app.crossover.public_requirements import POLICY, assess_public_requirements

    source_index={source['id']:source for source in asset['sources']}
    natives=result.get('native_mechanisms',[])+result.get('reference_mechanisms',[])+result.get('native_rejected',[])
    records=[(native,native.get('recall_preconditions',[])) for native in natives if native.get('qualification',{}).get('accepted')]
    library=(result.get('recall') or {}).get('library') or {}
    records.extend((entry,entry['requirements']) for entry in library.get('records',[]) if entry.get('source_object'))
    for native,checks in records:
        expected=[check for check in checks if check.get('basis')==POLICY]
        if not expected:continue
        actual=assess_public_requirements(native,source_index[native['source_id']],asset['frame'])
        if digest(actual)!=digest(expected):raise SystemExit('Public prerequisite mismatch')
        prerequisites_count+=len(actual)
print(json.dumps({'integrity':'passed','judgments_replayed':len(asset['candidates']),
    'native_judgments_replayed':native_count,'rejected_judgments_replayed':rejected_count,'transfer_assessments_replayed':transfer_count,
    'joint_designs_replayed':joint_count,'trial_observations_replayed':trial_count,'prior_comparisons_replayed':increment_count,
    'public_prerequisites_replayed':prerequisites_count,'project_conditions_replayed':condition_count,
    'composition_directions_replayed':composition_direction_count,
    'negative_findings_verified':negative_count,'revisit_branch_verified':bool(branch),
    'linked_failure_reviews_verified':linked_review_count,
    'scientific_review':'not_run','experiments_executed':False,'model_calls':0},ensure_ascii=False))
