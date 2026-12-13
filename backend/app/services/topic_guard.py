"""AI 상담원 주제 제한 — 가전제품 · 가전 쇼핑 · 가전무쌍 이용 방법 질문에만 답한다.

LLM 프롬프트에도 "무관한 질문은 거절" 규칙이 있지만 프롬프트는 우회될 수 있어서,
LLM을 부르기 전에 코드로 먼저 걸러 낸다.
  1) 질문에서 가전 품목 · 브랜드를 찾았으면 통과
  2) 가전 품목 · 브랜드 · 모델명 · 사이트 이용 단어가 있으면 통과 (가격 · 추천 같은 쇼핑 단어만으로는 통과시키지 않는다)
  3) 직전 대화가 가전 이야기였고 짧은 이어 묻기면 통과 ("그럼 소음은?")
  4) 그래도 애매하면 작은 모델에 예/아니오만 물어본다 — 실패하면 막는다(답할 범위를 넘는 것보다 안전)
"""
import logging
import re

logger = logging.getLogger(__name__)

BLOCK_MESSAGE = (
    "가전무쌍 AI 상담원은 가전제품과 가전무쌍 이용 방법에 대한 질문에만 답할 수 있어요. "
    "(예: 18평 에어컨 추천 · 로봇청소기 후기 · 가격 알림 설정 방법)"
)

_SITE_WORDS = [
    "가전무쌍", "가격 알림", "가격알림", "알림", "회원", "가입", "로그인", "비밀번호", "탈퇴", "마이페이지",
    "사업자", "비즈니스", "등급", "요금제", "이용", "사용법", "어떻게 써", "개인정보", "약관", "문의",
]


def _strong_hit(text: str) -> bool:
    """가전 품목 · 브랜드 · 사이트 이용 단어 — 이것만 있어도 가전무쌍 질문으로 본다."""
    from app.config import CATEGORY_RULES
    from app.services.query_parser import BRAND_ALIASES, CATEGORY_ALIASES
    t = text.lower()
    words = set(CATEGORY_RULES) | set(CATEGORY_ALIASES) | set(BRAND_ALIASES) | set(_SITE_WORDS) | {"가전"}
    for ws in list(CATEGORY_ALIASES.values()) + list(BRAND_ALIASES.values()):
        words |= set(ws)
    return any(w and w.lower() in t for w in words)


def _looks_like_model(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]{1,5}\d{2,}[A-Za-z0-9-]{2,}", text))


async def _ask_llm(query: str) -> bool:
    from app.routers.b2b_utils import _groq_create
    try:
        resp = await _groq_create(
            [
                {"role": "system", "content": (
                    "다음 질문이 가전제품(구매 · 사용 · 비교 · 가격 · 시장)이나 가전 가격 비교 서비스 이용 방법에 대한 것이면 YES, "
                    "그 밖의 주제(코딩 · 숙제 · 일반 상식 · 잡담 · 다른 상품 등)면 NO 한 단어만 답하세요."
                )},
                {"role": "user", "content": query[:500]},
            ],
            max_tokens=5, temperature=0,
        )
        answer = (resp.choices[0].message.content or "").strip().upper()
        return answer.startswith("YES")
    except Exception as e:
        logger.warning("[topic-guard] 분류 실패 — 막는 쪽으로 처리: %s", e)
        return False


async def is_allowed(query: str, cond=None, context: dict | None = None) -> bool:
    q = (query or "").strip()
    if not q:
        return False
    if cond is not None and (getattr(cond, "category", None) or getattr(cond, "brand", None)):
        return True
    if _strong_hit(q) or _looks_like_model(q):
        return True
    if context and (context.get("category") or context.get("brand")) and len(q) <= 30:
        return True
    # 쇼핑 단어만 있거나 아무 단서가 없으면 작은 모델에 한 번 더 물어본다
    return await _ask_llm(q)
