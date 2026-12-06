"""다나와가 막혀 에누리 결과를 쓰는 동안 가격 기록이 원래 다나와 번호로 이어지는지.
실행: python -m pytest tests/test_product_keys.py"""
import asyncio
import os
from datetime import date

os.environ.setdefault("JWT_SECRET", "test")

import app.database as db  # noqa: E402
import app.services.product_keys as pk  # noqa: E402


def run(c):
    return asyncio.run(c)


def setup(monkeypatch, rows):
    pk._index = {}
    pk._index_at = 0.0
    calls = []

    async def fetchall(sql, params=None):
        calls.append(sql)
        return rows
    monkeypatch.setattr(db, "fetchall", fetchall)
    return calls


ROWS = [
    {"product_key": "71234567", "product_name": "LG전자 디오스 오브제컬렉션 M876GBB231", "snapshot_date": date(2026, 11, 20)},
    {"product_key": "70000001", "product_name": "삼성전자 비스포크 RF85C90D1AP", "snapshot_date": date(2026, 11, 28)},
    {"product_key": "70000002", "product_name": "삼성전자 비스포크 RF85C90D1AP 새 번호", "snapshot_date": date(2026, 12, 1)},
]


def test_에누리_상품은_같은_모델의_다나와_번호로(monkeypatch):
    setup(monkeypatch, ROWS)
    item = {"id": "enuri:136232146", "title": "LG전자 디오스 AI 오브제컬렉션 M876GBB231"}
    assert run(pk.history_key(item)) == "71234567"


def test_같은_모델이_여러_번호면_최근_기록_번호로(monkeypatch):
    setup(monkeypatch, ROWS)
    assert run(pk.history_key({"id": "enuri:1", "title": "삼성전자 RF85C90D1AP"})) == "70000002"


def test_기록이_없는_새_제품은_에누리_번호_그대로(monkeypatch):
    setup(monkeypatch, ROWS)
    assert run(pk.history_key({"id": "enuri:9", "title": "LG전자 오브제 T999ZZZ111"})) == "enuri:9"


def test_다나와_상품은_DB를_보지_않고_그대로(monkeypatch):
    calls = setup(monkeypatch, ROWS)
    assert run(pk.history_key({"id": "71234567", "title": "LG전자 M876GBB231"})) == "71234567"
    assert calls == []


def test_목록은_30분_동안_한_번만_읽는다(monkeypatch):
    calls = setup(monkeypatch, ROWS)
    for _ in range(5):
        run(pk.history_key({"id": "enuri:1", "title": "LG전자 M876GBB231"}))
    assert len(calls) == 1


def test_모델명이_더_긴_다른_모델에_걸리지_않는다():
    assert pk.same_model("LG전자 디오스 M876GBB231", "M876GBB231")
    assert not pk.same_model("LG전자 디오스 M876GBB2311", "M876GBB231")


def test_매일_수집_대상_번호():
    assert pk.is_trackable_key("71234567")
    assert pk.is_trackable_key("enuri:136232146")
    assert not pk.is_trackable_key("냉장고")
    assert not pk.is_trackable_key("enuri:")
