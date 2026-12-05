"""Read-only audit of the latest YOLO dataset and its Unity source records."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'runs/centerline-near-20261118/dataset'
OUT = ROOT / 'runs/latest-dataset-audit-20261202-v2'
NAMES = ['pothole','debris','delineator_normal','delineator_broken','delineator_fallen',
         'manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']


def overlap_fraction(a, b):
    x1,y1,x2,y2 = a; u1,v1,u2,v2 = b
    return max(0,min(x2,u2)-max(x1,u1))*max(0,min(y2,v2)-max(y1,v1))/max((x2-x1)*(y2-y1),1e-9)


def phash(image):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    small=cv2.resize(gray,(32,32),interpolation=cv2.INTER_AREA).astype(np.float32)
    dct=cv2.dct(small)[:8,:8].flatten()
    bits=dct>np.median(dct[1:])
    return sum(int(b)<<i for i,b in enumerate(bits))


def main():
    if OUT.exists() and any(OUT.iterdir()): raise ValueError('Preserve earlier audit')
    OUT.mkdir(parents=True,exist_ok=True)
    rows=json.loads((DATA/'manifest.json').read_text(encoding='utf8'))
    if len(rows)!=1872: raise ValueError('Unexpected dataset size')
    by_split=defaultdict(list); seeds=defaultdict(set); sessions=defaultdict(set); hashes=defaultdict(set)
    stats=defaultdict(Counter); issues=[]; per_image=[]; cache={}; visual=[]
    for index,row in enumerate(rows):
        split=row['split']; imagepath=DATA/row['image']; labelpath=DATA/row['label']
        item={'image':row['image'],'split':split,'seed':row['seed'],'variant':row['variant'],'origin':row['origin']}
        if not imagepath.is_file() or not labelpath.is_file():
            issues.append({**item,'issue':'missing_file'}); continue
        raw=imagepath.read_bytes(); digest=hashlib.sha256(raw).hexdigest()
        if digest!=row['sha256']: issues.append({**item,'issue':'image_hash_mismatch'})
        hashes[digest].add(split); seeds[row['seed']].add(split); sessions[row['source_session']].add(split)
        image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if image is None: issues.append({**item,'issue':'unreadable_image'}); continue
        h,w=image.shape[:2]; labels=[]
        for line in labelpath.read_text(encoding='utf8').splitlines():
            try:
                cls,cx,cy,bw,bh=map(float,line.split()); i=int(cls)
                if cls!=i or i<0 or i>=len(NAMES) or not all(np.isfinite([cx,cy,bw,bh])) or bw<=0 or bh<=0 or cx-bw/2<-.00001 or cy-bh/2<-.00001 or cx+bw/2>1.00001 or cy+bh/2>1.00001:
                    raise ValueError('invalid coordinate or class')
                labels.append((NAMES[i],[(cx-bw/2)*w,(cy-bh/2)*h,(cx+bw/2)*w,(cy+bh/2)*h]))
            except (ValueError,IndexError): issues.append({**item,'issue':'invalid_label','line':line})
        key=row['source_session']
        if key not in cache:
            path=Path(key)/'ground_truth.jsonl'
            cache[key]={json.loads(line)['frame']:json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()} if path.is_file() else {}
        src=cache[key].get(row['source_frame'])
        if src is None: issues.append({**item,'issue':'source_frame_missing'}); continue
        if (src['width'],src['height'])!=(w,h): issues.append({**item,'issue':'source_dimensions_differ'})
        if src['scenario']['seed']!=row['seed']: issues.append({**item,'issue':'source_seed_mismatch'})
        if src['lighting']['time_of_day']!='Day': issues.append({**item,'issue':'not_day'})
        objects=src.get('objects',[]); obstacles=[o for o in objects if o['class_name'] in ('car','truck','bus','motorcycle','person')]
        vehicles=[o for o in obstacles if o['class_name']!='person']
        if vehicles: issues.append({**item,'issue':'tracked_vehicle_present'})
        source_boxes=[]
        for obj in objects:
            if obj['class_name'] not in NAMES: continue
            x1,y1,x2,y2=obj['bbox_xyxy']; box=[max(0,min(w,x1)),max(0,min(h,y1)),max(0,min(w,x2)),max(0,min(h,y2))]
            if box[2]-box[0]>=2 and box[3]-box[1]>=2: source_boxes.append((obj['class_name'],box))
        unmatched=list(source_boxes)
        for cls,box in labels:
            options=[(max(abs(a-b) for a,b in zip(box,sbox)),j) for j,(sc,sbox) in enumerate(unmatched) if sc==cls]
            err,j=min(options,default=(float('inf'),-1))
            if err>.05: issues.append({**item,'issue':'label_not_matching_unity_source','class':cls,'max_pixel_error':None if j<0 else err})
            else: unmatched.pop(j)
            short=min(box[2]-box[0],box[3]-box[1])*512/max(w,h)
            obstruct=max((overlap_fraction(box,o['bbox_xyxy']) for o in obstacles),default=0)
            st=stats[cls]; st['boxes']+=1; st['lt4px_at_512']+=int(short<4); st['lt8px_at_512']+=int(short<8); st['obstacle_box_overlap_ge20pct']+=int(obstruct>=.2)
            visual.append({**item,'class':cls,'short512':round(short,2),'overlap':round(obstruct,4),'bbox':[round(x,1) for x in box]})
        for cls,box in unmatched: issues.append({**item,'issue':'unity_box_without_yolo_label','class':cls,'bbox':box})
        facility=src['scenario'].get('facility') or {}
        if row['variant']=='DelineatorMissing' and not labels:
            stats['missing_delineator']['empty_label_images']+=1
        item.update({'labels':[x[0] for x in labels],'phash':phash(image),'height':h,'width':w,
                     'unity_variant':src['scenario'].get('scenario_variant'),'facility_visibility':facility.get('visibility')})
        by_split[split].append(item); per_image.append(item)
        if index%250==0: print('audited',index,'/',len(rows),flush=True)
    pairs=Counter(); examples=[]
    for a,b in [('train','val'),('train','test'),('val','test')]:
        for x in by_split[a]:
            for y in by_split[b]:
                distance=(x['phash']^y['phash']).bit_count()
                if distance<=2:
                    pairs[a+'-'+b]+=1
                    if len(examples)<300: examples.append({'a':{k:v for k,v in x.items() if k!='phash'},'b':{k:v for k,v in y.items() if k!='phash'},'phash_distance':distance})
    tiny_images={v['image'] for v in visual if v['short512']<4}
    overlaps={v['image'] for v in visual if v['overlap']>=.2}
    summary={'images':len(rows),'readable_source_matched':sum(map(len,by_split.values())),
             'images_by_split':{k:len(v) for k,v in by_split.items()},'issues':dict(Counter(x['issue'] for x in issues)),
             'cross_split':{'exact_image_hashes':sum(len(v)>1 for v in hashes.values()),'seeds':sum(len(v)>1 for v in seeds.values()),'sessions':sum(len(v)>1 for v in sessions.values()),'phash_distance_at_most_2_pairs':dict(pairs)},
             'classes':{k:dict(v) for k,v in stats.items()},'images_with_box_short_side_lt4_at_512':len(tiny_images),
             'images_with_person_or_vehicle_box_overlap_at_least_20_percent':len(overlaps),
             'warning':'pHash pairs are review candidates, not duplicate proof; box overlap is 2D, not observed occlusion; source-to-label agreement is not visual correctness.'}
    # A stratified, deterministic selection; zoom around labeled boxes without changing data.
    chosen=[]
    for cls in NAMES:
        pool=[x for x in visual if x['class']==cls]
        for split in ('train','val','test'):
            candidates=sorted((x for x in pool if x['split']==split),key=lambda x:(x['short512'],x['image']))
            if candidates:
                chosen.extend([candidates[0],candidates[len(candidates)//2]])
    chosen=list({x['image']+'|'+x['class']:x for x in chosen}.values())
    font_path=Path('C:/Windows/Fonts/malgun.ttf')
    font=ImageFont.truetype(str(font_path),16) if font_path.exists() else ImageFont.load_default()
    for start in range(0,len(chosen),12):
        canvas=Image.new('RGB',(1600,1230),'white'); draw=ImageDraw.Draw(canvas)
        for n,item in enumerate(chosen[start:start+12]):
            x=(n%4)*400; y=(n//4)*410; im=Image.open(DATA/item['image']).convert('RGB'); W,H=im.size
            im.thumbnail((390,260)); canvas.paste(im,(x,y+30)); dr=ImageDraw.Draw(canvas)
            bx=item['bbox']; sx=im.width/W; sy=im.height/H
            dr.rectangle([x+bx[0]*sx,y+30+bx[1]*sy,x+bx[2]*sx,y+30+bx[3]*sy],outline='red',width=2)
            pad=40; crop=Image.open(DATA/item['image']).convert('RGB').crop((max(0,int(bx[0])-pad),max(0,int(bx[1])-pad),min(W,int(bx[2])+pad),min(H,int(bx[3])+pad)))
            crop.thumbnail((390,105)); canvas.paste(crop,(x,y+295))
            dr.text((x+4,y+4),f"{start+n+1:02d} {item['split']} {item['class']} {item['short512']}px",font=font,fill='black')
        canvas.save(OUT/f'contact-{start//12+1:02d}.jpg',quality=90)
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'issues.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'box_triage.json').write_text(json.dumps(visual,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'phash_pairs_sample.json').write_text(json.dumps(examples,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'visual_selection.json').write_text(json.dumps(chosen,ensure_ascii=False,indent=2),encoding='utf8')
    print('SUMMARY',json.dumps(summary,ensure_ascii=False),flush=True)


if __name__=='__main__': main()
