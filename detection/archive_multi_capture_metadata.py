"""Preserve per-source frame/ID/calibration records for detection dataset provenance."""
import hashlib,json,math,shutil
from collections import Counter,defaultdict
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]; WORK=ROOT/'runs/multi-facility-20261202'
DATA=WORK/'dataset-v2'; OUT=WORK/'source-metadata'
rows=json.loads((DATA/'manifest.json').read_text(encoding='utf8'))
if OUT.exists() and any(OUT.iterdir()): raise ValueError('Preserve earlier metadata archive')
OUT.mkdir(parents=True,exist_ok=True)
issues=[]; index=[]; sessions={}; counts=Counter(); views=defaultdict(set); scene_splits=defaultdict(set)
for row in rows:
    session=Path(row['source_session']); key=str(session)
    if key not in sessions:
        files={name:session/name for name in ('camera.json','control_points.json','ground_truth.jsonl')}
        missing=[name for name,path in files.items() if not path.is_file()]
        if missing: issues.append({'session':key,'missing':missing}); sessions[key]=None; continue
        archive=OUT/hashlib.sha256(key.encode('utf8')).hexdigest()[:20]; archive.mkdir()
        for name,path in files.items(): shutil.copyfile(path,archive/name)
        camera=json.loads(files['camera.json'].read_text(encoding='utf-8-sig'))
        controls=json.loads(files['control_points.json'].read_text(encoding='utf-8-sig'))
        records=[json.loads(x) for x in files['ground_truth.jsonl'].read_text(encoding='utf-8-sig').splitlines() if x.strip()]
        sessions[key]=(archive,camera,controls,records)
    if sessions[key] is None: continue
    archive,camera,controls,records=sessions[key]
    matches=[r for r in records if r['frame']==row['source_frame']]
    if len(matches)!=1: issues.append({'session':key,'missing_or_duplicate_frame':row['source_frame']}); continue
    frame=matches[0]; objects=frame.get('objects',[])
    if not isinstance(frame.get('timestamp'),(float,int)) or not math.isfinite(frame['timestamp']): issues.append({'session':key,'invalid_timestamp':True})
    if not all(isinstance(o.get('track_id'),int) for o in objects): issues.append({'session':key,'invalid_track_id':True})
    matrix=camera.get('world_to_camera_cv',[])
    if len(matrix)!=12 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in matrix): issues.append({'session':key,'invalid_extrinsics':True})
    if not all(isinstance(camera.get(k),(int,float)) and camera[k]>0 for k in ('fx','fy')): issues.append({'session':key,'invalid_intrinsics':True})
    pose=tuple(round(x,4) for x in camera.get('position',[])+camera.get('rotation_euler_deg',[]))
    views[row['split']].add(pose); scene_splits[camera.get('scene','unknown')].add(row['split'])
    counts[row['split']]+=1; counts['source_frames']+=len(records)
    index.append({'image':row['image'],'split':row['split'],'seed':row['seed'],'source_session':key,'source_frame':row['source_frame'],
        'timestamp':frame['timestamp'],'unity_camera_id':camera.get('camera_id'),'scene':camera.get('scene'),
        'track_ids':[{'track_id':o['track_id'],'class_name':o['class_name']} for o in objects],
        'camera_json':str((archive/'camera.json').relative_to(WORK)),
        'control_points_json':str((archive/'control_points.json').relative_to(WORK)),
        'ground_truth_jsonl':str((archive/'ground_truth.jsonl').relative_to(WORK)),
        'source_frames_in_session':len(records)})
summary={'dataset_images':len(rows),'indexed':len(index),'unique_source_sessions':len(sessions),'issues':issues,
         'pose_counts':{k:len(v) for k,v in views.items()},
         'exact_pose_cross_split':{f'{a}-{b}':len(views[a]&views[b]) for a,b in [('train','val'),('train','test'),('val','test')]},
         'scene_splits':{k:sorted(v) for k,v in scene_splits.items()},
         'warning':'These are synthetic camera parameters, not real CCTV calibration. A single-frame session with an ID cannot establish tracking continuity.'}
(OUT/'index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in summary.items() if k!='issues'}),'issues',len(issues),flush=True)
if issues: raise ValueError('Incomplete metadata; inspect summary')
