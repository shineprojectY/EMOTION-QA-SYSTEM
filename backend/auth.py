import base64
import hashlib
import hmac
import json
import time
from typing import Dict, Optional
from fastapi import Header, HTTPException
from .config import APP_SECRET


def create_token(user_id: str, username: str, role: str, ttl_seconds: int = 86400 * 7) -> str:
    payload = {
        "user_id": user_id,
        "username": username,
        "role": role,
        "exp": int(time.time()) + ttl_seconds,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
    sig = hmac.new(APP_SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_token(token: str) -> Optional[Dict[str, str]]:
    try:
        raw, sig = token.split(".", 1)
        expected = hmac.new(APP_SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def get_current_user(authorization: Optional[str] = Header(default=None)) -> Dict[str, str]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录或缺少 Bearer Token")
    token_str = authorization[len("Bearer "):].strip()
    user = verify_token(token_str)
    if not user:
        raise HTTPException(status_code=401, detail="登录状态无效或已过期")
    return user


def require_admin(authorization: Optional[str] = Header(default=None)) -> Dict[str, str]:
    user = get_current_user(authorization)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="当前账号为学生权限，无权上传或维护资料")
    return user
