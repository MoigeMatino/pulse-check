from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import Session, select

from app import password_reset
from app.api.v1.models import APIKey, User
from app.api.v1.schemas import (
    APIKeyCreate,
    APIKeyRead,
    APIKeyResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    UserCreate,
    UserRead,
)
from app.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    create_access_token,
    create_refresh_token,
    get_current_user,
    get_password_hash,
    hash_refresh_token,
    new_access_token,
    revoke_refresh_token,
    verify_password,
    verify_refresh_token,
)
from app.dependencies.db import get_db
from app.utils.crud import get_user_by_email

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register_user(user: UserCreate, db: Session = Depends(get_db)) -> UserRead:
    user_email = get_user_by_email(db, user.email)
    if user_email:
        raise HTTPException(status_code=400, detail="Email already registered")
    hashed_password = get_password_hash(user.password)
    new_user = User(
        email=user.email,
        password_hash=hashed_password,
        slack_webhook=user.slack_webhook,
        phone_number=user.phone_number,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/login")
def login_user(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> dict:
    user = get_user_by_email(db, form_data.username)
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": str(user.id)}, expires_delta=access_token_expires
    )
    refresh_token = create_refresh_token(db, user_id=user.id)
    # Set refresh token in HttpOnly cookie
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=int(timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS).total_seconds()),
    )
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/logout")
def logout(
    response: Response,
    refresh_token: str = Cookie(None, alias="refresh_token"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if refresh_token:
        revoke_refresh_token(db, refresh_token)

    response.delete_cookie(
        key="refresh_token",
        httponly=True,
        secure=True,
        samesite="strict",
    )
    return {"message": "Logged out successfully"}


@router.post("/refresh")
def refresh_token(
    refresh_token: str = Cookie(None, alias="refresh_token"),
    db: Session = Depends(get_db),
):
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )

    user_id = verify_refresh_token(db, refresh_token)
    access_token = create_access_token(
        data={"sub": str(user_id)},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": access_token, "token_type": "bearer"}


def signed_in_user(request: Request, user: User = Depends(get_current_user)) -> User:
    """Only a person who signed in may make or revoke tokens: a token that
    leaked can't make more of itself, or revoke the owner's other tokens."""
    if request.state.by_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sign in to make or revoke tokens; a token can't.",
        )
    return user


@router.post(
    "/api-keys", response_model=APIKeyResponse, status_code=status.HTTP_201_CREATED
)
def create_api_key(
    body: APIKeyCreate = APIKeyCreate(),
    user: User = Depends(signed_in_user),
    db: Session = Depends(get_db),
) -> APIKeyResponse:
    """
    Make a personal access token. The token is in this answer only: it is
    stored as a hash, so it can't be shown again.
    """
    raw = new_access_token()
    now = datetime.now(timezone.utc)
    key = APIKey(
        key_hash=hash_refresh_token(raw),
        prefix=raw[:8],
        name=body.name,
        scope=body.scope,
        owner=user.id,
        created_at=now,
        expires_at=now + timedelta(days=body.expires_in_days)
        if body.expires_in_days
        else None,
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    return APIKeyResponse(**APIKeyRead.model_validate(key).model_dump(), key=raw)


@router.get("/api-keys", response_model=list[APIKeyRead])
def list_api_keys(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[APIKey]:
    """Your tokens, newest first: names and first characters, never the token."""
    return db.exec(
        select(APIKey).where(APIKey.owner == user.id).order_by(APIKey.created_at.desc())
    ).all()


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_key(
    key_id: UUID, user: User = Depends(signed_in_user), db: Session = Depends(get_db)
) -> None:
    """Revoke one of your tokens. It stops working at once."""
    key = db.get(APIKey, key_id)
    if key is None or key.owner != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No such token"
        )
    key.is_active = False
    db.add(key)
    db.commit()


@router.post("/password-reset", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    body: PasswordResetRequest, background: BackgroundTasks
) -> dict:
    """Email a link to choose a new password. The answer is the same whether or
    not the email has an account; the work happens after it (app/password_reset)."""
    background.add_task(password_reset.handle_request, body.email)
    return {"detail": password_reset.ANSWER}


@router.post("/password-reset/confirm")
def confirm_password_reset(
    body: PasswordResetConfirm, db: Session = Depends(get_db)
) -> dict:
    """Set the new password from the emailed link. Every session ends."""
    try:
        password_reset.finish(db, body.token, body.password)
    except password_reset.Spent as spent:
        raise HTTPException(status_code=400, detail=str(spent))
    return {"detail": "Password changed. Sign in with the new one."}
