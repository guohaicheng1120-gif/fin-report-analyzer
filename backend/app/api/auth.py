import os
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import create_token, get_current_user, hash_password, verify_password
from ..database import get_db
from ..models import User
from ..schemas import AuthRequest, AuthResponse, ChangePasswordRequest, UserInfo
from ..storage import get_storage

router = APIRouter(prefix="/api/auth", tags=["用户认证"])

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fa5]{3,32}$")
_MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2MB
_EXT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _detect_image_ext(data: bytes) -> str:
    """根据文件魔数识别图片格式，防止伪造扩展名。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    return ""


def _to_user_info(user: User) -> UserInfo:
    avatar_url = None
    if user.avatar_key:
        tag = os.path.splitext(os.path.basename(user.avatar_key))[0]
        avatar_url = f"/api/auth/avatar/{user.id}?v={tag}"
    return UserInfo(id=user.id, username=user.username, avatar_url=avatar_url, created_at=user.created_at)


@router.post("/register", response_model=AuthResponse, summary="用户注册")
def register(req: AuthRequest, db: Session = Depends(get_db)):
    username = req.username.strip()
    if not _USERNAME_RE.match(username):
        raise HTTPException(status_code=400, detail="用户名需为 3~32 位中英文、数字或下划线")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="该用户名已被注册")
    user = User(username=username, password_hash=hash_password(req.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="该用户名已被注册")
    db.refresh(user)
    return AuthResponse(
        access_token=create_token(user.id, user.username, user.token_version or 0),
        user=_to_user_info(user),
    )


@router.post("/login", response_model=AuthResponse, summary="用户登录")
def login(req: AuthRequest, db: Session = Depends(get_db)):
    username = req.username.strip()
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return AuthResponse(
        access_token=create_token(user.id, user.username, user.token_version or 0),
        user=_to_user_info(user),
    )


@router.get("/me", response_model=UserInfo, summary="获取当前登录用户")
def me(current_user: User = Depends(get_current_user)):
    return _to_user_info(current_user)


@router.post("/password", summary="修改当前用户密码")
def change_password(
    req: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(req.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="原密码不正确")
    if req.old_password == req.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与原密码相同")
    current_user.password_hash = hash_password(req.new_password)
    current_user.token_version = int(current_user.token_version or 0) + 1
    db.commit()
    new_token = create_token(current_user.id, current_user.username, current_user.token_version)
    return {"ok": True, "access_token": new_token}


@router.post("/avatar", response_model=UserInfo, summary="上传或更换用户头像")
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = await file.read(_MAX_AVATAR_BYTES + 1)
    if len(data) > _MAX_AVATAR_BYTES:
        raise HTTPException(status_code=413, detail="头像图片大小不能超过 2MB")
    ext = _detect_image_ext(data)
    if not ext:
        raise HTTPException(status_code=400, detail="仅支持 PNG / JPG / WEBP / GIF 格式图片")

    storage = get_storage()
    old_key = current_user.avatar_key
    new_key = f"avatars/u{current_user.id}_{uuid.uuid4().hex[:10]}{ext}"
    await run_in_threadpool(storage.save, new_key, data)
    try:
        current_user.avatar_key = new_key
        await run_in_threadpool(db.commit)
        await run_in_threadpool(db.refresh, current_user)
    except Exception:
        db.rollback()
        try:
            await run_in_threadpool(storage.delete, new_key)
        except Exception:
            pass
        raise
    if old_key and old_key != new_key:
        try:
            await run_in_threadpool(storage.delete, old_key)
        except Exception:
            pass
    return _to_user_info(current_user)


@router.get("/avatar/{user_id}", summary="获取用户头像图片")
def get_avatar(user_id: int, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user or not user.avatar_key:
        raise HTTPException(status_code=404, detail="未设置头像")
    try:
        data = get_storage().load(user.avatar_key)
    except Exception:
        raise HTTPException(status_code=404, detail="头像文件不存在")
    ext = os.path.splitext(user.avatar_key)[1].lower()
    return Response(
        content=data,
        media_type=_EXT_MIME.get(ext, "image/png"),
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )
