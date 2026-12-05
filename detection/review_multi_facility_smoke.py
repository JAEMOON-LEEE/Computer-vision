"""Summarize and make annotated contact sheets for the non-training smoke capture."""
import json
from collections import Counter
from pathlib import Path
import cv2,numpy as np

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'simulation/TwinSightSim/TwinSightExport/multi-facility-road-smoke-v2-20261202'
OUT=ROOT/'runs/multi-facility-20261202/smoke-review-v2'
OUT.mkdir(parents=True,exist_ok=True)
plans=[json.loads(x) for x in (SRC/'capture-plan.jsonl').read_text(encoding='utf8').splitlines() if x.strip()]
if len(plans)!=60 or not (SRC/'capture-complete.txt').is_file(): raise ValueError('Smoke incomplete')
samples=[]; tiles=[]
colors={'delineator_normal':(70,210,30),'delineator_broken':(0,0,255),'delineator_fallen':(0,0,255),
        'guardrail_normal':(70,210,30),'guardrail_abnormal':(0,0,255),'manhole_normal':(70,210,30),
        'manhole_abnormal':(0,0,255),'pothole':(0,165,255),'debris':(0,165,255)}
for p in plans:
    session=SRC/p['session']; rows=[json.loads(x) for x in (session/'ground_truth.jsonl').read_text(encoding='utf-8-sig').splitlines() if x.strip()]
    if len(rows)!=1: raise ValueError('Unexpected frames')
    row=rows[0]; targets=[o for o in row['objects'] if o['class_name'] in colors]
    counts=Counter(o['class_name'] for o in targets)
    sizes=[round(min(o['bbox_xyxy'][2]-o['bbox_xyxy'][0],o['bbox_xyxy'][3]-o['bbox_xyxy'][1])*512/max(row['width'],row['height']),2) for o in targets]
    samples.append({**p,'counts':dict(counts),'short512':sizes,'truncated':sum(bool(o['truncated']) for o in targets),
                    'tracked_other':[o['class_name'] for o in row['objects'] if o['class_name'] not in colors]})
    if p['split']=='test':
        img=cv2.imdecode(np.fromfile(str(session/row['image']),np.uint8),cv2.IMREAD_COLOR)
        for o in targets:
            x1,y1,x2,y2=map(int,o['bbox_xyxy']); cv2.rectangle(img,(x1,y1),(x2,y2),colors[o['class_name']],3)
        tile=cv2.resize(img,(480,320),interpolation=cv2.INTER_AREA)
        cv2.rectangle(tile,(0,0),(480,32),(255,255,255),-1)
        cv2.putText(tile,f"{p['variant']} count:{len(targets)}",(5,22),cv2.FONT_HERSHEY_SIMPLEX,.55,(0,0,0),1,cv2.LINE_AA)
        tiles.append(tile)
for i in range(0,len(tiles),10):
    group=tiles[i:i+10]
    while len(group)<10: group.append(np.full((320,480,3),255,np.uint8))
    sheet=np.vstack([np.hstack(group[j:j+5]) for j in range(0,10,5)])
    cv2.imencode('.jpg',sheet,[cv2.IMWRITE_JPEG_QUALITY,92])[1].tofile(OUT/f'contact-{i//10+1:02}.jpg')
(OUT/'samples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding='utf8')
print('samples',len(samples),'truncated scenes',sum(x['truncated']>0 for x in samples),'under4 scenes',sum(any(v<4 for v in x['short512']) for x in samples),flush=True)
