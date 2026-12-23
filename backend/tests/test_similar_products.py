import asyncio
import os
os.environ.setdefault("JWT_SECRET", "test")

import app.routers.b2b_search_analysis as bsa
import app.routers.naver as nv
from app.routers.product_info import similar_products
from app.services.similar_products import pick_similar, sizes_of


def item(id, title, price):
    return {"id": id, "title": title, "price": price, "brand": title.split()[0]}


def brand(it):
    return bsa.brand_from_title(it["title"])


def ids(items):
    return [it["id"] for it in items]


def test_sizes_of():
    assert sizes_of("삼성전자 비스포크 냉장고 615L RM70F63R2A") == {"L": 615}
    assert sizes_of("LG전자 트롬 21kg FX21KNR") == {"kg": 21}
    assert sizes_of("LG 올레드 TV 163cm(65인치)") == {"인치": 65, "cm": 163}
    assert sizes_of("위닉스 타워 공기청정기") == {}
    assert sizes_of("LG 860L5000") == {}       # 모델명 속 글자를 용량으로 읽지 않는다


def test_other_brand_first_then_closest_size():
    items = [
        item("same", "삼성전자 비스포크 600L AAA111", 2_000_000),
        item("far", "LG전자 디오스 700L BBB222", 2_000_000),
        item("near", "LG전자 디오스 610L CCC333", 2_500_000),
    ]
    got = pick_similar(items, "삼성전자 비스포크 냉장고 615L", 2_000_000, brand)
    assert ids(got) == ["near", "far", "same"]


def test_far_price_and_size_are_not_filled_in():
    items = [
        item("cheap", "LG전자 디오스 610L A1", 900_000),
        item("costly", "LG전자 디오스 610L A2", 4_100_000),
        item("small", "LG전자 미니 냉장고 90L A3", 2_000_000),
    ]
    assert pick_similar(items, "삼성전자 냉장고 615L", 2_000_000, brand) == []


def test_self_same_model_and_duplicates_removed():
    items = [
        item("me", "삼성전자 공기청정기", 500_000),
        item("other-seller", "삼성전자 블루스카이 AX060CG500GBD 화이트", 510_000),
        item("a", "위닉스 타워 공기청정기", 480_000),
        item("b", "위닉스  타워 공기청정기", 490_000),
    ]
    got = pick_similar(items, "삼성전자 블루스카이 AX060CG500GBD", 500_000, brand,
                       model="AX060CG500GBD", product_id="me")
    assert ids(got) == ["a"]


def test_at_most_five():
    items = [item(str(i), f"위닉스 공기청정기 {i}호", 500_000 + i) for i in range(9)]
    assert ids(pick_similar(items, "삼성 공기청정기", 500_000, brand)) == ["0", "1", "2", "3", "4"]


def call(**kw):
    return asyncio.run(similar_products(**{"title": "삼성전자 냉장고 615L", "price": 2_000_000, "category": None, "id": None, **kw}))


def test_api_searches_by_category(monkeypatch):
    asked = []

    async def fake_search(**kw):
        asked.append((kw["query"], kw["category"]))
        return {"items": [item("a", "LG전자 디오스 610L A1", 2_100_000)]}
    monkeypatch.setattr(nv, "search_products", fake_search)
    assert ids(call(category="냉장고")["items"]) == ["a"]
    assert ids(call(category="삼성 냉장고")["items"]) == ["a"]     # 검색어가 넘어와도 품목으로 바꿔 찾는다
    assert asked == [("냉장고", "냉장고")] * 2


def test_api_empty_when_category_unknown_or_search_down(monkeypatch):
    async def none_detect(*a, **k):
        return None

    async def down(**kw):
        raise RuntimeError("검색 막힘")
    monkeypatch.setattr(nv, "search_products", down)
    assert call(category="냉장고") == {"category": "냉장고", "items": []}
    monkeypatch.setattr(bsa, "detect_category", none_detect)
    assert call(title="아이폰 16") == {"category": None, "items": []}
