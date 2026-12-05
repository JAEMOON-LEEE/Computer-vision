"""Report pothole detection counts by source for one revised test run."""
import json
from collections import Counter
from pathlib import Path
from PIL import Image
from detection.warnings import iou

ROOT=Path(__file__).resolve().parents[1]/'runs/multi-facility-20261202/revised-hard-test-20261202'
rows=json.loads((ROOT/'manifest.json').read_text(encoding='utf8'))
byname={Path(r['image']).name:r for r in rows}
out={}
for model in ('new','previous'):
    file=ROOT/f'evaluation-{model}/detections.jsonl'
    if not file.exists(): continue
    groups={'old':Counter(), 'close_added':Counter()}
    for line in file.read_text(encoding='utf8').splitlines():
        row=json.loads(line); meta=byname[row['image']]
        group=groups['close_added' if meta.get('kind')=='pothole' and meta.get('origin')=='new_multi_facility' else 'old']
        path=ROOT/meta['image']
        with Image.open(path) as im: w,h=im.size
        boxes=[]
        for label in (ROOT/meta['label']).read_text().splitlines():
            c,cx,cy,bw,bh=map(float,label.split())
            if int(c)==0: boxes.append([(cx-bw/2)*w,(cy-bh/2)*h,(cx+bw/2)*w,(cy+bh/2)*h])
        used=set()
        for pred in sorted((p for p in row['detections'] if p['class_name']=='pothole' and p['confidence']>=.25),key=lambda p:-p['confidence']):
            score,ix=max(((iou(pred['bbox_xyxy'],b),i) for i,b in enumerate(boxes) if i not in used),default=(0,-1))
            if score>=.5: used.add(ix)
            else: group['false_positives']+=1
        group['ground_truth']+=len(boxes); group['matched']+=len(used); group['images']+=1
    out[model]={k:dict(v) for k,v in groups.items()}
(ROOT/'pothole-source-results.json').write_text(json.dumps(out,indent=2),encoding='utf8')
print(json.dumps(out,indent=2))
