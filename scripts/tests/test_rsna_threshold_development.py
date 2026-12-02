"""Attainable threshold selection, preserved originals and canonical-use gating."""
import csv
import itertools
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest
import torch

from ml_training import rsna_ich_operating_points as trainer
from ml_training import development_run
from ml_training.common import sha256_file


def actual_f1(y,selected):
    tp=int(np.sum((y==1)&selected)); fp=int(np.sum((y==0)&selected)); fn=int(np.sum((y==1)&~selected))
    return 2*tp/(2*tp+fp+fn)


def test_tie_group_bug_and_permutation_invariance_have_attainable_optimum():
    y=np.array([1,0,0,1]); p=np.array([.9,.9,.9,.1])
    for permutation in itertools.permutations(range(4)):
        order=np.array(permutation)
        threshold=trainer.f1_threshold(y[order],p[order])
        assert threshold==.1 and actual_f1(y,p>=threshold)==pytest.approx(2/3)
    # The historical prefix-based choice .9 attains .4, not its claimed 2/3.
    assert actual_f1(y,p>=.9)==.4


def test_threshold_search_matches_independent_exhaustive_cutoff_comparison():
    rng=np.random.default_rng(18)
    for _ in range(100):
        y=np.r_[0,1,rng.integers(0,2,18)]
        p=rng.choice([.1,.25,.5,.75,.9],len(y))
        threshold=trainer.f1_threshold(y,p)
        scores={float(cut):actual_f1(y,p>=cut) for cut in np.unique(p)}
        best=max(scores.values())
        assert scores[threshold]==best
        assert threshold==max(cut for cut,value in scores.items() if value==best)


def test_full_precision_threshold_and_undefined_precision_are_preserved():
    y=np.array([0,1]); p=np.array([.50000001,.50000002])
    threshold=trainer.f1_threshold(y,p)
    result=trainer.operating_point(y,p,threshold)
    assert threshold==.50000002 and result['threshold']==threshold
    assert result['tp']==1 and result['fp']==0 and result['ppv']==1
    assert trainer.operating_point(y,p,1)['ppv'] is None
    with pytest.raises(ValueError): trainer.f1_threshold(y,np.array([.1,np.nan]))
    with pytest.raises(ValueError): trainer.f1_threshold(np.array([0,0]),p)


def test_missing_class_is_deferred_and_missing_patient_cannot_be_dropped():
    truth=np.tile(np.array([0,1,0,1])[:,None],(1,len(trainer.LABELS)))
    truth[:,0]=0
    probability=np.tile(np.array([.1,.8,.3,.7])[:,None],(1,len(trainer.LABELS)))
    original={key:.5 for key in trainer.LABELS}
    thresholds,report=trainer.select_thresholds(truth,probability,np.array(['a','b','c','d']),original,100)
    assert thresholds[trainer.LABELS[0]]==.5 and report[trainer.LABELS[0]]['status']=='DEFERRED_MISSING_VALIDATION_CLASS'
    assert report[trainer.LABELS[1]]['candidate_validation']['independent_clinical_qualification'] is False
    assert 'threshold' in report[trainer.LABELS[1]]['candidate_validation']['assumptions'][0]
    with pytest.raises(ValueError,match='PATIENT_GROUPS_REQUIRED'):
        trainer.select_thresholds(truth,probability,np.array(['a','','c','d']),original,100)


def write_manifest(path,rows):
    with path.open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=['entry','patient','study','split',*trainer.LABELS]); writer.writeheader(); writer.writerows(rows)


def test_all_split_identities_checked_before_filtering_validation(tmp_path):
    row={'entry':'a','patient':'p','study':'s','split':'val',**{key:0 for key in trainer.LABELS}}
    path=tmp_path/'samples.csv'
    write_manifest(path,[row,{**row,'entry':'b','split':'test'}])
    with pytest.raises(ValueError,match='CROSS_SPLIT_RSNA_PATIENT'): trainer.validation_rows(path)
    write_manifest(path,[row,{**row,'entry':'a','patient':'other','study':'other','split':'train'}])
    with pytest.raises(ValueError,match='DUPLICATE_RSNA_SOURCE_ENTRY'): trainer.validation_rows(path)


def fixture_repository(tmp_path,monkeypatch,*,binding=True):
    monkeypatch.setattr(trainer,'ROOT',tmp_path); monkeypatch.setattr(development_run,'ROOT',tmp_path)
    monkeypatch.setattr(development_run,'git_revision',lambda:{})
    (tmp_path/'model_registry').mkdir(); (tmp_path/'dataset_registry').mkdir()
    class Tiny(torch.nn.Module):
        def __init__(self): super().__init__(); self.bias=torch.nn.Parameter(torch.linspace(-.5,.5,len(trainer.LABELS)))
        def forward(self,images): return images.mean((1,2,3))[:,None]+self.bias[None]
    rows=[]
    for index in range(6):
        rows.append({'entry':f'val-{index}','patient':f'p-{index}','study':f's-{index}','split':'val',
                     **{key:index%2 for key in trainer.LABELS}})
    rows.append({'entry':'TEST_MUST_NOT_PREDICT','patient':'test','study':'test','split':'test',**{key:0 for key in trainer.LABELS}})
    manifest=tmp_path/'samples.csv'; write_manifest(manifest,rows)
    rows.sort(key=lambda row:row['entry']); write_manifest(manifest,rows)
    fields=['entry','patient','study','split',*trainer.LABELS]
    version=hashlib.sha256(''.join('\t'.join(str(row[field]) for field in fields)+'\n' for row in rows).encode()).hexdigest()
    checkpoint=tmp_path/'original.pt'
    payload={'kind':'image_multilabel_classifier','arch':'efficientnet_b0','state_dict':Tiny().state_dict(),
        'classes':[trainer.NAMES[key] for key in trainer.LABELS],'label_keys':list(trainer.LABELS),'image_size':32,
        'dataset_version':version,'normalization':{'mean':trainer.source_training.MEAN,'std':trainer.source_training.STD},
        'thresholds':{key:.5 for key in trainer.LABELS}}
    torch.save(payload,checkpoint)
    report=tmp_path/'original-report.json'; report.write_text(json.dumps({'task_id':trainer.source_training.TASK_ID,
        'dataset_version':payload['dataset_version'],'checkpoint':{'path':str(checkpoint),'sha256':sha256_file(checkpoint)},
        'held_out_predictions':str(tmp_path/'TEST_PREDICTIONS_MUST_NOT_OPEN.csv')}))
    card=tmp_path/'original-card.md'; card.write_text('ORIGINAL CARD')
    archive=tmp_path/'archive.zip'; archive.write_bytes(b'SYNTHETIC SOFTWARE FIXTURE NOT MEDICAL DATA')
    monkeypatch.setattr(trainer.source_training,'ARCHIVE',archive)
    bundle={'checkpoint_path':str(checkpoint),'checkpoint_sha256':sha256_file(checkpoint),'evaluation_report_path':str(report),
        'model_card_path':str(card),'split_manifest_path':str(manifest),'dataset_version':payload['dataset_version']}
    (tmp_path/'model_registry/models.json').write_text(json.dumps({'models':[{'model_id':trainer.MODEL_ID,'artifact_bundle':bundle}]}))
    task={'task_id':trainer.source_training.TASK_ID,'training_eligible':True,'validation_ready':True,
        'preparation':{'sample_manifest':str(manifest),'dataset_version':payload['dataset_version']}}
    dataset={'id':'SYNTHETIC_SOFTWARE_ONLY','source_sha256':sha256_file(archive),'tasks':[task]}
    (tmp_path/'dataset_registry/tasks.json').write_text(json.dumps({'datasets':[dataset] if binding else []}))
    monkeypatch.setattr(trainer,'enforce_training_license',lambda *args:{'authorized':True,'scope':'SYNTHETIC_SOFTWARE_ONLY'})
    monkeypatch.setattr(trainer,'require_training_authorization',lambda *args:None)
    return checkpoint,report,card,manifest,Tiny


def test_missing_canonical_binding_refuses_before_model_or_output(tmp_path,monkeypatch):
    fixture_repository(tmp_path,monkeypatch,binding=False)
    monkeypatch.setattr(trainer,'build_network',lambda *args:pytest.fail('Model constructed without canonical binding'))
    with pytest.raises(PermissionError,match='CANONICAL_RSNA_DATASET_TASK_BINDING_REQUIRED'):
        trainer.run(tmp_path/'artifacts/candidate',prepare_only=True)
    assert not (tmp_path/'artifacts/candidate').exists()


def test_threshold_candidate_preserves_originals_and_never_loads_test_predictions(tmp_path,monkeypatch):
    checkpoint,report,card,manifest,Tiny=fixture_repository(tmp_path,monkeypatch)
    originals={path:sha256_file(path) for path in [checkpoint,report,card,manifest,tmp_path/'model_registry/models.json',tmp_path/'dataset_registry/tasks.json']}
    monkeypatch.setattr(trainer,'build_network',lambda *args:Tiny())
    class Data(torch.utils.data.Dataset):
        def __init__(self,rows,transform):
            assert all(row['split']=='val' and 'TEST' not in row['entry'] for row in rows)
            self.rows=rows
        def __len__(self): return len(self.rows)
        def __getitem__(self,index): return torch.full((3,4,4),float(index%2)),torch.tensor([index%2]*len(trainer.LABELS))
    monkeypatch.setattr(trainer.source_training,'SliceSet',Data)
    actual_open=Path.open
    def guarded(path,*args,**kwargs):
        assert 'TEST_PREDICTIONS_MUST_NOT_OPEN' not in str(path)
        return actual_open(path,*args,**kwargs)
    monkeypatch.setattr(Path,'open',guarded)
    result=trainer.run(tmp_path/'artifacts/candidate',batch_size=2,threads=1,rounds=100)
    assert result['validation_rows']==6 and result['test_predictions_read']==0 and result['network_weights_unchanged']
    assert all(sha256_file(path)==before for path,before in originals.items())
    saved=torch.load(tmp_path/'artifacts/candidate/model.pt',map_location='cpu',weights_only=True)
    source=torch.load(checkpoint,map_location='cpu',weights_only=True)
    assert all(torch.equal(value,saved['state_dict'][name]) for name,value in source['state_dict'].items())
    assert saved['development_only'] and saved['thresholds']!=source['thresholds']
    candidate=json.loads((tmp_path/'artifacts/candidate/candidate.json').read_text())
    assert not candidate['automatic_registry_promotion'] and len(candidate['artifacts'])==8
    text=(tmp_path/'artifacts/candidate/model-card.md').read_text(); assert '\n\n' in text and '\\n' not in text


def test_offline_network_construction_requests_no_pretrained_download(monkeypatch):
    calls=[]
    class Network(torch.nn.Module):
        def __init__(self): super().__init__(); self.classifier=torch.nn.Sequential(torch.nn.Identity(),torch.nn.Linear(3,2))
    def factory(*,weights): calls.append(weights); return Network()
    monkeypatch.setattr(trainer.models,'efficientnet_b0',factory)
    network=trainer.build_network({'arch':'efficientnet_b0'})
    assert calls==[None] and network.classifier[-1].out_features==len(trainer.LABELS)


def test_legacy_command_refuses_before_source_access(tmp_path,monkeypatch):
    monkeypatch.setattr(trainer,'ROOT',tmp_path)
    with pytest.raises(SystemExit): trainer.main([])
    assert list(tmp_path.iterdir())==[]


def test_changed_manifest_labels_cannot_reuse_frozen_source_version(tmp_path,monkeypatch):
    checkpoint,report,card,manifest,Tiny=fixture_repository(tmp_path,monkeypatch)
    rows=list(csv.DictReader(manifest.open()))
    row=next(row for row in rows if row['split']=='val'); row['any']='1' if row['any']=='0' else '0'
    write_manifest(manifest,rows)
    monkeypatch.setattr(trainer,'build_network',lambda *args:pytest.fail('Model construction reached after source-label mutation'))
    with pytest.raises(ValueError,match='SOURCE_RSNA_MANIFEST_DATASET_VERSION_MISMATCH'):
        trainer.run(tmp_path/'artifacts/candidate',prepare_only=True)
    assert not (tmp_path/'artifacts/candidate').exists()


def test_explicit_development_view_retains_test_rows_and_refuses_conflicting_references(tmp_path):
    first={'entry':'a','patient':'a','study':'a','split':'train',**{key:'0' for key in trainer.LABELS}}
    validation={**first,'entry':'b','patient':'b','study':'b','split':'val'}
    test={**first,'entry':'c','patient':'c','study':'c','split':'test'}
    rows=[first,dict(first),validation,dict(validation),test,dict(test)]
    path=tmp_path/'samples.csv'; write_manifest(path,rows)
    selected,audit=trainer.validation_rows(path,deduplicate_development=True)
    assert len(selected)==1 and audit['rows']=={'train':2,'val':2,'test':2}
    assert audit['extra_identical_development_rows_excluded']=={'train':1,'val':1}
    fields=['entry','patient','study','split',*trainer.LABELS]
    expected=hashlib.sha256(''.join('\t'.join(str(row[key]) for key in fields)+'\n' for row in [first,validation,test,test]).encode()).hexdigest()
    assert audit['development_view_version']==expected
    rows[3]['any']='1'; write_manifest(path,rows)
    with pytest.raises(ValueError,match='CONFLICTING_RSNA_SOURCE_RECORD'):
        trainer.validation_rows(path,deduplicate_development=True)
