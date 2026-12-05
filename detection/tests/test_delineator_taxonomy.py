from detection.taxonomy import CATEGORY_IDS, DELINEATOR_STATES, FACILITY_STATES, ROAD_MODEL_CLASSES, PRIMARY_COMBINED_CLASSES, model_classes


def test_delineator_classes_preserve_existing_category_ids():
    assert CATEGORY_IDS['person'] == 0
    assert CATEGORY_IDS['pothole'] == 6
    assert CATEGORY_IDS['barrier'] == 9
    assert [CATEGORY_IDS[name] for name in DELINEATOR_STATES] == [10, 11, 12]
    assert [CATEGORY_IDS[name] for name in FACILITY_STATES] == [13, 14, 15, 16]
    assert not set(DELINEATOR_STATES) & set(ROAD_MODEL_CLASSES)


def test_delineator_detector_names_are_recognized_without_changing_model_ids():
    assert model_classes({0: 'delineator_normal', 1: 'delineator_broken', 2: 'delineator_fallen'}) == {
        0: 'delineator_normal', 1: 'delineator_broken', 2: 'delineator_fallen'
    }


def test_combined_primary_keeps_all_facility_classes_without_duplicate_road_classes():
    names = {0:'pothole',1:'debris',2:'delineator_normal',3:'delineator_broken',4:'delineator_fallen',
             5:'manhole_normal',6:'manhole_abnormal',7:'guardrail_normal',8:'guardrail_abnormal'}
    selected = model_classes(names, PRIMARY_COMBINED_CLASSES)
    assert set(selected.values()) == set(DELINEATOR_STATES + FACILITY_STATES)
    assert not set(selected.values()) & set(ROAD_MODEL_CLASSES)


def test_dual_detector_constructor_preserves_facility_names(monkeypatch, tmp_path):
    import ultralytics
    from detection.engine import Detector
    class FakeModel:
        task = 'detect'
        names = {0:'pothole', 1:'debris', 2:'delineator_normal', 3:'delineator_broken',
                 4:'delineator_fallen', 5:'manhole_normal', 6:'manhole_abnormal',
                 7:'guardrail_normal', 8:'guardrail_abnormal'}
    monkeypatch.setattr(ultralytics, 'YOLO', lambda _: FakeModel())
    first=tmp_path/'primary.pt'; second=tmp_path/'road.pt'; first.touch(); second.touch()
    detector=Detector(str(first),road_weights=str(second))
    primary=dict(detector.models[0][2]); road=dict(detector.models[1][2])
    assert set(primary.values()) == set(DELINEATOR_STATES + FACILITY_STATES)
    assert set(road.values()) == {'pothole','debris'}


def test_conversion_retains_all_nine_road_and_facility_classes():
    from detection.engine import convert_result
    names = {0:'pothole',1:'debris',2:'delineator_normal',3:'delineator_broken',4:'delineator_fallen',
             5:'manhole_normal',6:'manhole_abnormal',7:'guardrail_normal',8:'guardrail_abnormal'}
    class Tensor:
        def __init__(self, values): self.values = values
        def tolist(self): return self.values
    class Boxes:
        id = None
        cls = Tensor(list(range(9)))
        conf = Tensor([.9] * 9)
        xyxy = Tensor([[10,10,20,20]] * 9)
    class Result:
        boxes = Boxes()
    result=convert_result(Result(),model_classes(names),'primary',100,100)
    assert [d['class_name'] for d in result] == list(names.values())
    assert [d['category_id'] for d in result] == [CATEGORY_IDS[n] for n in names.values()]
