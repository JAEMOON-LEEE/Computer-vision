"""Train only after the new dataset and visual checks are complete."""
import csv,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
import torch
from ultralytics import YOLO
from ultralytics.models.yolo.detect import DetectionTrainer
from detection.dataset import check_dataset

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'runs/multi-facility-20261202'; DATA=WORK/'dataset-v2/dataset.yaml'
INITIAL=ROOT/'runs/centerline-near-20261118/training/weights/best.pt'; OUT=WORK/'training'
EXPECTED='d5fb75fc142eb5f8e5da3b675d010b70784255630be743dcbd1533f91a9664d4'
if OUT.exists(): raise ValueError('Preserve the existing training run')
if not (WORK/'capture-visual-review.json').is_file(): raise ValueError('Capture visual review is required before training')
review=json.loads((WORK/'capture-visual-review.json').read_text(encoding='utf8'))
if review.get('ready_for_exploratory_training') is not True: raise ValueError('Capture visual review did not approve the dataset')
if hashlib.sha256(INITIAL.read_bytes()).hexdigest()!=EXPECTED: raise ValueError('Unexpected starting model')
resolved,checked=check_dataset(DATA)
torch.set_num_threads(4)
class HeadlessTrainer(DetectionTrainer):
    def get_dataset(self): return {**resolved,'nc':len(resolved['names']),'channels':3,'yaml_file':str(DATA)}
    def final_eval(self):
        from ultralytics.utils.torch_utils import strip_optimizer
        for path in (self.last,self.best):
            if path.exists(): strip_optimizer(path)
model=YOLO(str(INITIAL))
def progress(trainer):
    data={'epoch':trainer.epoch+1,'requested':12,'at':datetime.now(timezone.utc).isoformat(),
          'metrics':{k:float(v) for k,v in trainer.metrics.items()}}
    (WORK/'training-progress.json').write_text(json.dumps(data,indent=2),encoding='utf8')
    print('EPOCH',trainer.epoch+1,'of 12',flush=True)
model.add_callback('on_fit_epoch_end',progress)
model.train(trainer=HeadlessTrainer,data=str(DATA),epochs=12,batch=8,imgsz=512,device='cpu',workers=0,
            seed=261202,deterministic=True,freeze=10,patience=8,mosaic=0,degrees=0,translate=.02,scale=.05,
            hsv_h=0,hsv_s=.05,hsv_v=.1,fliplr=0,flipud=0,project=str(WORK),name='training',plots=False,save=True)
best=OUT/'weights/best.pt'
if not best.is_file(): raise ValueError('Training has not produced weights')
with (OUT/'results.csv').open(encoding='utf8') as stream: epochs=len(list(csv.DictReader(stream)))
result={'epochs_completed':epochs,'weights':str(best),'sha256':hashlib.sha256(best.read_bytes()).hexdigest(),
        'initial_sha256':EXPECTED,'test_used_for_training':False,'synthetic_only':True,'production_ready':False}
(WORK/'training-complete.json').write_text(json.dumps(result,indent=2),encoding='utf8')
print('TRAINING_COMPLETE',json.dumps(result),flush=True)
