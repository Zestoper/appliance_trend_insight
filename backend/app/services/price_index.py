"""품목별 가격 추이 — 통계청(국가데이터처) 소비자물가지수의 가전 품목 지수 (KOSIS).

- 쇼핑몰 가격과 달리 매달 공식 발표되는 값이라 상품 검색이 막혀도 "이 품목이 요즘 싼 편인지"를 말할 수 있다.
- 품목 전체의 평균 변화다. 특정 모델의 가격이 아니므로 화면과 답변에 그렇게 적는다.
- 기준 연도가 바뀌면(2026-12: 2020 → 2025) 표 번호가 통째로 바뀐다 → 표가 없다고 하면 이름으로 새 번호를 찾는다.
"""
import logging
import re

import httpx

logger = logging.getLogger(__name__)

KOSIS_DATA_URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
KOSIS_SEARCH_URL = "https://kosis.kr/openapi/statisticsSearch.do"

TOTAL_TABLE = ("DT_1M25003", r"소비자물가지수\((\d{4})=100\)")                       # 전체 물가
ITEM_TABLE = ("DT_1M25112", r"품목별 소비자물가지수\(품목성질별: ?(\d{4})=100\)")      # 품목별

CACHE_KEY = "ext:kosis:appliance:v1"
MONTHS = 25            # 최근 2년 + 1년 전 비교에 필요한 한 달
SOURCE = "국가데이터처 소비자물가지수"

# 우리 품목 → 통계청 품목 이름. 이름이 다르면 화면에 '○○ 전체 기준'이라고 밝힌다. 없는 품목(제습기 · 가습기)은 보여 주지 않는다.
ITEM_OF: dict[str, str] = {
    "냉장고": "냉장고", "세탁기": "세탁기", "건조기": "의류건조기", "TV": "TV", "에어컨": "에어컨",
    "공기청정기": "공기청정기", "식기세척기": "식기세척기", "전기밥솥": "전기밥솥", "선풍기": "선풍기",
    "전자레인지": "전자레인지", "전기레인지": "전기레인지",
    "로봇청소기": "청소기", "에어프라이어": "소형주방가전",
}
_SAME_THING = {"의류건조기"}      # 이름만 다르고 같은 품목


class KosisTableMissing(Exception):
    """기준 연도 개편 등으로 표 번호가 없어졌을 때."""


async def _get(client: httpx.AsyncClient, url: str, params: dict):
    from app.services.public_data import KOSIS_KEY
    r = await client.get(url, params={"apiKey": KOSIS_KEY, "format": "json", "jsonVD": "Y", **params})
    data = r.json()
    if isinstance(data, dict) and data.get("err"):
        if data["err"] == "21":
            raise KosisTableMissing(data.get("errMsg", ""))
        raise RuntimeError(f"KOSIS {data['err']}: {data.get('errMsg')}")
    return data


async def _find_table(client: httpx.AsyncClient, pattern: str) -> str | None:
    """표 이름으로 지금 쓰는 표 번호를 찾는다 (기준 연도가 가장 최근인 것)."""
    name = re.split(r"\\\(", pattern)[0]
    rows = await _get(client, KOSIS_SEARCH_URL, {"method": "getList", "searchNm": name, "orgId": "101", "resultCount": "20"})
    best = None
    for row in rows if isinstance(rows, list) else []:
        m = re.fullmatch(pattern, (row.get("TBL_NM") or "").strip())
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), row["TBL_ID"])
    return best[1] if best else None


async def fetch_table(table: tuple[str, str], **params) -> list[dict]:
    """KOSIS 표를 받는다. 적어 둔 번호가 없어졌으면 이름으로 새 번호를 찾아 한 번 더 받는다."""
    from app.services.public_data import KOSIS_KEY
    if not KOSIS_KEY:
        return []
    tbl_id, pattern = table
    base = {"method": "getList", "orgId": "101", "itmId": "T", "objL1": "T10", "prdSe": "M", **params}
    async with httpx.AsyncClient(timeout=40.0) as client:
        try:
            rows = await _get(client, KOSIS_DATA_URL, {**base, "tblId": tbl_id})
        except KosisTableMissing:
            new_id = await _find_table(client, pattern)
            logger.warning("[KOSIS] 표 %s가 없어졌음 → 이름으로 찾은 새 표: %s", tbl_id, new_id)
            if not new_id or new_id == tbl_id:
                raise
            rows = await _get(client, KOSIS_DATA_URL, {**base, "tblId": new_id})
    return rows if isinstance(rows, list) else []


async def refresh_price_index() -> int:
    """가전 품목 지수를 받아 DB 캐시에 저장한다. 저장한 품목 수를 돌려준다."""
    from app.services.naver_cache import set_db_cache
    rows = await fetch_table(ITEM_TABLE, objL2="ALL", newEstPrdCnt=str(MONTHS))
    wanted = set(ITEM_OF.values())
    items: dict[str, list[dict]] = {}
    for r in rows:
        name = r.get("C2_NM") or ""
        if name in wanted and r.get("DT"):
            try:
                v = float(r["DT"])
            except ValueError:      # 값이 없는 달은 "-"로 온다
                continue
            items.setdefault(name, []).append({"ym": r["PRD_DE"], "v": v})
    for v in items.values():
        v.sort(key=lambda x: x["ym"])
    if items:
        await set_db_cache(CACHE_KEY, {"items": items}, ttl_hours=24 * 45)
    return len(items)


def _ago(ym: str, months: int) -> str:
    n = int(ym[:4]) * 12 + int(ym[4:]) - 1 - months
    return f"{n // 12}{n % 12 + 1:02d}"


def _josa(word: str, a: str, b: str) -> str:
    code = ord(word[-1]) - 0xAC00
    return a if 0 <= code <= 11171 and code % 28 else b


def summarize(category: str, series: list[dict]) -> dict | None:
    """지수 목록 → 화면 · 답변에 쓸 요약. 1년 전 값이 없으면 비교할 수 없으므로 None."""
    by = {p["ym"]: p["v"] for p in series}
    if not by:
        return None
    last = max(by)
    now, year_ago = by[last], by.get(_ago(last, 12))
    if not year_ago:
        return None
    yoy = round((now / year_ago - 1) * 100, 1)
    q = by.get(_ago(last, 3))
    recent = round((now / q - 1) * 100, 1) if q else None
    year = [by[ym] for i in range(12) if (ym := _ago(last, i)) in by]
    lo, hi = min(year), max(year)
    spread = (hi - lo) / lo * 100

    # 최근 1년 안에서 지금이 어디쯤인지 — 1년 내내 거의 그대로면(폭 2% 미만) 위치를 말하지 않는다
    if spread < 2:
        level, verdict = "flat", "최근 1년 동안 가격 변화가 거의 없어요. 필요할 때 사도 괜찮아요."
    else:
        pos = (now - lo) / (hi - lo)
        if pos <= 0.25:
            level, verdict = "low", "최근 1년 중 낮은 편이에요. 살 생각이었다면 괜찮은 때예요."
        elif pos >= 0.75:
            level, verdict = "high", "최근 1년 중 높은 편이에요. 급하지 않으면 할인 행사를 기다려 보세요."
        else:
            level, verdict = "mid", "최근 1년 중 중간쯤이에요."

    item = ITEM_OF[category]
    same = item == category or item in _SAME_THING
    label = category if same else item
    month = f"{last[:4]}년 {int(last[4:])}월"
    if yoy == 0:
        change = "1년 전과 같아요"
    else:
        change = f"1년 전보다 {abs(yoy)}% {'올랐어요' if yoy > 0 else '내렸어요'}"
    return {
        "category": category,
        "item": label,
        "is_broader": not same,          # 로봇청소기 → '청소기' 전체처럼 더 넓은 품목의 값
        "ym": last,
        "month": month,
        "yoy_pct": yoy,
        "recent_3m_pct": recent,
        "level": level,
        "headline": f"{label} 가격은 {change}",
        "verdict": verdict,
        "note": f"{label}{'' if same else ' 전체'}의 평균 변화예요 · 이 모델의 가격은 아니에요",
        "source": f"{SOURCE} · {month}",
        "series": [{"ym": p["ym"], "v": p["v"]} for p in series[-MONTHS:]],
    }


async def price_index(category: str | None) -> dict | None:
    if category not in ITEM_OF:
        return None
    from app.services.naver_cache import get_db_cache_stale
    cached = await get_db_cache_stale(CACHE_KEY) or {}
    series = (cached.get("items") or {}).get(ITEM_OF[category]) or []
    return summarize(category, series)


def index_for_llm(idx: dict) -> str:
    parts = [f"{idx['headline']} ({idx['source']})", idx["verdict"], idx["note"]]
    if idx.get("recent_3m_pct") is not None:
        parts.insert(1, f"최근 3개월 변화 {idx['recent_3m_pct']:+.1f}%")
    return " / ".join(parts)
