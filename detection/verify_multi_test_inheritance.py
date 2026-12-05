"""Check new holdout hashes against all recorded data used by starting weights."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; WORK=ROOT/'runs/multi-facility-20261202'
new=json.loads((WORK/'dataset-v2/manifest.json').read_text(encoding='utf8'))
test=[r for r in new if r['split']=='test']; hashes={r['sha256'] for r in test}
result={}
for name,path in [('starting_model',ROOT/'runs/centerline-near-20261118/dataset/manifest.json'),
                  ('starting_model_pretrain',ROOT/'runs/unified-yolo-20261118/dataset-no-vehicle/manifest.json')]:
    rows=json.loads(path.read_text(encoding='utf8'))
    result[name]={}
    for split in ('train','val'):
        images=[r for r in rows if r['split']==split]
        if any('sha256' not in r for r in images): raise ValueError('Missing recorded source hash')
        matches=hashes.intersection(r['sha256'] for r in images)
        result[name][split]={'images':len(images),'exact_image_matches':len(matches)}
data={'new_test_images':len(test),'recorded_hash_comparison':result,
      'warning':'Exact-image checks do not rule out similar views or shared synthetic scene.'}
(WORK/'initial-model-test-overlap.json').write_text(json.dumps(data,indent=2),encoding='utf8')
print(json.dumps(data),flush=True)
if any(v['exact_image_matches'] for x in result.values() for v in x.values()): raise ValueError('Test image seen in initial training/validation')
