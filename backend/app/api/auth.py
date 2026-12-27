from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import check_rate_limit
from app.core.security import (
    burn_password_time,
    create_access_token,
    hash_password,
    verify_password,
)
from app.models import User
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

BAD_LOGIN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect email or password",
    headers={"WWW-Authenticate": "Bearer"},
)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: UserCreate, db: Session = Depends(get_db)):
    if not settings.allow_registration:
        raise HTTPException(status_code=403, detail="Registration is closed on this demo.")
    check_rate_limit(
        "register",
        0,
        settings.register_rate_limit_per_minute,
        "Too many sign-ups right now. Please try again in a minute.",
    )
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        name=data.name,
        email=email,
        password_hash=hash_password(data.password),
        role="user",  # always "user"; admins promote people later
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    # The form field is called "username", but we use it for the email
    email = form.username.strip().lower()
    check_rate_limit(
        "login",
        email[:254],
        settings.login_rate_limit_per_minute,
        "Too many sign-in attempts. Please wait a minute.",
    )
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        burn_password_time(form.password)
        raise BAD_LOGIN
    if not verify_password(form.password, user.password_hash) or not user.is_active:
        raise BAD_LOGIN
    return Token(access_token=create_access_token(user.id, user.token_version))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
