import asyncio
from datetime import date, timedelta, datetime

import httpx
from fastapi import APIRouter, HTTPException, Query

from app.config import (
    NAVER_CLIENT_ID, NAVER_CLIENT_SECRET, NAVER_HEADERS,
    NAVER_SHOP_URL, YOUTUBE_API_KEY, CATEGORY_RULES, APPLIANCE_KEYWORDS, _DL_CACHE,
    NAVER_MAINTENANCE_MODE,
)
from app.utils.helpers import strip_html
from app.utils.accessory_filter import is_accessory, looks_like_model, wants_accessory
from app.services.danawa_search import danawa_search_products, get_danawa_live_price, DanawaUnavailable

router = APIRouter()


async def _fetch_transcript(video_id: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        transcript = await asyncio.to_thread(
            YouTubeTranscriptApi.get_transcript,
            video_id,
            languages=["ko", "ko-KR"],
        )
        return " ".join(t["text"] for t in transcript[:80])[:300]
    except Exception:
        return ""


async def _fetch_naver_raw(
    query: str,
    page: int = 1,
    display: int = 15,
    sort: str = "sim",
    category: str | None = None,
) -> dict:
    """실제 네이버 쇼핑 검색(shop.json) 호출 — search_products()와 get_best_price()가 공유."""
    if not NAVER_CLIENT_ID or not NAVER_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Naver API key not configured")

    rules = CATEGORY_RULES.get(category) if category else None
    client_sort = sort in ("asc", "dsc")
    # 가격 오름/내림차순을 Naver API에 그대로 넘기면 무관한 1원짜리 상품이 채워지므로
    # sim으로 받아온 뒤 가격 필터링 후 클라이언트에서 직접 정렬한다.
    fetch_display = 100 if (rules or client_sort) else display
    start = (page - 1) * fetch_display + 1

    naver_sort = "sim" if client_sort else sort
    params = {"query": query, "display": fetch_display, "start": start, "sort": naver_sort}

    async with httpx.AsyncClient(timeout=8.0) as client:
        for attempt in range(3):
            resp = await client.get(NAVER_SHOP_URL, headers=NAVER_HEADERS, params=params)
            if resp.status_code != 429:
                break
            if attempt < 2:
                await asyncio.sleep(1.0 * (attempt + 1))

    if resp.status_code != 200:
        if resp.status_code == 429:
            raise HTTPException(status_code=429, detail="Naver API 요청 한도 초과. 잠시 후 다시 시도해주세요.")
        raise HTTPException(status_code=resp.status_code, detail="Naver API error")

    data = resp.json()

    items = [
        {
            "id":          item.get("productId", ""),
            "title":       strip_html(item["title"]),
            "brand":       item.get("maker") or item.get("brand", ""),
            "price":       int(item["lprice"]) if item.get("lprice") else 0,
            "image":       item.get("image", ""),
            "link":        item.get("link", ""),
            "mallName":    item.get("mallName", ""),
            "reviewCount": int(item.get("reviewCount") or 0),
            "reviewScore": float(item.get("reviewScore") or 0),
            # 네이버 카테고리 (예: 디지털/가전 > 계절가전 > 에어컨) — 다나와와 같은 방식으로 거른다
            "categories":  [c for c in (item.get(f"category{i}") for i in range(1, 5)) if c],
        }
        for item in data.get("items", [])
    ]

    from app.utils.danawa_category import is_appliance_category, is_accessory_category, in_category
    from app.utils.accessory_filter import wants_accessory
    keep_acc = wants_accessory(query)
    items = [
        it for it in items
        if is_appliance_category(it)
        and (keep_acc or not is_accessory_category(it))
        and in_category(it, category)
    ]

    _RENTAL_MALL = ["렌탈", "리스", "렌트", "월정액"]
    items = [it for it in items if not any(kw in it["mallName"] for kw in _RENTAL_MALL)]

    if rules:
        safety = [
            it for it in items
            if not any(kw in it["title"] for kw in rules["block"])
            and (it["price"] == 0 or it["price"] >= rules["min_price"])
        ]
        must_ok = [it for it in safety if any(kw in it["title"] for kw in rules["must"])]
        items = (must_ok if must_ok else safety)
    else:
        # 카테고리 룰 없을 때: 제목에 가전 키워드가 하나도 없으면 제거
        items = [it for it in items if any(kw in it["title"] for kw in APPLIANCE_KEYWORDS)]

    if sort == "asc":
        items.sort(key=lambda x: x["price"] if x["price"] > 0 else 10**9)
    elif sort == "dsc":
        items.sort(key=lambda x: x["price"], reverse=True)

    items = items[:display]

    # Naver total은 카테고리 필터와 무관한 전체 검색결과 수라 실제 노출량과 큰 차이가 날 수 있어
    # 프론트에서 실제로 페이지네이션 가능한 범위(최대 66페이지)로 제한해 표시한다.
    capped_total = min(data.get("total", 0), display * 66)

    return {"items": items, "total": capped_total, "page": page, "display": display}


SEARCH_TIMEOUT = 20.0   # 상품 검색 전체 시간 제한(초) — 앱 대기 한도보다 충분히 짧게
BACKGROUND_SEARCH_TIMEOUT = 180.0   # 백그라운드 작업용 (줄 서는 시간 포함)


@router.get("/api/naver/products")
async def search_products(
    query:    str = Query(..., min_length=1),
    page:     int = Query(1,  ge=1),
    display:  int = Query(15, ge=1, le=100),
    sort:     str = Query("sim"),
    category: str = Query(None),
):
    if NAVER_MAINTENANCE_MODE:
        # 네이버 쇼핑 검색(shop.json)만 막혀 있는 동안 다나와 스크래핑으로 대체 —
        # 반환 형태가 동일해서 이 함수를 호출하는 다른 모든 곳(타이밍/트렌드/추천/
        # 가격 스냅샷 등)은 코드 변경 없이 그대로 동작한다.
        # 다나와가 느리거나 막히면 예전에는 35초 넘게 기다린 뒤 처리 안 된 예외로 500이 났다.
        # 전체 시간 제한을 두고, 넘거나 실패하면 앱이 읽을 수 있는 {"detail": ...} 503으로 돌려준다.
        # (네이버 쇼핑 검색은 점검 모드라 막혀 있어서 대신 쓸 수 없다)
        from app.services.danawa_search import background_fetch
        # 뒤에서 도는 작업(트렌드 미리 만들기)은 줄을 서서 기다리므로 사용자 요청용 20초 제한을 걸지 않는다
        # (걸었더니 10개 중 뒤쪽 검색이 줄 서는 동안 전부 시간 초과가 나서 TOP10이 2개만 나왔다)
        timeout = BACKGROUND_SEARCH_TIMEOUT if background_fetch.get() else SEARCH_TIMEOUT
        try:
            result = await asyncio.wait_for(
                danawa_search_products(query=query, page=page, display=display, sort=sort, category=category),
                timeout=timeout,
            )
        except DanawaUnavailable as e:
            print(f"[search] 다나와 점검 · 차단 '{query}': {e}")
            raise HTTPException(status_code=503, detail="상품 정보를 가져오는 다나와 · 에누리에 지금 연결되지 않아요. 잠시 후 다시 시도해 주세요.")
        except Exception as e:
            print(f"[search] 다나와 검색 실패 '{query}': {type(e).__name__}: {e}")
            raise HTTPException(status_code=503, detail="상품 검색이 잠시 느려요. 잠시 후 다시 시도해 주세요.")
    else:
        result = await _fetch_naver_raw(query=query, page=page, display=display, sort=sort, category=category)
    return _drop_accessories(result, query, category)


def _drop_accessories(result: dict, query: str, category: str | None) -> dict:
    """품목 없이 검색하면 (모델명 · 상품명 검색) 딸려 나오는 필터 · 거름망 · 리모컨 · 커버 같은 소모품을 뺀다.
    품목을 알면 CATEGORY_RULES가 이미 거르므로 건드리지 않는다. (앱 AccessoryFilter와 같은 규칙)
    단 "필터", "거름망"처럼 사용자가 소모품 자체를 찾는 검색이면 빼지 않는다."""
    if category or wants_accessory(query):
        return result
    items = result.get("items", [])
    kept, removed = [], []
    for it in items:
        (removed if is_accessory(it.get("title", ""), it.get("price", 0)) else kept).append(it)
    # 뺀 상품 제목도 함께 돌려준다 → 본품이 잘못 빠졌는지 바로 확인할 수 있고 앱 '다음 검색어 제안'에도 쓸 수 있다
    return {
        **result,
        "items": kept,
        "accessories_removed": len(removed),
        "accessories_removed_titles": [f'{it.get("title", "")} ({it.get("price", 0):,}원)' for it in removed[:20]],
    }


_CATEGORY_CACHE: dict = {}          # 상품명 → (만료 시각, 품목)
_CATEGORY_CACHE_MAX = 2000
_CATEGORY_TTL = 7 * 24 * 3600


@router.get("/api/category")
async def get_category(name: str = Query(..., min_length=1, max_length=200)):
    """상품명 → 품목 (로그인 없이). 앱 제품 비교에서 '같은 품목' 목록을 열 때 쓴다.
    순서: 품목 이름 → 다나와 카테고리(같은 모델 · 묶음 상품 제외) → 라인 이름. 못 찾으면 {"category": null}.
    돌려주는 품목 이름은 /api/naver/products 의 category 값으로 그대로 쓸 수 있다."""
    import time
    from app.services.product_match import detect_category, product_key_for
    key = " ".join(name.split())
    hit = _CATEGORY_CACHE.get(key)
    if hit and hit[0] > time.time():
        return {"name": key, "category": hit[1]}
    model, _ = product_key_for(key)
    try:
        cat = await asyncio.wait_for(detect_category(key, "", model), timeout=12)
    except Exception:
        cat = None   # 다나와가 느리거나 실패해도 앱은 브랜드 검색으로 넘어가면 된다 (실패는 저장하지 않음)
    else:
        if len(_CATEGORY_CACHE) >= _CATEGORY_CACHE_MAX:
            _CATEGORY_CACHE.pop(next(iter(_CATEGORY_CACHE)))
        _CATEGORY_CACHE[key] = (time.time() + _CATEGORY_TTL, cat)
    return {"name": key, "category": cat}


@router.get("/api/best-price")
async def get_best_price(query: str = Query(..., min_length=1), category: str = Query(None), ref_price: int = Query(0, ge=0)):
    """다나와(항상 시도)와 네이버(점검모드가 풀렸을 때만 시도)를 비교해 더 싼 쪽의
    가격·링크·출처를 반환한다. 네이버 쇼핑 API가 막혀 있는 동안은 다나와만 써서
    이미 막힌 걸 아는 API를 매번 두들기지 않는다."""
    def _real_product(it: dict) -> bool:
        """가격 오름차순이라 소모품이 맨 앞에 오기 쉽다 → 소모품 · 기준가 대비 너무 싼 상품은 건너뛴다."""
        p = it.get("price", 0)
        if p <= 0 or is_accessory(it.get("title", ""), p):
            return False
        return not ref_price or ref_price * 0.4 <= p <= ref_price * 3

    try:
        danawa = await danawa_search_products(query=query, page=1, display=20, sort="asc", category=category)
    except Exception as e:      # 상품을 가져올 수 없고 저장된 것도 없는 모델 → 오류 대신 '가격 없음'
        print(f"[best-price] '{query[:40]}' 가격 없음: {type(e).__name__}")
        danawa = {"items": []}
    best = next((it for it in danawa["items"] if _real_product(it)), None)
    # 다나와가 막히면 에누리 결과가 온다 — 출처를 그대로 밝힌다
    source = "에누리" if best and best.get("mallName") == "에누리 최저가비교" else "다나와"

    if best:
        # 검색결과 페이지에 박힌 가격(schema.org lowPrice)은 다나와 자체 캐시 갱신 주기
        # 때문에 상세페이지에 실제로 보이는 최저가보다 뒤처질 수 있다 — 상세 조회 용도라
        # 정확도가 중요하니 상품 상세페이지에서 직접 최신 최저가를 다시 확인한다.
        live_price = await get_danawa_live_price(best.get("id", ""))
        if live_price:
            best = {**best, "price": live_price}

    if not NAVER_MAINTENANCE_MODE:
        try:
            naver = await _fetch_naver_raw(query=query, page=1, display=20, sort="asc", category=category)
            naver_best = next((it for it in naver["items"] if _real_product(it)), None)
            if naver_best and (not best or naver_best["price"] < best["price"]):
                best = naver_best
                source = "네이버"
        except Exception:
            pass

    if not best:
        return {"available": False}

    return {
        "available": True,
        "title":     best.get("title", ""),
        "price":     best["price"],
        "link":      best["link"],
        "mallName":  best.get("mallName", ""),
        "source":    source,
        "price_at":  best.get("priceAt"),   # 저장된 가격이면 그 시각 (화면이 '현재가'라고 쓰지 않게)
    }


@router.get("/api/naver/news")
async def get_news(
    query:   str = Query(..., min_length=1),
    display: int = Query(5, ge=1, le=10),
):
    url = "https://openapi.naver.com/v1/search/news.json"
    params = {"query": query, "display": display, "sort": "date"}

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, headers=NAVER_HEADERS, params=params)
        data = resp.json()
        return {
            "items": [
                {
                    "title":       strip_html(item["title"]),
                    "description": strip_html(item["description"]),
                    "pubDate":     item["pubDate"],
                    "link":        item.get("originallink") or item["link"],
                }
                for item in data.get("items", [])
            ]
        }
    except Exception:
        return {"items": []}


@router.get("/api/naver/datalab")
async def get_datalab(query: str = Query(..., min_length=1), phrase: bool = Query(False)):
    """phrase=True면 검색어를 쪼개지 않고 한 문구로 집계한다 (예: "디오스 오브제컬렉션").
    기본(False)은 단어별 OR 집계라 "LG전자 디오스"처럼 회사 이름이 섞이면 회사 검색량이 대부분을 차지한다."""
    end_date   = date.today()
    start_date = end_date - timedelta(days=30)

    url = "https://openapi.naver.com/v1/datalab/search"
    headers = {**NAVER_HEADERS, "Content-Type": "application/json"}
    body = {
        "startDate": start_date.strftime("%Y-%m-%d"),
        "endDate":   end_date.strftime("%Y-%m-%d"),
        "timeUnit":  "date",
        # 단어별로 분리해 OR 집계 (단일 문자열 그대로 넘기면 정확한 문구 검색만 집계됨)
        "keywordGroups": [{"groupName": query, "keywords": [query] if phrase else query.split()[:5]}],
    }
    cache_key = f"{query}_{start_date}{'_p' if phrase else ''}"
    cached = _DL_CACHE.get(cache_key)
    if cached and (datetime.utcnow() - cached["ts"]).total_seconds() < 6 * 3600:
        return {"data": cached["data"]}

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=body, headers=headers)
        data = resp.json()
        if "errorCode" in data:
            print(f"[datalab] API 오류: {data.get('errorMessage','')}")
            return {"data": _DL_CACHE.get(cache_key, {}).get("data", [])}
        results = data.get("results", [])
        result_data = results[0]["data"] if results else []
        _DL_CACHE[cache_key] = {"data": result_data, "ts": datetime.utcnow()}
        return {"data": result_data}
    except Exception as e:
        print(f"[datalab] 예외: {e}")
        return {"data": _DL_CACHE.get(cache_key, {}).get("data", [])}


@router.get("/api/youtube/search")
async def youtube_search(
    query:       str = Query(..., min_length=1),
    max_results: int = Query(4, ge=1, le=6),
):
    from app.dependencies import get_rag_optional
    rag = get_rag_optional()

    url = "https://www.googleapis.com/youtube/v3/search"
    params = {
        "part":              "snippet",
        "q":                 f"{query} 리뷰",
        "type":              "video",
        "maxResults":        max_results,
        "relevanceLanguage": "ko",
        "key":               YOUTUBE_API_KEY,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, params=params)
        data = resp.json()

        videos = [
            {
                "videoId":      item["id"]["videoId"],
                "title":        item["snippet"]["title"],
                "channelTitle": item["snippet"]["channelTitle"],
                "publishedAt":  item["snippet"]["publishedAt"][:10],
                "thumbnail":    item["snippet"]["thumbnails"]["medium"]["url"],
            }
            for item in data.get("items", [])
        ]

        transcript_tasks = [_fetch_transcript(v["videoId"]) for v in videos]
        try:
            transcripts = await asyncio.wait_for(
                asyncio.gather(*transcript_tasks, return_exceptions=True),
                timeout=5.0,
            )
        except asyncio.TimeoutError:
            transcripts = [""] * len(videos)

        for video, t in zip(videos, transcripts):
            video["transcript"] = t if isinstance(t, str) else ""

        if rag:
            docs = [
                {
                    "text": f"[YouTube] {v['title']} - {v['transcript']}",
                    "metadata": {"source": "youtube", "product": query},
                }
                for v in videos if v.get("transcript")
            ]
            if docs:
                asyncio.create_task(rag.add_documents(docs))

        return {"items": videos}
    except Exception:
        return {"items": []}


@router.get("/api/ppomppu")
async def get_ppomppu(query: str = Query(..., min_length=1)):
    import re
    import urllib.parse
    from app.dependencies import get_rag_optional
    rag = get_rag_optional()

    try:
        from bs4 import BeautifulSoup

        encoded = urllib.parse.quote(query)
        url = f"https://www.ppomppu.co.kr/zboard/zboard.php?id=ppomppu&keyword={encoded}&category=0"
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "ko-KR,ko;q=0.9",
            "Accept":          "text/html,application/xhtml+xml",
        }
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)

        soup = BeautifulSoup(resp.content, "html.parser")
        posts = []

        for row in soup.select("tr.baseList")[:10]:
            title_el = None
            for a in row.select("td.title a[href]"):
                if a.get("href", "").startswith("view") and a.get_text(strip=True):
                    title_el = a
                    break

            if not title_el:
                continue

            href = title_el.get("href", "")
            link = (
                "https://www.ppomppu.co.kr/zboard/" + href
                if href.startswith("view")
                else "https://www.ppomppu.co.kr" + href
            )

            post_date = ""
            for td in row.find_all("td"):
                if re.match(r"^\d{2}/\d{2}/\d{2}$", td.get_text(strip=True)):
                    post_date = td.get_text(strip=True)
                    break

            comment_el = row.select_one(".reply_num")

            posts.append({
                "title":        str(title_el.get_text(strip=True)),
                "link":         str(link),
                "date":         str(post_date),
                "commentCount": str(comment_el.get_text(strip=True).strip("[]")) if comment_el else "0",
            })

        kw_list = [w for w in query.split() if len(w) >= 2]
        if kw_list:
            posts = [p for p in posts if any(kw in p["title"] for kw in kw_list)]

        if rag and posts:
            docs = [
                {
                    "text": f"[뽐뿌] {p['title']}",
                    "metadata": {"source": "ppomppu", "product": query},
                }
                for p in posts
            ]
            asyncio.create_task(rag.add_documents(docs))

        return {"items": posts}
    except Exception as e:
        return {"items": [], "error": str(e)}


@router.get("/api/naver/product-image")
async def get_product_image(query: str = Query(..., min_length=1)):
    """네이버 쇼핑 검색으로 제품 대표 이미지 URL 반환."""
    if NAVER_MAINTENANCE_MODE:
        result = await danawa_search_products(query=query, page=1, display=3, sort="sim")
        items = result.get("items", [])
        image = items[0]["image"] if items else ""
        return {"image": image}
    if not NAVER_CLIENT_ID or not NAVER_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Naver API key not configured")
    params = {"query": query, "display": 3, "sort": "sim"}
    async with httpx.AsyncClient(timeout=6.0) as client:
        resp = await client.get(NAVER_SHOP_URL, headers=NAVER_HEADERS, params=params)
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail="Naver API error")
    items = resp.json().get("items", [])
    image = items[0].get("image", "") if items else ""
    return {"image": image}
