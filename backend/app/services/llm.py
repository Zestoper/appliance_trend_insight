"""LLM 호출 한 곳 — Groq 모델을 차례로 시도하고 모두 막히면 Cerebras로 넘어간다."""
import asyncio
import logging
import os
import time

import httpx
from dotenv import load_dotenv
from groq import AsyncGroq

from app.config import GROQ_FALLBACK_MODEL, GROQ_PRIMARY_MODEL

logger = logging.getLogger(__name__)

_GROQ_MODELS = (GROQ_PRIMARY_MODEL, GROQ_FALLBACK_MODEL, "qwen/qwen3.8-27b")

# 모델별 일일 한도 소진 시각 (epoch) — 2시간 뒤 자동 재시도
_GROQ_MODEL_EXHAUSTED: dict[str, float] = {}

_GROQ_DAILY_LIMIT_RESET_SEC = 7200  # 2시간

_groq_singleton: AsyncGroq | None = None

_groq_active_key: str | None = None


def _get_groq_client() -> AsyncGroq:
    global _groq_singleton, _groq_active_key
    load_dotenv(override=True)
    current_key = os.getenv("GROQ_API_KEY")
    if _groq_singleton is None or current_key != _groq_active_key:
        _groq_active_key = current_key
        _groq_singleton = AsyncGroq(api_key=current_key)
    return _groq_singleton


def _is_model_exhausted(model: str) -> bool:
    exhausted_at = _GROQ_MODEL_EXHAUSTED.get(model)
    if exhausted_at is None:
        return False
    if time.time() - exhausted_at > _GROQ_DAILY_LIMIT_RESET_SEC:
        _GROQ_MODEL_EXHAUSTED.pop(model, None)
        return False
    return True


class _CerebrasResponse:
    """Groq 응답 인터페이스 호환 래퍼"""
    def __init__(self, text: str):
        _msg = type("m", (), {"content": text})()
        self.choices = [type("c", (), {"message": _msg})()]


async def _cerebras_create(messages: list, max_tokens: int = 600, temperature: float = 0.3):
    """Cerebras API 호출 (Groq 소진 시 폴백).
    gpt-oss-120b는 reasoning 모델 — thinking 토큰 포함하여 max_tokens 충분히 확보.
    429 시 최대 3회 재시도 (5초 간격)."""
    key = os.getenv("CEREBRAS_API_KEY", "").strip()
    if not key:
        raise RuntimeError("CEREBRAS_API_KEY 없음")
    cerebras_max_tokens = max(max_tokens * 6, 8000)
    for _attempt in range(3):
        resp = await httpx.AsyncClient().post(
            "https://api.cerebras.ai/v1/chat/completions",
            json={"model": "gpt-oss-120b", "messages": messages,
                  "max_tokens": cerebras_max_tokens, "temperature": temperature},
            headers={"Authorization": f"Bearer {key}"},
            timeout=90.0,
        )
        if resp.status_code == 429:
            logger.warning("[Cerebras] 429 rate limit — %d초 후 재시도 (%d/3)", 5 * (_attempt + 1), _attempt + 1)
            await asyncio.sleep(5 * (_attempt + 1))
            continue
        resp.raise_for_status()
        msg  = resp.json()["choices"][0]["message"]
        text = msg.get("content") or msg.get("reasoning") or ""
        if not text:
            raise RuntimeError("Cerebras 응답 content/reasoning 모두 비어있음")
        logger.info("[Cerebras] 응답 완료 (%d자)", len(text))
        return _CerebrasResponse(text)
    raise RuntimeError("Cerebras 429 재시도 3회 초과")


async def groq_create(messages: list, max_tokens: int = 600, temperature: float = 0.3,
                       reasoning_effort: str | None = None):
    """모델별 일일 한도 관리. 모든 모델 소진 시 Cerebras로 폴백."""
    from groq import RateLimitError, APIStatusError
    client = _get_groq_client()
    for model in _GROQ_MODELS:
        if _is_model_exhausted(model):
            continue
        try:
            extra = {}
            # reasoning_effort(low/medium/high)는 gpt-oss 계열만 지원 — 다른 모델엔 넣지 않는다
            if reasoning_effort and model.startswith("openai/gpt-oss"):
                extra["reasoning_effort"] = reasoning_effort
            return await client.chat.completions.create(
                model=model, messages=messages,
                max_tokens=max_tokens, temperature=temperature,
                **extra,
            )
        except RateLimitError as e:
            err_str = str(e).lower()
            # 하루 한도(TPD/RPD) 소진일 때만 2시간 동안 이 모델을 건너뛴다
            if ("per day" in err_str or "tpd" in err_str or "rpd" in err_str):
                _GROQ_MODEL_EXHAUSTED[model] = time.time()
                logger.warning("[Groq] %s 일일 한도 소진 — 다음 모델 시도", model)
            else:
                # 분당 한도(TPM/RPM)는 1분이면 풀리므로 잠깐 다음 모델로만 넘긴다
                logger.warning("[Groq] %s 분당 한도 초과 — 이번 요청만 다음 모델 시도", model)
            continue
        except APIStatusError as e:
            if e.status_code == 413:
                logger.warning("[Groq] %s 요청 크기 초과(413) — 다음 모델 시도", model)
                continue
            if e.status_code == 404:
                # Groq가 모델을 폐기/개편하면 나는 오류 — 즉시 죽지 않고 다음 모델로 넘어간다
                logger.warning("[Groq] %s 모델을 찾을 수 없음(404, 폐기/개편 추정) — 다음 모델 시도", model)
                continue
            raise
    logger.warning("[Groq] 모든 모델 소진 — Cerebras로 전환")
    return await _cerebras_create(messages, max_tokens, temperature)
