"""가격 기록을 어느 제품 번호로 쌓을지 정한다 (다나와가 막혀 에누리 결과를 쓰는 동안).

가격 기록(product_price_history)은 그동안 다나와 상품번호(숫자)로 쌓였다. 2026-12 다나와가 막혀
검색 결과가 에누리(enuri:번호)로 오면서 같은 제품도 번호가 달라 기록이 새로 시작되고,
매일 수집도 "다나와 번호가 같은 결과"를 못 찾아 추적 제품 가격이 쌓이지 않았다.
→ 에누리 상품은 모델명이 같은 다나와 제품 기록이 있으면 그 다나와 번호로 이어서 저장한다.
  모델명으로 못 찾으면(새 제품 등) 에누리 번호 그대로 쓴다.
"""
import re
import time

from app.utils.helpers import extract_model_number

_INDEX_TTL = 1800   # 30분 — 기록된 다나와 제품 목록은 하루에 몇 개씩만 늘어난다
_index: dict[str, str] = {}
_index_at = 0.0


# 국내 가전 모델명은 앞 영문이 1글자인 경우가 많아(M876GBB231 · S656P003) 공용 extract_model_number로는 못 잡는다
# → 가격 알림 제품 키(b2b_search_analysis.product_key_for)와 같은 규칙으로 넓은 정규식을 함께 쓴다
_MODEL_CANDIDATE_RE = re.compile(r"[A-Z]{1,5}\d{1,4}[A-Z0-9]{2,12}")


def model_of(title: str | None) -> str | None:
    """상품명 속 모델명 (대문자). 예: "LG전자 디오스 오브제컬렉션 M876GBB231" → "M876GBB231" """
    t = (title or "").upper()
    m = extract_model_number(t)
    if m:
        return m
    cands = [c for c in _MODEL_CANDIDATE_RE.findall(t) if len(c) >= 6]
    return cands[0] if cands else None


def same_model(title: str | None, model: str | None) -> bool:
    """상품명에 그 모델명이 따로 떨어진 단어로 들어 있는지 (M876GBB231 이 M876GBB2311 에 걸리지 않게)."""
    if not model:
        return False
    return re.search(rf"(?<![A-Z0-9]){re.escape(model)}(?![A-Z0-9])", (title or "").upper()) is not None


async def _load_index() -> dict[str, str]:
    """모델명 → 다나와 상품번호 (가격 기록이 있는 제품만 · 최근 기록 우선)."""
    global _index, _index_at
    if _index and time.time() - _index_at < _INDEX_TTL:
        return _index
    from app.database import fetchall
    rows = await fetchall(
        "SELECT DISTINCT ON (product_key) product_key, product_name, snapshot_date "
        "FROM product_price_history WHERE product_key ~ '^[0-9]+$' "
        "ORDER BY product_key, snapshot_date DESC"
    )
    index: dict[str, tuple[str, object]] = {}
    for r in rows:
        model = model_of(r.get("product_name"))
        if not model:
            continue
        prev = index.get(model)
        if prev is None or r["snapshot_date"] > prev[1]:
            index[model] = (str(r["product_key"]), r["snapshot_date"])
    _index = {m: k for m, (k, _) in index.items()}
    _index_at = time.time()
    return _index


async def history_key(item: dict) -> str:
    """이 상품의 가격 기록을 쌓을 번호. 다나와 상품이면 그대로 · 에누리 상품이면 같은 모델의 다나와 번호(없으면 에누리 번호)."""
    from app.services.enuri_search import is_enuri_id
    pid = str(item.get("id") or "")
    if not is_enuri_id(pid):
        return pid
    model = model_of(item.get("title"))
    if not model:
        return pid
    try:
        index = await _load_index()
    except Exception as e:
        print(f"[product-keys] 다나와 기록 목록을 못 읽음: {e}")
        return pid
    return index.get(model, pid)


def is_trackable_key(key: str | None) -> bool:
    """매일 가격을 다시 수집할 수 있는 제품 번호인지 (다나와 번호 · 에누리 번호). 품목 평균 줄(예: "냉장고")은 아니다."""
    key = str(key or "")
    return key.isdigit() or (key.startswith("enuri:") and key[6:].isdigit())
