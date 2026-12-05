"""Assemble and verify the shape-augmented Unity-only YOLO candidate."""
import argparse
from collections import Counter, defaultdict
from statistics import median
import hashlib
import json
from pathlib import Path
import shutil
import uuid

from PIL import Image, ImageDraw, ImageOps
import yaml

from detection.dataset import check_dataset


def read_samples(source):
    return [json.loads(line) for line in (source/"samples.jsonl").read_text(encoding="utf-8-sig").splitlines()]


def previews(source, output, rows):
    by_variant = defaultdict(list)
    for row in rows:
        by_variant[row["variant"]].append(row)
    for split in sorted({r["split"] for r in rows}):
        chosen = [next(r for r in items if r["split"] == split) for items in by_variant.values()]
        sheet = Image.new("RGB", (880, ((len(chosen)+3)//4)*132), "#19242e")
        draw = ImageDraw.Draw(sheet)
        for i, row in enumerate(chosen):
            with Image.open(source/row["image"]) as im:
                x,y,u,v = row["pixel_box"]
                pad = max(12,int(max(u-x,v-y)*.28))
                crop = im.crop((max(0,x-pad),max(0,y-pad),min(im.width,u+pad),min(im.height,v+pad)))
                tile = ImageOps.contain(crop,(210,102))
            left,top = (i%4)*220,(i//4)*132
            sheet.paste(tile,(left+(220-tile.width)//2,top))
            draw.text((left+5,top+108),row["variant"],fill="white")
        sheet.save(output/f"review-{split}.jpg",quality=93)


def assemble(source, old, destination):
    rows = read_samples(source)
    if not (source/"complete.txt").is_file() or destination.exists():
        raise ValueError("A complete capture and a new destination are required")
    stage = destination.with_name(f"{destination.name}.building-{uuid.uuid4().hex[:8]}")
    stage.mkdir()
    previews(source,stage,rows)
    old_rows = json.loads((old/"manifest.json").read_text(encoding="utf-8"))
    config = yaml.safe_load((old/"dataset.yaml").read_text(encoding="utf-8"))
    seeds, hashes = defaultdict(set), set()
    new_counts = defaultdict(Counter)
    pole_ratios = defaultdict(list)
    pole_heldout = Counter()
    pole_correct = Counter()
    combined = []
    for base, group in ((old,old_rows),(source,rows)):
        for row in group:
            image, label = (base/row[k] for k in ("image","label"))
            digest = hashlib.sha256(image.read_bytes()).hexdigest()
            if digest in hashes:
                raise ValueError(f"Duplicate frame {image}")
            hashes.add(digest)
            if base == source:
                if row["seed"] in seeds:
                    raise ValueError(f"Overlapping seed {row['seed']}")
                cls = row["class_id"]
                text = label.read_text().strip()
                with Image.open(image) as im:
                    w,h = im.size
                x,y,u,v = row["pixel_box"]
                if not (0<x<u<w and 0<y<v<h and 12<=row["visible_pixels"]<=(u-x)*(v-y)):
                    raise ValueError(f"Invalid silhouette {image}")
                if cls < 0:
                    if text:
                        raise ValueError(f"Hard negative has an unexpected label {image}")
                else:
                    values = list(map(float,text.split()))
                    expected = [cls,(x+u)/(2*w),(y+v)/(2*h),(u-x)/w,(v-y)/h]
                    if len(values)!=5 or max(abs(a-b) for a,b in zip(values,expected))>1e-6:
                        raise ValueError(f"Mask/label disagreement {image}")
                if row["variant"].startswith("pole_"):
                    wx,_,wz = row["position"]
                    if not (-6.01<=wx<=-3.99 and abs(wz+.41)<.01 and .30<=(x+u)/(2*w)<=.66 and .49<=(y+v)/(2*h)<=.94):
                        raise ValueError(f"Pole outside the marked centerline region {image}")
                    ratio=(u-x)/(v-y)
                    name=config["names"][cls]
                    pole_ratios[name].append(ratio)
                    if row["split"]=="test":
                        # Frozen aspect-only rule measured on the Dec 2 original Unity dataset.
                        predicted=2 + int(ratio>.26367959081253955) + int(ratio>.6013771739853828)
                        pole_heldout[name]+=1
                        pole_correct[name]+=predicted==cls
                new_counts[row["split"]][row["variant"]]+=1
            seeds[row["seed"]].add(row["split"])
            if len(seeds[row["seed"]])>1:
                raise ValueError("Cross-split seed")
            for key in ("image","label"):
                target=stage/row[key]
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(base/row[key],target)
            combined.append(dict(row,sha256=digest,origin=row.get("origin","unity_shape_road")))
    expected_variants = set(new_counts["train"])
    if len(expected_variants)!=25:
        raise ValueError("Expected 25 rendered shape variants")
    for split,expected_count in (("train",20),("val",5),("test",5)):
        if new_counts[split] != Counter({variant:expected_count for variant in expected_variants}):
            raise ValueError(f"Incomplete variant coverage in {split}")
    (stage/"manifest.json").write_text(json.dumps(combined,ensure_ascii=False,indent=2),encoding="utf-8")
    config["path"]=str(stage)
    cfg=stage/"dataset.yaml"
    cfg.write_text(yaml.safe_dump(config,sort_keys=False),encoding="utf-8")
    _, report=check_dataset(cfg)
    config["path"]=str(destination)
    cfg.write_text(yaml.safe_dump(config,sort_keys=False),encoding="utf-8")
    report["config"]=str(destination/"dataset.yaml")
    report.update(new_variants={s:dict(c) for s,c in new_counts.items()},source=str(source),base=str(old),
                  new_pole_aspect_range={k:[min(v),median(v),max(v)] for k,v in pole_ratios.items()},
                  old_shape_rule_on_new_pole_test={k:[pole_correct[k],n] for k,n in pole_heldout.items()})
    (stage/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    stage.rename(destination)
    source_cfg = dict(config,path=str(source))
    (source/"dataset.yaml").write_text(yaml.safe_dump(source_cfg,sort_keys=False),encoding="utf-8")
    (source/"provenance.json").write_text(json.dumps({"synthetic_only":True,"generator":"ShapeRoadCapture",
                                                       "scene":"CityTrafficLab"}),encoding="utf-8")
    print({s:v["images"] for s,v in report["splits"].items()})


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("--base",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.base and args.out:
        assemble(args.source.resolve(),args.base.resolve(),args.out.resolve())
    else:
        previews(args.source,args.source,read_samples(args.source))
