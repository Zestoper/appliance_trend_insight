"""가격 하락 알림 메일은 사실만 전하고, 버튼은 실제로 있는 화면으로 연결된다."""
import os
import re
from pathlib import Path

os.environ.setdefault("JWT_SECRET", "test")

from app.services import email_service

APP_JSX = Path(__file__).resolve().parents[2] / "frontend" / "src" / "App.jsx"


def test_price_drop_mail(monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "_send_email", lambda *args: sent.append(args))
    email_service.send_price_drop_alert("a@test.com", "테스트상사", [
        {"category": "에어컨", "avg_price": 900_000, "week_change_pct": -6.2},
    ])

    [(to, subject, html)] = sent
    assert to == "a@test.com"
    assert subject == "[가전무쌍] 가격 하락 알림 — 에어컨"
    assert "90만원" in html and "-6.2%" in html
    assert "매입 적기" not in subject + html

    path = re.search(re.escape(email_service.FRONTEND_URL) + r'(/[^"]*)"', html)[1]
    assert f'path="{path}"' in APP_JSX.read_text(encoding="utf-8")
