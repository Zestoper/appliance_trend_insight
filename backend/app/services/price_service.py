import asyncio
import json as _json
import logging
import re
from datetime import date, datetime, timedelta

import httpx

logger = logging.getLogger(__name__)

_DANAWA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
    "X-Requested-With": "XMLHttpRequest",
}


async def _danawa_search_pcode(query: str) -> str | None:
    # 2026-10 다나와 개편: dsearch.php는 새 주소(/?query=)로 307 리디렉트된다
    url = "https://search.danawa.com/"
    params = {"query": query, "tab": "goods"}
    from app.services.danawa_search import _FETCH_SEM, _extract_products_json, danawa_blocked
    if danawa_blocked("search"):   # 다나와 검색이 막혀 있으면 두드리지 않는다 (차단 스위치 · danawa_search 참고)
        return None
    try:
        # 다나와 검색 페이지(2~3MB)는 동시에 2개까지만 받아 파싱한다 (메모리 초과 방지 — danawa_search 참고)
        async with _FETCH_SEM:
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                resp = await client.get(url, params=params, headers=_DANAWA_HEADERS)
            html = resp.text
            del resp
            products = await asyncio.to_thread(_extract_products_json, html)
            for p in products:
                if isinstance(p, dict) and p.get("productSeq"):
                    return str(p["productSeq"])
            pcodes = re.findall(r'pcode=(\d+)', html)
            return pcodes[0] if pcodes else None
    except Exception:
        return None


def parse_danawa_meta(html: str) -> dict:
    """다나와 제품 페이지 HTML에서 출시가 · 등록월(출시일 근사치) · 제조사를 읽는다.
    2026-11 다나와 개편 뒤 페이지가 React로 바뀌어 '등록월<!-- -->: <!-- -->2024.10.'처럼
    값 사이에 빈 주석이 끼고 페이지 안 JSON에도 같은 값이 들어 있다 → 주석을 지우고 두 형태를 다 본다."""
    meta = {"launch_price": None, "release_date": None, "maker": None, "lowest_price": None}
    html = re.sub(r'<!--.*?-->', '', html or '', flags=re.S)
    for pattern in [
        r'출시가[^\d<(]{0,20}([\d,]+)원',
        r'권장소비자가[^\d<(]{0,20}([\d,]+)원',
        r'"msrp"\s*:\s*(\d+)',
        r'"originalPrice"\s*:\s*(\d+)',
    ]:
        m = re.search(pattern, html)
        if m:
            price = int(m.group(1).replace(',', ''))
            if price > 10000:
                meta["launch_price"] = price
                break
    # 등록월 — 다나와가 신제품을 카탈로그에 등록한 시점으로 대다수 가전의 실제 출시 시점과 가깝다
    for pattern in [
        r'등록월[^\d<]{0,10}(\d{4})\.(\d{1,2})',
        r'등록년월[^\d]{0,20}(\d{4})년\s*(\d{1,2})월',
        r'\\?"dateLabel\\?"\s*:\s*\\?"등록월\\?"\s*,\s*\\?"displayDate\\?"\s*:\s*\\?"(\d{4})\.(\d{1,2})',
    ]:
        m = re.search(pattern, html)
        if m:
            meta["release_date"] = f"{m.group(1)}-{int(m.group(2)):02d}"
            break
    for pattern in [r'\\?"makerName\\?"\s*:\s*\\?"([^"\\]{1,30})', r'제조사:\s*(?:<[^>]+>\s*)*([가-힣A-Za-z]{2,20})']:
        m = re.search(pattern, html)
        if m:
            meta["maker"] = m.group(1).strip()
            break
    # 다나와가 상품 페이지 맨 위에 보여주는 대표 최저가. 주간 최저가 이력에는 지역 한정 · 카드 할인 같은
    # 조건부 특가가 잡혔다 빠졌다 해서 (예: 114만원 모델이 65만 · 76만 · 120만을 오감) 기준가로는 이게 낫다
    m = re.search(r'\\?"lowestPrice\\?"\s*:\s*\\?"?([\d,]+)', html)
    if m:
        lp = int(m.group(1).replace(',', ''))
        if lp > 10000:
            meta["lowest_price"] = lp
    return meta


async def _danawa_fetch_product_meta(pcode: str) -> dict:
    """Danawa 제품 페이지에서 출시가(권장소비자가) · 등록월 · 제조사를 스크래핑."""
    url = f"https://prod.danawa.com/info/?pcode={pcode}"
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(url, headers={
                "User-Agent": _DANAWA_HEADERS["User-Agent"],
                "Accept-Language": _DANAWA_HEADERS["Accept-Language"],
            })
        return parse_danawa_meta(resp.text)
    except Exception:
        return {"launch_price": None, "release_date": None, "maker": None, "lowest_price": None}


async def get_danawa_price_history(query: str, product_name: str, only_real_launch: bool = False) -> dict:
    """
    반환: {"history": [...], "launch_price": int|None}
    launch_price: 출시가 (다나와 제품 페이지 scrape → 없으면 24개월 최고가로 근사)
    product_name을 우선 검색 (더 구체적), 실패 시 query로 대체
    """
    # 검색 쿼리 후보 생성
    _model_m  = re.search(r'[A-Z]{1,5}[\-]?[A-Z0-9]{3,12}', product_name)
    _model_kw = _model_m.group(0) if _model_m else None
    _cap_m    = re.search(r'\d{2,4}[Ll]', product_name)
    _cap_kw   = _cap_m.group(0) if _cap_m else None
    # 제품명에서 의미 있는 한국어 키워드 추출
    _kw_tokens = re.findall(r'[가-힣]{2,6}(?:형|터|이트|패|색|용)?', product_name)
    _skip_kw   = {'삼성전자', 'LG전자', '이하', '이상', '리터', '이내', '이상'}
    _feat_kws  = [w for w in _kw_tokens if w not in _skip_kw and len(w) >= 2]

    # query에서 첫 단어(브랜드) 제외한 나머지 — "삼성 비스포크 냉장고" → "비스포크 냉장고"
    _query_body = " ".join(query.split()[1:]) if len(query.split()) > 1 else query

    # 정확한 모델명이 있으면 그 모델명으로 찾은 상품만 쓴다.
    # 예전에는 후보 검색어마다 찾은 상품 중 '이력 점이 가장 많은 상품'을 골라서, 30자로 잘린 상품명
    # ("…김치플러스 RQ33DG71J")이 다른 상품을 잡아 114만원짜리 모델에 65만원 이력이 붙었다
    _query_is_model = bool(re.fullmatch(r'[A-Z]{1,5}[A-Z0-9\-]{4,16}', query.strip())) and any(c.isdigit() for c in query)
    exact_model = query.strip() if _query_is_model else _model_kw
    if exact_model and not any(c.isdigit() for c in exact_model):   # 'BESPOKE' 같은 영문 단어는 모델명이 아니다
        exact_model = None

    candidate_queries = list(dict.fromkeys(filter(None, [
        exact_model,
        product_name[:30],
        product_name,
        query,
        _model_kw,
        # 핵심: "비스포크 냉장고 852L AI인버터" 패턴
        f"{_query_body} {_cap_kw} {_feat_kws[-1]}" if _cap_kw and _feat_kws else None,
        f"{_query_body} {_cap_kw}"                  if _cap_kw else None,
        f"{query} {_cap_kw}"                        if _cap_kw else None,
        f"{query.split()[0]} {_cap_kw}"             if _cap_kw else None,
    ])))

    # 모든 후보를 시도해 데이터가 가장 많은 pcode 선택
    price_url   = "https://prod.danawa.com/info/ajax/getProductPriceList.ajax.php"
    best_pcode  = None
    best_count  = 0
    data        = {}

    async with httpx.AsyncClient(timeout=10.0) as client:
        seen_pcodes: set[str] = set()
        for _q in candidate_queries:
            if exact_model and best_pcode:   # 모델명으로 찾은 상품에 이력이 있으면 다른 후보는 보지 않는다
                break
            pcode = await _danawa_search_pcode(_q)
            if not pcode or pcode in seen_pcodes:
                continue
            seen_pcodes.add(pcode)
            try:
                headers = {**_DANAWA_HEADERS, "Referer": f"https://prod.danawa.com/info/?pcode={pcode}"}
                resp = await client.get(price_url, params={"productCode": pcode}, headers=headers)
                _d = resp.json()
                _cnt = max((len(_d.get(k, {}).get("result", [])) for k in ["1","3","6","12","24"]), default=0)
                if _cnt > best_count:
                    best_count = _cnt
                    best_pcode = pcode
                    data = _d
                if best_count >= 20:   # 충분한 데이터면 더 이상 탐색 안 함
                    break
            except Exception:
                continue

    if not best_pcode:
        return {"history": [], "launch_price": None, "release_date": None}
    pcode = best_pcode

    # 가장 긴 이력 기간 선택: 날짜가 파싱 가능한 항목 수 기준 (24개월 데이터는 날짜 없는 경우 있음)
    def _count_dated(period_items):
        count = 0
        for it in period_items:
            d = it.get("Fulldate") or it.get("date", "")
            if it.get("minPrice", 0) and (
                re.match(r'^\d{2}-\d{2}-\d{2}$', d) or re.match(r'^\d{4}-\d{2}-\d{2}$', d)
            ):
                count += 1
        return count

    items = []
    best_dated = 0
    for period_key in ["24", "12", "6", "3", "1"]:
        period_items = data.get(period_key, {}).get("result", [])
        dated = _count_dated(period_items)
        if dated > best_dated:
            best_dated = dated
            items = period_items

    def _parse_item(item):
        raw_date = item.get("Fulldate") or item.get("date", "")
        price = item.get("minPrice", 0)
        if not price:
            return None
        if re.match(r'^\d{2}-\d{2}-\d{2}$', raw_date):
            raw_date = "20" + raw_date
        elif not re.match(r'^\d{4}-\d{2}-\d{2}$', raw_date):
            return None
        return {"period": raw_date, "price": price}

    history = [r for item in items if (r := _parse_item(item))]

    # 출시가: 1) 다나와 제품 페이지 스크래핑  2) 24·12·6개월 최고가로 대체
    # 출시일: 다나와 등록월 (없으면 None — 지어내지 않음)
    meta = await _danawa_fetch_product_meta(pcode)
    # 24 · 12 · 6개월 최고가 — 출시가가 없을 때 '출시가'라고 속이지 않고 '24개월 최고가'로 따로 보여준다
    max_price_24m = None
    for period_key in ["24", "12", "6"]:
        period_items = data.get(period_key, {}).get("result", [])
        prices = [it.get("minPrice", 0) for it in period_items if it.get("minPrice", 0) > 0]
        if prices:
            max_price_24m = max(prices)
            break
    launch_price = meta["launch_price"]
    if not launch_price and not only_real_launch:
        launch_price = max_price_24m   # 다른 화면(구매 타이밍)은 예전처럼 최고가를 출시가 대신 쓴다

    return {"history": history, "launch_price": launch_price, "release_date": meta["release_date"],
            "maker": meta.get("maker"), "lowest_price": meta.get("lowest_price"), "pcode": pcode,
            "max_price_24m": max_price_24m}


async def _init_tables():
    pass  # Supabase: 테이블은 SQL Editor에서 사전 생성됨


async def upsert_price(product_key: str, product_name: str, price: int, today_str: str, hour: int = 0):
    from app.database import execute
    from app.utils.price_guard import is_plausible_price
    # 소모품 가격이나 다른 제품 가격이 이 제품의 이력으로 쌓이지 않게 (한 번 쌓이면 평균 · 역대 최저가 다 틀어진다)
    if not await is_plausible_price(product_key, product_name, price, today_str):
        return
    await execute(
        """
        INSERT INTO product_price_history
            (product_key, product_name, min_price, max_price, avg_price, snapshot_date, snapshot_hour)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (product_key, snapshot_date, snapshot_hour) DO UPDATE SET
            min_price = EXCLUDED.min_price,
            max_price = EXCLUDED.max_price,
            avg_price = EXCLUDED.avg_price
        """,
        (product_key, product_name, price, price, price, today_str, hour),
    )


async def _collect_daily_prices():
    from app.database import fetchall
    from app.routers.naver import search_products, get_datalab
    from app.config import CATEGORY_RULES

    now = datetime.utcnow()
    today_str = now.strftime("%Y-%m-%d")
    slot = (now.hour // 6) * 6
    seven_days_ago = (now.date() - timedelta(days=7)).strftime("%Y-%m-%d")
    print(f"[snapshot] {today_str} {slot:02d}h 가격 수집 시작")

    _RENTAL_KW_SNAP = ["렌탈", "월렌탈", "렌탈료", "구독", "리스", "할부월"]

    # B2B 모니터용 카테고리 스냅샷 → price_history 테이블 저장
    _B2B_CATS = [
        "에어컨", "냉장고", "세탁기", "건조기", "TV",
        "공기청정기", "로봇청소기", "식기세척기", "전기밥솥", "전자레인지",
    ]

    async def _upsert_price_history(category: str, avg_p: int, min_p: int, max_p: int, median_p: int, brand_json: str, n: int):
        from app.database import execute as db_exec
        await db_exec(
            """
            INSERT INTO price_history
                (category, snapshot_date, avg_price, min_price, max_price, median_price, total_products, brand_data)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (category, snapshot_date) DO UPDATE SET
                avg_price      = EXCLUDED.avg_price,
                min_price      = EXCLUDED.min_price,
                max_price      = EXCLUDED.max_price,
                median_price   = EXCLUDED.median_price,
                total_products = EXCLUDED.total_products,
                brand_data     = EXCLUDED.brand_data
            """,
            (category, today_str, avg_p, min_p, max_p, median_p, n, brand_json),
        )

    done_today: set[str] = set()   # 카테고리 단계에서 이미 오늘 가격을 저장한 제품 (아래 제품 단계에서 다시 검색하지 않음)
    completed = True

    for cat in CATEGORY_RULES:
        try:
            products_data = await search_products(
                query=cat, page=1, display=100, sort="sim", category=cat
            )
            items = products_data.get("items", [])
            cat_min = CATEGORY_RULES[cat].get("min_price", 0)
            valid_items = [
                it for it in items
                if it["price"] > 0
                and it["price"] >= cat_min
                and not any(kw in it["title"] for kw in _RENTAL_KW_SNAP)
            ]
            prices = [it["price"] for it in valid_items]
            if len(prices) < 3:
                continue
            prices_s = sorted(prices)
            med = prices_s[len(prices_s) // 2]
            # 중앙값 50% 미만·300% 초과는 부품·이상값 제거
            valid_items = [it for it in valid_items if med * 0.5 <= it["price"] <= med * 3.0]
            prices = [it["price"] for it in valid_items]
            if not prices:
                continue

            avg_p    = int(sum(prices) / len(prices))
            prices_s = sorted(prices)
            min_p    = prices_s[0]
            max_p    = prices_s[-1]
            median_p = prices_s[len(prices_s) // 2]

            await upsert_price(cat.strip().lower(), cat, min_p, today_str, slot)
            print(f"[snapshot]   {cat}: avg={avg_p:,}원 min={min_p:,}원 n={len(prices)}")

            # B2B 카테고리면 price_history 에도 저장 (브랜드 + 가격 티어 포함)
            if cat in _B2B_CATS:
                brand_map: dict[str, list[int]] = {}
                for it in valid_items:
                    b = (it.get("maker") or it.get("brand") or "").strip()
                    if b:
                        brand_map.setdefault(b, []).append(it["price"])
                brand_list = sorted(
                    [{"brand": b, "avg": int(sum(ps) / len(ps)), "count": len(ps)}
                     for b, ps in brand_map.items() if len(ps) >= 2],
                    key=lambda x: -x["count"]
                )[:8]
                await _upsert_price_history(cat, avg_p, min_p, max_p, median_p, _json.dumps(brand_list, ensure_ascii=False), len(prices))

            # 개별 제품 가격: 관련도 상위 12개 + 출시년월이 가장 최근인 3개 (메인 '사기 좋은 가전'이 품목마다 채워지도록 5 → 12) (사용자가 안 봐도 최신 제품 이력이 쌓이도록)
            # 최신순으로 보되 브랜드가 겹치지 않게 먼저 고르고 (LG 3개처럼 한 브랜드로 쏠리지 않도록) 모자라면 채운다
            by_new = sorted([it for it in valid_items if it.get("release")],
                            key=lambda it: it["release"], reverse=True)
            newest, brands = [], set()
            for it in by_new:
                b = (it.get("brand") or it["title"].split()[0]).strip()
                if b not in brands:
                    newest.append(it)
                    brands.add(b)
                if len(newest) == 3:
                    break
            for it in by_new:
                if len(newest) == 3:
                    break
                if it not in newest:
                    newest.append(it)
            # 에누리 상품은 모델명이 같은 다나와 제품 기록에 이어서 쌓는다 (services/product_keys.py)
            from app.services.product_keys import history_key
            picks = {}
            for it in valid_items[:12] + newest:
                if it.get("id") and it["price"] > 0:
                    picks[await history_key(it)] = it
            from app.services.product_meta import save_meta
            for pid, it in picks.items():
                try:
                    await upsert_price(pid, it["title"], it["price"], today_str, slot)
                    done_today.add(pid)
                except Exception:
                    pass
                # 메인 "지금 사기 좋은 가전"에 사진 · 브랜드 · 품목을 붙이려고 같이 저장한다
                await save_meta(pid, it.get("image"), it.get("brand") or it.get("maker"), cat)
            if newest:
                from app.services.tracking import touch_product
                for it in newest:
                    try:
                        await touch_product(await history_key(it), it["title"])
                    except Exception:
                        pass
                print(f"[snapshot]   {cat} 최신 제품: " + ", ".join(f"{it['title'][:18]}({it['release']})" for it in newest))
        except Exception as e:
            print(f"[snapshot]   {cat} 실패: {e}")
        from app.utils.memory import trim
        # 카테고리마다 다나와 페이지를 파싱하므로 쌓인 메모리를 바로 돌려준다
        if trim() > MEMORY_LIMIT_MB:
            print(f"[snapshot]   메모리 {trim()}MB — 서버 보호를 위해 카테고리 수집 중단 (다음에 서버가 깨어나면 다시 수집)")
            completed = False
            break
        await asyncio.sleep(1.2)

    # 사용자가 최근 7일 안에 구매 타이밍 화면에서 본 제품만 (최대 100개) — services/tracking.py 참고
    try:
        from app.services.tracking import recent_products
        tracked = await recent_products()
    except Exception as e:
        print(f"[snapshot]   추적 목록 조회 실패 → 제품 수집 생략: {e}")
        tracked = []
    from app.utils.memory import rss_mb, trim
    tracked = [r for r in tracked if r["product_key"] not in done_today]
    for n, row in enumerate(tracked, 1):
        if trim() > MEMORY_LIMIT_MB:
            print(f"[snapshot]   메모리 {rss_mb()}MB — 서버 보호를 위해 제품 수집 중단 ({n - 1}/{len(tracked)}) · 다음에 서버가 깨어나면 다시 수집")
            completed = False
            break
        pid = row["product_key"]
        pname = row["product_name"] or ""
        try:
            res = await search_products(query=pname, page=1, display=20, sort="sim")
            items = res.get("items", [])
            match = next((it for it in items if str(it["id"]) == pid), None)
            if not match:
                # 다나와가 막혀 에누리 결과가 오면 번호가 달라 못 찾는다 → 모델명이 같은 상품으로 (기록은 원래 번호로 이어서)
                from app.services.product_keys import model_of, same_model
                model = model_of(pname)
                match = next((it for it in items if same_model(it["title"], model)), None)
            if match and match["price"] > 0:
                await upsert_price(pid, pname, match["price"], today_str, slot)
                from app.services.product_meta import save_meta
                await save_meta(pid, match.get("image"), match.get("brand") or match.get("maker"))
                print(f"[snapshot]   제품 {pid} ({pname[:20]}): {match['price']:,}원")
        except Exception as e:
            print(f"[snapshot]   제품 {pid} 실패: {e}")
        # 제품마다 다나와 검색 페이지(2~3MB)를 파싱하는데 쓰고 난 메모리를 돌려주지 않아
        # 제품 하나에 4~5MB씩 쌓이다 512MB를 넘었다 (Render 로그 [mem]으로 확인) → 제품마다 반납
        trim()
        if n % 10 == 0:
            print(f"[snapshot]   {n}/{len(tracked)}개 처리 · 메모리 {rss_mb()}MB")
        await asyncio.sleep(1.2)

    from app.config import _DL_CACHE
    DL_CATS = ["냉장고", "세탁기", "건조기", "에어컨", "공기청정기",
               "로봇청소기", "식기세척기", "에어프라이어", "TV", "세탁건조기"]
    start_str = (now.date() - timedelta(days=30)).strftime("%Y-%m-%d")
    for cat in DL_CATS:
        cache_key = f"{cat}_{start_str}"
        try:
            result = await get_datalab(cat)
            if result.get("data"):
                _DL_CACHE[cache_key] = {"data": result["data"], "ts": datetime.utcnow()}
                print(f"[snapshot]   DataLab {cat}: {len(result['data'])}개")
            await asyncio.sleep(0.5)
        except Exception as e:
            print(f"[snapshot]   DataLab {cat} 실패: {e}")

    # 품목별 예측 모델 선택 (백테스트) — 숫자 몇백 개라 메모리 부담 없음
    try:
        from app.routers.b2b_search_analysis import refresh_model_choice
        picked = await refresh_model_choice()
        print("[snapshot]   예측 모델 선택: " + ", ".join(f"{c}={v['label']}" for c, v in picked.items()))
    except Exception as e:
        print(f"[snapshot]   예측 모델 선택 실패: {e}")

    print(f"[snapshot] {today_str} {slot:02d}h 완료")

    # ── 매입 적기 알림 이메일 발송 ───────────────────────────────────────────
    await _send_buy_signal_emails(today_str)
    return completed


async def _send_buy_signal_emails(today_str: str):
    """price_history에서 7일 대비 -5% 이하 카테고리 탐지 → B2B 유저 전체 발송 (하루 1회)."""
    try:
        from app.database import fetchall
        from app.services.email_service import send_buy_signal_alert
        import json as _j

        # 카테고리별 오늘 + 7일 전 비교
        _B2B_CATS = ["에어컨", "냉장고", "세탁기", "건조기", "TV",
                     "공기청정기", "로봇청소기", "식기세척기", "전기밥솥", "전자레인지"]
        buy_cats: list[dict] = []
        for cat in _B2B_CATS:
            rows = await fetchall(
                "SELECT avg_price FROM price_history WHERE category = %s "
                "ORDER BY snapshot_date DESC LIMIT 8",
                (cat,),
            )
            if len(rows) < 5:
                continue
            latest_avg = rows[0]["avg_price"]
            week_avg   = rows[min(6, len(rows) - 1)]["avg_price"]
            if week_avg <= 0:
                continue
            chg = round((latest_avg - week_avg) / week_avg * 100, 1)
            if chg <= -5:
                buy_cats.append({"category": cat, "avg_price": latest_avg, "week_change_pct": chg})

        if not buy_cats:
            print("[email] 매입 적기 카테고리 없음 → 알림 생략")
            return

        # B2B 활성 유저 조회
        users = await fetchall(
            """SELECT u.email, p.company_name
               FROM users u
               LEFT JOIN user_b2b_profiles p ON p.user_id = u.user_id
               WHERE u.user_type = 'b2b' AND u.status = 'active'""",
        )
        if not users:
            return

        print(f"[email] 매입 적기 카테고리 {[c['category'] for c in buy_cats]} → {len(users)}명 발송")
        import asyncio as _asyncio
        for u in users:
            await _asyncio.to_thread(
                send_buy_signal_alert,
                u["email"],
                u.get("company_name") or "",
                buy_cats,
            )
    except Exception as e:
        print(f"[email] 매입 알림 처리 실패: {e}")


# 백그라운드 수집이 이 이상 메모리를 쓰고 있으면 멈춘다 (Render 무료 512MB — 사용자 요청 몫을 남겨둔다)
MEMORY_LIMIT_MB = 300


async def run_once_per_day(key: str, job, hours: int = 20) -> None:
    """Render 무료 서버는 15분 동안 요청이 없으면 잠들고 요청이 오면 새로 뜬다.
    예전에는 뜰 때마다 하루치 수집을 처음부터 다시 돌려서 사용자 요청과 겹치면
    메모리 512MB를 넘겨 서버가 죽었다(Render 'Ran out of memory') → 실행 기록을 DB에 남겨 하루 1번만 돈다.

    기준은 '마지막 실행 후 20시간'이 아니라 '한국 날짜'다.
    20시간 기준이면 전날 낮에 한 번 돌았을 때 다음 날 새벽 수집(GitHub Actions · 실행 시각이 몇 시간씩 밀리기도 함)이
    20시간 안이라 건너뛰고 그날은 아무도 접속하지 않아 하루 수집이 통째로 빠졌다."""
    from datetime import timedelta, timezone
    from app.services.naver_cache import get_db_cache_stale, set_db_cache
    kst = timezone(timedelta(hours=9))
    today_kst = datetime.now(kst).date().isoformat()
    marker = f"job:{key}:last_run"
    try:
        last = await get_db_cache_stale(marker) or {}
        last_day = last.get("kst_date")
        if last_day is None and last.get("at"):   # 예전 형식(UTC 시각)도 읽는다
            last_day = datetime.fromisoformat(last["at"]).replace(tzinfo=timezone.utc).astimezone(kst).date().isoformat()
        if last_day == today_kst:
            print(f"[{key}] 오늘({today_kst}) 이미 실행됨 → 건너뜀")
            return
    except Exception as e:
        print(f"[{key}] 실행 기록 확인 실패 (그냥 실행): {e}")
    try:
        completed = await job()
    finally:
        from app.utils.memory import trim
        trim()
    if completed is False:   # 메모리 보호로 중간에 멈췄으면 완료 기록을 남기지 않아 다음에 다시 돈다
        return
    try:
        await set_db_cache(marker, {"at": datetime.utcnow().isoformat(), "kst_date": today_kst}, ttl_hours=72)
    except Exception as e:
        print(f"[{key}] 실행 기록 저장 실패: {e}")


async def price_snapshot_loop():
    await asyncio.sleep(5)
    while True:
        await run_once_per_day("snapshot", _collect_daily_prices)
        # 알림 걸린 제품 가격 확인 · 푸시 (수집과 겹치면 메모리가 모자라서 수집이 끝난 뒤에 돈다)
        from app.services.price_alerts import check_price_alerts
        await run_once_per_day("price_alerts", check_price_alerts)
        await asyncio.sleep(6 * 3600)  # 서버가 계속 깨어 있으면 6시간마다 확인 (실제 수집은 하루 1회)


async def backfill_category_price_history(category: str, today: date) -> None:
    """
    Danawa 가격 이력으로 price_history 테이블을 어제까지 백필한다.
    오늘 데이터는 이미 저장돼 있으므로 today 미만(yesterday and before)만 삽입.
    카테고리 TOP5 제품을 Danawa에서 조회해 날짜별 평균/최소/최대를 집계한다.
    """
    from app.database import execute as db_exec, fetchall
    from app.routers.naver import search_products
    from app.utils.helpers import strip_html

    today_str = str(today)

    # 이미 14일 이상 데이터가 있으면 백필 불필요
    existing = await fetchall(
        "SELECT COUNT(*) AS cnt FROM price_history WHERE category = %s",
        (category,),
    )
    if existing and existing[0]["cnt"] >= 14:
        return

    logger.info("[backfill] %s 시작", category)

    # TOP5 제품 목록
    try:
        raw = await search_products(query=category, page=1, display=10, sort="sim", category=category)
        from app.utils.price_guard import sanitize_items
        items = sanitize_items(raw.get("items", []))[:5]
    except Exception as e:
        logger.warning("[backfill] 제품 조회 실패 [%s]: %s", category, e)
        return

    if not items:
        return

    # 날짜 → 가격 목록
    date_prices: dict[str, list[int]] = {}

    for item in items:
        product_name = strip_html(item.get("title", ""))
        try:
            result = await get_danawa_price_history(category, product_name)
            for entry in result.get("history", []):
                d, p = entry["period"], entry["price"]
                # 오늘 미만 + 유효 가격만
                if d < today_str and p > 0:
                    date_prices.setdefault(d, []).append(p)
        except Exception as e:
            logger.warning("[backfill] Danawa 조회 실패 [%s]: %s", product_name, e)
        await asyncio.sleep(0.8)

    if not date_prices:
        logger.info("[backfill] %s Danawa 데이터 없음", category)
        return

    # 날짜별 집계 → price_history 삽입
    inserted = 0
    for d, prices in sorted(date_prices.items()):
        if not prices:
            continue
        prices_s = sorted(prices)
        avg = int(sum(prices) / len(prices))
        mn  = prices_s[0]
        mx  = prices_s[-1]
        med = prices_s[len(prices_s) // 2]
        try:
            await db_exec(
                """
                INSERT INTO price_history
                    (category, snapshot_date, avg_price, min_price, max_price,
                     median_price, total_products, brand_data)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (category, snapshot_date) DO UPDATE SET
                    avg_price      = EXCLUDED.avg_price,
                    min_price      = EXCLUDED.min_price,
                    max_price      = EXCLUDED.max_price,
                    median_price   = EXCLUDED.median_price,
                    total_products = EXCLUDED.total_products
                """,
                (category, d, avg, mn, mx, med, len(prices), _json.dumps([])),
            )
            inserted += 1
        except Exception as e:
            logger.warning("[backfill] INSERT 실패 [%s %s]: %s", category, d, e)

    logger.info("[backfill] %s 완료 — %d일치 삽입", category, inserted)


async def price_alert_loop():
    """매일 예측 검증 (가격 알림 확인은 price_snapshot_loop에서 매일 수집 뒤에 돈다 — services/price_alerts.py)"""
    import asyncio
    while True:
        await asyncio.sleep(24 * 3600)
        try:
            await verify_predictions()
        except Exception as e:
            logger.warning("[prediction] 검증 실패: %s", e)


# ── 예측 적중률 트래킹 ──────────────────────────────────────────────────────

# 신호별 "맞다"고 판정하는 기준 (30일 후 가격 변동률)
_CORRECT_RULES = {
    "buy":     lambda pct: pct <= 5,    # 매입 적기: 30일 후 5% 이내 상승 or 하락
    "watch":   lambda pct: pct <= -3,   # 하락 추세: 실제로 3% 이상 하락
    "neutral": lambda pct: abs(pct) < 5, # 보합: 5% 이내 변동
    "caution": lambda pct: pct >= 3,    # 상승 추세: 실제로 3% 이상 상승
    "wait":    lambda pct: pct >= 5,    # 가격 상승: 실제로 5% 이상 상승
    # 한국어 키
    "매입 적기":  lambda pct: pct <= 5,
    "구매 추천":  lambda pct: pct <= 5,
    "하락 추세":  lambda pct: pct <= -3,
    "관망 권장":  lambda pct: pct <= 5,
    "상승 추세":  lambda pct: pct >= 3,
    "가격 상승":  lambda pct: pct >= 5,
    "보합":      lambda pct: abs(pct) < 5,
    "적정가":    lambda pct: abs(pct) < 5,
}


async def save_prediction(category: str, signal_type: str, avg_price: int):
    """대시보드 로드 시 오늘의 예측 신호를 기록 (하루 1회, 중복 무시)"""
    from app.database import execute
    today = date.today().isoformat()
    try:
        await execute(
            """INSERT INTO b2b_prediction_log
               (category, signal_type, price_at_pred, predicted_at)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (category, predicted_at) DO NOTHING""",
            (category, signal_type, avg_price, today),
        )
    except Exception as e:
        logger.debug("[prediction] 저장 스킵 [%s]: %s", category, e)


async def verify_predictions():
    """30일 이상 지난 미검증 예측을 price_history와 비교해 was_correct 업데이트"""
    from app.database import fetchall, execute
    cutoff = (date.today() - timedelta(days=30)).isoformat()
    rows = await fetchall(
        """SELECT id, category, signal_type, price_at_pred, predicted_at
           FROM b2b_prediction_log
           WHERE was_correct IS NULL AND predicted_at <= %s""",
        (cutoff,),
    )
    for r in rows:
        verify_date = (date.fromisoformat(str(r["predicted_at"])) + timedelta(days=30)).isoformat()
        actual = await fetchall(
            """SELECT avg_price FROM price_history
               WHERE category = %s AND snapshot_date >= %s
               ORDER BY snapshot_date ASC LIMIT 1""",
            (r["category"], verify_date),
        )
        if not actual:
            continue
        current_price = int(actual[0]["avg_price"])
        base_price    = int(r["price_at_pred"])
        change_pct    = (current_price - base_price) / base_price * 100

        rule = _CORRECT_RULES.get(r["signal_type"])
        correct = int(rule(change_pct)) if rule else None

        await execute(
            """UPDATE b2b_prediction_log
               SET verified_at=%s, price_at_verify=%s, price_change_pct=%s, was_correct=%s
               WHERE id=%s""",
            (verify_date, current_price, round(change_pct, 2), correct, r["id"]),
        )
        logger.info("[prediction] 검증 완료 [%s %s] 변동 %.1f%% → %s",
                    r["category"], r["signal_type"], change_pct, "정답" if correct else "오답")


async def get_prediction_accuracy(days: int = 90) -> dict:
    """최근 N일 예측 적중률 통계 반환"""
    from app.database import fetchall
    since = (date.today() - timedelta(days=days)).isoformat()
    rows = await fetchall(
        """SELECT signal_type, was_correct, COUNT(*) AS cnt
           FROM b2b_prediction_log
           WHERE predicted_at >= %s AND was_correct IS NOT NULL
           GROUP BY signal_type, was_correct""",
        (since,),
    )
    total, correct = 0, 0
    by_signal: dict = {}
    for r in rows:
        sig = r["signal_type"]
        cnt = int(r["cnt"])
        total += cnt
        if r["was_correct"]:
            correct += cnt
        if sig not in by_signal:
            by_signal[sig] = {"correct": 0, "total": 0}
        by_signal[sig]["total"] += cnt
        if r["was_correct"]:
            by_signal[sig]["correct"] += cnt

    overall = round(correct / total * 100, 1) if total else None
    detail  = [
        {"signal": k, "accuracy": round(v["correct"] / v["total"] * 100, 1), "total": v["total"]}
        for k, v in by_signal.items() if v["total"] > 0
    ]
    return {"days": days, "total_predictions": total, "overall_accuracy": overall, "by_signal": detail}
