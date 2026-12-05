"""Create a reproducible visual sample of the filtered pole dataset."""
import argparse,json
from pathlib import Path
from PIL import Image,ImageDraw

parser=argparse.ArgumentParser(); parser.add_argument('--final-new',action='store_true'); args=parser.parse_args()
ROOT=Path(__file__).resolve().parents[1]/('runs/centerline-pole-final-20261204' if args.final_new else 'runs/centerline-pole-region-20261204')
rows=json.loads((ROOT/'manifest.json').read_text(encoding='utf8'))
variants=['DelineatorNormal','DelineatorBroken','DelineatorFallen']
selection=[]
for split in ('train','val','test'):
    for variant in variants:
        candidates=[r for r in rows if r['split']==split and r['variant']==variant and (not args.final_new or r.get('origin')=='marked_centerline_new_20261204')]
        selection.extend([candidates[0],candidates[len(candidates)//2],candidates[-1]])
for part in range(3):
    page=selection[part*9:(part+1)*9]; sheet=Image.new('RGB',(1500,3*360),'white'); draw=ImageDraw.Draw(sheet)
    for i,row in enumerate(page):
        with Image.open(ROOT/row['image']) as src:
            image=src.convert('RGB'); w,h=image.size; d=ImageDraw.Draw(image)
            for line in (ROOT/row['label']).read_text().splitlines():
                c,cx,cy,bw,bh=map(float,line.split())
                if int(c) in (2,3,4): d.rectangle(((cx-bw/2)*w,(cy-bh/2)*h,(cx+bw/2)*w,(cy+bh/2)*h),outline='#ffdc00',width=4)
            image.thumbnail((490,327)); x=(i%3)*500; y=(i//3)*360; sheet.paste(image,(x,y+25))
            draw.text((x+5,y+5),f"{row['split']} {row['variant']} seed {row['seed']}",fill='black')
    sheet.save(ROOT/f'visual-review-{part+1}.jpg',quality=90)
(ROOT/'visual-review-manifest.json').write_text(json.dumps(selection,ensure_ascii=False,indent=2),encoding='utf8')
print('Saved 27 visual samples')
