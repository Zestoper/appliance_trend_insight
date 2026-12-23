from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth import get_current_user

router = APIRouter(prefix="/api/user", tags=["user"])


class PushTokenBody(BaseModel):
    token: str
    platform: str = "android"


@router.post("/push-token")
async def register_push_token(body: PushTokenBody, payload: dict = Depends(get_current_user)):
    """앱이 로그인 직후와 토큰이 바뀔 때(onNewToken) 호출한다."""
    from app.services.push import save_token
    token = body.token.strip()
    if not token or len(token) > 4096:
        raise HTTPException(status_code=400, detail="푸시 토큰이 올바르지 않습니다")
    await save_token(int(payload["sub"]), token, (body.platform or "android")[:20])
    return {"message": "푸시 토큰 등록 완료"}


@router.post("/push-token/delete")
async def unregister_push_token(body: PushTokenBody, payload: dict = Depends(get_current_user)):
    """앱이 로그아웃 직전에 호출한다. 없는 토큰이어도 성공으로 응답한다."""
    from app.services.push import delete_token
    await delete_token(int(payload["sub"]), body.token.strip())
    return {"message": "푸시 토큰 해제 완료"}


class AlertCreate(BaseModel):
    product_name: str
    target_price: float | None = None   # 필수 (비어 있으면 안내 문구와 함께 400)
    current_price: float = 0
    product_url: str = ""
    alert_type: str = "below"
    hint: str = ""                      # 검색 분석에서 등록할 때 원래 검색어 (카테고리 찾기용)
    image: str | None = None


@router.get("/me")
async def get_my_profile(payload: dict = Depends(get_current_user)):
    from app.database import fetchone
    from app.routers.auth import USER_TYPE, has_password_login, nickname_of, social_providers
    user_id = int(payload["sub"])
    user = await fetchone(
        "SELECT user_id, email, role, created_at FROM users WHERE user_id = %s",
        (user_id,),
    )
    if not user:
        raise HTTPException(status_code=404, detail="사용자를 찾을 수 없습니다")

    return {
        "user_id":         user["user_id"],
        "email":           user["email"],
        "user_type":       USER_TYPE,
        "role":            user.get("role", "user"),
        "status":          "active",
        "created_at":      str(user["created_at"]) if user.get("created_at") else None,
        # 비어 있지 않으면 소셜 가입 회원 → 탈퇴할 때 비밀번호 대신 "탈퇴" 입력
        "social_providers": await social_providers(user_id),
        # False면 소셜로 가입한 회원 → 마이페이지 비밀번호 변경을 숨긴다
        "has_password": await has_password_login(user_id),
        "nickname": await nickname_of(user_id),
    }


@router.get("/summary")
async def get_my_summary(payload: dict = Depends(get_current_user)):
    """앱 메뉴(드로어) 위쪽 요약: 이름 · 가격 알림 개수/한도 · 목표가 도달 수.
    메뉴를 열 때마다 불리므로 DB만 가볍게 읽는다."""
    from app.database import fetchone
    from app.routers.auth import USER_TYPE, nickname_of
    from app.services.price_alerts import alert_summary
    user_id = int(payload["sub"])
    user = await fetchone("SELECT email FROM users WHERE user_id = %s", (user_id,))
    if not user:
        raise HTTPException(status_code=404, detail="사용자를 찾을 수 없습니다")

    name = await nickname_of(user_id) or (user.get("email") or "").split("@")[0]   # 이름이 비어 있으면 이메일 앞부분

    return {
        "display_name": name,
        "user_type": USER_TYPE,
        **await alert_summary(user_id),
    }


@router.get("/alerts")
async def get_my_alerts(payload: dict = Depends(get_current_user)):
    """지금 최저가 · 목표가 · 과거 최저가 평균과의 차이"""
    from app.services.price_alerts import list_alerts
    return {"alerts": await list_alerts(int(payload["sub"]))}


@router.post("/alerts")
async def create_my_alert(body: AlertCreate, payload: dict = Depends(get_current_user)):
    from app.services.price_alerts import create_alert
    item = await create_alert(
        int(payload["sub"]), body.product_name, body.target_price, body.current_price,
        body.product_url, body.alert_type, body.hint, body.image,
    )
    return {"alert_id": item["alert_id"], "alert": item, "message": "알림이 등록됐습니다"}


@router.delete("/alerts/{alert_id}")
async def delete_my_alert(alert_id: int, payload: dict = Depends(get_current_user)):
    from app.database import execute, fetchone
    user_id = int(payload["sub"])
    row = await fetchone(
        "SELECT alert_id FROM price_alert WHERE alert_id=%s AND user_id=%s",
        (alert_id, user_id),
    )
    if not row:
        raise HTTPException(status_code=404, detail="알림을 찾을 수 없습니다")
    await execute("UPDATE price_alert SET is_active=FALSE WHERE alert_id=%s", (alert_id,))
    return {"message": "알림이 삭제됐습니다"}
