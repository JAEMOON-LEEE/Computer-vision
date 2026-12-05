import hashlib
import json
from pathlib import Path

from PIL import Image

from detection import prepare_multi_facility_base as prep


def test_base_reserves_test_and_excludes_uncertain_cases(tmp_path, monkeypatch):
    source=tmp_path/'source'; source.mkdir()
    records=[]
    specs=[('train','large','0 0.5 0.5 0.2 0.1','Normal'),
           ('train','tiny','0 0.5 0.5 0.002 0.002','Small'),
           ('train','missing','','DelineatorMissing'),
           ('train','overlap','0 0.5 0.5 0.2 0.1','Small'),
           ('val','valid','0 0.5 0.5 0.2 0.1','Small'),
           ('test','heldout','0 0.5 0.5 0.2 0.1','Small')]
    for index,(split,name,label,variant) in enumerate(specs):
        ip=source/'images'/split/(name+'.jpg'); lp=source/'labels'/split/(name+'.txt')
        ip.parent.mkdir(parents=True,exist_ok=True); lp.parent.mkdir(parents=True,exist_ok=True)
        Image.new('RGB',(1440,960),(index*30,10,20)).save(ip); lp.write_text(label,encoding='utf8')
        records.append({'image':str(ip.relative_to(source)),'label':str(lp.relative_to(source)),
                        'split':split,'seed':index,'variant':variant,'source_session':name,
                        'sha256':hashlib.sha256(ip.read_bytes()).hexdigest()})
    (source/'manifest.json').write_text(json.dumps(records),encoding='utf8')
    audit=tmp_path/'audit.json'; audit.write_text(json.dumps([{'image':records[3]['image'],'overlap':.3}]),encoding='utf8')
    out=tmp_path/'candidate'
    monkeypatch.setattr(prep,'SOURCE',source); monkeypatch.setattr(prep,'AUDIT',audit); monkeypatch.setattr(prep,'OUT',out)
    prep.main()
    selected=json.loads((out/'manifest.json').read_text(encoding='utf8'))
    excluded=json.loads((out/'excluded.json').read_text(encoding='utf8'))
    assert {(r['split'],Path(r['image']).stem) for r in selected}=={('train','large'),('val','valid')}
    by_name={Path(x['image']).stem:x['reason'] for x in excluded}
    assert 'shorter_box_side_under_4px_at_512' in by_name['tiny']
    assert 'unlabelled_missing_state' in by_name['missing']
    assert 'projected_person_overlap_at_least_20pct' in by_name['overlap']
    assert by_name['heldout']==['original_test_reserved']
    assert all((source/r['image']).is_file() for r in records)
