"""단일 제품 화면 · 제품 비교 화면에서 쓰는 제품 세부 정보 (2026-12 추가).

- 목록에서 넘어온 제품(다나와 · 에누리)의 모델명으로 에누리를 검색해 같은 모델을 찾고
  에누리 검색 결과에 함께 실려 오는 사양(분류 · 형태 · 용량 · 에너지 등급 · 크기 · 색상) ·
  한 줄 설명 · 후기 키워드를 돌려준다. 에누리가 준 값만 쓰고 없는 값은 비워 둔다.
- 같은 시리즈의 다른 색상 · 다른 용량 모델(variants)은 시리즈 이름으로 한 번 더 검색해서 찾는다.
- 에누리가 막혔거나 같은 모델을 못 찾으면 found=False — 화면은 그 칸을 숨긴다.
"""
import re
import time

from fastapi import APIRouter, Query

router = APIRouter()

_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
_TTL = 1800
_CACHE_MAX = 300
MAX_VARIANTS = 8


def _norm(s: str) -> str:
    return re.sub(r"[^0-9A-Z가-힣]", "", (s or "").upper())


def _series_name(title: str, model: str | None) -> str:
    """"LG전자 디오스 AI 오브제컬렉션 김치톡톡 Z490MEEF11" → "LG전자 디오스 AI 오브제컬렉션 김치톡톡" """
    if not model:
        return ""
    words = title.split()
    out = []
    for w in words:
        if _norm(model) in _norm(w):
            break
        out.append(w)
    return " ".join(out) if len(out) >= 2 and len(out) < len(words) else ""


def spec_signature(specs: dict | None) -> tuple | None:
    """색을 뺀 사양 전부 — 두 모델의 이 값이 같으면 "색만 다른 같은 제품"이다.
    (국내 가전은 색마다 모델명이 따로라서 모델명으로는 알 수 없다 · 기능이 하나라도 다르면 다른 제품)"""
    if not specs:
        return None
    colors = set(specs.get("colors") or [])
    vals = {f"kind={specs.get('kind')}", f"capacity={specs.get('capacity')}", f"energy={specs.get('energy')}",
            f"size={specs.get('size')}", f"finish={specs.get('finish')}"}
    vals |= {f"type={t}" for t in specs.get("types") or []}
    for g in specs.get("groups") or []:
        for label, val in g.get("rows") or []:
            if label != "색상":
                vals.add(f"{label}={val}")
        for f in g.get("features") or []:
            if f not in colors:
                vals.add(f"feature={f}")
    return tuple(sorted(vals))


def _brief(it: dict) -> dict:
    sp = it.get("specs") or {}
    return {
        "id": it.get("id"),
        "title": it.get("title"),
        "price": it.get("price") or 0,
        "image": it.get("image") or "",
        "link": it.get("link") or "",
        "mallName": it.get("mallName") or "",
        "brand": it.get("brand") or "",
        "release": it.get("release"),
        "colors": sp.get("colors") or [],
        "capacity": sp.get("capacity"),
        "finish": sp.get("finish"),
        "energy": sp.get("energy"),
        "types": sp.get("types") or [],
    }


@router.get("/api/product/specs")
async def product_specs(
    title: str = Query(..., min_length=1, max_length=300),
    id: str = Query("", max_length=60),
    variants: bool = Query(True),
):
    from app.services.enuri_search import enuri_search_items
    from app.services.g2b_shop import find, is_g2b_id
    from app.services.product_match import product_key_for

    if is_g2b_id(id):       # 조달청 제품은 등록 정보를 그대로 쓴다
        try:
            it = await find(id)
        except Exception as e:
            print(f"[product-specs] 조달청 제품 조회 실패 '{id}': {type(e).__name__}: {e}")
            it = None
        if not it:
            return {"found": False}
        return {"found": True, **_brief(it), "categories": it["categories"], "description": None, "specs": it["specs"],
                "highlights": [], "reviewCount": 0, "reviewScore": 0, "sellerCount": 0, "model": it["model"],
                "variants": [], "source": "g2b"}

    title = re.sub(r"\s+", " ", title).strip()
    key = (title, id, "v" if variants else "")
    c = _CACHE.get(key)
    if c and time.time() - c[0] < _TTL:
        return c[1]

    model, _ = product_key_for(title)
    try:
        items = await enuri_search_items(model or title)
    except Exception as e:
        # 에누리에 물어볼 수 없으면 저장해 둔 검색 결과의 사양을 쓴다 (사양은 가격과 달리 바뀌지 않는다)
        from app.services.live_price import live_fetch_on
        from app.services.search_store import find_stored_items
        if live_fetch_on():
            print(f"[product-specs] '{title}' 에누리 검색 실패: {type(e).__name__} {e}")
        try:
            items = await find_stored_items(id, model)
        except Exception as e2:
            print(f"[product-specs] '{title}' 저장된 사양 조회 실패: {type(e2).__name__}: {e2}")
            return {"found": False}

    hit = None
    if id:
        hit = next((it for it in items if it.get("id") == id), None)
    if not hit and model:
        m = _norm(model)
        hit = next((it for it in items if m and m in _norm(it.get("title"))), None)
    if not hit:
        hit = next((it for it in items if _norm(it.get("title")) == _norm(title)), None)
    if not hit or not (hit.get("specs") or hit.get("description") or hit.get("highlights")):
        return {"found": False}

    result = {
        "found": True,
        **_brief(hit),
        "categories": hit.get("categories") or [],
        "description": hit.get("description"),
        "specs": hit.get("specs"),
        "highlights": hit.get("highlights") or [],
        "reviewCount": hit.get("reviewCount") or 0,
        "reviewScore": hit.get("reviewScore") or 0,
        "sellerCount": hit.get("sellerCount") or 0,
        "model": model,
        "variants": [],
    }

    series = _series_name(hit.get("title") or "", model) if variants else ""
    if series:
        try:
            same = await enuri_search_items(series)
        except Exception:
            same = []
        kind = (hit.get("specs") or {}).get("kind")
        my_sig = spec_signature(hit.get("specs"))
        seen = {hit.get("id")}
        for it in same:
            if it.get("id") in seen or not (it.get("title") or "").startswith(series):
                continue
            if kind and (it.get("specs") or {}).get("kind") != kind:
                continue
            if not it.get("price"):
                continue
            seen.add(it.get("id"))
            b = _brief(it)
            # 색만 다른 같은 제품인지 (색 말고 모든 사양이 같고 색이 다름)
            b["sameButColor"] = bool(
                my_sig and spec_signature(it.get("specs")) == my_sig
                and b["colors"] and b["colors"] != (hit.get("specs") or {}).get("colors")
            )
            result["variants"].append(b)
            if len(result["variants"]) >= MAX_VARIANTS:
                break
        result["series"] = series

    if len(_CACHE) >= _CACHE_MAX:
        del _CACHE[min(_CACHE, key=lambda k: _CACHE[k][0])]
    _CACHE[key] = (time.time(), result)
    return result


@router.get("/api/product/similar")
async def similar_products(
    title: str = Query(..., min_length=1, max_length=300),
    price: int = Query(..., gt=0),
    category: str | None = Query(None, max_length=50),
    id: str | None = Query(None, max_length=60),
    capacity: str | None = Query(None, max_length=30),
    kind: str | None = Query(None, max_length=40),
):
    """제품 상세의 '비슷한 제품'. 품목을 모르거나 상품 검색이 막히면 빈 목록 — 화면은 그 칸을 숨긴다."""
    from app.config import CATEGORY_RULES
    from app.services.product_match import brand_from_title, detect_category, product_key_for
    from app.routers.naver import search_products
    from app.services.g2b_shop import all_items, is_g2b_id
    from app.services.similar_products import pick_similar

    model, _ = product_key_for(title)
    try:
        if category not in CATEGORY_RULES:      # 화면이 넘긴 값은 "LG 냉장고" 같은 검색어일 수도 있다
            category = await detect_category(title, category or "", model)
        if not category:
            return {"category": None, "items": []}
        if is_g2b_id(id):    # 가격 기준이 같은 것끼리 — 조달청 제품은 조달청 제품과만 견준다
            found = {"items": [it for it in await all_items() if it["category"] == category]}
        else:
            found = await search_products(query=category, page=1, display=60, sort="sim", category=category)
    except Exception as e:
        print(f"[similar] 비슷한 제품 조회 실패 '{title[:40]}': {type(e).__name__}: {e}")
        return {"category": category, "items": []}

    items = pick_similar(
        found.get("items", []), title, price, model=model, product_id=id, capacity=capacity, kind=kind,
        brand_of=lambda it: brand_from_title(it.get("title", "")) or it.get("brand") or None,
    )
    return {"category": category, "items": items}


@router.get("/api/price-status")
async def price_status():
    """상품 가격을 지금 가져오고 있는지 · 마지막으로 가져온 시각 (화면의 '○월 ○일 기준' 안내) · 조달청 제품 수와 받은 시각."""
    from app.services.g2b_shop import all_items, updated_at
    from app.services.live_price import last_price_at, live_fetch_on
    try:
        at = await last_price_at()
    except Exception as e:
        print(f"[price-status] 마지막 가격 시각 조회 실패: {type(e).__name__}: {e}")
        at = None
    try:
        public, public_at = len(await all_items()), await updated_at()
    except Exception as e:
        print(f"[price-status] 조달청 제품 수 조회 실패: {type(e).__name__}: {e}")
        public, public_at = 0, None
    return {"live": live_fetch_on(), "last_at": at, "public_products": public, "public_at": public_at}


@router.get("/api/product/price-index")
async def product_price_index(
    title: str = Query("", max_length=300),
    category: str | None = Query(None, max_length=50),
):
    """통계청 품목별 물가지수로 본 이 품목의 가격 추이. 자료가 없는 품목이면 index가 비어 있다 — 화면은 그 칸을 숨긴다."""
    from app.config import CATEGORY_RULES
    from app.services.price_index import price_index
    from app.services.product_match import detect_category, product_key_for
    try:
        if category not in CATEGORY_RULES:
            q = (title or category or "").strip()
            category = await detect_category(q, category or "", product_key_for(q)[0]) if q else None
        return {"category": category, "index": await price_index(category)}
    except Exception as e:
        print(f"[price-index] 가격 추이 조회 실패 '{title[:40]}': {type(e).__name__}: {e}")
        return {"category": None, "index": None}


@router.get("/api/product/energy")
async def product_energy(
    title: str = Query(..., min_length=1, max_length=300),
    category: str | None = Query(None, max_length=50),
):
    """에너지공단 자료로 계산한 한 달 전기료. 같은 모델이 없으면 monthly_cost가 비어 있다 — 화면은 그 칸을 숨긴다."""
    from app.config import CATEGORY_RULES
    from app.services.product_match import _MODEL_CANDIDATE_RE, detect_category, product_key_for
    from app.services.public_data import AIR_PURIFIER_HOURS_PER_DAY, get_kemco_model_info_cached
    from app.services.public_insights import monthly_cost

    model, _ = product_key_for(title)
    try:
        if category not in CATEGORY_RULES:
            category = await detect_category(title, category or "", model)
        info = await get_kemco_model_info_cached(category) if category else {}
    except Exception as e:
        print(f"[energy] 전기료 조회 실패 '{title[:40]}': {type(e).__name__}: {e}")
        info = {}
    power, cost = info.get("power", {}), info.get("cost", {})
    won = next((w for m in _MODEL_CANDIDATE_RE.findall(title.upper()) if len(m) >= 6
                and (w := monthly_cost(power.get(m), cost.get(m)))), None)
    # 공기청정기는 하루 사용 시간을 가정한 값이라 기준을 같이 내려준다
    basis = f"하루 {AIR_PURIFIER_HOURS_PER_DAY}시간 사용 기준" if won and category == "공기청정기" else None
    return {"monthly_cost": won, "basis": basis}
