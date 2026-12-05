"""Count abnormal predictions in fully normal facility test scenes.

These are scene-level counts, not an estimate of deployment false alarm rate.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'runs/multi-facility-20261202'
LABELS = ROOT / 'dataset-v2/labels/test'
COMPARISON = ROOT / 'test-comparison'
GROUPS = {
    'delineator': (2, {3, 4}, {'delineator_broken', 'delineator_fallen'}),
    'manhole': (5, {6}, {'manhole_abnormal'}),
    'guardrail': (7, {8}, {'guardrail_abnormal'}),
}

results = {}
for model in ('previous', 'new'):
    entries = [json.loads(row) for row in (COMPARISON / model / 'detections.jsonl').read_text(encoding='utf8').splitlines()]
    results[model] = {}
    for group, (normal, abnormal_ids, abnormal_names) in GROUPS.items():
        reviewed = []
        for row in entries:
            label = LABELS / (Path(row['image']).stem + '.txt')
            classes = [int(line.split()[0]) for line in label.read_text().splitlines() if line.strip()]
            if normal not in classes or set(classes) & abnormal_ids:
                continue
            alerts = [d for d in row['detections'] if d['class_name'] in abnormal_names and d['confidence'] >= .25]
            reviewed.append({'image': row['image'], 'normal_objects': classes.count(normal), 'abnormal_detections': len(alerts)})
        results[model][group] = {'scenes': len(reviewed), 'scenes_with_abnormal_detection': sum(bool(x['abnormal_detections']) for x in reviewed), 'details': reviewed}

out = {'confidence': .25, 'scope': 'Synthetic normal facility scenes only; no manual false-alarm adjudication or real CCTV inference.', 'models': results}
(COMPARISON / 'normal-scene-alerts.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf8')
print(json.dumps(out, ensure_ascii=False, indent=2))
