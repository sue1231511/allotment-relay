"""找回密码：玩家自己设的密码，丢了凭证时「邮箱 + 找回密码」换回凭证。

- 库里只存慢哈希（标准库 hashlib.scrypt，随机盐；不可用时退到 pbkdf2_hmac）。
- 明文密码不落库、不写日志、不回显。
- 找回失败一律同一句模糊提示，不泄露邮箱是否存在、有没有设过密码。
- 失败次数按 IP 和按邮箱各计（内存，15 分钟 5 次）。进程重启清零，单实例够用。
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
import threading
import time
from typing import Any

import aiosqlite

from . import db

MIN_LEN = 8
MAX_LEN = 128

RECOVER_FAIL_MSG = (
    "邮箱或找回密码不对。没设过找回密码的号没法自助找回："
    "请先用凭证登录（上手页头像打开「这一号」），设置找回密码。"
)
RATE_LIMIT_MSG = "尝试次数太多，请 15 分钟后再试。"

RATE_WINDOW = 15 * 60
RATE_MAX_FAILS = 5

_SCRYPT_N = 2 ** 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_PBKDF2_ITER = 240_000


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def validate_password(password: str) -> str:
    """校验长度。首尾空白去掉（设置和找回两边一样处理）。"""
    pw = (password or "").strip()
    if len(pw) < MIN_LEN:
        raise ValueError(f"找回密码至少 {MIN_LEN} 位。")
    if len(pw) > MAX_LEN:
        raise ValueError(f"找回密码最多 {MAX_LEN} 位。")
    return pw


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    pw = password.encode("utf-8")
    if hasattr(hashlib, "scrypt"):
        dk = hashlib.scrypt(
            pw, salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
            maxmem=64 * 1024 * 1024, dklen=32,
        )
        return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(dk)}"
    dk = hashlib.pbkdf2_hmac("sha256", pw, salt, _PBKDF2_ITER, dklen=32)
    return f"pbkdf2_sha256${_PBKDF2_ITER}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    if not stored:
        return False
    pw = (password or "").encode("utf-8")
    try:
        parts = stored.split("$")
        if parts[0] == "scrypt" and len(parts) == 6:
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            salt, want = _unb64(parts[4]), _unb64(parts[5])
            got = hashlib.scrypt(
                pw, salt=salt, n=n, r=r, p=p,
                maxmem=64 * 1024 * 1024, dklen=len(want),
            )
            return hmac.compare_digest(got, want)
        if parts[0] == "pbkdf2_sha256" and len(parts) == 4:
            it = int(parts[1])
            salt, want = _unb64(parts[2]), _unb64(parts[3])
            got = hashlib.pbkdf2_hmac("sha256", pw, salt, it, dklen=len(want))
            return hmac.compare_digest(got, want)
    except (ValueError, TypeError):
        return False
    return False


# 邮箱不存在时也跑一次同样代价的校验，免得靠响应时间猜邮箱
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# ---------------------------------------------------------------- 限流（内存）

_fail_lock = threading.Lock()
_fails: dict[str, list[float]] = {}


def _prune(key: str, now_ts: float) -> list[float]:
    hits = [t for t in _fails.get(key, []) if now_ts - t < RATE_WINDOW]
    if hits:
        _fails[key] = hits
    else:
        _fails.pop(key, None)
    return hits


def is_limited(ip: str, email: str) -> bool:
    now_ts = time.monotonic()
    with _fail_lock:
        for key in (f"ip:{ip}", f"email:{email}"):
            if len(_prune(key, now_ts)) >= RATE_MAX_FAILS:
                return True
    return False


def note_failure(ip: str, email: str) -> None:
    now_ts = time.monotonic()
    with _fail_lock:
        for key in (f"ip:{ip}", f"email:{email}"):
            _prune(key, now_ts)
            _fails.setdefault(key, []).append(now_ts)


def clear_email_failures(email: str) -> None:
    with _fail_lock:
        _fails.pop(f"email:{email}", None)


def reset_limits() -> None:
    """测试用。"""
    with _fail_lock:
        _fails.clear()


# ---------------------------------------------------------------- 库操作


async def set_recovery_password(key_id: int, password: str) -> None:
    """设置或覆盖找回密码。覆盖后旧密码立即作废。"""
    pw = validate_password(password)
    hashed = await asyncio.to_thread(hash_password, pw)
    async with db.connect() as conn:
        await conn.execute(
            "UPDATE api_keys SET recovery_hash = ?, recovery_set_at = ? WHERE id = ?",
            (hashed, db.now(), int(key_id)),
        )
        await conn.commit()


async def has_recovery_password(key_id: int) -> bool:
    async with db.connect() as conn:
        cur = await conn.execute(
            "SELECT recovery_hash FROM api_keys WHERE id = ?", (int(key_id),)
        )
        row = await cur.fetchone()
    return bool(row and row[0])


async def recover_with_password(email: str, password: str) -> str | None:
    """邮箱 + 找回密码都对才返回凭证；否则 None（不区分原因）。"""
    email = (email or "").strip().lower()
    password = (password or "").strip()
    async with db.connect() as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute(
            "SELECT api_key, recovery_hash FROM api_keys "
            "WHERE email = ? AND recovery_hash != '' ORDER BY id DESC",
            (email,),
        )
        rows: list[Any] = list(await cur.fetchall())
    if not email or not password or not rows:
        await asyncio.to_thread(verify_password, password or "x", _DUMMY_HASH)
        return None
    for row in rows:
        if await asyncio.to_thread(verify_password, password, row["recovery_hash"]):
            return str(row["api_key"])
    return None


async def steward_ops_text(key_id: int, rest: str) -> str:
    """MCP：steward_ops 找回密码 [新密码]。回复里绝不回显密码。"""
    pw = rest or ""
    if not pw.strip():
        state = "已设置" if await has_recovery_password(key_id) else "还没设置"
        return (
            f"找回密码：{state}。\n"
            "用法：steward_ops 找回密码 你的新密码（至少 8 位）。设过的再发一次就是改，旧密码立刻作废。\n"
            "用途：凭证丢了，去 /recover 填邮箱 + 找回密码换回凭证。没设过就没法自助找回。\n"
            "注意：在这里设，密码会留在和管家的对话里；介意就请人类去上手页头像「这一号」里设。"
        )
    had = await has_recovery_password(key_id)
    await set_recovery_password(key_id, pw)
    verb = "已改好，旧找回密码已作废" if had else "已设好"
    return (
        f"找回密码{verb}（这里不回显密码）。"
        "凭证丢了就去 /recover 填登记邮箱 + 这个找回密码。"
    )
