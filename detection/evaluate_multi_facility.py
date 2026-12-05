"""Compare the initial and newly trained models on the same separate test set."""
import hashlib,json
from pathlib import Path
from detection.evaluate_detection import evaluate
from detection.taxonomy import model_classes
from ultralytics import YOLO

ROOT=Path(__file__).resolve().parents[1]; WORK=ROOT/'runs/multi-facility-20261202'
DATA=WORK/'dataset-v2/dataset.yaml'; OUT=WORK/'test-comparison'
weights={'previous':ROOT/'runs/centerline-near-20261118/training/weights/best.pt',
         'new':WORK/'training/weights/best.pt'}
if not (WORK/'training-complete.json').is_file(): raise ValueError('No completed training run')
if OUT.exists() and any(OUT.iterdir()): raise ValueError('Preserve existing evaluation')
expected=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen',
          'manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']
for name,path in weights.items():
    model=YOLO(str(path))
    if model.names != dict(enumerate(expected)) or model_classes(model.names) != model.names:
        raise ValueError(f'{name} model classes do not match project taxonomy')
OUT.mkdir(parents=True,exist_ok=True)
reports={}
for name,path in weights.items():
    print('START',name,flush=True)
    reports[name]=evaluate(str(DATA),str(path),OUT/name,split='test',imgsz=512)
    reports[name]['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    print('DONE',name,flush=True)
summary={'models':reports,'synthetic_only':True,'same_test':True,'iou':.5,'counts_confidence':.25,
         'note':'Newly generated, held-out seeds, same synthetic city. No real-camera or vehicle-occlusion generalization established.'}
(OUT/'comparison.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
print('COMPARISON_COMPLETE',flush=True)
