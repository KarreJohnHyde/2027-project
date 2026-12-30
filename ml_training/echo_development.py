"""Private EchoNet development: native video network or CPU motion baseline."""
from __future__ import annotations
if __name__ == '__main__':
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()

import argparse
from collections import Counter
import copy
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.linalg import solve
import torch
from torch.utils.data import DataLoader,Dataset

from backend.app.services import echo_inference as echo
from ml_training import echo_ef
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT,sha256_file,set_seed,seed_worker
from ml_training.development_run import DevelopmentRun
from ml_training.echo_data import source_metadata,verify_audit,development_view,save_rows,FEATURE_VERSION
from ml_training.volumetric_manifest import enforce_training_license,LicenseAuthorizationError
from ml_training.echo_source_review import verify_review


PROTOCOL_CANDIDATES={'r2plus1d':('multi_clip_r2plus1d_32frame',),'motion_ridge':()}


def protected_originals(dataset,task,source_audit,root):
    paths=[ROOT/name for name in ('model_registry/models.json','dataset_registry/tasks.json','rights_registry/resources.json','dataset_registry/release_context.json')]
    paths += [Path(task['preparation']['sample_manifest']),source_audit,root/'FileList.csv',root/'VolumeTracings.csv']
    models=json.loads((ROOT/'model_registry/models.json').read_text(encoding='utf-8'))['models']
    model=next((m for m in models if m['model_id']==echo_ef.MODEL_ID),None)
    if model:
        bundle=model['artifact_bundle']
        paths += [ROOT/bundle[key] for key in ('checkpoint_path','evaluation_report_path','model_card_path','held_out_predictions_path')]
        if sha256_file(ROOT/bundle['checkpoint_path'])!=bundle['checkpoint_sha256']:raise ValueError('ORIGINAL_ECHO_CHECKPOINT_MISMATCH')
    return {str(path.resolve()):sha256_file(path) for path in paths}


def assert_preserved(originals):
    for path,digest in originals.items():
        if sha256_file(Path(path))!=digest:raise ValueError('PROTECTED_ECHO_ARTIFACT_CHANGED')


def regression_metrics(truth,prediction):
    truth=np.asarray(truth,dtype=np.float64);prediction=np.asarray(prediction,dtype=np.float64)
    if truth.ndim!=1 or prediction.shape!=truth.shape or not len(truth) or not np.isfinite(truth).all() or not np.isfinite(prediction).all():
        raise ValueError('FINITE_MATCHED_EF_REGRESSION_VALUES_REQUIRED')
    result=echo_ef.regression_metrics(truth,prediction);error=prediction-truth
    y,p=truth<50,prediction<50
    tp,fp,fn,tn=[int(value) for value in ((y&p).sum(),(~y&p).sum(),(y&~p).sum(),(~y&~p).sum())]
    result.update(median_absolute_error=float(np.median(np.abs(error))),maximum_absolute_error=float(np.abs(error).max()),
        predictions_outside_0_100=int(((prediction<0)|(prediction>100)).sum()),predictions_clipped=False,
        descriptive_bias_plus_minus_1_96_error_sd=[float(error.mean()-1.96*error.std(ddof=1)),float(error.mean()+1.96*error.std(ddof=1))] if len(error)>1 else None,
        reduced_ef_secondary={'reference':'EF below 50 percent','decision':'estimated EF below 50 percent; fixed, not optimized',
            'tp':tp,'fp':fp,'fn':fn,'tn':tn,'sensitivity':tp/(tp+fn) if tp+fn else None,'specificity':tn/(tn+fp) if tn+fp else None,
            'precision':tp/(tp+fp) if tp+fp else None,'f1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
            'auroc_of_negative_estimate':echo_ef.auroc(y.astype(int),-prediction)},
        primary_unit='EF percentage points; regression, not classification accuracy',
        confidence_intervals_95={'status':'WITHHELD_REUSED_VALIDATION_MODEL_SELECTION'},clinical_validation=False,target_98_percent_qualified=False)
    return result


def select_development(rows,seed,train_cap,val_cap):
    selected=[]
    for split,cap in (('train',train_cap),('val',val_cap)):
        source=[r for r in rows if r['split']==split]
        order=np.random.default_rng(seed+(split=='val')).permutation(len(source))
        chosen=set(order[:cap] if cap else order)
        selected += [r for i,r in enumerate(source) if i in chosen]
    return selected


def motion_fit(selected,audit,alphas,family,threads):
    from threadpoolctl import threadpool_limits
    with np.load(audit['development_features'],allow_pickle=False) as cache:
        feature_ids=cache['group_ids'].tolist();features=np.asarray(cache['features'],dtype=np.float64)
    expected=[r['group_id'] for r in audit['records'] if r['split'] in {'train','val'} and r['serving_gate']=='ACCEPTED']
    if feature_ids!=expected or len(set(feature_ids))!=len(feature_ids) or features.shape!=(len(feature_ids),196) or not np.isfinite(features).all():
        raise ValueError('EXACT_DEVELOPMENT_ONLY_ECHO_FEATURE_CACHE_REQUIRED')
    by_id={group:i for i,group in enumerate(feature_ids)}
    if any(r['split'] not in {'train','val'} for r in selected):raise ValueError('TEST_FEATURES_MUST_NOT_ENTER_ECHO_FITTING')
    columns=np.arange(196) if family=='all' else np.arange(49,196)
    X=features[[by_id[r['group_id']] for r in selected]][:,columns];truth=np.array([float(r['ef']) for r in selected])
    train=np.array([i for i,r in enumerate(selected) if r['split']=='train']);val=np.array([i for i,r in enumerate(selected) if r['split']=='val'])
    if not len(train) or not len(val):raise ValueError('NONEMPTY_MOTION_DEVELOPMENT_REQUIRED')
    mean=X[train].mean(0);scale=X[train].std(0);scale[scale<1e-8]=1.
    X=(X-mean)/scale
    train_mean,train_median=float(truth[train].mean()),float(np.median(truth[train]))
    candidates=[]
    for name,value in [('training_mean',train_mean),('training_median',train_median)]:
        prediction=np.full(len(val),value);candidates.append({'name':name,'alpha':None,'coefficients':np.zeros(len(columns)),
            'intercept':value,'prediction':prediction,'metrics':regression_metrics(truth[val],prediction)})
    with threadpool_limits(limits=threads):
        gram=X[train].T@X[train];cross=X[train].T@(truth[train]-train_mean)
        for alpha in alphas:
            coefficients=solve(gram+alpha*np.eye(len(columns)),cross,assume_a='pos')
            prediction=X[val]@coefficients+train_mean
            candidates.append({'name':'ridge','alpha':alpha,'coefficients':coefficients,'intercept':train_mean,
                'prediction':prediction,'metrics':regression_metrics(truth[val],prediction)})
    best=min(range(len(candidates)),key=lambda i:(candidates[i]['metrics']['mae'],i))
    selected_model=candidates[best]
    payload={'feature_columns':columns,'feature_mean':mean,'feature_scale':scale,'coefficients':selected_model['coefficients'],
        'intercept':np.array([selected_model['intercept']])}
    comparisons=[{k:v for k,v in row.items() if k not in {'coefficients','prediction'}} for row in candidates]
    return payload,selected_model['prediction'],truth[val],val,comparisons,best


class NativeClips(Dataset):
    def __init__(self,rows,mean,std,train):self.rows,self.mean,self.std,self.train=rows,mean,std,train
    def __len__(self):return len(self.rows)
    def __getitem__(self,index):
        row=self.rows[index]
        if row['split']=='test':raise ValueError('TEST_VIDEO_MUST_NOT_ENTER_ECHO_DEVELOPMENT')
        frames=echo.read_video(Path(row['path'])).frames
        if len(frames)<echo.needed_frames():raise ValueError('SHORT_VIDEO_MUST_NOT_BE_PADDED_IN_SERVING_COMPATIBLE_VIEW')
        starts=echo.clip_starts(len(frames),stride=1)
        start=int(np.random.randint(0,len(frames)-echo.needed_frames()+1)) if self.train else starts[len(starts)//2]
        x=echo.normalise(echo.clip(frames,start),self.mean,self.std)
        if self.train:
            pad=np.pad(x,((0,0),(0,0),(8,8),(8,8)));i,j=np.random.randint(0,17,size=2)
            x=pad[:,:,i:i+112,j:j+112]
        return torch.from_numpy(np.ascontiguousarray(x)),torch.tensor(float(row['ef']),dtype=torch.float32)


KINETICS_WEIGHTS='r2plus1d_18-91a641e6.pth'


def kinetics_initial_state(model):
    """torchvision R(2+1)D-18 Kinetics-400 weights with the 400-class head replaced by the model's own 1-output head."""
    from torchvision.models.video import R2Plus1D_18_Weights
    state=R2Plus1D_18_Weights.KINETICS400_V1.get_state_dict(progress=False)
    own=model.state_dict()
    state={k:v for k,v in state.items() if not k.startswith('fc.')}
    state.update({k:v for k,v in own.items() if k.startswith('fc.')})
    return state


def neural_fit(args,run,selected,audit,identity):
    train=[r for r in selected if r['split']=='train'];val=[r for r in selected if r['split']=='val']
    chosen=np.random.default_rng(args.seed).choice(len(train),size=min(args.statistics_videos,len(train)),replace=False)
    total,squares,count=np.zeros(3),np.zeros(3),0
    for index in chosen:
        frames=echo.read_video(Path(train[index]['path'])).frames.astype(np.float64)
        total+=frames.sum((0,1,2));squares+=(frames**2).sum((0,1,2));count+=np.prod(frames.shape[:3])
    mean=(total/count).astype(np.float32);std=np.sqrt(np.maximum(squares/count-(total/count)**2,0)).astype(np.float32)
    if not np.isfinite(std).all() or np.any(std<=1e-8):raise ValueError('FINITE_POSITIVE_TRAINING_VIDEO_SCALE_REQUIRED')
    dev=torch.device(args.device);amp=bool(args.amp and dev.type=='cuda')
    model=echo.build_network()
    if args.initialization=='kinetics400':
        model.load_state_dict(kinetics_initial_state(model),strict=True)
    model=model.to(dev)
    with torch.no_grad():model.fc.bias.fill_(float(np.mean([float(r['ef']) for r in train])))
    optimizer=torch.optim.AdamW(model.parameters(),lr=args.lr,weight_decay=args.weight_decay)
    scaler=torch.amp.GradScaler('cuda',enabled=amp)
    history,best_state,best_mae,best_epoch,start=[],None,math.inf,None,0
    if args.resume_from:
        state=torch.load(args.resume_from,map_location='cpu',weights_only=False)
        if state['identity']!=identity or not 0<state['epoch']<args.epochs:raise ValueError('MATCHED_INCOMPLETE_ECHO_RESUME_REQUIRED')
        model.load_state_dict(state['model']);optimizer.load_state_dict(state['optimizer'])
        if state.get('scaler') is not None:scaler.load_state_dict(state['scaler'])
        history,best_state,best_mae,best_epoch,start=state['history'],state['best_state'],state['best_mae'],state['best_epoch'],state['epoch']
    loss_fn=torch.nn.MSELoss() if args.loss=='mse' else torch.nn.SmoothL1Loss(beta=5.)
    for epoch in range(start,args.epochs):
        set_seed(args.seed+epoch)
        loader=DataLoader(NativeClips(train,mean,std,True),batch_size=args.batch_size,shuffle=True,num_workers=args.workers,
            worker_init_fn=seed_worker,generator=torch.Generator().manual_seed(args.seed+epoch),drop_last=False)
        model.train();visits=0;loss_sum=0.
        for clips,targets in loader:
            clips,targets=clips.to(dev,non_blocking=True),targets.to(dev,non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type=dev.type,dtype=torch.float16,enabled=amp):output=model(clips).flatten()
            loss=loss_fn(output.float(),targets)
            if not torch.isfinite(loss):raise ValueError('FINITE_ECHO_LOSS_REQUIRED')
            scaler.scale(loss).backward();scaler.unscale_(optimizer)
            if not amp and any(p.grad is not None and not torch.isfinite(p.grad).all() for p in model.parameters()):raise ValueError('FINITE_ECHO_GRADIENTS_REQUIRED')
            torch.nn.utils.clip_grad_norm_(model.parameters(),10.);scaler.step(optimizer);scaler.update()
            visits+=len(targets);loss_sum+=float(loss.detach())*len(targets)
        model.eval();truth=[];predicted=[]
        with torch.no_grad():
            for clips,targets in DataLoader(NativeClips(val,mean,std,False),batch_size=args.batch_size,num_workers=args.workers):
                with torch.autocast(device_type=dev.type,dtype=torch.float16,enabled=amp):output=model(clips.to(dev,non_blocking=True)).flatten()
                truth.extend(targets.tolist());predicted.extend(output.float().cpu().tolist())
        mae=regression_metrics(truth,predicted)['mae']
        entry={'epoch':epoch+1,'training_videos':visits,'batches':math.ceil(visits/args.batch_size),'training_loss_batch_size_weighted':loss_sum/visits,'validation_centre_clip_mae':mae}
        if mae<best_mae:best_mae,best_state,best_epoch=mae,{k:v.detach().cpu().clone() for k,v in model.state_dict().items()},epoch+1
        history.append(entry);run.log(**entry)
        with run.child('epoch-'+str(epoch+1)+'.pt').open('xb') as handle:
            torch.save({'identity':identity,'epoch':epoch+1,'model':model.state_dict(),'optimizer':optimizer.state_dict(),'scaler':scaler.state_dict(),
                'history':history,'best_state':best_state,'best_mae':best_mae,'best_epoch':best_epoch},handle)
        if args.keep_latest_epoch_state_only and epoch>start:
            # Each state carries the best weights so far; only the newest is needed to resume. Not canonical evidence.
            previous=run.child('epoch-'+str(epoch)+'.pt')
            if previous.exists():previous.unlink()
        if args.stop_after_epoch and epoch+1>=args.stop_after_epoch and epoch+1<args.epochs:return None
    model.load_state_dict(best_state);prediction=[]
    for row in val:
        video=echo.read_video(Path(row['path']));echo.check_video(video,audit['envelope'])
        prediction.append(echo.predict(model,video,mean,std,dev,batch=args.batch_size)['ef_percent'])
    payload={'kind':'echo_ef_regressor','arch':echo.ARCH,'state_dict':{k:v.detach().cpu() for k,v in model.state_dict().items()},'mean':mean.tolist(),'std':std.tolist(),
        'clip_frames':echo.CLIP_FRAMES,'frame_period':echo.PERIOD,'size':echo.SIZE,'test_stride':echo.TEST_STRIDE,'envelope':audit['envelope']}
    return payload,np.asarray(prediction),np.asarray([float(r['ef']) for r in val]),val,history,best_epoch,[train[int(i)]['group_id'] for i in chosen]


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-only',action='store_true',required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--source-audit',type=Path,required=True);parser.add_argument('--dataset-root',type=Path,default=ROOT/'EchoNet-Dynamic')
    parser.add_argument('--source-review',type=Path,help='Explicit source-bound geometry/copy quarantine; original failed evidence remains preserved.')
    parser.add_argument('--prepare-only',action='store_true');parser.add_argument('--algorithm',choices=('r2plus1d','motion_ridge'),default='r2plus1d')
    parser.add_argument('--model-id');parser.add_argument('--device',choices=('cpu','cuda'),default='cpu');parser.add_argument('--threads',type=int,default=2)
    parser.add_argument('--epochs',type=int,default=30);parser.add_argument('--batch-size',type=int,default=1);parser.add_argument('--workers',type=int,default=0)
    parser.add_argument('--statistics-videos',type=int,default=64);parser.add_argument('--lr',type=float,default=.0003);parser.add_argument('--weight-decay',type=float,default=.0001)
    parser.add_argument('--loss',choices=('mse','huber'),default='mse');parser.add_argument('--seed',type=int,default=20261106)
    parser.add_argument('--max-train-videos',type=int,default=0);parser.add_argument('--max-val-videos',type=int,default=0)
    parser.add_argument('--ridge-alphas',type=float,nargs='+',default=[1.,10.,100.,1000.,10000.]);parser.add_argument('--motion-family',choices=('all','motion'),default='all')
    parser.add_argument('--resume-from',type=Path);parser.add_argument('--stop-after-epoch',type=int,default=0)
    parser.add_argument('--amp',action='store_true',help='Mixed precision on CUDA')
    parser.add_argument('--initialization',choices=('random','kinetics400'),default='random',
                        help='kinetics400: torchvision R(2+1)D-18 Kinetics-400 weights, new 1-output head (serving architecture unchanged)')
    parser.add_argument('--keep-latest-epoch-state-only',action='store_true',help='Delete the previous epoch state after each new one')
    parser.add_argument('--training-protocol',type=Path,help='V9 protocol to bind (RUNS_APPROVED, matching manifest and candidate)')
    args=parser.parse_args(argv);args.model_id=args.model_id or ('echonet_motion_ridge_development' if args.algorithm=='motion_ridge' else 'echonet_ef_r2plus1d_development')
    if (args.epochs<1 or args.batch_size<1 or not 1<=args.threads<=4 or not 0<=args.workers<=2 or args.statistics_videos<1
        or min(args.max_train_videos,args.max_val_videos)<0 or not math.isfinite(args.lr) or args.lr<=0 or not math.isfinite(args.weight_decay) or args.weight_decay<0
        or not 0<=args.stop_after_epoch<=args.epochs or any(not math.isfinite(a) or a<=0 for a in args.ridge_alphas)):
        raise ValueError('VALID_FINITE_ECHO_DEVELOPMENT_CONFIGURATION_REQUIRED')
    if args.algorithm=='motion_ridge' and (args.resume_from or args.stop_after_epoch):raise ValueError('EPOCH_RECOVERY_APPLIES_TO_NEURAL_ECHO_ONLY')
    require_training_authorization(args.model_id,echo_ef.TASK_ID)
    dataset,task=echo_ef.task_entry()
    try:rights=enforce_training_license({'dataset_id':dataset['id']})
    except LicenseAuthorizationError as exc:
        if not args.prepare_only:raise
        rights={'authorized':False,'reason':str(exc)}
    if not task['training_eligible'] and not args.prepare_only:raise PermissionError('CANONICAL_ECHO_TASK_NOT_TRAINING_ELIGIBLE')
    manifest=Path(task['preparation']['sample_manifest'])
    v9_arm=args.device=='cuda' or args.initialization!='random'
    if v9_arm and not args.training_protocol:raise ValueError('V9_ARM_REQUIRES_APPROVED_PROTOCOL: --device cuda or --initialization need --training-protocol')
    protocol_binding=None
    if args.training_protocol:
        from ml_training import v9_protocol
        protocol_binding=v9_protocol.bind_by_manifest(args.training_protocol,manifest_sha256=sha256_file(manifest),
            candidate_names=PROTOCOL_CANDIDATES,architecture=args.algorithm,training=not args.prepare_only)
    rows=source_metadata(manifest,args.dataset_root,task['preparation']['dataset_version'])
    originals=protected_originals(dataset,task,args.source_audit,args.dataset_root)
    def verify_current_source():
        return verify_review(args.source_review,rows,manifest,args.source_audit) if args.source_review else verify_audit(args.source_audit,rows,manifest,current_bytes=True)
    audit=verify_current_source()
    if args.source_review:originals[str(args.source_review.resolve())]=audit['source_review_sha256']
    if args.source_review:
        review_receipt=json.loads(args.source_review.read_text(encoding='utf-8'))
        if review_receipt.get('auditor_snapshot'):originals[review_receipt['auditor_snapshot']]=review_receipt['auditor_snapshot_sha256']
    originals[audit['development_features']]=audit['development_features_sha256'];originals[audit['import_manifest']]=audit['import_manifest_sha256']
    reference_excluded=set(audit.get('excluded_source_reference_video_ids',[]))
    view,excluded=development_view([r for r in rows if r['split']=='test' or r['group_id'] not in reference_excluded],audit)
    excluded=[r for r in rows if r['group_id'] in reference_excluded]+excluded
    selected=select_development(view,args.seed,args.max_train_videos,args.max_val_videos)
    run=DevelopmentRun(args.model_id,echo_ef.TASK_ID,vars(args),args.output)
    candidate_rows=selected+[r for r in rows if r['split']=='test']
    split_path=run.child('split-manifest.csv');save_rows(split_path,candidate_rows)
    save_rows(run.child('selected-development-manifest.csv'),selected)
    if excluded:save_rows(run.child('excluded-serving-incompatible-development.csv'),excluded)
    version=hashlib.sha256((task['preparation']['dataset_version']+':'+sha256_file(split_path)).encode()).hexdigest()
    snapshot={'originals':originals,'rights':rights,'source_dataset_version':task['preparation']['dataset_version'],'development_view_version':version,
        'source_code_sha256':sha256_file(Path(__file__)),'data_code_sha256':sha256_file(ROOT/'ml_training/echo_data.py'),
        'reader_sha256':sha256_file(Path(echo.__file__)),'source_split_counts':dict(Counter(r['split'] for r in rows)),
        'view_split_counts':dict(Counter(r['split'] for r in view)),'selected_split_counts':dict(Counter(r['split'] for r in selected)),
        'excluded_serving_incompatible_development_videos':len(excluded),'protected_test_videos':sum(r['split']=='test' for r in rows),
        'source_geometry_and_copy_review':None if not args.source_review else {'path':str(args.source_review.resolve()),'sha256':audit['source_review_sha256'],
            'excluded_development_videos':len(reference_excluded),'original_failed_source_statuses_preserved':audit['statuses']},
        'original_publisher_archive_physically_reverified':False,'test_feature_rows':0,'clinical_validation':False,
        'training_protocol':protocol_binding}
    run.write_json('source-snapshot.json',snapshot)
    if args.prepare_only:
        assert_preserved(originals)
        run.write_json('preparation.json',{'status':'PREPARED_NOT_TRAINED','fit_blockers':[] if rights['authorized'] and task['training_eligible'] else ['ECHO_RESEARCH_AUTHORIZATION_REQUIRED'],
            'source_videos_decoded_during_preparation':0,'medical_models_constructed':0,'models_promoted':0});return 0
    torch.set_num_threads(args.threads);set_seed(args.seed)
    if args.algorithm=='motion_ridge':
        payload,prediction,truth,indices,comparisons,best=motion_fit(selected,audit,args.ridge_alphas,args.motion_family,args.threads)
        selected_val=[selected[int(i)] for i in indices]
        checkpoint=run.child('model.npz')
        with checkpoint.open('xb') as handle:np.savez_compressed(handle,**payload)
        run.write_json('comparisons.json',{'candidates':comparisons,'selected_index':best,'selection':'reused validation MAE; include training-only constant baselines',
            'test_used':False,'independent_superiority_established':False})
        context={'kind':'echo_native_motion_ridge','feature_version':FEATURE_VERSION,'family':args.motion_family,'selected_candidate':comparisons[best]}
        history=[]
    else:
        identity={**snapshot,'algorithm':args.algorithm,'epochs':args.epochs,'batch_size':args.batch_size,'workers':args.workers,'statistics_videos':args.statistics_videos,
            'loss':args.loss,'lr':args.lr,'weight_decay':args.weight_decay,'seed':args.seed,'threads':args.threads,
            'device':args.device,'amp':bool(args.amp),'initialization':args.initialization}
        trained=neural_fit(args,run,selected,audit,identity)
        if trained is None:
            verify_current_source();assert_preserved(originals)
            run.write_json('interrupted.json',{'status':'CONTROLLED_EPOCH_INTERRUPTION','models_promoted':0});return 0
        payload,prediction,truth,selected_val,history,best_epoch,statistics_ids=trained
        payload.update(task_id=echo_ef.TASK_ID,dataset_version=version,source_dataset_version=task['preparation']['dataset_version'])
        checkpoint,_=run.save_checkpoint(payload)
        context={'kind':'echo_ef_regressor','arch':echo.ARCH,'loss':args.loss,'best_epoch':best_epoch,'training_statistics_video_ids':statistics_ids,
            'selection':'centre-clip validation MAE','final_validation':'serving-compatible multi-clip average'}
    metrics=regression_metrics(truth,prediction)
    report=run.write_json('report.json',{**snapshot,'model_id':args.model_id,'algorithm':args.algorithm,'context':context,'validation':metrics,'history':history,
        'validation_gate_coverage_full_source':{'accepted':sum(r['split']=='val' and r['serving_gate']=='ACCEPTED' for r in audit['records']),
            'total':sum(r['split']=='val' for r in rows)},'test_model_predictions':0,'models_promoted':0,'independent_superiority_established':False})
    preprocessing=run.write_json('preprocessing.json',{'algorithm':args.algorithm,'feature_version':FEATURE_VERSION if args.algorithm=='motion_ridge' else 'echonet-native-clip32-period2-train-zscore-v1',
        'size':[112,112],'resizing':False,'envelope':audit['envelope'],'source_dataset_version':task['preparation']['dataset_version'],
        'development_view_version':version,'labels_volumes_or_tracings_used_as_predictor_features':False})
    labels=run.write_json('labels.json',{'endpoint':'left ventricular ejection fraction','unit':'percent','source':'FileList.csv EF; no independent final cohort'})
    thresholds=run.write_json('thresholds.json',{'primary_endpoint':'continuous EF','classification_thresholds_optimized':False,'secondary_fixed_threshold_ef_percent':50,'abstention':None})
    calibration=run.write_json('calibration.json',{'status':'UNCALIBRATED_CONTINUOUS_ESTIMATE','independent_assessment':False})
    card=run.write_text('model-card.md',f'# EchoNet development candidate\n\nAlgorithm {args.algorithm}; validation MAE {metrics["mae"]:.6f} EF points, R2 {metrics["r2"]}.\n\n'
        +dataset['license']['name']+'\n\nOuyang D, He B, Ghorbani A, et al. Nature 580:252-256 (2020). https://echonet.github.io/dynamic/\n\n'
        +'No videos are redistributed. Existing recorded personal non-commercial research authorization applies; no clinical permission or independent validation is established.\n\n'
        +'Reused development validation; all original test videos reserved. No model promotion or 98-percent accuracy claim.\n')
    with run.child('predictions-validation.csv').open('x',newline='',encoding='utf-8') as handle:
        writer=csv.writer(handle);writer.writerow(['group_id','reference_ef','estimated_ef'])
        writer.writerows([[r['group_id'],float(y),float(p)] for r,y,p in zip(selected_val,truth,prediction)])
    verify_current_source();assert_preserved(originals)
    run.candidate({'weights':checkpoint,'preprocessing':preprocessing,'labels':labels,'thresholds':thresholds,'calibration':calibration,
        'evaluation':report,'split_manifest':split_path,'model_card':card})
    return 0


if __name__=='__main__':raise SystemExit(main())
