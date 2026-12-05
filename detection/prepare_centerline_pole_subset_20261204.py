"""Create a separate candidate dataset with delineators confined to marked road."""
import hashlib
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path
import yaml
from detection.dataset import check_dataset

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'runs/multi-facility-20261202/dataset-v2'
OUT=ROOT/'runs/centerline-pole-region-20261204'
POLES={'delineator_normal','delineator_broken','delineator_fallen'}
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']

def pole_check(row):
    session=Path(row['source_session'])
    records=[json.loads(s) for s in (session/'ground_truth.jsonl').read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    records=[x for x in records if x['frame']==row['source_frame']]
    if len(records)!=1: return ['missing_or_ambiguous_source_frame']
    record=records[0]; objects=[o for o in record['objects'] if o['class_name'] in POLES]
    labels=(SOURCE/row['label']).read_text().splitlines()
    expected=sum(int(l.split()[0]) in (2,3,4) for l in labels if l.strip())
    if expected!=len(objects): return ['pole_count_mismatch']
    facility=record.get('scenario',{}).get('facility') or {}
    ref=facility.get('reference_position_world')
    if not ref or len(ref)!=3 or abs(ref[2]+.41)>.04: return ['reference_not_on_centerline']
    for obj in objects:
        world=obj.get('ground_point_world'); pixel=obj.get('ground_point_pixel')
        if not world or len(world)!=3 or abs(world[2]+.41)>.04: return ['pole_ground_not_on_centerline']
        if not pixel or len(pixel)!=2 or not obj.get('ground_point_in_frame'): return ['pole_ground_not_visible']
        x=pixel[0]/record['width']; y=pixel[1]/record['height']
        # Conservative inner part of the user's marked foreground quadrilateral.
        if not (.30<=x<=.66 and .49<=y<=.94): return ['pole_outside_marked_foreground']
    return []

def main():
    if OUT.exists(): raise ValueError('Preserve existing output')
    rows=json.loads((SOURCE/'manifest.json').read_text(encoding='utf8'))
    kept=[]; rejected=[]; counts=defaultdict(Counter); seen=defaultdict(set)
    for row in rows:
        labels=(SOURCE/row['label']).read_text(encoding='utf8').splitlines()
        pole=any(int(l.split()[0]) in (2,3,4) for l in labels if l.strip())
        reasons=pole_check(row) if pole else []
        if reasons:
            rejected.append({'split':row['split'],'variant':row['variant'],'seed':row['seed'],'image':row['image'],'reasons':reasons})
            counts[row['split']].update(['pole_excluded']); continue
        for tag,value in [('hash',row['sha256']),('seed',str(row['seed'])),('session',row['source_session'])]: seen[(tag,value)].add(row['split'])
        digest=hashlib.sha256((SOURCE/row['image']).read_bytes()).hexdigest()
        if digest!=row['sha256']: raise ValueError('Source hash mismatch')
        dst_image=OUT/row['image']; dst_label=OUT/row['label']
        dst_image.parent.mkdir(parents=True,exist_ok=True); dst_label.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SOURCE/row['image'],dst_image); shutil.copyfile(SOURCE/row['label'],dst_label)
        kept.append(row); counts[row['split']].update(['images','pole_kept' if pole else 'other_kept'])
        if pole: counts[row['split']].update([row['variant']])
    if any(len(splits)>1 for splits in seen.values()): raise ValueError('Split leakage')
    config={'path':str(OUT),'names':dict(enumerate(NAMES)),**{s:f'images/{s}' for s in ('train','val','test')}}
    (OUT/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False),encoding='utf8')
    (OUT/'manifest.json').write_text(json.dumps(kept,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'excluded-pole-scenes.json').write_text(json.dumps(rejected,ensure_ascii=False,indent=2),encoding='utf8')
    _,checked=check_dataset(OUT/'dataset.yaml')
    report={'counts':{k:dict(v) for k,v in counts.items()},'dataset_check':checked,
            'region':'Delineator ground points: Unity centerline z=-0.41±0.04m; image x=30–66%, y=49–94%, estimated from marked reference. This is an approximation requiring visual review.',
            'warning':'Same synthetic city and similar cameras across splits; real CCTV and new-camera generalization not established.'}
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
