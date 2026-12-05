"""Audit the held-out 624-image synthetic test without changing the dataset."""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from PIL import Image, ImageDraw
from detection.warnings import iou

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'runs/centerline-near-20261118/dataset'
WORK = ROOT / 'runs/multi-facility-20261202'
OUT = WORK / 'hard-test-review'
NAMES = ['pothole', 'debris', 'delineator_normal', 'delineator_broken', 'delineator_fallen',
         'manhole_normal', 'manhole_abnormal', 'guardrail_normal', 'guardrail_abnormal']
OUT.mkdir(parents=True, exist_ok=True)
rows = [r for r in json.loads((DATA / 'manifest.json').read_text(encoding='utf8')) if r['split'] == 'test']
predfile = WORK / 'overfit-audit/original-test-new/detections.jsonl'
preds = {r['image']: r['detections'] for r in map(json.loads, predfile.read_text(encoding='utf8').splitlines())}
counts, buckets, examples = Counter(), defaultdict(Counter), []
hashes = defaultdict(list)
for row in rows:
    path = DATA / row['image']
    hashes[hashlib.sha256(path.read_bytes()).hexdigest()].append(path.name)
    counts['variant:' + (row.get('variant') or row.get('scenario') or 'unknown')] += 1
    with Image.open(path) as im:
        w, h = im.size
    truths = []
    for line in (DATA / row['label']).read_text(encoding='utf8').splitlines():
        if not line.strip():
            continue
        cls, cx, cy, bw, bh = map(float, line.split())
        truths.append({'name': NAMES[int(cls)], 'box': [(cx-bw/2)*w, (cy-bh/2)*h, (cx+bw/2)*w, (cy+bh/2)*h],
                       'short512': min(bw*w, bh*h)*512/max(w,h), 'small_axis': bw < .005 or bh < .005})
    if not truths:
        counts['empty_label'] += 1
        if row.get('variant') == 'DelineatorMissing': counts['missing_pole_empty'] += 1
    for name in NAMES:
        group = [t for t in truths if t['name'] == name]
        used = set()
        for p in sorted((p for p in preds[path.name] if p['class_name'] == name and p['confidence'] >= .25), key=lambda p: -p['confidence']):
            score, idx = max(((iou(p['bbox_xyxy'], t['box']), i) for i, t in enumerate(group) if i not in used), default=(0, -1))
            if score >= .5: used.add(idx)
        for i, t in enumerate(group):
            bucket = '<4px' if t['short512'] < 4 else '>=4px'
            buckets[name][bucket+'_total'] += 1
            buckets[name][bucket+'_matched'] += int(i in used)
            buckets[name]['axis_under_0.5pct'] += int(t['small_axis'])
            if name == 'pothole': examples.append({'image': str(path), 'variant': row.get('variant'), 'short512': t['short512'], 'matched': i in used, 'box': t['box']})

duplicates = [v for v in hashes.values() if len(v) > 1]
report = {'images':len(rows), 'counts':dict(counts), 'classes':{k:dict(v) for k,v in buckets.items()},
          'exact_duplicate_groups':duplicates, 'confidence':.25, 'iou':.5,
          'warning':'Box sizes and matches do not determine label correctness; Unity amodal boxes and small synthetic targets require visual review.'}
(OUT/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
examples.sort(key=lambda x:x['short512'])
selection = examples[:6] + examples[-6:]
sheet = Image.new('RGB',(1200,4*260),'white'); draw=ImageDraw.Draw(sheet)
for i,e in enumerate(selection):
    with Image.open(e['image']) as im:
        im=im.convert('RGB'); x1,y1,x2,y2=e['box']; cx=(x1+x2)/2; cy=(y1+y2)/2
        radius=max(65,(x2-x1)*3,(y2-y1)*3)
        crop=im.crop((max(0,int(cx-radius)),max(0,int(cy-radius)),min(im.width,int(cx+radius)),min(im.height,int(cy+radius))))
        crop.thumbnail((390,225)); left=(i%3)*400; top=(i//3)*260
        sheet.paste(crop,(left,top+25))
        draw.text((left+3,top+3), f"{Path(e['image']).stem[:12]} {e['short512']:.2f}px {'TP' if e['matched'] else 'miss'}",fill='black')
sheet.save(OUT/'pothole-crops.jpg',quality=90)
(OUT/'pothole-crops.json').write_text(json.dumps(selection,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(report,ensure_ascii=False,indent=2))
