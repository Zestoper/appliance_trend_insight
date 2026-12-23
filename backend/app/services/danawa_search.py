import asyncio
import contextvars
import json
import re
import time

from datetime import datetime, timedelta, timezone

import httpx

from app.services.live_price import live_fetch_on
from bs4 import BeautifulSoup

from app.config import CATEGORY_RULES

_DANAWA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
}

_RENTAL_KW = ["렌탈", "월렌탈", "렌탈료", "리스", "렌트", "월정액", "구독"]

_COUNT_DIGITS_RE = re.compile(r"\d+")

# 다나와 검색 응답이 2~3MB짜리 무거운 HTML이라 매번 새로 긁고 파싱하면 10~20초씩 걸린다 —
# 같은 검색어(query)는 raw 파싱 결과를 캐싱해 재사용한다 (category/sort/page는 캐시된
# raw 목록을 후처리만 다르게 하는 것이라 캐시 키에 포함하지 않는다).
_CACHE: dict[str, tuple[float, list[dict]]] = {}
_CACHE_TTL = 1800  # 30분
_CACHE_MAX = 200  # 자유 검색어가 계속 쌓여 메모리를 무한정 잡아먹지 않도록 상한선

# 다나와 페이지 받기 + 파싱을 동시에 2개까지만 한다.
# 트렌드 TOP10은 카테고리 10개를 한꺼번에 검색해서
# 2~3MB짜리 HTML 10여 개가 스레드에서 동시에 파싱되면 Render 무료 서버(512MB)가 메모리 초과로 죽었다.
_FETCH_SEM = asyncio.Semaphore(2)
# 뒤에서 도는 작업(트렌드 미리 만들기 등)은 별도 줄을 쓴다.
# 같은 줄에 서면 트렌드가 다나와 검색 10개를 먼저 잡아서 사용자 검색이 30초 넘게 밀렸다.
_BG_FETCH_SEM = asyncio.Semaphore(1)
background_fetch: contextvars.ContextVar[bool] = contextvars.ContextVar("danawa_background_fetch", default=False)
# 저장된 결과로 대신 답했는지 알려 주는 표시. 트렌드처럼 여러 검색을 묶어 새로 만드는 쪽이 빈 리스트를 넣어 두면
# (asyncio.gather로 나뉜 작업에서도 같은 리스트를 보므로) 대신 답한 검색이 있었는지 알 수 있다.
# 저장된 결과로 만든 트렌드를 다시 저장하면 저장 시각만 새것으로 바뀌어 "방금 정보"처럼 보이기 때문에 막는 데 쓴다.
used_stored: contextvars.ContextVar[list | None] = contextvars.ContextVar("danawa_used_stored", default=None)


class DanawaUnavailable(RuntimeError):
    """다나와가 점검 · 차단 등으로 검색 결과 페이지가 아닌 다른 페이지를 돌려줬을 때.
    예전에는 이 경우 상품 0개로 처리돼 "검색 결과가 없습니다"만 보이고 30분 동안 캐시까지 됐다
    (2026-11-26 다나와 점검 때 search.danawa.com → construction.danawa.com 공지 페이지로 넘어감)."""


def _check_search_page(resp) -> None:
    """검색 결과 페이지가 맞는지 확인한다. 아니면 DanawaUnavailable."""
    host = resp.url.host or ""
    html = resp.text
    if host != "search.danawa.com":
        raise DanawaUnavailable(f"다나와 검색이 다른 페이지로 넘어감: {resp.url}")
    # 정상 검색 페이지는 결과가 0개여도 수백 KB가 넘는다 — 몇 KB짜리면 공지 · 차단 페이지다
    if len(html) < 20000:
        title = re.search(r"<title>(.*?)</title>", html, re.S)
        raise DanawaUnavailable(
            f"다나와 응답이 검색 페이지가 아님: len={len(html)} title={title.group(1).strip() if title else None}"
        )


# ── 차단 스위치 ─────────────────────────────────────────────────────
# 2026-12 다나와가 서버 요청을 403으로 막기 시작했다. 요청마다 다나와를 먼저 두드리고 실패를 기다리면
# (403 → 1초 쉬고 재시도 → 품목 목록 칸마다 또 시도) 에누리로 넘어가기 전에 검색마다 1.5~3초씩 손해를 봤다.
# 그래서 한 번 막히면 10분 동안은 그 경로를 건너뛰고 바로 다음 소스로 간다. 10분 뒤 첫 요청이 다시 확인한다.
# 검색 · 품목 목록 · 상품 상세는 따로 막히고 풀린 적이 있어서(2026-11-28 공지) 경로별로 따로 둔다.
_BLOCK_TTL = 600
_BLOCK_STATUSES = (403, 418, 429)
_blocked: dict[str, float] = {}


def danawa_blocked(route: str) -> bool:
    """route: "search" · "list" · "info" (가격 가져오기 스위치가 꺼져 있으면 전부 막힌 것으로 본다)"""
    if not live_fetch_on():
        return True
    at = _blocked.get(route)
    return bool(at) and time.time() - at < _BLOCK_TTL


def _mark_blocked(route: str, reason: str) -> None:
    if not danawa_blocked(route):
        print(f"[danawa] {route} 10분 동안 건너뜀: {reason}")
    _blocked[route] = time.time()


def _raise_if_blocked_status(resp, route: str) -> None:
    """403 같은 차단 응답이면 스위치를 켜고 DanawaUnavailable (1초 뒤 재시도해도 같은 결과라 바로 다음 소스로)."""
    if resp.status_code in _BLOCK_STATUSES:
        _mark_blocked(route, f"HTTP {resp.status_code}")
        raise DanawaUnavailable(f"다나와 {route} {resp.status_code} 차단")


def _parse_item(li) -> dict | None:
    """다나와 검색결과 li.prod_item 하나를 네이버 search_products()와 동일한 item 형태로 변환."""
    name_a = li.select_one(".prod_name a")
    if not name_a:
        return None

    pcode_input = li.select_one("input[name='compareValue']")
    pid = pcode_input["value"] if pcode_input else ""

    price_input = li.select_one("input[id^='min_price_']")
    price = int(price_input["value"]) if price_input and price_input.get("value", "").isdigit() else 0

    # 다나와는 대부분의 이미지를 lazyload 처리해서 실제 URL이 src가 아니라 data-src에
    # 있고, src는 항상 placeholder(noImg_160.gif)로 채워져 있다 — data-src를 우선 본다.
    image = ""
    img = li.select_one(".thumb_image img")
    if img:
        src = img.get("data-src") or img.get("src", "")
        if src and "noImg" not in src:
            image = "https:" + src if src.startswith("//") else src

    maker_btn = li.select_one("[data-maker-name]")
    brand = maker_btn.get("data-maker-name", "").strip() if maker_btn else ""

    score_el = li.select_one(".text__score")
    review_score = float(score_el.get_text(strip=True)) if score_el else 0.0

    review_count = 0
    count_el = li.select_one(".text__number")
    if count_el:
        m = _COUNT_DIGITS_RE.search(count_el.get_text(strip=True).replace(",", ""))
        review_count = int(m.group()) if m else 0

    return {
        "id":          pid,
        "title":       name_a.get_text(strip=True),
        "brand":       brand,
        "price":       price,
        "image":       image,
        "link":        name_a.get("href", ""),
        "mallName":    "다나와 최저가비교",
        "reviewCount": review_count,
        "reviewScore": review_score,
    }


_NEXT_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    return _TAG_RE.sub("", text or "").strip()


def _extract_products_json(html: str) -> list[dict]:
    """2026-10 개편된 다나와 검색 페이지(Next.js)에서 상품 목록 JSON을 꺼낸다.
    화면 HTML의 class 이름은 자주 바뀌지만 페이지에 함께 실려 오는 데이터(products 배열)는 구조가 안정적이다.

    페이지가 1.7MB라 전체 데이터 조각을 다 풀면 파싱 한 번에 수십 MB를 쓴다 (Render 무료 512MB에서 메모리 초과).
    그래서 products가 들어 있는 조각부터 필요한 만큼만 풀어서 읽는다."""
    pos = html.find('\\"products\\":[')
    if pos == -1:
        return []
    start = html.rfind("self.__next_f.push([1,", 0, pos)
    if start == -1:
        return []
    key = '"products":['
    buf = ""
    for i, m in enumerate(_NEXT_PUSH_RE.finditer(html, start)):
        if i >= 20:  # 상품 목록은 많아야 몇 조각에 걸쳐 있다
            break
        try:
            buf += json.loads(m.group(1))
        except ValueError:
            continue
        k = buf.find(key)
        if k == -1:
            continue
        if k:
            buf = buf[k:]  # 앞부분은 버려서 메모리를 아낀다
        try:
            products, _ = json.JSONDecoder().raw_decode(buf, len(key) - 1)
        except ValueError:
            continue  # 배열이 다음 조각까지 이어진다
        return products if isinstance(products, list) else []
    return []


def _item_from_json(p: dict) -> dict | None:
    pid = str(p.get("productSeq") or "")
    title = _clean(p.get("productName", ""))
    if not pid or not title:
        return None
    image = p.get("imageUrl") or ""
    if image.startswith("//"):
        image = "https:" + image
    try:
        score = float(p.get("cmpnyWriteDisplayScore") or 0)
    except (TypeError, ValueError):
        score = 0.0
    return {
        "id":          pid,
        "title":       title,
        "brand":       _clean(p.get("makerName", "")),
        "price":       int(p.get("minPrice") or 0),
        "image":       image,
        "link":        p.get("linkUrl") or f"https://prod.danawa.com/info/?pcode={pid}",
        "mallName":    "다나와 최저가비교",
        "reviewCount": int(p.get("writeCount") or 0),
        "reviewScore": score,
        # 다나와 출시(제조)년월 "25.06" → "2025-06" — 최신 제품을 고를 때 쓴다
        "release":     _release_ym(p.get("makeDate")),
        # 다나와 카테고리 (예: ["생활가전", "청소기", "로봇청소기"]) — 품목 · 소모품 · 비가전을 거르는 데 쓴다
        "categories":  [_clean(c) for c in (p.get("categoryNameList") or []) if isinstance(c, str)],
    }


def _release_ym(v) -> str | None:
    m = re.fullmatch(r"(\d{2})\.(\d{2})", str(v or "").strip())
    return f"20{m.group(1)}-{m.group(2)}" if m else None


def _parse_html(html: str) -> list[dict]:
    products = _extract_products_json(html)
    if products:
        items = [it for it in (_item_from_json(p) for p in products if isinstance(p, dict)) if it]
        return [it for it in items if not any(kw in it["title"] for kw in _RENTAL_KW)]
    return _parse_legacy_html(html)


def _parse_legacy_html(html: str) -> list[dict]:
    """CPU/메모리 바운드(대용량 HTML 파싱)라 asyncio.to_thread로 호출해 이벤트 루프를 막지 않는다.
    다나와 검색 페이지는 2~3MB인데 실제 필요한 상품 목록 영역은 20% 안팎이라, 전체를
    BeautifulSoup 트리로 만들면 Render 같은 메모리 제한 환경에서 OOM이 난다 — 상품 목록
    구간만 문자열 검색으로 잘라내 그 부분만 파싱한다 (마커를 못 찾으면 안전하게 전체 파싱)."""
    start = html.find("main_prodlist")
    end = html.rfind("prod_item")
    if start != -1 and end != -1:
        html = html[start:end + 20000]

    soup = BeautifulSoup(html, "html.parser")
    raw_items = [_parse_item(li) for li in soup.select("li.prod_item")]
    items = [it for it in raw_items if it]
    result = [it for it in items if not any(kw in it["title"] for kw in _RENTAL_KW)]
    soup.decompose()  # BS4 트리는 내부적으로 순환참조가 있어 즉시 끊어줘야 GC가 빨리 회수한다
    return result


async def _fetch_raw_items(query: str) -> list[dict]:
    cached = _CACHE.get(query)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]
    if danawa_blocked("search"):
        if cached:
            return cached[1]
        raise DanawaUnavailable("다나와 검색 최근 차단으로 건너뜀")

    last_err: Exception | None = None
    for attempt in range(2):
        try:
            async with (_BG_FETCH_SEM if background_fetch.get() else _FETCH_SEM):
                # 기다리는 동안 다른 요청이 같은 검색어를 이미 받아왔으면 그걸 쓴다
                cached = _CACHE.get(query)
                if cached and time.time() - cached[0] < _CACHE_TTL:
                    return cached[1]
                # 요청 한 번 8초 — 재시도까지 해도 상품 검색 전체 시간 제한(20초) 안에 끝나도록
                async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                    resp = await client.get(
                        "https://search.danawa.com/",
                        params={"query": query, "tab": "goods"},
                        headers=_DANAWA_HEADERS,
                    )
                _raise_if_blocked_status(resp, "search")
                resp.raise_for_status()
                _check_search_page(resp)
                items = await asyncio.to_thread(_parse_html, resp.text)
                del resp
            if not items:
                # 빈 결과는 저장하지 않는다 — 한 번 잘못 0개가 나오면 30분 동안 계속 0개만 보이던 문제
                print(f"[danawa] '{query}' 검색 결과 0개 (캐시하지 않음)")
                return items
            if len(_CACHE) >= _CACHE_MAX:
                oldest_key = min(_CACHE, key=lambda k: _CACHE[k][0])
                del _CACHE[oldest_key]
            _CACHE[query] = (time.time(), items)
            # 다나와가 점검 · 차단될 때 보여 줄 수 있도록 DB에도 남긴다 (재시작해도 유지)
            from app.services.search_store import save_items_background
            save_items_background(query, items)
            return items
        except DanawaUnavailable as e:
            print(f"[danawa] {e}")
            _mark_blocked("search", str(e))
            last_err = e
            break  # 점검 · 차단은 1초 뒤에 다시 해도 똑같다
        except Exception as e:
            last_err = e
            if attempt == 0:
                await asyncio.sleep(1.0)
    # 재시도까지 실패하면 만료된 캐시라도 있으면 그거라도 반환 (완전히 빈 결과보다 낫다)
    if cached:
        return cached[1]
    raise last_err


# ── 품목 목록 페이지 (prod.danawa.com/list) ────────────────────────────
# 2026-11-28 다나와 공지: 상품 검색(search.danawa.com)은 계속 제한 · 가격비교 리스트 · 카탈로그는 재개.
# 그래서 검색이 막혀도 품목(냉장고 등) 요청은 품목 목록 페이지에서 실시간으로 가져올 수 있다.
# 주소의 cate 값 = 그룹(10) + 깊이 + 다나와 코드 (예: 냉장고 깊이 2 코드 110 → 102110).
# 한 품목에 여러 칸이 있으면 칸마다 인기순 30개씩 받아 번갈아 섞는다
# (에어컨 전체 칸은 업소용 냉난방기가 위를 다 차지해서 스탠드 · 벽걸이 · 2in1 칸을 따로 본다).
CATEGORY_LIST_CODES: dict[str, list[str]] = {
    "에어컨":       ["1032649", "1032653", "10357175"],   # 스탠드 · 벽걸이 · 2in1
    "냉장고":       ["102110"],
    "김치냉장고":   ["102122"],
    "세탁기":       ["102206", "10251634"],               # 드럼 · 일반
    "건조기":       ["10221615"],
    "세탁건조기":   ["10253217", "10239280"],             # 올인원 · 세탁기+건조기
    "의류관리기":   ["10247884"],
    "공기청정기":   ["10352481"],
    "로봇청소기":   ["10243069"],
    "식기세척기":   ["102313"],
    "TV":           ["10248425"],
    "에어프라이어": ["10252979"],
    "전기밥솥":     ["10252932", "10252938"],             # 압력 · 일반
    "전자레인지":   ["10252984"],
    "전기레인지":   ["102132"],
    "가습기":       ["1022486"],
    "제습기":       ["1032578"],                          # 가정용
    "선풍기":       ["1022683"],
    "전기히터":     ["1022923"],
    "헤어드라이어": ["10348568"],
    "정수기":       ["10248475"],
}
CATEGORY_LIST_CODES["밥솥"] = CATEGORY_LIST_CODES["전기밥솥"]
CATEGORY_LIST_CODES["텔레비전"] = CATEGORY_LIST_CODES["TV"]
CATEGORY_LIST_CODES["인덕션"] = CATEGORY_LIST_CODES["전기레인지"]
CATEGORY_LIST_CODES["히터"] = CATEGORY_LIST_CODES["전기히터"]

_LIST_CACHE: dict[str, tuple[float, list[dict]]] = {}
# 막힌 칸(403 등)은 10분 동안 다시 부르지 않는다 — 요청마다 막힌 칸을 다 두드려 응답이 느려지고 다나와에도 부담을 주던 문제
_LIST_FAIL_TTL = 600
_LIST_FAILED: dict[str, float] = {}


def _check_list_page(resp) -> None:
    """품목 목록 페이지가 맞는지 확인한다. 아니면 DanawaUnavailable."""
    host = resp.url.host or ""
    if host != "prod.danawa.com" or "/list" not in resp.url.path:
        raise DanawaUnavailable(f"다나와 목록 페이지가 다른 페이지로 넘어감: {resp.url}")
    if len(resp.text) < 20000:
        raise DanawaUnavailable(f"다나와 목록 응답이 목록 페이지가 아님: len={len(resp.text)}")


def _list_item_from_json(p: dict) -> dict | None:
    """목록 페이지 상품 하나를 검색 결과(_item_from_json)와 같은 모양으로."""
    pid = str(p.get("id") or "")
    title = _clean(p.get("productName", ""))
    if not pid or not title or p.get("status") not in (None, 1):
        return None
    price = p.get("price") or {}
    image = (p.get("image") or {}).get("url") or ""
    if image.startswith("//"):
        image = "https:" + image
    cats = (p.get("category") or {}).get("names") or []
    return {
        "id":          pid,
        "title":       title,
        "brand":       _clean(p.get("makerName", "")),
        "price":       int(price.get("min") or 0),
        "image":       image,
        "link":        p.get("productUrl") or f"https://prod.danawa.com/info/?pcode={pid}",
        "mallName":    "다나와 최저가비교",
        "reviewCount": 0,     # 목록 페이지에는 상품평 수가 없다
        "reviewScore": 0.0,
        "release":     _release_ym(str(p.get("registerDate") or "").rstrip(".")),
        "categories":  [_clean(c) for c in cats if isinstance(c, str)],
    }


def _parse_list_html(html: str) -> list[dict]:
    return [it for it in (_list_item_from_json(p) for p in _extract_products_json(html) if isinstance(p, dict)) if it]


async def fetch_category_list(category: str) -> list[dict] | None:
    """품목 목록 페이지에서 인기순 상품을 실시간으로. 모르는 품목이면 None · 목록 페이지도 안 되면 에러를 올린다."""
    codes = CATEGORY_LIST_CODES.get((category or "").strip())
    if not codes:
        return None
    key = category.strip()
    cached = _LIST_CACHE.get(key)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]

    per_code: list[list[dict]] = []
    last_err: Exception | None = None
    for code in codes:
        if danawa_blocked("list"):   # 앞 칸에서 403이 났으면 나머지 칸도 막혀 있다
            last_err = last_err or DanawaUnavailable("다나와 목록 최근 차단으로 건너뜀")
            break
        failed_at = _LIST_FAILED.get(code)
        if failed_at and time.time() - failed_at < _LIST_FAIL_TTL:
            last_err = last_err or DanawaUnavailable(f"다나와 목록 칸 {code} 최근 실패로 잠시 쉬는 중")
            continue
        try:
            async with (_BG_FETCH_SEM if background_fetch.get() else _FETCH_SEM):
                async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                    resp = await client.get("https://prod.danawa.com/list/", params={"cate": code}, headers=_DANAWA_HEADERS)
                _raise_if_blocked_status(resp, "list")
                resp.raise_for_status()
                _check_list_page(resp)
                per_code.append(await asyncio.to_thread(_parse_list_html, resp.text))
                del resp
            _LIST_FAILED.pop(code, None)
        except Exception as e:   # 칸 하나가 안 돼도 나머지 칸으로 보여 준다
            _LIST_FAILED[code] = time.time()
            print(f"[danawa] '{key}' 목록 칸 {code} 실패: {type(e).__name__} {e}")
            last_err = e

    # 칸마다 1등 · 2등 … 순서로 번갈아 섞고 같은 상품은 한 번만
    items: list[dict] = []
    seen: set[str] = set()
    for rank in range(max((len(x) for x in per_code), default=0)):
        for lst in per_code:
            if rank < len(lst) and lst[rank]["id"] not in seen:
                seen.add(lst[rank]["id"])
                items.append(lst[rank])
    if not items:
        if last_err:
            raise last_err
        return []
    _LIST_CACHE[key] = (time.time(), items)
    from app.services.search_store import save_items_background
    save_items_background(key, items)   # 목록 페이지까지 막히는 날을 위해 저장된 정보도 새로 둔다
    print(f"[danawa] '{key}' 검색 대신 품목 목록 페이지에서 {len(items)}개")
    return items


async def _fetch_items_or_stored(query: str) -> tuple[list[dict], float | None]:
    """실시간 결과와 None. 순서: 다나와 검색 → 다나와 품목 목록 → 에누리 검색 → DB에 저장해 둔 결과(와 그 저장 시각).
    저장된 것도 없으면 원래 에러를 그대로 올린다 (라우터가 503 안내 문구로 바꾼다)."""
    try:
        return await _fetch_raw_items(query), None
    except Exception as e:
        # 품목 요청이면 목록 페이지에서 실시간으로 (검색만 막히고 목록은 되는 경우 · 2026-11-28 다나와 공지)
        try:
            listed = await fetch_category_list(query)
        except Exception as le:
            if not danawa_blocked("list"):   # 차단 스위치로 건너뛴 거면 처음 막힐 때 이미 남겼다 (요청마다 같은 줄이 쌓이던 문제)
                print(f"[danawa] '{query}' 목록 페이지도 실패: {type(le).__name__}")
            listed = None
        if listed:
            return listed, None
        # 다나와가 막히면 에누리 가격비교에서 실시간으로 (2026-12 다나와 403 차단)
        from app.services.enuri_search import enuri_search_items
        enuri_answered = False   # 에누리가 정상으로 답했는지 (막힘과 "결과 0개"를 구분한다)
        try:
            enuri_items = await enuri_search_items(query, background=background_fetch.get())
            enuri_answered = True
        except Exception as ee:
            from app.services.enuri_search import enuri_blocked
            if not enuri_blocked():
                print(f"[danawa] '{query}' 에누리도 실패: {type(ee).__name__} {ee}")
            enuri_items = []
        if enuri_items:
            from app.services.search_store import save_items_background
            save_items_background(query, enuri_items)   # 둘 다 막히는 날을 위해 저장된 정보도 새로 둔다
            return enuri_items, None
        from app.services.search_store import load_fallback
        stored = await load_fallback(query)
        if stored:
            items, saved_at = stored
            print(f"[danawa] '{query}' 다나와 실패 ({type(e).__name__}) → 저장된 결과 {len(items)}개로 대신 보여 줌")
            marks = used_stored.get()
            if marks is not None:
                marks.append(query)
            return items, saved_at
        if enuri_answered:
            # 에누리는 정상인데 그 상품이 없는 것 (예: 에누리에 없는 모델명) → 연결 오류(503)가 아니라 빈 결과.
            # 503을 주면 앱이 오류 화면에서 멈춰서 모델명 뒷자리를 줄여 다시 찾기 · 검색어 제안이 안 됐다.
            return [], None
        raise


# "21평" · "18평형" 같은 평수 단어 — 다나와는 상품명에 검색어가 다 있어야 찾아주는데 가정용 에어컨 이름에는
# 평수가 없다. 그대로 보내면 "캐리어 21평 에어컨" → 여행가방 캐리어만 · "21평 에어컨" → 이름에 평수를 적은
# 업소용 이동식 에어컨만 나온다. 그래서 다나와에 보낼 때만 평수를 뗀다.
_PYEONG_RE = re.compile(r"\d+(?:\.\d+)?\s*평형?")


def _danawa_query(query: str) -> str:
    q = re.sub(r"\s+", " ", _PYEONG_RE.sub(" ", query or "")).strip()
    return q or (query or "").strip()


def _filter_sort(raw: list[dict], query: str, category: str | None, sort: str) -> list[dict]:
    items = list(raw)

    # 다나와 카테고리로 먼저 거른다 (정확도가 제목 글자보다 훨씬 높다)
    #  - 가전이 아닌 상품 (캐리어 · SSD · 노트북 등) 제외
    #  - 소모품 카테고리 (청소용품 · 액세서리 등) 제외 — 사용자가 소모품을 찾는 검색이면 남긴다
    #  - 품목을 받았으면 그 품목 카테고리 상품만
    from app.utils.danawa_category import is_appliance_category, is_accessory_category, in_category
    from app.utils.accessory_filter import wants_accessory
    keep_acc = wants_accessory(query)
    items = [
        it for it in items
        if is_appliance_category(it)
        and (keep_acc or not is_accessory_category(it))
        and in_category(it, category)
    ]

    # 다나와 상품명은 "브랜드+모델명" 위주라 네이버 쇼핑 제목과 달리 카테고리 단어
    # ("냉장고" 등)가 안 들어있는 경우가 대부분 — 네이버처럼 제목에 가전 키워드가
    # 있는지로 걸러내면 카테고리 없이 호출할 때 결과가 전부 사라진다. 그래서 카테고리
    # 룰이 있을 때만 must/block 필터를 적용하고, 없을 때는 렌탈 제외 정도만 남긴다.
    rules = CATEGORY_RULES.get(category) if category else None
    if rules:
        safety = [
            it for it in items
            if not any(kw in it["title"] for kw in rules["block"])
            and (it["price"] == 0 or it["price"] >= rules["min_price"])
        ]
        # 다나와 상품명은 "브랜드+모델명" 위주라 "AR50F10D13HS"처럼 실제로는 해당
        # 카테고리 상품인데도 제목에 카테고리 단어("에어컨" 등)가 전혀 없는 경우가
        # 흔하다 — 예전엔 이런 상품을 통째로 걸러냈더니(must_ok만 남기기) 특정 가격대
        # (예: 50~80만원 삼성 에어컨)가 통째로 사라지는 문제가 있었다. 가격 있고
        # must 키워드까지 포함한 상품을 "더 믿을만한 진짜 상품"으로 앞쪽에 정렬만 하고,
        # 키워드 없는 상품도 안전 필터(block/min_price)를 통과했다면 그대로 남긴다 —
        # 가격 0원 부속품이 앞서 선택되던 문제(및 /api/best-price 등)는 그대로 방지된다.
        def _has_must(it):
            return it["price"] > 0 and any(kw in it["title"] for kw in rules["must"])
        safety.sort(key=lambda it: not _has_must(it))
        items = safety

    if sort == "asc":
        items.sort(key=lambda x: x["price"] if x["price"] > 0 else 10**9)
    elif sort == "dsc":
        items.sort(key=lambda x: x["price"], reverse=True)

    return items


# 다음 에누리 페이지를 이어 받을 때 쓰는 시간 (사용자 검색 제한 20초 안에 끝나도록)
_MORE_PAGES_BUDGET = 12.0


async def danawa_search_products(
    query: str,
    page: int = 1,
    display: int = 15,
    sort: str = "sim",
    category: str | None = None,
) -> dict:
    """네이버 쇼핑 검색(shop.json)이 막혀 있는 동안 다나와 통합검색을 긁어 동일한 응답 형태로 반환
    (다나와가 막히면 에누리 → 저장된 정보 순서로 대신한다 · _fetch_items_or_stored).
    다나와는 검색 결과를 한 페이지에 최대 40~50개 정도만 내려주므로, 여러 페이지를 합치는 대신
    한 번의 요청 결과 안에서 필터링·정렬·페이지네이션을 전부 처리한다."""
    q = _danawa_query(query)
    raw, stored_at = await _fetch_items_or_stored(q)
    if stored_at and not live_fetch_on():
        # 가격 이력에서 찾은 상품은 저장된 가격이 뒷날짜로 다시 쌓인 줄일 수 있다 → 실제로 가져온 마지막 시각을 넘지 않게
        from app.services.live_price import last_price_at
        try:
            if (at := await last_price_at()):
                stored_at = min(stored_at, datetime.fromisoformat(at).timestamp())
        except Exception as e:
            print(f"[danawa] 마지막 가격 시각 확인 실패: {type(e).__name__}: {e}")
    items = _filter_sort(raw, query, category, sort)

    # 에누리 결과면 1페이지(40개)만 받아 둔 상태다 — 사용자가 목록을 넘겨 모자라면 그때 다음 페이지를 이어 받는다
    more_available = False
    from app.services import enuri_search as enuri
    if not stored_at and raw and enuri.is_enuri_id(raw[0].get("id")):
        need = page * display
        started = time.monotonic()
        seen = {it["id"] for it in raw}
        while len(items) < need and time.monotonic() - started < _MORE_PAGES_BUDGET:
            more = await enuri.fetch_next_page(q, background=background_fetch.get())
            if not more:
                break
            raw = list(raw) + [it for it in more if it["id"] not in seen]
            seen.update(it["id"] for it in more)
            items = _filter_sort(raw, query, category, sort)
        loaded, last = enuri.loaded_pages(q)
        more_available = loaded < last and enuri.can_fetch_more()
        if more_available and loaded:
            # 아직 안 받은 페이지가 있으면 받은 비율로 전체 개수를 어림한다 (화면의 페이지 번호용 · 넘기면 실제로 받는다)
            estimated = len(items) * last // loaded
            total_hint = max(len(items), estimated)
        else:
            total_hint = len(items)
    else:
        total_hint = len(items)

    start = (page - 1) * display
    page_items = items[start:start + display]

    result = {"items": page_items, "total": total_hint, "page": page, "display": display}
    if more_available:
        result["more_available"] = True
    if stored_at:
        # 화면에서 "다나와에서 못 받아와 ○월 ○일에 저장된 정보예요"를 보여 줄 수 있게 알려 준다 (점검 · 403 차단 모두)
        result["stale"] = True
        result["stale_at"] = datetime.fromtimestamp(stored_at, timezone(timedelta(hours=9))).isoformat(timespec="minutes")
        # 제품 상세 · 비교로 넘어가도 언제 가격인지 알 수 있게 상품마다 붙인다
        result["items"] = [{**it, "priceAt": result["stale_at"]} for it in page_items]
    return result


_LIVE_PRICE_RE = re.compile(r'og:description"\s*content="최저가\s*([0-9,]+)원')
_LIVE_PRICE_CACHE: dict[str, tuple[float, int]] = {}
_LIVE_PRICE_TTL = 600  # 10분 — 검색결과에 박힌 가격(schema.org lowPrice)은 다나와 자체
# 캐시가 갱신 주기가 있어 상세페이지에 실제로 표시되는 "최저가"(og:description)보다
# 꽤 뒤처질 수 있다 — 상품 상세 조회처럼 정확도가 중요한 곳은 이 값을 대신 쓴다.


async def get_danawa_live_price(pcode: str) -> int | None:
    """다나와 상품 상세페이지(prod.danawa.com)의 og:description에 박힌 "최저가 N원"을
    읽어온다 — 검색결과 페이지에 있는 값보다 실제 화면에 보이는 최저가에 더 가깝다."""
    if not pcode:
        return None
    from app.services.enuri_search import is_enuri_id, get_enuri_live_price
    if is_enuri_id(pcode):
        return await get_enuri_live_price(pcode)
    if not str(pcode).isdigit() or danawa_blocked("info"):
        return None

    cached = _LIVE_PRICE_CACHE.get(pcode)
    if cached and time.time() - cached[0] < _LIVE_PRICE_TTL:
        return cached[1]

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                "https://prod.danawa.com/info/",
                params={"pcode": pcode},
                headers=_DANAWA_HEADERS,
            )
        if resp.status_code in _BLOCK_STATUSES:
            _mark_blocked("info", f"HTTP {resp.status_code}")
            return None
        m = _LIVE_PRICE_RE.search(resp.text)
        if not m:
            return None
        price = int(m.group(1).replace(",", ""))
        _LIVE_PRICE_CACHE[pcode] = (time.time(), price)
        return price
    except Exception:
        return None
