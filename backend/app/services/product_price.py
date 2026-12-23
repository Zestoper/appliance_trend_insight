"""제품 하나의 지금 최저가와 가격 이력 (가격 알림의 매일 확인 · 등록 직후 확인이 쓴다)."""
import json
import logging
from datetime import date

from app.config import CATEGORY_RULES
from app.services.product_match import brand_from_title

logger = logging.getLogger(__name__)

def _clean_product_items(items: list[dict], category: str | None, ref_price: int | None) -> list[dict]:
    """모델명으로 쇼핑 검색하면 본체가 아니라 그 모델용 필터 · 부품 · 소모품이 같이 잡힌다.
    (예: 냉장고 RS84DB5002CW 검색 → 3만원짜리 정품필터가 '최저가'로 잡혀 가격 분석과 경쟁 제품 비교가 전부 틀어짐)
    1) 카테고리별 부품 키워드(CATEGORY_RULES block)가 들어간 상품 제외
    2) 카테고리 최소 가격(min_price) 미만 제외
    3) 다나와 가격 이력이 있으면 최근 가격의 0.5~1.8배 범위만 남김
    거르고 나서 하나도 안 남으면 원래 목록을 그대로 쓴다 (빈 결과보다는 낫다)."""
    rule = CATEGORY_RULES.get(category or "", {})
    block = rule.get("block", [])
    min_price = rule.get("min_price", 0)
    out = [
        it for it in items
        if not any(k in it.get("title", "") for k in block) and it["price"] >= min_price
    ]
    if ref_price:
        near = [it for it in out if ref_price * 0.5 <= it["price"] <= ref_price * 1.8]
        if near:
            out = near
    return out or items

_RENTAL_KW = [
    "렌탈", "리스", "렌트", "대여", "월정액", "구독",
    "업소용", "영업용", "주방용", "매장용",
]


async def fetch_product_price_items(query: str) -> list[dict]:
    """모델명(또는 제품명)으로 쇼핑 가격을 가져온다 (렌탈 · 업소용 제외). 매일 가격 알림 확인도 이걸 쓴다."""
    try:
        from app.routers.naver import search_products
        result = await search_products(query=query, page=1, display=40, sort="sim")
        raw = result.get("items", [])
    except Exception as e:
        logger.warning("[price] 제품 가격 조회 실패: %s", e)
        raw = []
    return [
        {
            "mall":  it.get("mallName", ""),
            "brand": it.get("brand", ""),
            "title": it.get("title", ""),
            "price": it["price"],
            "link":  it.get("link", ""),
            "image": it.get("image", ""),
        }
        for it in raw
        if it.get("price", 0) > 0
        and not any(k in it.get("mallName", "") for k in _RENTAL_KW)
        and not any(k in it.get("title", "") for k in _RENTAL_KW)
    ]


async def build_price_block(q: str, model: str | None, product_key: str, detected_category: str | None,
                            product_items: list[dict], danawa_result: dict | None, today: date):
    """지금 최저가와 과거 최저가 평균을 계산하고 오늘 가격을 이력에 저장한다.
    돌려주는 값: (price_block 또는 None, 정리된 product_items, 대표 이미지, 브랜드)"""
    from app.database import fetchall, execute as db_exec
    _danawa_hist = (danawa_result or {}).get("history") or []
    # 기준가: 다나와 상품 페이지의 대표 최저가 → 없으면 주간 최저가 이력의 마지막 값
    danawa_lowest = (danawa_result or {}).get("lowest_price")
    danawa_ref_price = danawa_lowest or (max(_danawa_hist, key=lambda h: h["period"])["price"] if _danawa_hist else None)
    product_items = _clean_product_items(product_items, detected_category, danawa_ref_price)
    price_block = None
    product_image = None
    product_brand = None
    if product_items:
        prices = sorted(it["price"] for it in product_items)
        med = prices[len(prices) // 2]
        # 예전엔 중앙값의 0.2~5배까지 받아서 부품 · 다른 모델(70만원)이나 묶음 상품(286만원)이 섞였다
        # → 다나와 최근 가격이 있으면 그 기준 0.6~1.6배 · 없으면 중앙값 기준 0.5~2배만 쓴다
        ref = danawa_ref_price or med
        # 0.5배는 휘센 냉난방기의 69.8만원(다나와 137만원의 0.51배)이 통과해 '평균 대비 -50%'가 됐다 → 0.6배
        lo_k, hi_k = (0.6, 1.6) if danawa_ref_price else (0.5, 2.0)
        # 다나와 대표 최저가는 이 모델의 모든 쇼핑몰 중 최저가다 → 그보다 10% 넘게 싼 상품은 다른 상품이거나 조건부 특가
        # (LG T876MEE1H1: 대표가 약 183만 · 이력 210만대인데 116만원 상품이 현재가로 잡혀 '평균 대비 -44% 저렴'이 됐다)
        if danawa_lowest:
            lo_k = 0.9
        filt = [it for it in product_items if ref * lo_k <= it["price"] <= ref * hi_k]
        if not filt and danawa_lowest:
            # 쇼핑 결과에 대표가 근처 상품이 없으면 다나와 대표 최저가 자체를 현재가로 쓴다
            _pc = (danawa_result or {}).get("pcode")
            filt = [{"mall": "다나와 최저가", "brand": (danawa_result or {}).get("maker") or "", "title": q,
                     "price": danawa_lowest, "image": "",
                     "link": f"https://prod.danawa.com/info/?pcode={_pc}" if _pc else ""}]
        if filt:
            fp = sorted(it["price"] for it in filt)
            # 평균가는 튀는 값에 끌려가지 않게 중앙값으로 저장한다
            min_p, max_p, avg_p = fp[0], fp[-1], fp[len(fp) // 2]
            mall_map: dict[str, int] = {}
            for it in filt:
                m = it["mall"]
                if m and (m not in mall_map or it["price"] < mall_map[m]):
                    mall_map[m] = it["price"]
            malls = sorted([{"mall": m, "price": p} for m, p in mall_map.items()], key=lambda x: x["price"])[:8]
            with_image = next((it for it in filt if it.get("image")), None)
            product_image = with_image["image"] if with_image else None
            # 가격 범위로 걸러진 상품에 브랜드가 비어 있는 경우가 많다 (다나와 연동 상품)
            # → 같은 모델의 다른 상품 · 상품명 순으로 채운다
            product_brand = (next((it["brand"] for it in filt if it.get("brand")), None)
                             or (danawa_result or {}).get("maker")
                             or next((it["brand"] for it in product_items if it.get("brand")), None)
                             or brand_from_title(q))

            mall_json = json.dumps(malls, ensure_ascii=False)
            try:
                from app.utils.price_guard import is_plausible_price
                if not await is_plausible_price(product_key, q, min_p, str(today)):
                    raise ValueError("최근 가격과 너무 달라 저장하지 않음")
                await db_exec(
                    """
                    INSERT INTO product_price_history
                        (product_key, product_name, model_number, min_price, max_price, avg_price, snapshot_date, snapshot_hour, mall_data)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s)
                    ON CONFLICT (product_key, snapshot_date, snapshot_hour) DO UPDATE SET
                        min_price = EXCLUDED.min_price,
                        max_price = EXCLUDED.max_price,
                        avg_price = EXCLUDED.avg_price,
                        mall_data = EXCLUDED.mall_data
                    """,
                    (product_key, q[:500], model, min_p, max_p, avg_p, today, mall_json),
                )
            except Exception as e:
                logger.warning("[price] 가격 DB 저장 실패 [%s]: %s", q[:50], e)

            history_rows = await fetchall(
                "SELECT snapshot_date, min_price, avg_price FROM product_price_history "
                "WHERE product_key = %s ORDER BY snapshot_date ASC LIMIT 60",
                (product_key,),
            )
            # 다나와 실제 과거 가격 이력(최대 24개월) + 우리 DB에 쌓인 최근 스냅샷을 합쳐 진짜 이력 그래프를 만든다
            merged_history: dict[str, dict] = {}
            for h in (danawa_result or {}).get("history", []):
                merged_history[h["period"]] = {"date": h["period"], "min_price": h["price"], "avg_price": h["price"]}
            for r in history_rows:
                d = str(r["snapshot_date"])
                merged_history[d] = {"date": d, "min_price": r["min_price"], "avg_price": r["avg_price"]}
            price_history = [merged_history[k] for k in sorted(merged_history.keys())]
            # 예전에 저장된 튀는 값(묶음 상품 평균 · 다른 모델 최저가)은 그래프와 계산에서 뺀다
            if len(price_history) >= 4:
                _mins = sorted(r["min_price"] for r in price_history)
                _mh = _mins[len(_mins) // 2]
                _kept = [r for r in price_history if _mh * 0.6 <= r["min_price"] <= _mh * 1.6]
                if len(_kept) >= 2:
                    price_history = _kept

            # 다나와 주간 최저가 이력에서 조건부 특가처럼 튀는 점을 뺀다 (대표 최저가의 0.7~1.5배만)
            history_mismatch = False
            own_history = price_history
            if danawa_lowest:
                _lo, _hi = danawa_lowest * 0.7, danawa_lowest * 1.5
                _band = [r for r in price_history if _lo <= r["min_price"] <= _hi]
                if len(_band) >= 2:
                    price_history = own_history = _band
                else:
                    # 다나와 주간 최저가 기록 전체가 대표가와 기준이 다르다 (예: J3EW 대표가 109만 · 주간 기록 62~78만)
                    # → 섞으면 '109만 ÷ 65만 = +68%' 같은 엉터리 비교가 된다
                    # → 주간 기록은 참고로 돌려주고 평균은 같은 기준으로 모은 우리 기록끼리만 낸다
                    history_mismatch = True
                    price_history = sorted(
                        ({"date": h["period"], "min_price": h["price"], "avg_price": h["price"]} for h in _danawa_hist),
                        key=lambda r: r["date"],
                    )
                    own_history = [
                        {"date": str(r["snapshot_date"]), "min_price": r["min_price"], "avg_price": r["avg_price"]}
                        for r in history_rows if _lo <= r["min_price"] <= _hi
                    ]
            # 과거 '최저가'들의 평균과 비교한다. 비교할 과거 가격이 없으면 비워 둔다 (0%로 채우지 않는다)
            prior = [r["min_price"] for r in own_history if r["date"] != str(today)]
            hist_avg = int(sum(prior) / len(prior)) if prior else None
            vs_pct = round((min_p - hist_avg) / hist_avg * 100, 1) if hist_avg else None

            price_block = {
                "min_price": min_p, "max_price": max_p, "avg_price": avg_p,
                "hist_avg_price": hist_avg, "vs_hist_pct": vs_pct,
                "price_history": price_history, "history_mismatch": history_mismatch,
            }

    return price_block, product_items, product_image, product_brand
