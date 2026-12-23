"""웹 메인 화면용 읽기 전용 API.

- /api/home/deals  : 지금 사기 좋은 가전 — 가격 이력(product_price_history)에서 최근 30일 최저가를 새로 찍었거나
                     30일 평균보다 많이 내려간 제품. 사진 · 브랜드 · 품목은 다나와 검색 결과 저장소(search_store)에서 찾는다.
- /api/home/rising : 검색량 급상승 · 인기 — 네이버 데이터랩 일별 검색량으로 최근 7일과 그 전 7일을 비교한다.

화면에는 실제 값만 보여 준다. 값을 구할 수 없는 항목은 비워서 보내고(프런트가 그 칸을 숨긴다) 임의 숫자는 만들지 않는다.
"""
import asyncio
import json
import logging
import re
import time
from datetime import date, datetime, timedelta

import httpx
from fastapi import APIRouter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/home", tags=["home"])

# ── 지금 사기 좋은 가전 ──────────────────────────────────────────────────
DEAL_DAYS = 30
MIN_PRIOR_DAYS = 3      # 오늘 말고 비교할 날이 이만큼은 있어야 하락률을 믿는다
GRAPH_MIN_DAYS = 7      # 그래프는 기록이 이만큼 쌓인 제품만 그린다
MIN_DROP_PCT = 2.0      # 이보다 작게 내린 건 "사기 좋은"이라 하지 않는다 (30일 최저가는 별도로 넣는다)
MAX_DROP_PCT = 60.0     # 이보다 크게 내렸으면 잘못 쌓인 가격일 가능성이 커서 뺀다
FRESH_DAYS = 3          # 지금 가격이 이 날수보다 오래된 제품은 "지금 사기 좋은"에 넣지 않는다
# 개별 제품 key: 다나와 상품 번호(숫자) · 에누리 상품(enuri:숫자). 품목 평균 가격 줄은 품목 이름이 key라 빠진다
PRODUCT_KEY_RE = "^([0-9]+|enuri:[0-9]+)$"
_DEALS_TTL = 30 * 60
_deals_cache: dict = {}


async def _lookup_meta(deals: list[dict], store_for: set[str] | None = None) -> dict[str, dict]:
    """제품 사진 · 브랜드 · 품목을 찾는다 (없으면 그 칸은 비운다).

    1) product_meta (매일 가격 수집 때 같이 저장)
    2) 없으면 다나와 · 에누리 검색 결과 저장소(search_store)에서 상품 번호 → 상품 이름 순서로 찾는다
    """
    from app.config import CATEGORY_RULES
    from app.database import fetchall
    from app.services.product_meta import load_meta

    keys = [d["product_key"] for d in deals]
    out: dict[str, dict] = {k: dict(v) for k, v in (await load_meta(keys)).items()}

    def done(k: str) -> bool:
        m = out.get(k, {})
        return bool(m.get("image") and m.get("brand") and m.get("category"))

    sem = asyncio.Semaphore(8)   # 제품이 많아져서 (최대 80개) 한 번에 8개씩 동시에 찾는다

    async def one(d: dict) -> None:
        key, name = d["product_key"], d["name"]
        if done(key) or (store_for is not None and key not in store_for):
            return
        # 번호로 먼저 · 못 찾으면 이름으로 (가격 이력의 이름 = 검색 결과의 title)
        patterns = [f'%"id": {json.dumps(key)}%', f'%"title": {json.dumps(name, ensure_ascii=False)}%']
        for pat in patterns:
            if done(key):
                break
            try:
                async with sem:
                    rows = await fetchall(
                        "SELECT query, items FROM search_store WHERE items LIKE %s ORDER BY updated_at DESC LIMIT 3", (pat,),
                    )
            except Exception as e:
                logger.warning("[home] 제품 정보 조회 실패 [%s]: %s", key, e)
                break
            for r in rows:
                try:
                    items = json.loads(r["items"])
                except ValueError:
                    continue
                it = next((i for i in items if str(i.get("id")) == key or i.get("title") == name), None)
                if not it:
                    continue
                meta = out.setdefault(key, {})
                if not meta.get("image") and it.get("image"):
                    meta["image"] = it["image"]
                if not meta.get("brand") and (it.get("brand") or it.get("maker")):
                    meta["brand"] = it.get("brand") or it.get("maker")
                if not meta.get("category") and r["query"] in CATEGORY_RULES:
                    meta["category"] = r["query"]
                if done(key):
                    break

    await asyncio.gather(*(one(d) for d in deals))

    # 그래도 품목을 모르면 상품 이름에 품목 단어가 있는지로 정한다 (예: "… 에어프라이어 5.5L")
    for d in deals:
        meta = out.setdefault(d["product_key"], {})
        if meta.get("category"):
            continue
        for cat, rule in CATEGORY_RULES.items():
            if any(w and w in d["name"] for w in rule.get("must", [])):
                meta["category"] = cat
                break
    return out


def _kst_today() -> date:
    return (datetime.utcnow() + timedelta(hours=9)).date()


def _name_key(name: str) -> str:
    return re.sub(r"\s+", "", (name or "").lower())


def _pick_deals(rows: list[dict], limit: int, fresh_since: str | None = None, include_all: bool = False) -> list[dict]:
    """include_all=True면 사기 좋은 조건에 안 맞는 제품도 넣고 is_deal로 표시한다 (품목 탭 채우기용)
    — 냉장고 · 에어컨처럼 한 달 내내 가격이 거의 안 움직이는 품목은 조건에 맞는 제품이 1~2개뿐이라서."""
    by_key: dict[str, dict] = {}
    for r in rows:
        k = str(r["product_key"])
        d = str(r["snapshot_date"])[:10]
        p = int(r["price"])
        e = by_key.setdefault(k, {"name": r["product_name"], "days": {}})
        e["days"][d] = min(p, e["days"].get(d, p))
        if d >= max(e["days"]):
            e["name"] = r["product_name"]

    deals = []
    for k, e in by_key.items():
        days = sorted(e["days"].items())
        if len(days) < MIN_PRIOR_DAYS + 1:
            continue
        cur_date, cur = days[-1]
        if fresh_since and cur_date < fresh_since:
            continue   # 마지막 가격이 오래됐으면 지금 가격이라고 할 수 없다
        prior = [p for _, p in days[:-1]]
        avg_prior = sum(prior) / len(prior)
        drop_pct = (avg_prior - cur) / avg_prior * 100
        is_low = cur <= min(prior) and cur < max(prior)
        if drop_pct > MAX_DROP_PCT:
            continue   # 잘못 쌓인 가격일 가능성이 커서 어느 쪽에도 넣지 않는다
        is_deal = is_low or drop_pct >= MIN_DROP_PCT
        if not is_deal and not include_all:
            continue
        deals.append({
            "product_key": k,
            "name": e["name"],
            "price": cur,
            "drop_pct": round(drop_pct, 1),
            "below_avg": int(round(avg_prior - cur)),
            "is_30d_low": is_low,
            "is_deal": is_deal,
            "history_days": len(days),
            "history": [{"date": d, "price": p} for d, p in days] if len(days) >= GRAPH_MIN_DAYS else [],
            "price_date": cur_date,
        })
    deals.sort(key=lambda x: (x["is_deal"], x["is_30d_low"], x["drop_pct"]), reverse=True)
    # 다나와 · 에누리에 같은 제품이 따로 쌓인 경우 하나만 보여 준다
    out, seen = [], set()
    for d in deals:
        nk = _name_key(d["name"])
        if nk in seen:
            continue
        seen.add(nk)
        out.append(d)
    return out[:limit]


@router.get("/deals")
async def home_deals(limit: int = 4, per_cat: int = 0):
    """limit: 전체 탭에 보일 개수 · per_cat: 품목마다 따로 더 붙일 개수 (품목 탭이 전체 상위 몇 개에 묶이지 않게)
    categories: 품목별 개수 (많은 순) — 사기 좋은 조건에 맞는 전체 제품 기준"""
    limit = max(1, min(limit, 80))
    per_cat = max(0, min(per_cat, 20))
    ck = (limit, per_cat)
    hit = _deals_cache.get(ck)
    if hit and time.time() - hit[0] < _DEALS_TTL:
        return hit[1]
    from app.database import fetchall, fetchone
    from app.services.live_price import last_price_at, live_fetch_on
    today = _kst_today()
    if not live_fetch_on():
        # 가격 가져오기가 꺼져 있으면 마지막으로 가져온 날을 기준으로 고른다 (화면에 그 날짜를 적는다)
        try:
            today = min(today, date.fromisoformat((await last_price_at() or today.isoformat())[:10]))
        except Exception as e:
            logger.warning("[home] 마지막 가격 시각 조회 실패: %s", e)
    since = (today - timedelta(days=DEAL_DAYS)).isoformat()
    fresh_since = (today - timedelta(days=FRESH_DAYS)).isoformat()
    try:
        rows = await fetchall(
            "SELECT product_key, product_name, snapshot_date, MIN(min_price) AS price "
            "FROM product_price_history "
            "WHERE snapshot_date >= %s AND min_price > 0 AND product_key ~ %s "
            "GROUP BY product_key, product_name, snapshot_date",
            (since, PRODUCT_KEY_RE),
        )
        # 저장된 가격이 뒷날짜로 다시 쌓인 줄은 뺀다 (2026-12-23에 고친 문제)
        rows = [r for r in rows if str(r["snapshot_date"])[:10] <= today.isoformat()]
        tracked = await fetchone(
            "SELECT COUNT(DISTINCT product_key) AS n FROM product_price_history "
            "WHERE snapshot_date >= %s AND product_key ~ %s",
            (since, PRODUCT_KEY_RE),
        )
    except Exception as e:
        logger.warning("[home] 가격 이력 조회 실패: %s", e)
        return {"items": [], "tracked_products": None, "updated_at": None, "categories": []}

    # 최근 가격이 있는 추적 제품 전부 (사기 좋은 제품이 앞 · 나머지는 is_deal=False)
    tracked_all = _pick_deals(rows, 100000, fresh_since, include_all=True)
    # 사진 · 품목: 저장해 둔 정보와 이름 분류는 전부 · 검색 결과 저장소 조회는 앞쪽 250개만 (느려지지 않게)
    meta = await _lookup_meta(tracked_all, store_for={d["product_key"] for d in tracked_all[:250]})
    for d in tracked_all:
        d.update({"image": None, "brand": None, "category": None, **meta.get(d["product_key"], {})})
    all_deals = [d for d in tracked_all if d["is_deal"]]

    # 품목별: 추적 제품 수(많은 순) · 그중 사기 좋은 조건에 맞는 수
    counts: dict[str, int] = {}
    deal_counts: dict[str, int] = {}
    for d in tracked_all:
        c = d["category"]
        if c:
            counts[c] = counts.get(c, 0) + 1
            if d["is_deal"]:
                deal_counts[c] = deal_counts.get(c, 0) + 1
    picked = {d["product_key"] for d in all_deals[:limit]}      # 전체 탭: 사기 좋은 제품만
    if per_cat:
        taken: dict[str, int] = {}
        for d in tracked_all:                                     # 품목 탭: 사기 좋은 제품 먼저 · 모자라면 내린 순으로 채움
            c = d["category"]
            if c and taken.get(c, 0) < per_cat:
                taken[c] = taken.get(c, 0) + 1
                picked.add(d["product_key"])
    items = [d for d in tracked_all if d["product_key"] in picked]
    latest = max((d["price_date"] for d in items), default=None)
    result = {
        "items": items,
        "categories": [{"name": c, "count": n, "deals": deal_counts.get(c, 0)}
                       for c, n in sorted(counts.items(), key=lambda x: -x[1])],
        "total": len(all_deals),
        "tracked_products": int(tracked["n"]) if tracked and tracked.get("n") else None,
        "updated_at": latest,
        "sources": "다나와 · 에누리",
    }
    _deals_cache[ck] = (time.time(), result)
    return result


# ── 검색량 급상승 · 인기 ─────────────────────────────────────────────────
RISING_GROUPS = {
    "생활가전": ["냉장고", "세탁기", "건조기", "에어컨", "공기청정기", "로봇청소기", "식기세척기"],
    "계절가전": ["가습기", "제습기", "선풍기", "전기히터"],
    "주방가전": ["에어프라이어", "전기밥솥", "전자레인지", "커피머신", "믹서기", "전기포트"],
    "영상가전": ["TV", "사운드바", "프로젝터"],
}
ANCHOR = "냉장고"        # 데이터랩은 요청마다 최댓값을 100으로 맞춘다 → 모든 요청에 같은 단어를 넣어 기준을 맞춘다
_RISING_TTL = 6 * 3600
_RISING_KEY = "home:rising:v2"   # v2: 7개 · 주별 검색량(weeks) 추가
_rising_mem: tuple[float, dict] | None = None
_rising_lock = asyncio.Lock()


async def _datalab_batch(words: list[str], start: date, end: date) -> dict[str, dict[str, float]]:
    from app.config import NAVER_HEADERS
    body = {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "timeUnit": "date",
        "keywordGroups": [{"groupName": w, "keywords": [w]} for w in words],
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            "https://openapi.naver.com/v1/datalab/search",
            json=body, headers={**NAVER_HEADERS, "Content-Type": "application/json"},
        )
    data = resp.json()
    if "errorCode" in data:
        raise RuntimeError(data.get("errorMessage", "datalab error"))
    return {g["title"]: {d["period"]: float(d["ratio"]) for d in g.get("data", [])} for g in data.get("results", [])}


TOP_N = 7


def _rank_rows(stats: dict[str, dict], words: list[str], mode: str) -> list[dict]:
    """mode=rise: 최근 7일 / 전 7일 상승률 · mode=pop: 최근 7일 검색량(기준 단어로 맞춘 값)."""
    def score(w, cur_key, prev_key):
        s = stats[w]
        if mode == "pop":
            return s[cur_key]
        if s[prev_key] < 1:      # 비교 대상이 거의 0이면 상승률을 믿을 수 없다
            return None
        return (s[cur_key] - s[prev_key]) / s[prev_key] * 100

    now = [(w, score(w, "w0", "w1")) for w in words if w in stats]
    before = [(w, score(w, "w1", "w2")) for w in words if w in stats]
    now = [x for x in now if x[1] is not None]
    before = [x for x in before if x[1] is not None]
    # 급상승: 늘어난 품목이 먼저 · 늘어난 게 적으면 나머지도 변화율 순서대로 채운다 (줄어든 건 화면에 ↘로 표시)
    now.sort(key=lambda x: x[1], reverse=True)
    before.sort(key=lambda x: x[1], reverse=True)
    prev_rank = {w: i + 1 for i, (w, _) in enumerate(before)}
    rows = []
    for i, (w, v) in enumerate(now[:TOP_N]):
        rank = i + 1
        pr = prev_rank.get(w)
        change = "new" if pr is None or pr > TOP_N else pr - rank
        group = next((g for g, ws in RISING_GROUPS.items() if w in ws), None)
        s = stats[w]
        rows.append({
            "name": w, "group": group, "rank": rank, "change": change,
            "pct": round(v) if mode == "rise" else None,
            # 3주 검색량 (그 전 주 · 전 주 · 이번 주 — 기준 단어로 맞춘 값) — 줄마다 작은 막대로 보여 준다
            "weeks": [round(s["w2"], 1), round(s["w1"], 1), round(s["w0"], 1)],
        })
    return rows


async def _build_rising() -> dict:
    end = date.today() - timedelta(days=1)          # 오늘 검색량은 아직 덜 쌓였다
    start = end - timedelta(days=20)                 # 7일씩 세 구간 (지금 · 전 주 · 그 전 주)
    words = [w for ws in RISING_GROUPS.values() for w in ws if w != ANCHOR]
    batches = [words[i:i + 4] for i in range(0, len(words), 4)]
    results = await asyncio.gather(*[_datalab_batch([ANCHOR, *b], start, end) for b in batches],
                                   return_exceptions=True)

    stats: dict[str, dict] = {}
    for res in results:
        if isinstance(res, Exception):
            logger.warning("[home] 데이터랩 실패: %s", res)
            continue
        anchor = res.get(ANCHOR) or {}
        anchor_sum = sum(anchor.values())
        if anchor_sum <= 0:
            continue
        for w, series in res.items():
            def week(k):
                lo = end - timedelta(days=7 * (k + 1) - 1)
                hi = end - timedelta(days=7 * k)
                return sum(v for d, v in series.items() if lo.isoformat() <= d <= hi.isoformat())
            # 인기 비교용: 같은 요청 안의 기준 단어 합으로 나눠 요청끼리 비교할 수 있게 한다
            scale = 100.0 / anchor_sum
            stats[w] = {"w0": week(0) * scale, "w1": week(1) * scale, "w2": week(2) * scale}

    if len(stats) < 5:
        return {}
    out = {"rise": {}, "pop": {}}
    groups = {"전체": [w for ws in RISING_GROUPS.values() for w in ws], **RISING_GROUPS}
    for g, ws in groups.items():
        out["rise"][g] = _rank_rows(stats, ws, "rise")
        out["pop"][g] = _rank_rows(stats, ws, "pop")
    out["groups"] = list(groups)
    out["period"] = {"start": (end - timedelta(days=6)).isoformat(), "end": end.isoformat()}
    out["updated_at"] = datetime.now().isoformat(timespec="minutes")
    out["source"] = "네이버 데이터랩"
    return out


@router.get("/price-index")
async def home_price_index():
    """통계청 품목별 물가지수 — 1년 전보다 많이 내린 품목부터. 더 넓은 품목 값(청소기 전체 등)은 뺀다."""
    from app.services.price_index import ITEM_OF, price_index
    rows = [r for c in ITEM_OF if (r := await price_index(c)) and not r["is_broader"]]
    if not rows:
        return {"items": []}
    newest = max(r["ym"] for r in rows)
    rows = sorted((r for r in rows if r["ym"] == newest), key=lambda r: r["yoy_pct"])
    return {"items": [{"name": r["category"], "yoy_pct": r["yoy_pct"], "level": r["level"]} for r in rows],
            "source": rows[0]["source"]}


@router.get("/rising")
async def home_rising():
    global _rising_mem
    from app.routers.analysis import _trend_db_load, _trend_db_save
    if _rising_mem and time.time() - _rising_mem[0] < _RISING_TTL:
        return _rising_mem[1]
    async with _rising_lock:
        if _rising_mem and time.time() - _rising_mem[0] < _RISING_TTL:
            return _rising_mem[1]
        saved = await _trend_db_load(_RISING_KEY)
        if saved and time.time() - saved[0] < _RISING_TTL:
            _rising_mem = saved
            return saved[1]
        try:
            result = await _build_rising()
        except Exception as e:
            logger.warning("[home] 급상승 계산 실패: %s", e)
            result = {}
        if result:
            ts = time.time()
            _rising_mem = (ts, result)
            await _trend_db_save(_RISING_KEY, ts, result)
            return result
        # 새로 못 만들면 예전 결과라도 (없으면 빈 값 → 화면에서 이 칸을 숨긴다)
        return saved[1] if saved else {}
