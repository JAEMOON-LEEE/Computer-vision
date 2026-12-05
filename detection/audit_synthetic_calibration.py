"""Check exported synthetic pinhole camera metadata against exported pixel points."""
import json,math
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'simulation/TwinSightSim/TwinSightExport/multi-facility-sequence-20261202'
WORK=ROOT/'runs/multi-facility-20261202'
errors={'control_points':[],'ground_points':[]}; per=[]
def project(camera,world):
    m=np.asarray(camera['world_to_camera_cv'],dtype=float).reshape(3,4)
    x,y,z=m@np.array([*world,1.0]);
    if z<=0: return None
    return np.array([camera['fx']*x/z+camera['cx'],camera['fy']*y/z+camera['cy']])
for session in sorted(p for p in SRC.iterdir() if p.is_dir()):
    camera=json.loads((session/'camera.json').read_text(encoding='utf-8-sig'))
    points=json.loads((session/'control_points.json').read_text(encoding='utf-8-sig'))['points']
    for point in points:
        if point.get('in_frame'):
            pred=project(camera,point['world'])
            if pred is not None: errors['control_points'].append(float(np.linalg.norm(pred-np.array(point['pixel']))))
    records=[json.loads(x) for x in (session/'ground_truth.jsonl').read_text(encoding='utf-8-sig').splitlines() if x.strip()]
    local=0
    for record in records:
        for obj in record['objects']:
            if not obj.get('ground_point_in_frame'): continue
            world=obj.get('ground_point_world',[]); pixel=obj.get('ground_point_pixel',[])
            if len(world)!=3 or len(pixel)!=2: continue
            pred=project(camera,world)
            if pred is not None:
                errors['ground_points'].append(float(np.linalg.norm(pred-np.array(pixel)))); local+=1
    per.append({'session':session.name,'frames':len(records),'ground_points_checked':local})
summary={'counts':{k:len(v) for k,v in errors.items()},
         'max_error_pixels':{k:max(v) if v else None for k,v in errors.items()},
         'p95_error_pixels':{k:float(np.percentile(v,95)) if v else None for k,v in errors.items()},
         'sessions':per,'warning':'Internal self-consistency of synthetic exported matrices and points only; not independent homography, real-world mapping, calibration accuracy, or tracker performance.'}
(WORK/'synthetic-camera-consistency.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in summary.items() if k!='sessions'}),flush=True)
