"""Check geometry and image hashes for repeated seeded captures."""
import hashlib,json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXPORT=ROOT/'simulation/TwinSightSim/TwinSightExport'
dirs=[EXPORT/'multi-facility-road-20261202',EXPORT/'multi-facility-road-replay-20261202']
plans=[]
for path in dirs:
    if not (path/'capture-complete.txt').is_file(): raise ValueError('Incomplete capture')
    plans.append({r['seed']:r for r in (json.loads(x) for x in (path/'capture-plan.jsonl').read_text(encoding='utf8').splitlines())})
counts=Counter(); differences=[]
for seed,b in plans[1].items():
    a=plans[0][seed]; pa=dirs[0]/a['session']; pb=dirs[1]/b['session']
    ra=json.loads((pa/'ground_truth.jsonl').read_text(encoding='utf-8-sig').strip()); rb=json.loads((pb/'ground_truth.jsonl').read_text(encoding='utf-8-sig').strip())
    same_plan=all(a[k]==b[k] for k in ('seed','split','kind','variant','camera_fov','normal_companions','target_world','companion_x'))
    obj=lambda r: sorted((o['class_name'],*[round(v,2) for v in o['bbox_xyxy']]) for o in r['objects'] if o['class_name'] not in ('person','car','bus','truck','motorcycle'))
    same_boxes=obj(ra)==obj(rb)
    same_image=hashlib.sha256((pa/ra['image']).read_bytes()).digest()==hashlib.sha256((pb/rb['image']).read_bytes()).digest()
    counts['scenes']+=1; counts['matching_plan']+=same_plan; counts['matching_boxes_rounded_001px']+=same_boxes; counts['matching_image_sha256']+=same_image
    if not (same_plan and same_boxes and same_image): differences.append({'seed':seed,'variant':a['variant'],'plan_matches':same_plan,'boxes_match':same_boxes,'image_matches':same_image})
result={'counts':dict(counts),'differences':differences,'note':'Image equality includes lighting, shadows and scene time. A matching plan alone does not establish bitwise image reproducibility.'}
(ROOT/'runs/multi-facility-20261202/replay-check.json').write_text(json.dumps(result,indent=2),encoding='utf8')
print(json.dumps(result['counts']),flush=True)
