import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import create_token, get_current_user, hash_password, verify_password
from ..database import get_db
from ..models import User
from ..schemas import AuthRequest, AuthResponse, UserInfo

router = APIRouter(prefix="/api/auth", tags=["用户认证"])

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fa5]{3,32}$")


@router.post("/register", response_model=AuthResponse, summary="用户注册")
def register(req: AuthRequest, db: Session = Depends(get_db)):
    username = req.username.strip()
    if not _USERNAME_RE.match(username):
        raise HTTPException(status_code=400, detail="用户名需为 3~32 位中英文、数字或下划线")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="该用户名已被注册")
    user = User(username=username, password_hash=hash_password(req.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return AuthResponse(access_token=create_token(user.id, user.username), user=user)


@router.post("/login", response_model=AuthResponse, summary="用户登录")
def login(req: AuthRequest, db: Session = Depends(get_db)):
    username = req.username.strip()
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return AuthResponse(access_token=create_token(user.id, user.username), user=user)


@router.get("/me", response_model=UserInfo, summary="获取当前登录用户")
def me(current_user: User = Depends(get_current_user)):
    return current_user
