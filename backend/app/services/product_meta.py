"""제품 사진 · 브랜드 · 품목 저장소 (product_meta).

가격 이력(product_price_history)에는 이름과 가격만 쌓여서 메인 "지금 사기 좋은 가전"에 사진을 붙일 수 없었다.
매일 가격 수집 때 다나와 · 에누리 결과에 있는 사진 · 브랜드 · 품목을 제품 key별로 같이 저장해 둔다.
"""
import logging

logger = logging.getLogger(__name__)
_table_ready = False


async def _ensure_table():
    global _table_ready
    if _table_ready:
        return
    from app.database import execute
    await execute(
        "CREATE TABLE IF NOT EXISTS product_meta ("
        " product_key TEXT PRIMARY KEY,"
        " image TEXT,"
        " brand TEXT,"
        " category TEXT,"
        " updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
    )
    _table_ready = True


async def save_meta(product_key: str, image: str | None, brand: str | None = None, category: str | None = None) -> None:
    """값이 있는 칸만 덮어쓴다 (비어 있는 값으로 기존 사진을 지우지 않는다)."""
    if not product_key or not (image or brand or category):
        return
    try:
        from app.database import execute
        await _ensure_table()
        await execute(
            "INSERT INTO product_meta (product_key, image, brand, category, updated_at) "
            "VALUES (%s, %s, %s, %s, NOW()) "
            "ON CONFLICT (product_key) DO UPDATE SET "
            " image = COALESCE(EXCLUDED.image, product_meta.image),"
            " brand = COALESCE(EXCLUDED.brand, product_meta.brand),"
            " category = COALESCE(EXCLUDED.category, product_meta.category),"
            " updated_at = NOW()",
            (product_key, image or None, brand or None, category or None),
        )
    except Exception as e:
        logger.warning("[product-meta] 저장 실패 [%s]: %s", product_key, e)


async def load_meta(keys: list[str]) -> dict[str, dict]:
    if not keys:
        return {}
    try:
        from app.database import fetchall
        await _ensure_table()
        rows = await fetchall(
            "SELECT product_key, image, brand, category FROM product_meta WHERE product_key = ANY(%s)", (list(keys),),
        )
    except Exception as e:
        logger.warning("[product-meta] 조회 실패: %s", e)
        return {}
    return {r["product_key"]: {k: r[k] for k in ("image", "brand", "category") if r.get(k)} for r in rows}
