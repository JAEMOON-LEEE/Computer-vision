"""Recalculate existing predictions with exact test-image duplicates removed."""
import json
from pathlib import Path
from PIL import Image
from detection.evaluate_detection import average_precision
from detection.warnings import iou

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'runs/centerline-near-20261118/dataset'
WORK=ROOT/'runs/multi-facility-20261202'
OUT=WORK/'hard-test-review'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']
groups=json.loads((OUT/'audit.json').read_text())['exact_duplicate_groups']
excluded={name for group in groups for name in sorted(group)[1:]}
results={}
for model,pred_path in [('previous',ROOT/'runs/centerline-near-20261118/test-retrained/detections.jsonl'),('new',WORK/'overfit-audit/original-test-new/detections.jsonl')]:
    if not pred_path.exists():
        results[model]={'error':'no saved predictions'}; continue
    rows=[json.loads(line) for line in pred_path.read_text(encoding='utf8').splitlines()]
    for subset in ('all','dedup'):
        matches={name:[] for name in NAMES}; positives=dict.fromkeys(NAMES,0); total=0
        for row in rows:
            if subset=='dedup' and row['image'] in excluded: continue
            path=DATA/'images/test'/row['image']
            with Image.open(path) as im: w,h=im.size
            truth={name:[] for name in NAMES}
            for line in (DATA/'labels/test'/path.with_suffix('.txt').name).read_text().splitlines():
                if not line.strip(): continue
                c,cx,cy,bw,bh=map(float,line.split())
                truth[NAMES[int(c)]].append([(cx-bw/2)*w,(cy-bh/2)*h,(cx+bw/2)*w,(cy+bh/2)*h])
            for name in NAMES:
                boxes=truth[name]; positives[name]+=len(boxes); used=set()
                for p in sorted((p for p in row['detections'] if p['class_name']==name),key=lambda x:-x['confidence']):
                    score,ix=max(((iou(p['bbox_xyxy'],b),i) for i,b in enumerate(boxes) if i not in used),default=(0,-1))
                    matched=score>=.5
                    if matched: used.add(ix)
                    matches[name].append((p['confidence'],matched))
            total+=1
        aps={name:average_precision(matches[name],positives[name]) for name in NAMES}
        results.setdefault(model,{})[subset]={'images':total,'mAP50':sum(v for v in aps.values() if v is not None)/sum(v is not None for v in aps.values()),'AP50':aps}
(OUT/'dedup_sensitivity.json').write_text(json.dumps(results,indent=2),encoding='utf8')
print(json.dumps(results,indent=2))
