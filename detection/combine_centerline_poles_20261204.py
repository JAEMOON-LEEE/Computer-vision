"""Combine the reviewed candidate with new independently seeded Unity captures."""
import hashlib,json,shutil
from collections import Counter,defaultdict
from pathlib import Path
import yaml
from detection.dataset import check_dataset

ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT/'runs/centerline-pole-region-20261204'
CAP=ROOT/'simulation/TwinSightSim/TwinSightExport/marked-centerline-poles-20261204'
OUT=ROOT/'runs/centerline-pole-final-20261204'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']
expected={'DelineatorNormal':Counter(delineator_normal=5),'DelineatorBroken':Counter(delineator_normal=4,delineator_broken=1),
          'DelineatorFallen':Counter(delineator_normal=4,delineator_fallen=1)}
if OUT.exists(): raise ValueError('Never overwrite previous data')
if not (CAP/'capture-complete.txt').is_file(): raise ValueError('Capture unfinished')
plan=[json.loads(s) for s in (CAP/'capture-plan.jsonl').read_text(encoding='utf8').splitlines() if s.strip()]
if len(plan)!=150 or len({r['seed'] for r in plan})!=150: raise ValueError('Unexpected capture or seed count')
rows=json.loads((OLD/'manifest.json').read_text(encoding='utf8'))
seen=defaultdict(set); index={}; kept=[]; excluded=[]; objects=Counter(); scenarios=Counter()
def add(row,image,label):
    sha=hashlib.sha256(image.read_bytes()).hexdigest(); split=row['split']
    if sha in index:
        if index[sha]!=(split,label): raise ValueError('Duplicate image with different split or label')
        excluded.append({'seed':row['seed'],'variant':row['variant'],'reason':'same_split_exact_duplicate'}); return
    index[sha]=(split,label)
    for key,value in [('hash',sha),('seed',str(row['seed'])),('session',row['source_session'])]: seen[(key,value)].add(split)
    img=OUT/'images'/split/(sha[:24]+'.jpg'); lab=OUT/'labels'/split/(sha[:24]+'.txt')
    img.parent.mkdir(parents=True,exist_ok=True); lab.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(image,img); lab.write_text(label,encoding='utf8')
    kept.append({**row,'image':str(img.relative_to(OUT)),'label':str(lab.relative_to(OUT)),'sha256':sha})
    scenarios[(split,row['variant'])]+=1
for row in rows:
    add(row,OLD/row['image'],(OLD/row['label']).read_text(encoding='utf8'))
for p in plan:
    session=CAP/p['session']; frames=[json.loads(s) for s in (session/'ground_truth.jsonl').read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    if len(frames)!=1: raise ValueError('Expected one source frame')
    r=frames[0]; names=Counter(o['class_name'] for o in r['objects'])
    if p['kind']!='delineator' or names!=expected[p['variant']] or r['scenario']['seed']!=p['seed'] or r['lighting']['time_of_day']!='Day':
        raise ValueError('Unexpected scenario or objects')
    reference=r['scenario']['facility']['reference_position_world']
    if abs(reference[2]+.41)>.04 or not -6.01<=reference[0]<=-3.99: raise ValueError('Unexpected position')
    lines=[]
    for o in r['objects']:
        world=o['ground_point_world']; pixel=o['ground_point_pixel']; x=pixel[0]/r['width']; y=pixel[1]/r['height']
        if abs(world[2]+.41)>.04 or not (.30<=x<=.66 and .49<=y<=.94) or not o['ground_point_in_frame'] or o['truncated']:
            raise ValueError('Pole outside specified region')
        x1,y1,x2,y2=o['bbox_xyxy']; width=r['width']; height=r['height']
        if min(x2-x1,y2-y1)*512/max(width,height)<4: raise ValueError('Small label')
        lines.append(f"{NAMES.index(o['class_name'])} {(x1+x2)/(2*width):.9f} {(y1+y2)/(2*height):.9f} {(x2-x1)/width:.9f} {(y2-y1)/height:.9f}\n")
        objects[(p['split'],o['class_name'])]+=1
    add({'split':p['split'],'variant':p['variant'],'kind':p['kind'],'origin':'marked_centerline_new_20261204',
         'source_session':str(session),'source_frame':r['frame'],'seed':p['seed'],'target_world':p['target_world'],
         'camera_fov':p['camera_fov'],'companion_x':p['companion_x']},session/r['image'],''.join(lines))
if any(len(s)>1 for s in seen.values()): raise ValueError('Cross-split seed, scene session or hash')
(OUT/'manifest.json').write_text(json.dumps(kept,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'excluded-new.json').write_text(json.dumps(excluded,ensure_ascii=False,indent=2),encoding='utf8')
config={'path':str(OUT),'names':dict(enumerate(NAMES)),**{s:f'images/{s}' for s in ('train','val','test')}}
(OUT/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False),encoding='utf8')
_,report=check_dataset(OUT/'dataset.yaml')
result={'new_capture':len(plan),'new_added':sum(r.get('origin')=='marked_centerline_new_20261204' for r in kept),
        'counts':{f'{k[0]}:{k[1]}':v for k,v in scenarios.items() if k[1].startswith('Delineator')},
        'new_objects':{f'{k[0]}:{k[1]}':v for k,v in objects.items()},'dataset':report,'excluded':len(excluded),
        'limitations':'Single synthetic city, highly similar camera across splits; visual inspection is a sample, not all frames.'}
(OUT/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False,indent=2))
