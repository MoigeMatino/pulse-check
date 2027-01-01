import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt
from passlib.context import CryptContext
from sqlmodel import Session, select

from app.api.v1.models import APIKey, RefreshToken, User
from app.dependencies.db import get_db
from app.dependencies.settings import get_settings
from app.exceptions.auth import InvalidCredentialsException
from app.utils.crud import get_user_by_id
from app.utils.generic import as_utc

ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 7
settings = get_settings()
SECRET_KEY = settings.secret_key
ALGORITHM = settings.encryption_algo

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=ACCESS_TOKEN_EXPIRE_MINUTES
        )
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def hash_refresh_token(raw_token: str) -> str:
    """SHA-256 of the token, which is what the database stores.

    A refresh token is 32 random bytes, not a password a person chose, so a
    fast hash is safe, and unlike bcrypt (salted, different every time) the
    same token always gives the same hash: the database can look it up by
    its index instead of checking tokens one by one.
    """
    return hashlib.sha256(raw_token.encode()).hexdigest()


TOKEN_PREFIX = "pc_"
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


def new_access_token() -> str:
    """A personal access token: pc_ and 32 random bytes. The prefix lets a
    person (and secret scanners) recognise one, and tells the API to look it up
    instead of decoding it as a login."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def find_access_token(db: Session, raw_token: str) -> Optional[APIKey]:
    """The active, unexpired token with this value, or None. Looked up by its
    hash (hash_refresh_token explains why SHA-256 is enough). Records when it
    was last used, so a person can spot a token they no longer need."""
    key = db.exec(
        select(APIKey).where(
            APIKey.key_hash == hash_refresh_token(raw_token), APIKey.is_active
        )
    ).first()
    now = datetime.now(timezone.utc)
    if key is None or (key.expires_at and as_utc(key.expires_at) < now):
        return None
    key.last_used_at = now
    db.add(key)
    db.commit()
    db.refresh(key)
    return key


def create_refresh_token(db: Session, user_id: UUID) -> str:
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    refresh_token = RefreshToken(
        user_id=user_id,
        token_hash=hash_refresh_token(raw_token),
        expires_at=expires_at,
    )
    db.add(refresh_token)
    db.commit()

    return raw_token


def verify_token(token: str) -> dict | None:
    try:
        decoded_token_data = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])

        # Check if the token has expired
        if decoded_token_data["exp"] < int(datetime.now(timezone.utc).timestamp()):
            return {"status": "expired"}
        return {"status": "valid", "data": decoded_token_data}
    except jwt.ExpiredSignatureError:
        return {"status": "expired"}
    except jwt.JWTError:
        return None


def _find_refresh_token(db: Session, raw_token: str) -> RefreshToken | None:
    statement = select(RefreshToken).where(
        RefreshToken.token_hash == hash_refresh_token(raw_token),
        RefreshToken.expires_at > datetime.now(timezone.utc),
    )
    return db.exec(statement).first()


def verify_refresh_token(db: Session, token: str) -> UUID:
    refresh_token = _find_refresh_token(db, token)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )
    return refresh_token.user_id


def revoke_refresh_token(db: Session, token: str) -> None:
    refresh_token = _find_refresh_token(db, token)
    if refresh_token:
        db.delete(refresh_token)
        db.commit()


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """The signed-in user, from a login (a JWT) or a personal access token.

    A read token may only read: anything but GET is refused. The request
    remembers which it was (request.state.by_token), for the routes that only a
    person who signed in may use."""
    request.state.by_token = token.startswith(TOKEN_PREFIX)
    if request.state.by_token:
        key = find_access_token(db, token)
        user = get_user_by_id(db, key.owner) if key and key.owner else None
        if user is None:
            raise InvalidCredentialsException("Invalid or expired token")
        if key.scope != "write" and request.method not in READ_METHODS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This token can only read. Make a write token to change things.",
            )
        return user
    token_data = verify_token(token)
    if token_data is None or token_data["status"] != "valid":
        raise InvalidCredentialsException("Invalid or expired token")
    user_id = token_data["data"].get("sub")
    if user_id is None:
        raise InvalidCredentialsException("Token does not contain user ID")
    user_id = UUID(user_id)
    user = get_user_by_id(db, user_id)
    if user is None:
        raise InvalidCredentialsException("User does not exist")
    return user


async def validate_api_key(
    api_key: str = Header(..., alias="X-API-Key"), db: Session = Depends(get_db)
):
    key_record = find_access_token(db, api_key)
    if key_record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired API key",
        )
    return key_record
