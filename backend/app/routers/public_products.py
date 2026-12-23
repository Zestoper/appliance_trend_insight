"""조달청 나라장터쇼핑몰에 등록된 제품 목록 (공공기관 계약 가격).

판매처 최저가와 기준이 다른 가격이라 상품 검색(/api/naver/products)과 섞지 않고 따로 내려준다.
응답 모양은 상품 검색과 같아서 화면이 같은 카드 · 필터를 그대로 쓴다.
"""
from fastapi import APIRouter, Query

from app.services import g2b_shop

router = APIRouter()


@router.get("/api/public-products")
async def public_products(
    category: str = Query("", max_length=50),
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    display: int = Query(15, ge=1, le=100),
    sort: str = Query("sim"),
):
    """품목이나 검색어로 찾는다. 자료를 못 읽으면 빈 목록 — 화면은 이 탭을 숨긴다."""
    empty = {"items": [], "total": 0, "page": page, "display": display, "updated_at": None}
    if not category.strip() and not q.strip():
        return empty
    try:
        items = g2b_shop.ordered(g2b_shop.match(await g2b_shop.all_items(), category.strip(), q.strip()), sort)
        at = await g2b_shop.updated_at()
    except Exception as e:
        print(f"[public-products] 조달청 제품 조회 실패: {type(e).__name__}: {e}")
        return empty
    start = (page - 1) * display
    return {**empty, "items": items[start:start + display], "total": len(items), "updated_at": at}
