"""Matched P2/P3 continuation experiment; preserves existing checkpoints."""
import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path
import torch
from ultralytics import YOLO
from ultralytics.models.yolo.detect import DetectionTrainer
from detection.dataset import check_dataset

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'runs/p2-experiment-20261203'
DATA=ROOT/'runs/multi-facility-20261202/dataset-v2/dataset.yaml'
BASE=ROOT/'runs/multi-facility-20261202/training/weights/best.pt'
YAML=ROOT/'detection/models/yolo11n-p2-twinsight.yaml'
EXPECTED='baa7b05acbf206d69165035599b2bd9d5e0bc6db3b85b2a6da1c8a4a26ae51f1'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def p2_model(base):
    torch.manual_seed(261203)
    target=YOLO(str(YAML),task='detect')
    src=base.model.state_dict(); dst=target.model.state_dict(); copied={}; skipped=[]
    # Whole equivalent blocks only; never rely on coincidentally matching layer indices.
    mapping={**{i:i for i in range(17)}, 17:23, 19:25, 20:26, 22:28}
    def transfer(prefix_old,prefix_new):
        keys=[k for k in src if k.startswith(prefix_old)]
        candidates=[(k,prefix_new+k[len(prefix_old):]) for k in keys]
        if not keys or any(t not in dst or src[s].shape!=dst[t].shape for s,t in candidates):
            skipped.append(prefix_old+' -> '+prefix_new); return
        for s,t in candidates: copied[t]=src[s]
    for old,new in mapping.items(): transfer(f'model.{old}.',f'model.{new}.')
    for branch in ('cv2','cv3'):
        for old in range(3): transfer(f'model.23.{branch}.{old}.',f'model.29.{branch}.{old+1}.')
    dst.update(copied); target.model.load_state_dict(dst,strict=True)
    target.model.names=base.model.names.copy()
    # YAML-created YOLO has no checkpoint; register the prepared model so train()
    # passes these exact weights to its newly constructed trainer model.
    target.load(target.model)
    strides=[int(v) for v in target.model.stride.tolist()]
    if strides != [4,8,16,32]: raise ValueError(f'Unexpected P2 strides {strides}')
    return target,{'strides':strides,'transferred_tensors':len(copied),'target_tensors':len(dst),'skipped_blocks':skipped,
                   'new_branch':'random initialization; no training on test data'}

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--model',choices=['p2','control'],required=True)
    parser.add_argument('--smoke',action='store_true'); parser.add_argument('--resume',action='store_true'); args=parser.parse_args()
    if sha(BASE)!=EXPECTED: raise ValueError('Unexpected source weights')
    torch.set_num_threads(4); base=YOLO(str(BASE))
    if base.names!=dict(enumerate(NAMES)): raise ValueError('Class names do not match')
    if args.model=='p2': model,transfer=p2_model(base)
    else: model=base; transfer={'strides':[int(v) for v in base.model.stride.tolist()],'initial':'all original weights'}
    if args.smoke:
        model.model.eval()
        with torch.no_grad(): model.model(torch.zeros(1,3,512,512))
        print('SMOKE_OK',json.dumps(transfer),flush=True); return
    run_name='p2-transfer' if args.model=='p2' else args.model
    output=WORK/run_name
    if args.resume:
        checkpoint=output/'weights/last.pt'
        if args.model!='p2' or not checkpoint.is_file(): raise ValueError('No resumable P2 checkpoint')
        recovery=WORK/'p2-interruption-backup'
        if recovery.exists(): raise ValueError('Existing interruption backup must be preserved')
        recovery.mkdir(parents=True)
        for item in ('weights/last.pt','weights/best.pt','results.csv','args.yaml'):
            src=output/item
            if src.is_file():
                dest=recovery/item; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest)
        model=YOLO(str(checkpoint))
        if model.ckpt.get('optimizer') is None or model.ckpt.get('epoch')!=2: raise ValueError('Checkpoint is not resumable after third epoch')
    elif output.exists(): raise ValueError('Existing experiment is preserved')
    resolved,checked=check_dataset(DATA)
    WORK.mkdir(parents=True,exist_ok=True)
    (WORK/(args.model+'-initialization.json')).write_text(json.dumps(transfer,indent=2),encoding='utf8')
    class HeadlessTrainer(DetectionTrainer):
        def get_dataset(self): return {**resolved,'nc':len(resolved['names']),'channels':3,'yaml_file':str(DATA)}
        def get_model(self, cfg=None, weights=None, verbose=True):
            if weights is None: raise ValueError('Prepared starting weights were not passed to trainer')
            result=super().get_model(cfg=cfg,weights=weights,verbose=verbose)
            expected=weights.state_dict(); actual=result.state_dict()
            if expected.keys()!=actual.keys() or any(not torch.equal(v.float(),actual[k].float()) for k,v in expected.items()):
                raise ValueError('Trainer did not receive exactly the prepared starting parameters')
            print('TRAINER_WEIGHTS_VERIFIED',len(expected),flush=True)
            return result
        def final_eval(self):
            from ultralytics.utils.torch_utils import strip_optimizer
            for path in (self.last,self.best):
                if path.exists(): strip_optimizer(path)
    def progress(trainer):
        info={'model':args.model,'epoch':trainer.epoch+1,'requested':6,
              'metrics':{k:float(v) for k,v in trainer.metrics.items()}}
        (WORK/(args.model+'-progress.json')).write_text(json.dumps(info,indent=2),encoding='utf8')
        print('EPOCH',json.dumps(info),flush=True)
    model.add_callback('on_fit_epoch_end',progress)
    model.train(trainer=HeadlessTrainer,data=str(DATA),epochs=6,batch=8,imgsz=512,device='cpu',workers=0,resume=args.resume,
                seed=261203,deterministic=True,freeze=10,patience=8,mosaic=0,degrees=0,translate=.02,scale=.05,
                hsv_h=0,hsv_s=.05,hsv_v=.1,fliplr=0,flipud=0,project=str(WORK),name=run_name,plots=False,save=True)
    best=output/'weights/best.pt'
    with (output/'results.csv').open() as stream: completed=len(list(csv.DictReader(stream)))
    if completed!=6 or not best.exists(): raise ValueError('Training incomplete')
    result={'model':args.model,'epochs':completed,'base_sha256':EXPECTED,'sha256':sha(best),'test_used_for_training':False,'synthetic_only':True}
    (WORK/(args.model+'-complete.json')).write_text(json.dumps(result,indent=2),encoding='utf8')
    print('TRAINING_COMPLETE',json.dumps(result),flush=True)

if __name__=='__main__': main()
