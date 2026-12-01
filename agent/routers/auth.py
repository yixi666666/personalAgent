from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from agent.models.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    SettingsResponse,
    UpdateSettingsRequest,
    UpgradeRequest,
    UserResponse,
)
from agent.services.auth import (
    AUTH_COOKIE_NAME,
    create_auth_cookie,
    get_auth_service,
    get_current_user,
)


router = APIRouter()


def _set_auth_cookie(response: Response, user_id: str) -> None:
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=create_auth_cookie(user_id),
        httponly=True,
        secure=False,
        samesite="lax",
        path="/",
    )


@router.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response):
    try:
        user = get_auth_service().register(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    _set_auth_cookie(response, user["id"])
    return user


@router.post("/auth/login", response_model=UserResponse)
def login(payload: LoginRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else None
    try:
        user = get_auth_service().login(payload.username, payload.password, client_ip)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    _set_auth_cookie(response, user["id"])
    return user


@router.post("/auth/forgot-password", response_model=UserResponse)
def forgot_password(payload: ForgotPasswordRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else None
    try:
        user = get_auth_service().forgot_password(
            payload.username, payload.email, payload.new_password, client_ip
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    _set_auth_cookie(response, user["id"])
    return user


@router.get("/auth/me", response_model=UserResponse)
def me(current_user: dict = Depends(get_current_user)):
    return current_user


@router.post("/auth/guest", response_model=UserResponse)
def guest_login(request: Request, response: Response):
    client_ip = request.client.host if request.client else None
    try:
        user = get_auth_service().create_guest(client_ip)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    _set_auth_cookie(response, user["id"])
    return user


@router.post("/auth/upgrade", response_model=UserResponse)
def upgrade(payload: UpgradeRequest, response: Response, current_user: dict = Depends(get_current_user)):
    try:
        user = get_auth_service().upgrade(
            current_user["id"],
            payload.username,
            payload.password,
            payload.email,
            payload.display_name,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    # user_id 不变，重种 cookie 仅为保持与登录接口一致
    _set_auth_cookie(response, user["id"])
    return user


@router.get("/auth/settings", response_model=SettingsResponse)
def get_user_settings(current_user: dict = Depends(get_current_user)):
    return get_auth_service().get_settings(current_user["id"])


@router.put("/auth/settings", response_model=SettingsResponse)
def update_user_settings(
    payload: UpdateSettingsRequest,
    current_user: dict = Depends(get_current_user),
):
    return get_auth_service().update_settings(current_user["id"], **payload.model_dump())


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=False,
        samesite="lax",
    )
