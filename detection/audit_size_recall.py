"""Stratify the existing latest-model test results by annotated box size."""
import json
from collections import Counter, defaultdict
from pathlib import Path
from detection.warnings import iou
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'runs/centerline-near-20261118/dataset'
OUT=ROOT/'runs/latest-dataset-audit-20261202-v2'
test=defaultdict(list)
for row in json.loads((DATA/'manifest.json').read_text(encoding='utf8')):
    if row['split']!='test': continue
    with Image.open(DATA/row['image']) as image:
        w,h=image.size
    for line in (DATA/row['label']).read_text(encoding='utf8').splitlines():
        c,cx,cy,bw,bh=map(float,line.split())
        if int(c) not in (0,1): continue
        test[Path(row['image']).name].append({'class':('pothole','debris')[int(c)],
            'bbox':[(cx-bw/2)*w,(cy-bh/2)*h,(cx+bw/2)*w,(cy+bh/2)*h],
            'short512':min(bw*w,bh*h)*512/max(w,h)})
predictions={r['image']:r['detections'] for r in (json.loads(x) for x in (ROOT/'runs/road-model-same-test-20261202/unified/detections.jsonl').read_text(encoding='utf8').splitlines())}
result=defaultdict(Counter)
for image,truths in test.items():
    for cls in ('pothole','debris'):
        gt=[item for item in truths if item['class']==cls]; used=set()
        for pred in sorted((x for x in predictions[image] if x['class_name']==cls and x['confidence']>=.25),key=lambda x:-x['confidence']):
            overlap,index=max(((iou(pred['bbox_xyxy'],x['bbox']),i) for i,x in enumerate(gt) if i not in used),default=(0,-1))
            if overlap>=.5: used.add(index)
        for index,item in enumerate(gt):
            bucket='<4px' if item['short512']<4 else '>=4px'
            result[cls][bucket+'_total']+=1
            result[cls][bucket+'_matched']+=int(index in used)
payload={k:dict(v) for k,v in result.items()}
(OUT/'test_recall_by_box_size.json').write_text(json.dumps(payload,indent=2),encoding='utf8')
print(json.dumps(payload))
