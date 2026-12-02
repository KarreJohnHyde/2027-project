"""Full EchoNet source receipts, tracing structure and development-only features."""
from __future__ import annotations
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import uuid
import zlib

import numpy as np

from backend.app.services import echo_inference as echo
from ml_training.common import ROOT, sha256_file

FIELDS = ['entry','path','split','group_id','ef','esv','edv','fps','frames','height','width']
FEATURE_VERSION = 'echonet-native-tile-intensity-temporal-motion-v1'


def source_metadata(manifest: Path, root: Path, expected_version: str):
    with manifest.open(newline='', encoding='utf-8') as handle: rows=list(csv.DictReader(handle))
    with (root/'FileList.csv').open(newline='',encoding='utf-8') as handle: listing=list(csv.DictReader(handle))
    by_id={row['FileName']:row for row in listing}
    if len(by_id)!=len(listing) or len(rows)!=len(listing) or set(by_id)!={row['group_id'] for row in rows}:
        raise ValueError('COMPLETE_UNIQUE_ECHONET_SOURCE_JOIN_REQUIRED')
    digest=hashlib.sha256();paths=set();groups=set()
    for row in sorted(rows,key=lambda r:r['entry']):
        digest.update(('\t'.join(row.get(k,'') for k in FIELDS)+'\n').encode())
        path=Path(row['path']).resolve(); source=by_id[row['group_id']]
        if not path.is_relative_to((root/'Videos').resolve()) or path.stem!=row['group_id'] or path.suffix.lower() not in echo.VIDEO_SUFFIXES:
            raise ValueError('CONTAINED_SOURCE_VIDEO_REQUIRED')
        if str(path) in paths or row['group_id'] in groups:raise ValueError('UNIQUE_VIDEO_AND_SOURCE_GROUP_REQUIRED')
        paths.add(str(path));groups.add(row['group_id'])
        if row['split']!={'TRAIN':'train','VAL':'val','TEST':'test'}.get(source['Split'].strip().upper()):raise ValueError('PUBLISHER_ECHO_SPLIT_CHANGED')
        for field,column in [('ef','EF'),('esv','ESV'),('edv','EDV'),('fps','FPS'),('frames','NumberOfFrames'),('height','FrameHeight'),('width','FrameWidth')]:
            value=float(row[field])
            if not math.isfinite(value) or value!=float(source[column]):raise ValueError('EXACT_FINITE_SOURCE_ECHO_VALUES_REQUIRED')
        if not 0<=float(row['ef'])<=100 or not 0<=float(row['esv'])<=float(row['edv']) or float(row['edv'])<=0:
            raise ValueError('VALID_SOURCE_EF_VOLUME_RANGE_REQUIRED')
        if any(float(row[k])<=0 or (k!='fps' and not float(row[k]).is_integer()) for k in ('fps','frames','height','width')):
            raise ValueError('POSITIVE_NATIVE_VIDEO_METADATA_REQUIRED')
        if abs(float(row['ef'])-100*(1-float(row['esv'])/float(row['edv'])))>1e-4:raise ValueError('SOURCE_EF_VOLUME_INCONSISTENCY')
    if digest.hexdigest()!=expected_version:raise ValueError('CANONICAL_ECHONET_MANIFEST_VERSION_MISMATCH')
    if set(row['split'] for row in rows)!={'train','val','test'}:raise ValueError('COMPLETE_ECHO_PARTITIONS_REQUIRED')
    return rows


def tracing_review(root: Path, rows):
    by_id={r['group_id']:r for r in rows};frames=defaultdict(Counter);bad=Counter();line_count=0;orphans=Counter()
    with (root/'VolumeTracings.csv').open(newline='',encoding='utf-8') as handle:
        for row in csv.DictReader(handle):
            line_count+=1;group=Path(row['FileName']).stem
            if group not in by_id:orphans[group]+=1;continue
            index=float(row['Frame']);coordinates=[float(row[k]) for k in ('X1','Y1','X2','Y2')]
            if not index.is_integer() or not np.isfinite(coordinates).all():raise ValueError('FINITE_TRACING_COORDINATES_AND_FRAME_REQUIRED')
            frames[group][int(index)]+=1
            if not 0<=index<int(by_id[group]['frames']):bad['frame_index_outside_source']+=1
            if any(not 0<=value<=112 for value in coordinates):bad['coordinate_rows_outside_112_bounds']+=1
    findings=[]
    for row in rows:
        group=row['group_id'];entry={'group_id':group,'split':row['split'],'annotated_frames':dict(frames[group]),'reviewer':None,'decision':None,'status':'UNREVIEWED'}
        if len(frames[group])!=2:entry['issue']='EXPECTED_TWO_TRACED_FRAMES';findings.append(entry)
    return {'source_rows':line_count,'videos_with_tracings':sum(bool(v) for v in frames.values()),'annotated_frames_per_video':dict(Counter(len(v) for v in frames.values())),
        'findings':findings,'orphaned_trace_rows':sum(orphans.values()),'orphaned_trace_video_ids':dict(orphans),
        'aggregate_coordinate_and_frame_flags':dict(bad),'independent_annotation_adjudication':False,
        'tracings_used_for_ef_predictor_features':False}


def motion_features(frames):
    """No reference EF/volume/tracing input; no fitting and no video resizing."""
    if frames.ndim!=4 or frames.shape[1:]!=(112,112,3) or frames.dtype!=np.uint8 or len(frames)<2:
        raise ValueError('NATIVE_RGB_VIDEO_REQUIRED_FOR_MOTION_FEATURES')
    # 7x7 fixed tiles average native 16x16 pixels, never use labels or tracings.
    tiles=frames.reshape(len(frames),7,16,7,16,3).mean((2,4,5),dtype=np.float32).reshape(len(frames),49)/255.
    means=tiles.mean(0);variation=tiles.std(0);motion=np.abs(np.diff(tiles,axis=0)).mean(0)
    ratio=motion/(means+.01)
    result=np.concatenate([means,variation,motion,ratio]).astype(np.float32)
    if result.shape!=(196,) or not np.isfinite(result).all():raise ValueError('FINITE_ECHO_MOTION_FEATURES_REQUIRED')
    return result


def file_proof(path: Path):
    digest=hashlib.sha256();crc=0;size=0
    with path.open('rb') as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b''):
            digest.update(chunk);crc=zlib.crc32(chunk,crc);size+=len(chunk)
    return {'sha256':digest.hexdigest(),'crc32':f'{crc&0xffffffff:08x}','bytes':size}


def audit_sources(rows, manifest: Path, root: Path, import_manifest: Path, output: Path, *, resume=False, stop_after_records=0):
    if resume:
        if not output.is_dir() or (output/'source-audit.json').exists():raise ValueError('INCOMPLETE_ECHO_AUDIT_DIRECTORY_REQUIRED')
    else:output.mkdir(parents=True,exist_ok=False)
    with import_manifest.open(newline='',encoding='utf-8') as handle:imports=list(csv.DictReader(handle))
    imports_by_path={str(Path(r['location']).resolve()):r for r in imports}
    if len(imports_by_path)!=len(imports):raise ValueError('UNIQUE_ARCHIVE_IMPORT_PATHS_REQUIRED')
    metadata={}
    for name in ('FileList.csv','VolumeTracings.csv'):
        path=root/name;proof=file_proof(path);declared=imports_by_path[str(path.resolve())]
        if proof['bytes']!=int(declared['size']) or proof['crc32']!=declared['crc32'].lower():raise ValueError('ECHO_IMPORTED_METADATA_CHANGED')
        metadata[name]=proof
    fps=[float(r['fps']) for r in rows if r['split']=='train']
    envelope={'size':[112,112],'fps_range':[min(fps),max(fps)],'min_frames':echo.needed_frames(),'max_coloured_pixel_fraction':.05,'development_split':'train'}
    identity={'manifest_sha256':sha256_file(manifest),'dataset_root':str(root.resolve()),'import_manifest_sha256':sha256_file(import_manifest),
        'metadata':metadata,'source_code_sha256':sha256_file(Path(__file__)),'reader_sha256':sha256_file(Path(echo.__file__)),'feature_version':FEATURE_VERSION}
    identity_path=output/'audit-identity.json'
    if resume:
        if json.loads(identity_path.read_text(encoding='utf-8'))!=identity:raise ValueError('MATCHED_ECHO_AUDIT_RECOVERY_IDENTITY_REQUIRED')
    else:
        with identity_path.open('x',encoding='utf-8') as handle:json.dump(identity,handle,indent=2);handle.write('\n')
        (output/'receipts').mkdir()
    identity_hash=sha256_file(identity_path)
    records=[];raw=defaultdict(list);pixels=defaultdict(list);features=[];feature_ids=[]
    for index,row in enumerate(rows):
        path=Path(row['path']);record={k:row[k] for k in ('group_id','path','split')}
        receipt_path=output/'receipts'/(str(index).zfill(5)+'.json')
        if receipt_path.exists():
            saved=json.loads(receipt_path.read_text(encoding='utf-8'));record=saved['record']
            if (saved['audit_identity_sha256']!=identity_hash or any(record[k]!=row[k] for k in ('group_id','path','split'))
                    or record['status']!='DECODED' or file_proof(path)!=record['source']):raise ValueError('CURRENT_SOURCE_MATCHED_ECHO_RECORD_RECEIPT_REQUIRED')
            if saved['record_sha256']!=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest():raise ValueError('ECHO_RECORD_RECEIPT_CHANGED')
            raw[record['source']['sha256']].append(record);pixels[record['physical_rgb_sha256']].append(record)
            if record.get('development_motion_features') is not None:
                if row['split']=='test':raise ValueError('TEST_FEATURE_RECEIPT_REFUSED')
                features.append(np.asarray(record['development_motion_features'],dtype=np.float32));feature_ids.append(row['group_id'])
            records.append(record)
            if stop_after_records and len(records)>=stop_after_records:return {'status':'CONTROLLED_AUDIT_INTERRUPTION','processed':len(records)}
            continue
        try:
            proof=file_proof(path);declared=imports_by_path[str(path.resolve())]
            if proof['bytes']!=int(declared['size']) or proof['crc32']!=declared['crc32'].lower():raise ValueError('ECHO_IMPORTED_VIDEO_CHANGED')
            video=echo.read_video(path)
            if video.source_frames!=int(row['frames']) or abs(video.fps-float(row['fps']))>.001 or list(video.frames.shape[1:3])!=[int(row['height']),int(row['width'])]:
                raise ValueError('DECODED_VIDEO_METADATA_MISMATCH')
            pixel_hasher=hashlib.sha256(b'medtwin-echonet-complete-rgb-v1\0'+str(video.frames.shape).encode());pixel_hasher.update(video.frames);pixel=pixel_hasher.hexdigest()
            record.update(status='DECODED',source=proof,physical_rgb_sha256=pixel,frames=video.source_frames,fps=video.fps)
            try:record['serving_facts']=echo.check_video(video,envelope);record['serving_gate']='ACCEPTED'
            except echo.EchoInputError as exc:record.update(serving_gate='REFUSED',serving_refusal=str(exc))
            raw[proof['sha256']].append(record);pixels[pixel].append(record)
            if row['split'] in {'train','val'} and record['serving_gate']=='ACCEPTED':
                vector=motion_features(video.frames);record['development_motion_features']=vector.tolist();features.append(vector);feature_ids.append(row['group_id'])
        except (OSError,ValueError,KeyError,echo.EchoInputError) as exc:record.update(status='FAILED',error_type=type(exc).__name__,error=str(exc))
        receipt={'audit_identity_sha256':identity_hash,'record':record,'record_sha256':hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
        temporary=receipt_path.with_name(receipt_path.name+'.'+uuid.uuid4().hex+'.tmp')
        with temporary.open('x',encoding='utf-8') as handle:json.dump(receipt,handle,allow_nan=False);handle.write('\n')
        os.replace(temporary,receipt_path)
        records.append(record)
        if (index+1)%250==0:print(json.dumps({'event':'echo_source_audit','processed':index+1,'records':len(rows),'statuses':dict(Counter(r['status'] for r in records))}),flush=True)
        if stop_after_records and len(records)>=stop_after_records:return {'status':'CONTROLLED_AUDIT_INTERRUPTION','processed':len(records)}
    def duplicates(groups):return [{'sha256':key,'records':[{k:r[k] for k in ('group_id','split','path')} for r in values],
        'crosses_splits':len({r['split'] for r in values})>1} for key,values in groups.items() if len(values)>1]
    features_path=output/'development-motion-features.npz'
    with features_path.open('xb') as handle:np.savez_compressed(handle,features=np.asarray(features,dtype=np.float32),group_ids=np.asarray(feature_ids,dtype=str))
    report={'schema_version':'medtwin.echo-source-audit.v1','records':records,'statuses':dict(Counter(r['status'] for r in records)),
        'manifest':str(manifest.resolve()),'manifest_sha256':sha256_file(manifest),'dataset_root':str(root.resolve()),
        'import_manifest':str(import_manifest.resolve()),'import_manifest_sha256':sha256_file(import_manifest),'metadata':metadata,
        'source_archive_physically_reverified':False,'source_archive_notice':'Imported CRC/size ledger is available; original archive was not found at its recorded project path.',
        'envelope':envelope,'raw_duplicate_sets':duplicates(raw),'pixel_duplicate_sets':duplicates(pixels),'tracing_review':tracing_review(root,rows),
        'development_features':str(features_path.resolve()),'development_features_sha256':sha256_file(features_path),'feature_version':FEATURE_VERSION,
        'feature_rows':len(features),'test_feature_rows':0,'source_code_sha256':sha256_file(Path(__file__)),
        'reader_sha256':sha256_file(Path(echo.__file__)),'audit_identity_sha256':identity_hash,
        'model_fitting_performed':False,'test_model_predictions':0,'clinical_validation':False}
    if identity['source_code_sha256']!=report['source_code_sha256'] or identity['reader_sha256']!=report['reader_sha256']:raise ValueError('ECHO_AUDITOR_SOURCE_CHANGED_DURING_REVIEW')
    with (output/'source-audit.json').open('x',encoding='utf-8') as handle:json.dump(report,handle,indent=2,allow_nan=False);handle.write('\n')
    return report


def verify_audit(path: Path,rows,manifest: Path,*,current_bytes=True):
    report=json.loads(path.read_text(encoding='utf-8'))
    if (report.get('schema_version')!='medtwin.echo-source-audit.v1' or report.get('statuses')!={'DECODED':len(rows)}
            or report['manifest_sha256']!=sha256_file(manifest) or len(report['records'])!=len(rows)
            or report['source_code_sha256']!=sha256_file(Path(__file__)) or report['reader_sha256']!=sha256_file(Path(echo.__file__))):
        raise ValueError('COMPLETE_CURRENT_SOURCE_BOUND_ECHO_AUDIT_REQUIRED')
    if any(r['crosses_splits'] for key in ('raw_duplicate_sets','pixel_duplicate_sets') for r in report[key]):raise ValueError('CROSS_SPLIT_ECHO_CONTENT_COPIES')
    root=Path(report['dataset_root'])
    for name,proof in report['metadata'].items():
        if file_proof(root/name)!=proof:raise ValueError('ECHO_SOURCE_METADATA_CHANGED')
    if sha256_file(Path(report['import_manifest']))!=report['import_manifest_sha256']:raise ValueError('ECHO_IMPORT_LEDGER_CHANGED')
    for row,record in zip(rows,report['records']):
        if any(row[k]!=record[k] for k in ('group_id','path','split')):raise ValueError('ECHO_AUDIT_ROW_IDENTITY_MISMATCH')
        if current_bytes and file_proof(Path(row['path']))!=record['source']:raise ValueError('ECHO_VIDEO_CHANGED_AFTER_AUDIT')
    if report['test_feature_rows']!=0 or sha256_file(Path(report['development_features']))!=report['development_features_sha256']:raise ValueError('ECHO_FEATURE_CACHE_CHANGED_OR_TEST_FEATURES_PRESENT')
    return report


def development_view(rows,audit):
    accepted={r['group_id'] for r in audit['records'] if r['serving_gate']=='ACCEPTED'}
    view=[dict(row) for row in rows if row['split']=='test' or row['group_id'] in accepted]
    excluded=[dict(row) for row in rows if row['split']!='test' and row['group_id'] not in accepted]
    if not all(any(r['split']==split for r in view) for split in ('train','val')):raise ValueError('NONEMPTY_ACCEPTED_ECHO_DEVELOPMENT_REQUIRED')
    return view,excluded


def save_rows(path,rows):
    with Path(path).open('x',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=FIELDS);writer.writeheader();writer.writerows(rows)
