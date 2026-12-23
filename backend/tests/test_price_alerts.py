"""가격 알림: 등록 규칙 · 개수 제한 · 매일 확인 푸시 판단. 실행: python -m pytest tests/test_price_alerts.py"""
import asyncio
import os
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

os.environ.setdefault("JWT_SECRET", "test")

import app.database as db  # noqa: E402
from app.services import price_alerts as pa  # noqa: E402

NOW = datetime(2026, 11, 22, tzinfo=timezone.utc)


def run(c):
    return asyncio.run(c)


class FakeDB:
    """create_alert · list_alerts · _evaluate가 쓰는 쿼리만 흉내 낸다."""

    def __init__(self, active_count=0, dup=False):
        self.active_count = active_count
        self.dup = dup
        self.updates = []
        self.inserted = None

    def install(self, monkeypatch):
        async def fetchone(sql, args=None):
            if "COUNT(*)" in sql:
                return {"n": self.active_count}
            if "SELECT alert_id FROM price_alert" in sql:
                return {"alert_id": 1} if self.dup else None
            return None

        async def fetchall(sql, args=None):
            if "product_signal_state" in sql:
                return [{"product_key": "RS84DB5002CW", "category": "냉장고", "image": "img", "min_price": 1500000,
                         "hist_avg_price": 1700000, "vs_hist_pct": -11.8, "signal_type": "buy", "demand_slope": 0.5,
                         "history": '[{"date": "2026-11-21", "min_price": 1500000}]', "updated_at": NOW}]
            if "FROM price_alert" in sql:
                return [{"alert_id": 9, "user_id": 7, "product_name": "삼성 냉장고 RS84DB5002CW",
                         "product_key": "RS84DB5002CW", "target_price": None, "is_active": True,
                         "last_signal_type": "buy", "last_notified_price": None, "signal_notified_at": None}]
            return []

        async def execute(sql, args=None):
            self.updates.append((sql, args))
            return 1

        async def returning(sql, args=None):
            self.inserted = args
            return 9

        monkeypatch.setattr(db, "fetchone", fetchone)
        monkeypatch.setattr(db, "fetchall", fetchall)
        monkeypatch.setattr(db, "execute", execute)
        monkeypatch.setattr(db, "_execute_returning", returning)
        return self


@pytest.mark.parametrize("target", [None, 0, -1])
def test_target_required(monkeypatch, target):
    FakeDB().install(monkeypatch)
    with pytest.raises(HTTPException) as e:
        run(pa.create_alert(7, "삼성 냉장고 RS84DB5002CW", target, 0, "", "below"))
    assert e.value.status_code == 400


def test_register_and_list_fields(monkeypatch):
    fake = FakeDB().install(monkeypatch)
    item = run(pa.create_alert(7, "삼성 냉장고 RS84DB5002CW", 1400000, 0, "", "below", hint="냉장고"))
    assert fake.inserted[6] == "RS84DB5002CW" and fake.inserted[2] == 1400000
    assert item["min_price"] == 1500000 and item["vs_hist_pct"] == -11.8
    # 서버 내부 기록은 내려주지 않는다
    assert "last_signal_type" not in item and "last_notified_price" not in item


def test_limit(monkeypatch):
    FakeDB(active_count=pa.ALERT_LIMIT).install(monkeypatch)
    with pytest.raises(HTTPException) as e:
        run(pa.create_alert(7, "LG 세탁기 F24WDWP", 900000, 0, "", "below"))
    assert e.value.status_code == 400
    assert e.value.detail == f"가격 알림은 {pa.ALERT_LIMIT}개까지 등록할 수 있어요"


def test_duplicate_409(monkeypatch):
    FakeDB(dup=True).install(monkeypatch)
    with pytest.raises(HTTPException) as e:
        run(pa.create_alert(7, "삼성 냉장고 RS84DB5002CW", 1000000, 0, "", "below"))
    assert e.value.status_code == 409


# ── 매일 확인 판단 ──

def row(**kw):
    base = {"alert_id": 9, "user_id": 7, "product_name": "삼성 냉장고", "target_price": None,
            "last_notified_price": None}
    base.update(kw)
    return base


def block(price):
    return {"min_price": price}


def test_target_first_then_only_lower(monkeypatch):
    FakeDB().install(monkeypatch)
    assert run(pa._evaluate(row(target_price=1000000), block(990000)))[0] == "target"
    # 같은 가격이면 다시 안 보냄 · 더 내려가면 보냄
    assert run(pa._evaluate(row(target_price=1000000, last_notified_price=990000), block(990000))) is None
    assert run(pa._evaluate(row(target_price=1000000, last_notified_price=990000), block(950000)))[0] == "target"


def test_target_rebound_resets(monkeypatch):
    fake = FakeDB().install(monkeypatch)
    assert run(pa._evaluate(row(target_price=1000000, last_notified_price=990000), block(1100000))) is None
    assert any("last_notified_price = NULL" in s for s, _ in fake.updates)


def test_new_product_checked_right_after_register(monkeypatch):
    FakeDB().install(monkeypatch)

    async def no_state(keys):
        return {}
    called = []
    monkeypatch.setattr(pa, "_states", no_state)
    monkeypatch.setattr(pa, "_spawn", lambda coro: (called.append(1), coro.close()))
    pa._last_refresh.clear()
    run(pa.create_alert(7, "LG전자 스탠바이미2 Max 32LX6BPGA", 979000, 1278780, "", "below"))
    # 처음 보는 제품이면 등록 직후 지금 가격을 한 번 확인한다 (다음 날 새벽까지 '확인하지 못했어요' 방지)
    # (가짜 DB 목록의 다른 제품도 상태가 없어서 한 번 더 확인이 걸린다)
    assert "32LX6BPGA" in pa._last_refresh and len(called) >= 1


def test_refresh_dedup_10min(monkeypatch):
    called = []
    monkeypatch.setattr(pa, "_spawn", lambda coro: (called.append(1), coro.close()))
    pa._last_refresh.clear()
    pa._refresh_soon("32LX6BPGA", "LG전자 스탠바이미2 Max 32LX6BPGA", None)
    pa._refresh_soon("32LX6BPGA", "LG전자 스탠바이미2 Max 32LX6BPGA", None)
    assert called == [1]


def test_no_price_still_marks_checked(monkeypatch):
    fake = FakeDB().install(monkeypatch)
    import app.services.product_price as pp
    import app.services.price_service as ps

    async def items(q):
        return []

    async def danawa(*a, **k):
        return {"history": []}

    async def no_block(*a, **k):
        return None, [], None, None
    monkeypatch.setattr(pp, "fetch_product_price_items", items)
    monkeypatch.setattr(pp, "build_price_block", no_block)
    monkeypatch.setattr(ps, "get_danawa_price_history", danawa)
    assert run(pa.refresh_product_state("LG전자 스탠바이미2 Max 32LX6BPGA")) is None
    # 가격을 못 찾아도 확인 시각은 남긴다 (이미 가격이 있으면 덮지 않음)
    assert any("INSERT INTO product_signal_state" in sql and "min_price IS NULL" in sql for sql, _ in fake.updates)


def test_price_alert_push_data_has_product_fields():
    """앱이 알림을 누르면 제품 화면을 바로 열 수 있게 제품 정보를 문자열로 담는다"""
    from app.services.price_alerts import price_alert_push_data
    row = {"alert_id": 12, "product_name": "LG전자 스탠바이미2 Max 32LX6BPGA",
           "product_url": "https://prod.danawa.com/info/?pcode=1", "image": None, "category": None}
    data = price_alert_push_data(row, "target", 1278780, "https://img/x.jpg")
    assert data == {
        "type": "price_alert", "alert_id": "12", "reason": "target",
        "product_name": "LG전자 스탠바이미2 Max 32LX6BPGA",
        "product_url": "https://prod.danawa.com/info/?pcode=1",
        "image": "https://img/x.jpg", "price": "1278780", "category": "",
    }
    assert all(isinstance(v, str) for v in data.values())
