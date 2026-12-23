import os
import smtplib
import httpx
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv


load_dotenv()

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")


def _send_resend(to_email: str, subject: str, html: str):
    api_key = os.getenv("RESEND_API_KEY")
    from_email = os.getenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")
    resp = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"from": f"가전무쌍 <{from_email}>", "to": [to_email],
              "subject": subject, "html": html},
        timeout=15,
    )
    resp.raise_for_status()


def _send_sendgrid(to_email: str, subject: str, html: str):
    api_key = os.getenv("SENDGRID_API_KEY")
    resp = httpx.post(
        "https://api.sendgrid.com/v3/mail/send",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "personalizations": [{"to": [{"email": to_email}]}],
            "from": {"email": SMTP_USER, "name": "가전무쌍"},
            "subject": subject,
            "content": [{"type": "text/html", "value": html}],
        },
        timeout=15,
    )
    resp.raise_for_status()


def _send_brevo(to_email: str, subject: str, html: str):
    resp = httpx.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": os.getenv("BREVO_API_KEY", ""), "accept": "application/json"},
        json={
            "sender": {"email": os.getenv("MAIL_FROM") or SMTP_USER, "name": "가전무쌍"},
            "to": [{"email": to_email}],
            "subject": subject,
            "htmlContent": html,
        },
        timeout=15,
    )
    if resp.status_code >= 400:
        print(f"[EMAIL] Brevo 발송 실패 {resp.status_code}: {resp.text[:300]}")
    resp.raise_for_status()


def _send_email(to_email: str, subject: str, html: str):
    """Brevo 우선 → Resend → SendGrid → SMTP 순으로 폴백 (Render 무료 플랜은 SMTP 포트가 막혀 있음)"""
    if os.getenv("BREVO_API_KEY"):
        _send_brevo(to_email, subject, html)
        return
    if os.getenv("RESEND_API_KEY"):
        _send_resend(to_email, subject, html)
        return
    if os.getenv("SENDGRID_API_KEY"):
        _send_sendgrid(to_email, subject, html)
        return
    if not SMTP_USER or not SMTP_PASSWORD:
        print(f"\n[DEV] 이메일 미발송 → {to_email} | {subject}\n")
        return
    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(html, "html", "utf-8"))
    print(f"[EMAIL] SMTP 발송 시도: {to_email}")
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, to_email, msg.as_string())
    print(f"[EMAIL] SMTP 발송 성공: {to_email}")


def _make_verification_html(code: str) -> str:
    return f"""
<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#0f0f18;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#0f0f18;padding:40px 16px;">
    <tr><td align="center">
      <table width="480" cellpadding="0" cellspacing="0"
        style="background:#1a1a2e;border-radius:20px;border:1px solid rgba(99,102,241,0.25);overflow:hidden;max-width:480px;width:100%;">

        <tr><td style="background:linear-gradient(135deg,#6366f1,#a855f7);padding:32px 40px;text-align:center;">
          <div style="display:inline-flex;align-items:center;gap:10px;">
            <div style="width:32px;height:32px;background:rgba(255,255,255,0.2);border-radius:8px;
              display:inline-flex;align-items:center;justify-content:center;
              font-size:14px;font-weight:900;color:white;">A</div>
            <span style="font-size:20px;font-weight:800;color:white;letter-spacing:-0.5px;">가전무쌍</span>
          </div>
        </td></tr>

        <tr><td style="padding:40px 40px 32px;">
          <p style="margin:0 0 8px;font-size:22px;font-weight:800;color:white;letter-spacing:-0.5px;">
            이메일 인증코드
          </p>
          <p style="margin:0 0 32px;font-size:14px;color:#a0a0b8;line-height:1.6;">
            아래 인증코드를 입력해 이메일을 인증하세요.<br>코드는 <strong style="color:#c4b5fd;">10분간</strong> 유효합니다.
          </p>

          <div style="background:rgba(99,102,241,0.1);border:1.5px solid rgba(99,102,241,0.35);
            border-radius:16px;padding:28px;text-align:center;margin-bottom:32px;">
            <div style="display:flex;justify-content:center;gap:8px;">
              {"".join(f'<span style="display:inline-block;width:44px;height:52px;line-height:52px;background:rgba(255,255,255,0.07);border-radius:10px;font-size:24px;font-weight:800;color:white;text-align:center;">{c}</span>' for c in code)}
            </div>
          </div>

          <p style="margin:0;font-size:12px;color:#6b6b80;line-height:1.6;">
            본인이 요청하지 않은 경우 이 이메일을 무시하세요.<br>
            계정 보안을 위해 인증코드를 타인과 공유하지 마세요.
          </p>
        </td></tr>

        <tr><td style="padding:20px 40px 28px;border-top:1px solid rgba(255,255,255,0.06);">
          <p style="margin:0;font-size:11px;color:#4a4a60;text-align:center;">
            © 2025 가전무쌍 · 국내 가전 트렌드 인사이트
          </p>
        </td></tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""


def send_verification_email(to_email: str, code: str):
    _send_email(to_email, "[가전무쌍] 이메일 인증코드", _make_verification_html(code))


def send_rejection_email(to_email: str, company_name: str):
    display = company_name or "귀사"
    html = f"""
<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#0f0f18;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#0f0f18;padding:40px 16px;">
    <tr><td align="center">
      <table width="480" cellpadding="0" cellspacing="0"
        style="background:#1a1a2e;border-radius:20px;border:1px solid rgba(239,68,68,0.25);overflow:hidden;max-width:480px;width:100%;">

        <tr><td style="background:linear-gradient(135deg,#ef4444,#dc2626);padding:32px 40px;text-align:center;">
          <div style="display:inline-flex;align-items:center;gap:10px;">
            <div style="width:32px;height:32px;background:rgba(255,255,255,0.2);border-radius:8px;
              display:inline-flex;align-items:center;justify-content:center;
              font-size:14px;font-weight:900;color:white;">A</div>
            <span style="font-size:20px;font-weight:800;color:white;letter-spacing:-0.5px;">가전무쌍</span>
          </div>
          <p style="margin:16px 0 0;font-size:14px;color:rgba(255,255,255,0.8);">사업자 계정 심사 결과</p>
        </td></tr>

        <tr><td style="padding:36px 40px;">
          <p style="margin:0 0 8px;font-size:22px;font-weight:800;color:white;">심사 결과 안내</p>
          <p style="margin:0 0 24px;font-size:14px;color:#9ca3af;line-height:1.7;">
            <strong style="color:#e5e7eb;">{display}</strong> 사업자 계정 가입 신청을 검토한 결과,<br>
            아쉽게도 이번 심사에서 승인이 어렵게 되었습니다.
          </p>

          <div style="background:rgba(239,68,68,0.08);border:1px solid rgba(239,68,68,0.2);border-radius:14px;padding:20px 24px;margin-bottom:24px;">
            <p style="margin:0;font-size:13px;color:#fca5a5;line-height:1.7;">
              📋 가입 심사 기준에 부합하지 않아 승인이 거절되었습니다.<br>
              문의사항이 있으시면 관리자에게 직접 연락해 주세요.
            </p>
          </div>

          <p style="margin:0;font-size:12px;color:#4a4a60;line-height:1.6;">
            개인(B2C) 계정으로는 언제든지 가입하실 수 있습니다.<br>
            가전무쌍을 이용해 주셔서 감사합니다.
          </p>
        </td></tr>

        <tr><td style="padding:20px 40px 28px;border-top:1px solid rgba(255,255,255,0.06);">
          <p style="margin:0;font-size:11px;color:#4a4a60;text-align:center;">
            © 2025 가전무쌍 · 국내 가전 트렌드 인사이트
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    _send_email(to_email, "[가전무쌍] 사업자 계정 가입 심사 결과 안내", html)


def send_price_drop_alert(to_email: str, company_name: str, dropped: list[dict]):
    """7일 사이 평균가가 5% 넘게 내린 품목을 B2B 회원에게 알린다. (사실만 전하고 매입을 권하지 않는다)
    dropped: [{"category": str, "avg_price": int, "week_change_pct": float}, ...]
    """
    display = company_name or "담당자"
    subject = f"[가전무쌍] 가격 하락 알림 — {', '.join(c['category'] for c in dropped[:3])}"

    rows_html = ""
    for c in dropped:
        avg_str = f"{c['avg_price'] // 10000}만원" if c.get("avg_price") else "-"
        chg = c.get("week_change_pct")
        chg_str = f"{chg:+.1f}%" if chg is not None else "-"
        rows_html += f"""
        <tr>
          <td style="padding:12px 16px;font-size:14px;font-weight:700;color:#e5e7eb;">{c['category']}</td>
          <td style="padding:12px 16px;font-size:14px;color:#e5e7eb;text-align:right;">{avg_str}</td>
          <td style="padding:12px 16px;font-size:14px;font-weight:800;color:#10b981;text-align:right;">{chg_str}</td>
        </tr>"""

    html = f"""
<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#0f0f18;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#0f0f18;padding:40px 16px;">
    <tr><td align="center">
      <table width="520" cellpadding="0" cellspacing="0"
        style="background:#1a1a2e;border-radius:20px;border:1px solid rgba(16,185,129,0.3);overflow:hidden;max-width:520px;width:100%;">

        <tr><td style="background:linear-gradient(135deg,#059669,#10b981);padding:28px 36px;text-align:center;">
          <div style="display:inline-flex;align-items:center;gap:10px;margin-bottom:10px;">
            <div style="width:32px;height:32px;background:rgba(255,255,255,0.2);border-radius:8px;
              display:inline-flex;align-items:center;justify-content:center;
              font-size:14px;font-weight:900;color:white;">A</div>
            <span style="font-size:20px;font-weight:800;color:white;letter-spacing:-0.5px;">가전무쌍 B2B</span>
          </div>
          <p style="margin:0;font-size:22px;font-weight:900;color:white;letter-spacing:-0.5px;">가격이 내려간 품목이 있어요</p>
          <p style="margin:8px 0 0;font-size:13px;color:rgba(255,255,255,0.85);">평균가가 7일 전보다 5% 넘게 내렸어요</p>
        </td></tr>

        <tr><td style="padding:28px 36px 0;">
          <p style="margin:0 0 6px;font-size:16px;font-weight:800;color:#e5e7eb;">{display} 담당자님,</p>
          <p style="margin:0 0 24px;font-size:14px;color:#9ca3af;line-height:1.7;">
            오늘 모은 가격을 7일 전과 비교한 결과예요.<br>
            품목 평균가라서 제품마다 실제 가격은 다를 수 있어요.
          </p>

          <table width="100%" cellpadding="0" cellspacing="0"
            style="border-radius:12px;overflow:hidden;border:1px solid rgba(255,255,255,0.08);">
            <tr style="background:rgba(16,185,129,0.12);">
              <th style="padding:10px 16px;font-size:11px;font-weight:800;color:#6b7280;text-align:left;letter-spacing:0.08em;">카테고리</th>
              <th style="padding:10px 16px;font-size:11px;font-weight:800;color:#6b7280;text-align:right;letter-spacing:0.08em;">평균가</th>
              <th style="padding:10px 16px;font-size:11px;font-weight:800;color:#6b7280;text-align:right;letter-spacing:0.08em;">7일 변동</th>
            </tr>
            {rows_html}
          </table>

          <div style="background:rgba(16,185,129,0.08);border:1px solid rgba(16,185,129,0.2);border-radius:12px;padding:16px 20px;margin:20px 0;">
            <p style="margin:0;font-size:13px;color:#6ee7b7;line-height:1.7;">
              📊 제품을 검색하면 비슷한 제품 가격 · 검색량 추이 · 실사용 후기를 볼 수 있어요.
            </p>
          </div>

          <div style="text-align:center;margin-bottom:24px;">
            <a href="{FRONTEND_URL}/b2b/analysis"
              style="display:inline-block;padding:14px 32px;background:linear-gradient(135deg,#059669,#10b981);
              color:white;font-size:14px;font-weight:800;border-radius:12px;text-decoration:none;">
              제품 분석 바로가기 →
            </a>
          </div>
        </td></tr>

        <tr><td style="padding:16px 36px 24px;border-top:1px solid rgba(255,255,255,0.06);">
          <p style="margin:0;font-size:11px;color:#4a4a60;text-align:center;">
            © 2026 가전무쌍 B2B · 그만 받으려면 gajeonmussang@gmail.com 으로 알려 주세요
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    try:
        _send_email(to_email, subject, html)
    except Exception as e:
        print(f"[email] 가격 하락 알림 발송 실패 → {to_email}: {e}")


def send_approval_email(to_email: str, company_name: str):
    display = company_name or "귀사"

    html = f"""
<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#0f0f18;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#0f0f18;padding:40px 16px;">
    <tr><td align="center">
      <table width="480" cellpadding="0" cellspacing="0"
        style="background:#1a1a2e;border-radius:20px;border:1px solid rgba(99,102,241,0.25);overflow:hidden;max-width:480px;width:100%;">

        <tr><td style="background:linear-gradient(135deg,#6366f1,#a855f7);padding:32px 40px;text-align:center;">
          <div style="display:inline-flex;align-items:center;gap:10px;">
            <div style="width:32px;height:32px;background:rgba(255,255,255,0.2);border-radius:8px;
              display:inline-flex;align-items:center;justify-content:center;
              font-size:14px;font-weight:900;color:white;">A</div>
            <span style="font-size:20px;font-weight:800;color:white;letter-spacing:-0.5px;">가전무쌍</span>
          </div>
          <p style="margin:16px 0 0;font-size:14px;color:rgba(255,255,255,0.8);">사업자 계정 승인 완료</p>
        </td></tr>

        <tr><td style="padding:36px 40px;">
          <p style="margin:0 0 8px;font-size:22px;font-weight:800;color:white;">🎉 승인되었습니다!</p>
          <p style="margin:0 0 24px;font-size:14px;color:#9ca3af;line-height:1.7;">
            <strong style="color:#e5e7eb;">{display}</strong> 사업자 계정이 승인되었습니다.<br>
            이제 가전무쌍의 모든 B2B 기능을 이용하실 수 있습니다.
          </p>

          <div style="background:rgba(99,102,241,0.08);border:1px solid rgba(99,102,241,0.2);border-radius:14px;padding:20px 24px;margin-bottom:24px;">
            <p style="margin:0;font-size:13px;color:#c4b5fd;line-height:1.8;">
              ✅ 가전 트렌드 AI 리포트 이용 가능<br>
              ✅ 제품 비교 분석 이용 가능<br>
              ✅ AI 추천 서비스 이용 가능
            </p>
          </div>

          <p style="margin:0;font-size:12px;color:#4a4a60;line-height:1.6;">
            지금 바로 로그인하여 서비스를 이용해보세요.
          </p>
        </td></tr>

        <tr><td style="padding:20px 40px 28px;border-top:1px solid rgba(255,255,255,0.06);">
          <p style="margin:0;font-size:11px;color:#4a4a60;text-align:center;">
            © 2025 가전무쌍 · 국내 가전 트렌드 인사이트
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    _send_email(to_email, "[가전무쌍] 사업자 계정이 승인되었습니다 🎉", html)


def _make_reset_html(reset_url: str) -> str:
    return f"""
<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#0f0f18;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#0f0f18;padding:40px 16px;">
    <tr><td align="center">
      <table width="480" cellpadding="0" cellspacing="0"
        style="background:#1a1a2e;border-radius:20px;border:1px solid rgba(99,102,241,0.25);overflow:hidden;max-width:480px;width:100%;">
        <tr><td style="background:linear-gradient(135deg,#6366f1,#a855f7);padding:32px 40px;text-align:center;">
          <span style="font-size:20px;font-weight:800;color:white;letter-spacing:-0.5px;">가전무쌍</span>
        </td></tr>
        <tr><td style="padding:40px 40px 32px;">
          <p style="margin:0 0 8px;font-size:22px;font-weight:800;color:white;letter-spacing:-0.5px;">비밀번호 재설정</p>
          <p style="margin:0 0 28px;font-size:14px;color:#a0a0b8;line-height:1.7;">
            아래 버튼을 눌러 새 비밀번호를 정해 주세요.<br>
            링크는 <strong style="color:#c4b5fd;">30분 동안 한 번만</strong> 쓸 수 있어요.
          </p>
          <a href="{reset_url}" style="display:inline-block;padding:14px 32px;border-radius:12px;
             background:linear-gradient(135deg,#6366f1,#a855f7);color:white;text-decoration:none;
             font-size:15px;font-weight:700;">비밀번호 재설정하기</a>
          <p style="margin:28px 0 0;font-size:12px;color:#6b6b80;line-height:1.6;">
            본인이 요청하지 않았다면 이 메일을 무시하세요. 비밀번호는 바뀌지 않습니다.
          </p>
        </td></tr>
        <tr><td style="padding:20px 40px 28px;border-top:1px solid rgba(255,255,255,0.06);">
          <p style="margin:0;font-size:11px;color:#4a4a60;text-align:center;">© 2026 가전무쌍 · 국내 가전 트렌드 인사이트</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


def send_password_reset_email(to_email: str, token: str):
    url = f"{FRONTEND_URL.rstrip('/')}/reset-password?token={token}"
    _send_email(to_email, "[가전무쌍] 비밀번호 재설정", _make_reset_html(url))
