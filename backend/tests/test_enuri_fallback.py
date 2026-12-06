"""다나와가 403으로 막혔을 때 에누리로 넘어가는지 · 막힌 다나와를 10분 동안 건너뛰는지.
실행: python -m pytest tests/test_enuri_fallback.py"""
import asyncio
import json
import os

os.environ.setdefault("JWT_SECRET", "test")

import httpx  # noqa: E402
import app.services.danawa_search as d  # noqa: E402
import app.services.enuri_search as e  # noqa: E402
import app.services.search_store as store  # noqa: E402


def run(c):
    return asyncio.run(c)


def model(pid, name, price, path, **kw):
    return {"id": str(pid), "type": "model", "productId": f"G:{pid}",
            "thumbnail": {"imageUrl": f"https://img.danuri.io/catalog-image/{pid}.jpg"},
            "link": f"/catalog/{pid}", "name": name, "priceInfo": {"price": price, "priceText": f"{price:,}"},
            "rating": {"ratingValue": 4.8, "reviewCount": 120}, "regDate": "등록일 2025.06",
            "mallCount": 37, "isRental": False, "isSoldOut": False,
            "category": {"categoryId": "060204", "categoryName": path[-1], "fullPath": path}, **kw}


def normal(name, price):
    return {"id": "0", "type": "normal", "productId": "P:1", "name": name, "link": "https://www.enuri.com/move/Redirect.jsp",
            "priceInfo": {"price": price, "mallName": "11번가"}, "category": {"fullPath": ["냉장고", "양문형 냉장고"]}}


def enuri_html(items, split=True):
    """에누리 검색 페이지처럼 initProductList를 self.__next_f.push 조각에 실어 보낸다 (조각 두 개에 걸쳐서)."""
    payload = '70:["$","div",null,{"data":{"initProductList":' + json.dumps(
        {"listCount": {"total": len(items)}, "items": items}, ensure_ascii=False, separators=(",", ":")) + '}}]\n'
    parts = [payload[: len(payload) // 2], payload[len(payload) // 2:]] if split else [payload]
    pad = "<div>" + "a" * 25000 + "</div>"
    pushes = "".join(f"<script>self.__next_f.push([1,{json.dumps(p, ensure_ascii=False)}])</script>" for p in parts)
    return f"<html>{pad}{pushes}</html>"


FRIDGE = ["냉장고", "양문형 냉장고"]


class FakeClient:
    """주소별로 (상태코드, 본문)을 돌려준다."""
    routes: dict = {}
    calls: list = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, params=None, headers=None):
        host = httpx.URL(url).host
        FakeClient.calls.append(host)
        status, text = FakeClient.routes.get(host, (404, ""))
        req = httpx.Request("GET", httpx.URL(url, params=params))
        return httpx.Response(status, text=text, request=req)


def setup(monkeypatch, routes):
    for c in (d._CACHE, d._LIST_CACHE, d._LIST_FAILED, d._blocked, e._CACHE, e._LIVE_PRICE_CACHE):
        c.clear()
    e._blocked_at = 0.0
    e._last_request_at = 0.0
    monkeypatch.setattr(e, "_MIN_INTERVAL", 0.0)
    FakeClient.routes = routes
    FakeClient.calls = []
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(store, "save_items_background", lambda q, items: None)

    async def no_stored(query):
        return None
    monkeypatch.setattr(store, "load_fallback", no_stored)


def test_에누리_상품을_다나와_검색결과와_같은_모양으로():
    html = enuri_html([model(136232146, "LG전자  디오스 AI 오브제컬렉션 M876GBB231", 3609530, FRIDGE),
                       normal("LG 냉장고 아이스 메이커 정품", 10960),
                       model(2, "삼성전자 비스포크 렌탈 RF85", 50000, FRIDGE),
                       model(3, "삼성전자 품절 냉장고", 900000, FRIDGE, isSoldOut=True)])
    items = e.parse_search_html(html)
    assert len(items) == 1   # 쇼핑몰 단일 상품 · 렌탈 · 품절은 뺀다
    it = items[0]
    assert it["id"] == "enuri:136232146"
    assert it["title"] == "LG전자 디오스 AI 오브제컬렉션 M876GBB231"
    assert it["brand"] == "LG전자"
    assert it["price"] == 3609530
    assert it["link"] == "https://price.enuri.com/catalog/136232146"
    assert it["mallName"] == "에누리 최저가비교"
    assert it["release"] == "2025-06"
    assert it["categories"] == FRIDGE
    assert it["reviewCount"] == 120 and it["reviewScore"] == 4.8


def test_결과_0개_페이지는_빈_목록():
    assert e.parse_search_html("<html>" + "a" * 30000 + "</html>") == []


def test_다나와_403이면_에누리로_넘어가고_10분_동안_다나와를_건너뛴다(monkeypatch):
    setup(monkeypatch, {
        "search.danawa.com": (403, "Forbidden"),
        "prod.danawa.com": (403, "Forbidden"),
        "price.enuri.com": (200, enuri_html([model(11, "LG전자 디오스 M876GBB231", 3609530, FRIDGE)])),
    })
    res = run(d.danawa_search_products("냉장고", category="냉장고"))
    assert [it["id"] for it in res["items"]] == ["enuri:11"]
    assert "stale" not in res   # 에누리는 실시간 정보라 '저장된 정보' 안내를 띄우지 않는다
    # 403은 재시도하지 않는다 · 목록 칸은 첫 칸에서 막히면 나머지 칸을 두드리지 않는다
    assert FakeClient.calls.count("search.danawa.com") == 1
    assert FakeClient.calls.count("prod.danawa.com") == 1

    # 다음 검색은 다나와를 아예 부르지 않고 바로 에누리로
    FakeClient.calls = []
    res = run(d.danawa_search_products("삼성 냉장고"))
    assert res["items"]
    assert FakeClient.calls == ["price.enuri.com"]


def test_10분이_지나면_다나와를_다시_확인한다(monkeypatch):
    setup(monkeypatch, {"search.danawa.com": (403, ""), "prod.danawa.com": (403, ""),
                        "price.enuri.com": (200, enuri_html([model(11, "LG전자 디오스 M876GBB231", 3609530, FRIDGE)]))})
    run(d.danawa_search_products("냉장고"))
    for k in d._blocked:
        d._blocked[k] -= d._BLOCK_TTL + 1
    FakeClient.calls = []
    d._CACHE.clear()
    e._CACHE.clear()
    run(d.danawa_search_products("냉장고"))
    assert "search.danawa.com" in FakeClient.calls


def test_에누리도_막히면_저장된_정보로_넘어간다(monkeypatch):
    setup(monkeypatch, {"search.danawa.com": (403, ""), "prod.danawa.com": (403, ""), "price.enuri.com": (403, "")})

    async def stored(query):
        return [{"id": "123", "title": "LG전자 디오스 M876GBB231", "brand": "LG전자", "price": 3500000, "image": "",
                 "link": "", "mallName": "다나와 최저가비교", "reviewCount": 0, "reviewScore": 0.0}], 1764900000.0
    monkeypatch.setattr(store, "load_fallback", stored)
    res = run(d.danawa_search_products("냉장고"))
    assert res["stale"] is True
    assert e.enuri_blocked()   # 에누리도 10분 동안 쉰다


def test_에누리_상품은_에누리_상품_페이지에서_최저가를_확인한다(monkeypatch):
    setup(monkeypatch, {"price.enuri.com": (200, '<meta property="og:description" content="최저가 3,509,000원">'),
                        "prod.danawa.com": (200, "")})
    assert run(d.get_danawa_live_price("enuri:136232146")) == 3509000
    assert FakeClient.calls == ["price.enuri.com"]


def test_다나와_상세가_막히면_상세_최저가는_건너뛴다(monkeypatch):
    setup(monkeypatch, {"prod.danawa.com": (403, "")})
    assert run(d.get_danawa_live_price("12345")) is None
    FakeClient.calls = []
    assert run(d.get_danawa_live_price("12345")) is None
    assert FakeClient.calls == []


def test_저장된_에누리_가격기록은_에누리_링크로():
    it = store._price_item("enuri:136232146", "LG전자 디오스 M876GBB231", 3500000)
    assert it["id"] == "enuri:136232146"
    assert it["link"] == "https://price.enuri.com/catalog/136232146"
    assert it["mallName"] == "에누리 최저가비교"
