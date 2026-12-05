"""Combine the conservative base and separately generated multi-object captures."""
from __future__ import annotations
import hashlib,json,shutil
from collections import Counter,defaultdict
from pathlib import Path
import yaml
from detection.dataset import check_dataset

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'runs/multi-facility-20261202'
BASE=WORK/'prepared-base'
CAPTURE=ROOT/'simulation/TwinSightSim/TwinSightExport/multi-facility-road-20261202'
OUT=WORK/'dataset-v2'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    if OUT.exists() and any(OUT.iterdir()): raise ValueError('Never overwrite a dataset')
    if not (CAPTURE/'capture-complete.txt').is_file(): raise ValueError('Unity capture is incomplete')
    plan=[json.loads(s) for s in (CAPTURE/'capture-plan.jsonl').read_text(encoding='utf8').splitlines() if s.strip()]
    if len(plan)!=640 or len({p['seed'] for p in plan})!=640 or len({p['session'] for p in plan})!=640:
        raise ValueError('Unexpected capture count or non-unique session/seed')
    rows=json.loads((BASE/'manifest.json').read_text(encoding='utf8')); exclusions=[]
    OUT.mkdir(parents=True,exist_ok=True)
    seen=defaultdict(set); output=[]; digest_index={}
    def add(split,image,label,meta):
        digest=sha(image)
        for name,val in [('seed',meta['seed']),('session',meta['source_session']),('sha256',digest)]: seen[(name,str(val))].add(split)
        if digest in digest_index:
            previous=digest_index[digest]
            if previous['split']!=split or previous['label']!=label: raise ValueError('Duplicate image with conflicting split or label')
            exclusions.append({'session':str(meta['source_session']),'split':split,'variant':meta['variant'],
                               'reasons':['same_split_exact_duplicate'],'sha256':digest})
            return
        digest_index[digest]={'split':split,'label':label}
        target=OUT/'images'/split/(digest[:24]+'.jpg'); lab=OUT/'labels'/split/(digest[:24]+'.txt')
        target.parent.mkdir(parents=True,exist_ok=True); lab.parent.mkdir(parents=True,exist_ok=True)
        if target.exists(): raise ValueError('Image name collision')
        shutil.copyfile(image,target); lab.write_text(label,encoding='utf8')
        output.append({**meta,'split':split,'sha256':digest,'image':str(target.relative_to(OUT)),'label':str(lab.relative_to(OUT))})
    for r in rows:
        if r['split'] not in ('train','val'): raise ValueError('Original test must not enter training')
        image=BASE/r['image']; label=BASE/r['label']
        if sha(image)!=r['sha256']: raise ValueError('Base image changed')
        add(r['split'],image,label.read_text(encoding='utf8'),{**r,'origin':'filtered_previous'})
    cases={
        'DelineatorNormal':Counter(delineator_normal=5),
        'DelineatorBroken':Counter(delineator_normal=4,delineator_broken=1),
        'DelineatorFallen':Counter(delineator_normal=4,delineator_fallen=1),
        'GuardrailNormal':Counter(guardrail_normal=3),
        'GuardrailBent':Counter(guardrail_normal=2,guardrail_abnormal=1),
        'GuardrailBentOpposite':Counter(guardrail_normal=2,guardrail_abnormal=1),
        'GuardrailBroken':Counter(guardrail_normal=2,guardrail_abnormal=1),
        'GuardrailDisplaced':Counter(guardrail_normal=2,guardrail_abnormal=1),
        'ManholeNormal':Counter(manhole_normal=1),
        'ManholeOpen':Counter(manhole_abnormal=1),
        'ManholeDisplaced':Counter(manhole_abnormal=1),
        'Normal':Counter(), 'Small':Counter(pothole=1), 'Wide':Counter(pothole=1),
        'Elongated':Counter(pothole=1), 'Cluster':Counter(pothole=2),
        'SmallBlock':Counter(debris=1), 'LargeBlock':Counter(debris=1),
        'FlatSlab':Counter(debris=1), 'MultipleBlocks':Counter(debris=2),
    }
    for p in plan:
        session=CAPTURE/p['session']; records=[json.loads(s) for s in (session/'ground_truth.jsonl').read_text(encoding='utf-8-sig').splitlines() if s.strip()]
        if len(records)!=1: raise ValueError('Expected exactly one frame per session')
        r=records[0]; why=[]
        if r['scenario']['seed']!=p['seed'] or r['scenario']['scenario_variant']!=p['variant'] and p['kind']!='normal_road': why.append('seed_or_variant_mismatch')
        if r['lighting']['time_of_day']!='Day': why.append('not_day')
        if any(o['class_name'] in ('car','truck','bus','motorcycle','person') for o in r['objects']): why.append('tracked_vehicle_or_person')
        objects=[o for o in r['objects'] if o['class_name'] in NAMES]
        if Counter(o['class_name'] for o in objects)!=cases[p['variant']]: why.append('missing_or_extra_labelled_objects')
        w,h=r['width'],r['height']; labels=[]
        for obj in objects:
            x1,y1,x2,y2=obj['bbox_xyxy']
            if obj.get('truncated') or min(x2-x1,y2-y1)*512/max(w,h)<4: why.append('truncated_or_under_4px')
            labels.append(f"{NAMES.index(obj['class_name'])} {(x1+x2)/(2*w):.9f} {(y1+y2)/(2*h):.9f} {(x2-x1)/w:.9f} {(y2-y1)/h:.9f}\n")
        if why:
            exclusions.append({'session':p['session'],'split':p['split'],'variant':p['variant'],'reasons':sorted(set(why))}); continue
        add(p['split'],session/r['image'],''.join(labels),{'origin':'new_multi_facility','seed':p['seed'],
            'source_session':str(session),'source_frame':r['frame'],'variant':p['variant'],'kind':p['kind'],
            'camera_fov':p['camera_fov'],'normal_companions':p['normal_companions'],'target_world':p['target_world'],
            'companion_x':p['companion_x'],'visibility':'not_measured'})
    if any(len(v)>1 for v in seen.values()): raise ValueError('Cross-split seed/session/hash leakage')
    for split in ('train','val','test'):
        if not any(r['split']==split and r['origin']=='new_multi_facility' for r in output): raise ValueError('Missing new split')
    config={'path':str(OUT.resolve()),'names':dict(enumerate(NAMES)),**{s:f'images/{s}' for s in ('train','val','test')}}
    (OUT/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False),encoding='utf8')
    (OUT/'manifest.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')
    (WORK/'capture-exclusions.json').write_text(json.dumps(exclusions,ensure_ascii=False,indent=2),encoding='utf8')
    _,report=check_dataset(OUT/'dataset.yaml')
    (WORK/'dataset-report.json').write_text(json.dumps({'check':report,'excluded':dict(Counter(z for e in exclusions for z in e['reasons'])),
        'warning':'Synthetic visibility and geometry need human review. A disjoint synthetic seed is not evidence of real-camera generalization.'},indent=2),encoding='utf8')
    print('PREPARED',json.dumps({s:report['splits'][s] for s in ('train','val','test')}),flush=True)

if __name__=='__main__': main()
