"""Preservation, held-out exclusion and complete candidate output regressions."""
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest
import torch

from ml_training import development_run
from ml_training import segment
from ml_training.common import sha256_file


def test_fresh_artifact_scope_refuses_existing_or_source_locations(tmp_path, monkeypatch):
    monkeypatch.setattr(development_run,'ROOT',tmp_path)
    monkeypatch.setattr(development_run,'git_revision',lambda: {})
    source=tmp_path/'model_registry'; source.mkdir()
    with pytest.raises(ValueError,match='ISOLATED_ARTIFACT_OUTPUT_REQUIRED'):
        development_run.DevelopmentRun('fixture','fixture',{},source/'new')
    with pytest.raises(ValueError,match='ISOLATED_ARTIFACT_OUTPUT_REQUIRED'):
        development_run.DevelopmentRun('fixture','fixture',{},tmp_path/'artifacts/training/source-child')
    run=development_run.DevelopmentRun('fixture','fixture',{},tmp_path/'artifacts/new')
    with pytest.raises(ValueError,match='NEW_OUTPUT_DIRECTORY_REQUIRED'):
        development_run.DevelopmentRun('fixture','fixture',{},run.directory)
    with pytest.raises(ValueError,match='RELATIVE_DEVELOPMENT_CHILD_REQUIRED'):
        run.write_json('../escape.json',{})
    run.write_json('once.json',{})
    with pytest.raises(FileExistsError): run.write_json('once.json',{'changed':True})


def test_original_manifest_copy_preserves_bytes_and_refuses_overwrite(tmp_path,monkeypatch):
    monkeypatch.setattr(development_run,'ROOT',tmp_path)
    monkeypatch.setattr(development_run,'git_revision',lambda: {})
    source=tmp_path/'source.csv'; source.write_bytes(b'path,split\r\na,train\r\n')
    run=development_run.DevelopmentRun('fixture','fixture',{},tmp_path/'artifacts/new')
    copied=run.copy_file('split-manifest.csv',source)
    assert copied.read_bytes()==source.read_bytes()
    with pytest.raises(FileExistsError): run.copy_file('split-manifest.csv',source)


def test_all_split_leakage_and_cache_identity_checked_before_test_filtering():
    first={'path':'train.png','split':'train','group_id':'one','image_id':'1'}
    with pytest.raises(ValueError,match='CROSS_SPLIT_GROUP_LEAKAGE'):
        segment.development_rows([first,{'path':'test.png','split':'test','group_id':'one','image_id':'2'}])
    with pytest.raises(ValueError,match='UNIQUE_SAFE_SPLIT_IMAGE_IDS_REQUIRED'):
        segment.development_rows([first,{**first,'path':'other.png','group_id':'two'}])
    with pytest.raises(ValueError,match='UNIQUE_SAFE_SPLIT_IMAGE_IDS_REQUIRED'):
        segment.development_rows([{**first,'image_id':'../../outside'}])


def fixture_repository(tmp_path,monkeypatch, *, coco=False):
    monkeypatch.setattr(segment,'ROOT',tmp_path)
    monkeypatch.setattr(development_run,'ROOT',tmp_path)
    monkeypatch.setattr(development_run,'git_revision',lambda: {})
    (tmp_path/'dataset_registry').mkdir(); (tmp_path/'model_registry').mkdir()
    rows=[]
    for index,split in enumerate(['train','train','train','val']):
        path=tmp_path/f'image-{index}.png'; mask=tmp_path/f'mask-{index}.png'
        yy,xx=np.mgrid[:40,:50]; reference=((xx-25)/14)**2+((yy-20)/10)**2<1
        Image.fromarray((reference*240).astype(np.uint8)).save(path); Image.fromarray((reference*255).astype(np.uint8)).save(mask)
        rows.append({'entry':path.name,'path':str(path),'mask_file':str(mask),'split':split,'group_id':str(index),'image_id':str(index)})
    rows.append({'entry':'test','path':str(tmp_path/'TEST_MUST_NOT_OPEN.png'),'mask_file':'unused','split':'test','group_id':'test','image_id':'test'})
    if coco:
        annotation=tmp_path/'annotations.json'
        annotation.write_text(json.dumps({'categories':[{'id':1,'name':'fixture-region'}],
            'annotations':[{'image_id':i,'category_id':1,'segmentation':[[10,10,40,10,40,30,10,30]],'area':600} for i in range(4)]}))
        for row in rows:
            row.pop('mask_file'); row['annotation_file']=str(annotation)
    manifest=tmp_path/'samples.csv'
    with manifest.open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    task={'task_id':'fixture-segmentation','type':'SEGMENTATION','training_eligible':True,'validation_ready':True,'flags':[],
          'target':'Synthetic software control','class_name':'fixture-region','preparation':{
          'sample_manifest':str(manifest),'dataset_version':'software-fixture'}}
    dataset={'id':'synthetic-software-control','title':'Software only','license':{'name':'SOFTWARE_FIXTURE_ONLY'},'tasks':[task]}
    (tmp_path/'dataset_registry/tasks.json').write_text(json.dumps({'datasets':[dataset]}))
    checkpoint=tmp_path/'ORIGINAL.pt'; checkpoint.write_bytes(b'ORIGINAL CHECKPOINT MUST NOT CHANGE')
    report=tmp_path/'ORIGINAL.json'; report.write_text('{"original":true}')
    card=tmp_path/'ORIGINAL.md'; card.write_text('Original model card')
    (tmp_path/'model_registry/models.json').write_text(json.dumps({'models':[{'model_id':'fixture-model','artifact_bundle':{
        'checkpoint_path':str(checkpoint),'evaluation_report_path':str(report),'model_card_path':str(card)}}]}))
    import ml_training.volumetric_manifest as licensing
    monkeypatch.setattr(licensing,'enforce_training_license',lambda *args: {'authorized':True,'scope':'SYNTHETIC_SOFTWARE_ONLY'})
    originals={path:sha256_file(path) for path in [checkpoint,report,card,manifest,tmp_path/'dataset_registry/tasks.json',tmp_path/'model_registry/models.json']}
    argv=['--development-only','--output',str(tmp_path/'artifacts/experiment'),'--task-id',task['task_id'],'--model-id','fixture-model',
          '--display-name','Software control','--modality','SYNTHETIC','--anatomy','fixture','--size','32','--epochs','1',
          '--batch-size','2','--threads','1','--bootstrap','100']
    return argv,originals


@pytest.mark.parametrize('coco',[False,True])
def test_training_entry_preserves_originals_and_never_opens_test_images(tmp_path,monkeypatch,coco):
    argv,originals=fixture_repository(tmp_path,monkeypatch,coco=coco)
    class Tiny(torch.nn.Module):
        def __init__(self): super().__init__(); self.layer=torch.nn.Conv2d(1,2,1)
        def forward(self,images): return self.layer(images)
    monkeypatch.setattr(segment,'UNet',lambda **kwargs:Tiny())
    actual_open=Image.open
    def guarded(path,*args,**kwargs):
        assert 'TEST_MUST_NOT_OPEN' not in str(path)
        return actual_open(path,*args,**kwargs)
    monkeypatch.setattr(Image,'open',guarded)
    assert segment.main(argv)==0
    folder=tmp_path/'artifacts/experiment'
    report=json.loads((folder/'report.json').read_text()); candidate=json.loads((folder/'candidate.json').read_text())
    assert report['validation']['n_images']==1 and 'test' not in report
    assert report['history'][0]['training_images']==3 and report['test_images_fitted_or_predicted']==0
    assert report['foreground_label']=='fixture-region' and candidate['automatic_registry_promotion'] is False
    assert candidate['clinical_activation'] is False and set(candidate['artifacts'])=={'weights','preprocessing','labels','thresholds','calibration','evaluation','split_manifest','model_card'}
    for role in candidate['artifacts'].values(): assert sha256_file(folder/role['path'])==role['sha256']
    assert all(sha256_file(path)==before for path,before in originals.items())
    assert not (folder/'test_masks').exists() and not (tmp_path/'_derived').exists()


def test_prepare_only_never_constructs_network_or_opens_any_source_image(tmp_path,monkeypatch):
    argv,originals=fixture_repository(tmp_path,monkeypatch)
    monkeypatch.setattr(segment,'UNet',lambda **kwargs:pytest.fail('Model construction reached'))
    monkeypatch.setattr(Image,'open',lambda *args,**kwargs:pytest.fail('Image open reached'))
    assert segment.main(argv+['--prepare-only'])==0
    assert json.loads((tmp_path/'artifacts/experiment/preparation.json').read_text())['model_constructed'] is False
    assert all(sha256_file(path)==before for path,before in originals.items())


def test_legacy_cli_refuses_before_dataset_reads_or_allocations(tmp_path,monkeypatch):
    monkeypatch.setattr(segment,'ROOT',tmp_path)
    with pytest.raises(SystemExit):
        segment.main(['--task-id','fixture','--model-id','fixture','--display-name','fixture','--modality','fixture','--anatomy','fixture'])
    assert list(tmp_path.iterdir())==[]


def test_dataset_identity_enforces_operator_hold_even_with_unrelated_model_alias(tmp_path,monkeypatch):
    from ml_training import authorization
    argv,originals=fixture_repository(tmp_path,monkeypatch)
    path=tmp_path/'dataset_registry/tasks.json'
    data=json.loads(path.read_text()); data['datasets'][0]['id']='kits19-labels'
    path.write_text(json.dumps(data))
    held = tmp_path/'held-protocol.json'
    held.write_text(json.dumps({'state':'BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW',
                               'operational_authorization':{'gpu_training_authorized':False}}))
    monkeypatch.setattr(authorization,'PROTOCOL',held)
    monkeypatch.setattr(authorization,'CPU_PROTOCOL',tmp_path/'no-cpu-approval.json')
    monkeypatch.setattr(segment,'UNet',lambda **kwargs:pytest.fail('Model construction reached under hold'))
    with pytest.raises(PermissionError,match='BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW'):
        segment.main(argv)
    assert not (tmp_path/'artifacts/experiment').exists()
