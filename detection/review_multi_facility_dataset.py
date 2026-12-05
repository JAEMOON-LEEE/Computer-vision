"""Render one accepted new capture per split and case for visual spot checks."""
import json
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[1]; WORK=ROOT/'runs/multi-facility-20261202'; DATA=WORK/'dataset-v2'
out=WORK/'dataset-contact-review'; out.mkdir(exist_ok=True)
rows=json.loads((DATA/'manifest.json').read_text(encoding='utf8'))
for split in ('train','val','test'):
    choices={}
    for r in sorted((x for x in rows if x['split']==split and x['origin']=='new_multi_facility'),key=lambda x:(x['variant'],x['seed'])):
        choices.setdefault(r['variant'],r)
    if len(choices)!=20: raise ValueError(f'{split} lacks a case in visual review: {len(choices)}')
    tiles=[]
    for case,r in choices.items():
        img=cv2.imdecode(np.fromfile(str(DATA/r['image']),np.uint8),cv2.IMREAD_COLOR); h,w=img.shape[:2]
        for line in (DATA/r['label']).read_text(encoding='utf8').splitlines():
            c,cx,cy,bw,bh=map(float,line.split()); x1=int((cx-bw/2)*w); y1=int((cy-bh/2)*h); x2=int((cx+bw/2)*w); y2=int((cy+bh/2)*h)
            color=(50,210,50) if int(c) in (2,5,7) else (0,0,255) if int(c) in (3,4,6,8) else (0,165,255)
            cv2.rectangle(img,(x1,y1),(x2,y2),color,3)
        tile=cv2.resize(img,(480,320),interpolation=cv2.INTER_AREA); cv2.rectangle(tile,(0,0),(480,28),(255,255,255),-1)
        cv2.putText(tile,f"{split} {case} seed {r['seed']}",(4,20),cv2.FONT_HERSHEY_SIMPLEX,.48,(0,0,0),1,cv2.LINE_AA); tiles.append(tile)
    for start in range(0,len(tiles),10):
        group=tiles[start:start+10]; sheet=np.vstack([np.hstack(group[j:j+5]) for j in range(0,10,5)])
        cv2.imencode('.jpg',sheet,[cv2.IMWRITE_JPEG_QUALITY,92])[1].tofile(out/f'{split}-{start//10+1}.jpg')
    (out/f'{split}-selection.json').write_text(json.dumps(list(choices.values()),indent=2),encoding='utf8')
print('CONTACT_SHEETS',flush=True)
