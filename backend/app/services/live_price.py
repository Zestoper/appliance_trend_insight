"""상품 가격 가져오기 스위치 (다나와 · 에누리).

2026-12-22부터 두 곳 모두 서버 접속을 막아서(403) 요청을 꺼 두었다. 허락을 받으면 Render 환경 변수에
LIVE_PRICE_FETCH=on 을 넣어 다시 켠다. 꺼져 있는 동안에는 마지막으로 받아 둔 상품과 가격을 보여 주고
화면마다 언제 가격인지 적는다.
"""
import os
import time
from datetime import datetime, timedelta, timezone

_KST = timezone(timedelta(hours=9))
_TTL = 600
_last: tuple[float, str | None] | None = None


def live_fetch_on() -> bool:
    return os.getenv("LIVE_PRICE_FETCH", "off").strip().lower() == "on"


async def last_price_at() -> str | None:
    """다나와 · 에누리에서 실제로 가격을 받아 온 마지막 시각 (한국 시간). 검색에 성공했을 때만 쌓이는 저장소 기준."""
    global _last
    if _last and time.time() - _last[0] < _TTL:
        return _last[1]
    from app.database import fetchone
    row = await fetchone("SELECT MAX(updated_at) AS at FROM search_store")
    at = row and row.get("at")
    value = datetime.fromtimestamp(float(at), _KST).isoformat(timespec="minutes") if at else None
    _last = (time.time(), value)
    return value
