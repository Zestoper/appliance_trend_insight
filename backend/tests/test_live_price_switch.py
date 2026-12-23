"""가격 가져오기 스위치: 꺼져 있으면 다나와 · 에누리에 요청을 하나도 보내지 않는다.
실행: python -m pytest tests/test_live_price_switch.py"""
import asyncio
import os

os.environ.setdefault("JWT_SECRET", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

import app.services.danawa_search as d  # noqa: E402
import app.services.enuri_search as e  # noqa: E402
import app.services.live_price as lp  # noqa: E402
import app.services.price_service as ps  # noqa: E402
import app.services.search_store as ss  # noqa: E402


@pytest.fixture
def off(monkeypatch):
    monkeypatch.delenv("LIVE_PRICE_FETCH")      # 기본값이 꺼짐이어야 한다
    sent = []

    async def get(self, url, **kw):
        sent.append(str(url))
        raise AssertionError(f"요청이 나갔음: {url}")
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    return sent


def test_no_request_and_stored_result(off, monkeypatch):
    async def stored(q):
        return [{"id": "enuri:1", "title": "LG전자 냉장고 T875MEE111", "price": 2205290, "brand": "LG전자"}], 1798000000.0
    monkeypatch.setattr(ss, "load_fallback", stored)
    got = asyncio.run(d.danawa_search_products("T875MEE111"))
    assert got["stale"] and got["items"][0]["priceAt"] == got["stale_at"]
    assert off == []


def test_other_routes_are_off_too(off):
    async def run():
        assert await d.get_danawa_live_price("123") is None
        assert await d.get_danawa_live_price("enuri:123") is None
        assert await ps._danawa_search_pcode("냉장고") is None
        assert (await ps._danawa_fetch_product_meta("123"))["launch_price"] is None
        with pytest.raises(e.EnuriUnavailable):
            await e.enuri_search_items("냉장고")
    asyncio.run(run())
    assert off == []


def test_alerts_are_paused(off, monkeypatch):
    from app.services import price_alerts
    assert asyncio.run(price_alerts.check_price_alerts()) is True
    assert off == []


def test_on_only_when_told(monkeypatch):
    for v, want in (("on", True), ("ON ", True), ("off", False), ("", False), ("1", False)):
        monkeypatch.setenv("LIVE_PRICE_FETCH", v)
        assert lp.live_fetch_on() is want


def test_last_price_at_is_korean_time(monkeypatch):
    import app.database as db

    async def one(*a):
        return {"at": 1797908000.0}
    monkeypatch.setattr(db, "fetchone", one)
    monkeypatch.setattr(lp, "_last", None)
    got = asyncio.run(lp.last_price_at())
    assert got.endswith("+09:00") and len(got) == 22
    monkeypatch.setattr(lp, "_last", None)


def test_specs_come_from_store(off, monkeypatch):
    import app.database as db
    import json
    from app.routers.product_info import product_specs, _CACHE
    _CACHE.clear()
    item = {"id": "enuri:7", "title": "LG전자 디오스 T875MEE111", "price": 1, "specs": {"kind": "양문형냉장고", "capacity": "870L"}}
    other = {"id": "enuri:8", "title": "삼성전자 RS84DG5002WW", "price": 1, "specs": {"capacity": "852L"}}

    async def rows(sql, params):
        return [{"items": json.dumps([other, item], ensure_ascii=False)}]
    monkeypatch.setattr(db, "fetchall", rows)
    got = asyncio.run(product_specs(title=item["title"], id="enuri:7", variants=False))
    assert got["found"] and got["specs"]["capacity"] == "870L"
    _CACHE.clear()
    assert off == []


def test_stored_price_date_never_later_than_last_fetch(off, monkeypatch):
    """저장된 가격이 뒷날짜(12-23)로 다시 쌓였어도 화면에는 실제로 가져온 날(12-22)로 나와야 한다."""
    async def last():
        return "2026-12-22T11:53+09:00"
    monkeypatch.setattr(lp, "last_price_at", last)

    async def stored(q):
        return [{"id": "enuri:1", "title": "LG전자 냉장고 T875MEE111", "price": 2205290, "brand": "LG전자"}], 1797951600.0
    monkeypatch.setattr(ss, "load_fallback", stored)
    assert asyncio.run(d.danawa_search_products("T875MEE111"))["stale_at"] == "2026-12-22T11:53+09:00"


def _trend(monkeypatch, built="2026-12-14T09:10:00+09:00"):
    """저장된 품목 순위가 있는 상태에서 /api/trend?category=TV 를 부른다 → (응답, 새로 만들기 시작한 품목)"""
    from datetime import datetime

    import app.routers.analysis as a
    started = []
    monkeypatch.setattr(a, "_trend_refresh_background", lambda key, cat: started.append(key))
    item = {"id": "enuri:1", "title": "TV", "price": 1000}
    monkeypatch.setitem(a._trend_cache, "TV", (datetime.fromisoformat(built).timestamp(), {"items": [item]}))
    result = asyncio.run(a.get_trend("TV"))
    assert "priceAt" not in item      # 저장해 둔 원본은 바꾸지 않는다
    return result, started


def test_trend_tells_when_price_was_taken_and_does_not_rebuild(off, monkeypatch):
    result, started = _trend(monkeypatch)
    assert result["items"][0]["priceAt"] == "2026-12-14T09:10+09:00"
    assert started == []


def test_trend_rebuilds_when_live(monkeypatch):
    result, started = _trend(monkeypatch)
    assert "priceAt" not in result["items"][0]
    assert started == ["TV"]
