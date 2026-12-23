"""GET /api/auth/me 응답 필드 테스트 (DB는 가짜). 실행: python -m pytest tests/test_auth_me.py"""
import asyncio
import os
from datetime import datetime, timezone

os.environ.setdefault("JWT_SECRET", "test")

import app.database as db  # noqa: E402
from app.routers import auth  # noqa: E402

CREATED = datetime(2026, 11, 22, tzinfo=timezone.utc)


def setup(monkeypatch, social=(), has_pw=True):
    async def fetchone(sql, args=None):
        if "FROM users" in sql:
            return {"user_id": 5, "role": "user", "status": "active",
                    "email": "a@b.com", "is_active": True, "created_at": CREATED}
        return {"nickname": "닉"}

    async def providers(uid):
        return list(social)

    async def haspw(uid):
        return has_pw

    monkeypatch.setattr(db, "fetchone", fetchone)
    monkeypatch.setattr(auth, "social_providers", providers)
    monkeypatch.setattr(auth, "has_password_login", haspw)


def test_소셜_비밀번호_가입일이_온다(monkeypatch):
    setup(monkeypatch, social=("kakao",), has_pw=False)
    me = asyncio.run(auth.get_me({"sub": "5"}))
    assert me["social_providers"] == ["kakao"] and me["has_password"] is False
    assert me["created_at"].startswith("2026-11-22") and me["nickname"] == "닉" and me["user_id"] == 5
    # 배포된 앱이 이 값으로 메뉴를 정한다 — 예전 사업자 계정도 일반 회원으로 내려간다
    assert me["user_type"] == "b2c" and me["status"] == "active" and "tier" not in me
