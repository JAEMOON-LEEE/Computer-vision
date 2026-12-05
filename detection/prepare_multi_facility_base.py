"""Create a separate, conservative train/val base; never change source data."""
from __future__ import annotations
import hashlib,json,shutil
from collections import Counter,defaultdict
from pathlib import Path
from PIL import Image
import yaml

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'runs/centerline-near-20261118/dataset'
AUDIT=ROOT/'runs/latest-dataset-audit-20261202-v2/box_triage.json'
OUT=ROOT/'runs/multi-facility-20261202/prepared-base'
NAMES=['pothole','debris','delineator_normal','delineator_broken','delineator_fallen','manhole_normal','manhole_abnormal','guardrail_normal','guardrail_abnormal']

def main():
    if OUT.exists() and any(OUT.iterdir()): raise ValueError('Preserve existing preparation')
    rows=json.loads((SOURCE/'manifest.json').read_text(encoding='utf8'))
    triage=json.loads(AUDIT.read_text(encoding='utf8'))
    overlap={x['image'] for x in triage if x['overlap']>=.2}
    OUT.mkdir(parents=True,exist_ok=True)
    selected=[]; excluded=[]; counts=defaultdict(Counter); seen=defaultdict(set)
    for r in rows:
        split=r['split']; reasons=[]
        if split=='test':
            excluded.append({'image':r['image'],'split':split,'reason':['original_test_reserved']}); continue
        image=SOURCE/r['image']; label=SOURCE/r['label']
        if hashlib.sha256(image.read_bytes()).hexdigest()!=r['sha256']: raise ValueError('Original image hash mismatch')
        if r['image'] in overlap: reasons.append('projected_person_overlap_at_least_20pct')
        if r['variant']=='DelineatorMissing': reasons.append('unlabelled_missing_state')
        with Image.open(image) as im: w,h=im.size
        for line in label.read_text(encoding='utf8').splitlines():
            cls,cx,cy,bw,bh=map(float,line.split())
            if min(bw*w,bh*h)*512/max(w,h)<4: reasons.append('shorter_box_side_under_4px_at_512'); break
        if reasons:
            excluded.append({'image':r['image'],'split':split,'reason':reasons}); continue
        for key,value in [('seed',r['seed']),('session',r['source_session']),('hash',r['sha256'])]: seen[(key,value)].add(split)
        target=OUT/'images'/split/image.name; lab=OUT/'labels'/split/label.name
        target.parent.mkdir(parents=True,exist_ok=True); lab.parent.mkdir(parents=True,exist_ok=True)
        if target.exists(): raise ValueError('Image name collision')
        shutil.copy2(image,target); shutil.copy2(label,lab)
        selected.append({**r,'image':str(target.relative_to(OUT)),'label':str(lab.relative_to(OUT))})
        counts[split]['images']+=1
        for line in lab.read_text(encoding='utf8').splitlines(): counts[split][NAMES[int(line.split()[0])]]+=1
    if any(len(v)>1 for v in seen.values()): raise ValueError('Cross-split overlap')
    config={'path':str(OUT.resolve()),'names':dict(enumerate(NAMES)),'train':'images/train','val':'images/val'}
    (OUT/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False),encoding='utf8')
    (OUT/'manifest.json').write_text(json.dumps(selected,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'excluded.json').write_text(json.dumps(excluded,ensure_ascii=False,indent=2),encoding='utf8')
    report={'selected':{k:dict(v) for k,v in counts.items()},'excluded_reasons':dict(Counter(reason for r in excluded for reason in r['reason'])),
        'warning':'Conservative candidate filtering, not proof of incorrect annotation or a completed training dataset. New disjoint test scenes are still required.'}
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__': main()
