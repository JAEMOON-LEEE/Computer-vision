"""Compare normalized width/height of pothole annotations between datasets."""
import json
from collections import Counter
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sets={'old':root/'runs/centerline-near-20261118/dataset','new':root/'runs/multi-facility-20261202/dataset-v2'}
out={}
for name,folder in sets.items():
    counts={}
    for split in ('train','val','test'):
        c=Counter()
        for file in (folder/'labels'/split).glob('*.txt'):
            for line in file.read_text(encoding='utf8').splitlines():
                cls,_,_,w,h=line.split()
                if int(cls)==0:
                    c['objects']+=1
                    c['width_or_height_below_0_5_percent']+=int(float(w)<.005 or float(h)<.005)
        counts[split]=dict(c)
    out[name]=counts
(root/'runs/multi-facility-20261202/pothole-axis-size-audit.json').write_text(json.dumps(out,indent=2),encoding='utf8')
print(json.dumps(out),flush=True)
