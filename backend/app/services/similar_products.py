"""제품 상세의 '비슷한 제품' — 같은 품목에서 크기와 가격이 가까운 실제 판매 상품을 고른다.

- 가격이 절반 미만이거나 2배를 넘으면 비슷하다고 보지 않는다.
- 두 제품 모두 이름에 크기(L · kg · 인치 · 평)가 있으면 크기 차이가 30%를 넘는 것도 뺀다.
- 다른 브랜드를 먼저 보여 주고 모자라면 같은 브랜드로 채운다.
- 조건에 맞는 게 적으면 적은 대로 돌려준다 (비슷하지 않은 제품으로 채우지 않는다).
"""
import re

MAX_SIMILAR = 5
PRICE_MIN, PRICE_MAX = 0.5, 2.0
SIZE_DIFF = 0.3

_SIZE_PATTERNS = (
    ("L", re.compile(r"(\d{1,4}(?:\.\d+)?)\s*(?:L|리터|ℓ)(?![A-Za-z0-9])", re.I)),
    ("kg", re.compile(r"(\d{1,3}(?:\.\d+)?)\s*kg", re.I)),
    ("인치", re.compile(r"(\d{2,3})\s*(?:인치|형(?![가-힣]))")),
    ("평", re.compile(r"(\d{1,3}(?:\.\d+)?)\s*평")),
    ("cm", re.compile(r"(\d{2,3}(?:\.\d+)?)\s*cm", re.I)),
)


def sizes_of(title: str) -> dict[str, float]:
    """제품명에 적힌 크기. 예: "삼성 드럼세탁기 21kg" → {"kg": 21.0}"""
    out = {}
    for unit, pattern in _SIZE_PATTERNS:
        m = pattern.search(title or "")
        if m and float(m.group(1)) > 0:
            out[unit] = float(m.group(1))
    return out


def _size_gap(mine: dict[str, float], other: dict[str, float]) -> float | None:
    """크기 차이 비율. 같은 단위로 견줄 수 없으면 None."""
    for unit, value in mine.items():
        if unit in other:
            return abs(other[unit] - value) / value
    return None


def _norm(text: str) -> str:
    return re.sub(r"[^0-9A-Z가-힣]", "", (text or "").upper())


def pick_similar(items: list[dict], title: str, price: int, brand_of, model: str | None = None,
                 product_id: str | None = None, limit: int = MAX_SIMILAR) -> list[dict]:
    """items: 같은 품목의 검색 결과 / brand_of: 상품 하나를 받아 브랜드 이름을 돌려주는 함수"""
    my_brand = brand_of({"title": title})
    my_sizes = sizes_of(title)
    my_name, my_model = _norm(title), _norm(model or "")

    ranked, seen = [], set()
    for it in items:
        name, cost = _norm(it.get("title")), it.get("price") or 0
        if not name or name in seen or name == my_name:
            continue
        if product_id and str(it.get("id")) == str(product_id):
            continue
        if my_model and my_model in name:      # 같은 모델의 다른 판매 상품
            continue
        if not price * PRICE_MIN <= cost <= price * PRICE_MAX:
            continue
        gap = _size_gap(my_sizes, sizes_of(it["title"]))
        if gap is not None and gap > SIZE_DIFF:
            continue
        seen.add(name)
        same_brand = bool(my_brand) and brand_of(it) == my_brand
        # 다른 브랜드 → 크기를 견줄 수 있는 것 → 크기가 가까운 순 → 가격이 가까운 순
        ranked.append((same_brand, gap is None, gap or 0, abs(cost - price), len(ranked), it))
    ranked.sort(key=lambda r: r[:5])
    return [r[-1] for r in ranked[:limit]]
