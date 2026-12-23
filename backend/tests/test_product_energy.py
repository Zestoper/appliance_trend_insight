"""제품 상세의 한 달 전기료: 같은 모델이 있을 때만 값을 준다. 실행: python -m pytest tests/test_product_energy.py"""
import asyncio
import os

os.environ.setdefault("JWT_SECRET", "test")

import app.services.public_data as pd  # noqa: E402
from app.routers.product_info import product_energy  # noqa: E402


def energy(monkeypatch, title, category, info):
    async def cached(cat):
        assert cat == category
        return info
    monkeypatch.setattr(pd, "get_kemco_model_info_cached", cached)
    return asyncio.run(product_energy(title=title, category=category))


def test_same_model_only(monkeypatch):
    info = {"power": {"RS84DB5002CW": 30.0}}
    got = energy(monkeypatch, "삼성전자 비스포크 냉장고 RS84DB5002CW", "냉장고", info)
    assert got == {"monthly_cost": 6440, "basis": None}      # 30kWh × 214.6원 → 10원 단위
    assert energy(monkeypatch, "LG 디오스 냉장고 S834MEE111", "냉장고", info)["monthly_cost"] is None


def test_no_data(monkeypatch):
    assert energy(monkeypatch, "삼성전자 냉장고 RS84DB5002CW", "냉장고", {}) == {"monthly_cost": None, "basis": None}


def test_air_purifier_shows_basis(monkeypatch):
    got = energy(monkeypatch, "삼성 블루스카이 AX060CG500G", "공기청정기", {"power": {"AX060CG500G": 10}})
    assert got["basis"] == "하루 8시간 사용 기준"
