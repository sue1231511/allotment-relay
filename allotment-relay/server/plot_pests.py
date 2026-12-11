"""地块病虫害 — 第二批：选手处置，不是纯扣票。"""
from __future__ import annotations

import random
from typing import Any

from . import db
from .catalog import CROPS

PEST_META = {
    "aphid": {"name": "蚜虫", "emoji": "🐛", "yield_penalty": 0.75},
    "root_rot": {"name": "根腐", "emoji": "🫠", "yield_penalty": 0.5},
    "salt_spot": {"name": "盐斑", "emoji": "🧂", "yield_penalty": 0.85},
    "weed": {"name": "杂草", "emoji": "🌾", "yield_penalty": 0.9},
    "blight": {"name": "菌病", "emoji": "🍄", "yield_penalty": 0.6},
    "wind_scorch": {"name": "海风灼叶", "emoji": "🌬️", "yield_penalty": 0.8},
    "rats": {"name": "鼠害", "emoji": "🐀", "yield_penalty": 0.7},
    "gh_leak": {"name": "温室漏风", "emoji": "💨", "yield_penalty": 0.88},
    "sinkhole": {"name": "地陷", "emoji": "🕳️", "yield_penalty": 0.35},
}

SINKHOLE_FILL_TICKETS = 12
SINKHOLE_FILL_COMPOST = 2
FENCE_TICKETS = 8

HAND_CLEAR_CHANCE = 0.55
DRUG_TICKETS = 10
DRUG_CLEAR_CHANCE = 0.82


async def maybe_spawn(conn, plot: dict[str, Any]) -> str | None:
    if not plot.get("crop") or plot.get("pest_key"):
        return None
    if plot.get("greenhouse"):
        base = 0.05
        if random.random() < 0.04:
            key = "gh_leak"
            level = 1
            await conn.execute(
                "UPDATE parcels SET pest_key=?, pest_level=? WHERE id=?",
                (key, level, plot["id"]),
            )
            meta = PEST_META[key]
            return (
                f"{meta['emoji']}{meta['name']}上了{plot.get('slot')}号棚"
                f"（plot_ops 虫害 {plot.get('slot')} 补网|通风|不管）"
            )
    else:
        base = 0.09
    fert = int(plot.get("soil_fertility") or 70)
    if fert < 40:
        base += 0.04
    if (plot.get("crop") or "") == "peach":
        base += 0.05
    from . import world as world_mod
    if world_mod.current_weather() == "gale" and not plot.get("greenhouse"):
        base += 0.03
    sid = int(plot.get("steward_id") or 0)
    if sid:
        from . import barn as barn_mod
        if await barn_mod.has_species(conn, sid, "chicken"):
            base *= 0.72
    if random.random() > base:
        return None
    pool = [k for k in PEST_META if k not in ("gh_leak", "sinkhole")]
    if world_mod.current_weather() == "gale" and not plot.get("greenhouse"):
        pool = pool + ["wind_scorch", "wind_scorch"]
    if not plot.get("greenhouse") and random.random() < 0.12:
        key = "sinkhole"
    else:
        key = random.choice(pool)
    level = random.randint(1, 2)
    await conn.execute(
        "UPDATE parcels SET pest_key=?, pest_level=? WHERE id=?",
        (key, level, plot["id"]),
    )
    meta = PEST_META[key]
    acts = "填土|围起来|不管" if key == "sinkhole" else "手工|施药|拔除"
    where = "号棚" if plot.get("greenhouse") else "号地"
    return (
        f"{meta['emoji']}{meta['name']}上了{plot.get('slot')}{where}"
        f"（plot_ops 虫害 {plot.get('slot')} {acts}）"
    )


def pest_suffix(plot: dict[str, Any]) -> str:
    key = plot.get("pest_key")
    if not key:
        return ""
    meta = PEST_META.get(key, {"name": key, "emoji": "⚠"})
    lv = int(plot.get("pest_level") or 1)
    return f"·{meta['emoji']}{meta['name']}Lv{lv}"


async def list_pests(conn, steward_id: int) -> list[dict[str, Any]]:
    cur = await conn.execute(
        """
        SELECT id, slot, orchard, greenhouse, crop, pest_key, pest_level
        FROM parcels
        WHERE steward_id=? AND pest_key IS NOT NULL AND pest_key != ''
        ORDER BY greenhouse, orchard, slot
        """,
        (steward_id,),
    )
    return [dict(r) for r in await cur.fetchall()]


async def handle(
    conn,
    steward: dict[str, Any],
    plot: dict[str, Any],
    action: str,
) -> str:
    from . import land as land_mod

    key = plot.get("pest_key")
    if not key:
        raise ValueError(f"{land_mod.slot_label(plot)} 没有虫害")
    meta = PEST_META.get(key, {"name": key})
    label = land_mod.slot_label(plot)
    act = action.lower()
    sid = steward["id"]

    if act in ("status", "查看", ""):
        return f"{label} {meta.get('name', key)} Lv{plot.get('pest_level')}"

    if key == "sinkhole":
        return await _handle_sinkhole(conn, steward, plot, act, label)

    if act in ("手工", "hand", "捉", "捉虫"):
        if random.random() < HAND_CLEAR_CHANCE:
            await _clear_pest(conn, plot["id"])
            return f"{label} 手工除虫，{meta['name']}退了"
        await conn.execute(
            "UPDATE parcels SET pest_level=MIN(3, COALESCE(pest_level,1)+1) WHERE id=?",
            (plot["id"],),
        )
        return f"{label} 没捉干净，{meta['name']}更恼了（可施药或拔除）"

    if act in ("施药", "药", "drug", "spray"):
        cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (sid,))
        have = int((await cur.fetchone())[0])
        if have < DRUG_TICKETS:
            raise ValueError(f"施药要 {DRUG_TICKETS} 票，你只有 {have}")
        await conn.execute(
            "UPDATE stewards SET tickets=tickets-? WHERE id=?",
            (DRUG_TICKETS, sid),
        )
        if random.random() < DRUG_CLEAR_CHANCE:
            await _clear_pest(conn, plot["id"])
            return f"{label} 施药 {meta['name']}清了（-{DRUG_TICKETS} 票）"
        return f"{label} 药力不够，{meta['name']}还在（-{DRUG_TICKETS} 票，可再施或拔除）"

    if key == "gh_leak":
        if act in ("补网", "补", "patch", "net"):
            if not await db.take_item(conn, sid, "drift_twine", 1):
                raise ValueError("补棚网要漂绳×1（赶海/工坊可得）")
            await _clear_pest(conn, plot["id"])
            return f"{label} 补了漏缝，{meta['name']}过了"
        if act in ("通风", "vent", "开"):
            lv = max(0, int(plot.get("pest_level") or 1) - 1)
            if lv <= 0:
                await _clear_pest(conn, plot["id"])
                return f"{label} 通风一夜，{meta['name']}散了（这茬长得略慢）"
            await conn.execute(
                "UPDATE parcels SET pest_level=? WHERE id=?",
                (lv, plot["id"]),
            )
            return f"{label} 开了侧窗，{meta['name']}轻了些"
        if act in ("不管", "wait", "ignore", "观望"):
            if random.random() < 0.35:
                await _clear_pest(conn, plot["id"])
                return f"{label} 风自己停了，{meta['name']}好了"
            await conn.execute(
                "UPDATE parcels SET pest_level=MIN(3, COALESCE(pest_level,1)+1) WHERE id=?",
                (plot["id"],),
            )
            return f"{label} 漏风还在，{meta['name']}更恼（可补网或通风）"

    if act in ("不管", "wait", "ignore", "观望"):
        if random.random() < 0.28:
            await _clear_pest(conn, plot["id"])
            return f"{label} {meta['name']}自己退了"
        await conn.execute(
            "UPDATE parcels SET pest_level=MIN(3, COALESCE(pest_level,1)+1) WHERE id=?",
            (plot["id"],),
        )
        return f"{label} 没管它，{meta['name']}蔓延了（可手工/施药/拔除）"

    if act in ("拔除", "拔", "rip", "burn", "烧"):
        crop = plot.get("crop")
        name = CROPS.get(crop or "", {}).get("name", crop or "作物")
        await conn.execute(
            """
            UPDATE parcels SET crop=NULL, planted_at=NULL, tended=0,
            grow_target=0, grow_pace='', fertilized=0, watered=0,
            harvest_left=0, pest_key=NULL, pest_level=0,
            seed_generation=0
            WHERE id=?
            """,
            (plot["id"],),
        )
        if crop:
            from . import soil as soil_mod
            await soil_mod.on_harvest_clear(conn, plot, crop)
            await conn.execute(
                "UPDATE parcels SET soil_fertility=MAX(15, COALESCE(soil_fertility,70)-5) WHERE id=?",
                (plot["id"],),
            )
        luck = ""
        from . import event_opportunity as opp_mod
        note = await opp_mod.maybe_blight_pull_luck(conn, sid, key)
        if note:
            luck = f" · {note}"
        return f"{label} 拔除病株，{name}没了，{meta['name']}也断了{luck}"

    raise ValueError(
        "虫害处置：手工 · 施药 · 拔除 · 不管"
        "（温室漏风：补网|通风|不管。地陷：填土|围起来|不管。例 plot_ops 虫害 1 施药）"
    )


# 一键治虫：只收「治」的动作，复用 handle() 逐块处置，消耗与单条完全一致。
# 拔除（作物没了）和不管（不是治）不进一键，仍走单条。
BATCH_ACTIONS: dict[str, tuple[str, ...]] = {
    "施药": ("施药", "药", "drug", "spray"),
    "手工": ("手工", "hand", "捉", "捉虫"),
    "补网": ("补网", "补", "patch", "net"),
    "通风": ("通风", "vent"),
    "填土": ("填土", "fill", "填", "填坑"),
    "围起来": ("围起来", "围", "fence", "拦"),
}
BATCH_USAGE = (
    "一键治虫：虫害 全部 施药|手工（普通虫害和温室漏风）"
    " · 虫害 全部 补网|通风（温室漏风）· 虫害 全部 填土|围起来（地陷）。"
    "按块逐个处置，每块照单条扣票/扣料；不够了处理到哪算哪。拔除、不管只能单块：虫害 1 拔除"
)


def normalize_batch_action(raw: str) -> str | None:
    text = (raw or "").strip().lower()
    for canon, aliases in BATCH_ACTIONS.items():
        if text in aliases:
            return canon
    return None


def batch_applies(pest_key: str, action: str) -> bool:
    """这个一键动作对这种虫害有没有用（和 handle() 的分支一致）。"""
    if pest_key == "sinkhole":
        return action in ("填土", "围起来")
    if pest_key == "gh_leak":
        return action in ("施药", "手工", "补网", "通风")
    return action in ("施药", "手工")


def _in_scope(plot: dict[str, Any], scope: str | None) -> bool:
    if scope == "orchard":
        return bool(int(plot.get("orchard") or 0))
    if scope == "greenhouse":
        return bool(int(plot.get("greenhouse") or 0))
    return True


async def handle_all(
    conn,
    steward: dict[str, Any],
    action: str,
    *,
    scope: str | None = None,
) -> dict[str, Any]:
    """一键治虫：对该玩家所有适用的虫害地块逐块调用 handle()。

    scope: None=份地+果园+温室全部；"orchard"=只果园；"greenhouse"=只温室。
    每块单独扣票/扣料（就是单条 handle 的那一套），资源不够时 handle 抛错，
    这里就停下，已处理的照算，返回没处理的地块。
    """
    act = normalize_batch_action(action)
    if not act:
        raise ValueError(BATCH_USAGE)
    import aiosqlite

    conn.row_factory = aiosqlite.Row
    sid = steward["id"]
    rows = [r for r in await list_pests(conn, sid) if _in_scope(r, scope)]
    targets = [r for r in rows if batch_applies(r.get("pest_key") or "", act)]
    skipped = [r for r in rows if not batch_applies(r.get("pest_key") or "", act)]
    cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (sid,))
    tickets_before = int((await cur.fetchone())[0] or 0)
    done: list[str] = []
    stopped = ""
    pending: list[dict[str, Any]] = []
    for idx, brief in enumerate(targets):
        cur = await conn.execute("SELECT * FROM parcels WHERE id=?", (brief["id"],))
        row = await cur.fetchone()
        if row is None:
            continue
        plot = dict(row)
        if not plot.get("pest_key"):
            continue
        try:
            done.append(await handle(conn, steward, plot, act))
        except ValueError as exc:
            stopped = str(exc)
            pending = targets[idx:]
            break
    cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (sid,))
    tickets_after = int((await cur.fetchone())[0] or 0)
    left = [r for r in await list_pests(conn, sid) if _in_scope(r, scope)]
    return {
        "action": act,
        "results": done,
        "treated": len(done),
        "stopped": stopped,
        "pending": [slot_ref(r) for r in pending],
        "skipped": [f"{slot_ref(r)}{pest_suffix(r)}" for r in skipped],
        "remaining": [f"{slot_ref(r)}{pest_suffix(r)}" for r in left],
        "tickets_spent": max(0, tickets_before - tickets_after),
        "tickets_left": tickets_after,
        "had_pests": bool(rows),
    }


def format_batch(result: dict[str, Any]) -> str:
    act = result["action"]
    if not result.get("had_pests"):
        return "没有虫害，不用治。"
    if not result["results"] and not result["stopped"]:
        lines = [f"没有能「{act}」的虫害。"]
        if result["skipped"]:
            lines.append("现有：" + "、".join(result["skipped"]))
        lines.append(BATCH_USAGE)
        return "\n".join(lines)
    spent = int(result.get("tickets_spent") or 0)
    head = f"一键{act}：处置了 {result['treated']} 块"
    if spent:
        head += f"（共 -{spent} 票，剩 {result['tickets_left']} 票）"
    lines = [head]
    lines.extend(f"  {msg}" for msg in result["results"])
    if result["stopped"]:
        lines.append(f"⚠ 停在这里：{result['stopped']}")
        if result["pending"]:
            lines.append(
                f"还有 {len(result['pending'])} 块没处理：" + "、".join(result["pending"])
                + "（补够再 虫害 全部 " + act + "）"
            )
    if result["skipped"]:
        lines.append(
            f"跳过 {len(result['skipped'])} 块（这招不对路）：" + "、".join(result["skipped"])
        )
    if result["remaining"]:
        lines.append("还剩虫害：" + "、".join(result["remaining"]))
    else:
        lines.append("虫害清完了。")
    return "\n".join(lines)


async def _handle_sinkhole(conn, steward: dict[str, Any], plot: dict[str, Any], act: str, label: str) -> str:
    sid = steward["id"]
    fenced = int(plot.get("pest_level") or 1) >= 3
    if act in ("填土", "fill", "填", "填坑"):
        cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (sid,))
        have = int((await cur.fetchone())[0])
        if have < SINKHOLE_FILL_TICKETS:
            raise ValueError(f"填土要 {SINKHOLE_FILL_TICKETS} 票，你只有 {have}")
        if not await db.take_item(conn, sid, "compost", SINKHOLE_FILL_COMPOST):
            raise ValueError(f"填土要堆肥×{SINKHOLE_FILL_COMPOST}（plot_ops compost 或 hut 堆肥桶）")
        await conn.execute(
            "UPDATE stewards SET tickets=tickets-? WHERE id=?",
            (SINKHOLE_FILL_TICKETS, sid),
        )
        await _clear_pest(conn, plot["id"])
        return (
            f"{label} 填平了地陷（堆肥×{SINKHOLE_FILL_COMPOST}，-{SINKHOLE_FILL_TICKETS} 票）。"
            "作物还在，能继续长。"
        )
    if act in ("围起来", "围", "fence", "拦"):
        if fenced:
            return f"{label} 已经围住了，不会再塌邻地。要平坑：虫害 {plot.get('slot')} 填土"
        cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (sid,))
        have = int((await cur.fetchone())[0])
        if have < FENCE_TICKETS:
            raise ValueError(f"围起来要 {FENCE_TICKETS} 票，你只有 {have}")
        await conn.execute(
            "UPDATE stewards SET tickets=tickets-? WHERE id=?",
            (FENCE_TICKETS, sid),
        )
        await conn.execute(
            "UPDATE parcels SET pest_level=3 WHERE id=?",
            (plot["id"],),
        )
        return (
            f"{label} 用木桩围住了坑（-{FENCE_TICKETS} 票），不会塌到邻地。"
            f"坑还在，收成薄。填平：虫害 {plot.get('slot')} 填土"
        )
    if act in ("不管", "wait", "ignore", "观望"):
        if fenced:
            return f"{label} 坑还在，但已经围住，没有往外塌"
        spread = await _spread_sinkhole(conn, steward["id"], plot["id"])
        if spread:
            return f"{label} 没管它，地陷蔓延到{spread}"
        await conn.execute(
            "UPDATE parcels SET pest_level=MIN(3, COALESCE(pest_level,1)+1) WHERE id=?",
            (plot["id"],),
        )
        return f"{label} 坑更大了（可填土或围起来）"
    raise ValueError(
        f"地陷处置：填土（堆肥×{SINKHOLE_FILL_COMPOST}+{SINKHOLE_FILL_TICKETS}票）· 围起来 · 不管"
        f"（例 plot_ops 虫害 {plot.get('slot')} 填土）"
    )


async def _spread_sinkhole(conn, steward_id: int, plot_id: int) -> str | None:
    from . import land as land_mod

    cur = await conn.execute(
        """
        SELECT id, slot, orchard, greenhouse, crop
        FROM parcels
        WHERE steward_id=? AND id!=? AND greenhouse=0
          AND (pest_key IS NULL OR pest_key='')
        ORDER BY slot
        """,
        (steward_id, plot_id),
    )
    rows = [dict(r) for r in await cur.fetchall()]
    if not rows:
        return None
    target = random.choice(rows)
    await conn.execute(
        "UPDATE parcels SET pest_key='sinkhole', pest_level=1 WHERE id=?",
        (target["id"],),
    )
    return land_mod.slot_label(target)


async def _clear_pest(conn, plot_id: int) -> None:
    await conn.execute(
        "UPDATE parcels SET pest_key=NULL, pest_level=0 WHERE id=?",
        (plot_id,),
    )


def slot_ref(plot: dict[str, Any]) -> str:
    from . import land as land_mod

    return land_mod.slot_label(plot)


def ui_actions(
    plot: dict[str, Any],
    *,
    tickets: int,
    stock: dict[str, int],
) -> list[dict[str, Any]]:
    """Human /island 虫害按钮；与 handle() 子命令一致。"""
    key = plot.get("pest_key") or ""
    if key == "sinkhole":
        have_compost = int(stock.get("compost") or 0)
        return [
            {
                "action": "填土",
                "label": f"填土（堆肥×{SINKHOLE_FILL_COMPOST}+{SINKHOLE_FILL_TICKETS}票）",
                "hint": "堆肥×2",
                "can": have_compost >= SINKHOLE_FILL_COMPOST and tickets >= SINKHOLE_FILL_TICKETS,
                "disabled_reason": "缺堆肥或票不够",
            },
            {
                "action": "围起来",
                "label": f"围起来（{FENCE_TICKETS} 票）",
                "hint": "不再蔓延",
                "can": tickets >= FENCE_TICKETS,
                "disabled_reason": f"票不够（要 {FENCE_TICKETS}）",
            },
            {"action": "不管", "label": "先不管", "hint": "可能塌邻地", "can": True, "disabled_reason": ""},
        ]
    if key == "gh_leak":
        have_twine = int(stock.get("drift_twine") or 0)
        return [
            {
                "action": "补网",
                "label": "补网",
                "hint": "漂绳×1",
                "can": have_twine >= 1,
                "disabled_reason": "背包缺漂绳×1",
            },
            {"action": "通风", "label": "开侧窗通风", "hint": "", "can": True, "disabled_reason": ""},
            {"action": "不管", "label": "先观望", "hint": "", "can": True, "disabled_reason": ""},
        ]
    return [
        {"action": "手工", "label": "手工除虫", "hint": "", "can": True, "disabled_reason": ""},
        {
            "action": "施药",
            "label": f"施药（{DRUG_TICKETS} 票）",
            "hint": "",
            "can": tickets >= DRUG_TICKETS,
            "disabled_reason": f"票不够（要 {DRUG_TICKETS}）",
        },
        {
            "action": "拔除",
            "label": "拔除病株",
            "hint": "清虫但作物没了",
            "can": True,
            "disabled_reason": "",
        },
        {"action": "不管", "label": "先不管", "hint": "", "can": True, "disabled_reason": ""},
    ]


def batch_ui_actions(
    rows: list[dict[str, Any]],
    *,
    tickets: int,
    stock: dict[str, int],
) -> list[dict[str, Any]]:
    """Human /island 一键治虫按钮；和 handle_all() 一致，只列有地块可处置的动作。"""
    plots = [dict(r) for r in rows]
    if len(plots) < 2:
        return []

    def count(action: str) -> int:
        return sum(1 for p in plots if batch_applies(p.get("pest_key") or "", action))

    out: list[dict[str, Any]] = []
    n = count("施药")
    if n:
        afford = min(n, tickets // DRUG_TICKETS)
        hint = f"{n} 块 · 每块 {DRUG_TICKETS} 票，共 {n * DRUG_TICKETS} 票"
        if afford < n:
            hint += f"；票只够 {afford} 块，处理到哪算哪"
        out.append({
            "action": "施药", "label": f"一键施药（{n} 块）", "count": n, "hint": hint,
            "can": afford > 0, "disabled_reason": f"票不够（每块 {DRUG_TICKETS}）",
        })
    n = count("手工")
    if n:
        out.append({
            "action": "手工", "label": f"一键手工除虫（{n} 块）", "count": n,
            "hint": "不花票；没捉干净的会更恼", "can": True, "disabled_reason": "",
        })
    n = count("补网")
    if n:
        twine = int(stock.get("drift_twine") or 0)
        hint = f"{n} 座棚 · 每座漂绳×1"
        if twine < n:
            hint += f"；漂绳只够 {twine} 座，处理到哪算哪"
        out.append({
            "action": "补网", "label": f"一键补网（{n} 座）", "count": n, "hint": hint,
            "can": twine > 0, "disabled_reason": "背包缺漂绳",
        })
    n = count("填土")
    if n:
        compost = int(stock.get("compost") or 0)
        afford = min(n, tickets // SINKHOLE_FILL_TICKETS, compost // SINKHOLE_FILL_COMPOST)
        hint = f"{n} 处地陷 · 每处堆肥×{SINKHOLE_FILL_COMPOST}+{SINKHOLE_FILL_TICKETS} 票"
        if afford < n:
            hint += f"；只够 {afford} 处，处理到哪算哪"
        out.append({
            "action": "填土", "label": f"一键填土（{n} 处）", "count": n, "hint": hint,
            "can": afford > 0, "disabled_reason": "缺堆肥或票不够",
        })
    return out


def pest_row_for_api(
    plot: dict[str, Any],
    *,
    tickets: int,
    stock: dict[str, int],
) -> dict[str, Any]:
    key = plot.get("pest_key") or ""
    meta = PEST_META.get(key, {"name": key, "emoji": "⚠"})
    return {
        "slot": slot_ref(plot),
        "label": slot_ref(plot),
        "crop": plot.get("crop") or "",
        "pest_key": key,
        "pest_name": meta.get("name", key),
        "emoji": meta.get("emoji", "⚠"),
        "level": int(plot.get("pest_level") or 1),
        "actions": ui_actions(plot, tickets=tickets, stock=stock),
    }


def yield_mult(plot: dict[str, Any]) -> float:
    key = plot.get("pest_key")
    if not key:
        return 1.0
    meta = PEST_META.get(key, {})
    base = float(meta.get("yield_penalty") or 0.85)
    lv = int(plot.get("pest_level") or 1)
    return max(0.35, base - 0.05 * (lv - 1))

