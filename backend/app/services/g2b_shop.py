"""조달청 나라장터쇼핑몰에 등록된 가전 — 제품 이름 · 사진 · 규격 · 공공기관 계약 가격.

- 다나와 · 에누리 요청을 꺼 둔 동안에도 새 제품과 사진을 실제 자료로 보여 주려고 쓴다
  (공공데이터포털 15129471 · 이용허락범위 제한 없음).
- 가격은 공공기관이 조달청 계약으로 사는 단가다. 최저가 · 가격 이력 · 가격 알림에 섞이지 않도록
  상품 검색(/api/naver/products)과 따로 두고 상품마다 priceKind="contract"를 붙인다.
- 등록 내역은 한 번에 1년까지만 조회된다 → 1년씩 나눠 받는다 (계약은 길어야 3년 남짓이라 4번이면 된다).
- 업소용 · 산업용 · 부품과 브랜드를 알 수 없는 제조 공장 이름만 적힌 제품은 뺀다.
"""
import asyncio
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone

import httpx

from app.config import _CATEGORY_MAP, G2B_API_KEY

logger = logging.getLogger(__name__)

API_URL = "https://apis.data.go.kr/1230000/at/ShoppingMallPrdctInfoService/getShoppingMallPrdctInfoList"
CACHE_KEY = "g2b:products:v1"
ID_PREFIX = "g2b:"
MALL_NAME = "조달청 나라장터쇼핑몰"
YEARS = 4
ROWS = 500
MAX_PAGES = 6
_PAUSE = 0.3          # 요청 사이 쉬는 시간(초)
_MEM_TTL = 1800
_KST = timezone(timedelta(hours=9))

# 조달청 세부품명 → 우리 품목 (진공청소기는 형태에 따라 로봇청소기 · 청소기로 나뉜다)
TARGETS = {
    "냉장고": "냉장고", "김치냉장고": "냉장고", "가정용세탁기": "세탁기", "세탁물건조기": "건조기",
    "텔레비전": "TV", "냉방기": "에어컨", "냉난방기": "에어컨", "공기청정기": "공기청정기",
    "제습기": "제습기", "선풍기": "선풍기", "진공청소기": "청소기", "전기밥솥": "전기밥솥",
    "가정용전자레인지": "전자레인지", "가정용전기레인지": "전기레인지", "가정용식기세척기": "식기세척기",
}

# 제조사 칸에 적힌 이름 → 화면에 보여 줄 브랜드 (앞에서부터 먼저 맞는 것 · 소문자로 비교)
_BRANDS = [
    ("삼성전자", "삼성전자"), ("samsung", "삼성전자"), ("엘지전자", "LG전자"), ("쿠쿠", "쿠쿠"), ("쿠첸", "쿠첸"),
    ("위니아딤채", "위니아"), ("캐리어", "캐리어"), ("carrier", "캐리어"), ("dyson", "다이슨"), ("roborock", "로보락"),
    ("midea", "미디어"), ("little swan", "미디어"), ("haier", "하이얼"), ("하이얼", "하이얼"), ("그룹세브", "테팔"),
    ("electrolux", "일렉트로룩스"), ("교원", "교원"),
]
_ORIGIN = {
    "CN": "중국", "VN": "베트남", "TH": "태국", "ID": "인도네시아", "MY": "말레이시아", "DE": "독일", "IT": "이탈리아",
    "JP": "일본", "US": "미국", "PL": "폴란드", "TR": "튀르키예", "MX": "멕시코", "IN": "인도", "TW": "대만",
    "HU": "헝가리", "CZ": "체코", "FR": "프랑스", "ES": "스페인", "GB": "영국", "SI": "슬로베니아",
}
# 이동식 에어컨은 산업 현장용이 대부분이다 — 산업용 제습기 · 냉방기를 만드는 회사 제품은 작은 것도 뺀다
_INDUSTRIAL_MAKERS = ("가야", "나우이엘", "대성하이원", "신지남전자", "제이에스이엔지", "성현시스템", "이파람", "정민")
# 식당 · 급식실용 냉장고를 만드는 회사 (세워 두는 500L짜리가 용량만으로는 집에서 쓰는 냉장고와 구분되지 않는다)
_KITCHEN_MAKERS = ("블루닉스", "스타리온", "부성에베레스트")
_TV_INCHES = (24, 27, 32, 40, 43, 48, 49, 50, 55, 58, 60, 65, 70, 75, 77, 83, 85, 86, 98, 100, 115)
_BIG_BRANDS = {"삼성전자": 0, "LG전자": 1}      # 기본 순서에서 먼저 보여 줄 브랜드

_mem: tuple[float, dict] | None = None


class G2bError(RuntimeError):
    """조달청이 오류를 돌려줬을 때. 요청 주소에는 인증키가 들어 있으므로 메시지에 넣지 않는다."""


# ── 받은 줄 하나 → 우리 상품 모양 ─────────────────────────────────

def parse_spec(text: str | None) -> dict | None:
    """"가정용세탁기, 엘지전자, (VN)FG24KN, 세탁24kg" → 제조사 · 원산지 · 모델명 · 나머지 규격."""
    parts = [p.strip() for p in (text or "").split(", ")]
    if len(parts) < 3 or not parts[2]:
        return None
    m = re.match(r"\(([A-Z]{2})\)\s*(.+)", parts[2])
    return {
        "maker": parts[1].replace("(주문자상표부착)", "").strip(),
        "origin": _ORIGIN.get(m.group(1), m.group(1)) if m else None,
        "model": (m.group(2) if m else parts[2]).strip(),
        "details": [p for p in parts[3:] if p],
    }


def brand_of(maker: str, corp: str) -> str | None:
    """화면에 보여 줄 브랜드. 해외 공장 이름만 있어 무슨 브랜드인지 모르면 None."""
    for name in (maker, corp):
        low = name.lower()
        hit = next((brand for kw, brand in _BRANDS if kw in low), None)
        if hit:
            return hit
        if re.search(r"[가-힣]", name):
            return re.sub(r"주식회사|유한회사|\(주\)|㈜", "", name).strip() or None
        # 공장 이름만 적힌 제품은 계약 업체가 브랜드 회사일 때만 그 이름을 쓴다 (예: Topim이 만든 쿠쿠 밥솥)
        if name is maker and not any(kw in corp.lower() for kw, _ in _BRANDS):
            return None
    return None


def tv_inches(cm: float, model: str) -> int | None:
    """화면 대각선 길이(cm) → 인치. 제조사마다 실제 길이가 조금 짧아서 모델명에 적힌 숫자를 먼저 믿는다."""
    near = [i for i in _TV_INCHES if abs(i * 2.54 - cm) <= 4.5]
    if not near:
        return None
    return next((i for i in near if re.search(rf"(?<!\d){i}", model)), min(near, key=lambda i: abs(i * 2.54 - cm)))


def classify(detail: str, maker: str, model: str, price: int, details: list[str]) -> dict | None:
    """집에서 쓰는 제품이면 품목 · 종류 · 용량 · 형태. 업소용 · 산업용 · 부품이면 None."""
    text = " ".join(details)
    if "(부품)" in text or detail not in TARGETS:
        return None

    def num(pattern: str) -> float | None:
        m = re.search(pattern, text)
        return float(m.group(1)) if m else None

    out = {"category": TARGETS[detail], "kind": None, "capacity": None,
           "types": [d for d in details if not re.search(r"\d", d)]}

    if detail in ("냉장고", "김치냉장고"):
        n = num(r"(\d+(?:\.\d+)?)\s*L")
        if not n or n > 1000 or price > 6_000_000 or maker.startswith(_KITCHEN_MAKERS):
            return None
        out.update(capacity=f"{n:g}L", kind="김치냉장고" if detail == "김치냉장고" else None)
    elif detail == "가정용세탁기":
        n = num(r"(\d+(?:\.\d+)?)\s*kg")
        if not n or price > 4_000_000:
            return None
        out["capacity"] = f"{n:g}kg"
    elif detail == "세탁물건조기":
        n = num(r"(\d+(?:\.\d+)?)\s*kg")
        if not n or n > 25 or price > 3_000_000:      # 같은 15kg이라도 업소용은 330만원부터다
            return None
        out["capacity"] = f"{n:g}kg"
    elif detail == "텔레비전":
        cm = num(r"(\d+(?:\.\d+)?)\s*cm")
        inch = tv_inches(cm, model) if cm else None
        if not inch or price / cm > 28_000:           # 병원 · 호텔용 특수 모델은 같은 크기보다 몇 배 비싸다
            return None
        out.update(capacity=f"{inch}인치", types=[d for d in details if "cm" not in d])
    elif detail in ("냉방기", "냉난방기"):
        kw = num(r"냉방\s*(\d+(?:\.\d+)?)") or num(r"(\d+(?:\.\d+)?)\s*kW")
        movable = "이동형" in out["types"]
        if not kw or kw > (3.6 if movable else 10) or (movable and maker.startswith(_INDUSTRIAL_MAKERS)):
            return None
        out["capacity"] = f"냉방 {kw:g}kW"
    elif detail == "공기청정기":
        n = num(r"(\d+(?:\.\d+)?)\s*㎡")
        if not n or n > 150 or price > 2_000_000:
            return None
        out["capacity"] = f"{n:g}㎡"
    elif detail == "제습기":
        n = num(r"(\d+(?:\.\d+)?)\s*L/d")
        if not n or n > 35:
            return None
        out["capacity"] = f"하루 {n:g}L"
    elif detail == "선풍기":
        n = num(r"(\d+(?:\.\d+)?)\s*cm")
        if not n or n > 45 or not {"스탠드형", "탁상형", "벽걸이형"} & set(out["types"]):
            return None
        out["capacity"] = f"{n:g}cm"
    elif detail == "진공청소기":
        if "로봇청소기" in out["types"]:
            out.update(category="로봇청소기", types=[])
        elif not any("핸디" in t or "스틱" in t for t in out["types"]):   # 바퀴형은 대부분 건물 청소용
            return None
    elif detail == "전기밥솥":
        n = num(r"(\d+)\s*인용")
        if not n or n > 12:
            return None
        out["capacity"] = f"{n:g}인용"
    elif detail == "가정용전자레인지":
        n = num(r"(\d+(?:\.\d+)?)\s*L")
        if not n:
            return None
        out["capacity"] = f"{n:g}L"
    elif detail == "가정용전기레인지":
        n = num(r"(\d+)\s*구")
        if not n:
            return None
        out["capacity"] = f"{n:g}구"
    elif detail == "가정용식기세척기":
        n = num(r"(\d+)\s*인용")
        if not n or price > 1_800_000:                # 급식실용 1인용 식판 세척기가 섞여 있다
            return None
        out["capacity"] = f"{n:g}인용"
    return out


def _day(v) -> str:
    return re.sub(r"\D", "", str(v or ""))[:8]


def _korean_day(ymd: str) -> str:
    return f"{ymd[:4]}년 {int(ymd[4:6])}월 {int(ymd[6:8])}일"


def to_item(row: dict, grades: dict[str, dict[str, int]] | None = None) -> dict | None:
    """조달청이 준 한 줄 → 다른 상품과 같은 모양. 집에서 쓰는 제품이 아니거나 필요한 값이 없으면 None."""
    detail = (row.get("dtilPrdctClsfcNoNm") or "").strip()
    spec = parse_spec(row.get("prdctSpecNm"))
    pid, price = str(row.get("prdctIdntNo") or ""), int(re.sub(r"\D", "", str(row.get("cntrctPrceAmt") or "")) or 0)
    if not spec or not pid or price <= 0:
        return None
    corp = (row.get("cntrctCorpNm") or "").strip()
    brand = brand_of(spec["maker"], corp)
    kind = classify(detail, spec["maker"], spec["model"], price, spec["details"])
    if not brand or not kind:
        return None

    category, model = kind["category"], spec["model"]
    m = re.search(r"에너지소비효율\s*(\d)등급", row.get("prodctCertList") or "")
    grade = int(m.group(1)) if m else (grades or {}).get(category, {}).get(model.upper())
    label = kind["kind"] or category
    size = kind["capacity"] if category == "TV" else None
    rows = [
        ["원산지", spec["origin"]],
        ["규격", " · ".join(spec["details"])],
        ["계약 업체", corp],
        ["계약 기간", f"{_korean_day(end)}까지" if len(end := _day(row.get("cntrctEndDate"))) == 8 else None],
        ["물품식별번호", pid],
    ]
    return {
        "id": f"{ID_PREFIX}{pid}",
        "title": " ".join(x for x in (brand, label, size, model) if x),
        "brand": brand,
        "model": model,
        "category": category,
        "price": price,
        "priceKind": "contract",
        "image": row.get("prdctImgUrl") or "",
        "link": "",
        "mallName": MALL_NAME,
        "reviewCount": 0,
        "reviewScore": 0.0,
        "categories": [category],
        "registered": _day(row.get("rgstDt")),
        "until": end,
        "specs": {
            "kind": kind["kind"],
            "types": kind["types"],
            "capacity": kind["capacity"],
            "energy": f"{grade}등급" if grade else None,
            "colors": [],
            "groups": [{"name": "조달청 등록 정보", "rows": [[k, v] for k, v in rows if v], "features": []}],
        },
    }


def to_items(rows: list[dict], grades: dict | None = None, today: str | None = None) -> list[dict]:
    """여러 줄 정리 — 계약이 끝난 것은 빼고 같은 모델을 여러 업체가 계약했으면 가장 싼 것만."""
    today = today or f"{datetime.now(_KST):%Y%m%d}"
    best: dict[tuple[str, str], dict] = {}
    for row in rows:
        item = to_item(row, grades)
        if not item or item["until"] < today:
            continue
        key = (item["category"], item["model"].upper())
        if key not in best or item["price"] < best[key]["price"]:
            best[key] = item
    return list(best.values())


# ── 받아서 저장하기 (하루 한 번) ──────────────────────────────────

async def _fetch_page(client: httpx.AsyncClient, detail: str, begin: date, end: date, page: int) -> tuple[list[dict], int]:
    r = await client.get(API_URL, params={
        "serviceKey": G2B_API_KEY, "type": "json", "inqryDiv": "1", "dtilPrdctClsfcNoNm": detail,
        "inqryBgnDate": f"{begin:%Y%m%d}", "inqryEndDate": f"{end:%Y%m%d}", "numOfRows": ROWS, "pageNo": page,
    })
    try:
        data = r.json()
    except ValueError:
        raise G2bError(f"HTTP {r.status_code} · JSON이 아닌 응답") from None
    if "response" not in data:      # 오류는 {"…ResponseError": {"header": {"resultCode": "07", …}}} 모양으로 온다
        head = (next(iter(data.values()), None) or {}) if isinstance(data, dict) else {}
        head = head.get("header") or head.get("cmmMsgHeader") or head
        raise G2bError(f"HTTP {r.status_code} · {head.get('resultCode') or head.get('returnReasonCode')} "
                       f"{head.get('resultMsg') or head.get('returnAuthMsg')}")
    body = data["response"].get("body") or {}
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
    return (items if isinstance(items, list) else [items]), int(body.get("totalCount") or 0)


async def fetch_rows(client: httpx.AsyncClient, detail: str, today: date) -> list[dict]:
    """세부품명 하나의 최근 4년 등록 내역. 이름이 비슷한 다른 품목(텔레비전받침대 등)은 뺀다."""
    rows, end = [], today
    for _ in range(YEARS):
        begin = end - timedelta(days=364)
        for page in range(1, MAX_PAGES + 1):
            got, total = await _fetch_page(client, detail, begin, end, page)
            rows += [r for r in got if (r.get("dtilPrdctClsfcNoNm") or "").strip() == detail]
            await asyncio.sleep(_PAUSE)
            if not got or page * ROWS >= total:
                break
        end = begin - timedelta(days=1)
    return rows


async def _energy_grades() -> dict[str, dict[str, int]]:
    """에너지공단 모델별 효율등급 (미리 받아 둔 것만 · 조달청 인증 칸에 등급이 없을 때 쓴다)."""
    from app.services.naver_cache import get_db_cache_stale
    from app.services.public_data import _KEMCO_CAT_PATH_MAP, KEMCO_CACHE_PREFIX
    out = {}
    for cat in _KEMCO_CAT_PATH_MAP:
        try:
            out[cat] = (await get_db_cache_stale(f"{KEMCO_CACHE_PREFIX}{cat}") or {}).get("map") or {}
        except Exception as e:
            logger.warning("[G2B] 에너지공단 등급 읽기 실패 (%s): %s", cat, type(e).__name__)
    return out


async def refresh_products() -> int | bool:
    """품목별로 받아 DB에 저장한다. 일부 품목이 실패하면 그 품목은 어제 것을 그대로 둔다.
    키가 없거나 하나도 못 받으면 False — 오늘 실행 기록을 남기지 않아서 다음 기동 때 다시 받는다."""
    global _mem
    if not G2B_API_KEY:
        logger.warning("[G2B] G2B_API_KEY가 없어 조달청 제품을 받지 않음")
        return False
    from app.services.naver_cache import get_db_cache_stale, set_db_cache
    old = (await get_db_cache_stale(CACHE_KEY) or {}).get("groups") or {}
    grades = await _energy_grades()
    today = datetime.now(_KST)
    groups, failed = {}, []
    async with httpx.AsyncClient(timeout=40.0) as client:
        for detail in TARGETS:
            try:
                groups[detail] = to_items(await fetch_rows(client, detail, today.date()), grades)
            except Exception as e:
                failed.append(detail)
                groups[detail] = old.get(detail) or []
                logger.warning("[G2B] %s 받기 실패: %s %s", detail, type(e).__name__, e if isinstance(e, G2bError) else "")
    total = sum(len(v) for v in groups.values())
    if len(failed) == len(TARGETS) or not total:
        return False
    data = {"at": today.isoformat(timespec="minutes"), "groups": groups}
    await set_db_cache(CACHE_KEY, data, ttl_hours=24 * 30)
    _mem = (time.time(), data)
    logger.info("[G2B] 조달청 제품 %d개 저장%s", total, f" · 실패 {', '.join(failed)}" if failed else "")
    return total


# ── 화면에서 쓰기 ────────────────────────────────────────────────

async def _load() -> dict:
    global _mem
    if _mem and time.time() - _mem[0] < _MEM_TTL:
        return _mem[1]
    from app.services.naver_cache import get_db_cache_stale
    data = await get_db_cache_stale(CACHE_KEY) or {}
    _mem = (time.time(), data)
    return data


async def updated_at() -> str | None:
    return (await _load()).get("at")


async def all_items() -> list[dict]:
    """지금 계약 중인 제품 전부."""
    today = f"{datetime.now(_KST):%Y%m%d}"
    return [it for items in ((await _load()).get("groups") or {}).values() for it in items if it["until"] >= today]


def is_g2b_id(pid: str | None) -> bool:
    return str(pid or "").startswith(ID_PREFIX)


async def find(pid: str) -> dict | None:
    return next((it for it in await all_items() if it["id"] == pid), None)


def _squash(text: str) -> str:
    return re.sub(r"[\s·\-/]", "", text or "").lower()


def match(items: list[dict], category_text: str = "", q: str = "") -> list[dict]:
    """품목(없으면 전체)과 검색어로 거른다. 검색어 낱말은 이름 · 브랜드 · 종류 · 형태 · 용량 어디엔가 모두 있어야 한다."""
    words, category = f"{category_text} {q}".split(), None
    for text in (category_text, q):
        category = category or next((c for kw, c in _CATEGORY_MAP.items() if kw.lower() in (text or "").lower()), None)
    if category_text and not category:
        return []
    kimchi = any("김치냉장고" in w for w in words)
    names = {kw.lower() for kw, c in _CATEGORY_MAP.items() if c == category} | {str(category).lower()}
    rest = [_squash(w.replace("엘지", "LG")) for w in words if w.lower() not in names]
    out = []
    for it in items:
        if category and it["category"] != category:
            continue
        sp = it["specs"]
        if kimchi and sp["kind"] != "김치냉장고":
            continue
        text = _squash(" ".join([it["title"], it["brand"], sp["kind"] or "", *sp["types"], sp["capacity"] or ""]))
        if all(w in text for w in rest):
            out.append(it)
    return out


def ordered(items: list[dict], sort: str = "sim") -> list[dict]:
    if sort == "asc":
        return sorted(items, key=lambda it: it["price"])
    if sort == "dsc":
        return sorted(items, key=lambda it: -it["price"])
    newest = sorted(items, key=lambda it: it["registered"], reverse=True)
    return newest if sort == "date" else sorted(newest, key=lambda it: _BIG_BRANDS.get(it["brand"], 2))
