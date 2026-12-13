import json
import math

from bs4 import BeautifulSoup

from app.routers.b2b_utils import *
from app.services.price_service import get_danawa_price_history
from app.routers.naver import search_products
from app.config import CATEGORY_RULES
from app.auth import require_admin

# B2B 분석 화면은 실제 데이터 위주로 보여준다 (매입 판단 · AI 리포트 · 예측은 화면에서 뺌)
# AI는 '다른 제품과 비교' 카드의 장단점(실사용 후기 요약)에만 쓴다
USE_AI = True
# 출시일 · 출시가는 다나와 값만 쓴다 (AI가 뉴스에서 찾은 값은 확인되지 않아 쓰지 않음)
AI_FACTS = False

# 예측은 순수 파이썬 Holt-Winters로 한다 (_run_forecast_sync) — 항상 사용 가능
_FORECAST_AVAILABLE = True

router = APIRouter()

if not USE_AI:
    async def _groq_create(*a, **k):   # noqa: F811 — 이 화면에서는 AI를 부르지 않는다
        raise RuntimeError("B2B 분석은 실제 데이터만 보여줌 (USE_AI=False)")

# 네이버 쇼핑인사이트(실제 쇼핑 클릭 동향) 카테고리 코드 — b2b_product.py와 동일한 매핑을 공유
_SHOPPING_CAT_MAP = {
    "에어컨":    "50000134",
    "냉장고":    "50000136",
    "세탁기":    "50000138",
    "건조기":    "50000139",
    "공기청정기": "50000140",
    "로봇청소기": "50000141",
    "식기세척기": "50000142",
    "TV":        "50000008",
    "전기밥솥":  "50000143",
    "전자레인지": "50000144",
}

_CAPACITY_RE = re.compile(r'(\d{2,4})\s*[Ll리]')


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


def _extract_capacity(title: str):
    """제품명에서 용량(L) 추출 — 경쟁 제품을 '비슷한 스펙'으로 매칭할 때 사용."""
    m = _CAPACITY_RE.search(title)
    return int(m.group(1)) if m else None


# 국내 가전 모델명(예: LG "S656P003")은 앞 글자가 1개뿐인 경우가 많아 공용 유틸의
# extract_model_number(최소 2글자 접두 요구)로는 못 잡는다 — 공용 유틸은 다른 곳에서도
# 쓰이므로 건드리지 않고, 경쟁 제품 모델명 추출에만 쓸 더 넓은 정규식을 따로 둔다.
_MODEL_CANDIDATE_RE = re.compile(r'[A-Z]{1,5}\d{1,4}[A-Z0-9]{2,12}')


def _extract_model_broad(title: str):
    candidates = [c for c in _MODEL_CANDIDATE_RE.findall(title.upper()) if len(c) >= 6]
    return candidates[0] if candidates else None

_RENTAL_KW = [
    "렌탈", "리스", "렌트", "대여", "월정액", "구독",
    "업소용", "영업용", "주방용", "매장용",
]

# "사용후기" 검색에 실제 리뷰가 아니라 판매자/블로거의 홍보·특가 안내 글이 섞여 들어오면
# 진짜 사용 경험이 아닌 이벤트/할인 문구가 감성 분류를 오염시킨다 (예: 정보성 안내 문구가
# 부정으로 오분류되는 문제) — 리뷰 풀에 들어가기 전에 걸러낸다.
_PROMO_KW = ["핫딜", "특가", "이벤트", "페스티벌", "상품권", "무료설치", "쿠폰", "사은품", "증정", "혜택가", "혜택을"]


_FOREIGN_SCRIPT_RE = re.compile(
    r'[Ѐ-ӿͰ-Ͽ֐-׿؀-ۿ฀-๿]'
)


_HANGUL_RE = re.compile(r'[가-힣]')


def _clean_ai_text(text):
    """LLM이 간혹 섞어 내보내는 키릴·그리스·한자/가나 등 이질적 문자가 포함된 경우, 또는 폴백
    모델이 지시를 안 지키고 통째로 영어로 답한 경우 신뢰하지 않고 버린다 (한글이 거의 없는
    긴 문장은 번역 누락으로 간주 — 모델명 등 알파벳 단어 몇 개는 정상 한국어 문장에도
    섞이므로, 문장이 어느 정도 길면서 한글 비중이 매우 낮을 때만 걸러낸다)."""
    if not isinstance(text, str) or not text.strip():
        return None
    if _FOREIGN_SCRIPT_RE.search(text) or _has_non_korean_cjk(text):
        return None
    if len(text) >= 25 and len(_HANGUL_RE.findall(text)) < len(text) * 0.15:
        return None
    return text


def _linear_trend_fit(history: list[dict]):
    """실제 데이터 구간에 대한 선형회귀 적합선 — 미래 예측이 아니라 추세 방향을 보여주는 오버레이용."""
    ys = [h["ratio"] for h in history]
    n = len(ys)
    if n < 2:
        return [], 0.0
    xs = list(range(n))
    sx, sy = sum(xs), sum(ys)
    sxy = sum(x * y for x, y in zip(xs, ys))
    sxx = sum(x * x for x in xs)
    denom = n * sxx - sx * sx
    slope = (n * sxy - sx * sy) / denom if denom else 0.0
    intercept = (sy - slope * sx) / n
    fitted = [
        {"period": history[i]["period"], "ratio": round(intercept + slope * i, 1)}
        for i in range(n)
    ]
    return fitted, slope


def _rescale_to(base: list[dict], other: list[dict]) -> list[dict]:
    """네이버 DataLab · 쇼핑인사이트는 '요청한 기간의 최댓값 = 100'으로 값을 정규화해서 돌려준다.
    그래서 화면에 그리는 짧은 기간(90일) 데이터와 예측 학습용 긴 기간(2년) 데이터는 같은 주라도
    숫자가 다르다 (2년치는 더 큰 과거 피크가 100이라 값이 작게 나옴) → 그대로 이어 그리면 예측이
    실제보다 뚝 떨어져 보인다. 두 데이터가 겹치는 기간의 비율로 긴 기간 데이터를 짧은 기간 기준에 맞춘다."""
    if not base or not other:
        return other
    base_map = {d["period"]: float(d["ratio"]) for d in base}
    common = [(base_map[d["period"]], float(d["ratio"])) for d in other if d["period"] in base_map]
    num = sum(b for b, _ in common)
    den = sum(o for _, o in common)
    if len(common) < 3 or den <= 0:
        return other
    factor = num / den
    return [{**d, "ratio": round(float(d["ratio"]) * factor, 2)} for d in other]


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def _holt_winters_fit(ys: list[float], season: int, a: float, b: float, phi: float, g: float):
    """감쇠 추세 Holt(-Winters) 한 번 적합 → (마지막 수준, 추세, 계절 성분, 1스텝 오차 제곱합, 잔차)."""
    n = len(ys)
    if season:
        first = sum(ys[:season]) / season
        second = sum(ys[season:2 * season]) / season
        level, trend = first, (second - first) / season
        seas = [ys[i] - first for i in range(season)]
    else:
        level, trend, seas = ys[0], ys[1] - ys[0], []
    start = season if season else 1
    sse, resid = 0.0, []
    for t in range(start, n):
        s_t = seas[t % season] if season else 0.0
        pred = level + phi * trend + s_t
        err = ys[t] - pred
        sse += err * err
        resid.append(err)
        new_level = a * (ys[t] - s_t) + (1 - a) * (level + phi * trend)
        trend = b * (new_level - level) + (1 - b) * phi * trend
        if season:
            seas[t % season] = g * (ys[t] - new_level) + (1 - g) * s_t
        level = new_level
    return level, trend, seas, sse, resid


FORECAST_TRAIN_DAYS = 1460   # 주간 검색량 학습 기간 (4년) — 연간 계절성(52주)을 쓰려면 104주 이상 필요


def _run_forecast_sync(train_data: list[dict], periods: int = 22, freq: str = "W"):
    """감쇠 추세 Holt-Winters 예측 (순수 파이썬).

    예전에는 Prophet을 썼는데 prophet · pandas · matplotlib를 불러오고 학습하는 데만 수백 MB가 들어
    Render 무료(512MB)에서 이 기능을 쓰면 서버가 메모리 초과로 죽었다. 같은 역할(추세 + 연간 계절성 +
    신뢰구간)을 가벼운 지수평활로 대신한다.
    - 주간(W): 2년치(104주) 이상이면 52주 연간 계절성 사용
    - 월간(MS): 데이터가 짧아 과적합되므로 계절성 없이 추세만 (예전 Prophet 설정과 동일)
    - 추세는 감쇠(phi)시켜 먼 미래로 갈수록 직선으로 폭주하지 않게 한다"""
    ys = [float(d["ratio"]) for d in train_data]
    n = len(ys)
    if n < 8:
        return []
    season = 52 if (freq == "W" and n >= 104) else 0

    best = None
    for a in (0.1, 0.2, 0.3, 0.5, 0.7):
        for b in (0.01, 0.05, 0.1, 0.2):
            for phi in (0.85, 0.9, 0.95, 0.98):
                for g in ((0.05, 0.1, 0.3) if season else (0.0,)):
                    fit = _holt_winters_fit(ys, season, a, b, phi, g)
                    if best is None or fit[3] < best[0][3]:
                        best = (fit, phi)
    (level, trend, seas, _sse, resid), phi = best
    std = math.sqrt(sum(r * r for r in resid) / max(len(resid) - 1, 1)) if resid else 0.0

    last = date.fromisoformat(train_data[-1]["period"][:10])
    rows = []
    damp = 0.0
    # 데이터랩 지수는 조회 기간 최고점이 100인 상대값이라 예측·신뢰구간이 과거 최고의 1.3배를 넘는 건
    # 의미가 없다 (신뢰구간이 √h로 커져 22주 뒤 상한이 263까지 올라가 그래프 축이 늘어났다)
    cap = _forecast_cap(ys)
    for h in range(1, periods + 1):
        damp += phi ** h
        s_h = seas[(n - 1 + h) % season] if season else 0.0
        yhat = level + damp * trend + s_h
        band = _CI_MULTIPLIER * std * math.sqrt(h)
        ratio = min(cap, max(0.0, round(yhat, 1)))
        label = (last + timedelta(days=7 * h)) if freq == "W" else _add_months(last, h)
        rows.append({
            "period": label.isoformat(),
            "ratio":  ratio,
            "lower":  min(ratio, max(0.0, round(yhat - band, 1))),
            "upper":  min(cap, max(ratio, round(yhat + band, 1))),
        })
    return rows


def _forecast_cap(ys: list[float]) -> float:
    return round(max(max(ys, default=100.0), 1.0) * 1.3, 1)


def _linear_forecast(history: list[dict], n_forecast: int = 8, step_days: int = 7):
    """단순 선형회귀 예측 (Holt-Winters 예측 실패 시 대체용). step_days=7(주간) 또는 30(월간)."""
    ys = [h["ratio"] for h in history]
    n = len(ys)
    if n < 4:
        return [], 0.0

    xs = list(range(n))
    sx, sy = sum(xs), sum(ys)
    sxy = sum(x * y for x, y in zip(xs, ys))
    sxx = sum(x * x for x in xs)
    denom = n * sxx - sx * sx
    slope = (n * sxy - sx * sy) / denom if denom else 0.0
    intercept = (sy - slope * sx) / n
    residuals = [ys[i] - (intercept + slope * i) for i in range(n)]
    std = math.sqrt(sum(r * r for r in residuals) / max(n - 2, 1))

    last_date = date.fromisoformat(history[-1]["period"][:10])
    forecast = []
    for i in range(1, n_forecast + 1):
        xi = n - 1 + i
        pred = min(_forecast_cap(ys), max(0.0, round(intercept + slope * xi, 1)))
        label = (last_date + timedelta(days=step_days * i)).isoformat()
        forecast.append({
            "period": label,
            "ratio":  pred,
            "lower":  max(0.0, round(pred - _CI_MULTIPLIER * std, 1)),
            "upper":  min(_forecast_cap(ys), round(pred + _CI_MULTIPLIER * std, 1)),
        })
    return forecast, slope


@router.get("/product-search")
async def get_product_search(q: str = Query(..., min_length=1), _: dict = Depends(require_b2b)):
    """검색어에 매칭되는 실제 상품 목록(사진·모델명·가격)을 반환 — 사용자가 그 중 하나를 골라야
    /search-analysis가 해당 '단일 상품' 기준으로 정밀 분석을 수행한다."""
    from app.services.public_data import get_kemco_model_info_cached, AIR_PURIFIER_HOURS_PER_DAY
    from app.services.public_insights import monthly_cost

    detected_category = None
    for kw, cat in _CATEGORY_MAP.items():
        if kw in q:
            detected_category = cat
            break

    try:
        result = await search_products(query=q, page=1, display=40, sort="sim")
        raw = result.get("items", [])
        stale = {k: result[k] for k in ("stale", "stale_at") if k in result}
    except HTTPException:
        # 다나와 점검 · 시간 초과 등 — 빈 목록으로 바꾸면 "검색된 상품이 없습니다"로 보여 원인을 알 수 없었다
        raise
    except Exception as e:
        logger.warning("[product-search] 조회 실패: %s", e)
        raise HTTPException(status_code=503, detail="상품 검색이 잠시 안 돼요. 잠시 후 다시 시도해 주세요.")

    # 정부 API 전체 조회는 수십~수백 초 걸려 실시간 요청을 막을 수 없다 —
    # 캐시가 있으면 즉시 실데이터를 쓰고, 없으면 백그라운드로 채우는 동안은 폴백(정규식)만 쓴다.
    kemco = await get_kemco_model_info_cached(detected_category) if detected_category else {}
    grade_map = kemco.get("map", {})
    power_map = kemco.get("power", {})
    cost_map = kemco.get("cost", {})

    # 국내 가전 모델명(예: RM70F90R2ZD, RS84DB5002CW)은 3자리 연속 숫자가 없는 경우가 많아
    # 기존 extract_model_number보다 넓게 잡아야 KEMCO 등급표와 매칭된다.
    _model_candidate_re = re.compile(r'[A-Z]{1,5}\d{1,4}[A-Z0-9]{2,12}')
    _energy_re = re.compile(r'(\d)\s*등급')
    seen_titles: set[str] = set()
    items = []
    for it in raw:
        if not it.get("price") or it["price"] <= 0:
            continue
        title = it.get("title", "")
        if title in seen_titles or any(k in title for k in _RENTAL_KW):
            continue
        seen_titles.add(title)

        energy_grade = None
        month_won = None
        if grade_map:
            candidates = [c for c in _model_candidate_re.findall(title.upper()) if len(c) >= 6]
            for cand in candidates:
                if cand in grade_map:
                    energy_grade = grade_map[cand]
                    # 에너지공단 월간 소비전력량(kWh) × 한전 요금 → 한 달 전기료
                    month_won = monthly_cost(power_map.get(cand), cost_map.get(cand))
                    break
        if energy_grade is None:
            m = _energy_re.search(title)
            energy_grade = int(m.group(1)) if m else None

        items.append({
            "title": title,
            "brand": it.get("brand", "").strip(),
            "price": it["price"],
            "image": it.get("image", ""),
            "link":  it.get("link", ""),
            "energy_grade": energy_grade,
            "monthly_cost": month_won,
            # 앱 · 웹 정렬용 (다나와 검색일 때만 있음 · 네이버면 null)
            "release": it.get("release"),                 # 출시(제조)년월 "2025-06" → 최신순
            "review_count": it.get("reviewCount"),        # 리뷰 수 → 인기순
            "review_score": it.get("reviewScore") or None,
            # 공기청정기 전기료는 하루 사용 시간을 가정한 값이라 기준을 같이 내려준다
            "monthly_cost_basis": (f"하루 {AIR_PURIFIER_HOURS_PER_DAY}시간 기준"
                                   if month_won and detected_category == "공기청정기" else None),
        })

    return {"query": q, "items": items[:30], **stale}


async def _fetch_review_snippets(query: str, display_blog: int = 10, display_cafe: int = 6, sort: str = "date"):
    """블로그+카페 리뷰 텍스트 스니펫 실검색 (공용 헬퍼)."""
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            blog_r, cafe_r = await asyncio.gather(
                client.get("https://openapi.naver.com/v1/search/blog.json", headers=NAVER_HEADERS,
                    params={"query": query, "display": display_blog, "sort": sort}),
                client.get("https://openapi.naver.com/v1/search/cafearticle.json", headers=NAVER_HEADERS,
                    params={"query": query, "display": display_cafe, "sort": sort}),
            )
        out = []
        for it in blog_r.json().get("items", []):
            txt = strip_html(it.get("description", "")).strip()
            if len(txt) < 20:
                continue
            out.append({"source": "블로그", "title": strip_html(it["title"]), "text": txt[:200], "link": it.get("link", "")})
        for it in cafe_r.json().get("items", []):
            txt = strip_html(it.get("description", "")).strip()
            if len(txt) < 20:
                continue
            out.append({"source": "카페", "title": strip_html(it["title"]), "text": txt[:200], "link": it.get("link", "")})
        return out
    except Exception as e:
        logger.warning("[search-analysis] 리뷰 조회 실패 (%s): %s", query, e)
        return []


_NAVER_BLOG_RE = re.compile(r'https?://blog\.naver\.com/([\w-]+)/(\d+)')


async def _fetch_full_review_text(url: str) -> str | None:
    if not USE_AI:   # 원문은 AI 요약용이라 실제 데이터 화면에서는 읽지 않는다 (후기 목록은 검색 결과 그대로)
        return None
    """리뷰 링크의 실제 본문 전체를 가져온다 — 네이버 검색 API가 주는 스니펫은 100~150자로
    짧아서 실제 단점/장점 내용이 나오기 직전에 잘리는 경우가 많다 (예: '단점까지 다 까발리는
    후기 시작해 볼게요!'처럼 본론 직전에 끊김). 네이버 블로그 PC 페이지는 본문이 iframe 안에
    있어 직접 못 읽으므로 모바일 페이지로 바꿔서 가져온다. 로그인 필요한 카페 글 등 실패하면
    None을 반환해 호출부가 기존 짧은 스니펫을 그대로 쓰게 한다."""
    m = _NAVER_BLOG_RE.match(url)
    fetch_url = f"https://m.blog.naver.com/{m.group(1)}/{m.group(2)}" if m else url
    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            resp = await client.get(fetch_url, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        body = soup.select_one("div.se-main-container") or soup.select_one("#postViewArea") or soup
        text = re.sub(r'\s+', ' ', body.get_text(" ")).strip()
        return text[:1500] if len(text) > 100 else None
    except Exception:
        return None


async def _enrich_with_full_text(reviews: list[dict]) -> list[dict]:
    """AI 요약에 쓸 상위 리뷰들만 원문 페이지에서 본문 전체를 받아와 스니펫을 교체한다 —
    전체 리뷰 풀(최대 40개)을 다 긁으면 너무 느리니, 실제로 요약 프롬프트에 들어갈 소수
    (부정 8개 + 긍정 6개)만 동시 5개로 제한해서 가져온다."""
    sem = asyncio.Semaphore(5)

    async def _one(r: dict) -> dict:
        if not r.get("link"):
            return r
        async with sem:
            full_text = await _fetch_full_review_text(r["link"])
        return {**r, "text": full_text} if full_text else r

    return list(await asyncio.gather(*[_one(r) for r in reviews]))


_SENTIMENT_LINE_RE = re.compile(r'(\d+)\s*[:.\)]\s*(positive|negative|pos|neg|긍정|부정)', re.IGNORECASE)


async def _classify_reviews_sentiment(items: list[dict]) -> list[str] | None:
    """리뷰 전체를 긍/부정으로 분류 — 단순 키워드 카운트는 '소음이 거의 없다', '고장 없이
    잘 쓴다'처럼 부정 단어(소음/고장)가 들어가도 실제로는 긍정인 문장을 오분류하는 문제가
    있어, 문맥을 읽을 수 있는 AI로 분류한다.
    일일 토큰 한도 소진 시 폴백되는 보조 모델은 JSON 형식 지시를 잘 안 지키고 배치가 크면
    응답이 잘리기도 해서, 토큰 효율이 좋고 부분 복구가 쉬운 "번호:라벨" 줄글 형식을 쓴다.
    응답이 중간에 잘려도 파싱된 앞부분은 그대로 쓰고, 못 받은 나머지만 None으로 남겨
    호출부가 그 항목만 키워드 카운트로 폴백하게 한다."""
    if not items:
        return []
    numbered = "\n".join(f"{i + 1}. {it['text'][:150]}" for i, it in enumerate(items))
    try:
        resp = await _groq_create(
            messages=[
                {"role": "system", "content": "당신은 가전제품 리뷰 감성 분류기입니다. 단어만 보지 말고 문맥을 정확히 읽고 분류하세요."},
                {"role": "user", "content": (
                    f"아래 리뷰 {len(items)}개 각각이 전반적으로 긍정적인지(pos) 부정적인지(neg) 분류하세요. "
                    "'소음이 거의 없다', '고장 없이 잘 쓴다', '불편함 없이 편하게 사용 중'처럼 부정적인 단어가 "
                    "들어가도 그것이 없다/안 그렇다는 의미면 긍정(pos)입니다. 실제로 사용자가 불만·문제·아쉬운 "
                    "점을 직접 이야기하는 리뷰만 부정(neg)이고, 사용법·보관법·이벤트/할인 안내처럼 단순 정보성·"
                    "홍보성 내용이거나 불만인지 애매한 경우는 전부 긍정(pos)으로 분류하세요 — 확실한 근거가 "
                    "없으면 기본값은 pos입니다.\n\n"
                    f"{numbered}\n\n"
                    f"각 줄에 번호와 라벨만 콜론으로 구분해 출력하세요 (설명·다른 텍스트 없이), "
                    f"정확히 {len(items)}줄:\n1:pos\n2:neg\n..."
                )},
            ],
            max_tokens=min(4000, 100 + len(items) * 20), temperature=0.0,
        )
        raw = resp.choices[0].message.content.strip()
        matches = _SENTIMENT_LINE_RE.findall(raw)
        if not matches:
            return None
        by_index: dict[int, str] = {}
        for idx_s, lb in matches:
            idx = int(idx_s) - 1
            if 0 <= idx < len(items):
                by_index[idx] = "neg" if lb.lower() in ("neg", "negative", "부정") else "pos"
        # 절반 미만만 받으면 이 배치 자체를 신뢰하기 어려우니 통째로 폴백
        if len(by_index) < len(items) * 0.5:
            return None
        return [by_index.get(i) for i in range(len(items))]
    except Exception as e:
        logger.warning("[search-analysis] 리뷰 감성 분류 실패: %s", e)
        return None


def forecast_model_price(history: list[dict], current: int, weeks_ahead: int = 4) -> dict | None:
    """이 모델 하나의 가격 예상 범위 (화면 '가격 예측' 칸).

    판매량은 모델별 데이터가 없어서 예측하지 않는다. 대신 이 모델만의 실제 최저가 이력으로
    - 주별 최저가로 묶고 (다나와 주간 · 우리 일별 기록이 섞여 있어서)
    - 가운데 값: 최근 3주 최저가의 중앙값 (조건부 특가 한 주에 끌려가지 않게)
    - 범위: 주간 변동폭(절댓값)의 80% 지점 × √주차 → 멀리 볼수록 넓어진다
    가격이 오를지 내릴지 방향을 맞히는 모델이 아니라 '이 정도 안에서 움직일 것'이라는 범위다.
    6주 미만이면 예측하지 않는다."""
    from datetime import date as _d
    weekly: dict = {}
    for h in history or []:
        try:
            d = _d.fromisoformat(str(h["date"])[:10])
        except ValueError:
            continue
        wk = d - timedelta(days=d.weekday())
        p = int(h["min_price"])
        weekly[wk] = min(weekly.get(wk, p), p)
    pts = sorted(weekly.items())
    if len(pts) < 6 or not current:
        return None
    prices = [p for _, p in pts]
    center = sorted(prices[-3:])[1]
    changes = sorted(abs(b / a - 1) for a, b in zip(prices, prices[1:]) if a > 0)
    q80 = changes[min(len(changes) - 1, int(len(changes) * 0.8))] if changes else 0.02
    q80 = min(max(q80, 0.02), 0.3)
    last_wk = pts[-1][0]
    fc = []
    for h in range(1, weeks_ahead + 1):
        band = min(q80 * math.sqrt(h), 0.4)
        fc.append({"period": (last_wk + timedelta(days=7 * h)).isoformat(),
                   "ratio": round(center, -1),
                   "lower": round(center * (1 - band), -1), "upper": round(center * (1 + band), -1)})
    past = prices[:-1]
    cheaper = sum(1 for p in past if p <= current * 0.95)
    return {
        "history": [{"period": wk.isoformat(), "ratio": p} for wk, p in pts],
        "forecast": fc,
        "weeks": len(pts), "cheaper_weeks": cheaper,
        "low": min(prices), "high": max(prices),
        "range_low": fc[-1]["lower"], "range_high": fc[-1]["upper"],
        "method": "최근 3주 최저가 수준 · 범위는 주간 변동폭 기준",
    }


# 상품명 앞쪽에 흔히 나오는 가전 브랜드 (긴 이름 먼저 · 표기는 화면에 보여줄 이름)
_BRAND_NAMES = [
    ("삼성전자", "삼성전자"), ("삼성", "삼성전자"), ("SAMSUNG", "삼성전자"),
    ("LG전자", "LG전자"), ("엘지", "LG전자"), ("LG", "LG전자"),
    ("위니아", "위니아"), ("딤채", "위니아"), ("쿠쿠", "쿠쿠"), ("쿠첸", "쿠첸"),
    ("캐리어", "캐리어"), ("대우", "대우"), ("위닉스", "위닉스"), ("신일", "신일"),
    ("다이슨", "다이슨"), ("로보락", "로보락"), ("에코백스", "에코백스"), ("드리미", "드리미"),
    ("필립스", "필립스"), ("발뮤다", "발뮤다"), ("코웨이", "코웨이"), ("SK매직", "SK매직"),
    ("하이얼", "하이얼"), ("일렉트로룩스", "일렉트로룩스"), ("밀레", "밀레"), ("보쉬", "보쉬"),
]


def brand_from_title(title: str) -> str | None:
    """상품명에서 브랜드를 찾는다 (쇼핑 결과에 브랜드 값이 없을 때 대신 쓴다)."""
    head = (title or "")[:30].upper()
    for kw, name in _BRAND_NAMES:
        if kw.upper() in head:
            return name
    return None


async def _category_via_danawa(query: str, model: str | None):
    """다나와에서 이 상품을 찾아 다나와가 정한 카테고리로 품목을 정한다 (상품명에 품목 이름이 없을 때)."""
    from app.services.danawa_search import danawa_search_products
    from app.utils.danawa_category import category_from_danawa
    try:
        res = await asyncio.wait_for(danawa_search_products(query=query, page=1, display=10, sort="sim"), timeout=10)
    except Exception as e:
        logger.warning("[search-analysis] 다나와 카테고리 확인 실패 [%s]: %s", query[:40], e)
        return None
    items = res.get("items", [])
    if model:
        # 모델명이 있으면 같은 모델 상품의 카테고리만 믿는다
        # (블루스카이 AX060CG500G 검색에 같은 모델이 없어서 다른 상품의 '로봇청소기'를 가져왔다)
        m = model.upper()
        items = [it for it in items if m in (it.get("title") or "").upper().replace(" ", "").replace("-", "")]
    # 묶음 상품("로봇청소기 + 공기청정기 AX060CG500GBD")은 앞 상품의 카테고리라 품목 판단에 쓰지 않는다
    items = [it for it in items if "+" not in (it.get("title") or "")]
    for it in items[:5]:
        cat = category_from_danawa(it)
        if cat:
            return cat
    return None


async def detect_category(q: str, hint: str = "", model: str | None = None):
    """품목 정하기 — 정확한 순서대로:
    1) 상품명 · 사용자가 고른 품목에 품목 이름이 그대로 있으면 그걸 쓴다 (냉장고 · 세탁기 …)
    2) 없으면 다나와에서 그 상품을 찾아 다나와 카테고리로 정한다 (디오스 · 그랑데 · 퓨리케어처럼 애매한 라인도 정확)
    3) 다나와가 실패하면 브랜드 라인 이름 목록 (제트봇 · 올레드 · 블루스카이 …)
    4) 그래도 없으면 None → 화면에서 품목을 골라 달라고 한다"""
    from app.config import category_from_line_name
    for text in (q, hint):
        if not text:
            continue
        for kw, cat in _CATEGORY_MAP.items():
            if kw in text:
                return cat
    cat = await _category_via_danawa(model or q, model)
    if cat:
        return cat
    return category_from_line_name(q)


def product_key_for(q: str) -> tuple[str | None, str]:
    """가격 이력 · 가격 알림이 같이 쓰는 제품 키 (모델명, 없으면 공백 정리한 제품명 100자)."""
    model = extract_model_number(q) or _extract_model_broad(q)
    return model, (model if model else re.sub(r'\s+', ' ', q.strip())[:100])


async def fetch_product_price_items(query: str) -> list[dict]:
    """모델명(또는 제품명)으로 쇼핑 가격을 가져온다 (렌탈 · 업소용 제외). 매일 가격 알림 확인도 이걸 쓴다."""
    try:
        result = await search_products(query=query, page=1, display=40, sort="sim")
        raw = result.get("items", [])
    except Exception as e:
        logger.warning("[search-analysis] 제품 가격 조회 실패: %s", e)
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


def _picked_mall(link: str) -> str:
    return "에누리 최저가" if "enuri" in (link or "") else "다나와 최저가" if "danawa" in (link or "") else "목록 최저가"


async def build_price_block(q: str, model: str | None, product_key: str, detected_category: str | None,
                            product_items: list[dict], danawa_result: dict | None, slope: float, today: date,
                            picked_price: int | None = None, picked_link: str = ""):
    """현재가 · 역대 평균 · 매입 신호(buy · wait · avoid)를 계산하고 오늘 가격을 이력에 저장한다.
    검색 분석 화면과 매일 가격 알림 확인이 이 함수 하나를 같이 써서 화면마다 결론이 달라지지 않는다.
    slope는 관심도(검색량) 추세 기울기 — 매일 확인에서는 마지막 분석 때 값을 쓴다.
    picked_price · picked_link: 사용자가 목록에서 고른 상품의 가격 · 링크 (검색 분석 화면만 보낸다).
      모델명으로 다시 검색하면 세트 상품 · 다른 구성이 잡혀 목록 가격과 크게 달라질 수 있어서
      (RM70F90R2W: 목록 160만원인데 분석은 세트 상품 380만원) 고른 상품 가격을 기준으로 삼는다.
    돌려주는 값: (price_block 또는 None, 정리된 product_items, 대표 이미지, 브랜드)"""
    from app.database import fetchall, execute as db_exec
    # ── 제품 단위 가격 인텔리전스 (#1 기본정보, #4 가격변동, #5 가격적정성의 토대) ──
    _danawa_hist = (danawa_result or {}).get("history") or []
    # 기준가: 다나와 상품 페이지의 대표 최저가 → 없으면 주간 최저가 이력의 마지막 값
    danawa_lowest = (danawa_result or {}).get("lowest_price")
    danawa_ref_price = danawa_lowest or (max(_danawa_hist, key=lambda h: h["period"])["price"] if _danawa_hist else None)
    if picked_price and danawa_ref_price and not (0.67 <= danawa_ref_price / picked_price <= 1.5):
        # 다나와에서 찾은 상품이 고른 상품과 가격대가 전혀 다르면 다른 상품(세트 · 다른 구성)으로 보고 쓰지 않는다
        logger.info("[search-analysis] 다나와 가격 %s원이 고른 상품 %s원과 달라 무시 [%s]", danawa_ref_price, picked_price, q[:40])
        danawa_result, danawa_lowest, danawa_ref_price = None, None, None
    product_items = _clean_product_items(product_items, detected_category, danawa_ref_price or picked_price)
    if picked_price and not product_items:
        product_items = [{"mall": _picked_mall(picked_link), "brand": "", "title": q, "price": picked_price, "image": "", "link": picked_link}]
    price_block = None
    product_image = None
    product_brand = None
    if product_items:
        prices = sorted(it["price"] for it in product_items)
        med = prices[len(prices) // 2]
        # 예전엔 중앙값의 0.2~5배까지 받아서 부품 · 다른 모델(70만원)이나 묶음 상품(286만원)이 섞였다
        # → 다나와 최근 가격이 있으면 그 기준 0.6~1.6배 · 없으면 중앙값 기준 0.5~2배만 쓴다
        ref = danawa_ref_price or picked_price or med
        # 0.5배는 휘센 냉난방기의 69.8만원(다나와 137만원의 0.51배)이 통과해 '평균 대비 -50%'가 됐다 → 0.6배
        lo_k, hi_k = (0.6, 1.6) if (danawa_ref_price or picked_price) else (0.5, 2.0)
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
        if not filt and picked_price:
            # 모델명 검색 결과에 고른 상품 가격대가 없으면 목록에서 고른 가격을 그대로 현재가로 쓴다
            filt = [{"mall": _picked_mall(picked_link), "brand": "", "title": q, "price": picked_price, "image": "", "link": picked_link}]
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
            cheapest = min(filt, key=lambda x: x["price"])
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
                logger.warning("[search-analysis] 가격 DB 저장 실패 [%s]: %s", q[:50], e)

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

            # "역대 평균가"는 오늘 이전의 진짜 과거 이력만으로 계산해야 한다 — 위에서 오늘
            # 스냅샷을 이미 DB에 저장한 뒤 이 history_rows를 다시 읽어오기 때문에, 필터링
            # 안 하면 오늘 가격 자신이 "역대 평균"에 섞여 들어가 "현재가 vs 역대 평균" 비교가
            # 자기 자신과 비교하는 꼴이 되어 신호가 무뎌진다. (차트에 쓰는 price_history 자체는
            # 오늘 포인트를 포함해야 하므로 그대로 두고, 기준선 계산에서만 오늘을 뺀다.)
            # 다나와 주간 최저가 이력에서 조건부 특가처럼 튀는 점을 뺀다 (대표 최저가의 0.7~1.5배만)
            history_mismatch = False
            if danawa_lowest:
                _lo, _hi = danawa_lowest * 0.7, danawa_lowest * 1.5
                _band = [r for r in price_history if _lo <= r["min_price"] <= _hi]
                if len(_band) >= 2:
                    price_history = _band
                else:
                    # 다나와 주간 최저가 기록 전체가 대표가와 기준이 다르다 (예: J3EW 대표가 109만 · 주간 기록 62~78만)
                    # → 대표가와 섞으면 '109만 ÷ 65만 = +68% 비싼 편' 같은 엉터리 비교가 된다
                    # → 주간 기록은 버리지 않고 그래프에 그대로 보여주고, 판단은 주간 기록끼리 한다
                    #   (최근 주간 최저가 ÷ 그 전 주간 최저가 평균). 대표가는 '지금 바로 살 수 있는 가격'으로 따로 보여준다
                    history_mismatch = True
                    _weekly = sorted(
                        ({"date": h["period"], "min_price": h["price"], "avg_price": h["price"]} for h in _danawa_hist),
                        key=lambda r: r["date"],
                    )
                    # 그래프에는 다나와 주간 기록을 참고로 그대로 보여준다 (버리지 않음)
                    price_history = _weekly
                    # 판단은 지금 살 수 있는 가격(대표가 기준)으로만 → 같은 기준으로 모은 우리 기록끼리 비교
                    # (주간 기록의 62만원이 어떤 판매처 · 조건인지 확인되지 않아 '싸다 · 매입 추천' 근거로 쓰지 않는다)
                    judge_history = [
                        {"date": str(r["snapshot_date"]), "min_price": r["min_price"], "avg_price": r["avg_price"]}
                        for r in history_rows if _lo <= r["min_price"] <= _hi
                    ]
            judge_basis = "listed"
            judge_price = min_p
            if history_mismatch:
                prior_history = [r for r in judge_history if r["date"] != str(today)]
            else:
                prior_history = [r for r in price_history if r["date"] != str(today)]
            history_insufficient = not prior_history
            if prior_history:
                # 역대 평균 = 과거 '최저가'들의 평균 (판단 가격도 최저가라 같은 기준끼리 비교한다)
                # 예전엔 평균가를 썼는데 다나와 이력은 최저가 · 우리 DB는 쇼핑 결과 중앙값이라 기준이 섞였다
                hist_avg = int(sum(r["min_price"] for r in prior_history) / len(prior_history))
                hist_min = min(r["min_price"] for r in prior_history)
                vs_pct = round((judge_price - hist_avg) / max(hist_avg, 1) * 100, 1)
            else:
                # 비교할 과거 가격이 없으면 판단하지 않는다 (예전엔 오늘 최저가 vs 오늘 중앙값을 비교해 '저렴한 편'이 나왔다)
                hist_avg, hist_min = avg_p, min_p
                vs_pct = 0.0

            # 가격 신호 + 관심도(수요) 추세를 함께 봐서 최종 결론을 낸다
            if history_insufficient:
                signal_type = "wait"          # 비교할 이력이 없으면 관심도만으로 매입을 권하지 않는다
            elif vs_pct <= -5:
                signal_type = "buy"
            elif vs_pct >= 5 and slope <= 0:
                signal_type = "avoid"
            elif vs_pct >= 5:
                signal_type = "wait"
            elif slope > 1:
                signal_type = "buy"
            else:
                signal_type = "wait"
            signal = {"buy": "매입 추천", "wait": "관망 권장", "avoid": "매입 추천하지 않음"}[signal_type]

            # 가격 적정성(#5)은 가격만으로 판단 — 수요 추세는 섞지 않는다
            if vs_pct <= -5:
                fairness_type = "cheap"
            elif vs_pct >= 5:
                fairness_type = "expensive"
            else:
                fairness_type = "fair"
            fairness_label = {"cheap": "저렴한 편", "fair": "적정 가격", "expensive": "비싼 편"}[fairness_type]

            # 가격 변동(#4) — 실제 이력(다나와 + 우리 DB)이 2개 이상 쌓였을 때만 변동률 계산.
            # 처음~마지막 시점만 비교하면 중간에 오르내림이 있어도 우연히 같은 값이면 0%로
            # 보여 "그래프는 변동이 있는데 왜 0%야"라는 오해가 생긴다 — 순변동(net)과 별개로
            # 이력 중 최저~최고 변동폭(range)도 같이 계산해 실제 변동을 정확히 반영한다.
            price_change_pct = None
            price_range_pct = None
            hist_max_price = None
            if len(price_history) >= 2:
                first_avg = price_history[0]["min_price"]   # 변동 · 변동폭도 최저가 기준 (위 역대 평균과 같은 기준)
                last_avg  = price_history[-1]["min_price"]
                price_change_pct = round((last_avg - first_avg) / max(first_avg, 1) * 100, 1)
                avgs = [r["min_price"] for r in price_history]
                lo_avg, hi_avg = min(avgs), max(avgs)
                hist_max_price = hi_avg
                price_range_pct = round((hi_avg - lo_avg) / max(lo_avg, 1) * 100, 1)

            danawa_launch_price = (danawa_result or {}).get("launch_price")

            price_block = {
                "min_price": min_p, "max_price": max_p, "avg_price": avg_p,
                "hist_avg_price": hist_avg, "hist_min_price": hist_min,
                "cheapest_mall": cheapest["mall"], "cheapest_link": cheapest["link"],
                "malls": malls, "price_history": price_history,
                "signal": signal, "signal_type": signal_type, "vs_hist_pct": vs_pct,
                "fairness_type": fairness_type, "fairness_label": fairness_label,
                "price_change_pct": price_change_pct, "price_range_pct": price_range_pct,
                "hist_max_price": hist_max_price, "history_points": len(price_history),
                "launch_price": danawa_launch_price,
                "max_price_24m": (danawa_result or {}).get("max_price_24m"),
                "history_insufficient": history_insufficient, "history_mismatch": history_mismatch,
                # 싸다 · 비싸다를 어떤 가격으로 판단했는지 (listed: 대표가 · danawa_weekly: 다나와 주간 최저가)
                "judge_basis": judge_basis, "judge_price": judge_price,
                # 그래프가 다나와 주간 기록(참고용)이면 화면에 붙일 안내
                "history_note": (f"다나와 주간 최저가 기록이에요. 조건부 특가가 섞여 있을 수 있어 "
                                 f"지금 살 수 있는 가격({min_p:,}원)과 다를 수 있어요." if history_mismatch else None),
            }

    return price_block, product_items, product_image, product_brand



@router.get("/search-analysis")
async def get_search_analysis(
    q: str = Query(..., min_length=1),
    hint: str = Query("", description="상품 목록 선택 전, 사용자가 원래 입력한 검색어 — 정확한 상품명에는 카테고리 단어가 없는 경우가 많아 보조 힌트로 사용"),
    force: bool = Query(False, description="true면 캐시를 무시하고 가격·리뷰·AI 리포트를 전부 새로 가져온다 ('업데이트' 버튼용)"),
    price: int = Query(0, ge=0, description="목록에서 고른 상품의 가격 — 현재가 기준 (세트 · 다른 구성 가격이 잡히지 않게)"),
    link: str = Query("", max_length=500, description="목록에서 고른 상품 링크"),
    payload: dict = Depends(require_b2b),
):
    result = await _search_analysis(q, hint, force, price or None, link)
    # 분석 결과는 회원 모두가 같이 쓰는 캐시라 회원별 값(가격 알림 등록 여부)은 복사본에만 붙인다
    if result.get("unsupported"):
        return result
    from app.services.price_alerts import alert_id_for
    _, product_key = product_key_for(q)
    try:
        aid = await alert_id_for(int(payload["sub"]), product_key)
    except Exception as e:
        logger.warning("[search-analysis] 알림 조회 실패: %s", e)
        aid = None
    return {**result, "alert_id": aid}


async def _search_analysis(q: str, hint: str, force: bool, picked_price: int | None = None, picked_link: str = ""):
    from app.database import fetchall, execute as db_exec

    today = date.today()
    # 공용 extract_model_number는 앞 글자가 1개뿐인 국내 모델명(예: "RS84DB5002CW",
    # "S656P003")을 못 잡는다 — 경쟁 제품 쪽엔 이미 _extract_model_broad로 고쳐놨는데,
    # 정작 선택한 제품 자신의 모델명(화면 표시 + 가격 이력 추적 키로 사용)은 안 고쳐져 있었다.
    # 이러면 모델명이 화면에 안 뜨고, 같은 제품을 다른 검색어로 다시 조회할 때마다 가격
    # 이력이 서로 다른 키로 쪼개져 안 쌓이는 문제가 있었다.
    model, product_key = product_key_for(q)

    detected_category = await detect_category(q, hint, model)

    # 이 도구는 가전제품(냉장고·세탁기·에어컨 등) 전용으로 설계돼 있다 — 스마트폰처럼
    # _CATEGORY_MAP에 없는 카테고리는 가격 이상치 필터(통신사 약정가 vs 무약정가 구분 불가),
    # DataLab 카테고리 코드, 리뷰 관련성 필터(용량/모델 기반)가 전부 안 맞아서 억지로 분석을
    # 진행하면 말도 안 되는 가격이나 텅 빈 추이·경쟁 제품 카드처럼 오히려 잘못된 결과를
    # 보여주게 된다. 지원 안 되는 카테고리는 정직하게 안내하고 끝낸다.
    if not detected_category:
        return {
            "query": q,
            "category": None,
            "unsupported": True,
            "message": "이 상품의 카테고리는 아직 지원하지 않습니다. 이 도구는 냉장고·세탁기·에어컨·건조기 등 가전제품 분석에 특화되어 있어, 스마트폰 등 다른 상품군은 정확한 분석을 제공할 수 없습니다.",
        }

    _ck = f"search-analysis:{_CACHE_VER}:v2:{q}:{picked_price or 0}"
    _cached = _GROQ_CACHE.get(_ck)
    if not force and _cached and _time.time() < _cached[0]:
        return _cached[1]

    search_q_product  = model if model else q
    search_q_category = detected_category or q

    async def _fetch_product_items():
        return await fetch_product_price_items(search_q_product)

    async def _fetch_category_items():
        if not detected_category:
            return []
        try:
            result = await search_products(query=detected_category, page=1, display=60, sort="sim", category=detected_category)
            raw = result.get("items", [])
        except Exception as e:
            logger.warning("[search-analysis] 카테고리 조회 실패: %s", e)
            raw = []
        return [
            {
                "brand": it.get("brand", ""),
                "title": it.get("title", ""),
                "price": it["price"],
                "link":  it.get("link", ""),
                "image": it.get("image", ""),
            }
            for it in raw
            if it.get("price", 0) > 0
            and not any(k in it.get("title", "") for k in _RENTAL_KW)
        ]

    async def _fetch_search_trend(keyword: str, days: int):
        """네이버 데이터랩 검색 관심도 — keyword를 파라미터로 받아 카테고리든 브랜드+제품명이든
        재사용 가능하게 만든 공용 버전 (예전엔 카테고리명 하나만 하드코딩돼 있어서 같은
        카테고리의 모든 제품이 완전히 똑같은 검색량·수요예측 수치를 보였다)."""
        if not keyword:
            return []
        try:
            end_d   = today
            start_d = today - timedelta(days=days)
            body = {
                "startDate": start_d.strftime("%Y-%m-%d"),
                "endDate":   end_d.strftime("%Y-%m-%d"),
                "timeUnit":  "week",
                "keywordGroups": [{"groupName": keyword, "keywords": [keyword]}],
            }
            headers = {**NAVER_HEADERS, "Content-Type": "application/json"}
            data = []
            # 시간 초과(오류 문구가 비어 있음)로 검색량이 통째로 빠지는 일이 있어 한 번 더 시도한다
            for attempt in range(2):
                try:
                    async with httpx.AsyncClient(timeout=(15.0 if days > 90 else 10.0)) as client:
                        resp = await client.post("https://openapi.naver.com/v1/datalab/search", json=body, headers=headers)
                    results = resp.json().get("results", [])
                    data = results[0]["data"] if results else []
                    break
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 1:
                        raise
                    await asyncio.sleep(1.0)
        except Exception as e:
            logger.warning("[search-analysis] 검색 트렌드 조회 실패(%s): %s %s", keyword, type(e).__name__, e)
            data = []
        # 이번 주(덜 끝난 주)만 뺀다. 예전엔 마지막 점을 무조건 버려서, 마지막 점이 몇 주 전이면
        # (검색이 적은 키워드) 멀쩡한 데이터를 버렸다
        if data:
            try:
                if date.fromisoformat(str(data[-1]["period"])[:10]) > today - timedelta(days=7):
                    data = data[:-1]
            except ValueError:
                pass
        return data

    def _trend_keyword_candidates(query: str, category: str) -> list[str]:
        """검색량 추이를 카테고리 전체가 아니라 이 제품(브랜드+제품라인)에 최대한 가깝게
        잡기 위한 후보들 — 완전한 모델명까지 쓰면 데이터랩에 검색량 자체가 없어서(0건
        확인됨), 브랜드+제품명 앞 2~3단어 정도로만 좁히고 그마저 데이터가 부족하면
        카테고리로 폴백한다. "LG전자"처럼 제품명에 붙는 정식 법인명은 실제 검색어("LG")와
        달라 데이터랩에 검색량이 거의 안 잡히므로(확인: "LG전자 디오스 냉장고" 2건 vs
        "LG 디오스 냉장고" 14건), 첫 단어의 "전자" 접미사를 뗀 버전도 후보에 같이 넣는다."""
        words = query.split()
        if words and words[0].endswith("전자") and len(words[0]) > 2:
            words = [words[0][:-2]] + words[1:]
        seen: set[str] = set()
        candidates = []
        for n in (3, 2):
            if len(words) >= n:
                kw = " ".join(words[:n])
                if kw not in seen and kw != category:
                    seen.add(kw)
                    candidates.append(kw)
        if category and category not in seen:
            candidates.append(category)
        return candidates or ([category] if category else [])

    async def _fetch_shopping_trend(days: int):
        """네이버 쇼핑인사이트(실제 쇼핑 클릭 동향, 월 단위) — 검색 관심도와 별개로 '판매량' 근사치로 사용."""
        cat_code = _SHOPPING_CAT_MAP.get(detected_category)
        if not cat_code:
            return []
        try:
            end_d   = today
            start_d = today - timedelta(days=days)
            body = {
                "startDate": start_d.strftime("%Y-%m-%d"),
                "endDate":   end_d.strftime("%Y-%m-%d"),
                "timeUnit":  "month",
                "category":  [{"name": detected_category, "param": [cat_code]}],
            }
            headers = {**NAVER_HEADERS, "Content-Type": "application/json"}
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post("https://openapi.naver.com/v1/datalab/shopping/categories", json=body, headers=headers)
            results = resp.json().get("results", [])
            data = results[0]["data"] if results else []
        except Exception as e:
            logger.warning("[search-analysis] 쇼핑인사이트 조회 실패: %s", e)
            data = []
        # 이번 달은 집계가 끝나지 않아 값이 비정상적으로 낮게 나오므로 마지막(이번 달) 포인트는 제거
        if data and data[-1]["period"][:7] == today.strftime("%Y-%m"):
            data = data[:-1]
        return [{"period": d["period"], "ratio": d["ratio"]} for d in data]

    async def _fetch_danawa():
        try:
            return await get_danawa_price_history(search_q_product, q, only_real_launch=True)
        except Exception as e:
            logger.warning("[search-analysis] 다나와 조회 실패: %s", e)
            return {"history": [], "launch_price": None}

    async def _fetch_release_info():
        """실제 출시 관련 뉴스/블로그 검색 결과 — AI가 이 텍스트에서만 출시일·출시가를 추출하도록 근거로 사용."""
        try:
            rq = f"{q} 출시가 출시일"
            async with httpx.AsyncClient(timeout=8.0) as client:
                news_r, blog_r = await asyncio.gather(
                    client.get("https://openapi.naver.com/v1/search/news.json", headers=NAVER_HEADERS,
                        params={"query": rq, "display": 5, "sort": "sim"}),
                    client.get("https://openapi.naver.com/v1/search/blog.json", headers=NAVER_HEADERS,
                        params={"query": rq, "display": 5, "sort": "sim"}),
                )
            snippets = []
            for it in news_r.json().get("items", []):
                txt = strip_html(it.get("description", "")).strip()
                if txt:
                    snippets.append(f"[뉴스] {strip_html(it.get('title',''))}: {txt[:200]}")
            for it in blog_r.json().get("items", []):
                txt = strip_html(it.get("description", "")).strip()
                if txt:
                    snippets.append(f"[블로그] {strip_html(it.get('title',''))}: {txt[:200]}")
            return snippets[:8]
        except Exception as e:
            logger.warning("[search-analysis] 출시 정보 조회 실패: %s", e)
            return []

    # 검색량 추이를 카테고리 전체("냉장고")가 아니라 이 제품(브랜드+제품라인, 예: "삼성
    # 비스포크")에 최대한 가깝게 잡는다 — 후보들을 병렬로 90일치만 먼저 떠보고, 가장
    # 구체적이면서 데이터가 충분한(6건 이상) 키워드를 채택한다. 다 부족하면 카테고리로
    # 자연스럽게 폴백된다(후보 목록 맨 끝에 카테고리 자체가 항상 들어있음).
    trend_keyword = detected_category
    trend_data = []
    if detected_category:
        _trend_candidates = _trend_keyword_candidates(q, detected_category)
        _trend_probes = await asyncio.gather(*[_fetch_search_trend(c, 90) for c in _trend_candidates])
        for _cand, _probe_data in zip(_trend_candidates, _trend_probes):
            if len(_probe_data) >= 6:
                trend_keyword, trend_data = _cand, _probe_data
                break
        if not trend_data:
            # 동시 요청이 몰려 시간 초과로 다 실패한 경우 품목 이름으로 한 번 더 (검색량 칸이 비지 않게)
            _retry = await _fetch_search_trend(detected_category, 90)
            if _retry:
                trend_keyword, trend_data = detected_category, _retry

    (product_items, category_items, train_data,
     sales_trend_data, sales_train_data,
     product_reviews, category_reviews, release_snippets, danawa_result) = await asyncio.gather(
        _fetch_product_items(),
        _fetch_category_items(),
        # 학습은 4년치 — 2년치(약 104주)에서는 마지막 주를 빼면 104주가 안 돼 52주 연간 계절성이 꺼졌다
        # (백테스트에서 에어컨 · 제습기 같은 계절 가전 예측이 '지난주 값 유지'보다도 못했다)
        _fetch_search_trend(trend_keyword, FORECAST_TRAIN_DAYS) if _FORECAST_AVAILABLE else asyncio.sleep(0, result=[]),
        _fetch_shopping_trend(365),
        _fetch_shopping_trend(730),
        # sort="sim"(정확도순)으로 바꿔야 "단점" 키워드와 실제로 관련된 글이 우선 잡힌다 —
        # date순은 최신 글만 잡혀 리뷰 내용과 무관한 글이 섞이고, 표본이 작으면 부정 후기가
        # 거의 안 잡히는 문제가 있어 수집량도 늘렸다.
        # 검색어에 '단점'을 넣었더니 단점 글로 치우쳐서 뺐다 (실사용 후기를 있는 그대로)
        _fetch_review_snippets(f"{search_q_product} 사용후기", 20, 15, sort="sim"),
        _fetch_review_snippets(f"{search_q_category} 사용후기", 20, 15, sort="sim") if detected_category else asyncio.sleep(0, result=[]),
        _fetch_release_info(),
        _fetch_danawa(),
    )

    # 제품 자체 리뷰가 있으면 우선 사용하고, 부족하면 카테고리 리뷰로 보강 (실제 데이터 풀 확보).
    # category_reviews는 "냉장고 사용후기"처럼 카테고리명으로만 검색해서 전혀 다른
    # 브랜드/모델(LG, 스타리온 미니냉장고, 캠핑 쿨러 등)의 리뷰가 섞여 들어온다 — 이 남의
    # 제품 얘기가 선택한 제품의 감성 점수/배지에 그대로 반영되면 안 되니, 모델명(또는 용량)이
    # 실제로 일치하는 것만 보강 풀에 남긴다.
    _sel_model_broad = _extract_model_broad(q)
    _sel_capacity_for_filter = _extract_capacity(q)

    def _is_relevant_category_review(r: dict) -> bool:
        combined = (r["title"] + " " + r["text"]).upper()
        if _sel_model_broad:
            return _sel_model_broad in combined
        if _sel_capacity_for_filter:
            return f"{_sel_capacity_for_filter}L" in combined or f"{_sel_capacity_for_filter}리터" in combined
        return True

    # 학습용 긴 기간 데이터를 화면에 그리는 짧은 기간 데이터와 같은 기준으로 맞춘다 (_rescale_to 참고)
    train_data = _rescale_to(trend_data, train_data)
    sales_train_data = _rescale_to(sales_trend_data, sales_train_data)

    reviews = product_reviews + [
        r for r in category_reviews if r not in product_reviews and _is_relevant_category_review(r)
    ]
    reviews = [r for r in reviews if not any(k in r["text"] or k in r["title"] for k in _PROMO_KW)]

    # ── 관심도(검색량) 추세 — 가격 신호와 결합해 종합 결론에 사용 — + Holt-Winters 미래 예측 ──
    linear_trend_pts, slope = _linear_trend_fit(trend_data) if trend_data else ([], 0.0)

    prophet_forecast = []
    # 품목별 백테스트로 골라둔 모델로 예측 (없으면 Holt-Winters) — services/forecast_models.py
    forecast_model, forecast_label = await get_model_choice(detected_category)
    if _FORECAST_AVAILABLE and len(train_data) >= 8:
        try:
            from app.services.forecast_models import forecast_rows
            prophet_forecast = await asyncio.to_thread(forecast_rows, forecast_model, train_data, 22, _run_forecast_sync)
        except Exception as e:
            logger.warning("[search-analysis] 예측 실패(%s): %s", forecast_model, e)
    if not prophet_forecast and trend_data:
        prophet_forecast, _ = _linear_forecast(trend_data)
    # 예측은 기준을 다시 세울 때까지 끈다 (냉장고 전체로 고른 '최근값 유지'를 좁은 키워드에 써서 일자 선만 나왔다)
    SHOW_FORECAST = False
    if not SHOW_FORECAST:
        prophet_forecast = []
    # 예측과 범위는 4년치로 학습해서 범위 상단이 과거 최고치 기준으로 부풀었다 (화면 최대 100인데 범위 542)
    # → 화면에 보이는 실제 값의 최댓값 1.3배까지만
    if prophet_forecast and trend_data:
        _cap = round(max(max(d["ratio"] for d in trend_data), 1.0) * 1.3, 1)
        prophet_forecast = [
            {**r, "ratio": min(r["ratio"], _cap),
             **({"upper": min(r["upper"], _cap)} if r.get("upper") is not None else {}),
             **({"lower": min(r["lower"], _cap)} if r.get("lower") is not None else {})}
            for r in prophet_forecast
        ]

    # 검색량 추이 한줄 평가 — 등락 원인을 추측(=지어내기)하지 않고, 실제 최근 변동폭과
    # 예측 방향/크기만 사실 그대로 서술한다.
    interest_reason = None
    if trend_data:
        recent_vals = [d["ratio"] for d in trend_data[-8:]] if len(trend_data) >= 8 else [d["ratio"] for d in trend_data]
        lo_v, hi_v = round(min(recent_vals), 1), round(max(recent_vals), 1)
        swing = round(hi_v - lo_v, 1)   # 최저값이 2.4처럼 작으면 % 변동폭이 2,745%처럼 터무니없어져 지수 차이로 쓴다
        if prophet_forecast:
            base = trend_data[-1]["ratio"]
            fc_end = prophet_forecast[-1]["ratio"]
            fc_pct = round((fc_end - base) / max(base, 1) * 100, 1) + 0.0   # -0.0 → 0.0 ('+-0.0%' 방지)
            # 예측값은 소수 첫째 자리로 반올림돼서 41.66666 → 41.7처럼 '상승 +0.1%'가 생겼다 → ±1% 안은 보합
            if abs(fc_pct) < 1:
                interest_reason = (
                    f"최근 관심도는 최저 {lo_v}~최고 {hi_v} 사이에서 등락(차이 {swing})했고, "
                    f"향후 {len(prophet_forecast)}주간 큰 변화 없이 보합으로 예측됩니다."
                )
            else:
                direction = "상승" if fc_pct > 0 else "하락"
                interest_reason = (
                    f"최근 관심도는 최저 {lo_v}~최고 {hi_v} 사이에서 등락(차이 {swing})했고, "
                    f"향후 {len(prophet_forecast)}주간 {direction}세로 {'+' if fc_pct >= 0 else ''}{fc_pct}% 변화할 것으로 예측됩니다."
                )
        else:
            interest_reason = f"최근 관심도는 최저 {lo_v}~최고 {hi_v} 사이에서 등락(차이 {swing})했습니다."

    # ── 판매량(쇼핑인사이트 클릭 동향) 추세 — 검색 관심도와는 별개 지표 — + Holt-Winters 예측 ──
    sales_linear_trend_pts, sales_slope = _linear_trend_fit(sales_trend_data) if sales_trend_data else ([], 0.0)

    sales_prophet_forecast = []
    if _FORECAST_AVAILABLE and len(sales_train_data) >= 8:
        try:
            sales_prophet_forecast = await asyncio.to_thread(_run_forecast_sync, sales_train_data, 8, "MS")
        except Exception as e:
            logger.warning("[search-analysis] 판매량 Holt-Winters 예측 실패: %s", e)
    if not sales_prophet_forecast and sales_trend_data:
        sales_prophet_forecast, _ = _linear_forecast(sales_trend_data, 8, step_days=30)
    if not SHOW_FORECAST:
        sales_prophet_forecast = []

    # 판매량 추이 한줄 평가 — AI 없이 실제 추세/예측 수치만으로 규칙 기반 생성.
    # 방향(상승/하락)은 반드시 '예측 변화율'과 같은 기준으로 계산해야 한다 — 서로 다른
    # 지표(전체 이력 회귀 기울기 vs 예측 구간 변화율)를 섞으면 "상승세인데 -90% 감소"
    # 처럼 문장 안에서 모순되는 경우가 생긴다.
    sales_reason = None
    if sales_trend_data and sales_prophet_forecast:
        base = sales_trend_data[-1]["ratio"]
        fc_end = sales_prophet_forecast[-1]["ratio"]
        fc_pct = round((fc_end - base) / max(base, 1) * 100, 1)
        direction = "상승" if fc_pct > 0 else ("하락" if fc_pct < 0 else "보합")
        sales_reason = (
            f"최근 판매(쇼핑 클릭) 지수는 {round(base, 1)}이며, 향후 {len(sales_prophet_forecast)}개월간 "
            f"{direction}세로 {'+' if fc_pct >= 0 else ''}{fc_pct}% 변화할 것으로 예측됩니다."
        )
    elif sales_trend_data:
        direction = "상승" if sales_slope > 0 else ("하락" if sales_slope < 0 else "보합")
        sales_reason = f"최근 판매(쇼핑 클릭) 추세는 {direction}세입니다."

    # 다나와에서 찾은 상품이 목록에서 고른 상품과 가격대가 전혀 다르면 (세트 · 다른 구성) 출시일 · 이력도 쓰지 않는다
    if picked_price and danawa_result:
        _h = danawa_result.get("history") or []
        _ref = danawa_result.get("lowest_price") or (max(_h, key=lambda h: h["period"])["price"] if _h else None)
        if _ref and not (0.67 <= _ref / picked_price <= 1.5):
            danawa_result = None

    # ── 제품 단위 가격 인텔리전스 (#1 기본정보, #4 가격변동, #5 가격적정성의 토대) ── → build_price_block
    price_block, product_items, product_image, product_brand = await build_price_block(
        q, model, product_key, detected_category, product_items, danawa_result, slope, today,
        picked_price=picked_price, picked_link=picked_link,
    )
    if price_block:
        try:
            from app.services.price_alerts import save_signal_state
            await save_signal_state(product_key, price_block, slope, detected_category, product_image,
                                    product_name=q, viewed=True)
        except Exception as e:
            logger.warning("[search-analysis] 알림 상태 저장 실패: %s", e)

    # ── 카테고리 단위 시장 가격 분포 (제품 가격을 못 구했을 때 폴백) ──────────
    cat_price = None
    if category_items:
        cp = sorted(it["price"] for it in category_items)
        cat_price = {"min": cp[0], "max": cp[-1], "avg": int(sum(cp) / len(cp)), "count": len(cp)}

    market_price = (
        {"min": price_block["min_price"], "max": price_block["max_price"],
         "avg": price_block["avg_price"], "count": len(product_items)}
        if price_block else cat_price
    )

    # ── #7 경쟁 제품 1v1 비교 대상 선정 — 브랜드/가격이 아니라 '비슷한 스펙(용량)'의 단일 제품 ──
    competitor = None
    if category_items:
        query_brand = product_brand
        if not query_brand:
            for b in sorted({it["brand"] for it in category_items if it["brand"]}, key=len, reverse=True):
                if b and b in q:
                    query_brand = b
                    break
        ref_price = price_block["min_price"] if price_block else (cat_price["avg"] if cat_price else None)
        # 검색어가 모델명뿐이면(예: RS84DB5002CW) 용량이 없으니 실제 상품명에서 가장 많이 나온 용량을 쓴다
        selected_capacity = _extract_capacity(q)
        if not selected_capacity and product_items:
            caps = [c for c in (_extract_capacity(it["title"]) for it in product_items) if c]
            if caps:
                selected_capacity = max(set(caps), key=caps.count)
        candidates = [it for it in category_items if it["brand"] and it["brand"] != query_brand]

        if selected_capacity:
            # 용량이 추출되는(=비교 가능한 스펙이 있는) 제품만 후보로 삼고, 용량 차이가 가장 적은 순으로 정렬
            spec_candidates = []
            for it in candidates:
                cap = _extract_capacity(it["title"])
                if cap is not None:
                    spec_candidates.append((abs(cap - selected_capacity), it, cap))
            spec_candidates.sort(key=lambda x: x[0])
            if spec_candidates:
                # 용량이 너무 동떨어진(50% 이상 차이) 제품은 '비슷한 스펙'이라 보기 어려우므로 제외
                diff, best, cap = spec_candidates[0]
                if diff <= selected_capacity * 0.5:
                    competitor = {**best, "matched_capacity": cap}

        if not competitor and ref_price:
            # 가격으로 고를 때도 너무 동떨어진 가격대(절반 미만 · 2배 초과)는 비교 대상으로 보지 않는다
            near = [it for it in candidates if ref_price * 0.5 <= it["price"] <= ref_price * 2]
            near.sort(key=lambda it: abs(it["price"] - ref_price))
            if near:
                competitor = near[0]

        if competitor:
            competitor = {**competitor, "model_number": _extract_model_broad(competitor["title"])}

    # ── 비슷한 제품 목록 (최대 5개 · 위 competitor와 같은 기준: 용량이 가까운 순 → 없으면 가격이 가까운 순) ──
    similar_products = []
    if category_items:
        # 다른 브랜드를 먼저 · 모자라면 같은 브랜드의 다른 모델로 채운다 (LG가 대부분인 통돌이 세탁기처럼 다른 브랜드가 적은 품목)
        _pool = [it for it in category_items if it.get("brand")
                 and (not model or model.upper() not in it["title"].upper())]
        _caps = [c for c in (_extract_capacity(it["title"]) for it in product_items) if c]
        _sel_cap = _extract_capacity(q) or (max(set(_caps), key=_caps.count) if _caps else None)
        _ref = price_block["min_price"] if price_block else None
        ranked = []
        for it in _pool:
            cap = _extract_capacity(it["title"])
            if _sel_cap and cap and abs(cap - _sel_cap) <= _sel_cap * 0.5:
                ranked.append((0, abs(cap - _sel_cap), it, cap))
            elif _ref and _ref * 0.5 <= it["price"] <= _ref * 2:
                ranked.append((1, abs(it["price"] - _ref), it, cap))
        _same = lambda it: bool(product_brand) and it["brand"] == product_brand
        ranked.sort(key=lambda x: (_same(x[2]), x[0], x[1]))
        _seen = set()
        for _, _, it, cap in ranked:
            if it["title"] in _seen:
                continue
            _seen.add(it["title"])
            similar_products.append({
                "title": it["title"], "brand": it["brand"], "price": it["price"], "link": it.get("link", ""),
                "image": it.get("image", ""), "model_number": _extract_model_broad(it["title"]),
                "capacity": cap if (_sel_cap and cap) else None,
            })
            if len(similar_products) == 5:
                break
        # 용량 · 가격대(절반 ~ 2배)로 3개가 안 되면 가격이 가까운 순으로 채운다 (예: 38,490원 전자레인지 · 품목 최저 84,840원)
        if len(similar_products) < 3 and _ref:
            for it in sorted(_pool, key=lambda it: (_same(it), abs(it["price"] - _ref))):
                if it["title"] in _seen:
                    continue
                _seen.add(it["title"])
                similar_products.append({
                    "title": it["title"], "brand": it["brand"], "price": it["price"], "link": it.get("link", ""),
                    "image": it.get("image", ""), "model_number": _extract_model_broad(it["title"]), "capacity": None,
                })
                if len(similar_products) == 5:
                    break

    # ── 같은 품목 안에서 이 제품의 가격 위치 (판단 없이 숫자만) ──
    price_position = None
    _cur = price_block["min_price"] if price_block else None
    _cat_prices = sorted(it["price"] for it in (category_items or []) if it.get("price"))
    if _cur and len(_cat_prices) >= 10:
        price_position = {
            "category": detected_category,
            "count": len(_cat_prices),
            "min": _cat_prices[0], "max": _cat_prices[-1], "median": _cat_prices[len(_cat_prices) // 2],
            "current": _cur,
            # 이 제품보다 싼 상품 비율 (0 = 가장 쌈 · 100 = 가장 비쌈)
            "position_pct": round(sum(1 for p in _cat_prices if p < _cur) / len(_cat_prices) * 100),
        }

    competitor_reviews = []
    if competitor:
        # 제품명으로만 찾으면 다른 품목 후기가 섞인다 (예: 에어컨 '비스포크 AI 무풍콤보' → 세탁건조기 '비스포크 AI 콤보' 후기)
        # → 모델명이 있으면 모델명으로 찾고 · 모델명이나 같은 품목 이름이 들어간 후기만 남긴다
        _comp_model = _extract_model_broad(competitor['title'])
        _comp_q = f"{_comp_model} 후기" if _comp_model else f"{competitor['title'][:40]} 후기"
        competitor_reviews = await _fetch_review_snippets(_comp_q, 8, 4)
        _cat_words = [kw for kw, c in _CATEGORY_MAP.items() if c == detected_category] or [detected_category or ""]

        def _is_same_product(r: dict) -> bool:
            txt = (r.get("title", "") + " " + r.get("text", "")).upper()
            if _comp_model and _comp_model.upper() in txt:
                return True
            return any(w and w.upper() in txt for w in _cat_words)

        competitor_reviews = [r for r in competitor_reviews if _is_same_product(r)]
        competitor_reviews = await _enrich_with_full_text(competitor_reviews[:6]) if competitor_reviews else []

    # ── RAG(pgvector) 컨텍스트 ────────────────────────────────────────────────
    rag_enhanced = False
    rag_context = ""
    try:
        from app.dependencies import get_rag_optional
        rag = get_rag_optional()
        if rag and detected_category:
            rag_chunks = await rag.query(f"{detected_category} 시장 동향 수요 전망", n_results=3)
            if rag_chunks:
                rag_context = " / ".join(c[:300] for c in rag_chunks)[:900]
                rag_enhanced = True
    except Exception as e:
        logger.warning("[search-analysis] RAG 조회 실패: %s", e)

    # ── #8 소비자 리뷰 감성 분석 (AI 프롬프트보다 먼저 계산) — 리뷰 단위로 긍/부정을
    # 태깅한 뒤, 점수·배지·목록·AI 요약을 전부 '같은 분류 기준'으로 통일한다.
    # (예전엔 부정 요약은 "부정 단어가 하나라도 있으면" 기준, 배지는 "부정>긍정 단어"
    # 기준으로 서로 달라서 "부정 0인데 왜 부정 요약이 있어?" 같은 불일치가 났었다.)
    # 단순 단어 카운트는 "소음이 거의 없다"처럼 부정 단어(소음)가 들어가도 실제로는
    # 긍정인 문장을 오분류한다 — 문맥을 읽을 수 있는 AI로 분류하고, 실패 시에만
    # 예전 키워드 카운트로 폴백한다.
    review_pool = reviews[:40]
    ai_sentiments = await _classify_reviews_sentiment(review_pool)
    tagged_reviews = []
    for i, r in enumerate(review_pool):
        sentiment = ai_sentiments[i] if ai_sentiments is not None else None
        if sentiment is None:
            p = sum(1 for w in _POS_WORDS if w in r["text"])
            n = sum(1 for w in _NEG_WORDS if w in r["text"])
            sentiment = "neg" if n > p else "pos"
        tagged_reviews.append({**r, "sentiment": sentiment})
    pos_review_count = sum(1 for r in tagged_reviews if r["sentiment"] == "pos")
    neg_review_count = sum(1 for r in tagged_reviews if r["sentiment"] == "neg")
    total_tagged = pos_review_count + neg_review_count
    sentiment_score = round(pos_review_count / total_tagged * 100) if total_tagged > 0 else None

    # ── AI 종합 분석 (단일 Groq 호출 — 실제 수집 데이터에 근거해서만 작성) ────
    neg_reviews = [r for r in tagged_reviews if r["sentiment"] == "neg"][:8]
    pos_reviews = [r for r in tagged_reviews if r["sentiment"] == "pos"][:6]
    # 검색 API 스니펫(100~150자)만으로는 실제 단점/장점 내용이 잘려서 AI가 요약할 실체가
    # 없는 경우가 잦다 — 요약 프롬프트에 실제로 쓰일 이 소수 리뷰만 원문 페이지에서 본문
    # 전체를 가져와 교체한다 (실패하면 기존 스니펫 그대로 유지, 프론트 리뷰 목록에는 영향 없음).
    neg_reviews, pos_reviews = await asyncio.gather(
        _enrich_with_full_text(neg_reviews), _enrich_with_full_text(pos_reviews)
    )

    recent = trend_data[-1]["ratio"] if trend_data else None
    prev   = trend_data[-5]["ratio"] if len(trend_data) >= 5 else (trend_data[0]["ratio"] if trend_data else None)
    change_pct = round((recent - prev) / prev * 100, 1) if recent is not None and prev else None
    forecast_change_pct = None
    if prophet_forecast and trend_data:
        base = trend_data[-1]["ratio"]
        forecast_change_pct = round((prophet_forecast[-1]["ratio"] - base) / max(base, 1) * 100, 1)
        if abs(forecast_change_pct) < 1:   # 반올림 차이는 변화로 보지 않는다 (AI가 '상승'이라고 쓰지 않게)
            forecast_change_pct = 0.0

    ai_result: dict = {}
    try:
        price_summary = (
            (f"현재 최저가 {price_block['min_price']:,}원, 역대 가격 이력이 부족해 평균가와 비교할 수 없음 "
             f"(싸다 · 비싸다고 쓰지 말 것), 가격 적정성 판단: {price_block['fairness_label']}"
             if price_block.get("history_insufficient") else
             f"지금 바로 살 수 있는 대표 최저가 {price_block['min_price']:,}원. 가격 판단은 다나와 주간 최저가 기준: "
             f"최근 주간 최저가 {price_block['judge_price']:,}원, 그 전 평균 {price_block['hist_avg_price']:,}원 "
             f"({price_block['vs_hist_pct']}% 대비, 대표가와 섞어 비교하지 말 것), 가격 적정성 판단: {price_block['fairness_label']}"
             if price_block.get("judge_basis") == "danawa_weekly" else
             f"현재 최저가 {price_block['min_price']:,}원, 역대 평균가 {price_block['hist_avg_price']:,}원 "
             f"({price_block['vs_hist_pct']}% 대비), 가격 적정성 판단: {price_block['fairness_label']}")
            + (
                f", 이력 기간 순변동 {price_block['price_change_pct']}%, "
                f"최저 {price_block['hist_min_price']:,}원~최고 {price_block['hist_max_price']:,}원 사이 "
                f"최대 {price_block['price_range_pct']}% 변동"
                if price_block['price_change_pct'] is not None else ", 가격 변동 이력 아직 부족"
            )
            if price_block else "가격 데이터 부족"
        )
        neg_text = " / ".join(r["text"][:400] for r in neg_reviews)[:3200]
        pos_text = " / ".join(r["text"][:400] for r in pos_reviews)[:2400]
        release_text = "\n".join(release_snippets)[:1500]
        verdict_label = price_block["signal"] if price_block else None

        competitor_block = ""
        if competitor:
            comp_review_text = " / ".join(r["text"][:400] for r in competitor_reviews)[:2000]
            spec_note = (
                f"(용량 {competitor['matched_capacity']}L로 검색하신 제품과 스펙이 유사)"
                if competitor.get("matched_capacity") else "(비슷한 가격대)"
            )
            competitor_block = (
                f"\n비교 대상 경쟁 제품: {competitor['brand']} - {competitor['title'][:60]} "
                f"{spec_note} (가격 {competitor['price']:,}원)\n경쟁 제품 리뷰 스니펫: {comp_review_text or '없음'}\n"
            )

        prompt = (
            f"제품/카테고리: {q} ({detected_category or '카테고리 미상'})\n"
            f"최근 관심도 변화(최근값 대비 4주 전): {change_pct if change_pct is not None else '데이터 부족'}%\n"
            f"향후 예측 관심도 변화(현재 대비 예측 끝 시점): {forecast_change_pct if forecast_change_pct is not None else '데이터 부족'}%\n"
            f"가격 정보: {price_summary}\n"
            f"출시 관련 검색 결과:\n{release_text or '검색 결과 없음'}\n"
            f"부정 리뷰 내용: {neg_text or '없음'}\n"
            f"긍정 리뷰 내용: {pos_text or '없음'}\n"
            + competitor_block
            + (f"참고 자료(내부 리서치 문서): {rag_context}\n" if rag_context else "")
            + (f"시스템이 가격·수요 추세를 종합해 이미 내린 결론: '{verdict_label}'\n" if verdict_label else "")
            + "\n위 실제 데이터만 근거로 삼아 아래 JSON만 출력하세요 (다른 텍스트 없이 순수 JSON만). "
              "제공된 데이터에 없는 내용은 절대 지어내지 말고, 근거가 없으면 해당 필드에 null을 넣으세요:\n"
            '{"release_date":"YYYY-MM 형식 또는 출시 검색 결과에서 확인 안되면 null",'
            '"launch_price":"검색 결과에 명시된 출시 당시 가격(정수, 원 단위) 또는 확인 안되면 null",'
            '"report_summary":"제품의 시장 상황을 종합한 3~4문장 리포트",'
            f'"conclusion_reason":"왜 \'{verdict_label or "관망 권장"}\' 결론인지 가격·수요 근거로 든 1~2문장",'
            '"price_fairness_reason":"가격 적정성 판단 이유 1~2문장",'
            '"selected_pros":["선택한 제품의 장점 2~3개. 가격/가격 적정성은 시스템이 별도로 채우니 "'
            '"절대 언급하지 말고 리뷰·기능·디자인 등 가격 이외의 내용만 쓰세요. 리뷰 스니펫 문장을 그대로 "'
            '"베끼지 말고 핵심만 짧게 새로 쓰세요 — 스니펫이 문장 중간에 잘려 있으면 그 리뷰는 무시하세요. "'
            '"리뷰에 없는 수치·통계(예: \'92%의 고객이\')는 절대 지어내지 마세요"],'
            '"selected_cons":["선택한 제품의 단점 2~3개. 위와 동일하게 가격/가격 적정성 언급 금지, 원문 "'
            '"그대로 베끼기 금지, 잘린 스니펫 무시, 없는 수치 지어내기 금지 규칙 모두 적용"],'
            '"competitor_pros":["위에 지정된 단 하나의 경쟁 제품에 대한 장점만 2~3개. 가격은 언급하지 "'
            '"말고, 경쟁 제품 리뷰 스니펫에 다른 모델명이 섞여 있어도 그 모델은 언급하지 말고 지정된 "'
            '"경쟁 제품 얘기만 하세요. 리뷰 문장을 그대로 베끼지 말고 핵심만 새로 쓰고, 없는 수치·통계는 "'
            '"지어내지 마세요. 비교 대상 없으면 빈 배열"],'
            '"competitor_cons":["같은 단 하나의 경쟁 제품에 대한 단점만 2~3개, 가격/다른 모델 언급 금지, "'
            '"원문 그대로 베끼기 금지, 없는 수치 지어내기 금지. 비교 대상 없으면 빈 배열"],'
            '"recommended":"selected 또는 competitor, 비교 대상 없으면 null",'
            '"recommendation_reason":"두 제품 중 하나를 추천하는 이유 1~2문장, 비교 대상 없으면 null",'
            '"positive_summary":"긍정 리뷰에 적힌 구체적인 장점(예: 대용량, 조용함, 디자인 등)만 골라 "'
            '종합한 2~3문장 요약. 리뷰가 \'장점을 알려주겠다/정리해보겠다\'는 말만 있고 실제 구체적인 내용이 '
            '스니펫에 안 담겨 있으면 그런 리뷰는 무시하고, 구체적인 내용이 하나도 없으면 null",'
            '"negative_summary":"부정 리뷰에 적힌 구체적인 단점/불만(예: 소음, 고장, 좁은 공간 등)만 골라 '
            '종합한 2~3문장 요약. 리뷰가 \'단점을 알려주겠다/까발리겠다\'는 말만 있고 실제 구체적인 내용이 '
            '스니펫에 안 담겨 있으면 그런 리뷰는 무시하고, 구체적인 내용이 하나도 없으면 null"}\n'
            "conclusion_reason과 price_fairness_reason은 반드시 시스템이 낸 결론/적정성 판단과 같은 방향으로 쓰세요. "
            + f"이 제품의 다나와 등록월(출시 시점 근사)은 {(danawa_result or {}).get('release_date') or '확인 안됨'}이고 오늘은 {today.isoformat()}입니다. "
            "출시 후 1년이 지났거나 출시 시점을 모르면 '신제품'이라고 쓰지 마세요. "
            "positive_summary/negative_summary는 위에 제공된 리뷰 내용에 없는 내용은 절대 지어내지 마세요. "
            + (
                "selected_pros/selected_cons/competitor_pros/competitor_cons에는 가격이나 '가격 적정성' "
                "얘기를 절대 넣지 마세요 — 두 제품의 실제 가격 비교는 시스템이 정확한 숫자로 별도로 붙입니다."
                if competitor else ""
            )
        )
        resp = await _groq_create(
            messages=[
                {"role": "system", "content": (
                    "당신은 B2B 가전 유통 바이어를 위한 시장 분석 어드바이저입니다. 제공된 실제 데이터에만 근거해 "
                    "순수 JSON으로 답하세요. JSON의 모든 문자열 값(요약, 이유, 장단점 등)은 예외 없이 반드시 "
                    "한국어로만 작성하세요 — 영어나 다른 언어로 쓰면 안 됩니다."
                )},
                {"role": "user", "content": prompt},
            ],
            max_tokens=4000, temperature=0.2,
        )
        raw = resp.choices[0].message.content.strip()
        if "```" in raw:
            raw = re.sub(r'```(?:json)?\s*', '', raw).replace('```', '').strip()
        start_i, end_i = raw.find('{'), raw.rfind('}')
        if start_i != -1 and end_i > start_i:
            ai_result = json.loads(raw[start_i:end_i + 1])
    except Exception as e:
        logger.warning("[search-analysis] AI 분석 실패: %s", e)

    def _clean_list(val):
        if not isinstance(val, list):
            return []
        return [x for x in val if _clean_ai_text(x)]

    _PRICE_MENTION_RE = re.compile(r'[\d,]{4,}\s*원|가격')

    def _drop_fairness_leak(items: list[str]) -> list[str]:
        """가격/가격 적정성 언급은 AI가 틀리기 쉬워(폴라리티 반전, 다른 제품 가격과 혼동)
        시스템이 정확한 숫자로 별도 처리한다 — 프롬프트 지시를 안 지키는 경우를 대비한 최후 방어선."""
        return [x for x in items if not _PRICE_MENTION_RE.search(x)]

    def _drop_other_model_mentions(items: list[str], comp: dict) -> list[str]:
        """경쟁 제품 리뷰 스니펫에 다른 모델명이 섞여 들어와, AI가 지정된 단 하나의 경쟁
        제품이 아니라 다른 용량의 제품을 언급하는 걸 걸러내는 최후 방어선."""
        cap = (comp or {}).get("matched_capacity") or _extract_capacity((comp or {}).get("title", ""))
        if not cap:
            return items
        out = []
        for x in items:
            other_caps = [int(c) for c in re.findall(r'(\d{2,4})\s*[Ll리]', x)]
            if other_caps and cap not in other_caps:
                continue
            out.append(x)
        return out

    def _drop_raw_echo_items(items: list[str], source_reviews: list[dict]) -> list[str]:
        """리뷰 스니펫이 문장 중간에 잘려 있으면, AI가 장단점을 뽑아내는 대신 잘린 원문
        문장을 그대로 항목으로 넣는 경우가 있다 (예: '...단점까지 싹 다 까발리는 투명한 한'
        처럼 문장이 안 끝난 채로 단점 항목에 들어감) — 원문과 35자 이상 겹치면 버린다."""
        out = []
        for x in items:
            if any(
                text[i:i + 35] and text[i:i + 35] in x
                for r in source_reviews
                for text in [r["text"]]
                for i in range(0, max(len(text) - 35, 0) + 1, 10)
            ):
                continue
            out.append(x)
        return out

    # 출시일도 다나와 등록월(실제 스크래핑 값)을 최우선으로 신뢰 — 뉴스/블로그 검색은 대부분
    # "출시일"을 명시하지 않아 신뢰도가 낮으므로 다나와에 없을 때만 보조로 사용
    release_date = (danawa_result or {}).get("release_date")
    if not release_date and AI_FACTS:
        release_date = ai_result.get("release_date") if isinstance(ai_result.get("release_date"), str) else None

    # 출시가는 다나와 실스크래핑 값을 최우선으로 신뢰 — AI 추출은 실제 검색 결과가 있을 때만 보조로 사용
    launch_price = price_block.get("launch_price") if price_block else None
    launch_price_source = "danawa" if launch_price else None
    if launch_price is None and AI_FACTS:
        ai_launch_price = ai_result.get("launch_price")
        if isinstance(ai_launch_price, str):
            digits = re.sub(r'[^\d]', '', ai_launch_price)
            launch_price = int(digits) if digits else None
        elif isinstance(ai_launch_price, (int, float)):
            launch_price = int(ai_launch_price)
        if launch_price:
            launch_price_source = "news"   # 출시 관련 뉴스 · 블로그에서 AI가 찾은 값

    report_summary = _clean_ai_text(ai_result.get("report_summary"))
    conclusion_reason = _clean_ai_text(ai_result.get("conclusion_reason")) or (
        {
            "buy":   f"현재 최저가가 역대 평균가 대비 {abs(price_block['vs_hist_pct'])}% 저렴해 매입 적기입니다.",
            "wait":  f"현재 최저가가 역대 평균가 대비 {price_block['vs_hist_pct']}% 비싸 가격 하락을 기다리는 편이 좋습니다.",
            "avoid": f"가격이 역대 평균가 대비 {price_block['vs_hist_pct']}% 비싼데 관심도까지 하락 추세라 매입을 권하지 않습니다.",
        }[price_block["signal_type"]] if price_block else "가격 데이터가 부족해 판단하기 어렵습니다."
    )
    # 가격 변동 이유는 AI에게 묻지 않는다 — 근거 없이 '프로모션과 재고 조정으로 하락한 것으로 추정' 같은 문장을 지어냈다
    price_change_reason = (
        (
            f"최근 이력 동안 최저 {price_block['hist_min_price']:,}원~최고 {price_block['hist_max_price']:,}원 "
            f"사이를 오가며 최대 {price_block['price_range_pct']}% 변동했고, 이력 기간 순변동은 {price_block['price_change_pct']}%입니다."
        )
        if price_block and price_block.get("price_change_pct") is not None and price_block.get("price_range_pct") is not None
        else None
    )
    if price_block and price_block.get("judge_basis") == "danawa_weekly" and not price_block.get("history_insufficient"):
        _vs = price_block["vs_hist_pct"]
        ai_result["price_fairness_reason"] = (
            f"다나와 주간 최저가 기준으로 판단했어요. 최근 주간 최저가 {price_block['judge_price']:,}원이 "
            f"그 전 평균 {price_block['hist_avg_price']:,}원보다 {abs(_vs)}% {'낮아요' if _vs < 0 else '높아요' if _vs > 0 else '같아요'}. "
            f"주간 최저가에는 지역 한정 · 카드 할인 같은 조건부 특가가 섞여 있어서 "
            f"지금 바로 살 수 있는 대표 최저가({price_block['min_price']:,}원)와는 차이가 있어요."
        )
    if price_block and price_block.get("history_insufficient"):
        _insufficient_msg = "가격 이력이 아직 부족해 지금 가격이 싼지 비싼지 판단하기 어려워요. 매일 가격을 모으고 있어요."
        conclusion_reason = _insufficient_msg + " 그래서 지금은 관망을 권합니다."
        ai_result["price_fairness_reason"] = _insufficient_msg
    price_fairness_reason = _clean_ai_text(ai_result.get("price_fairness_reason")) or (
        f"현재가가 이력 평균 대비 {price_block['vs_hist_pct']}%로 {price_block['fairness_label']}입니다." if price_block else None
    )
    # "AI 수요 예측"은 검색 관심도(브랜드/제품라인 단위까지만 실재하는 데이터 — 완전한
    # 모델명으로는 데이터랩 검색량이 0건인 걸 직접 확인함) 대신, 이 정확한 단일 제품(SKU)
    # 자체의 실제 가격 이력(다나와+DB로 이 제품만 추적)을 기준으로 삼는다. 검색량 기반으로는
    # 같은 브랜드/라인의 다른 제품이 전부 같은 수치를 보일 수밖에 없었지만, 가격 이력은
    # 제품마다 실제로 다른 진짜 시계열이라 SKU별로 다른 값이 나온다.
    price_trend_pct = None
    demand_headline = None
    demand_reason = None
    price_fc = (forecast_model_price(price_block["price_history"], price_block["judge_price"])
                if price_block and SHOW_FORECAST else None)
    if price_block and len(price_block["price_history"]) >= 2:
        price_trend_pct = price_block["price_change_pct"]
        # 방향은 숫자(순변동)와 같은 기준으로 정한다 — 예전엔 회귀 기울기로 정해서
        # "상승세인데 순변동 -2.7%"처럼 한 문장 안에서 모순이 생겼다 (±1% 안은 보합)
        _p_dir = "하락" if price_trend_pct <= -1 else ("상승" if price_trend_pct >= 1 else "보합")
        demand_headline = (
            f"이 제품의 실제 가격은 이력 기간 동안 "
            f"{ {'하락': '내렸으며', '상승': '올랐으며'}.get(_p_dir, '거의 변하지 않았으며') } 순변동은 "
            f"{'+' if price_trend_pct >= 0 else ''}{price_trend_pct}%입니다."
        )
        # demand_reason은 AI에 맡기지 않고 항상 규칙 기반으로 만든다 — AI가 여기서도
        # (프롬프트 지시에도 불구하고) 낡은 "관심도" 언어를 섞어 headline의 실제 가격
        # 수치와 모순되는 문장을 만드는 경우가 있어(예: "가격은 안정적" vs 실제 +16.9%),
        # 이 필드는 실제 숫자로만 채운다.
        demand_reason = (
            f"최저 {price_block['hist_min_price']:,}원~최고 {price_block['hist_max_price']:,}원 사이에서 "
            f"등락(변동폭 {price_block['price_range_pct']}%)했고, "
            # 처음 · 끝 두 값만 비교한 순변동으로 '계속 낮아지는 추세라 매수에 유리'라고 단정했다가
            # 오르내린 이력(120만 → 90만 → 120만 → 114만)이나 '매입 추천하지 않음' 결론과 어긋났다
            # → 해석 없이 지금 가격이 역대 평균과 어떤지만 말한다 (매입 판단은 결론 칸이 한다)
            + f"지금 가격은 역대 평균가보다 {abs(price_block['vs_hist_pct'])}% "
            + ("낮습니다." if price_block["vs_hist_pct"] < 0 else "높습니다." if price_block["vs_hist_pct"] > 0 else "같습니다.")
        )
    if price_fc:
        # '수요 예측' 칸은 이 모델의 가격 예상 범위로 보여준다 (모델별 판매량은 구할 수 있는 데이터가 없다)
        demand_headline = f"다음 4주 이 모델 가격은 {int(price_fc['range_low']):,}원~{int(price_fc['range_high']):,}원 사이로 예상돼요."
        demand_reason = (
            f"최근 {price_fc['weeks']}주 동안 최저가는 {price_fc['low']:,}원~{price_fc['high']:,}원이었고, "
            + (f"지금보다 5% 이상 싼 주가 {price_fc['cheaper_weeks']}번 있었어요."
               if price_fc["cheaper_weeks"] else "지금보다 5% 이상 싼 주는 없었어요.")
        )

    selected_pros = _drop_raw_echo_items(_drop_fairness_leak(_clean_list(ai_result.get("selected_pros"))), pos_reviews + neg_reviews)
    selected_cons = _drop_raw_echo_items(_drop_fairness_leak(_clean_list(ai_result.get("selected_cons"))), pos_reviews + neg_reviews)
    competitor_pros = _drop_raw_echo_items(
        _drop_fairness_leak(_drop_other_model_mentions(_clean_list(ai_result.get("competitor_pros")), competitor)), competitor_reviews
    ) if competitor else []
    competitor_cons = _drop_raw_echo_items(
        _drop_fairness_leak(_drop_other_model_mentions(_clean_list(ai_result.get("competitor_cons")), competitor)), competitor_reviews
    ) if competitor else []

    # 가격 비교는 AI에 맡기면 극성(장점/단점)을 반대로 쓰거나 엉뚱한 제품 가격과 헷갈리는 경우가
    # 있어, 실제 숫자로 시스템이 직접 비교해 정확한 방향으로만 장단점에 덧붙인다.
    if competitor and price_block:
        sel_price, comp_price = price_block["min_price"], competitor["price"]
        if sel_price < comp_price:
            diff = comp_price - sel_price
            selected_pros.append(f"경쟁 제품보다 {diff:,}원 저렴합니다.")
            competitor_cons.append(f"검색하신 제품보다 {diff:,}원 비쌉니다.")
        elif sel_price > comp_price:
            diff = sel_price - comp_price
            selected_cons.append(f"경쟁 제품보다 {diff:,}원 비쌉니다.")
            competitor_pros.append(f"검색하신 제품보다 {diff:,}원 저렴합니다.")

    def _is_raw_echo(summary: str | None, source_reviews: list[dict]) -> bool:
        """리뷰 스니펫이 잘려서 실제 불만/장점 내용이 없으면, AI가 요약 대신 원문 티저
        문장을 그대로 베껴 쓰는 경우가 있다 — 원문 리뷰 문장 하나를 통째로(35자 이상)
        베낀 경우만 원문 재탕으로 보고 버린다. 짧은 문구 재사용은 정상적인 요약에서도
        흔하므로(예: '소모품 교체 비용') 임계값을 낮게 잡으면 정상 요약까지 오탐한다."""
        if not summary:
            return False
        for r in source_reviews:
            text = r["text"]
            for i in range(0, max(len(text) - 35, 0) + 1, 10):
                if text[i:i + 35] and text[i:i + 35] in summary:
                    return True
        return False

    recommended = ai_result.get("recommended") if ai_result.get("recommended") in ("selected", "competitor") else None
    recommendation_reason = _clean_ai_text(ai_result.get("recommendation_reason"))
    positive_summary = _clean_ai_text(ai_result.get("positive_summary")) if pos_reviews else None
    negative_summary = _clean_ai_text(ai_result.get("negative_summary")) if neg_reviews else None
    if _is_raw_echo(positive_summary, pos_reviews):
        positive_summary = None
    if _is_raw_echo(negative_summary, neg_reviews):
        negative_summary = None

    # 공공데이터: 날씨 · 미세먼지와 검색량 / 소비자원 안전사고 TOP 3 (services/public_insights.py)
    from app.services.public_insights import safety_top, weather_signal
    try:
        # 날씨와의 관계는 제품 라인('삼성 비스포크 AI')보다 품목('에어컨') 검색량이 정확하다
        #   — 제품 라인은 신제품 · 광고 때문에 튀어서 날씨와 상관이 흐려진다
        cat_weekly = await _fetch_weekly_cached(detected_category)
        weather_info, safety_info = await asyncio.gather(
            weather_signal(detected_category, cat_weekly or train_data or trend_data,
                           detected_category if cat_weekly else trend_keyword),
            safety_top(detected_category),
        )
    except Exception as e:
        logger.warning("[search-analysis] 공공데이터 계산 실패: %s", e)
        weather_info, safety_info = None, None

    result = {
        "query": q,
        "category": detected_category,
        "trend_keyword": trend_keyword,
        "weather_signal": weather_info,
        "safety_top": safety_info,
        "model_number": model,

        # 1. 제품 기본 정보
        "product_info": {
            "name": q,
            "brand": product_brand,
            "image": product_image,
            "release_date": release_date,
            "launch_price": launch_price,             # 진짜 출시가만 (다나와 출시가 · 출시 기사) — 없으면 null
            "launch_price_source": launch_price_source,
            "max_price_24m": price_block.get("max_price_24m") if price_block else None,   # 출시가가 없을 때 대신 보여줄 값
            "current_price": price_block["min_price"] if price_block else None,
        },

        # 2. AI 종합 리포트
        "ai_report": {
            "summary": report_summary,
            "conclusion": price_block["signal_type"] if price_block else None,
            "conclusion_label": price_block["signal"] if price_block else "데이터 부족",
            "conclusion_reason": conclusion_reason,
        },

        # 3. 판매량/검색량 추이 (예측 차트 재사용 — 응답 키 이름 prophet_forecast는 프런트 호환 위해 유지)
        "interest_forecast": {
            "history":          trend_data,
            "linear_trend":     linear_trend_pts,
            "prophet_forecast": prophet_forecast,
            "model":            forecast_label,
            "rag_enhanced":     rag_enhanced,
            "reason":           interest_reason,
        },
        "sales_forecast": {
            "history":          sales_trend_data,
            "linear_trend":     sales_linear_trend_pts,
            "prophet_forecast": sales_prophet_forecast,
            "reason":           sales_reason,
        },

        # 4. 가격 변동 분석
        "price_change": {
            "history": price_block["price_history"] if price_block else [],
            "change_pct": price_block["price_change_pct"] if price_block else None,
            "range_pct": price_block["price_range_pct"] if price_block else None,
            "reason": price_change_reason,
            "note": price_block.get("history_note") if price_block else None,   # 다나와 주간 기록(참고)이면 안내
        },

        # 5. 가격 적정성 분석
        "price_fairness": {
            "type":  price_block["fairness_type"] if price_block else None,
            "label": price_block["fairness_label"] if price_block else "데이터 부족",
            "vs_hist_pct": price_block["vs_hist_pct"] if price_block else None,
            # 카드의 '현재가'는 판단에 쓴 가격 (주간 기준이면 최근 주간 최저가) · 대표가는 listed_price
            "current_price": price_block["judge_price"] if price_block else None,
            "listed_price": price_block["min_price"] if price_block else None,
            "basis": price_block["judge_basis"] if price_block else None,
            "basis_label": ("다나와 주간 최저가 기준" if price_block and price_block["judge_basis"] == "danawa_weekly"
                            else "현재 최저가 기준") if price_block else None,
            "hist_avg_price": price_block["hist_avg_price"] if price_block else None,
            "malls": price_block["malls"] if price_block else [],
            "reason": price_fairness_reason,
        },

        # 6. AI 수요 예측 (이 제품 고유의 실제 가격 이력 기준)
        "demand_forecast": {
            "headline": demand_headline,
            "reason": demand_reason,
            "price_trend_pct": price_trend_pct,
            # 이 모델 가격 예측 (주별 최저가 · 4주 예상 범위) — 6주 미만이면 null
            "price_forecast": price_fc,
        },

        # 7. 경쟁 제품 비교
        # 실제 데이터 화면용: 같은 품목 가격 위치 · 비슷한 제품 목록
        "price_position": price_position,
        "similar_products": similar_products,

        "competitor_comparison": {
            "competitor": competitor,
            "selected_pros": selected_pros,
            "selected_cons": selected_cons,
            "competitor_pros": competitor_pros,
            "competitor_cons": competitor_cons,
            "recommended": recommended,
            "recommendation_reason": recommendation_reason,
        },

        # 8. 소비자 리뷰 감성 분석
        "review_sentiment": {
            "score": sentiment_score,
            "pos": pos_review_count,
            "neg": neg_review_count,
            "reviews": tagged_reviews,
            "positive_summary": positive_summary,
            "negative_summary": negative_summary,
        },
    }

    # AI 호출이 실패해서 ai_result가 비어있으면(리포트/장단점/요약이 텅 빈 결과) 정상 TTL로
    # 캐싱하면 다음 요청들이 전부 이 실패 결과를 그대로 재사용하게 된다 — 일시적 장애(레이트
    # 리밋 등)일 수 있으니 짧은 TTL만 주고 곧 재시도되게 한다.
    _ttl = _GROQ_TTL if ai_result else 60
    _GROQ_CACHE[_ck] = (_time.time() + _ttl, result)
    return result


# ── 예측 모델 품목별 자동 선택 (백테스트) ───────────────────────────────────────
_BACKTEST_CATEGORIES = ["냉장고", "세탁기", "건조기", "에어컨", "공기청정기",
                        "로봇청소기", "식기세척기", "TV", "제습기", "가습기"]
MODEL_CHOICE_KEY = "forecast_model_choice:v1"


def _mape(actual: list[float], pred: list[float]) -> float | None:
    from app.services.forecast_models import mape
    m = mape(actual, pred)
    return round(m, 1) if m is not None else None


async def _fetch_weekly(keyword: str, days: int) -> list[dict]:
    today = date.today()
    body = {
        "startDate": (today - timedelta(days=days)).strftime("%Y-%m-%d"),
        "endDate":   today.strftime("%Y-%m-%d"),
        "timeUnit":  "week",
        "keywordGroups": [{"groupName": keyword, "keywords": [keyword]}],
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post("https://openapi.naver.com/v1/datalab/search", json=body,
                                 headers={**NAVER_HEADERS, "Content-Type": "application/json"})
    res = resp.json().get("results", [])
    return res[0]["data"][:-1] if res else []   # 이번 주는 아직 덜 쌓여 제외


_WEEKLY_CACHE: dict[tuple[str, str], list[dict]] = {}


async def _fetch_weekly_cached(keyword: str | None) -> list[dict]:
    """품목 검색량 4년치 — 하루 동안 메모리에 둔다 (품목 10여 개 × 200주라 작음)."""
    if not keyword:
        return []
    key = (keyword, date.today().isoformat())
    if key not in _WEEKLY_CACHE:
        try:
            data = await _fetch_weekly(keyword, FORECAST_TRAIN_DAYS)
        except Exception as e:
            logger.warning("[weather] %s 검색량 조회 실패: %s", keyword, e)
            return []
        for k in [k for k in _WEEKLY_CACHE if k[1] != key[1]]:
            _WEEKLY_CACHE.pop(k, None)
        _WEEKLY_CACHE[key] = data
    return _WEEKLY_CACHE[key]


async def refresh_model_choice() -> dict:
    """품목마다 후보 모델을 과거 4개 시점에서 백테스트해 오차가 가장 작은 모델을 골라 캐시에 저장한다.
    하루 1번 새벽 수집 때 실행 — 사용자 요청 중에는 저장된 선택만 꺼내 쓴다."""
    from app.services.forecast_models import MODEL_LABELS, best_model, evaluate
    from app.services.naver_cache import set_db_cache
    choice = {}
    for cat in _BACKTEST_CATEGORIES:
        try:
            data = await _fetch_weekly(cat, FORECAST_TRAIN_DAYS)
        except Exception as e:
            logger.warning("[model-select] %s 데이터 조회 실패: %s", cat, e)
            continue
        if len(data) < 60:
            continue
        scores = await asyncio.to_thread(evaluate, data, _run_forecast_sync)
        if not scores:
            continue
        m = best_model(scores)
        choice[cat] = {"model": m, "label": MODEL_LABELS[m], "scores": scores}
        await asyncio.sleep(0.3)
    if choice:
        await set_db_cache(MODEL_CHOICE_KEY, {"choice": choice, "updated": date.today().isoformat()}, ttl_hours=24 * 8)
    return choice


async def get_model_choice(category: str | None) -> tuple[str, str]:
    from app.services.forecast_models import MODEL_LABELS
    from app.services.naver_cache import get_db_cache_stale
    try:
        cached = await get_db_cache_stale(MODEL_CHOICE_KEY)
        c = ((cached or {}).get("choice") or {}).get(category or "")
        if c and c.get("model") in MODEL_LABELS:
            return c["model"], MODEL_LABELS[c["model"]]
    except Exception:
        pass
    return "hw", MODEL_LABELS["hw"]


@router.get("/backtest")
async def backtest_forecast(_: dict = Depends(require_admin)):
    """품목별로 후보 모델의 백테스트 오차(MAPE %)를 비교하고 선택 결과를 갱신한다 (관리자 전용)."""
    choice = await refresh_model_choice()
    def avg(model):
        vals = [c["scores"][model] for c in choice.values() if model in c["scores"]]
        return round(sum(vals) / len(vals), 1) if vals else None
    from app.services.forecast_models import MODEL_LABELS
    selected = [c["scores"][c["model"]] for c in choice.values()]
    return {
        "method": "품목마다 끝에서 8 · 16 · 24 · 32주 전 4개 시점에서 8주를 가리고 예측해 평균 오차 비교",
        "avg_mape_by_model": {MODEL_LABELS[m]: avg(m) for m in MODEL_LABELS},
        "avg_mape_selected": round(sum(selected) / len(selected), 1) if selected else None,
        "categories": choice,
    }


@router.get("/backtest-weather")
async def backtest_weather(_: dict = Depends(require_admin)):
    """1주 앞 예측에 '지난주 날씨가 작년보다 얼마나 달랐나'를 반영하면 오차가 줄어드는지 품목별로 비교 (관리자 전용).
    미세먼지는 에어코리아가 최근 3개월만 줘서 작년 비교가 안 돼 기온 · 습도 품목만 한다."""
    from app.services.forecast_models import MODEL_LABELS, evaluate_weather
    from app.services.public_insights import WEATHER_VARS, load_weekly_weather
    out = {}
    for cat, spec in WEATHER_VARS.items():
        if spec[0] == "pm25":
            continue
        try:
            data = await _fetch_weekly(cat, FORECAST_TRAIN_DAYS)
        except Exception as e:
            out[cat] = {"error": f"검색량 조회 실패: {e}"}
            continue
        loaded = await load_weekly_weather(cat, [d["period"] for d in data])
        if not data or not loaded or not loaded[0]:
            out[cat] = {"error": "날씨 데이터 없음"}
            continue
        model, _label = await get_model_choice(cat)
        res = await asyncio.to_thread(evaluate_weather, data, loaded[0], model, _run_forecast_sync)
        out[cat] = ({"weather_var": spec[1], "base_model": MODEL_LABELS[model], **res}
                    if res else {"error": "비교할 주가 부족함"})
        await asyncio.sleep(0.3)
    ok = [v for v in out.values() if "base_mape" in v]
    return {
        "method": "마지막 26주를 한 주씩 1주 앞 예측 · 기본 모델 vs 기본 모델 × (1 + β × 지난주 날씨의 작년 대비 차이)",
        "avg_base_mape": round(sum(v["base_mape"] for v in ok) / len(ok), 1) if ok else None,
        "avg_weather_mape": round(sum(v["weather_mape"] for v in ok) / len(ok), 1) if ok else None,
        "categories": out,
    }


@router.get("/public-data-status")
async def public_data_status(_: dict = Depends(require_admin)):
    """공공데이터 캐시에 무엇이 몇 건 쌓였는지 확인 (관리자 전용)."""
    from app.services.naver_cache import get_db_cache_stale
    from app.services.public_data import KEMCO_CACHE_PREFIX, _KCA_CATEGORIES, _KEMCO_CAT_PATH_MAP
    status = {}
    for key in ("ext:kma:history", "ext:airkorea:history"):
        c = await get_db_cache_stale(key)
        items = (c or {}).get("items") or []
        status[key] = {"count": len(items), "first": items[0]["date"] if items else None,
                       "last": items[-1]["date"] if items else None}
    status["kca_fields"] = ((await get_db_cache_stale("ext:kca:_fields")) or {}).get("keys")
    for cat in _KCA_CATEGORIES:
        c = await get_db_cache_stale(f"ext:kca:{cat}")
        status[f"ext:kca:{cat}"] = len((c or {}).get("items") or [])
    for cat in _KEMCO_CAT_PATH_MAP:
        c = await get_db_cache_stale(f"{KEMCO_CACHE_PREFIX}{cat}") or {}
        status[f"kemco:{cat}"] = {"models": len(c.get("map", {})), "power": len(c.get("power", {})),
                                  "cost": len(c.get("cost", {})), "fields": c.get("sample")}
    return status
