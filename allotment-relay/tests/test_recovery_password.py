#!/usr/bin/env python3
"""找回凭证必须「邮箱 + 找回密码」都对；只凭邮箱拿不到凭证。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PW = "海风吹过第八块田"
PW2 = "new-recovery-pass-2"


async def _boot(tmp: Path):
    os.environ["DATA_DIR"] = str(tmp)
    from server import config, db

    config.DATA_DIR = tmp
    config.DB_PATH = tmp / "relay.db"
    db.DATA_DIR = tmp
    db.DB_PATH = tmp / "relay.db"
    await db.init_db()
    return db


def _client(prefix: str):
    tmp = Path(tempfile.mkdtemp(prefix=prefix))
    asyncio.run(_boot(tmp))
    from fastapi.testclient import TestClient
    from server import recovery
    from server.main import app

    recovery.reset_limits()
    return TestClient(app)


def _register(client, email: str, password: str = "", ip: str = "10.0.0.1") -> str:
    res = client.post(
        "/api/keys/generate",
        json={"email": email, "recovery_password": password},
        headers={"x-forwarded-for": ip},
    )
    assert res.status_code == 200, res.text
    return res.json()["api_key"]


def _recover(client, email: str, password: str | None, ip: str = "10.0.0.2"):
    body = {"email": email}
    if password is not None:
        body["password"] = password
    return client.post("/api/keys/recover", json=body, headers={"x-forwarded-for": ip})


def test_hash_roundtrip_and_no_plaintext() -> None:
    from server import recovery

    h = recovery.hash_password(PW)
    assert PW not in h
    assert recovery.verify_password(PW, h)
    assert not recovery.verify_password(PW + "x", h)
    assert recovery.hash_password(PW) != h  # 随机盐


def test_email_only_fails() -> None:
    from server import recovery

    client = _client("recover-email-only-")
    key = _register(client, "only@example.com", PW)
    res = _recover(client, "only@example.com", None)
    assert res.status_code == 400, res.text
    assert "api_key" not in res.json()
    assert key not in res.text
    assert res.json()["detail"] == recovery.RECOVER_FAIL_MSG


def test_wrong_password_and_unknown_email_same_message() -> None:
    client = _client("recover-wrong-")
    _register(client, "wrong@example.com", PW)
    bad = _recover(client, "wrong@example.com", "not-the-password", ip="10.1.0.1")
    ghost = _recover(client, "ghost@example.com", "not-the-password", ip="10.1.0.2")
    assert bad.status_code == ghost.status_code == 400
    assert bad.json() == ghost.json()


def test_correct_password_returns_key_and_plaintext_not_stored() -> None:
    client = _client("recover-ok-")
    key = _register(client, "ok@example.com", PW)
    res = _recover(client, "OK@example.com", PW)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["api_key"] == key
    assert body["mcp_url"].endswith(f"/mcp/?api_key={key}")

    from server import db

    row = asyncio.run(db.get_key_row(key))
    assert row["recovery_hash"] and PW not in row["recovery_hash"]


def test_no_recovery_password_cannot_recover() -> None:
    client = _client("recover-unset-")
    _register(client, "unset@example.com")
    res = _recover(client, "unset@example.com", "whatever-123")
    assert res.status_code == 400
    assert "这一号" in res.json()["detail"]


def test_short_password_rejected() -> None:
    client = _client("recover-short-")
    res = client.post(
        "/api/keys/generate", json={"email": "short@example.com", "recovery_password": "1234567"}
    )
    assert res.status_code == 400
    assert "8" in res.json()["detail"]
    key = _register(client, "short2@example.com")
    res = client.post(
        "/api/keys/recovery-password",
        json={"password": "abc"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert res.status_code == 400


def test_set_needs_key_and_reset_invalidates_old() -> None:
    client = _client("recover-reset-")
    key = _register(client, "reset@example.com")

    no_key = client.post("/api/keys/recovery-password", json={"password": PW})
    assert no_key.status_code == 401
    bad_key = client.post(
        "/api/keys/recovery-password",
        json={"password": PW},
        headers={"Authorization": "Bearer ar_sk_not_a_real_key_xxxx"},
    )
    assert bad_key.status_code == 401

    st = client.get("/api/keys/recovery-password", headers={"Authorization": f"Bearer {key}"})
    assert st.status_code == 200 and st.json()["set"] is False

    first = client.post(
        "/api/keys/recovery-password",
        json={"password": PW},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert first.status_code == 200, first.text
    assert PW not in first.text
    assert _recover(client, "reset@example.com", PW).json()["api_key"] == key

    # 改密码不要旧密码，凭证即身份；旧的立刻作废
    second = client.post(
        "/api/keys/recovery-password",
        json={"api_key": key, "password": PW2},
    )
    assert second.status_code == 200, second.text
    assert "作废" in second.json()["text"]
    assert _recover(client, "reset@example.com", PW, ip="10.2.0.1").status_code == 400
    assert _recover(client, "reset@example.com", PW2, ip="10.2.0.2").json()["api_key"] == key

    st = client.get("/api/keys/recovery-password", headers={"X-API-Key": key})
    assert st.json()["set"] is True


def test_rate_limit_by_ip() -> None:
    from server import recovery

    client = _client("recover-rl-ip-")
    key = _register(client, "rlip@example.com", PW)
    ip = "10.9.9.9"
    for i in range(recovery.RATE_MAX_FAILS):
        res = _recover(client, f"someone{i}@example.com", "wrong-pass-123", ip=ip)
        assert res.status_code == 400
    blocked = _recover(client, "rlip@example.com", PW, ip=ip)
    assert blocked.status_code == 429
    assert key not in blocked.text
    # 换个 IP、邮箱没被打满，照常能找回
    assert _recover(client, "rlip@example.com", PW, ip="10.9.9.10").status_code == 200


def test_rate_limit_by_email() -> None:
    from server import recovery

    client = _client("recover-rl-email-")
    key = _register(client, "rlmail@example.com", PW)
    for i in range(recovery.RATE_MAX_FAILS):
        res = _recover(client, "rlmail@example.com", "wrong-pass-123", ip=f"10.8.0.{i}")
        assert res.status_code == 400
    blocked = _recover(client, "rlmail@example.com", PW, ip="10.8.1.1")
    assert blocked.status_code == 429
    assert key not in blocked.text


def test_steward_ops_sets_recovery_password() -> None:
    client = _client("recover-mcp-")
    key = _register(client, "mcp@example.com")
    from server import db
    from server import mcp_dispatch as mux

    row = asyncio.run(db.get_key_row(key))
    kid = int(row["id"])

    status = asyncio.run(mux.steward_ops(kid, "找回密码"))
    assert "还没设置" in status
    out = asyncio.run(mux.steward_ops(kid, f"找回密码 {PW}"))
    assert "已设好" in out and PW not in out
    assert _recover(client, "mcp@example.com", PW).json()["api_key"] == key

    out2 = asyncio.run(mux.steward_ops(kid, f"找回密码 {PW2}"))
    assert "作废" in out2 and PW2 not in out2
    assert _recover(client, "mcp@example.com", PW, ip="10.3.0.1").status_code == 400
    assert _recover(client, "mcp@example.com", PW2, ip="10.3.0.2").status_code == 200

    try:
        asyncio.run(mux.steward_ops(kid, "找回密码 short"))
        raise AssertionError("短密码应被拒")
    except ValueError as exc:
        assert "8" in str(exc)
