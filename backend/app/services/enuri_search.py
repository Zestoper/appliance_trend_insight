"""다나와가 막혔을 때 쓰는 에누리 가격비교 검색 (2026-12 다나와가 서버 요청을 403으로 막기 시작해서 추가).

- price.enuri.com/search 페이지 안에 상품 목록 JSON(initProductList)이 함께 실려 와서 화면을 긁지 않고 그 데이터만 읽는다.
- robots.txt: 검색 페이지는 허용 · /api/ 는 금지 · Crawl-delay 1 → /api/ 는 쓰지 않고 요청 사이를 1초 넘게 띄운다.
- 결과는 다나와 검색(_item_from_json)과 같은 모양으로 돌려준다. 상품번호는 다나와 번호와 섞이지 않게 "enuri:" 를 붙인다
  (가격 기록 · 매일 수집은 숫자만 있는 다나와 번호만 대상으로 하므로 에누리 상품이 섞여 들어가지 않는다).
- 가격비교 묶음 상품(type=model)만 쓴다. 쇼핑몰 단일 상품(type=normal)은 번호가 0이라 쓰지 않는다.
"""
import asyncio
import json
import re
import time

import httpx

ENURI_PREFIX = "enuri:"
ENURI_MALL_NAME = "에누리 최저가비교"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
}
_RENTAL_KW = ["렌탈", "월렌탈", "렌탈료", "리스", "렌트", "월정액", "구독"]

_CACHE: dict[str, tuple[float, list[dict]]] = {}
_CACHE_TTL = 1800   # 30분
_CACHE_MAX = 200

# 에누리 페이지도 1.7MB라 사용자 요청 · 뒤에서 도는 작업 각각 한 번에 하나만 받는다 (메모리 · 상대 서버 부담)
_SEM = asyncio.Semaphore(1)
_BG_SEM = asyncio.Semaphore(1)
# robots.txt Crawl-delay 1 — 두 줄을 합쳐서도 요청 시작 간격을 1초 넘게 둔다
_PACE_LOCK = asyncio.Lock()
_MIN_INTERVAL = 1.1
_last_request_at = 0.0

# 에누리도 막히면 10분 동안 다시 부르지 않고 바로 저장된 정보로 넘어간다
_BLOCK_TTL = 600
_blocked_at = 0.0


class EnuriUnavailable(RuntimeError):
    """에누리가 차단 · 점검 등으로 검색 페이지가 아닌 응답을 줬을 때."""


def is_enuri_id(pid: str | None) -> bool:
    return str(pid or "").startswith(ENURI_PREFIX)


def enuri_blocked() -> bool:
    return time.time() - _blocked_at < _BLOCK_TTL


def _mark_blocked(reason: str) -> None:
    global _blocked_at
    _blocked_at = time.time()
    print(f"[enuri] 10분 동안 쉼: {reason}")


async def _pace() -> None:
    global _last_request_at
    async with _PACE_LOCK:
        wait = _last_request_at + _MIN_INTERVAL - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request_at = time.time()


_NEXT_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_TAG_RE = re.compile(r"<[^>]+>")
_KEY = '"initProductList":'


def _clean(text) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub("", str(text or ""))).strip()


def _extract_product_list(html: str) -> dict | None:
    """Next.js 데이터 조각에서 initProductList 객체만 꺼낸다 (다나와 _extract_products_json 과 같은 방식 —
    전체 조각을 다 풀면 메모리를 많이 써서 그 조각부터 필요한 만큼만 푼다). 결과 0개 페이지면 None."""
    pos = html.find('\\"initProductList\\":')
    if pos == -1:
        return None
    start = html.rfind("self.__next_f.push([1,", 0, pos)
    if start == -1:
        return None
    buf = ""
    for i, m in enumerate(_NEXT_PUSH_RE.finditer(html, start)):
        if i >= 20:
            break
        try:
            buf += json.loads(m.group(1))
        except ValueError:
            continue
        k = buf.find(_KEY)
        if k == -1:
            continue
        if k:
            buf = buf[k:]
        try:
            obj, _ = json.JSONDecoder().raw_decode(buf, len(_KEY))
        except ValueError:
            continue   # 객체가 다음 조각까지 이어진다
        return obj if isinstance(obj, dict) else None
    return None


def _release_ym(v) -> str | None:
    """"등록일 2025.06" → "2025-06" """
    m = re.search(r"(\d{4})\.(\d{1,2})", str(v or ""))
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m else None


def _item(p: dict) -> dict | None:
    if p.get("type") != "model" or p.get("isRental") or p.get("isSoldOut"):
        return None
    pid = str(p.get("id") or "")
    title = _clean(p.get("name"))
    if not pid.isdigit() or pid == "0" or not title:
        return None
    price = int(((p.get("priceInfo") or {}).get("price")) or 0)
    image = (p.get("thumbnail") or {}).get("imageUrl") or ""
    if image.startswith("//"):
        image = "https:" + image
    rating = p.get("rating") or {}
    try:
        score = float(rating.get("ratingValue") or 0)
    except (TypeError, ValueError):
        score = 0.0
    link = p.get("link") or f"/catalog/{pid}"
    if link.startswith("/"):
        link = "https://price.enuri.com" + link
    cats = (p.get("category") or {}).get("fullPath") or []
    return {
        "id":          ENURI_PREFIX + pid,
        "title":       title,
        # 에누리 데이터에는 제조사 칸이 없다 — 상품명 맨 앞이 제조사다 ("LG전자 디오스 …" · "삼성전자 AR06D…")
        "brand":       title.split()[0],
        "price":       price,
        "image":       image,
        "link":        link,
        "mallName":    ENURI_MALL_NAME,
        "reviewCount": int(rating.get("reviewCount") or 0),
        "reviewScore": score,
        "release":     _release_ym(p.get("regDate")),
        # 에누리 카테고리 (예: ["냉장고", "양문형 냉장고"]) — 다나와 카테고리 필터(danawa_category)가 그대로 쓴다
        "categories":  [_clean(c) for c in cats if isinstance(c, str)],
        "sellerCount": int(p.get("mallCount") or 0),
    }


def parse_search_html(html: str) -> list[dict]:
    data = _extract_product_list(html)
    if not data:
        return []
    items = [it for it in (_item(p) for p in (data.get("items") or []) if isinstance(p, dict)) if it]
    return [it for it in items if not any(kw in it["title"] for kw in _RENTAL_KW)]


def _check_page(resp) -> None:
    if resp.status_code in (403, 418, 429):
        raise EnuriUnavailable(f"에누리 {resp.status_code}")
    resp.raise_for_status()
    host = resp.url.host or ""
    if host != "price.enuri.com" or not resp.url.path.startswith("/search"):
        raise EnuriUnavailable(f"에누리 검색이 다른 페이지로 넘어감: {resp.url}")
    # 정상 검색 페이지는 결과가 0개여도 100KB가 넘는다 — 몇 KB짜리면 차단 · 공지 페이지다
    if len(resp.text) < 20000:
        raise EnuriUnavailable(f"에누리 응답이 검색 페이지가 아님: len={len(resp.text)}")


async def enuri_search_items(query: str, background: bool = False) -> list[dict]:
    """에누리 검색 결과 (첫 페이지 · 최대 40개). 막혀 있으면 EnuriUnavailable."""
    query = (query or "").strip()
    cached = _CACHE.get(query)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]
    if enuri_blocked():
        raise EnuriUnavailable("에누리 최근 차단으로 잠시 쉬는 중")

    async with (_BG_SEM if background else _SEM):
        cached = _CACHE.get(query)
        if cached and time.time() - cached[0] < _CACHE_TTL:
            return cached[1]
        await _pace()
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.get("https://price.enuri.com/search", params={"keyword": query}, headers=_HEADERS)
            _check_page(resp)
        except EnuriUnavailable as e:
            _mark_blocked(str(e))
            raise
        items = await asyncio.to_thread(parse_search_html, resp.text)
        del resp

    if not items:
        print(f"[enuri] '{query}' 검색 결과 0개 (캐시하지 않음)")
        return items
    if len(_CACHE) >= _CACHE_MAX:
        del _CACHE[min(_CACHE, key=lambda k: _CACHE[k][0])]
    _CACHE[query] = (time.time(), items)
    print(f"[enuri] '{query}' 다나와 대신 에누리에서 {len(items)}개")
    return items


_LIVE_PRICE_RE = re.compile(r'og:description"\s*content="최저가\s*([0-9,]+)원')
_LIVE_PRICE_CACHE: dict[str, tuple[float, int]] = {}
_LIVE_PRICE_TTL = 600


async def get_enuri_live_price(pid: str) -> int | None:
    """에누리 상품 페이지(/catalog/번호)의 og:description "최저가 N원" — 다나와 get_danawa_live_price 와 같은 용도."""
    cid = str(pid or "").removeprefix(ENURI_PREFIX)
    if not cid.isdigit() or enuri_blocked():
        return None
    cached = _LIVE_PRICE_CACHE.get(cid)
    if cached and time.time() - cached[0] < _LIVE_PRICE_TTL:
        return cached[1]
    try:
        async with _SEM:
            await _pace()
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.get(f"https://price.enuri.com/catalog/{cid}", headers=_HEADERS)
        if resp.status_code in (403, 418, 429):
            _mark_blocked(f"상품 페이지 {resp.status_code}")
            return None
        m = _LIVE_PRICE_RE.search(resp.text)
        if not m:
            return None
        price = int(m.group(1).replace(",", ""))
        _LIVE_PRICE_CACHE[cid] = (time.time(), price)
        return price
    except Exception:
        return None
