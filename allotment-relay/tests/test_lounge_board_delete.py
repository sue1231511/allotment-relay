#!/usr/bin/env python3
"""玩家反馈 #58：许愿墙作者能撕自己的帖（MCP + 网页），别人的撕不了；回复一并隐藏。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def _boot(tmp: Path):
    os.environ["DATA_DIR"] = str(tmp)
    from server import config, db

    config.DATA_DIR = tmp
    config.DB_PATH = tmp / "relay.db"
    db.DATA_DIR = tmp
    db.DB_PATH = tmp / "relay.db"
    await db.init_db()
    return db


async def _enroll(db, email: str, name: str) -> tuple[str, int]:
    key = await db.create_api_key(email)
    row = await db.get_key_row(key)
    await db.enroll_steward(row["id"], name, "", "naturalist", "")
    return key, row["id"]


def test_board_delete_own_only_mcp(monkeypatch) -> None:
    asyncio.run(_test_board_delete_own_only_mcp(monkeypatch))


async def _test_board_delete_own_only_mcp(monkeypatch) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="board-del-"))
    db = await _boot(tmp)
    from server import config, lounge

    monkeypatch.setattr(lounge, "LOUNGE_BOARD_COOLDOWN_SEC", 0)
    monkeypatch.setattr(lounge, "LOUNGE_BOARD_REPLY_COOLDOWN_SEC", 0)
    _, author_kid = await _enroll(db, "author@example.com", "许愿人")
    _, other_kid = await _enroll(db, "other@example.com", "路人")
    _, mod_kid = await _enroll(db, "mod@example.com", "墙管")
    monkeypatch.setattr(config, "LOUNGE_MOD_NAMES", frozenset({"墙管"}))

    help_text = await lounge.lounge_ops(author_kid, "help")
    assert "撕墙" in help_text and "只能撕自己" in help_text

    wish = await lounge.lounge_ops(author_kid, "许愿 想加钓鱼大赛")
    wish_id = int(wish.split("#", 1)[1].split("：", 1)[0])
    keep = await lounge.lounge_ops(author_kid, "反馈 温室按钮没反应")
    keep_id = int(keep.split("#", 1)[1].split("：", 1)[0])
    await lounge.lounge_ops(mod_kid, f"回墙 {wish_id} 收到，排期了")

    # 别人删不了；管理员也只有回墙权限，不能替人删
    with pytest.raises(ValueError, match="只能撕自己"):
        await lounge.lounge_ops(other_kid, f"撕墙 {wish_id}")
    with pytest.raises(ValueError, match="只能撕自己"):
        await lounge.lounge_ops(mod_kid, f"删墙 {wish_id}")
    board = await lounge.lounge_ops(other_kid, "许愿墙")
    assert "钓鱼大赛" in board and "排期了" in board

    with pytest.raises(ValueError, match="用法"):
        await lounge.lounge_ops(author_kid, "撕墙")

    done = await lounge.lounge_ops(author_kid, f"撕墙 {wish_id}")
    assert f"#{wish_id}" in done and "回复一并隐藏" in done

    # 帖和回复都从墙上消失，另一条不受影响
    board = await lounge.lounge_ops(other_kid, "许愿墙")
    assert "钓鱼大赛" not in board and "排期了" not in board
    assert "温室按钮" in board
    items = await lounge.list_board_items()
    assert [i["id"] for i in items] == [keep_id]
    with pytest.raises(ValueError):
        await lounge.get_board_item(wish_id)
    # 删掉的不能再点亮、回复、重复删
    with pytest.raises(ValueError):
        await lounge.lounge_ops(other_kid, f"点亮 {wish_id}")
    with pytest.raises(ValueError):
        await lounge.lounge_ops(mod_kid, f"回墙 {wish_id} 还在吗")
    with pytest.raises(ValueError, match="已经撕了"):
        await lounge.lounge_ops(author_kid, f"撕墙 {wish_id}")

    # board delete / 许愿墙 delete 两种写法也能删
    out = await lounge.lounge_ops(author_kid, f"board delete {keep_id}")
    assert f"#{keep_id}" in out
    assert await lounge.list_board_items() == []

    # 软删：库里行还在，冷却照算，删了重贴绕不过冷却
    async with db.connect() as conn:
        rows = await (await conn.execute(
            "SELECT id, deleted FROM lounge_board ORDER BY id"
        )).fetchall()
    assert [(int(r[0]), int(r[1])) for r in rows] == [(wish_id, 1), (keep_id, 1)]
    monkeypatch.setattr(lounge, "LOUNGE_BOARD_COOLDOWN_SEC", 600)
    with pytest.raises(ValueError, match="贴得太密"):
        await lounge.lounge_ops(author_kid, "许愿 再贴一次")


def test_board_delete_web_api(monkeypatch) -> None:
    asyncio.run(_test_board_delete_web_api(monkeypatch))


async def _test_board_delete_web_api(monkeypatch) -> None:
    import httpx

    tmp = Path(tempfile.mkdtemp(prefix="board-del-web-"))
    db = await _boot(tmp)
    from server import lounge
    from server.main import app

    monkeypatch.setattr(lounge, "LOUNGE_BOARD_COOLDOWN_SEC", 0)
    author_key, _ = await _enroll(db, "webauthor@example.com", "网页许愿")
    other_key, _ = await _enroll(db, "webother@example.com", "网页路人")
    mine = await lounge.human_post_board(author_key, "wish", "人类也想加派对")
    theirs = await lounge.human_post_board(other_key, "feedback", "别人的反馈")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        listing = (await client.get("/api/lounge/board")).json()["items"]
        by_id = {i["id"]: i for i in listing}
        # 前端按 steward_name 和 /api/lounge/me 的 steward_name 比对决定显示删除按钮
        assert by_id[mine["id"]]["steward_name"] == "网页许愿"
        me = (await client.post("/api/lounge/me", json={"api_key": author_key})).json()
        assert me["steward_name"] == "网页许愿"

        bad = await client.post(
            "/api/lounge/board/delete",
            json={"api_key": author_key, "board_id": theirs["id"]},
        )
        assert bad.status_code == 400 and "只能撕自己" in bad.text
        wrong_key = await client.post(
            "/api/lounge/board/delete",
            json={"api_key": "ar_sk_nope", "board_id": mine["id"]},
        )
        assert wrong_key.status_code == 400

        ok = await client.post(
            "/api/lounge/board/delete",
            json={"api_key": author_key, "board_id": mine["id"]},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["board_id"] == mine["id"]
        listing = (await client.get("/api/lounge/board")).json()["items"]
        assert [i["id"] for i in listing] == [theirs["id"]]


def test_board_delete_button_in_lounge_js() -> None:
    js = (ROOT / "server" / "static" / "lounge.js").read_text(encoding="utf-8")
    assert "/api/lounge/board/delete" in js
    assert "data-board-delete" in js
    assert "function isMyBoardItem" in js
    for page in ("lounge.html", "play.html", "island.html"):
        html = (ROOT / "server" / "templates" / page).read_text(encoding="utf-8")
        assert "lounge.js?v=lounge-board-del1" in html, page
