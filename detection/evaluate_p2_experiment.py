"""Compare matched experiments on both previously used synthetic test sets."""
import argparse
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from detection.engine import Detector
from detection.evaluate_detection import average_precision
from detection.sources import decode_image
from detection.warnings import iou

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'runs/p2-experiment-20261203'
OLD=ROOT/'runs/centerline-near-20261118/dataset'
REVISED=ROOT/'runs/multi-facility-20261202/revised-hard-test-20261202'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']
GROUPS={'delineator':('delineator_normal',{'delineator_broken','delineator_fallen'}),
        'manhole':('manhole_normal',{'manhole_abnormal'}),'guardrail':('guardrail_normal',{'guardrail_abnormal'})}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--model',choices=['p2','control','original'],required=True); args=ap.parse_args()
    if args.model!='original' and not (WORK/(args.model+'-complete.json')).is_file(): raise ValueError('Training is incomplete')
    run='p2-transfer' if args.model=='p2' else 'control'
    weights=(ROOT/'runs/multi-facility-20261202/training/weights/best.pt' if args.model=='original' else WORK/run/'weights/best.pt')
    out=WORK/('evaluation-'+args.model)
    if out.exists(): raise ValueError('Preserve existing evaluation')
    out.mkdir(parents=True)
    datasets={}
    for group,root in [('hard',OLD),('revised',REVISED)]:
        rows=json.loads((root/'manifest.json').read_text(encoding='utf8'))
        datasets[group]=[(root,r) for r in rows if r['split']=='test']
    detector=Detector(str(weights),imgsz=512,conf=.001,threads=4)
    predictions={}; timings=[]
    # One warm-up, excluded from speed statistics.
    first_root,first=datasets['hard'][0]; detector.predict(decode_image(first_root/first['image']))
    with (out/'detections.jsonl').open('w',encoding='utf8') as stream:
        for dataset in datasets.values():
            for root,row in dataset:
                key=row['sha256']; path=root/row['image']
                if key in predictions: continue
                if hashlib.sha256(path.read_bytes()).hexdigest()!=key: raise ValueError('Input hash changed')
                image=decode_image(path); boxes,elapsed=detector.predict(image)
                predictions[key]={'height':image.shape[0],'width':image.shape[1],'detections':boxes}
                timings.append(elapsed)
                stream.write(json.dumps({'sha256':key,'detections':boxes,'elapsed_ms':elapsed})+'\n')
                if len(timings)%100==0: print('INFERRED',len(timings),flush=True)
    summary={}
    for group,rows in datasets.items():
        positives=Counter(); matches={n:[] for n in NAMES}; threshold={n:Counter() for n in NAMES}
        size=Counter(); alerts={k:Counter() for k in GROUPS}
        for root,row in rows:
            record=predictions[row['sha256']]; width=record['width']; height=record['height']; detections=record['detections']
            truth={n:[] for n in NAMES}
            for line in (root/row['label']).read_text(encoding='utf8').splitlines():
                if not line.strip(): continue
                c,cx,cy,bw,bh=map(float,line.split()); name=NAMES[int(c)]
                truth[name].append({'box':[(cx-bw/2)*width,(cy-bh/2)*height,(cx+bw/2)*width,(cy+bh/2)*height],
                                    'small':min(bw*width,bh*height)*512/max(width,height)<4})
            for kind,(normal,abnormal) in GROUPS.items():
                if truth[normal] and all(not truth[a] for a in abnormal):
                    alerts[kind]['scenes']+=1
                    alerts[kind]['abnormal_detected']+=int(any(d['class_name'] in abnormal and d['confidence']>=.25 for d in detections))
            for name in NAMES:
                boxes=truth[name]; positives[name]+=len(boxes); used=set(); used_threshold=set()
                for pred in sorted((d for d in detections if d['class_name']==name),key=lambda d:-d['confidence']):
                    overlap,index=max(((iou(pred['bbox_xyxy'],b['box']),i) for i,b in enumerate(boxes) if i not in used),default=(0,-1))
                    hit=overlap>=.5
                    if hit: used.add(index)
                    matches[name].append((pred['confidence'],hit))
                    if pred['confidence']>=.25:
                        threshold[name]['tp' if hit else 'fp']+=1
                        if hit: used_threshold.add(index)
                if name=='pothole':
                    for i,b in enumerate(boxes):
                        tag='under4' if b['small'] else 'atleast4'; size[tag+'_truth']+=1; size[tag+'_matched']+=int(i in used_threshold)
        classes={}
        for name in NAMES:
            tp=threshold[name]['tp']; fp=threshold[name]['fp']; n=positives[name]
            classes[name]={'ground_truth':n,'tp':tp,'fp':fp,'precision':tp/(tp+fp) if tp+fp else 0,
                           'recall':tp/n if n else 0,'AP50':average_precision(matches[name],n)}
        values=[v['AP50'] for v in classes.values() if v['AP50'] is not None]
        summary[group]={'images':len(rows),'classes':classes,'mAP50':sum(values)/len(values),'pothole_sizes':dict(size),
                        'normal_scene_alerts':{k:dict(v) for k,v in alerts.items()}}
    report={'weights':str(weights),'sha256':hashlib.sha256(weights.read_bytes()).hexdigest(),
            'iou':.5,'confidence':.25,'imgsz':512,'datasets':summary,
            'timing':{'unique_images':len(timings),'mean_ms':statistics.mean(timings),'median_ms':statistics.median(timings),
                      'description':'CPU, one image at a time, four threads; includes model prediction wrapper, excludes image loading and warm-up.'},
            'limitations':'Previously evaluated synthetic scenes from the same city and similar camera; not independent real CCTV or an untouched test.'}
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)

if __name__=='__main__': main()
