"""다나와가 막혔을 때 쓰는 에누리 가격비교 검색 (2026-12 다나와가 서버 요청을 403으로 막기 시작해서 추가).

- price.enuri.com/search 페이지 안에 상품 목록 JSON(initProductList)이 함께 실려 와서 화면을 긁지 않고 그 데이터만 읽는다.
- robots.txt: 검색 페이지는 허용 · /api/ 는 금지 · Crawl-delay 1 → /api/ 는 쓰지 않고 요청 사이를 1초 넘게 띄운다.
- 결과는 다나와 검색(_item_from_json)과 같은 모양으로 돌려준다. 상품번호는 다나와 번호와 섞이지 않게 "enuri:" 를 붙인다
  (가격 기록 · 매일 수집은 숫자만 있는 다나와 번호만 대상으로 하므로 에누리 상품이 섞여 들어가지 않는다).
- 가격비교 묶음 상품(type=model)만 쓴다. 쇼핑몰 단일 상품(type=normal)은 번호가 0이라 쓰지 않는다.
- 검색 한 페이지가 40개다. 처음엔 1페이지만 받고 사용자가 목록을 넘기면 그때 다음 페이지를 받는다 (최대 MAX_PAGES).
  뒤에서 미리 만드는 작업(트렌드 등)은 처음부터 BACKGROUND_PAGES만큼 받는다.
  에누리에 부담을 주지 않도록 하루 요청 수를 DAILY_LIMIT으로 묶는다 (넘으면 1페이지까지만).
"""
import asyncio
import json
import re
import time

import httpx

from app.services.live_price import live_fetch_on

ENURI_PREFIX = "enuri:"
ENURI_MALL_NAME = "에누리 최저가비교"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
}
_RENTAL_KW = ["렌탈", "월렌탈", "렌탈료", "리스", "렌트", "월정액", "구독"]

MAX_PAGES = 10          # 검색 하나에서 넘겨 볼 수 있는 최대 페이지 (40개 × 10 = 400개)
BACKGROUND_PAGES = 3    # 트렌드 등 뒤에서 미리 받을 때 (120개)
DAILY_LIMIT = 2000      # 하루 에누리 요청 상한 — 넘으면 그날은 1페이지(새 검색)만

# (검색어, 페이지) → (받은 시각, 상품, 에누리 전체 페이지 수)
_CACHE: dict[tuple[str, int], tuple[float, list[dict], int]] = {}
_CACHE_TTL = 1800   # 30분
_CACHE_MAX = 600

_daily = {"day": "", "count": 0}
_fetched = {"pages": 0}   # 에누리에서 실제로 받아 온 페이지 수 (캐시에서 꺼낸 건 빼고) — 로그를 받아 왔을 때만 남기려고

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


class EnuriDailyLimit(EnuriUnavailable):
    """오늘 에누리 요청 상한(DAILY_LIMIT)을 넘어 다음 페이지를 받지 않을 때."""


def _today() -> str:
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")


def _count_request(page: int) -> None:
    """요청 한 번을 센다. 상한을 넘었으면 2페이지부터는 막는다 (새 검색 1페이지는 계속 허용)."""
    day = _today()
    if _daily["day"] != day:
        _daily["day"], _daily["count"] = day, 0
    if page > 1 and _daily["count"] >= DAILY_LIMIT:
        raise EnuriDailyLimit(f"오늘 에누리 요청 {DAILY_LIMIT}번을 넘어 다음 페이지는 받지 않음")
    _daily["count"] += 1


def is_enuri_id(pid: str | None) -> bool:
    return str(pid or "").startswith(ENURI_PREFIX)


def enuri_blocked() -> bool:
    if not live_fetch_on():
        return True
    return time.time() - _blocked_at < _BLOCK_TTL


def _mark_blocked(reason: str) -> None:
    global _blocked_at
    if not enuri_blocked():   # 이미 쉬는 중이면 다시 남기지 않는다
        print(f"[enuri] 10분 동안 쉼: {reason}")
    _blocked_at = time.time()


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


# 색 이름에 들어가는 낱말 — 에누리 사양 중 "색상=" 칸이 없는 상품은 "=베이지"처럼 이름 없이 색만 적혀 있다
_COLOR_WORDS = re.compile(
    r"(화이트|블랙|베이지|실버|그레이|차콜|네이비|그린|핑크|민트|브라운|골드|크림|레드|블루|아이보리|"
    r"샌드|티타늄|버건디|라벤더|오렌지|옐로|코랄|스카이|퍼플|카키|올리브)"
)
_CAPACITY_RE = re.compile(r"^[0-9]+(\.[0-9]+)?\s*(L|kg|인용|인치|평형|평|cm|W)$", re.I)


def _raws(values) -> list[str]:
    return [_clean(v.get("raw")) for v in values or [] if isinstance(v, dict) and _clean(v.get("raw"))]


def _label_value(v: dict) -> tuple[str, str]:
    """{"label": {"raw": "총용량"}, "values": [{"raw": "870L"}]} → ("총용량", "870L") · {"raw": "4도어"} → ("", "4도어")"""
    if "values" in v:
        return _clean((v.get("label") or {}).get("raw")), "/".join(_raws(v.get("values")))
    return "", _clean(v.get("raw"))


def parse_specs(specs) -> dict | None:
    """에누리 검색 결과의 사양(specs)을 화면에서 쓰는 모양으로 정리한다. 에누리가 준 값만 쓴다.

    앞쪽(묶음 이름 없음)은 핵심 사양 — 이름 없는 값(["김치냉장고"] ["4도어"]) 또는 이름 있는 값({"label": "총용량", "values": ["870L"]})
    뒤쪽은 묶음 — {"groupName": "편의", "values": [{"label": {"raw": "크기(가로x세로x깊이)"}, "values": [...]}, {"raw": "베이지"}, …]}
    """
    if not isinstance(specs, list):
        return None
    head: list[tuple[str, str]] = []      # (이름, 값) — 이름 없는 값은 ""
    groups: list[dict] = []
    colors: list[str] = []
    size = energy = capacity = finish = None

    def note(label: str, val: str) -> None:
        nonlocal size, energy, capacity, finish
        if label == "색상" or (not label and len(val) <= 14 and _COLOR_WORDS.search(val)):
            colors.extend(c for c in val.split("/") if c and c not in colors)
        elif "크기" in label and not size:
            size = val
        elif label in ("에너지", "에너지효율", "소비효율") and not energy:
            energy = val
        elif label in ("총용량", "용량", "세탁용량", "건조용량", "세탁", "건조") and not capacity:
            capacity = val
        elif label == "재질" and not finish:
            finish = val

    for g in specs:
        if not isinstance(g, dict):
            continue
        if not g.get("groupName"):
            if "label" in g:
                pair = _label_value(g)
                if pair[1]:
                    head.append(pair)
                    note(*pair)
            else:
                for raw in _raws(g.get("values")):
                    head.append(("", raw))
                    note("", raw)
            continue
        rows, features = [], []
        for v in g.get("values") or []:
            if not isinstance(v, dict):
                continue
            label, val = _label_value(v)
            if not val:
                continue
            (rows.append([label, val]) if label else features.append(val))
            note(label, val)
        groups.append({"name": _clean(g.get("groupName")), "rows": rows, "features": features})
    if not head and not groups:
        return None

    plain = [v for k, v in head if not k]
    kind = plain[0] if plain else None
    if not capacity:
        capacity = next((v for v in plain[1:] if _CAPACITY_RE.match(v.replace(" ", ""))), None)
    if not energy:
        energy = next((v for v in plain if "등급" in v), None)
    # 형태: 에너지 등급 앞에 오는 이름 없는 값 (스탠드형 · 4도어(4룸) · 인버터DD모터) — 그 뒤 이름 없는 값은 기능
    types, extra = [], []
    seen_energy = False
    for k, v in head[1:] if head and not head[0][0] else head:
        if k or v in (capacity, kind) or v in colors:
            continue
        if v == energy:
            seen_energy = True
            continue
        (extra if seen_energy or len(types) >= 3 else types).append(v)
    main_rows = [[k, v] for k, v in head if k and k not in ("색상",) and v not in (capacity,)]
    if main_rows or extra:
        groups.insert(0, {"name": "주요 사양", "rows": main_rows, "features": extra})
    return {
        "kind": kind,            # 에누리 분류 (김치냉장고 · 양문형냉장고 · 일반세탁기 · 드럼세탁기 …)
        "types": types,          # 형태 (스탠드형 · 4도어 · 인버터DD모터 …)
        "capacity": capacity,    # 870L · 21kg · 65인치 …
        "energy": energy,        # 1등급 · 세탁:2등급
        "size": size,            # 835x1860x838mm
        "colors": colors,        # ["베이지"] — 에누리에 적힌 색만
        "finish": finish,        # 재질 (미스트(무광글라스) · 코타(메탈)) — 색 정보가 없을 때 대신 보여 준다
        "groups": groups,
    }


def _highlights(p: dict) -> list[dict]:
    """에누리 AI 리뷰 요약의 키워드 ("대용량" · positive) — 실제 구매 후기에서 뽑힌 것"""
    out = []
    for h in ((p.get("aiReview") or {}).get("highlights") or []):
        if isinstance(h, dict) and _clean(h.get("label")):
            out.append({"label": _clean(h.get("label")), "sentiment": h.get("sentiment") or ""})
    return out[:6]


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
        "description": _clean(p.get("description")) or None,
        "specs":       parse_specs(p.get("specs")),
        "highlights":  _highlights(p),
    }


def parse_search_page(html: str) -> tuple[list[dict], int]:
    """(상품 목록, 에누리 전체 페이지 수)"""
    data = _extract_product_list(html)
    if not data:
        return [], 0
    items = [it for it in (_item(p) for p in (data.get("items") or []) if isinstance(p, dict)) if it]
    try:
        total_pages = int(data.get("totalPages") or 1)
    except (TypeError, ValueError):
        total_pages = 1
    return [it for it in items if not any(kw in it["title"] for kw in _RENTAL_KW)], total_pages


def parse_search_html(html: str) -> list[dict]:
    return parse_search_page(html)[0]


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


def _cached(query: str, page: int):
    c = _CACHE.get((query, page))
    if c and time.time() - c[0] < _CACHE_TTL:
        return c
    return None


async def _fetch_page(query: str, page: int, background: bool) -> tuple[list[dict], int]:
    """에누리 검색 한 페이지 (상품, 전체 페이지 수). 막혀 있으면 EnuriUnavailable."""
    c = _cached(query, page)
    if c:
        return c[1], c[2]
    if enuri_blocked():
        raise EnuriUnavailable("에누리 최근 차단으로 잠시 쉬는 중")

    async with (_BG_SEM if background else _SEM):
        c = _cached(query, page)   # 기다리는 동안 다른 요청이 받아 왔으면 그걸 쓴다
        if c:
            return c[1], c[2]
        _count_request(page)
        await _pace()
        params = {"keyword": query}
        if page > 1:
            params["page"] = page
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.get("https://price.enuri.com/search", params=params, headers=_HEADERS)
            _check_page(resp)
        except EnuriUnavailable as e:
            _mark_blocked(str(e))
            raise
        items, total_pages = await asyncio.to_thread(parse_search_page, resp.text)
        del resp
        _fetched["pages"] += 1

    if items:   # 빈 결과는 저장하지 않는다 (한 번 잘못 0개가 나오면 30분 동안 0개만 보이던 다나와 때 문제)
        if len(_CACHE) >= _CACHE_MAX:
            del _CACHE[min(_CACHE, key=lambda k: _CACHE[k][0])]
        _CACHE[(query, page)] = (time.time(), items, total_pages)
    return items, total_pages


def loaded_pages(query: str) -> tuple[int, int]:
    """(1페이지부터 이어서 받아 둔 페이지 수, 받을 수 있는 마지막 페이지 = min(에누리 전체, MAX_PAGES))"""
    query = (query or "").strip()
    n, last = 0, 0
    while n < MAX_PAGES:
        c = _cached(query, n + 1)
        if not c:
            break
        n += 1
        last = min(c[2], MAX_PAGES)
    return n, last


def can_fetch_more() -> bool:
    """다음 페이지를 더 받을 수 있는 상태인지 (차단 중이거나 오늘 상한을 넘었으면 False)."""
    if enuri_blocked():
        return False
    return not (_daily["day"] == _today() and _daily["count"] >= DAILY_LIMIT)


async def fetch_next_page(query: str, background: bool = False) -> list[dict] | None:
    """받아 둔 다음 페이지를 하나 더 받는다. 더 받을 게 없거나 막혔거나 하루 상한이면 None."""
    query = (query or "").strip()
    n, last = loaded_pages(query)
    if n == 0 or n >= last:
        return None
    try:
        items, _ = await _fetch_page(query, n + 1, background)
    except Exception as e:
        print(f"[enuri] '{query}' {n + 1}페이지 못 받음: {type(e).__name__} {e}")
        return None
    if items:
        print(f"[enuri] '{query}' {n + 1}페이지 이어 받음 ({len(items)}개)")
    return items or None


async def enuri_search_items(query: str, background: bool = False, pages: int | None = None) -> list[dict]:
    """에누리 검색 결과 (1페이지부터 pages페이지까지 · 같은 상품은 한 번만). 1페이지가 막히면 EnuriUnavailable.
    pages를 안 주면 사용자 요청은 1페이지 · 뒤에서 도는 작업은 BACKGROUND_PAGES."""
    query = (query or "").strip()
    pages = pages or (BACKGROUND_PAGES if background else 1)
    # 이미 받아 둔 페이지(누가 목록을 넘겨 받아 둔 것)는 요청 없이 같이 돌려준다
    pages = min(max(pages, loaded_pages(query)[0]), MAX_PAGES)
    items: list[dict] = []
    seen: set[str] = set()
    fetched_before = _fetched["pages"]
    for page in range(1, pages + 1):
        try:
            got, total_pages = await _fetch_page(query, page, background)
        except Exception as e:
            if page == 1:
                raise
            print(f"[enuri] '{query}' {page}페이지 못 받음: {type(e).__name__} {e}")
            break
        for it in got:
            if it["id"] not in seen:
                seen.add(it["id"])
                items.append(it)
        if not got or page >= total_pages:
            break
    new_pages = _fetched["pages"] - fetched_before
    if new_pages:   # 캐시에서만 꺼냈으면 남기지 않는다
        if items:
            print(f"[enuri] '{query}' 다나와 대신 에누리에서 {len(items)}개 (새로 받은 페이지 {new_pages})")
        else:
            print(f"[enuri] '{query}' 검색 결과 0개 (캐시하지 않음)")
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
            _count_request(1)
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
