"""검색량 예측 모델의 품목별 백테스트 (관리자용 — 예측값은 사용자 화면에 보여주지 않는다)."""
import asyncio
import logging
import math
from datetime import date, timedelta

import httpx

from app.config import FORECAST_CI_MULTIPLIER, NAVER_HEADERS

logger = logging.getLogger(__name__)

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
        band = FORECAST_CI_MULTIPLIER * std * math.sqrt(h)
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

_BACKTEST_CATEGORIES = ["냉장고", "세탁기", "건조기", "에어컨", "공기청정기",
                        "로봇청소기", "식기세척기", "TV", "제습기", "가습기"]

MODEL_CHOICE_KEY = "forecast_model_choice:v1"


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


async def backtest_forecast():
    """품목별로 후보 모델의 백테스트 오차(MAPE %)를 비교하고 선택 결과를 갱신한다."""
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


async def backtest_weather():
    """1주 앞 예측에 '지난주 날씨가 작년보다 얼마나 달랐나'를 반영하면 오차가 줄어드는지 품목별로 비교.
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
