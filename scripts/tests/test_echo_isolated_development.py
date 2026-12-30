"""Generated native videos; no patient models or reserved cohort predictions."""
import ast
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import zlib

import numpy as np
import pytest
import torch
from torch import nn

from ml_training import echo_data as data,echo_development as development,echo_ef,development_run
from scripts.tests.private_artifact_guard import require_private_path


def version(rows):
    return hashlib.sha256(''.join('\t'.join(row[k] for k in data.FIELDS)+'\n' for row in sorted(rows,key=lambda r:r['entry'])).encode()).hexdigest()


@pytest.fixture
def source(tmp_path,monkeypatch):
    import cv2
    root=tmp_path/'project';videos=root/'EchoNet-Dynamic/Videos';videos.mkdir(parents=True)
    rows=[];listing=[];imported=[]
    for index,split in enumerate(['train','train','train','val','val','test','train','val']):
        name='generated'+str(index);path=videos/(name+'.mp4');frames=28 if index>=6 else 65+index
        writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'mp4v'),50.,(112,112));assert writer.isOpened()
        rng=np.random.default_rng(index)
        for frame in range(frames):
            grey=rng.integers(0,150,(112,112,1),dtype=np.uint8);writer.write(grey.repeat(3,axis=2))
        writer.release()
        ef=str(30.+index*7);edv='100.';esv=str(100.-float(ef))
        row=dict(zip(data.FIELDS,[f'EchoNet-Dynamic/Videos/{name}.mp4',str(path),'test' if split=='test' else split,name,ef,esv,edv,'50',str(frames),'112','112']))
        rows.append(row);listing.append(dict(zip(['FileName','EF','ESV','EDV','FrameHeight','FrameWidth','FPS','NumberOfFrames','Split'],[name,ef,esv,edv,'112','112','50',str(frames),split.upper()])))
    filelist=videos.parent/'FileList.csv'
    with filelist.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(listing[0]));w.writeheader();w.writerows(listing)
    trace=videos.parent/'VolumeTracings.csv'
    with trace.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['FileName','X1','Y1','X2','Y2','Frame'])
        for row in rows:
            for frame in (2,10):w.writerow([row['group_id']+'.avi',20,20,90,90,frame])
    manifest=root/'samples.csv';data.save_rows(manifest,rows)
    for path in [filelist,trace,*videos.glob('*.mp4')]:
        blob=path.read_bytes();imported.append({'entry':path.relative_to(root).as_posix(),'location':str(path),'size':str(len(blob)),'crc32':f'{zlib.crc32(blob)&0xffffffff:08x}'})
    ledger=root/'imports.csv'
    with ledger.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(imported[0]));w.writeheader();w.writerows(imported)
    for name,payload in [('model_registry/models.json',{'models':[]}),('dataset_registry/tasks.json',{'datasets':[]}),('rights_registry/resources.json',{'resources':[]}),('dataset_registry/release_context.json',{'training_purpose':'research'})]:
        path=root/name;path.parent.mkdir(exist_ok=True,parents=True);path.write_text(json.dumps(payload))
    (root/'ml_training').mkdir();(root/'ml_training/echo_data.py').write_bytes(Path(data.__file__).read_bytes())
    monkeypatch.setattr(development,'ROOT',root);monkeypatch.setattr(development_run,'ROOT',root)
    dataset={'id':'GENERATED_ECHO_CONTROL','license':{'name':'Original generated fixture; no patient data or approval record'}}
    task={'training_eligible':True,'preparation':{'sample_manifest':str(manifest),'dataset_version':version(rows)}}
    monkeypatch.setattr(echo_ef,'task_entry',lambda:(dataset,task))
    monkeypatch.setattr(development,'enforce_training_license',lambda *a,**k:{'authorized':True,'scope':'GENERATED_SOFTWARE_CONTROL_ONLY'})
    source_rows=data.source_metadata(manifest,videos.parent,version(rows));audit_dir=root/'artifacts/audit'
    audit=data.audit_sources(source_rows,manifest,videos.parent,ledger,audit_dir)
    return root,rows,task,audit_dir/'source-audit.json',audit


def args(source,name,*extra):
    return ['--development-only','--source-audit',str(source[3]),'--dataset-root',str(source[0]/'EchoNet-Dynamic'),
        '--output',str(source[0]/'artifacts'/name),'--threads','1','--epochs','2','--batch-size','2','--statistics-videos','2',*extra]


class TinyNet(nn.Module):
    def __init__(self):super().__init__();self.fc=nn.Linear(3,1)
    def forward(self,x):return self.fc(x.mean((2,3,4)))


def test_native_neural_updates_exclude_test_and_visit_partial_batch(source,monkeypatch):
    monkeypatch.setattr(development.echo,'build_network',TinyNet)
    original=development.echo.read_video;opened=[]
    def guarded(path,*a,**kw):
        assert Path(path).stem!='generated5';opened.append(Path(path).stem);return original(path,*a,**kw)
    monkeypatch.setattr(development.echo,'read_video',guarded)
    development.main(args(source,'neural','--loss','huber'))
    out=source[0]/'artifacts/neural';report=json.loads((out/'report.json').read_text())
    assert all(h['training_videos']==3 and h['batches']==2 for h in report['history'])
    assert report['excluded_serving_incompatible_development_videos']==2 and report['protected_test_videos']==1
    assert set(report['context']['training_statistics_video_ids'])<={'generated0','generated1','generated2'}
    assert set(opened)<={'generated0','generated1','generated2','generated3','generated4'}
    assert len(json.loads((out/'candidate.json').read_text())['artifacts'])==8
    assert report['test_model_predictions']==0 and not report['validation']['target_98_percent_qualified']
    assert json.loads((out/'preprocessing.json').read_text())['resizing'] is False


def test_matched_neural_epoch_recovery_is_exact(source,monkeypatch):
    monkeypatch.setattr(development.echo,'build_network',TinyNet)
    development.main(args(source,'full'))
    development.main(args(source,'part','--stop-after-epoch','1'))
    assert not (source[0]/'artifacts/part/candidate.json').exists()
    development.main(args(source,'resume','--resume-from',str(source[0]/'artifacts/part/epoch-1.pt')))
    checkpoints=[torch.load(source[0]/'artifacts'/name/'model.pt',map_location='cpu',weights_only=False) for name in ('full','resume')]
    assert all(torch.equal(checkpoints[0]['state_dict'][k],checkpoints[1]['state_dict'][k]) for k in checkpoints[0]['state_dict'])
    reports=[json.loads((source[0]/'artifacts'/name/'report.json').read_text()) for name in ('full','resume')]
    assert reports[0]['history']==reports[1]['history'] and reports[0]['validation']==reports[1]['validation']
    with pytest.raises(ValueError,match='ECHO_RESUME'):
        development.main(args(source,'mismatch','--resume-from',str(source[0]/'artifacts/part/epoch-1.pt'),'--loss','huber'))


def test_motion_model_has_training_only_scaling_and_no_video_decoding(source,monkeypatch):
    monkeypatch.setattr(development.echo,'read_video',lambda *a:pytest.fail('Cached feature fitting must not decode videos'))
    development.main(args(source,'motion','--algorithm','motion_ridge'))
    out=source[0]/'artifacts/motion';report=json.loads((out/'report.json').read_text());comp=json.loads((out/'comparisons.json').read_text())
    assert len(comp['candidates'])==7 and not comp['test_used']
    assert report['validation']['n']==2 and report['test_feature_rows']==0
    with np.load(source[4]['development_features']) as f:
        training=f['features'][:3].astype(np.float64)
    with np.load(out/'model.npz') as f:assert np.allclose(f['feature_mean'],training.mean(0))
    assert len(json.loads((out/'candidate.json').read_text())['artifacts'])==8
    assert list(csv.DictReader((out/'predictions-validation.csv').open()))[0]['group_id']=='generated3'


def test_prepare_never_decodes_or_fits(source,monkeypatch):
    monkeypatch.setattr(development.echo,'read_video',lambda *a:pytest.fail('No decode during preparation'))
    monkeypatch.setattr(development.echo,'build_network',lambda:pytest.fail('No network during preparation'))
    monkeypatch.setattr(development,'motion_fit',lambda *a:pytest.fail('No ridge during preparation'))
    development.main(args(source,'prepare','--prepare-only'))
    receipt=json.loads((source[0]/'artifacts/prepare/preparation.json').read_text())
    assert receipt['source_videos_decoded_during_preparation']==receipt['medical_models_constructed']==0


def test_denied_license_precedes_metadata_and_model_work(source,monkeypatch):
    from ml_training.volumetric_manifest import LicenseAuthorizationError
    def denied(*a,**k):raise LicenseAuthorizationError('Existing permission unavailable')
    monkeypatch.setattr(development,'enforce_training_license',denied)
    monkeypatch.setattr(development,'source_metadata',lambda *a:pytest.fail('Rights must precede source review'))
    with pytest.raises(LicenseAuthorizationError):development.main(args(source,'denied'))
    assert not (source[0]/'artifacts/denied').exists()


def test_all_test_rows_survive_caps_and_serving_exclusions(source):
    development.main(args(source,'capped','--prepare-only','--max-train-videos','1','--max-val-videos','1'))
    out=source[0]/'artifacts/capped';view=list(csv.DictReader((out/'split-manifest.csv').open()))
    assert [r for r in view if r['split']=='test']==[r for r in source[1] if r['split']=='test']
    assert Counter(r['split'] for r in view)=={'train':1,'val':1,'test':1}
    assert len({r['group_id'] for r in view})==3


def test_source_and_feature_changes_block_fitting(source):
    cache=Path(source[4]['development_features']);cache.write_bytes(cache.read_bytes()+b'tamper')
    with pytest.raises(ValueError,match='FEATURE_CACHE_CHANGED'):development.main(args(source,'changed','--algorithm','motion_ridge'))
    assert not (source[0]/'artifacts/changed').exists()


def test_postfit_source_change_never_finalizes_candidate(source,monkeypatch):
    original=development.motion_fit
    def changed(*a):
        result=original(*a);path=source[0]/'model_registry/models.json';path.write_text(path.read_text()+'\n');return result
    monkeypatch.setattr(development,'motion_fit',changed)
    with pytest.raises(ValueError,match='PROTECTED_ECHO_ARTIFACT_CHANGED'):development.main(args(source,'postchanged','--algorithm','motion_ridge'))
    assert not (source[0]/'artifacts/postchanged/candidate.json').exists()


def test_motion_features_are_label_free_and_finite():
    frames=np.random.default_rng(12).integers(0,256,(65,112,112,3),dtype=np.uint8)
    vector=data.motion_features(frames)
    assert vector.shape==(196,) and np.isfinite(vector).all()
    assert data.motion_features(np.zeros_like(frames)).tolist()==[0.]*196


def test_regression_does_not_clip_or_claim_classification_accuracy():
    m=development.regression_metrics(np.array([25.,60.,90.]),np.array([-5.,65.,110.]))
    assert m['mae']==pytest.approx(55/3) and m['predictions_outside_0_100']==2 and not m['predictions_clipped']
    assert m['reduced_ef_secondary']['sensitivity']==1 and not m['target_98_percent_qualified'] and 'accuracy' not in m
    with pytest.raises(ValueError,match='FINITE_MATCHED'):development.regression_metrics([10],[float('nan')])


def test_historical_helpers_remain_identical():
    root=Path(echo_ef.__file__).resolve().parents[1]
    definitions=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    backup=root/'artifacts/development-2026-11-18/echo-ef-before-isolation.py'
    require_private_path(backup)  # artifacts/ stays out of the public repository
    old=definitions(backup);new=definitions(Path(echo_ef.__file__))
    assert len(old)==7 and all(old[k]==new[k] for k in old if k!='main')


def test_complete_source_audit_resumes_without_redecoding_verified_videos(source,monkeypatch):
    root,rows,task,_,_=source;out=root/'artifacts/recovery'
    manifest=Path(task['preparation']['sample_manifest'])
    partial=data.audit_sources(rows,manifest,root/'EchoNet-Dynamic',root/'imports.csv',out,stop_after_records=2)
    assert partial=={'status':'CONTROLLED_AUDIT_INTERRUPTION','processed':2}
    assert len(list((out/'receipts').glob('*.json')))==2 and not (out/'source-audit.json').exists()
    before={p.name:p.read_bytes() for p in (out/'receipts').glob('*.json')}
    original=data.echo.read_video
    def guarded(path,*a,**k):
        assert Path(path).stem not in {'generated0','generated1'}
        return original(path,*a,**k)
    monkeypatch.setattr(data.echo,'read_video',guarded)
    report=data.audit_sources(rows,manifest,root/'EchoNet-Dynamic',root/'imports.csv',out,resume=True)
    assert report['statuses']=={'DECODED':8}
    assert all((out/'receipts'/name).read_bytes()==blob for name,blob in before.items())
    assert data.verify_audit(out/'source-audit.json',rows,manifest)['feature_rows']==5


def test_modified_audit_receipt_is_not_reused(source):
    root,rows,task,_,_=source;out=root/'artifacts/modified-recovery';manifest=Path(task['preparation']['sample_manifest'])
    data.audit_sources(rows,manifest,root/'EchoNet-Dynamic',root/'imports.csv',out,stop_after_records=1)
    path=out/'receipts/00000.json';receipt=json.loads(path.read_text());receipt['record']['physical_rgb_sha256']='0'*64;path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError,match='RECEIPT_CHANGED'):data.audit_sources(rows,manifest,root/'EchoNet-Dynamic',root/'imports.csv',out,resume=True)


def test_orphan_trace_references_are_review_findings_without_guessed_binding(source):
    root=source[0]
    with (root/'EchoNet-Dynamic/VolumeTracings.csv').open('a',newline='') as f:
        csv.writer(f).writerow(['unlisted-video.avi',10,10,90,90,5])
    review=data.tracing_review(root/'EchoNet-Dynamic',source[1])
    assert review['orphaned_trace_rows']==1 and review['orphaned_trace_video_ids']=={'unlisted-video':1}
    assert review['independent_annotation_adjudication'] is False


def changed_source_metadata(source,indices,change):
    root,rows,task,_,_=source
    for index in indices:
        if change=='geometry':rows[index].update(height='768',width='1024')
        else:rows[index]['fps']='60'
    listing=list(csv.DictReader((root/'EchoNet-Dynamic/FileList.csv').open()))
    for index in indices:
        if change=='geometry':listing[index].update(FrameHeight='768',FrameWidth='1024')
        else:listing[index]['FPS']='60'
    table=root/'EchoNet-Dynamic/FileList.csv'
    with table.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(listing[0]));w.writeheader();w.writerows(listing)
    manifest=Path(task['preparation']['sample_manifest'])
    with manifest.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=data.FIELDS);w.writeheader();w.writerows(rows)
    task['preparation']['dataset_version']=version(rows)
    ledger=list(csv.DictReader((root/'imports.csv').open()))
    for entry in ledger:
        if Path(entry['location'])==table:
            blob=table.read_bytes();entry.update(size=str(len(blob)),crc32=f'{zlib.crc32(blob)&0xffffffff:08x}')
    with (root/'imports.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(ledger[0]));w.writeheader();w.writerows(ledger)
    out=root/('artifacts/changed-source-'+change)
    data.audit_sources(rows,manifest,root/'EchoNet-Dynamic',root/'imports.csv',out)
    return out/'source-audit.json'


def test_explicit_geometry_quarantine_preserves_failed_evidence_and_all_test_rows(source):
    from ml_training.echo_source_review import build_review
    audit=changed_source_metadata(source,[0,5],'geometry')
    review_dir=source[0]/'artifacts/source-review';manifest=Path(source[2]['preparation']['sample_manifest'])
    review=build_review(audit,source[1],manifest,review_dir)
    assert review['original_status_counts_preserved']=={'FAILED':2,'DECODED':6}
    assert review['excluded_development_video_ids']==['generated0'] and review['test_rows_dropped']==0
    with pytest.raises(ValueError,match='COMPLETE_CURRENT'):
        development.main(args(source,'raw','--source-audit',str(audit),'--algorithm','motion_ridge'))
    development.main(args(source,'reviewed','--source-audit',str(audit),'--source-review',str(review_dir/'source-review.json'),'--algorithm','motion_ridge'))
    out=source[0]/'artifacts/reviewed';view=list(csv.DictReader((out/'split-manifest.csv').open()))
    assert [r for r in view if r['split']=='test']==[r for r in source[1] if r['split']=='test']
    report=json.loads((out/'report.json').read_text())
    assert report['source_geometry_and_copy_review']['original_failed_source_statuses_preserved']=={'FAILED':2,'DECODED':6}
    assert report['selected_split_counts']=={'train':2,'val':2} and report['test_model_predictions']==0


def test_source_review_does_not_waive_other_video_failures(source):
    from ml_training.echo_source_review import build_review
    audit=changed_source_metadata(source,[0],'fps')
    with pytest.raises(ValueError,match='UNSUPPORTED_SOURCE_FAILURE'):
        build_review(audit,source[1],Path(source[2]['preparation']['sample_manifest']),source[0]/'artifacts/not-waived')


def test_audit_compatibility_allows_only_annotation_summary_changes(source):
    from ml_training.echo_source_review import source_context
    audit=json.loads(source[3].read_text());path=source[0]/'old-auditor.py'
    text=Path(data.__file__).read_text();old=text.replace("'videos_with_tracings':sum(bool(v) for v in frames.values())","'videos_with_tracings':len(frames)")
    assert old!=text;path.write_text(old)
    audit['source_code_sha256']=hashlib.sha256(path.read_bytes()).hexdigest();source[3].write_text(json.dumps(audit))
    source_context(source[3],source[1],Path(source[2]['preparation']['sample_manifest']),path)
    path.write_text(old.replace('motion/(means+.01)','motion/(means+.02)'))
    audit['source_code_sha256']=hashlib.sha256(path.read_bytes()).hexdigest();source[3].write_text(json.dumps(audit))
    with pytest.raises(ValueError,match='CORE_CHANGED'):
        source_context(source[3],source[1],Path(source[2]['preparation']['sample_manifest']),path)


@pytest.mark.parametrize('extra',[('--device','cuda'),('--initialization','kinetics400')])
def test_gpu_or_pretrained_arm_requires_an_approved_protocol(source,extra):
    """V9 arms (CUDA training, Kinetics initialisation) run only under a bound protocol (11 December 2026)."""
    with pytest.raises(ValueError,match='V9_ARM_REQUIRES_APPROVED_PROTOCOL'):development.main(args(source,'arm',*extra))


def test_kinetics_initialisation_keeps_the_serving_head():
    from backend.app.services import echo_inference as echo
    model=echo.build_network();own={k:v.clone() for k,v in model.state_dict().items() if k.startswith('fc.')}
    import unittest.mock as um
    fake={k:(v+1 if not k.startswith('fc.') else v) for k,v in model.state_dict().items()}
    fake['fc.weight']=__import__('torch').zeros(400,512);fake['fc.bias']=__import__('torch').zeros(400)
    with um.patch('torchvision.models.video.R2Plus1D_18_Weights') as weights:
        weights.KINETICS400_V1.get_state_dict.return_value=fake
        state=development.kinetics_initial_state(model)
    model.load_state_dict(state,strict=True)
    assert all((model.state_dict()[k]==v).all() for k,v in own.items())
