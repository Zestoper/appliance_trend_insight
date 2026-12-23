"""통계청 품목별 물가지수: 요약 문구 · 표 번호가 바뀌었을 때 · 저장된 가격 안내.
실행: python -m pytest tests/test_price_index.py"""
import asyncio
import os

os.environ.setdefault("JWT_SECRET", "test")

import pytest  # noqa: E402

import app.services.price_index as pi  # noqa: E402
import app.services.public_data as pd  # noqa: E402
from app.routers.analysis import _stored_price_message  # noqa: E402


def months(last="202611", n=25):
    return [pi._ago(last, i) for i in range(n - 1, -1, -1)]


def series(values):
    return [{"ym": ym, "v": v} for ym, v in zip(months(n=len(values)), values)]


def test_ago_crosses_year():
    assert pi._ago("202611", 12) == "202511"
    assert pi._ago("202601", 1) == "202512"
    assert pi._ago("202603", 3) == "202512"


def test_tv_down():
    # 실제 값: TV 2025-11 97.56 → 2026-11 93.19
    got = pi.summarize("TV", series([97.56, 97, 97, 96.5, 96, 96, 95.5, 95, 95, 94.5, 94, 94, 93.19]))
    assert got["yoy_pct"] == -4.5
    assert got["headline"] == "TV 가격은 1년 전보다 4.5% 내렸어요"
    assert got["level"] == "low" and got["month"] == "2026년 11월"


def test_high_and_flat():
    up = pi.summarize("냉장고", series([94.72] + [95 + i * 0.4 for i in range(11)] + [99.55]))
    assert up["level"] == "high" and "올랐어요" in up["headline"]
    assert "지금이 최적" not in up["verdict"]
    assert pi.summarize("냉장고", series([100.0] * 12 + [100.5]))["level"] == "flat"


def test_broader_item_is_named_as_such():
    got = pi.summarize("로봇청소기", series([97.92] + [98.0] * 11 + [99.46]))
    assert got["headline"].startswith("청소기 가격") and got["is_broader"]
    assert "청소기 전체의 평균" in got["note"]
    assert not pi.summarize("건조기", series([100.0] * 13))["is_broader"]


def test_no_year_ago_value():
    assert pi.summarize("TV", series([97, 96, 95])) is None
    assert pi.summarize("TV", []) is None


def test_unknown_category_has_no_index():
    assert asyncio.run(pi.price_index("제습기")) is None
    assert asyncio.run(pi.price_index(None)) is None


def fake_kosis(monkeypatch, tables, names):
    calls = []

    async def _get(client, url, params):
        if url == pi.KOSIS_SEARCH_URL:
            return [{"TBL_ID": k, "TBL_NM": v} for k, v in names.items()]
        calls.append(params["tblId"])
        if params["tblId"] not in tables:
            raise pi.KosisTableMissing("해당 통계표가 존재하지 않습니다.")
        return tables[params["tblId"]]
    monkeypatch.setattr(pi, "_get", _get)
    monkeypatch.setattr(pd, "KOSIS_KEY", "k")
    return calls


def test_finds_new_table_after_rebase(monkeypatch):
    """기준 연도가 바뀌어 표 번호가 없어져도 이름으로 가장 최근 기준의 표를 찾는다."""
    row = [{"PRD_DE": "203112", "DT": "101", "C1_NM": "전국"}]
    calls = fake_kosis(monkeypatch, {"DT_NEW": row}, {
        "DT_OLD": "소비자물가지수(2025=100)", "DT_NEW": "소비자물가지수(2030=100)",
        "DT_X": "생활물가지수(2030=100)", "DT_Y": "연쇄방식 소비자물가지수(2030=100)"})
    assert asyncio.run(pd.fetch_kosis_cpi()) == [{"ym": "203112", "cpi": 101.0}]
    assert calls == ["DT_1M25003", "DT_NEW"]


def test_item_table_name_pattern(monkeypatch):
    fake_kosis(monkeypatch, {}, {"DT_A": "품목별 소비자물가지수(품목성질별: 2030=100)", "DT_B": "품목성질별 소비자물가지수(2030=100)"})
    assert asyncio.run(pi._find_table(None, pi.ITEM_TABLE[1])) == "DT_A"


def test_missing_everywhere_is_quiet_for_cpi(monkeypatch):
    fake_kosis(monkeypatch, {}, {})
    assert asyncio.run(pd.fetch_kosis_cpi()) == []
    with pytest.raises(pi.KosisTableMissing):
        asyncio.run(pi.fetch_table(pi.ITEM_TABLE))


def test_refresh_saves_only_our_items(monkeypatch):
    import app.services.naver_cache as nc
    saved = {}

    async def save(key, data, ttl_hours=0):
        saved[key] = data
    monkeypatch.setattr(nc, "set_db_cache", save)
    fake_kosis(monkeypatch, {"DT_1M25112": [
        {"C2_NM": "냉장고", "PRD_DE": "202611", "DT": "99.55"}, {"C2_NM": "냉장고", "PRD_DE": "202610", "DT": "99"},
        {"C2_NM": "쌀", "PRD_DE": "202611", "DT": "120"}, {"C2_NM": "TV", "PRD_DE": "202611", "DT": "-"}]}, {})
    assert asyncio.run(pi.refresh_price_index()) == 1
    assert [p["ym"] for p in saved[pi.CACHE_KEY]["items"]["냉장고"]] == ["202610", "202611"]


def test_stored_price_never_says_buy_now():
    for pct in (-12, 0, 8):
        msg = _stored_price_message(2205290, pct, "2026-12-22T11:53+09:00")
        assert msg.startswith("12월 22일에 저장한 가격(2,205,290원)") and "지금 가격은 판매처에서" in msg
        assert "최적" not in msg
