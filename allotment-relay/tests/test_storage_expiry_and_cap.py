#!/usr/bin/env python3
"""玩家许愿（曳月）：潮柜/冰箱显示什么时候会坏、一天内要坏的高亮；已有一台再买潮柜/冰箱会被挡下（格子不叠加）。

只加显示和购买拦截，不改变质规则、不改格子上限。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

H = 3600


async def _boot(tmp: Path):
    os.environ["DATA_DIR"] = str(tmp)
    from server import config, db

    config.DATA_DIR = tmp
    config.DB_PATH = tmp / "relay.db"
    db.DATA_DIR = tmp
    db.DB_PATH = tmp / "relay.db"
    await db.init_db()
    return db


async def _enroll(db, email: str, name: str, *, fittings: tuple[tuple[str, str], ...] = ()) -> tuple[int, int]:
    key = await db.create_api_key(email)
    row = await db.get_key_row(key)
    await db.enroll_steward(row["id"], name, "", "naturalist", "")
    async with db.connect() as conn:
        sid = (await (await conn.execute("SELECT id FROM stewards WHERE key_id=?", (row["id"],))).fetchone())[0]
        await conn.execute(
            "UPDATE stewards SET tickets=5000, energy=100, health=100, hut_built=1, hut_level=3, "
            "last_active_at=?, last_bar_shift_at=? WHERE id=?",
            (db.now(), db.now(), sid),
        )
        for slot, key_ in fittings:
            await conn.execute(
                "INSERT INTO hut_fittings (steward_id, slot, item_key, installed_at) VALUES (?,?,?,?)",
                (sid, slot, key_, db.now()),
            )
        await conn.commit()
    return row["id"], sid


BOTH = (("soft_1", "cabinet"), ("soft_2", "fridge"))


def _travel(monkeypatch, db, hours: float) -> None:
    real = db.now
    monkeypatch.setattr(db, "now", lambda: real() + int(hours * H))


async def _duty(db, sid: int) -> None:
    async with db.connect() as conn:
        await conn.execute(
            "UPDATE stewards SET last_active_at=?, last_bar_shift_at=? WHERE id=?", (db.now(), db.now(), sid),
        )
        await conn.commit()


async def _tickets(db, sid: int) -> int:
    async with db.connect() as conn:
        return int((await (await conn.execute("SELECT tickets FROM stewards WHERE id=?", (sid,))).fetchone())[0])


async def _bag(db, sid: int, item: str) -> int:
    async with db.connect() as conn:
        row = await (await conn.execute(
            "SELECT quantity FROM satchel WHERE steward_id=? AND item=?", (sid, item))).fetchone()
    return int(row[0]) if row else 0


# ── 1. 到期显示 ─────────────────────────────────────────────────────────

def test_fmt_left_and_levels() -> None:
    from server import item_traits as t

    assert t.fmt_left(2 * 86400 + 3 * H + 5) == "2天3小时"
    assert t.fmt_left(86400) == "1天"
    assert t.fmt_left(5 * H + 59) == "5小时"
    assert t.fmt_left(30) == "1分钟"
    now = 1_000_000
    assert t.expiry_level(None, now) == ""
    assert t.expiry_level({"first_at": now + 30 * H}, now) == ""
    assert t.expiry_level({"first_at": now + 23 * H}, now) == "soon"
    assert t.expiry_level({"first_at": now - 1}, now) == "spoiled"
    assert t.expiry_short(None, now) == "不会坏"
    assert t.expiry_short({"first_at": now + 20 * H}, now) == "快过期 剩20小时"
    assert t.expiry_short({"first_at": now + 50 * H}, now) == "剩2天2小时"
    assert t.expiry_short({"first_at": now}, now) == "已到期"


def test_cabinet_status_shows_expiry_and_flags_soon(monkeypatch) -> None:
    asyncio.run(_cab_status(monkeypatch))


async def _cab_status(monkeypatch) -> None:
    from server import hut, item_traits

    db = await _boot(Path(tempfile.mkdtemp(prefix="exp-cab-")))
    _k, a = await _enroll(db, "a@x.com", "看柜", fittings=BOTH)
    async with db.connect() as conn:
        await item_traits.grant_satchel(conn, a, "fish_herring", 4)   # 鱼 36h ×1.8 = 64.8h
        await item_traits.grant_satchel(conn, a, "crop_kale", 6)      # 甘蓝 72h ×1.8 = 129.6h
        await conn.commit()
    s = await db.get_steward_by_id(a)
    await hut.cabinet_command(s, ["存", "fish_herring", "4"])
    await hut.cabinet_command(s, ["存", "crop_kale", "6"])
    # 刚存：都不算快过期
    out = await hut.cabinet_command(await db.get_steward_by_id(a), [])
    assert "剩 2天16小时" in out, out          # 64.8h
    assert "剩 5天9小时" in out, out           # 129.6h
    assert not any("快过期" in line for line in out.splitlines() if line.startswith("  ")), out
    assert "⚠" not in out
    # 过 48 小时：鱼只剩 16.8h → 快过期；甘蓝还剩 81.6h
    _travel(monkeypatch, db, 48)
    await _duty(db, a)
    out = await hut.cabinet_command(await db.get_steward_by_id(a), [])
    fish_line = next(line for line in out.splitlines() if "fish_herring" in line)
    kale_line = next(line for line in out.splitlines() if "crop_kale" in line)
    assert "剩 16小时" in fish_line and "快过期" in fish_line and "坏）" in fish_line, fish_line
    assert "快过期" not in kale_line, kale_line
    assert "⚠ 1 样一天内过期" in out and "hut_ops 冰柜 快过期" in out
    # 变质规则没变：寿命仍按 ×1.8，存取不重新计时
    async with db.connect() as conn:
        (spoil_at,), = await (await conn.execute(
            "SELECT spoil_at FROM item_trait_batches WHERE steward_id=? AND loc='cabinet' AND item='fish_herring'",
            (a,))).fetchall()
    assert abs((spoil_at - db.now()) / H - (36 * 1.8 - 48)) < 0.05


def test_expiring_filter_lists_only_soon_across_cabinet_and_fridge(monkeypatch) -> None:
    asyncio.run(_expiring(monkeypatch))


async def _expiring(monkeypatch) -> None:
    from server import hut, item_traits, kitchen

    db = await _boot(Path(tempfile.mkdtemp(prefix="exp-filter-")))
    k, a = await _enroll(db, "a@x.com", "快坏", fittings=BOTH)
    dish = kitchen.dish_item("salt_crab", 4)
    async with db.connect() as conn:
        await item_traits.grant_satchel(conn, a, "fish_herring", 3)   # 柜里 64.8h
        await item_traits.grant_satchel(conn, a, "crop_kale", 5)      # 柜里 129.6h
        await db.add_item(conn, a, dish, 2)
        await item_traits.register_gain(conn, a, dish, 2)             # 熟菜 18h → 冰箱 63h
        await conn.commit()
    s = await db.get_steward_by_id(a)
    await hut.cabinet_command(s, ["存", "fish_herring", "3"])
    await hut.cabinet_command(s, ["存", "crop_kale", "5"])
    await kitchen.fridge_put(await db.get_steward_by_id(a), dish, 2)

    out = await hut.hut_ops(k, "冰柜 快过期")
    assert "没有一天内会坏的货" in out, out

    _travel(monkeypatch, db, 50)          # 鱼剩 14.8h，熟菜剩 13h，甘蓝剩 79.6h
    await _duty(db, a)
    out = await hut.hut_ops(k, "冰柜 快过期")
    assert "一天内过期 2 样" in out, out
    body = out.splitlines()
    assert any(line.strip().startswith("冰箱") and "快过期" in line for line in body), out
    assert any("潮柜" in line and "fish_herring" in line for line in body), out
    assert "crop_kale" not in out
    # 先坏的在前：熟菜（13h）排在鱼（14.8h）前面
    fridge_i = next(i for i, line in enumerate(body) if line.strip().startswith("冰箱"))
    fish_i = next(i for i, line in enumerate(body) if "fish_herring" in line)
    assert fridge_i < fish_i
    # 冰箱状态那一行也写到期
    fr = await kitchen.fridge_status_text(await db.get_steward_by_id(a))
    assert "快过期" in fr and "坏）" in fr, fr
    # 同义词
    assert "一天内过期" in await hut.hut_ops(k, "柜子 快坏")


def test_web_storage_rows_carry_expiry_and_warn(monkeypatch) -> None:
    asyncio.run(_web_rows(monkeypatch))


async def _web_rows(monkeypatch) -> None:
    from server import hut, item_traits

    db = await _boot(Path(tempfile.mkdtemp(prefix="exp-web-")))
    _k, a = await _enroll(db, "a@x.com", "网页看柜", fittings=BOTH)
    async with db.connect() as conn:
        await item_traits.grant_satchel(conn, a, "fish_herring", 3)
        await item_traits.grant_satchel(conn, a, "crop_kale", 5)
        await conn.commit()
    s = await db.get_steward_by_id(a)
    await hut.cabinet_command(s, ["存", "fish_herring", "3"])
    await hut.cabinet_command(s, ["存", "crop_kale", "5"])
    _travel(monkeypatch, db, 50)
    async with db.connect() as conn:
        view = await hut.player_view(conn, await db.get_steward_by_id(a))
    rows = {r["id"]: r for r in view["items"]["cabinet"]}
    fish, kale = rows["take-fish_herring"], rows["take-crop_kale"]
    assert fish.get("warn") == "soon" and fish["note"].startswith("快过期 剩14小时"), fish
    assert "坏）" in fish["detail"]
    assert "warn" not in kale and kale["note"].startswith("柜里 5 · 剩3天"), kale
    # 先坏的排前面
    ids = [r["id"] for r in view["items"]["cabinet"] if r["kind"] == "take"]
    assert ids.index("take-fish_herring") < ids.index("take-crop_kale")
    cab_tab = next(t for t in view["tabs"] if t["key"] == "cabinet")
    assert cab_tab["badge"] == "⚠1"
    assert any(r["id"] == "fridge-cap" and "固定 12 格" in r["note"] for r in view["items"]["cabinet"])
    # 过了期还没开柜：红色
    _travel(monkeypatch, db, 70)
    async with db.connect() as conn:
        view = await hut.player_view(conn, await db.get_steward_by_id(a))
    fish = next(r for r in view["items"]["cabinet"] if r["id"] == "take-fish_herring")
    assert fish["warn"] == "spoiled" and fish["note"].startswith("已到期")


def test_island_js_highlights_warn_rows() -> None:
    js = (ROOT / "server/static/island/scenes/hut.js").read_text(encoding="utf-8")
    css = (ROOT / "server/static/island/island.css").read_text(encoding="utf-8")
    assert 'row.warn === "soon"' in js and "is-warn" in js and "is-spoiled" in js
    assert ".island-shop-sku.is-warn" in css and ".island-shop-sku.is-spoiled" in css


# ── 2. 已有一台再买：挡下，不扣票 ─────────────────────────────────────────

def test_buy_second_fridge_blocked_no_charge(monkeypatch) -> None:
    asyncio.run(_second_fridge())


async def _second_fridge() -> None:
    from server import hut

    db = await _boot(Path(tempfile.mkdtemp(prefix="cap-fr-")))
    k, a = await _enroll(db, "a@x.com", "两台冰箱", fittings=BOTH)
    before = await _tickets(db, a)
    with pytest.raises(ValueError) as exc:
        await hut.hut_ops(k, "buy fridge")
    msg = str(exc.value)
    assert "格子已到上限" in msg and "买了不会叠加" in msg and "没扣票" in msg and "soft_2" in msg, msg
    assert await _tickets(db, a) == before
    assert await _bag(db, a, "fit_fridge") == 0
    with pytest.raises(ValueError):
        await hut.hut_ops(k, "buy 冰柜")      # 别名同样挡


def test_buy_second_cabinet_blocked_and_points_to_expand(monkeypatch) -> None:
    asyncio.run(_second_cab())


async def _second_cab() -> None:
    from server import config, hut

    db = await _boot(Path(tempfile.mkdtemp(prefix="cap-cab-")))
    k, a = await _enroll(db, "a@x.com", "两台潮柜", fittings=(("soft_1", "cabinet"),))
    before = await _tickets(db, a)
    with pytest.raises(ValueError) as exc:
        await hut.hut_ops(k, "buy cabinet")
    msg = str(exc.value)
    assert "不会叠加" in msg and "潮柜 扩" in msg and "没扣票" in msg, msg
    assert await _tickets(db, a) == before
    # 扩到顶后：明确「格子已到上限，买了不会叠加」
    async with db.connect() as conn:
        await conn.execute(
            "UPDATE stewards SET cabinet_extra=? WHERE id=?",
            (config.CABINET_SLOTS_MAX - config.CABINET_SLOTS, a),
        )
        await conn.commit()
    with pytest.raises(ValueError) as exc:
        await hut.hut_ops(k, "buy cabinet")
    msg = str(exc.value)
    assert f"格子已到上限（{config.CABINET_SLOTS_MAX}/{config.CABINET_SLOTS_MAX} 格），买了不会叠加" in msg, msg
    assert await _tickets(db, a) == before
    async with db.connect() as conn:
        view = await hut.player_view(conn, await db.get_steward_by_id(a))
    assert any(r["id"] == "cab-cap" and "不会叠加" in r["note"] for r in view["items"]["cabinet"])
    assert not any(r["id"] == "expand" for r in view["items"]["cabinet"])


def test_spare_in_bag_also_blocks_and_first_buy_still_works() -> None:
    asyncio.run(_bag_spare())


async def _bag_spare() -> None:
    from server import hut

    db = await _boot(Path(tempfile.mkdtemp(prefix="cap-bag-")))
    k, a = await _enroll(db, "a@x.com", "第一台")
    out = await hut.hut_ops(k, "buy fridge")          # 还没有：照常能买
    assert "购入" in out and await _bag(db, a, "fit_fridge") == 1
    before = await _tickets(db, a)
    with pytest.raises(ValueError) as exc:
        await hut.hut_ops(k, "buy fridge")             # 行囊里已有一台
    assert "行囊里已经有 1 台" in str(exc.value) and "install" in str(exc.value)
    assert await _tickets(db, a) == before and await _bag(db, a, "fit_fridge") == 1
    # 别的软装不受影响
    assert "购入" in await hut.hut_ops(k, "buy compost_bin")


def test_installing_second_cabinet_in_another_slot_blocked() -> None:
    asyncio.run(_install_second())


async def _install_second() -> None:
    from server import db as _db_unused  # noqa: F401
    from server import hut

    db = await _boot(Path(tempfile.mkdtemp(prefix="cap-inst-")))
    k, a = await _enroll(db, "a@x.com", "老存货", fittings=(("soft_1", "cabinet"),))
    async with db.connect() as conn:                  # 改版前多买的那台
        await db.add_item(conn, a, "fit_cabinet", 1)
        await conn.commit()
    with pytest.raises(ValueError) as exc:
        await hut.hut_ops(k, "install soft_2 cabinet")
    assert "不会多一格" in str(exc.value)
    assert await _bag(db, a, "fit_cabinet") == 1      # 没被吞掉


def test_web_buy_install_blocked_with_reason() -> None:
    asyncio.run(_web_buy())


async def _web_buy() -> None:
    from server import db as dbm
    from server.v1 import hut_service
    from server.v1.errors import ApiError

    db = await _boot(Path(tempfile.mkdtemp(prefix="cap-web-")))
    k, a = await _enroll(db, "a@x.com", "网页买", fittings=BOTH)
    before = await _tickets(db, a)
    with pytest.raises(ApiError) as exc:
        await hut_service._buy_install(k, "fridge")   # noqa: SLF001
    assert "买了不会叠加" in exc.value.message
    assert await _tickets(dbm, a) == before
