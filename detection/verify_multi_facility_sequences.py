"""Audit separate Unity sequences; do not infer tracker or mapping accuracy."""
import hashlib,json,math
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'simulation/TwinSightSim/TwinSightExport/multi-facility-sequence-20261202'
WORK=ROOT/'runs/multi-facility-20261202'
DATA=WORK/'dataset-v2'
if not (SRC/'capture-complete.txt').is_file(): raise ValueError('Sequence capture incomplete')
sessions=sorted(p for p in SRC.iterdir() if p.is_dir())
if len(sessions)!=9: raise ValueError('Expected 9 separately seeded sequences')
dataset=json.loads((DATA/'manifest.json').read_text(encoding='utf8'))
dataset_hash={r['sha256'] for r in dataset}; dataset_seeds={r['seed'] for r in dataset}
summary=[]; issues=[]; splits=Counter()
for path in sessions:
    records=[json.loads(s) for s in (path/'ground_truth.jsonl').read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    camera=json.loads((path/'camera.json').read_text(encoding='utf-8-sig')); control=json.loads((path/'control_points.json').read_text(encoding='utf-8-sig'))
    if len(records)!=24 or [r['frame'] for r in records]!=list(range(24)): issues.append({'session':path.name,'issue':'frame_order_or_count'})
    times=[r['timestamp'] for r in records]
    if any(b<=a for a,b in zip(times,times[1:])): issues.append({'session':path.name,'issue':'nonincreasing_timestamps'})
    seed=records[0]['scenario']['seed']; kind=records[0]['scenario']['scenario_variant']; split=path.name.split('-')[1]; splits[split]+=1
    if seed in dataset_seeds: issues.append({'session':path.name,'issue':'seed_shared_with_detection_dataset'})
    if any(o['class_name'] in ('car','bus','truck','motorcycle') for r in records for o in r['objects']): issues.append({'session':path.name,'issue':'tracked_vehicle'})
    names={'DelineatorBroken':'delineator_broken','GuardrailBent':'guardrail_abnormal','ManholeDisplaced':'manhole_abnormal'}
    ids=[[o['track_id'] for o in r['objects'] if o['class_name']==names[kind]] for r in records]
    if not ids or len(ids[0])!=1 or not all(len(x)==1 and x[0]==ids[0][0] for x in ids): issues.append({'session':path.name,'issue':'target_id_not_continuous'})
    matching=[r['frame'] for r in records if hashlib.sha256((path/r['image']).read_bytes()).hexdigest() in dataset_hash]
    if matching: issues.append({'session':path.name,'issue':'image_shared_with_detection_dataset','frames':matching})
    visible=sum(bool(x.get('in_frame')) for x in control.get('points',[])); matrix=camera.get('world_to_camera_cv',[])
    if len(matrix)!=12 or not all(math.isfinite(x) for x in matrix) or camera.get('fx',0)<=0 or camera.get('fy',0)<=0:
        issues.append({'session':path.name,'issue':'invalid_camera_parameters'})
    summary.append({'session':path.name,'split':split,'seed':seed,'variant':kind,'frames':len(records),
                    'time_start':times[0],'time_end':times[-1], 'target_track_id':ids[0][0] if ids and ids[0] else None,
                    'camera_json':str(path/'camera.json'),'control_points_json':str(path/'control_points.json'),
                    'ground_truth_jsonl':str(path/'ground_truth.jsonl'),'control_points_in_frame':visible})
report={'sequences':summary,'splits':dict(splits),'issues':issues,
        'warning':'Unity object IDs are source ground truth, scoped to capture; these static synthetic sequences do not establish tracking performance or mapping accuracy.'}
(WORK/'sequence-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print('sequences',len(summary),'frames',sum(s['frames'] for s in summary),'issues',len(issues),'visible_control_points',Counter(s['control_points_in_frame'] for s in summary),flush=True)
if issues: raise ValueError('See sequence-audit.json')
