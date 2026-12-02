"""Explicit source-geometry quarantine; never relabel or rewrite source evidence."""
from __future__ import annotations
from collections import Counter,defaultdict
import ast
import csv
import hashlib
import json
from pathlib import Path

from backend.app.services import echo_inference as echo
from ml_training import echo_data
from ml_training.common import sha256_file


def source_context(audit_path,rows,manifest,auditor_snapshot=None):
    audit=json.loads(Path(audit_path).read_text(encoding='utf-8'))
    source_matches=audit['source_code_sha256']==sha256_file(Path(echo_data.__file__))
    if not source_matches and auditor_snapshot:
        snapshot=Path(auditor_snapshot)
        if sha256_file(snapshot)!=audit['source_code_sha256']:raise ValueError('EXACT_ECHO_AUDITOR_SNAPSHOT_REQUIRED')
        # This compatibility rule permits only changes inside the annotation
        # summary helper; all decoding, row/byte identity, feature computation,
        # constants and audit/recovery logic must remain AST-identical.
        def core(path):
            tree=ast.parse(path.read_text(encoding='utf-8'))
            tree.body=[n for n in tree.body if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) or n.name!='tracing_review']
            return ast.dump(tree,include_attributes=False)
        if core(snapshot)!=core(Path(echo_data.__file__)):raise ValueError('ECHO_AUDITOR_CORE_CHANGED_REQUIRES_NEW_SOURCE_AUDIT')
        source_matches=True
    if (audit.get('schema_version')!='medtwin.echo-source-audit.v1' or len(audit['records'])!=len(rows)
        or sum(audit['statuses'].values())!=len(rows) or audit['manifest_sha256']!=sha256_file(manifest)
        or not source_matches or audit['reader_sha256']!=sha256_file(Path(echo.__file__))):
        raise ValueError('COMPLETE_SOURCE_BOUND_ECHO_REVIEW_REQUIRED')
    root=Path(audit['dataset_root'])
    if sha256_file(Path(audit['import_manifest']))!=audit['import_manifest_sha256']:raise ValueError('ECHO_IMPORT_LEDGER_CHANGED')
    for name,proof in audit['metadata'].items():
        if echo_data.file_proof(root/name)!=proof:raise ValueError('ECHO_SOURCE_METADATA_CHANGED')
    if audit['test_feature_rows']!=0 or sha256_file(Path(audit['development_features']))!=audit['development_features_sha256']:
        raise ValueError('ECHO_FEATURE_CACHE_CHANGED_OR_TEST_FEATURES_PRESENT')
    return audit


def build_review(audit_path,rows,manifest,output,*,auditor_snapshot=None):
    audit=source_context(audit_path,rows,manifest,auditor_snapshot)
    with Path(audit['import_manifest']).open(newline='',encoding='utf-8') as handle:ledger={str(Path(r['location']).resolve()):r for r in csv.DictReader(handle)}
    records=[];unbound=[];hashes=defaultdict(list)
    for row,original in zip(rows,audit['records']):
        if any(row[k]!=original[k] for k in ('group_id','path','split')):raise ValueError('ECHO_REVIEW_RECORD_IDENTITY_MISMATCH')
        proof=echo_data.file_proof(Path(row['path']));declared=ledger[str(Path(row['path']).resolve())]
        if proof['bytes']!=int(declared['size']) or proof['crc32']!=declared['crc32'].lower():raise ValueError('ECHO_IMPORTED_VIDEO_CHANGED')
        if original['status']=='DECODED':
            if proof!=original['source']:raise ValueError('ECHO_VIDEO_CHANGED_AFTER_AUDIT')
            record=dict(original)
        elif (original['status']=='FAILED' and original.get('error')=='DECODED_VIDEO_METADATA_MISMATCH'
              and (int(row['height']),int(row['width']))!=(112,112)):
            video=echo.read_video(Path(row['path']))
            if (video.frames.shape[1:3]!=(112,112) or video.source_frames!=int(row['frames']) or abs(video.fps-float(row['fps']))>.001):
                raise ValueError('ONLY_EXPLICIT_SOURCE_GEOMETRY_QUARANTINE_IS_SUPPORTED')
            hasher=hashlib.sha256(b'medtwin-echonet-complete-rgb-v1\0'+str(video.frames.shape).encode());hasher.update(video.frames)
            record={**original,'source':proof,'physical_rgb_sha256':hasher.hexdigest(),
                'review_state':'QUARANTINED_SOURCE_GEOMETRY_MISMATCH','serving_gate':'REFUSED_SOURCE_REFERENCE_MISMATCH',
                'declared_source_size':[int(row['height']),int(row['width'])],'actual_decoded_size':[112,112],
                'actual_frames':video.source_frames,'actual_fps':video.fps,'reviewer':None,'decision':None,
                'reference_labels_or_source_metadata_corrected':False}
            unbound.append(row['group_id'])
        else:raise ValueError('UNSUPPORTED_SOURCE_FAILURE_CANNOT_BE_WAIVED')
        records.append(record);hashes[record['physical_rgb_sha256']].append(row)
    excluded={r['group_id'] for r in rows if r['group_id'] in unbound and r['split']!='test'}
    copy_groups=[]
    priority={'train':0,'val':1,'test':2}
    for digest,members in hashes.items():
        if len(members)<2:continue
        copy_groups.append({'physical_rgb_sha256':digest,'members':[{k:r[k] for k in ('group_id','split')} for r in members]})
        if len({r['split'] for r in members})>1:
            highest=max(priority[r['split']] for r in members)
            excluded.update(r['group_id'] for r in members if priority[r['split']]<highest)
    payload={'schema_version':'medtwin.echo-source-review.v1','audit_path':str(Path(audit_path).resolve()),'audit_sha256':sha256_file(audit_path),
        'auditor_snapshot':None if not auditor_snapshot else str(Path(auditor_snapshot).resolve()),
        'auditor_snapshot_sha256':None if not auditor_snapshot else sha256_file(Path(auditor_snapshot)),
        'current_tracing_summary':echo_data.tracing_review(Path(audit['dataset_root']),rows),
        'source_code_sha256':sha256_file(Path(__file__)),'records':records,'source_rows':len(rows),
        'source_geometry_mismatch_video_ids':unbound,'excluded_development_video_ids':sorted(excluded),
        'physical_copy_groups':copy_groups,'test_rows_dropped':0,'test_labels_used_for_exclusions':False,
        'policy':'Exclude unbound geometry from development; exact-copy components keep test before validation before training. Preserve every original test row.',
        'original_status_counts_preserved':audit['statuses'],'source_targets_changed':False,'source_files_changed':False,
        'independent_patient_identity_or_annotation_adjudication':False,'clinical_validation':False,'models_promoted':0}
    output.mkdir(parents=True,exist_ok=False)
    with (output/'source-review.json').open('x',encoding='utf-8') as handle:json.dump(payload,handle,indent=2,allow_nan=False);handle.write('\n')
    return payload


def verify_review(path,rows,manifest,audit_path):
    review=json.loads(Path(path).read_text(encoding='utf-8'));audit=source_context(audit_path,rows,manifest,review.get('auditor_snapshot'))
    if review.get('auditor_snapshot') and sha256_file(Path(review['auditor_snapshot']))!=review['auditor_snapshot_sha256']:raise ValueError('EXACT_ECHO_AUDITOR_SNAPSHOT_REQUIRED')
    if (review.get('schema_version')!='medtwin.echo-source-review.v1' or review['source_code_sha256']!=sha256_file(Path(__file__))
        or review['audit_sha256']!=sha256_file(audit_path) or review['test_rows_dropped']!=0 or review['test_labels_used_for_exclusions'] is not False
        or len(review['records'])!=len(rows)):
        raise ValueError('EXPLICIT_SOURCE_BOUND_ECHO_QUARANTINE_REQUIRED')
    unbound=set()
    for row,original,record in zip(rows,audit['records'],review['records']):
        if any(row[k]!=record[k] or row[k]!=original[k] for k in ('group_id','path','split')):raise ValueError('ECHO_REVIEW_RECORD_IDENTITY_MISMATCH')
        if echo_data.file_proof(Path(row['path']))!=record['source']:raise ValueError('ECHO_REVIEW_SOURCE_BYTES_CHANGED')
        if original['status']=='DECODED':
            if record!=original:raise ValueError('ECHO_REVIEW_CANNOT_REWRITE_SUCCESSFUL_AUDIT_RECORD')
        else:
            if (original.get('error')!='DECODED_VIDEO_METADATA_MISMATCH' or record.get('review_state')!='QUARANTINED_SOURCE_GEOMETRY_MISMATCH'
                or (int(row['height']),int(row['width']))==(112,112) or record['actual_decoded_size']!=[112,112]
                or record['actual_frames']!=int(row['frames']) or abs(record['actual_fps']-float(row['fps']))>.001
                or record.get('reference_labels_or_source_metadata_corrected') is not False):
                raise ValueError('UNSUPPORTED_SOURCE_FAILURE_CANNOT_BE_WAIVED')
            unbound.add(row['group_id'])
    if unbound!=set(review['source_geometry_mismatch_video_ids']):raise ValueError('EXACT_GEOMETRY_QUARANTINE_REQUIRED')
    required={r['group_id'] for r in rows if r['group_id'] in unbound and r['split']!='test'}
    groups=defaultdict(list)
    for record in review['records']:groups[record['physical_rgb_sha256']].append(record)
    priority={'train':0,'val':1,'test':2}
    for members in groups.values():
        highest=max(priority[r['split']] for r in members)
        required.update(r['group_id'] for r in members if priority[r['split']]<highest)
    if required!=set(review['excluded_development_video_ids']):raise ValueError('EXACT_SOURCE_COPY_EXCLUSION_POLICY_REQUIRED')
    # Preserve original failed statuses and cache identity; only the reviewed view can fit.
    return {**audit,'records':review['records'],'source_review_path':str(Path(path).resolve()),'source_review_sha256':sha256_file(path),
        'excluded_source_reference_video_ids':review['excluded_development_video_ids']}
