"""관리자 전용 API — 예측 모델 백테스트와 공공데이터 수집 상태."""
from fastapi import APIRouter, Depends

from app.auth import require_admin
from app.services import forecast_backtest

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/backtest")
async def backtest():
    return await forecast_backtest.backtest_forecast()


@router.get("/backtest-weather")
async def backtest_weather():
    return await forecast_backtest.backtest_weather()


@router.get("/public-data-status")
async def public_data_status():
    """공공데이터 캐시에 무엇이 몇 건 쌓였는지 확인."""
    from app.services.naver_cache import get_db_cache_stale
    from app.services.public_data import KEMCO_CACHE_PREFIX, _KCA_CATEGORIES, _KEMCO_CAT_PATH_MAP
    status = {}
    for key in ("ext:kma:history", "ext:airkorea:history"):
        c = await get_db_cache_stale(key)
        items = (c or {}).get("items") or []
        status[key] = {"count": len(items), "first": items[0]["date"] if items else None,
                       "last": items[-1]["date"] if items else None}
    status["kca_fields"] = ((await get_db_cache_stale("ext:kca:_fields")) or {}).get("keys")
    for cat in _KCA_CATEGORIES:
        c = await get_db_cache_stale(f"ext:kca:{cat}")
        status[f"ext:kca:{cat}"] = len((c or {}).get("items") or [])
    for cat in _KEMCO_CAT_PATH_MAP:
        c = await get_db_cache_stale(f"{KEMCO_CACHE_PREFIX}{cat}") or {}
        status[f"kemco:{cat}"] = {"models": len(c.get("map", {})), "power": len(c.get("power", {})),
                                  "cost": len(c.get("cost", {})), "fields": c.get("sample")}
    return status
