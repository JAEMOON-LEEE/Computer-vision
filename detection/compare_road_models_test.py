"""Compare the two deployed road detectors on the same previously used test set."""
from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from pathlib import Path

from detection.evaluate_detection import evaluate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'runs/centerline-near-20261118/dataset'
OUT = ROOT / 'runs/road-model-same-test-20261202'
MODELS = {
    'day_road': (ROOT / 'runs/day-hazards-20261113/detector/weights/best.pt',
                 'f929bf23fdf1661b1c7e2a0f36ea1accea45e23901a0020fbe7b90675f4e710e', 416),
    'unified': (ROOT / 'runs/centerline-near-20261118/training/weights/best.pt',
                'd5fb75fc142eb5f8e5da3b675d010b70784255630be743dcbd1533f91a9664d4', 512),
}
CLASSES = ('pothole', 'debris')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if OUT.exists() and any(OUT.iterdir()):
        raise ValueError('Output is not empty; preserve prior results')
    rows = json.loads((DATA / 'manifest.json').read_text(encoding='utf8'))
    rows = [r for r in rows if r['split'] == 'test']
    images = list((DATA / 'images/test').glob('*.jpg'))
    if len(rows) != 624 or len(images) != 624 or len({Path(r['image']).name for r in rows}) != 624:
        raise ValueError('Unexpected test image count or duplicate names')
    names = {p.name for p in images}
    if names != {Path(r['image']).name for r in rows}:
        raise ValueError('Manifest and test images do not match')
    label_classes = {}
    for row in rows:
        image, label = DATA / row['image'], DATA / row['label']
        if sha(image) != row['sha256']:
            raise ValueError(f'Image differs from recorded manifest: {image.name}')
        label_classes[image.name] = {int(line.split()[0]) for line in label.read_text().splitlines() if line.strip()}
    for path, expected, _ in MODELS.values():
        if sha(path) != expected:
            raise ValueError(f'Model hash mismatch: {path}')
    OUT.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, (weights, digest, size) in MODELS.items():
        print('START', name, 'images', len(rows), 'imgsz', size, flush=True)
        started = time.perf_counter()
        report = evaluate(str(DATA / 'dataset.yaml'), str(weights), OUT / name, split='test', imgsz=size)
        elapsed = time.perf_counter() - started
        predictions = [json.loads(line) for line in (OUT / name / 'detections.jsonl').read_text(encoding='utf8').splitlines()]
        if len(predictions) != len(rows) or {p['image'] for p in predictions} != names:
            raise ValueError('Evaluation did not cover exactly the same images')
        road_negative = [p for p in predictions if not ({0, 1} & label_classes[p['image']])]
        negative_counts = Counter()
        for prediction in road_negative:
            detected = {d['class_name'] for d in prediction['detections'] if d['class_name'] in CLASSES and d['confidence'] >= .25}
            for cls in detected:
                negative_counts[cls] += 1
            if detected:
                negative_counts['either'] += 1
        results[name] = {
            'weights_sha256': digest, 'input_size': size, 'elapsed_seconds_including_io': elapsed,
            'classes': {cls: report['classes'][cls] for cls in CLASSES},
            'road_negative_images': len(road_negative),
            'road_negative_images_with_detection_at_025': {c: negative_counts[c] for c in (*CLASSES, 'either')},
        }
        print('DONE', name, 'seconds', round(elapsed, 1), flush=True)
    summary = {
        'images': len(rows), 'split': 'test', 'same_images_and_labels': True,
        'image_sha256_checked_against_manifest': True,
        'labels_sha256_aggregate': hashlib.sha256(b''.join((DATA/r['label']).read_bytes() for r in sorted(rows, key=lambda r:r['image']))).hexdigest(),
        'matching_iou': .5, 'prediction_confidence_for_AP': .001,
        'confidence_for_counts': .25, 'ap_method': '101-point interpolated AP50',
        'image_sizes_follow_dashboard': True, 'models': results,
        'warning': 'Previously inspected synthetic test set in one city; auto labels are not fully human-reviewed. Road-negative images may include facility anomalies. Not real CCTV or independent deployment performance.',
    }
    (OUT / 'comparison.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf8')
    print('COMPARISON', json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
