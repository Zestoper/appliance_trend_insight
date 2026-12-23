"""상품명으로 품목 · 브랜드 · 모델명을 알아낸다 (검색 · 가격 알림 · 제품 상세가 같이 쓴다)."""
import asyncio
import logging
import re

from app.config import _CATEGORY_MAP
from app.utils.helpers import extract_model_number

logger = logging.getLogger(__name__)

# 국내 가전 모델명(예: LG "S656P003")은 앞 글자가 1개뿐인 경우가 많아 공용 유틸의
# extract_model_number(최소 2글자 접두 요구)로는 못 잡는다 — 공용 유틸은 다른 곳에서도
# 쓰이므로 건드리지 않고, 경쟁 제품 모델명 추출에만 쓸 더 넓은 정규식을 따로 둔다.
_MODEL_CANDIDATE_RE = re.compile(r'[A-Z]{1,5}\d{1,4}[A-Z0-9]{2,12}')


def _extract_model_broad(title: str):
    candidates = [c for c in _MODEL_CANDIDATE_RE.findall(title.upper()) if len(c) >= 6]
    return candidates[0] if candidates else None

# "사용후기" 검색에 실제 리뷰가 아니라 판매자/블로거의 홍보·특가 안내 글이 섞여 들어오면
# 진짜 사용 경험이 아닌 이벤트/할인 문구가 감성 분류를 오염시킨다 (예: 정보성 안내 문구가
# 부정으로 오분류되는 문제) — 리뷰 풀에 들어가기 전에 걸러낸다.
_PROMO_KW = ["핫딜", "특가", "이벤트", "페스티벌", "상품권", "무료설치", "쿠폰", "사은품", "증정", "혜택가", "혜택을"]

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
        logger.warning("[category] 다나와 카테고리 확인 실패 [%s]: %s", query[:40], e)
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
