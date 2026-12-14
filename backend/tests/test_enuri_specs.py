"""에누리 사양(specs) 정리 · 시리즈 이름 — 2026-12 에누리 검색 결과에서 본 모양 그대로"""
from app.services.enuri_search import parse_specs, _item
from app.routers.product_info import _series_name, spec_signature


def _v(raw):
    return {"raw": raw}


KIMCHI = [
    {"values": [_v("김치냉장고")]},
    {"values": [_v("스탠드형")]},
    {"values": [_v("4도어(4룸)")]},
    {"values": [_v("491L")]},
    {"groupName": "용기", "values": [
        {"label": {"raw": "용기"}, "values": [_v("8개")]},
        _v("반투명김치통"),
        {"label": {"raw": "에너지"}, "values": [_v("1등급")]},
    ]},
    {"groupName": "편의", "values": [
        _v("탈취"), _v("네이처(메탈)"), _v("베이지"),
        {"label": {"raw": "크기(가로x세로x깊이)"}, "values": [_v("835x1860x838mm")]},
    ]},
]

WASHER = [
    {"values": [_v("일반세탁기")]},
    {"values": [_v("21kg")]},
    {"values": [_v("인버터DD모터")]},
    {"values": [_v("세탁:2등급")]},
    {"groupName": "외관/크기", "values": [_v("미드블랙"), {"label": {"raw": "크기(가로x세로x깊이)"}, "values": [_v("690x1070x730mm")]}]},
]


def test_kimchi_specs():
    sp = parse_specs(KIMCHI)
    assert sp["kind"] == "김치냉장고"
    assert sp["types"] == ["스탠드형", "4도어(4룸)"]
    assert sp["capacity"] == "491L"
    assert sp["energy"] == "1등급"
    assert sp["size"] == "835x1860x838mm"
    assert sp["colors"] == ["베이지"]   # 네이처(메탈)은 색 이름이 아니다


def test_washer_specs():
    sp = parse_specs(WASHER)
    assert sp["kind"] == "일반세탁기"
    assert sp["capacity"] == "21kg"
    assert sp["energy"] == "세탁:2등급"
    assert sp["types"] == ["인버터DD모터"]
    assert sp["colors"] == ["미드블랙"]


def test_labeled_color():
    sp = parse_specs([{"values": [_v("김치냉장고")]}, {"groupName": "편의", "values": [{"label": {"raw": "색상"}, "values": [_v("세린실버")]}]}])
    assert sp["colors"] == ["세린실버"]


def test_empty_specs():
    assert parse_specs(None) is None
    assert parse_specs([]) is None


def test_item_carries_specs():
    it = _item({"type": "model", "id": "138910205", "name": "LG전자 디오스 김치톡톡 Z490MEEF11",
                "priceInfo": {"price": 1945640}, "specs": KIMCHI, "description": "4도어 김치냉장고",
                "aiReview": {"highlights": [{"label": "대용량", "sentiment": "positive"}]}})
    assert it["specs"]["capacity"] == "491L"
    assert it["description"] == "4도어 김치냉장고"
    assert it["highlights"] == [{"label": "대용량", "sentiment": "positive"}]


def test_series_name():
    assert _series_name("LG전자 디오스 AI 오브제컬렉션 김치톡톡 Z490MEEF11", "Z490MEEF11") == "LG전자 디오스 AI 오브제컬렉션 김치톡톡"
    assert _series_name("Z490MEEF11", "Z490MEEF11") == ""
    assert _series_name("LG전자 통돌이 T21MX9A", None) == ""


FRIDGE = [   # 2026-12 에누리 "LG전자 디오스 오브제컬렉션 T875MEE111" 앞쪽 사양 모양
    {"values": [_v("양문형냉장고")]},
    {"label": {"raw": "총용량"}, "values": [_v("870L")]},
    {"values": [_v("4도어")]},
    {"label": {"raw": "냉장"}, "values": [_v("503L")]},
    {"label": {"raw": "냉동"}, "values": [_v("367L")]},
    {"values": [_v("1등급(24.08 기준)")]},
    {"label": {"raw": "홈바"}, "values": [_v("매직스페이스")]},
    {"values": [_v("큐브(각얼음)")]},
    {"label": {"raw": "색상"}, "values": [_v("베이지")]},
    {"groupName": "디자인", "values": [
        {"label": {"raw": "재질"}, "values": [_v("네이처(메탈)")]},
        {"label": {"raw": "후면핸들포함크기(가로x세로x깊이)"}, "values": [_v("912x1853x930mm")]},
    ]},
]


def test_fridge_labeled_head():
    sp = parse_specs(FRIDGE)
    assert sp["kind"] == "양문형냉장고"
    assert sp["capacity"] == "870L"
    assert sp["types"] == ["4도어"]
    assert sp["energy"] == "1등급(24.08 기준)"
    assert sp["colors"] == ["베이지"]
    assert sp["finish"] == "네이처(메탈)"
    assert sp["size"] == "912x1853x930mm"
    main = sp["groups"][0]
    assert main["name"] == "주요 사양"
    assert ["냉장", "503L"] in main["rows"] and ["홈바", "매직스페이스"] in main["rows"]
    assert main["features"] == ["큐브(각얼음)"]


def test_signature_ignores_only_color():
    import copy
    a = parse_specs(FRIDGE)
    b = parse_specs([g if not (g.get("label") or {}).get("raw") == "색상" else {"label": {"raw": "색상"}, "values": [_v("에센스화이트")]} for g in FRIDGE])
    assert b["colors"] == ["에센스화이트"]
    assert spec_signature(a) == spec_signature(b)          # 색만 다름 → 같은 제품
    c = copy.deepcopy(FRIDGE)
    c[6] = {"label": {"raw": "홈바"}, "values": [_v("없음")]}
    assert spec_signature(parse_specs(c)) != spec_signature(a)   # 기능이 다르면 다른 제품


def test_washer_capacity_labeled_wash():
    # 2026-12 실제 화면: 통돌이 T17DX3 사양에 "세탁=17kg"로 와서 용량 칸이 비던 문제
    sp = parse_specs([{"values": [_v("일반세탁기")]}, {"label": {"raw": "세탁"}, "values": [_v("17kg")]}])
    assert sp["capacity"] == "17kg"
