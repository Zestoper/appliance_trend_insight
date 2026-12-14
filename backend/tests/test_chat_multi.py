"""AI 상담원 — 여러 품목 · 평수 · '너무 비싸' · 드라이기 별칭 (2026-12 사용자 대화에서 나온 문제)"""
from app.services.query_parser import find_categories, find_category, parse_query
from app.services.product_finder import aircon_pyeong, _fits_pyeong


def test_multi_categories_in_order():
    assert find_categories("6평에 적합한 에어컨이랑 제습기") == ["에어컨", "제습기"]
    assert find_categories("세탁건조기랑 건조기 비교") == ["세탁건조기", "건조기"]
    assert find_categories("에어컨 추천") == ["에어컨"]


def test_dryer_alias():
    assert find_category("드라이기 사고싶은데 롤빗으로 쓸거")[0] == "헤어드라이어"


def test_pyeong_filter_aircon():
    c = parse_query("6평에 적합한 에어컨")
    assert c.extras["pyeong"] == 6
    assert aircon_pyeong("삼성전자 AR06D1150HZS") == 6
    assert aircon_pyeong("삼성전자 AI Q9000 AF60F17D11GS") == 17
    assert _fits_pyeong({"title": "LG전자 휘센 SQ06EA1WCS"}, c)
    assert not _fits_pyeong({"title": "삼성전자 AI Q9000 AF60F17D11GS"}, c)   # 6평에 17평형 스탠드는 빼기
    assert not _fits_pyeong({"title": "캐리어 스탠드 에어컨 2in1"}, c)


def test_too_expensive_is_cheaper_followup():
    first = parse_query("6평에 적합한 에어컨")
    ctx = first.to_context()
    ctx.update({"shown_min": 509000, "shown_max": 1118660, "shown_titles": ["a"]})
    c = parse_query("너무 비싸 에어컨 알려달라고", ctx)
    assert c.extras.get("relative") == "cheaper"
    assert c.max_price == 508999
    assert c.extras.get("pyeong") == 6        # 평수는 이어받는다
