"""Frozen-feature equivalence, boundary objective and exact recovery checks."""
import copy
import csv
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
import pytest
import torch

from ml_training import finetune_hc18 as trainer
from ml_training.common import sha256_file


def tiny():
    from monai.networks.nets import UNet
    return UNet(spatial_dims=2, in_channels=1, out_channels=2, channels=(2, 4, 8, 16),
                strides=(2, 2, 2), num_res_units=1, norm='batch')


def test_frozen_cache_matches_full_network_and_updates_only_decoder():
    torch.manual_seed(18); torch.set_num_threads(1)
    network = tiny().eval()
    parameters = trainer.freeze_network(network)
    image = torch.randn(2, 1, 16, 16)
    before = {name: value.clone() for name, value in network.state_dict().items()}
    skip, deep = trainer.frozen_features(network, image)
    assert not skip.requires_grad and not deep.requires_grad
    with torch.inference_mode():
        torch.testing.assert_close(trainer.decode(network, skip, deep), network(image), rtol=0, atol=0)
    optimizer = torch.optim.AdamW(parameters, lr=1e-3)
    loss = trainer.objective(trainer.decode(network, skip, deep), torch.zeros(2,16,16,dtype=torch.long), torch.ones(2,16,16))
    loss.backward(); optimizer.step()
    assert any(not torch.equal(value, network.state_dict()[name]) for name,value in before.items() if name.startswith(trainer.PREFIXES))
    assert all(torch.equal(value, network.state_dict()[name]) for name,value in before.items() if not name.startswith(trainer.PREFIXES))
    assert all(torch.equal(value, network.state_dict()[name]) for name,value in before.items() if 'running_' in name or 'num_batches_tracked' in name)


def test_boundary_weighting_uses_target_boundary_and_per_image_normalization():
    target = np.zeros((20,20),dtype=bool); target[7:13,7:13] = True
    weights = trainer.boundary_weights(target,4)
    assert weights[7,7] == 5 and 1 <= weights[0,0] < 1.01
    assert np.array_equal(trainer.boundary_weights(target,0),np.ones_like(weights))
    assert np.array_equal(trainer.boundary_weights(np.ones_like(target),4),np.ones_like(weights))
    logits = torch.zeros(1,2,20,20,requires_grad=True)
    truth = torch.from_numpy(target.astype(np.int64))[None]
    loss = trainer.objective(logits,truth,torch.from_numpy(weights)[None])
    probability = torch.full((20,20),.5)
    expected_dice_loss = 1 - (2 * probability[target].sum() + 1e-5) / (probability.sum() + target.sum() + 1e-5)
    assert loss.detach().item() == pytest.approx(expected_dice_loss.item() + np.log(2))
    loss.backward(); assert torch.isfinite(logits.grad).all()
    with pytest.raises(ValueError): trainer.boundary_weights(target,4,sigma=float('nan'))


def test_resume_cannot_switch_loss_arm_or_write_frozen_weights():
    state = {'identity': {'fixed':True},'arm':'dice_ce','boundary_strength':0.,'last_epoch':1,'epochs':[{'epoch':1}]}
    trainer.validate_arm_state(state,{'fixed':True},'dice_ce',0.,2)
    with pytest.raises(ValueError,match='ARM_RESUME'):
        trainer.validate_arm_state(state,{'fixed':True},'boundary_dice_ce',4.,2)
    network = tiny()
    with pytest.raises(ValueError,match='EXACT_DECODER'):
        trainer.load_decoder(network,network.state_dict())


def test_partial_feature_cache_recovers_and_completed_cache_rejects_mutation(tmp_path,monkeypatch):
    torch.set_num_threads(1); network = tiny().eval(); trainer.freeze_network(network)
    picture = np.zeros((20,30),dtype=np.uint8); picture[5:15,8:22] = 255
    image,mask = tmp_path/'image.png',tmp_path/'mask.png'
    Image.fromarray(picture).save(image); Image.fromarray(picture).save(mask)
    rows = [{'entry':str(i),'path':str(image),'mask_file':str(mask),'split':'train' if i < 20 else 'val'} for i in range(26)]
    payload = {'input_size':16}; identity = {'fixture':'cache-recovery'}
    actual_event = trainer.record_event
    def stop(directory,**event):
        if event.get('event')=='cache_progress' and event['completed_rows']==25: raise RuntimeError('SIMULATED_PROCESS_STOP')
    monkeypatch.setattr(trainer,'record_event',stop)
    with pytest.raises(RuntimeError,match='SIMULATED_PROCESS_STOP'):
        trainer.prepare_cache(network,payload,rows,20,tmp_path,identity)
    first = np.load(tmp_path/'cache/skip.npy',allow_pickle=False)[:25].copy()
    monkeypatch.setattr(trainer,'record_event',actual_event)
    receipt = trainer.prepare_cache(network,payload,rows,20,tmp_path,identity)
    assert receipt['completed_rows']==26 and receipt['test_images_encoded']==0
    assert np.array_equal(np.load(tmp_path/'cache/skip.npy',allow_pickle=False)[:25],first)
    cached = np.load(tmp_path/'cache/skip.npy',mmap_mode='r+',allow_pickle=False); cached[0,0,0,0] += 1; cached.flush(); del cached
    with pytest.raises(ValueError,match='IMMUTABLE_CACHE_HASH_MISMATCH'):
        trainer.prepare_cache(network,payload,rows,20,tmp_path,identity)


def setup_run(tmp_path,monkeypatch):
    torch.set_num_threads(1); torch.manual_seed(19)
    rows=[]
    for i,split in enumerate(['train','train','train','val','val']):
        image,mask=tmp_path/f'image-{i}.png',tmp_path/f'mask-{i}.png'
        yy,xx=np.mgrid[:20,:30]; target=((xx-15)/9)**2+((yy-10)/6)**2<1
        Image.fromarray((target*240).astype(np.uint8)).save(image); Image.fromarray((target*255).astype(np.uint8)).save(mask)
        rows.append({'entry':image.name,'path':str(image),'mask_file':str(mask),'split':split,'group_id':str(i),
                     'pixel_size_mm':'.2','head_circumference_mm':'20'})
    rows.append({'entry':'test','path':str(tmp_path/'TEST_MUST_NOT_OPEN.png'),'mask_file':'unused','split':'test','group_id':'test',
                 'pixel_size_mm':'.2','head_circumference_mm':'20'})
    manifest=tmp_path/'samples.csv'
    with manifest.open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    checkpoint=tmp_path/'source.pt'
    torch.save({'kind':'semantic_segmenter','classes':['fetal_head'],'input_size':16,'dataset_version':'software-fixture',
                'state_dict':tiny().state_dict()},checkpoint)
    report=tmp_path/'original.json'; report.write_text('{}')
    (tmp_path/'model_registry').mkdir(); (tmp_path/'dataset_registry').mkdir()
    model={'model_id':trainer.development.MODEL_ID,'artifact_bundle':{'checkpoint_path':str(checkpoint),
           'split_manifest_path':str(manifest),'evaluation_report_path':str(report),'dataset_version':'software-fixture',
           'checkpoint_sha256':sha256_file(checkpoint)}}
    (tmp_path/'model_registry/models.json').write_text(json.dumps({'models':[model]}))
    (tmp_path/'dataset_registry/tasks.json').write_text('{}')
    # A fixture repository preserves real shared-code hashes with synthetic data.
    for name in ['ml_training/hc18_development.py','ml_training/hc18_measure.py',
                 'backend/app/services/model_inference.py','ml_training/finetune_classifier.py']:
        target=tmp_path/name; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(trainer.ROOT/name,target)
    monkeypatch.setattr(trainer,'ROOT',tmp_path)
    monkeypatch.setattr(trainer.development.model_inference,'research_gate',lambda _: {'allowed':True})
    monkeypatch.setattr(trainer,'enforce_training_license',lambda _: {'authorized':True,'scope':'SYNTHETIC_SOFTWARE_ONLY'})
    monkeypatch.setattr(trainer,'require_training_authorization',lambda *args:None)
    monkeypatch.setattr(trainer,'verify_integrity',lambda *args: {'source_files_checked':15})
    monkeypatch.setattr(trainer.development,'build_network',lambda _:tiny())
    audit=tmp_path/'fixture-audit.json'; audit.write_text('{}')
    return checkpoint,audit


def test_epoch_resume_is_identical_and_no_test_input_is_encoded(tmp_path,monkeypatch):
    checkpoint,audit=setup_run(tmp_path,monkeypatch)
    original_sha=sha256_file(checkpoint)
    full=trainer.run(tmp_path/'full',audit,epochs=2,threads=1,batch_size=2,rounds=100)
    actual_event=trainer.record_event
    def stop(directory,**event):
        actual_event(directory,**event)
        if event.get('event')=='epoch_complete' and event['arm']=='dice_ce' and event['epoch']==1:
            raise RuntimeError('SIMULATED_PROCESS_STOP')
    monkeypatch.setattr(trainer,'record_event',stop)
    with pytest.raises(RuntimeError,match='SIMULATED_PROCESS_STOP'):
        trainer.run(tmp_path/'partial',audit,epochs=2,threads=1,batch_size=2,rounds=100)
    monkeypatch.setattr(trainer,'record_event',actual_event)
    resumed=trainer.run(tmp_path/'partial',audit,epochs=2,threads=1,batch_size=2,rounds=100,resume=True)
    assert full['arms']==resumed['arms'] and full['candidate_validation']==resumed['candidate_validation']
    assert resumed['portable_full_network_parity']['images']==2
    assert resumed['test_images_fitted_or_predicted']==0 and sha256_file(checkpoint)==original_sha
    cache=json.loads((tmp_path/'partial/cache/complete.json').read_text())
    assert 'test' not in cache['entries'] and len(cache['entries'])==5
    first=torch.load(tmp_path/'full/candidate.pt',map_location='cpu',weights_only=True)['state_dict']
    second=torch.load(tmp_path/'partial/candidate.pt',map_location='cpu',weights_only=True)['state_dict']
    assert all(torch.equal(value,second[name]) for name,value in first.items())
    with pytest.raises(ValueError,match='RUN_ALREADY_COMPLETED'):
        trainer.run(tmp_path/'partial',audit,epochs=2,threads=1,resume=True)
