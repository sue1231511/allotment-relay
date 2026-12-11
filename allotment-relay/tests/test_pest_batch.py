#!/usr/bin/env python3
"""玩家反馈 #60：一键治虫（plot_ops 虫害 全部 动作 + /api/v1/farm/pests/treat-all）。

一键只是把单块 handle() 逐块跑一遍：每块照单块扣票扣料，不打折、不免费；
票或料不够就停在那一块，已处理的照算，没处理的列出来。
"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest


async def _setup(folder: Path, email: str = "pest@example.com", name: str = "治虫人"):
    from server import db

    await db.init_db()
    key = await db.create_api_key(email)
    row = await db.get_key_row(key)
    await db.enroll_steward(row["id"], name, "", "naturalist", "")
    s = await db.get_steward_by_key_id(row["id"])
    return key, row, s


async def _plots(db, sid: int) -> dict[str, list[int]]:
    async with db.connect() as conn:
        veg = [r[0] for r in await (await conn.execute(
            "SELECT id FROM parcels WHERE steward_id=? AND COALESCE(orchard,0)=0 AND COALESCE(greenhouse,0)=0 ORDER BY slot",
            (sid,),
        )).fetchall()]
        orchard = [r[0] for r in await (await conn.execute(
            "SELECT id FROM parcels WHERE steward_id=? AND COALESCE(orchard,0)=1 ORDER BY slot",
            (sid,),
        )).fetchall()]
    return {"veg": veg, "orchard": orchard}


async def _set_pest(db, pid: int, key: str, crop: str = "kale", level: int = 1) -> None:
    async with db.connect() as conn:
        await conn.execute(
            "UPDATE parcels SET crop=?, planted_at=?, pest_key=?, pest_level=? WHERE id=?",
            (crop, db.now(), key, level, pid),
        )
        await conn.commit()


async def _tickets(db, sid: int) -> int:
    return int((await db.get_steward_by_id(sid))["tickets"])


async def _set_tickets(db, sid: int, n: int) -> None:
    async with db.connect() as conn:
        await conn.execute("UPDATE stewards SET tickets=? WHERE id=?", (n, sid))
        await conn.commit()


async def _pest_keys(db, sid: int) -> dict[int, str | None]:
    async with db.connect() as conn:
        rows = await (await conn.execute(
            "SELECT id, pest_key FROM parcels WHERE steward_id=?", (sid,)
        )).fetchall()
    return {int(r[0]): (r[1] or None) for r in rows}


def test_batch_drug_charges_per_plot_and_stops_when_short(pin_random) -> None:
    async def run():
        from server import db, game, plot_pests

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.object(db, "DATA_DIR", folder), patch.object(db, "DB_PATH", folder / "relay.db"):
                _, _, s = await _setup(folder)
                sid = s["id"]
                plots = await _plots(db, sid)
                assert len(plots["veg"]) >= 3 and plots["orchard"]
                v1, v2, v3 = plots["veg"][:3]
                o1 = plots["orchard"][0]
                await _set_pest(db, v1, "aphid")
                await _set_pest(db, v2, "blight", level=2)
                await _set_pest(db, v3, "sinkhole")
                await _set_pest(db, o1, "rats", crop="orange")

                # 没给动作：只给用法，不动任何东西
                await _set_tickets(db, sid, 25)
                with pytest.raises(ValueError, match="虫害 全部 施药"):
                    await game._plot_one(s, "虫害 全部")
                assert await _tickets(db, sid) == 25

                # 列表里带一键提示
                listing = await game._plot_one(s, "虫害")
                assert "虫害 全部 施药" in listing

                # 拔除不进一键（会毁作物）
                with pytest.raises(ValueError, match="一键治虫"):
                    await game._plot_one(s, "虫害 全部 拔除")
                assert (await _pest_keys(db, sid))[v1] == "aphid"

                # 25 票：每块 10 票，只够两块；第三块（果园）停下，地陷不对路被跳过
                pin_random(plot_pests, 0.0)  # 药一定生效
                out = await game._plot_one(s, "虫害 全部 施药")
                assert await _tickets(db, sid) == 25 - 2 * plot_pests.DRUG_TICKETS
                assert "处置了 2 块" in out
                assert f"-{2 * plot_pests.DRUG_TICKETS} 票" in out
                assert "停在这里" in out and f"施药要 {plot_pests.DRUG_TICKETS} 票" in out
                assert "还有 1 块没处理" in out and "园1" in out
                assert "跳过 1 块" in out and "地陷" in out
                keys = await _pest_keys(db, sid)
                assert keys[v1] is None and keys[v2] is None
                assert keys[o1] == "rats" and keys[v3] == "sinkhole"

                # 手工不花票，照单块的概率走（钉成必清）
                out = await game._plot_one(s, "果园 虫害 全部 手工")
                assert await _tickets(db, sid) == 25 - 2 * plot_pests.DRUG_TICKETS
                assert "处置了 1 块" in out
                keys = await _pest_keys(db, sid)
                assert keys[o1] is None
                assert keys[v3] == "sinkhole"  # 果园范围不碰份地

                # 地陷填土：票不够 12 时一块都不处理，也不扣堆肥
                async with db.connect() as conn:
                    await db.add_item(conn, sid, "compost", plot_pests.SINKHOLE_FILL_COMPOST)
                    await conn.commit()
                compost0 = (await db.get_satchel(sid)).get("compost", 0)
                out = await game._plot_one(s, "虫害 全部 填土")
                assert "停在这里" in out and "填土要" in out
                assert await _tickets(db, sid) == 5
                assert (await db.get_satchel(sid)).get("compost", 0) == compost0
                assert (await _pest_keys(db, sid))[v3] == "sinkhole"

                # 票够了就照单块扣：12 票 + 堆肥×2
                await _set_tickets(db, sid, 30)
                out = await game._plot_one(s, "虫害 全部 填土")
                assert await _tickets(db, sid) == 30 - plot_pests.SINKHOLE_FILL_TICKETS
                assert (await db.get_satchel(sid)).get("compost", 0) == compost0 - plot_pests.SINKHOLE_FILL_COMPOST
                assert "虫害清完了" in out

                assert "没有虫害" in await game._plot_one(s, "虫害 全部 施药")

    asyncio.run(run())


def test_batch_drug_failure_still_costs_like_single(pin_random) -> None:
    """药没起效时单块也照扣 10 票；一键同样逐块扣，虫还在。"""
    async def run():
        from server import db, plot_pests

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.object(db, "DATA_DIR", folder), patch.object(db, "DB_PATH", folder / "relay.db"):
                _, _, s = await _setup(folder)
                sid = s["id"]
                v1, v2 = (await _plots(db, sid))["veg"][:2]
                await _set_pest(db, v1, "aphid")
                await _set_pest(db, v2, "weed")
                await _set_tickets(db, sid, 100)
                pin_random(plot_pests, 1.0)  # 药一定不起效
                async with db.connect() as conn:
                    result = await plot_pests.handle_all(conn, s, "药")
                    await conn.commit()
                assert result["action"] == "施药"
                assert result["treated"] == 2
                assert result["tickets_spent"] == 2 * plot_pests.DRUG_TICKETS
                assert await _tickets(db, sid) == 100 - 2 * plot_pests.DRUG_TICKETS
                assert len(result["remaining"]) == 2
                text = plot_pests.format_batch(result)
                assert "还剩虫害" in text

                # 和单块路径同价：单块施药一次也是扣 DRUG_TICKETS
                async with db.connect() as conn:
                    import aiosqlite
                    conn.row_factory = aiosqlite.Row
                    plot = dict(await (await conn.execute(
                        "SELECT * FROM parcels WHERE id=?", (v1,)
                    )).fetchone())
                    await plot_pests.handle(conn, s, plot, "施药")
                    await conn.commit()
                assert await _tickets(db, sid) == 100 - 3 * plot_pests.DRUG_TICKETS

    asyncio.run(run())


def test_batch_ui_actions() -> None:
    from server import plot_pests

    one = [{"slot": 1, "pest_key": "aphid", "pest_level": 1}]
    assert plot_pests.batch_ui_actions(one, tickets=100, stock={}) == []
    rows = [
        {"slot": 1, "orchard": 0, "greenhouse": 0, "pest_key": "aphid", "pest_level": 1},
        {"slot": 2, "orchard": 0, "greenhouse": 0, "pest_key": "blight", "pest_level": 1},
        {"slot": 1, "orchard": 0, "greenhouse": 1, "pest_key": "gh_leak", "pest_level": 1},
        {"slot": 3, "orchard": 0, "greenhouse": 0, "pest_key": "sinkhole", "pest_level": 1},
    ]
    acts = {a["action"]: a for a in plot_pests.batch_ui_actions(rows, tickets=15, stock={})}
    assert acts["施药"]["count"] == 3 and acts["施药"]["can"]
    assert "票只够 1 块" in acts["施药"]["hint"]
    assert acts["手工"]["count"] == 3
    assert acts["补网"]["count"] == 1 and not acts["补网"]["can"]
    assert acts["填土"]["count"] == 1 and not acts["填土"]["can"]
    assert "拔除" not in acts and "不管" not in acts
    broke = {a["action"]: a for a in plot_pests.batch_ui_actions(rows, tickets=5, stock={})}
    assert not broke["施药"]["can"]


def test_batch_web_endpoint_and_events(pin_random) -> None:
    async def run():
        import httpx
        from fastapi import FastAPI
        from server import config, db, plot_pests
        from server.v1.router import router

        with tempfile.TemporaryDirectory(prefix="pest-batch-") as tmp:
            folder = Path(tmp)
            with patch.object(db, "DATA_DIR", folder), patch.object(db, "DB_PATH", folder / "relay.db"), \
                    patch.object(config, "DATA_DIR", folder), patch.object(config, "DB_PATH", folder / "relay.db"):
                key, _, s = await _setup(folder, "webpest@example.com", "网页治虫")
                other_key, _, other = await _setup(folder, "webpest2@example.com", "隔壁")
                sid = s["id"]
                v1, v2 = (await _plots(db, sid))["veg"][:2]
                ov = (await _plots(db, other["id"]))["veg"][0]
                await _set_pest(db, v1, "aphid")
                await _set_pest(db, v2, "salt_spot")
                await _set_pest(db, ov, "aphid")
                async with db.connect() as conn:
                    await conn.execute(
                        "UPDATE stewards SET tickets=15, last_bar_shift_at=?, last_active_at=?",
                        (db.now(), db.now()),
                    )
                    await conn.commit()
                pin_random(plot_pests, 0.0)
                app = FastAPI()
                app.include_router(router)
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    auth = {"Authorization": f"Bearer {key}"}
                    ev = (await client.get("/api/v1/farm/events", headers=auth)).json()
                    batch = {a["action"]: a for a in ev["pest_batch"]}
                    assert batch["施药"]["count"] == 2

                    bad = await client.post(
                        "/api/v1/farm/pests/treat-all",
                        headers={**auth, "Idempotency-Key": "bad"},
                        json={"action": "拔除"},
                    )
                    assert bad.status_code == 400

                    res = await client.post(
                        "/api/v1/farm/pests/treat-all",
                        headers={**auth, "Idempotency-Key": "batch-1"},
                        json={"action": "施药"},
                    )
                    assert res.status_code == 200, res.text
                    body = res.json()
                    assert body["batch"]["treated"] == 1
                    assert body["batch"]["tickets_spent"] == plot_pests.DRUG_TICKETS
                    assert body["batch"]["stopped"]
                    assert len(body["batch"]["pending"]) == 1
                    assert "一键施药" in body["event"]["narrative"]
                    assert await _tickets(db, sid) == 15 - plot_pests.DRUG_TICKETS

                    # 同一个幂等键重放不会再扣
                    again = await client.post(
                        "/api/v1/farm/pests/treat-all",
                        headers={**auth, "Idempotency-Key": "batch-1"},
                        json={"action": "施药"},
                    )
                    assert again.status_code == 200
                    assert await _tickets(db, sid) == 15 - plot_pests.DRUG_TICKETS

                    # 只动自己的地
                    assert (await _pest_keys(db, other["id"]))[ov] == "aphid"
                    assert other_key

    asyncio.run(run())


def test_farm_events_js_has_batch_button() -> None:
    root = Path(__file__).resolve().parents[1]
    js = (root / "server/static/island/ui/farm-events.js").read_text(encoding="utf-8")
    api = (root / "server/static/island/api.js").read_text(encoding="utf-8")
    assert "data-pest-batch" in js and "treatAllFarmPests" in js
    assert "/api/v1/farm/pests/treat-all" in api
