"""가격 알림 — 목표가에 도달하면 알려준다.

- 등록 · 목록 · 삭제는 /api/user/alerts (routers/user.py)
- 매일 한 번 서버가 알림 걸린 제품 가격을 다시 확인하고 조건이 맞으면 FCM 푸시를 보낸다
  (예전에는 앱이 하루 한 번 직접 확인했다 → 안드로이드 절전 때문에 가끔 건너뛰었다)
- 목록 · 푸시는 같은 함수(build_price_block)로 계산한 가격을 써서 서로 달라지지 않는다
"""
import asyncio
import json
from datetime import date

from fastapi import HTTPException

ALERT_LIMIT = 10             # 한 사람이 등록할 수 있는 알림 수
MAX_DAILY_PRODUCTS = 200     # 매일 확인하는 제품 수 상한 (Render 512MB · tracked_products 150개와 별도)
HISTORY_POINTS = 60          # 목록 그래프 점 개수

async def ensure_alert_tables():
    """서버 시작 때 한 번 (ensure_account_tables에서 호출)."""
    from app.database import execute
    for col, typ in [
        ("product_key", "TEXT"), ("model_number", "TEXT"), ("category", "TEXT"), ("image", "TEXT"),
        ("last_notified_price", "INTEGER"),         # 목표가 푸시를 보낸 가격 (더 내려가야 다시 보냄)
        ("triggered_at", "TIMESTAMPTZ"),
    ]:
        await execute(f"ALTER TABLE price_alert ADD COLUMN IF NOT EXISTS {col} {typ}")
    await execute("CREATE INDEX IF NOT EXISTS idx_price_alert_key ON price_alert(product_key)")
    await execute(
        "CREATE TABLE IF NOT EXISTS product_signal_state ("
        " product_key    TEXT PRIMARY KEY,"
        " category       TEXT,"
        " image          TEXT,"
        " min_price      INTEGER,"
        " hist_avg_price INTEGER,"
        " vs_hist_pct    REAL,"
        " history        TEXT,"               # [{date, min_price}] JSON
        " updated_at     TIMESTAMPTZ DEFAULT NOW())"
    )
    await execute("ALTER TABLE product_signal_state ADD COLUMN IF NOT EXISTS product_name TEXT")


# ── 제품 가격 상태 (가격 확인이 저장 · 목록이 읽음 · 테이블 이름은 예전 그대로) ─────────

async def save_price_state(product_key: str, block: dict, category: str | None, image: str | None,
                           product_name: str | None = None):
    from app.database import execute
    history = [{"date": h["date"], "min_price": h["min_price"]} for h in block.get("price_history", [])][-HISTORY_POINTS:]
    await execute(
        "INSERT INTO product_signal_state "
        "(product_key, category, image, min_price, hist_avg_price, vs_hist_pct, history, updated_at, product_name) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s) "
        "ON CONFLICT (product_key) DO UPDATE SET "
        " product_name = COALESCE(EXCLUDED.product_name, product_signal_state.product_name),"
        " category = COALESCE(EXCLUDED.category, product_signal_state.category),"
        " image = COALESCE(EXCLUDED.image, product_signal_state.image),"
        " min_price = EXCLUDED.min_price, hist_avg_price = EXCLUDED.hist_avg_price,"
        " vs_hist_pct = EXCLUDED.vs_hist_pct, history = EXCLUDED.history, updated_at = NOW()",
        (product_key, category, image or None, block["min_price"], block["hist_avg_price"],
         block["vs_hist_pct"], json.dumps(history), (product_name or None) and product_name[:300]),
    )


async def mark_checked_no_price(product_key: str, product_name: str | None, category: str | None):
    """가격을 못 찾았어도 '확인했다'는 시각은 남긴다 → 앱이 '확인 중'과 '확인하지 못했어요'를 구분한다.
    이미 가격이 있는 제품은 그 가격 · 시각을 그대로 둔다 (못 찾은 날 때문에 마지막 실제 가격을 지우지 않음)."""
    from app.database import execute
    await execute(
        "INSERT INTO product_signal_state (product_key, category, product_name, updated_at) "
        "VALUES (%s, %s, %s, NOW()) "
        "ON CONFLICT (product_key) DO UPDATE SET updated_at = CASE WHEN product_signal_state.min_price IS NULL "
        "THEN NOW() ELSE product_signal_state.updated_at END",
        (product_key, category, (product_name or None) and product_name[:300]),
    )


async def _states(keys: list) -> dict:
    from app.database import fetchall
    keys = sorted({k for k in keys if k})
    if not keys:
        return {}
    rows = await fetchall("SELECT * FROM product_signal_state WHERE product_key = ANY(%s)", (keys,))
    return {r["product_key"]: r for r in rows}


# 메뉴 요약의 "목표가 도달" 기준: 아직 "확인했다"는 기록이 없어서 최근 이 기간 안에 목표가 푸시가 간(triggered_at) 알림 수로 센다.
# 나중에 알림 확인 시각을 저장하면 그 뒤에 도달한 것만 세도록 바꾸면 된다.
REACHED_DAYS = 7


async def alert_summary(user_id: int) -> dict:
    """메뉴(드로어) 요약용 숫자. DB만 읽는다 (메뉴 열 때마다 불려서 다나와 · 외부 API는 부르지 않는다)."""
    from app.database import fetchone
    row = await fetchone(
        "SELECT COUNT(*) AS n, "
        f"COUNT(*) FILTER (WHERE triggered_at >= NOW() - INTERVAL '{REACHED_DAYS} days') AS reached "
        "FROM price_alert WHERE user_id = %s AND is_active = TRUE",
        (user_id,),
    ) or {}
    return {
        "alerts": {"count": int(row.get("n") or 0), "limit": ALERT_LIMIT},
        "alerts_reached": int(row.get("reached") or 0),
    }


def _detect_category(*texts):
    from app.config import _CATEGORY_MAP
    for text in texts:
        for kw, cat in _CATEGORY_MAP.items():
            if text and kw in text:
                return cat
    return None


# ── 목록 · 등록 ─────────────────────────────────────────────────────────────


async def list_alerts(user_id: int) -> list:
    from app.database import fetchall
    rows = await fetchall(
        "SELECT * FROM price_alert WHERE user_id = %s AND is_active = TRUE ORDER BY created_at DESC", (user_id,),
    )
    states = await _states([r.get("product_key") for r in rows])
    out = []
    for r in rows:
        item = dict(r)
        for k in ("last_signal_type", "last_notified_price", "signal_notified_at"):   # 서버 내부 기록
            item.pop(k, None)
        st = states.get(r.get("product_key") or "")
        if not st and r.get("product_key"):
            # 예전에 등록돼 아직 한 번도 확인 안 된 알림 → 뒤에서 한 번 확인 (같은 제품은 10분에 한 번)
            _refresh_soon(r["product_key"], r["product_name"], r.get("category"))
        item["min_price"] = st["min_price"] if st else None                 # 지금 최저가 (마지막 확인 기준)
        item["last_updated"] = st["updated_at"].isoformat() if st and st.get("updated_at") else None
        if not item.get("image") and st:
            item["image"] = st.get("image")
        item["vs_hist_pct"] = st["vs_hist_pct"] if st else None             # 과거 최저가 평균보다 몇 % (이력이 없으면 비움)
        item["hist_avg_price"] = st["hist_avg_price"] if st else None
        out.append(item)
    return out


async def create_alert(user_id: int, product_name: str, target_price, current_price,
                       product_url: str, alert_type: str, hint: str = "", image=None) -> dict:
    from app.database import fetchone, _execute_returning
    from app.services.product_match import product_key_for

    name = (product_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="제품명을 입력해 주세요")
    if target_price is None or target_price <= 0:
        raise HTTPException(status_code=400, detail="목표 가격을 입력해 주세요")

    model, product_key = product_key_for(name)
    dup = await fetchone(
        "SELECT alert_id FROM price_alert WHERE user_id = %s AND is_active = TRUE "
        "AND (product_key = %s OR product_name = %s) LIMIT 1",
        (user_id, product_key, name),
    )
    if dup:
        raise HTTPException(status_code=409, detail="이미 등록된 알림입니다")

    count = (await fetchone(
        "SELECT COUNT(*) AS n FROM price_alert WHERE user_id = %s AND is_active = TRUE", (user_id,),
    ))["n"]
    if count >= ALERT_LIMIT:
        raise HTTPException(status_code=400, detail=f"가격 알림은 {ALERT_LIMIT}개까지 등록할 수 있어요")

    state = (await _states([product_key])).get(product_key) or {}
    category = state.get("category") or _detect_category(name, hint)
    alert_id = await _execute_returning(
        "INSERT INTO price_alert (user_id, product_name, target_price, current_price, product_url, alert_type, "
        " product_key, model_number, category, image) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING alert_id",
        (user_id, name[:500], target_price, current_price or 0, product_url or "", alert_type or "below",
         product_key, model, category, image or state.get("image")),
    )
    if not state.get("min_price"):
        # 처음 보는 제품은 다음 날 새벽 확인 전까지 '지금 가격'이 비어 있었다 (앱: "확인하지 못했어요")
        # → 등록 직후 뒤에서 한 번 확인해 둔다 (푸시는 보내지 않음 · 몇 초 뒤 목록을 다시 열면 보인다)
        _refresh_soon(product_key, name, category)
    items = [a for a in await list_alerts(user_id) if a["alert_id"] == alert_id]
    return items[0] if items else {"alert_id": alert_id}


_bg_tasks: set = set()
_last_refresh: dict = {}          # product_key → 마지막으로 뒤에서 확인을 시작한 시각 (monotonic)
REFRESH_GAP_SEC = 600


def _refresh_soon(product_key: str, name: str, category: str | None):
    import time
    now = time.monotonic()
    if now - _last_refresh.get(product_key, -1e9) < REFRESH_GAP_SEC:
        return
    _last_refresh[product_key] = now
    _spawn(refresh_product_state(name, category))


def _spawn(coro):
    try:
        t = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
        return
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)


async def refresh_product_state(name: str, category: str | None = None) -> dict | None:
    """제품 하나의 지금 가격을 확인해 product_signal_state에 저장한다 (매일 확인과 같은 계산)."""
    from app.services.product_match import product_key_for
    from app.services.product_price import build_price_block
    from app.services.danawa_search import background_fetch
    model, key = product_key_for(name)
    token = background_fetch.set(True)
    try:
        live = await _fetch_live_prices(name, model)
        if live is None:
            await mark_checked_no_price(key, name, category)   # 마지막 실제 가격은 그대로 둔다
            return None
        items, danawa = live
        block, _, image, _ = await build_price_block(name, model, key, category, items, danawa, date.today())
        if block:
            await save_price_state(key, block, category, image, product_name=name)
        else:
            print(f"[alerts] 바로 확인: {name[:24]} 가격 못 찾음")
            await mark_checked_no_price(key, name, category)
        return block
    except Exception as e:
        print(f"[alerts] 바로 확인 실패 {name[:24]}: {type(e).__name__}: {e}")
        try:
            await mark_checked_no_price(key, name, category)
        except Exception:
            pass
        return None
    finally:
        background_fetch.reset(token)


async def _fetch_live_prices(name: str, model: str | None):
    """제품 가격 목록과 다나와 가격 이력. 다나와 검색이 막혀서 저장된 예전 결과로 대신 답했다면 None.
    2026-11-28 다나와 검색 점검 때 확인: 저장된 결과로 판단하면 실제로는 가격이 올랐는데도
    예전 가격 기준으로 '목표가 도달' 푸시가 나갈 수 있다 → 그날은 판단 · 저장 · 푸시를 건너뛴다."""
    from app.services.product_price import fetch_product_price_items
    from app.services.price_service import get_danawa_price_history
    from app.services.danawa_search import used_stored
    marks: list = []
    token = used_stored.set(marks)
    try:
        items = await fetch_product_price_items(model or name)
        try:
            danawa = await get_danawa_price_history(model or name, name, only_real_launch=True)
        except Exception:
            danawa = {"history": [], "launch_price": None}
    finally:
        used_stored.reset(token)
    if marks:
        print(f"[alerts] {name[:24]} 다나와 검색 장애로 저장된 결과뿐 → 오늘은 판단하지 않음")
        return None
    return items, danawa


# ── 매일 확인 · 푸시 ────────────────────────────────────────────────────────

def price_alert_push_data(row: dict, reason: str, price: int, image: str | None = None) -> dict:
    """가격 알림 푸시 data. 앱은 알림을 누르면 이 값으로 제품 화면을 바로 연다
    (product_name · product_url · image · price · category). 모두 문자열 (FCM data 규칙)."""
    return {
        "type": "price_alert",
        "alert_id": str(row["alert_id"]),
        "reason": reason,
        "product_name": (row.get("product_name") or "")[:300],
        "product_url": row.get("product_url") or "",
        "image": row.get("image") or image or "",
        "price": str(int(price)),
        "category": row.get("category") or "",
    }


def _won(n) -> str:
    return f"{int(n):,}원"


async def _evaluate(row: dict, block: dict):
    """알림 하나를 오늘 가격으로 판단해 DB 상태를 고치고, 보낼 푸시가 있으면 (reason, 제목, 내용)."""
    from app.database import execute
    price = int(block["min_price"])
    name = row["product_name"][:40]
    push = None

    # 목표가: 처음 내려갔을 때 · 지난번 알린 가격보다 더 내려갔을 때만.
    # 목표가 위로 다시 올라가면 기록을 지워서 다음에 내려올 때 또 알린다
    target = row.get("target_price")
    last_price = row.get("last_notified_price")
    if target and price <= int(target):
        if last_price is None or price < int(last_price):
            push = ("target", "목표 가격 도달", f"{name} 지금 {_won(price)} (목표 {_won(target)})")
            await execute("UPDATE price_alert SET last_notified_price = %s, triggered_at = NOW() WHERE alert_id = %s",
                          (price, row["alert_id"]))
    elif last_price is not None:
        await execute("UPDATE price_alert SET last_notified_price = NULL WHERE alert_id = %s", (row["alert_id"],))

    return push


async def check_price_alerts():
    """하루 한 번 (price_service.price_snapshot_loop가 매일 수집 뒤에 run_once_per_day로 부른다).
    메모리가 부족해 중간에 멈추면 False → 완료 기록이 안 남아 다음에 다시 돈다
    (이미 보낸 푸시는 DB에 기록돼 있어 두 번 가지 않는다)."""
    from app.services.live_price import live_fetch_on
    if not live_fetch_on():
        print("[alerts] 상품 가격 가져오기가 꺼져 있어 알림 확인을 건너뜀")
        return True
    from app.database import fetchall, execute
    from app.services.product_match import product_key_for
    from app.services.product_price import build_price_block
    from app.services.price_service import MEMORY_LIMIT_MB
    from app.services.danawa_search import background_fetch
    from app.services.push import send_to_user
    from app.utils.memory import trim

    rows = await fetchall(
        "SELECT pa.* FROM price_alert pa JOIN users u ON u.user_id = pa.user_id "
        "WHERE pa.is_active = TRUE AND COALESCE(u.is_active, TRUE) ORDER BY pa.created_at",
    )

    groups: dict = {}
    for r in rows:
        r = dict(r)
        key = r.get("product_key")
        if not key:   # 예전에 등록한 알림은 제품 키가 없다 → 지금 규칙으로 채운다
            model, key = product_key_for(r["product_name"])
            await execute("UPDATE price_alert SET product_key = %s, model_number = %s WHERE alert_id = %s",
                          (key, model, r["alert_id"]))
        groups.setdefault(key, []).append(r)
    keys = sorted(groups, key=lambda k: -len(groups[k]))
    if len(keys) > MAX_DAILY_PRODUCTS:
        print(f"[alerts] 제품 {len(keys)}개 중 {MAX_DAILY_PRODUCTS}개만 확인 (상한)")
        keys = keys[:MAX_DAILY_PRODUCTS]

    states = await _states(keys)
    token = background_fetch.set(True)   # 사용자 검색을 밀어내지 않도록 다나와 뒤쪽 줄 사용
    sent = 0
    stale_skipped = 0   # 다나와 검색 장애로 판단을 건너뛴 제품 수
    try:
        for n, key in enumerate(keys, 1):
            if trim() > MEMORY_LIMIT_MB:
                print(f"[alerts] 메모리 보호로 중단 ({n - 1}/{len(keys)}) · 다음에 서버가 깨어나면 이어서")
                return False
            first = groups[key][0]
            name = first["product_name"]
            model, _ = product_key_for(name)
            st = states.get(key) or {}
            category = first.get("category") or st.get("category") or _detect_category(name)
            try:
                live = await _fetch_live_prices(name, model)
                if live is None:
                    stale_skipped += 1
                    await mark_checked_no_price(key, name, category)   # 마지막 실제 가격 · 시각은 그대로
                    continue
                items, danawa = live
                block, _, image, _ = await build_price_block(name, model, key, category, items, danawa,
                                                             date.today())
                if not block:
                    print(f"[alerts] {name[:24]} 가격 못 찾음 → 건너뜀")
                    await mark_checked_no_price(key, name, category)
                    continue
                await save_price_state(key, block, category, image)
                for row in groups[key]:
                    push = await _evaluate(row, block)
                    if push:
                        reason, title, body = push
                        await send_to_user(row["user_id"], title, body,
                                           price_alert_push_data(row, reason, block["min_price"], image),
                                           channel_id="price_alert")
                        sent += 1
            except Exception as e:
                print(f"[alerts] {name[:24]} 확인 실패: {type(e).__name__}: {e}")
                try:
                    await mark_checked_no_price(key, name, category)
                except Exception:
                    pass
            trim()
            await asyncio.sleep(1.2)
    finally:
        background_fetch.reset(token)
    print(f"[alerts] 제품 {len(keys)}개 확인 · 푸시 {sent}건"
          + (f" · 다나와 검색 장애로 {stale_skipped}개 건너뜀" if stale_skipped else ""))
    return True
