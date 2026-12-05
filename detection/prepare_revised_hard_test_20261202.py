"""Build a new held-out detection test from previously evaluated test-only captures."""
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import yaml
from PIL import Image
from detection.dataset import check_dataset

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'runs/multi-facility-20261202'
OLD = ROOT/'runs/centerline-near-20261118/dataset'
NEW = WORK/'dataset-v2'
OUT = WORK/'revised-hard-test-20261202'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen',
       'manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    if OUT.exists(): raise ValueError('Output already exists; preserve previous results')
    old_rows=json.loads((OLD/'manifest.json').read_text(encoding='utf8'))
    new_rows=json.loads((NEW/'manifest.json').read_text(encoding='utf8'))
    triage=json.loads((ROOT/'runs/latest-dataset-audit-20261202-v2/box_triage.json').read_text(encoding='utf8'))
    overlaps={r['image'] for r in triage if r['split']=='test' and r['overlap']>=.2}
    groups=json.loads((WORK/'hard-test-review/audit.json').read_text(encoding='utf8'))['exact_duplicate_groups']
    by_name={Path(r['image']).name:r for r in old_rows if r['split']=='test'}
    ambiguous={name for group in groups if {'Normal','DelineatorMissing'}.issubset({by_name[n]['variant'] for n in group}) for name in group}
    excluded=[]; accepted=[]; seen=set(); seen_seeds=set(); seen_sessions=set()
    heldout=[(OLD,r) for r in old_rows if r['split']=='test'] + [(NEW,r) for r in new_rows if r['split']=='test' and r.get('kind')=='pothole']
    trainval=[r for r in new_rows if r['split'] in ('train','val')]
    train_hashes={r['sha256'] for r in trainval}; train_seeds={r['seed'] for r in trainval}; train_sessions={r['source_session'] for r in trainval}
    counts=Counter()
    for source,row in heldout:
        p=source/row['image']; label=source/row['label']; reasons=[]
        name=p.name; text=label.read_text(encoding='utf8'); lines=[s for s in text.splitlines() if s.strip()]
        sha=digest(p)
        if sha != row['sha256']: raise ValueError(f'Image changed {p}')
        if sha in train_hashes or row['seed'] in train_seeds or row['source_session'] in train_sessions: raise ValueError(f'Training/validation overlap: {p}')
        if row['variant']=='DelineatorMissing': reasons.append('missing_pole_not_detectable_by_current_class_set')
        if source==OLD and name in ambiguous: reasons.append('identical_normal_and_missing_scenario')
        if source==OLD and row['image'] in overlaps: reasons.append('person_or_vehicle_projected_overlap_candidate')
        if sha in seen: reasons.append('exact_duplicate')
        with Image.open(p) as img: width,height=img.size
        for line in lines:
            c,cx,cy,bw,bh=map(float,line.split())
            if int(c)==0 and (min(bw*width,bh*height)*512/max(width,height)<4 or bw<.005 or bh<.005):
                reasons.append('pothole_under_size_threshold')
        if reasons:
            excluded.append({'source':str(source),'image':row['image'],'variant':row['variant'],'reasons':sorted(set(reasons))})
            counts.update(set(reasons)); continue
        if row['seed'] in seen_seeds or row['source_session'] in seen_sessions: raise ValueError('Duplicate scenario seed or session')
        seen.add(sha); seen_seeds.add(row['seed']); seen_sessions.add(row['source_session'])
        img_out=OUT/'images/test'/(sha[:24]+'.jpg'); lbl_out=OUT/'labels/test'/(sha[:24]+'.txt')
        img_out.parent.mkdir(parents=True,exist_ok=True); lbl_out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,img_out); lbl_out.write_text(text,encoding='utf8')
        accepted.append({**row,'source_dataset':str(source),'source_image':row['image'],'source_label':row['label'],
                         'image':str(img_out.relative_to(OUT)),'label':str(lbl_out.relative_to(OUT)),'sha256':sha})
    if not accepted: raise ValueError('Empty test')
    config={'path':str(OUT),'names':dict(enumerate(NAMES)),
            'train':str(NEW/'images/train'),'val':str(NEW/'images/val'),'test':'images/test'}
    (OUT/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False),encoding='utf8')
    (OUT/'manifest.json').write_text(json.dumps(accepted,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'excluded.json').write_text(json.dumps(excluded,ensure_ascii=False,indent=2),encoding='utf8')
    _,report=check_dataset(OUT/'dataset.yaml')
    stats={'heldout_candidates':len(heldout),'accepted':len(accepted),
           'old':sum(r['source_dataset']==str(OLD) for r in accepted),'added_close':sum(r['source_dataset']==str(NEW) for r in accepted),
           'exclusion_reasons':dict(counts),'dataset_check':report,
           'warning':'Both test sources were evaluated previously; same synthetic city and similar cameras, not independent CCTV or an untouched test. Filtering small objects changes the target distribution.'}
    (OUT/'audit.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(stats,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
