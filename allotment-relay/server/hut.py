"""岸畔小屋 — 硬装 / 软装 / 升级。装件加成在 catalog hint 里写了，这里真正生效。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import aiosqlite

from . import config, db, flavor
from .inputs import parse_positive_int
from .florist_catalog import FLORIST_DECOR
from .catalog import (
    CROPS,
    HUT_HARD,
    HUT_LEVELS,
    HUT_MAX_LEVEL,
    HUT_MAX_NAME,
    HUT_SOFT,
    ITEM_NAMES,
    LILI_DECOR,
    LILI_JUNK_DECOR,
    LIVESTOCK,
    MANURE,
    dish_item,
    is_bed_key,
    item_label,
    item_stack_cap,
    resolve_item_key,
    unknown_item_message,
)


def _slots(level: int) -> tuple[list[str], list[str]]:
    meta = HUT_LEVELS.get(level, HUT_LEVELS[1])
    hard = [f"hard_{i}" for i in range(1, meta["hard"] + 1)]
    soft = [f"soft_{i}" for i in range(1, meta["soft"] + 1)]
    return hard, soft


def first_empty_slot(level: int, fittings: dict[str, str], kind: str) -> str | None:
    hard, soft = _slots(max(1, int(level or 1)))
    pool = hard if kind == "hard" else soft
    for slot in pool:
        if slot not in fittings:
            return slot
    return None


FIT_ALIASES = {
    "冰柜": "fridge",
    "冰箱": "fridge",
    "icebox": "fridge",
    "freezer": "fridge",
    "潮柜": "cabinet",
    "柜子": "cabinet",
    "柜": "cabinet",
    "locker": "cabinet",
    "chest": "cabinet",
    "堆肥桶": "compost_bin",
    "肥桶": "compost_bin",
    "堆肥箱": "compost_bin",
    "composter": "compost_bin",
}

STORAGE_ALIASES = {
    "cabinet", "柜子", "chest", "locker", "柜", "潮柜",
    "冰柜", "冰箱", "icebox", "fridge", "freezer",
}

STORAGE_USAGE = (
    "用法：hut_ops 冰柜 存 甘蓝 3｜冰柜 取 甘蓝 2"
    "（柜子/潮柜/冰箱同义）。生鲜进潮柜，熟菜进冰箱。"
    "买潮柜：hut_ops buy cabinet → install soft_N cabinet；"
    "买冰箱：hut_ops buy fridge → install soft_N fridge（也可 buy 冰柜）。"
    f"潮柜基础 {config.CABINET_SLOTS} 格，满了 hut_ops 潮柜 扩（{config.CABINET_SLOT_COST}票/格，顶 {config.CABINET_SLOTS_MAX}）。"
    "粪便不能进潮柜，走 hut_ops 堆肥桶。"
    "看一天内要坏的：hut_ops 冰柜 快过期。"
    f"潮柜/冰箱各装一台就够，再买不叠格子（冰箱固定 {config.FRIDGE_SLOTS} 格）。"
)

COMPOST_BIN_ALIASES = {
    "堆肥桶", "肥桶", "堆肥箱", "compost_bin", "composter", "compostbin",
}

COMPOST_BIN_USAGE = (
    "用法：hut_ops 堆肥桶 存 羊粪 3｜堆肥桶 转化 羊粪 3｜堆肥桶 取 堆肥 2"
    "（肥桶/compost_bin 同义；转化/沤 也是存）。"
    "买：hut_ops buy compost_bin → install soft_1 compost_bin（空槽也能装）。"
    "装完 hut_ops status 槽位上要能看见堆肥桶。"
    "桶不是柜子：粪便丢进去沤层，不能当货存着。满 7 层结 1 份堆肥（羊粪+2 / 猪粪+3 / 牛粪+4），只能取堆肥。"
    f"桶里结好的堆肥最多囤 {config.COMPOST_BIN_READY_MAX}，先取再丢。"
)


def _resolve_fitting_key(token: str) -> str:
    for key, meta in FLORIST_DECOR.items():
        if token in (key, f"deco_{key}", meta["name"]):
            return key
    raw = (token or "").strip()
    low = raw.lower()
    if raw in FIT_ALIASES:
        return FIT_ALIASES[raw]
    if low in FIT_ALIASES:
        return FIT_ALIASES[low]
    if raw in HUT_HARD or raw in HUT_SOFT:
        return raw
    if low in HUT_HARD or low in HUT_SOFT:
        return low
    for k, v in {**HUT_HARD, **HUT_SOFT}.items():
        if v["name"] == raw:
            return k
    return low


def _catalog_item(key: str) -> tuple[str, dict[str, Any]]:
    key = _resolve_fitting_key(key)
    if key in HUT_HARD:
        return "hard", HUT_HARD[key]
    if key in HUT_SOFT:
        return "soft", HUT_SOFT[key]
    raise ValueError(f"未知装件: {key}（catalog 看 hard/soft 列表）")


async def _fittings(conn: aiosqlite.Connection, steward_id: int) -> dict[str, str]:
    conn.row_factory = aiosqlite.Row
    rows = await (await conn.execute(
        "SELECT slot, item_key FROM hut_fittings WHERE steward_id=?",
        (steward_id,),
    )).fetchall()
    return {r["slot"]: r["item_key"] for r in rows}


def _fit_name(item_key: str) -> str:
    if item_key.startswith("deco_"):
        return ITEM_NAMES.get(item_key, item_key)
    return ITEM_NAMES.get(f"fit_{item_key}", item_key)


def normalize_fitting_keys(raw: set[str] | list[str]) -> set[str]:
    """fridge / plank_floor / deco_coral_lamp / coral_lamp 都能对上。"""
    out: set[str] = set()
    for v in raw:
        if not v:
            continue
        out.add(v)
        if v.startswith("deco_"):
            out.add(v[5:])
        elif v.startswith("fit_"):
            out.add(v[4:])
    return out


@dataclass
class HutBonus:
    keys: set[str] = field(default_factory=set)
    event_mult: float = 1.0
    good_share: float = 1.0
    gale_grow: float = 1.0
    gale_event: float = 1.0
    brew_mist: int = 0
    night_mist_save: int = 0
    guild_standing: int = 0
    voyage_fail: float = 1.0
    commons_chance: float = 1.0
    beach_extra: float = 0.0
    quarry_energy_save: int = 0
    bar_tip: int = 0
    wildlife_bad: float = 1.0
    dove_steal: float = 1.0
    salvage_empty: float = 1.0
    gear_wear_mult: float = 1.0
    sleep_penalty: int = 0

    def has(self, *names: str) -> bool:
        return any(n in self.keys for n in names)

    def summary(self) -> str | None:
        bits = []
        if self.event_mult < 1:
            bits.append("意外↓")
        if self.good_share > 1:
            bits.append("坏事件略少")
        if self.gale_grow < 1:
            bits.append("阵风份地稳些")
        if self.brew_mist:
            bits.append("brew 雾智+")
        if self.night_mist_save:
            bits.append("暮夜雾智少掉")
        if self.guild_standing:
            bits.append("档口更顺眼")
        if self.voyage_fail < 1:
            bits.append("出海略顺")
        if self.commons_chance > 1:
            bits.append("公共物资玄学↑")
        if self.beach_extra:
            bits.append("赶海铃响")
        if self.quarry_energy_save:
            bits.append("崖矿省力")
        if self.has("boat_rib"):
            bits.append("铁肋护船")
        if self.bar_tip:
            bits.append("酒吧小费+")
        if self.salvage_empty < 1:
            bits.append("打捞少空")
        if self.has("iron_edge"):
            bits.append("铁锄刃松土")
        if self.has("tide_crest"):
            bits.append("潮冠压舱")
        if self.has("fridge"):
            bits.append("冰箱")
        if self.has("cabinet"):
            bits.append("潮柜")
        if self.has("compost_bin"):
            bits.append("堆肥桶")
        if not bits:
            return None
        return "装件生效：" + " · ".join(bits)


def bonuses_for(keys: set[str] | list[str]) -> HutBonus:
    b = HutBonus(keys=normalize_fitting_keys(keys))
    if b.has("plank_floor"):
        b.event_mult *= 0.90
    if b.has("storm_shutter", "net_dreamcatcher"):
        b.good_share *= 1.18
        b.wildlife_bad *= 0.82
        b.gale_event *= 0.85
        b.dove_steal *= 0.7
    if b.has("rain_gutter"):
        b.gale_grow *= 0.86
        b.gale_event *= 0.90
    if b.has("glass_window"):
        b.gale_grow *= 0.92
    if b.has("brick_hearth"):
        b.brew_mist += 4
    if b.has("tide_lamp", "coral_lamp"):
        b.night_mist_save += 1
    if b.has("mint_cushion"):
        b.guild_standing += 2
    if b.has("fog_curtain", "pearl_garland"):
        b.guild_standing += 1
    if b.has("sea_chart"):
        b.voyage_fail *= 0.86
    if b.has("glass_float"):
        b.commons_chance *= 1.22
    if b.has("tide_clock"):
        b.beach_extra += 0.14
    if b.has("miner_lamp"):
        b.quarry_energy_save += 1
    if b.has("lamp_wick"):
        b.quarry_energy_save += 1
    if b.has("copper_chime"):
        b.bar_tip += 1
    if b.has("boat_rib"):
        b.voyage_fail *= 0.90
    if b.has("salt_stool"):
        b.guild_standing += 1
    if b.has("tide_weight"):
        b.commons_chance *= 1.22
        b.beach_extra += 0.10
    if b.has("marrow_sieve"):
        b.salvage_empty *= 0.70
    if b.has("anvil_plaque"):
        b.brew_mist += 2
    if b.has("tide_crest"):
        b.event_mult *= 0.92
        b.guild_standing += 2
    if b.has("marrow_jar"):
        b.night_mist_save += 1
    if b.has("star_crown", "herring_mobile"):
        b.bar_tip += 2
    if b.has("shell_windchime", "kelp_tassel"):
        b.bar_tip += 1
    from .catalog import LILI_FENG_SHUI_SETS
    if b.has(*LILI_FENG_SHUI_SETS["moon_tide"]["needs"]):
        b.night_mist_save += 1
    if b.has(*LILI_FENG_SHUI_SETS["sea_dream"]["needs"]):
        b.good_share *= 1.08
        b.wildlife_bad *= 0.95
    from . import hut_combos as hut_combos_mod
    hut_combos_mod.apply_combos(b)
    return b


async def installed_keys(conn: aiosqlite.Connection, steward_id: int) -> set[str]:
    fittings = await _fittings(conn, steward_id)
    return normalize_fitting_keys(fittings.values())


async def get_bonuses(conn: aiosqlite.Connection, steward_id: int) -> HutBonus:
    return bonuses_for(await installed_keys(conn, steward_id))


def _fitting_bare(key: str) -> str:
    if key.startswith("deco_junk_"):
        return key
    if key.startswith("deco_"):
        return key[5:]
    if key.startswith("fit_"):
        return key[4:]
    return key


async def _has_named_fitting(
    conn: aiosqlite.Connection,
    steward_id: int,
    name: str,
    *,
    except_slot: str | None = None,
) -> bool:
    fittings = await _fittings(conn, steward_id)
    return any(
        _fitting_bare(key) == name and slot != except_slot
        for slot, key in fittings.items()
    )


async def _return_displaced_fitting(
    conn: aiosqlite.Connection, steward_id: int, item_key: str,
) -> None:
    if item_key.startswith("deco_"):
        await db.add_item(conn, steward_id, item_key, 1, over_cap=True)
        return
    await db.add_item(conn, steward_id, f"fit_{_fitting_bare(item_key)}", 1, over_cap=True)


async def _upsert_fitting(
    conn: aiosqlite.Connection, steward_id: int, slot: str, item_key: str,
) -> None:
    await conn.execute(
        """
        INSERT INTO hut_fittings (steward_id, slot, item_key, installed_at)
        VALUES (?,?,?,?)
        ON CONFLICT(steward_id, slot) DO UPDATE SET item_key=excluded.item_key,
        installed_at=excluded.installed_at
        """,
        (steward_id, slot, item_key, db.now()),
    )


def cabinet_capacity(extra: int | None) -> int:
    extra_n = max(0, int(extra or 0))
    return min(config.CABINET_SLOTS_MAX, config.CABINET_SLOTS + extra_n)


async def _cabinet_extra(conn: aiosqlite.Connection, steward_id: int) -> int:
    cur = await conn.execute(
        "SELECT cabinet_extra FROM stewards WHERE id=?", (steward_id,)
    )
    row = await cur.fetchone()
    return int((row[0] if row else 0) or 0)


async def has_cabinet(conn: aiosqlite.Connection, steward_id: int) -> bool:
    return await _has_named_fitting(conn, steward_id, "cabinet")


async def has_fridge(conn: aiosqlite.Connection, steward_id: int) -> bool:
    return await _has_named_fitting(conn, steward_id, "fridge")


async def _cabinet_rows(conn: aiosqlite.Connection, steward_id: int) -> list[tuple[str, int]]:
    prev = conn.row_factory
    conn.row_factory = aiosqlite.Row
    try:
        rows = await (await conn.execute(
            "SELECT item, quantity FROM hut_cabinet WHERE steward_id=? AND quantity>0 ORDER BY item",
            (steward_id,),
        )).fetchall()
        return [(r["item"], r["quantity"]) for r in rows]
    finally:
        conn.row_factory = prev


async def dump_cabinet(conn: aiosqlite.Connection, steward_id: int) -> int:
    rows = await _cabinet_rows(conn, steward_id)
    from . import item_traits as traits_mod

    moved = 0
    for item, qty in rows:
        await db.add_item(conn, steward_id, item, qty, over_cap=True)
        await traits_mod.take_out_of(conn, steward_id, item, qty, "cabinet")
        moved += qty
    await conn.execute("DELETE FROM hut_cabinet WHERE steward_id=?", (steward_id,))
    return moved


async def _maybe_dump_cabinet(
    conn: aiosqlite.Connection,
    steward_id: int,
    old_key: str | None,
    *,
    except_slot: str | None = None,
) -> int:
    if _fitting_bare(old_key or "") != "cabinet":
        return 0
    if await _has_named_fitting(conn, steward_id, "cabinet", except_slot=except_slot):
        return 0
    return await dump_cabinet(conn, steward_id)


def _wear_text(seconds: int | None) -> str:
    if seconds is None:
        return "装上日不明"
    sec = max(0, int(seconds))
    if sec < 3600:
        mins = max(1, sec // 60)
        return f"装了 {mins} 分钟"
    if sec < 86400:
        return f"装了 {sec // 3600} 小时"
    days = sec / 86400
    if days < 10:
        return f"装了 {days:.1f} 天".replace(".0", "")
    return f"装了 {int(days)} 天"


def furniture_sell_quote(cost: int, installed_at: int | None, now: int | None = None) -> dict[str, Any]:
    """买价按折旧回收。刚装约 62%，随天数掉到 25%。"""
    now = db.now() if now is None else now
    cost = max(0, int(cost))
    installed = int(installed_at or 0)
    if installed <= 0:
        rate = (config.EATERY_SELL_RATE_START + config.EATERY_SELL_RATE_FLOOR) / 2
        age_s = None
        note = "没记下装上日，按中档折旧"
    else:
        age_s = max(0, now - installed)
        days = age_s / 86400
        rate = max(
            config.EATERY_SELL_RATE_FLOOR,
            config.EATERY_SELL_RATE_START - days * config.EATERY_SELL_DECAY_PER_DAY,
        )
        if days < 0.5:
            note = "刚装上，二手也要折一截"
        elif days < 2:
            note = "用了没几天，边还新"
        elif days < 7:
            note = "旧家具，按折旧收"
        else:
            note = "用旧了，残值见底"
    refund = max(1, int(round(cost * rate))) if cost else 1
    return {
        "cost": cost,
        "rate": rate,
        "refund": refund,
        "age_s": age_s,
        "note": note,
        "pct": int(round(rate * 100)),
    }


def _fitting_value(key: str) -> dict[str, Any]:
    raw = key or ""
    flower_key = raw.removeprefix("deco_")
    if flower_key in FLORIST_DECOR:
        meta = FLORIST_DECOR[flower_key]
        return {"name": meta["name"], "cost": meta["sell"], "junk": False}
    if raw.startswith("deco_junk_"):
        jk = raw.replace("deco_junk_", "", 1)
        meta = LILI_JUNK_DECOR.get(jk, {})
        return {"name": meta.get("name", key), "cost": 8, "junk": True}
    if raw.startswith("deco_") and raw[5:] in LILI_JUNK_DECOR:
        return {"name": key, "cost": 8, "junk": True}
    if raw.startswith("deco_"):
        dk = raw[5:]
        if dk in LILI_DECOR:
            meta = LILI_DECOR[dk]
            return {"name": meta["name"], "cost": meta["sell"], "junk": False}
    bare = _fitting_bare(raw)
    if bare in LILI_DECOR:
        meta = LILI_DECOR[bare]
        return {"name": meta["name"], "cost": meta["sell"], "junk": False}
    if bare in HUT_HARD:
        meta = HUT_HARD[bare]
        return {"name": meta["name"], "cost": _fitting_cost(bare, meta.get("cost")), "junk": False}
    if bare in HUT_SOFT:
        meta = HUT_SOFT[bare]
        return {"name": meta["name"], "cost": _fitting_cost(bare, meta.get("cost")), "junk": False}
    # 未知/历史遗留的装件键（如早期花房发过的 deco_rose）不能炸小屋快照，按杂项折价
    return {
        "name": item_label(raw) if str(raw).startswith(("fit_", "deco_")) else key,
        "cost": 8,
        "junk": True,
    }


def _fitting_cost(bare: str, listed: Any) -> int:
    """工坊出品标价常是 0，按材料回收价估，免得卖掉只值 1 票。"""
    cost = max(0, int(listed or 0))
    if cost > 0:
        return cost
    from .catalog import CRAFT_RECIPES, ITEM_PRICES

    need = (CRAFT_RECIPES.get(bare) or {}).get("need") or {}
    total = 0
    for item, qty in need.items():
        total += int(ITEM_PRICES.get(item, 0) or 0) * int(qty)
    return max(0, total)


def _is_fridge_key(key: str) -> bool:
    return _fitting_bare(key) == "fridge"


def _is_cabinet_key(key: str) -> bool:
    return _fitting_bare(key) == "cabinet"


def _is_compost_bin_key(key: str) -> bool:
    return _fitting_bare(key) == "compost_bin"


async def has_compost_bin(conn: aiosqlite.Connection, steward_id: int) -> bool:
    return await _has_named_fitting(conn, steward_id, "compost_bin")


async def _compost_bin_row(conn: aiosqlite.Connection, steward_id: int) -> tuple[int, int]:
    cur = await conn.execute(
        "SELECT fill, ready FROM hut_compost_bin WHERE steward_id=?",
        (steward_id,),
    )
    row = await cur.fetchone()
    if not row:
        return 0, 0
    return int(row[0] or 0), int(row[1] or 0)


async def _compost_bin_save(
    conn: aiosqlite.Connection, steward_id: int, fill: int, ready: int,
) -> None:
    await conn.execute(
        """
        INSERT INTO hut_compost_bin (steward_id, fill, ready)
        VALUES (?,?,?)
        ON CONFLICT(steward_id) DO UPDATE SET fill=excluded.fill, ready=excluded.ready
        """,
        (steward_id, fill, ready),
    )


async def dump_compost_bin(conn: aiosqlite.Connection, steward_id: int) -> int:
    _fill, ready = await _compost_bin_row(conn, steward_id)
    if ready:
        await db.add_item(conn, steward_id, "compost", ready, over_cap=True)
    await conn.execute("DELETE FROM hut_compost_bin WHERE steward_id=?", (steward_id,))
    return ready


async def _maybe_dump_compost_bin(
    conn: aiosqlite.Connection,
    steward_id: int,
    old_key: str | None,
    *,
    except_slot: str | None = None,
) -> int:
    if _fitting_bare(old_key or "") != "compost_bin":
        return 0
    if await _has_named_fitting(
        conn, steward_id, "compost_bin", except_slot=except_slot,
    ):
        return 0
    return await dump_compost_bin(conn, steward_id)


async def _fitting_rows(conn: aiosqlite.Connection, steward_id: int) -> list[dict[str, Any]]:
    prev = conn.row_factory
    conn.row_factory = aiosqlite.Row
    try:
        rows = await (await conn.execute(
            """
            SELECT slot, item_key, installed_at FROM hut_fittings
            WHERE steward_id=? ORDER BY slot
            """,
            (steward_id,),
        )).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.row_factory = prev


async def _dump_meals(conn: aiosqlite.Connection, steward_id: int) -> int:
    prev = conn.row_factory
    conn.row_factory = aiosqlite.Row
    try:
        rows = await (await conn.execute(
            "SELECT dish_key, stars, quantity FROM meal_storage WHERE steward_id=?",
            (steward_id,),
        )).fetchall()
    finally:
        conn.row_factory = prev
    moved = 0
    for r in rows:
        qty = int(r["quantity"] or 1)
        meal = dish_item(r["dish_key"], r["stars"])
        await db.add_item(conn, steward_id, meal, qty, over_cap=True)
        from . import item_traits as traits_mod
        await traits_mod.take_out_of(conn, steward_id, meal, qty, "fridge")
        moved += qty
    if moved:
        await conn.execute("DELETE FROM meal_storage WHERE steward_id=?", (steward_id,))
    return moved


def _plain_token(token: str) -> str:
    t = (token or "").strip()
    if t and not t[0].isalnum():
        return t[1:]
    return t


def _token_hits_fitting(token: str, key: str, name: str) -> bool:
    t = token.strip().lower()
    if not t:
        return False
    bare = _fitting_bare(key).lower()
    satchel = key if key.startswith(("fit_", "deco_")) else f"fit_{bare}"
    label = item_label(satchel)
    # Only candidate aliases belong in this set. 以前把 _plain_token(t)（用户输入本身）
    # 也塞进 aliases，导致任何输入都会命中第一件家具，出现“soft_3 明明是鲱鱼风铃，
    # 预览却变成别的家具”的串位问题。
    aliases = {
        key.lower(),
        bare,
        f"fit_{bare}",
        satchel.lower(),
        name.lower(),
        _plain_token(name).lower(),
        label.lower(),
        _plain_token(label).lower(),
    }
    plain = _plain_token(t).lower()
    return t in aliases or plain in aliases or t == key.lower()


def _normalize_furniture_slot_token(token: str) -> str:
    """Accept soft_3 / soft 3 / soft-3 (same for hard slots)."""
    t = (token or "").strip().lower().replace("-", "_")
    parts = t.replace("_", " ").split()
    if len(parts) == 2 and parts[0] in {"soft", "hard"} and parts[1].isdigit():
        return f"{parts[0]}_{int(parts[1])}"
    return t


async def furniture_sell_command(s: dict[str, Any], rest: list[str]) -> str:
    confirm_words = {"确认", "ok", "yes", "confirm", "卖"}
    confirm = bool(rest) and rest[-1].lower() in confirm_words
    tokens = rest[:-1] if confirm else rest
    token = " ".join(tokens).strip()

    async with db.connect() as conn:
        rows = await _fitting_rows(conn, s["id"])
        prev = conn.row_factory
        conn.row_factory = aiosqlite.Row
        try:
            stock_rows = await (await conn.execute(
                "SELECT item, quantity FROM satchel WHERE steward_id=? AND quantity>0",
                (s["id"],),
            )).fetchall()
            bag_fits = [
                (r["item"], r["quantity"]) for r in stock_rows
                if r["item"].startswith("fit_") or r["item"].startswith("deco_")
            ]
        finally:
            conn.row_factory = prev

        if not token:
            lines = ["旧家具变卖（hut_ops 卖掉 槽位|装件名 确认）:"]
            if not rows and not bag_fits:
                lines.append("  小屋和行囊都没有装件")
                return "\n".join(lines)
            for r in rows:
                val = _fitting_value(r["item_key"])
                quote = furniture_sell_quote(val["cost"], r.get("installed_at"))
                lines.append(
                    f"  {r['slot']} {_fit_name(r['item_key'])} · "
                    f"{_wear_text(quote['age_s'])} · 回收 {quote['refund']} 票（{quote['pct']}%）"
                )
            for item, qty in bag_fits:
                val = _fitting_value(item)
                quote = furniture_sell_quote(val["cost"], 0)
                extra = f" x{qty}" if qty > 1 else ""
                lines.append(
                    f"  行囊 {item_label(item)}{extra} · 未上墙按中档 {quote['refund']} 票"
                )
            lines.append("确认：hut_ops 卖掉 soft_1 确认")
            return "\n".join(lines)

        target: dict[str, Any] | None = None
        slot_token = _normalize_furniture_slot_token(token)
        for r in rows:
            val = _fitting_value(r["item_key"])
            if slot_token == r["slot"].lower() or _token_hits_fitting(token, r["item_key"], val["name"]):
                target = {"where": "slot", **r, "val": val}
                break
        if target is None:
            for item, qty in bag_fits:
                val = _fitting_value(item)
                if _token_hits_fitting(token, item, val["name"]):
                    target = {"where": "bag", "item": item, "qty": qty, "val": val}
                    break
        if target is None:
            raise ValueError("找不到这件家具。hut_ops 卖掉 看清单（槽位或名字）")

        val = target["val"]
        installed_at = target.get("installed_at") if target["where"] == "slot" else 0
        quote = furniture_sell_quote(val["cost"], installed_at)
        extras: list[str] = []
        if target["where"] == "slot":
            if _is_fridge_key(target["item_key"]) and s.get("eatery_open"):
                raise ValueError("冰箱还在给小馆用。先 kitchen_ops shop 卖掉 或 shop close")
            if _is_fridge_key(target["item_key"]):
                extras.append("冰箱里的熟菜退回行囊")
            if _is_cabinet_key(target["item_key"]):
                extras.append("潮柜里的货退回行囊")
            if _is_compost_bin_key(target["item_key"]):
                extras.append("桶里结好的堆肥退回行囊（未满的层数会散掉）")
        if not confirm:
            lines = [
                f"变卖{_fit_name(target['item_key']) if target['where']=='slot' else item_label(target['item'])}",
                f"买价 {quote['cost']} 票 · {_wear_text(quote['age_s'])} · "
                f"折旧回收 {quote['refund']} 票（{quote['pct']}%）",
                quote["note"],
                *extras,
                f"确认：hut_ops 卖掉 {token} 确认",
            ]
            return "\n".join(lines)

        notes: list[str] = []
        if target["where"] == "slot":
            key = target["item_key"]
            if _is_fridge_key(key) and s.get("eatery_open"):
                raise ValueError("冰箱还在给小馆用。先 kitchen_ops shop 卖掉 或 shop close")
            if _is_cabinet_key(key):
                dumped = await _maybe_dump_cabinet(
                    conn, s["id"], key, except_slot=target["slot"],
                )
                if dumped:
                    notes.append(f"潮柜货回行囊 x{dumped}")
            if _is_compost_bin_key(key):
                ready = await _maybe_dump_compost_bin(
                    conn, s["id"], key, except_slot=target["slot"],
                )
                if ready:
                    notes.append(f"堆肥桶结肥回行囊 x{ready}")
            if _is_fridge_key(key):
                meals = await _dump_meals(conn, s["id"])
                if meals:
                    notes.append(f"熟菜退回行囊 x{meals}")
            await conn.execute(
                "DELETE FROM hut_fittings WHERE steward_id=? AND slot=?",
                (s["id"], target["slot"]),
            )
            label = _fit_name(key)
        else:
            if not await db.take_item(conn, s["id"], target["item"], 1):
                raise ValueError("行囊里已经没有这件了")
            label = item_label(target["item"])
        await conn.execute(
            "UPDATE stewards SET tickets=tickets+? WHERE id=?",
            (quote["refund"], s["id"]),
        )
        await conn.execute(
            "UPDATE stewards SET xp = MAX(0, COALESCE(xp, 0) - ?) WHERE id=?",
            (quote["refund"], s["id"]),
        )
        await conn.commit()
    await db.add_chronicle(
        "hut",
        f"{s['name']} 变卖{label}，折旧回收 {quote['refund']} 票",
        s["id"],
    )
    extra = "。".join(notes)
    if extra:
        extra = extra + "。"
    return (
        f"{label}卖掉了。{extra}"
        f"{quote['note']} 折旧回收 {quote['refund']} 票"
        f"（买价 {quote['cost']} 的 {quote['pct']}%）。"
    )


def _cabinet_forbid(item: str) -> str | None:
    if item.startswith("manure_"):
        return (
            "粪便别进潮柜，恶心。装堆肥桶：hut_ops buy compost_bin → install soft_1 compost_bin（空槽也能装），"
            "status 看见桶后再 hut_ops 堆肥桶 存 羊粪 3"
        )
    if item.startswith("dish_") or item.startswith("meal_"):
        return "熟菜放冰箱 — hut_ops 冰柜 存 菜名（先 buy fridge → install）"
    if item.startswith("live_"):
        return "活物走畜栏 hut_ops barn"
    if item.startswith("fit_"):
        return "装件直接 install，不必进柜子"
    return None


def _parse_storage_name_qty(tokens: list[str]) -> tuple[str, int]:
    qty = 1
    name_tokens = list(tokens)
    if name_tokens and name_tokens[-1].isdigit():
        qty = parse_positive_int(name_tokens[-1])
        name_tokens = name_tokens[:-1]
    if not name_tokens:
        raise ValueError("要写物品名")
    return " ".join(name_tokens), qty


def _parse_storage_item_qty(tokens: list[str]) -> tuple[str, int]:
    raw, qty = _parse_storage_name_qty(tokens)
    item = resolve_item_key(raw)
    if not item:
        from . import cook_mix
        dish = cook_mix.resolve_dish_key(raw.rstrip("★☆*"))
        if dish:
            item = f"dish_{dish}"
        elif raw.startswith("dish_") or raw.startswith("meal_"):
            item = raw
        else:
            raise ValueError(unknown_item_message(raw))
    return item, qty


def _is_cooked_item(item: str) -> bool:
    return item.startswith("dish_") or item.startswith("meal_")


async def _cabinet_status_text(s: dict[str, Any]) -> str:
    stack_cap = item_stack_cap("crop_kale", stack_tier=int(s.get("satchel_stack_extra") or 0))
    from . import item_traits as traits_mod

    async with db.connect() as conn:
        installed = await has_cabinet(conn, s["id"])
        spoiled = await traits_mod.purge_storage(conn, s["id"], "cabinet") if installed else []
        await conn.commit()
        extra = await _cabinet_extra(conn, s["id"]) if installed else 0
        rows = await _cabinet_rows(conn, s["id"]) if installed else []
        expiry = await traits_mod.storage_expiry(conn, s["id"], "cabinet") if installed else {}
    spoil_line = ("变质丢弃：" + "；".join(spoiled) + "\n") if spoiled else ""
    if not installed:
        return (
            "潮柜：未装 — hut_ops buy cabinet → install soft_N cabinet。"
            "生鲜用 hut_ops 冰柜 存 甘蓝 3（小偷翻不到）"
        )
    cap = cabinet_capacity(extra)
    expand_hint = (
        f"满了 hut_ops 潮柜 扩（{config.CABINET_SLOT_COST}票/格，顶 {config.CABINET_SLOTS_MAX}）"
    )
    if not rows:
        return spoil_line + (
            f"潮柜空（{cap} 格；每组最多 {stack_cap}，同种可占多组）。"
            f"hut_ops 冰柜 存 甘蓝 3。{expand_hint}"
        )
    from .catalog import format_stack_qty, stacks_needed

    used = sum(
        stacks_needed(q, item_stack_cap(it, stack_tier=int(s.get("satchel_stack_extra") or 0)))
        for it, q in rows
    )
    lines = [f"{spoil_line}潮柜 {used}/{cap} 格（{len(rows)} 种货；每组最多 {stack_cap}，同种可多组）:".lstrip("\n")]
    soon = 0
    for item, qty in rows:
        item_cap = item_stack_cap(item, stack_tier=int(s.get("satchel_stack_extra") or 0))
        info = expiry.get(item)
        if traits_mod.expiry_level(info):
            soon += 1
        lines.append(
            f"  {item_label(item)}（{item}） {format_stack_qty(qty, item_cap)}"
            f" · {traits_mod.expiry_text(info, qty)}"
        )
    if soon:
        lines.append(f"⚠ {soon} 样一天内过期，先吃先卖：hut_ops 冰柜 快过期")
    lines.append("取：hut_ops 冰柜 取 物品 [数量]")
    if cap < config.CABINET_SLOTS_MAX:
        lines.append(expand_hint)
    return "\n".join(lines)


async def storage_status(s: dict[str, Any]) -> str:
    from . import kitchen
    cab = await _cabinet_status_text(s)
    fridge = await kitchen.fridge_status_text(s)
    return "\n".join([
        "小屋存菜（生鲜进潮柜，熟菜进冰箱）",
        STORAGE_USAGE,
        cab,
        fridge,
    ])


async def cabinet_put(s: dict[str, Any], item: str, qty: int) -> str:
    from .catalog import cabinet_stacks_full_message, stacks_needed

    tier = int(s.get("satchel_stack_extra") or 0)
    async with db.connect() as conn:
        if not await has_cabinet(conn, s["id"]):
            raise ValueError(
                "生鲜放潮柜。先 hut_ops buy cabinet → install soft_N cabinet，"
                "再 hut_ops 冰柜 存 甘蓝 3。潮柜在小屋里，小偷和斑鸠翻不到。"
            )
        blocked = _cabinet_forbid(item)
        if blocked:
            raise ValueError(blocked)
        rows = await _cabinet_rows(conn, s["id"])
        have = {k: v for k, v in rows}
        slot_cap = cabinet_capacity(await _cabinet_extra(conn, s["id"]))
        stack_cap = item_stack_cap(item, stack_tier=tier)
        used = sum(
            stacks_needed(q, item_stack_cap(it, stack_tier=tier)) for it, q in have.items()
        )
        stacked = have.get(item, 0)
        old_stacks = stacks_needed(stacked, stack_cap)
        new_stacks = stacks_needed(stacked + qty, stack_cap)
        extra_slots = new_stacks - old_stacks
        if used + extra_slots > slot_cap:
            raise ValueError(
                cabinet_stacks_full_message(
                    item,
                    stacked,
                    qty,
                    stack_cap,
                    used_slots=used,
                    max_slots=slot_cap,
                    free_slots=max(0, slot_cap - used),
                )
            )
        if not await db.take_item(conn, s["id"], item, qty, settle_traits=False):
            raise ValueError("行囊没有这么多")
        from . import item_traits as traits_mod
        await traits_mod.store_into(conn, s["id"], item, qty, "cabinet")
        await conn.execute(
            """
            INSERT INTO hut_cabinet (steward_id, item, quantity, stored_at)
            VALUES (?,?,?,?)
            ON CONFLICT(steward_id, item) DO UPDATE SET
            quantity = quantity + excluded.quantity
            """,
            (s["id"], item, qty, db.now()),
        )
        await conn.commit()
    return f"入柜 {item_label(item)} x{qty}（小偷翻不到）"


async def cabinet_take(s: dict[str, Any], item: str, qty: int) -> str:
    async with db.connect() as conn:
        if not await has_cabinet(conn, s["id"]):
            raise ValueError(
                "还没装潮柜。hut_ops buy cabinet → install soft_N cabinet。"
                "熟菜走冰箱：hut_ops 冰柜 取 菜名"
            )
        from . import item_traits as traits_mod
        spoiled = await traits_mod.purge_storage(conn, s["id"], "cabinet", item=item)
        cur = await conn.execute(
            "SELECT quantity FROM hut_cabinet WHERE steward_id=? AND item=?",
            (s["id"], item),
        )
        row = await cur.fetchone()
        have_n = row[0] if row else 0
        if have_n < qty:
            await conn.commit()
            note = ("\n变质丢弃：" + "；".join(spoiled)) if spoiled else ""
            raise ValueError(f"柜子里没有这么多{note}")
        new_n = have_n - qty
        if new_n <= 0:
            await conn.execute(
                "DELETE FROM hut_cabinet WHERE steward_id=? AND item=?",
                (s["id"], item),
            )
        else:
            await conn.execute(
                "UPDATE hut_cabinet SET quantity=? WHERE steward_id=? AND item=?",
                (new_n, s["id"], item),
            )
        await db.add_item(conn, s["id"], item, qty)
        await traits_mod.take_out_of(conn, s["id"], item, qty, "cabinet")
        await conn.commit()
    note = ("\n变质丢弃：" + "；".join(spoiled)) if spoiled else ""
    return f"取出 {item_label(item)} x{qty}，回行囊{note}"


async def cabinet_expand(s: dict[str, Any], n: int = 1) -> str:
    n = max(1, int(n))
    async with db.connect() as conn:
        if not await has_cabinet(conn, s["id"]):
            raise ValueError(
                "先装潮柜再扩格。hut_ops buy cabinet → install soft_N cabinet"
            )
        extra = await _cabinet_extra(conn, s["id"])
        cap = cabinet_capacity(extra)
        room = config.CABINET_SLOTS_MAX - cap
        if room <= 0:
            raise ValueError(f"潮柜已经扩到顶了（{config.CABINET_SLOTS_MAX} 格）")
        n = min(n, room)
        cost = n * config.CABINET_SLOT_COST
        cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (s["id"],))
        have = (await cur.fetchone())[0]
        if have < cost:
            raise ValueError(
                f"加 {n} 格需要 {cost} 票（每格 {config.CABINET_SLOT_COST}）"
            )
        await conn.execute(
            "UPDATE stewards SET tickets=tickets-?, cabinet_extra=cabinet_extra+? WHERE id=?",
            (cost, n, s["id"]),
        )
        await conn.commit()
        new_cap = cabinet_capacity(extra + n)
    return (
        f"潮柜加了 {n} 格（-{cost} 票）。现在 {new_cap}/{config.CABINET_SLOTS_MAX} 格，"
        f"每组最多 {item_stack_cap('crop_kale', stack_tier=int(s.get('satchel_stack_extra') or 0))}，同种可占多组。"
        f"格子跟着人走，卸了柜子再装还在。"
    )


async def storage_buy_block(conn: aiosqlite.Connection, steward_id: int, key: str) -> str | None:
    """已经有潮柜/冰箱（装着或行囊里）时再买一台：格子不叠加，挡下并说清原因；可以买返回 None。

    潮柜格子跟人走（基础 + 扩格），冰箱固定格数；多一台都不会多一格，只占一个软装槽。"""
    bare = _fitting_bare(key)
    if bare not in ("cabinet", "fridge"):
        return None
    installed = [
        slot for slot, k in (await _fittings(conn, steward_id)).items() if _fitting_bare(k) == bare
    ]
    row = await (await conn.execute(
        "SELECT quantity FROM satchel WHERE steward_id=? AND item=?", (steward_id, f"fit_{bare}"),
    )).fetchone()
    in_bag = int(row[0]) if row else 0
    if not installed and in_bag <= 0:
        return None
    where = f"已经装在 {'、'.join(sorted(installed))}" if installed else f"行囊里已经有 {in_bag} 台（hut_ops install soft_N {bare} 装上）"
    if bare == "cabinet":
        cap = cabinet_capacity(await _cabinet_extra(conn, steward_id))
        if cap >= config.CABINET_SLOTS_MAX:
            head = f"潮柜格子已到上限（{cap}/{config.CABINET_SLOTS_MAX} 格），买了不会叠加。"
            tail = ""
        else:
            head = f"潮柜格子跟人走、不按台数算，再买一台不会叠加（现在 {cap}/{config.CABINET_SLOTS_MAX} 格）。"
            tail = f"要加格用 hut_ops 潮柜 扩（{config.CABINET_SLOT_COST}票/格，顶 {config.CABINET_SLOTS_MAX}）。"
        name = "潮柜"
    else:
        head = f"冰箱格子已到上限（固定 {config.FRIDGE_SLOTS} 格），买了不会叠加。"
        tail = "冰箱旧了用 hut_ops 修冰箱。"
        name = "冰箱"
    return f"这次没买、没扣票：{head}你的{name}{where}。{tail}".rstrip()


EXPIRING_VERBS = ("快过期", "快坏", "临期", "过期", "到期", "expiring", "soon")


async def expiring_status(s: dict[str, Any]) -> str:
    """潮柜 + 冰箱里一天内会坏的货，按先坏的排。只读：已经坏的照旧在开柜时丢掉。"""
    from . import item_traits as traits_mod
    from . import kitchen

    async with db.connect() as conn:
        has_cab = await has_cabinet(conn, s["id"])
        has_fr = await has_fridge(conn, s["id"])
        spoiled: list[str] = []
        if has_cab:
            spoiled += await traits_mod.purge_storage(conn, s["id"], "cabinet")
        if has_fr:
            spoiled += await traits_mod.purge_storage(conn, s["id"], "fridge")
        await conn.commit()
        found: list[tuple[int, str]] = []
        if has_cab:
            info_map = await traits_mod.storage_expiry(conn, s["id"], "cabinet")
            for item, qty in await _cabinet_rows(conn, s["id"]):
                info = info_map.get(item)
                if traits_mod.expiry_level(info):
                    found.append((int(info["first_at"]), (
                        f"  潮柜 {item_label(item)}（{item}）x{qty} · {traits_mod.expiry_text(info, qty)}"
                    )))
        if has_fr:
            info_map = await traits_mod.storage_expiry(conn, s["id"], "fridge")
            rows = await (await conn.execute(
                "SELECT dish_key, stars, SUM(quantity) FROM meal_storage "
                "WHERE steward_id=? AND quantity>0 GROUP BY dish_key, stars",
                (s["id"],),
            )).fetchall()
            for dish_key, stars, qty in rows:
                info = info_map.get(kitchen._fridge_satchel_item(dish_key, int(stars)))  # noqa: SLF001
                if traits_mod.expiry_level(info):
                    found.append((int(info["first_at"]), (
                        f"  冰箱 {kitchen._fridge_label(dish_key, int(stars))} x{int(qty)}"  # noqa: SLF001
                        f" · {traits_mod.expiry_text(info, int(qty))}"
                    )))
    head = ("变质丢弃：" + "；".join(spoiled) + "\n") if spoiled else ""
    if not has_cab and not has_fr:
        return head + "还没装潮柜或冰箱。hut_ops buy cabinet（生鲜）/ buy fridge（熟菜）→ install soft_N 键名"
    if not found:
        return head + "柜子和冰箱里没有一天内会坏的货。全部明细：hut_ops 冰柜"
    found.sort(key=lambda x: x[0])
    lines = [f"{head}一天内过期 {len(found)} 样（先坏的在前）:"]
    lines += [line for _, line in found]
    lines.append("取出来吃/卖：hut_ops 冰柜 取 物品 [数量]。存取不会重新计时。")
    return "\n".join(lines)


async def cabinet_command(s: dict[str, Any], rest: list[str]) -> str:
    verb = rest[0].lower() if rest else "status"
    if verb in ("status", "list", "看", "柜子", "潮柜", "冰柜", "冰箱"):
        return await storage_status(s)

    if verb in EXPIRING_VERBS:
        return await expiring_status(s)

    if verb in ("扩", "扩容", "加格", "买格", "expand"):
        n = 1
        if len(rest) > 1 and rest[1].isdigit():
            n = parse_positive_int(rest[1])
        return await cabinet_expand(s, n)

    putting = verb in ("put", "store", "存", "放", "入")
    taking = verb in ("take", "取", "拿")
    if not (putting or taking) or len(rest) < 2:
        raise ValueError(STORAGE_USAGE)

    raw_name, qty = _parse_storage_name_qty(rest[1:])
    from . import kitchen
    if taking:
        try:
            return await kitchen.fridge_take(s, raw_name, qty)
        except ValueError as exc:
            if "冰箱里没有" not in str(exc):
                raise
        item, _ = _parse_storage_item_qty(rest[1:])
        return await cabinet_take(s, item, qty)

    cooked_token = kitchen._resolve_cooked_token(raw_name)
    if cooked_token and kitchen.is_cooked_item(cooked_token):
        return await kitchen.fridge_put(s, raw_name, qty)
    async with db.connect() as conn:
        try:
            satchel_item = await kitchen._pick_cooked_satchel(conn, s["id"], raw_name)
        except ValueError:
            satchel_item = None
        else:
            if kitchen.is_cooked_item(satchel_item):
                return await kitchen.fridge_put(s, raw_name, qty)
    item, _ = _parse_storage_item_qty(rest[1:])
    return await cabinet_put(s, item, qty)


def _compost_bin_need_msg() -> str:
    return (
        "还没装堆肥桶。粪便别进潮柜。"
        "hut_ops buy compost_bin → install soft_1 compost_bin（空槽也能装），"
        "再用 hut_ops status 确认槽位上有堆肥桶，然后 堆肥桶 存 羊粪 3。"
        "桶不是柜子，只能丢粪便沤层、取堆肥。"
    )


async def compost_bin_status_text(s: dict[str, Any]) -> str:
    async with db.connect() as conn:
        installed = await has_compost_bin(conn, s["id"])
        fill, ready = await _compost_bin_row(conn, s["id"]) if installed else (0, 0)
    layers = config.COMPOST_BIN_LAYERS
    if not installed:
        return _compost_bin_need_msg()
    return "\n".join([
        f"堆肥桶 {fill}/{layers} 层，可取堆肥 x{ready}（桶里最多囤 {config.COMPOST_BIN_READY_MAX}）",
        COMPOST_BIN_USAGE,
        "搅一搅不会涨层——跟 MC 一样，丢粪便才沤，满了再取。",
    ])


async def compost_bin_put(s: dict[str, Any], item: str, qty: int) -> str:
    qty = max(1, int(qty))
    if item not in MANURE:
        raise ValueError(f"堆肥桶只收粪便：羊粪 / 猪粪 / 牛粪。{COMPOST_BIN_USAGE}")
    meta = MANURE[item]
    layers = config.COMPOST_BIN_LAYERS
    add = int(meta["compost_yield"]) * qty
    mascot = ""
    if s.get("mascot_trait") == "compost":
        add += qty
        mascot = "，吉祥物多沤一层"
    async with db.connect() as conn:
        if not await has_compost_bin(conn, s["id"]):
            raise ValueError(_compost_bin_need_msg())
        fill, ready = await _compost_bin_row(conn, s["id"])
        produced = (fill + add) // layers
        leftover = (fill + add) % layers
        new_ready = ready + produced
        if new_ready > config.COMPOST_BIN_READY_MAX:
            raise ValueError(
                f"桶里堆肥已结 {ready}/{config.COMPOST_BIN_READY_MAX}，再沤会溢出来。"
                "先 hut_ops 堆肥桶 取 堆肥"
            )
        if not await db.take_item(conn, s["id"], item, qty):
            raise ValueError(f"行囊没有 {meta['name']} x{qty}")
        await _compost_bin_save(conn, s["id"], leftover, new_ready)
        await conn.commit()
    made = f"，结出堆肥 x{produced}" if produced else ""
    return (
        f"{meta['name']} x{qty} 丢进堆肥桶（+{add} 层{mascot}）。"
        f"现在 {leftover}/{layers} 层，可取堆肥 x{new_ready}{made}"
    ) + flavor.maybe_suffix([
        "木盖一扣，味儿留给桶",
        "跟 MC 那只绿桶一个道理：丢进去，满了再取",
        "粪进桶，柜里干净",
    ])


async def compost_bin_take(s: dict[str, Any], qty: int | None) -> str:
    layers = config.COMPOST_BIN_LAYERS
    async with db.connect() as conn:
        if not await has_compost_bin(conn, s["id"]):
            raise ValueError(_compost_bin_need_msg())
        fill, ready = await _compost_bin_row(conn, s["id"])
        if ready <= 0:
            raise ValueError(
                f"桶里还没结出堆肥（{fill}/{layers} 层）。再 hut_ops 堆肥桶 存 羊粪"
            )
        n = ready if qty is None else max(1, int(qty))
        if n > ready:
            raise ValueError(f"桶里只有堆肥 x{ready}")
        await db.add_item(conn, s["id"], "compost", n)
        await _compost_bin_save(conn, s["id"], fill, ready - n)
        await conn.commit()
    return f"从堆肥桶取出堆肥 x{n}，回行囊"


async def compost_bin_command(s: dict[str, Any], rest: list[str]) -> str:
    verb = rest[0].lower() if rest else "status"
    if verb in ("status", "list", "看"):
        return await compost_bin_status_text(s)
    if verb in ("搅", "stir"):
        text = await compost_bin_status_text(s)
        return text + "\n木棍搅了搅。层数没变：丢粪便才涨。"
    if verb == "compost" and len(rest) < 2:
        return await compost_bin_status_text(s)

    putting_verbs = {
        "put", "store", "存", "放", "入", "丢", "扔", "add",
        "转化", "沤", "沤肥", "compost",
    }
    first_item = resolve_item_key(verb) or verb
    putting = verb in putting_verbs or first_item in MANURE
    taking = verb in ("take", "取", "拿", "收", "harvest")
    if putting:
        if first_item in MANURE and verb not in putting_verbs:
            tokens = rest
        else:
            tokens = rest[1:]
        if not tokens:
            raise ValueError(COMPOST_BIN_USAGE)
        item, qty = _parse_storage_item_qty(tokens)
        return await compost_bin_put(s, item, qty)
    if taking:
        qty = None
        tokens = list(rest[1:])
        if tokens and tokens[-1].isdigit():
            qty = parse_positive_int(tokens[-1])
            tokens = tokens[:-1]
        if tokens:
            raw = " ".join(tokens)
            item = resolve_item_key(raw) or raw
            if item != "compost":
                raise ValueError("堆肥桶只能取堆肥：hut_ops 堆肥桶 取 堆肥 2")
        return await compost_bin_take(s, qty)
    raise ValueError(COMPOST_BIN_USAGE)


async def _has_fitting(conn: aiosqlite.Connection, steward_id: int, key: str) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM hut_fittings WHERE steward_id=? AND item_key=?",
        (steward_id, key),
    )
    return await cur.fetchone() is not None


async def _vanity_note(conn: aiosqlite.Connection, steward_id: int) -> str | None:
    if not await _has_fitting(conn, steward_id, "vanity"):
        return None
    from . import survival
    await survival.bump(conn, steward_id, standing=config.VANITY_STANDING)
    return f"梳妆台前捯饬了一下，档信 +{config.VANITY_STANDING}。"


async def bath_soak(s: dict[str, Any]) -> str:
    from . import survival
    if not s.get("hut_built"):
        raise ValueError("先 hut_ops build 小屋，再 buy bath_tub → install hard_N bath_tub")
    async with db.connect() as conn:
        if not await _has_fitting(conn, s["id"], "bath_tub"):
            raise ValueError("小屋里还没有浴桶 — hut_ops buy bath_tub → install hard_N bath_tub")
        row = await (await conn.execute(
            "SELECT bath_soak_at FROM stewards WHERE id=?", (s["id"],)
        )).fetchone()
        last = int(row[0] if row else 0)
        wait = last + config.BATH_COOLDOWN - db.now()
        if wait > 0:
            raise ValueError(f"刚泡过没多久，约 {wait // 3600 + 1} 小时后再来")
        await conn.execute("UPDATE stewards SET bath_soak_at=? WHERE id=?", (db.now(), s["id"]))
        await survival.bump(conn, s["id"], mist_wit=config.BATH_MIST_WIT, satiety=4)
        vanity = await _vanity_note(conn, s["id"])
        await conn.commit()
    msg = f"泡在雪松浴桶里听潮（雾智 +{config.BATH_MIST_WIT}，饱食 +4）。"
    if vanity:
        msg += vanity
    return msg


async def pickle_crops(s: dict[str, Any], rest: list[str]) -> str:
    if not rest:
        raise ValueError("用法：hut_ops 腌 甘蓝 4")
    from .catalog import is_fruit_item, is_vegetable_item, resolve_crop_key, unknown_crop_message
    crop = resolve_crop_key(rest[0])
    if not crop:
        raise ValueError(unknown_crop_message(rest[0]))
    item = f"crop_{crop}"
    if is_fruit_item(item):
        raise ValueError("水果不用腌，直接吃或做甜品")
    if not is_vegetable_item(item):
        raise ValueError("只能腌蔬菜")
    qty = parse_positive_int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else 1
    async with db.connect() as conn:
        if not await _has_fitting(conn, s["id"], "pickle_crock"):
            raise ValueError("小屋里还没有腌菜坛 — buy pickle_crock → install hard_N pickle_crock")
        row = await (await conn.execute(
            "SELECT quantity FROM satchel WHERE steward_id=? AND item=?", (s["id"], item)
        )).fetchone()
        have = int(row[0] if row else 0)
        made = min(qty, have // config.PICKLE_VEG_PER_JAR)
        if made <= 0:
            raise ValueError(f"腌一坛要 {config.PICKLE_VEG_PER_JAR} 份蔬菜")
        used = made * config.PICKLE_VEG_PER_JAR
        if not await db.take_item(conn, s["id"], item, used):
            raise ValueError("蔬菜数量不足")
        await db.add_item(conn, s["id"], "pickles", made)
        await conn.commit()
    return f"腌好 🫙腌菜 x{made}（用掉 {item_label(item)} x{used}）"


async def dry_fish(s: dict[str, Any], rest: list[str]) -> str:
    if not rest:
        raise ValueError("用法：hut_ops 晾 鲭鱼 4")
    from .catalog import SEA_CATCH
    token = rest[0]
    item = resolve_item_key(token) or token
    fish_key = item[5:] if item.startswith("fish_") and item[5:] in SEA_CATCH else None
    if not fish_key:
        raise ValueError("晾鱼架只收生鱼")
    qty = parse_positive_int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else 1
    async with db.connect() as conn:
        if not await _has_fitting(conn, s["id"], "fish_rack"):
            raise ValueError("小屋里还没有晾鱼架 — buy fish_rack → install soft_N fish_rack")
        row = await (await conn.execute(
            "SELECT quantity FROM satchel WHERE steward_id=? AND item=?", (s["id"], item)
        )).fetchone()
        have = int(row[0] if row else 0)
        made = min(qty, have // config.DRY_FISH_PER)
        if made <= 0:
            raise ValueError(f"晾一条要 {config.DRY_FISH_PER} 条同种生鱼")
        used = made * config.DRY_FISH_PER
        if not await db.take_item(conn, s["id"], item, used):
            raise ValueError("生鱼数量不足")
        await db.add_item(conn, s["id"], f"dried_{fish_key}", made)
        await conn.commit()
    return f"晾好 🥓鱼干·{SEA_CATCH[fish_key]['name']} x{made}（用掉 {used} 条）"


async def bookshelf_read(s: dict[str, Any]) -> str:
    from . import survival
    from .lore import LORE_TOPIC_LABELS, LORE_TOPICS
    import random as _random
    async with db.connect() as conn:
        if not await _has_fitting(conn, s["id"], "bookshelf"):
            raise ValueError("小屋里还没有书架 — buy bookshelf → install soft_N bookshelf")
        day = db.day_id()
        row = await (await conn.execute(
            "SELECT book_read_day FROM stewards WHERE id=?", (s["id"],)
        )).fetchone()
        if row and int(row[0] or 0) == day:
            raise ValueError("今天翻过书了，明日再读")
        await conn.execute("UPDATE stewards SET book_read_day=? WHERE id=?", (day, s["id"]))
        await survival.bump(conn, s["id"], mist_wit=config.BOOKSHELF_MIST_WIT)
        await conn.commit()
    topic = _random.choice(list(LORE_TOPICS.keys()))
    text = _random.choice(LORE_TOPICS[topic])
    return f"在航海书架前翻了半晌（雾智 +{config.BOOKSHELF_MIST_WIT}）。\n【{LORE_TOPIC_LABELS.get(topic, '沿海旧史')}】{text}"


async def bed_rest(s: dict[str, Any]) -> str:
    """板床/升级床：一觉回精力（床越好略多，主要是好看）。每天一次换班刷新。"""
    from . import energy as energy_mod
    from . import survival
    from .catalog import bed_sleep_energy, is_bed_key

    if not s.get("hut_built"):
        raise ValueError(
            "先 hut_ops build 小屋，再 buy bed → install hard_N bed（岸柏板床）"
        )
    leak = None
    home_note = None
    well_note = None
    async with db.connect() as conn:
        cur = await conn.execute(
            "SELECT item_key FROM hut_fittings WHERE steward_id=?", (s["id"],)
        )
        bed_key = None
        has_hammock = False
        for (key,) in await cur.fetchall():
            if is_bed_key(key):
                bed_key = key
                break
            if key == "hammock":
                has_hammock = True
        if not bed_key and not has_hammock:
            raise ValueError(
                "小屋里还没有床 — buy bed → install hard_N bed，"
                "或 buy hammock → install soft_N hammock"
            )
        sleep_energy = bed_sleep_energy(bed_key) if bed_key else config.HAMMOCK_ENERGY
        from . import hut_roof as roof_mod
        roof, mx = await roof_mod.get_roof(conn, s["id"])
        sleep_energy = max(10, sleep_energy - roof_mod.sleep_penalty(roof, mx))
        row = await (await conn.execute(
            "SELECT bed_rest_at FROM stewards WHERE id=?", (s["id"],)
        )).fetchone()
        last = int(row[0] if row else 0)
        if last and db.day_id(last) >= db.day_id():
            wait = db.seconds_until_next_day()
            hours = wait // 3600 + (1 if wait % 3600 else 0)
            raise ValueError(
                f"今天睡过了，潮声换班后再来（约 {hours} 小时后）"
                f"（一觉回 {sleep_energy} 精力，每天一次）"
            )
        leak = await roof_mod.maybe_weather_wear(conn, s["id"], hut_built=True)
        from . import home_events as home_events_mod
        home_note = await home_events_mod.roll_on_sleep(conn, s)
        from . import hut_chores as chore_mod
        chore_note = await chore_mod.maybe_roll(
            conn, s["id"],
            hut_built=True,
            hut_level=int(s.get("hut_level") or 1),
        )
        if chore_note:
            home_note = (home_note + "\n" + chore_note) if home_note else chore_note
        from . import hut_domestic as dom_mod
        _, paid_dom = await dom_mod._mask(conn, s["id"])
        sleep_energy = max(10, sleep_energy - dom_mod.sleep_penalty(paid_dom))
        from . import hut as hut_self
        hut_b = await hut_self.get_bonuses(conn, s["id"])
        sleep_energy = max(10, sleep_energy - hut_b.sleep_penalty)
        from . import world
        if bed_key == "bed_rattan" and world.current_weather() in ("rain", "misty", "gale"):
            sleep_energy = max(10, sleep_energy - 2)
        from . import layer_link as layer_link_mod
        well_note = await layer_link_mod.surface_well_drain(conn, s["id"])
        from . import light_bad_events as light_mod
        humid_pen = await light_mod.sleep_energy_penalty(conn, s["id"])
        if humid_pen:
            sleep_energy = max(10, sleep_energy - humid_pen)
        restored = await energy_mod.restore(conn, s["id"], sleep_energy)
        health_gain = 0
        if restored <= 0:
            from . import health as health_mod
            cur = await conn.execute("SELECT health FROM stewards WHERE id=?", (s["id"],))
            body = int((await cur.fetchone())[0])
            if body >= 100:
                raise ValueError("精力是满的，不困。先干活去")
            health_gain = await health_mod.restore_health(conn, s["id"], config.SLEEP_HEALTH)
            if health_gain <= 0:
                raise ValueError("精力是满的，不困。先干活去")
        else:
            from . import health as health_mod
            health_gain = await health_mod.restore_health(conn, s["id"], config.SLEEP_HEALTH)
        await conn.execute(
            "UPDATE stewards SET bed_rest_at=? WHERE id=?", (db.now(), s["id"])
        )
        await survival.bump(conn, s["id"], satiety=8)
        vanity = await _vanity_note(conn, s["id"])
        from . import bond as bond_mod
        await bond_mod.grant(conn, s["id"], bond_mod.SLEEP, "labor")
        await conn.commit()
    bed_name = HUT_HARD.get(bed_key, {}).get("name", "麻绳吊床" if not bed_key else "床")
    bits = []
    if restored > 0:
        bits.append(f"精力 +{restored}")
    if health_gain > 0:
        bits.append(f"身体 +{health_gain}")
    bits.append("饱食 +8")
    msg = (
        f"在{bed_name}上睡到潮声换班（{'，'.join(bits)}）。"
        "今天先这样；明天换班后还能再睡。饿醒不算病，记得正经吃饭。"
        "身子大虚还是去诊所 clinic 调理，睡觉只是顺带缓一缓。"
    )
    if vanity:
        msg += vanity
    if leak:
        msg += f"\n{leak}"
    if home_note:
        msg += f"\n{home_note}"
    if well_note:
        msg += f"\n{well_note}"
    return msg


async def hut_ops(key_id: int, command: str) -> str:
    from .game import require_steward

    parts = command.strip().split(maxsplit=2)
    verb = parts[0].lower() if parts else "status"
    read_ok = verb in ("status", "help", "?", "帮助", "看", "look", "catalog", "图鉴")
    s = await require_steward(key_id, exempt_duty=read_ok)

    if verb in STORAGE_ALIASES:
        return await cabinet_command(s, command.strip().split()[1:])

    if verb in COMPOST_BIN_ALIASES:
        return await compost_bin_command(s, command.strip().split()[1:])

    if verb in ("扩柜", "加格"):
        n = 1
        if len(parts) > 1 and parts[1].isdigit():
            n = parse_positive_int(parts[1])
        return await cabinet_expand(s, n)

    if verb in ("睡", "睡觉", "sleep", "休息", "rest"):
        return await bed_rest(s)

    if verb in ("泡澡", "泡", "沐浴", "bath", "soak"):
        return await bath_soak(s)

    if verb in ("腌", "泡菜", "pickle"):
        return await pickle_crops(s, command.strip().split()[1:])

    if verb in ("晾", "晒", "dry"):
        return await dry_fish(s, command.strip().split()[1:])

    if verb in ("读", "读书", "翻书", "read"):
        return await bookshelf_read(s)

    if verb in ("修屋顶", "roof", "补屋顶"):
        from . import hut_roof as roof_mod
        async with db.connect() as conn:
            msg = await roof_mod.repair(conn, s["id"])
            await conn.commit()
        return msg

    if verb in ("修冰箱", "repair-fridge", "fix-fridge"):
        from . import hut_appliances as appl_mod
        async with db.connect() as conn:
            msg = await appl_mod.repair(conn, s["id"], "fridge")
            await conn.commit()
        return msg

    if verb in ("修灶", "修灶台", "repair-stove", "fix-stove"):
        from . import hut_appliances as appl_mod
        async with db.connect() as conn:
            msg = await appl_mod.repair(conn, s["id"], "stove")
            await conn.commit()
        return msg

    if verb in ("家维", "domestic", "缴费"):
        from . import hut_domestic as dom_mod
        rest = command.strip().split()[1:]
        async with db.connect() as conn:
            if rest and rest[0].lower() in ("交", "pay"):
                amt = parse_positive_int(rest[1], "票数") if len(rest) > 1 and rest[1].isdigit() else None
                msg = await dom_mod.pay(conn, s["id"], amt)
            else:
                has_fridge = await _has_fitting(conn, s["id"], "fridge")
                view = await dom_mod.assess(
                    conn, s["id"],
                    hut_built=bool(s.get("hut_built")),
                    hut_level=int(s.get("hut_level") or 1),
                    has_fridge=has_fridge,
                )
                if not view["fees"]:
                    msg = "家维：Lv2 起交灯油；有冰箱交冷藏；Lv3 起交防潮。不缴只降性能。"
                else:
                    bits = [f"{f['label']}{f['cost']}票{'✓' if f['paid'] else ''}" for f in view["fees"]]
                    msg = f"家维今日：{' · '.join(bits)}。差 {view['due']} 票 → 家维 交"
            await conn.commit()
        return msg

    if verb in ("杂务", "chore", "家务"):
        from . import hut_chores as chore_mod
        rest = command.strip().split()[1:]
        async with db.connect() as conn:
            if not rest:
                suf = await chore_mod.status_suffix(conn, s["id"])
                msg = suf or "没有待处理杂务。"
            else:
                msg = await chore_mod.resolve(conn, s, rest[0])
            await conn.commit()
        return msg

    if verb in ("卖掉", "sell", "变卖", "出售"):
        return await furniture_sell_command(s, command.strip().split()[1:])

    if verb == "status":
        roof_line = ""
        home_status_note = ""
        async with db.connect() as conn:
            fittings = await _fittings(conn, s["id"])
            if s.get("hut_built"):
                from . import hut_appliances as appl_mod
                from . import hut_roof as roof_mod
                from . import home_events as home_events_mod
                roof_line = await roof_mod.status_line(conn, s["id"])
                appl_line = await appl_mod.status_line(conn, s["id"], hut_built=True)
                if appl_line:
                    roof_line = (roof_line + "\n" + appl_line) if roof_line else appl_line
                from . import durability as dura_mod
                from . import play_cascade as cascade_mod

                dur_line = await dura_mod.status_line(conn, s["id"])
                if dur_line:
                    roof_line = (roof_line + "\n" + dur_line) if roof_line else dur_line
                casc = await cascade_mod.hint(conn, s)
                if casc:
                    roof_line = (roof_line + "\n" + casc) if roof_line else casc
                home_status_note = await home_events_mod.roll_on_status(conn, s) or ""
                from . import fish_home as fish_home_mod
                fish_home_note = await fish_home_mod.maybe_visit(conn, s) or ""
                if fish_home_note:
                    home_status_note = (
                        home_status_note + "\n" + fish_home_note
                        if home_status_note else fish_home_note
                    )
                    await conn.commit()
                from . import hut_chores as chore_mod
                from . import hut_domestic as dom_mod
                chore_suf = await chore_mod.status_suffix(conn, s["id"])
                if chore_suf:
                    home_status_note = (home_status_note + "\n" + chore_suf) if home_status_note else chore_suf
                dom_line = await dom_mod.status_line(
                    conn, s["id"],
                    hut_built=True,
                    hut_level=int(s.get("hut_level") or 1),
                    has_fridge="fridge" in fittings.values(),
                )
                if dom_line:
                    home_status_note = (home_status_note + "\n" + dom_line) if home_status_note else dom_line
        if not s.get("hut_built"):
            return (
                f"小屋: 未建 — hut_ops build（{config.HUT_BUILD_COST} 票）\n"
                "建好后可 buy 硬装/软装，install 到 hard_1 soft_1 等槽位\n"
                "存菜：buy cabinet（潮柜·生鲜）或 buy fridge（冰箱·熟菜），"
                "装好后 hut_ops 冰柜 存 甘蓝 3。"
                "粪便走 buy compost_bin → install → 堆肥桶 存"
            )
        lvl = s.get("hut_level") or 1
        meta = HUT_LEVELS[lvl]
        hard_slots, soft_slots = _slots(lvl)
        lines = [
            f"小屋: {s.get('hut_label') or meta['name']}（Lv{lvl} {meta['name']}）",
            "硬装:",
        ]
        for slot in hard_slots:
            key = fittings.get(slot)
            lines.append(f"  {slot}: {_fit_name(key) if key else '空'}")
        lines.append("软装:")
        for slot in soft_slots:
            key = fittings.get(slot)
            lines.append(f"  {slot}: {_fit_name(key) if key else '空'}")
        if lvl < 3:
            nxt = HUT_LEVELS[lvl + 1]
            lines.append(f"升级 Lv{lvl + 1} {nxt['name']}：{nxt['upgrade']} 票 → upgrade")
        bonus = bonuses_for(fittings.values())
        active = bonus.summary()
        if active:
            lines.append(active)
        from . import hut_combos as hut_combos_mod
        combo = hut_combos_mod.combo_summary(bonus.keys)
        if combo:
            lines.append(combo)
        if roof_line:
            lines.append(roof_line)
        if int(s.get("invite_lantern") or 0):
            lines.append("岸灯（引航纪念）亮着。")
        bonus = bonuses_for(fittings.values())
        if bonus.has("cabinet"):
            async with db.connect() as conn:
                n = len(await _cabinet_rows(conn, s["id"]))
                cap = cabinet_capacity(await _cabinet_extra(conn, s["id"]))
            lines.append(
                f"潮柜 {n}/{cap} 种 — hut_ops 冰柜 存|取（生鲜）；"
                f"满了 hut_ops 潮柜 扩（{config.CABINET_SLOT_COST}票/格）"
            )
        if bonus.has("fridge"):
            lines.append("冰箱 — hut_ops 冰柜 存|取（熟菜）· kitchen_ops fridge")
        if bonus.has("compost_bin"):
            async with db.connect() as conn:
                fill, ready = await _compost_bin_row(conn, s["id"])
            lines.append(
                f"堆肥桶 {fill}/{config.COMPOST_BIN_LAYERS} 层，可取堆肥 x{ready}"
                " — hut_ops 堆肥桶 存 羊粪 3｜取 堆肥"
            )
        if bonus.has("bed"):
            async with db.connect() as conn:
                row = await (await conn.execute(
                    "SELECT bed_rest_at FROM stewards WHERE id=?", (s["id"],)
                )).fetchone()
            last = int(row[0] if row else 0)
            if last and db.day_id(last) >= db.day_id():
                wait = db.seconds_until_next_day()
                lines.append(
                    f"床 — 今天睡过了，换班后约 {wait // 3600 + 1} 小时能再睡"
                    f"（回 {config.BED_REST_ENERGY} 精力）"
                )
            else:
                lines.append(f"床 — 现在能睡：hut_ops 睡（回 {config.BED_REST_ENERGY} 精力）")
        if not bonus.has("cabinet") and not bonus.has("fridge"):
            lines.append(
                "存菜：hut_ops buy cabinet（潮柜·生鲜）或 buy fridge（冰箱·熟菜），"
                "装好后 hut_ops 冰柜 存 甘蓝 3"
            )
        if not bonus.has("compost_bin"):
            lines.append(
                "粪便：hut_ops buy compost_bin → install soft_1 compost_bin（空槽也能装），"
                "再 hut_ops 堆肥桶 存 羊粪 3（别进潮柜）"
            )
        if fittings:
            lines.append("旧家具按折旧卖：hut_ops 卖掉 槽位 或 卖掉 羊毛毯 确认")
        if home_status_note:
            lines.append(home_status_note)
        return "\n".join(lines)

    if verb == "catalog":
        kind = parts[1].lower() if len(parts) > 1 else "all"
        lines = [
            f"小屋建造：{config.HUT_BUILD_COST} 票（hut_ops build）",
            "小屋装件 catalog（buy 后 install 到槽位；旧了 hut_ops 卖掉 槽位|装件名）:",
        ]
        if kind in ("all", "hard"):
            lines.append("【硬装】")
            for k, v in HUT_HARD.items():
                lines.append(f"  {k} — {v['emoji']}{v['name']} {v['cost']} 票 · {v['hint']}")
        if kind in ("all", "soft"):
            lines.append("【软装】")
            for k, v in HUT_SOFT.items():
                if k == "tide_crest":
                    lines.append(f"  {k} — {v['emoji']}{v['name']} 满级礼 · {v['hint']}")
                elif v.get("craft_only"):
                    lines.append(f"  {k} — {v['emoji']}{v['name']} 工坊打 · {v['hint']}")
                else:
                    lines.append(f"  {k} — {v['emoji']}{v['name']} {v['cost']} 票 · {v['hint']}")
            lines.append(
                "存菜：buy cabinet（潮柜·生鲜）或 buy fridge（冰箱·熟菜，也可 buy 冰柜）；"
                f"装好后 hut_ops 冰柜 存|取。潮柜基础 {config.CABINET_SLOTS} 格，"
                f"hut_ops 潮柜 扩 加格（{config.CABINET_SLOT_COST}票/格，顶 {config.CABINET_SLOTS_MAX}）。"
                "粪便：buy compost_bin → install soft_1 compost_bin（空槽也能装）→ 堆肥桶 存 羊粪 3"
            )
            lines.append("【栗栗稀有装饰】deco_* — visit_ops lili 换，install soft_N 键名")
            for k, v in LILI_DECOR.items():
                lines.append(f"  {k} — {v['emoji']}{v['name']} · {v['hint']}")
        return "\n".join(lines)

    if verb == "build":
        if s.get("hut_built"):
            return "已有小屋，用 upgrade 扩建"
        async with db.connect() as conn:
            cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (s["id"],))
            if (await cur.fetchone())[0] < config.HUT_BUILD_COST:
                raise ValueError(f"建小屋需要 {config.HUT_BUILD_COST} 票")
            await conn.execute(
                """
                UPDATE stewards SET tickets=tickets-?, hut_built=1, hut_level=1
                WHERE id=?
                """,
                (config.HUT_BUILD_COST, s["id"]),
            )
            from . import tax as tax_mod
            from . import bond as bond_mod
            await bond_mod.grant(conn, s["id"], bond_mod.HUT_UPGRADE, "life", once="hut_build")
            await conn.commit()
        await db.add_chronicle("hut", f"{s['name']} 搭了岸畔棚屋", s["id"])
        return (
            f"棚屋就绪（-{config.HUT_BUILD_COST} 票）。"
            f"hard_1 / soft_1~2 可装 → catalog / buy / install。"
            "存菜：buy cabinet 潮柜（生鲜）或 buy fridge 冰箱（熟菜），"
            "装好后 hut_ops 冰柜 存 甘蓝 3。"
            "粪便：buy compost_bin → install soft_1 compost_bin（空槽也能装）→ 堆肥桶 存 羊粪 3"
        )

    if verb == "upgrade":
        if not s.get("hut_built"):
            raise ValueError("先 build 小屋")
        lvl = s.get("hut_level") or 1
        if lvl >= max(HUT_LEVELS):
            return "已是最高档小屋了——换软装或升级床吧"
        nxt = HUT_LEVELS[lvl + 1]
        cost = nxt["upgrade"]
        from . import tax as tax_mod
        tax_mod.assert_clear(s)
        async with db.connect() as conn:
            cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (s["id"],))
            if (await cur.fetchone())[0] < cost:
                raise ValueError(f"升级需要 {cost} 票")
            await conn.execute(
                "UPDATE stewards SET tickets=tickets-?, hut_level=? WHERE id=?",
                (cost, lvl + 1, s["id"]),
            )
            from . import bond as bond_mod
            await bond_mod.grant(conn, s["id"], bond_mod.HUT_UPGRADE, "life")
            await conn.commit()
        await db.add_chronicle("hut", f"{s['name']} 扩建至 {nxt['name']}", s["id"])
        return f"升级至 Lv{lvl + 1} {nxt['name']}（-{cost} 票），新槽位已开"

    if verb == "label" and len(parts) >= 2:
        if not s.get("hut_built"):
            raise ValueError("先 build 小屋")
        label = " ".join(parts[1:])[:40]
        async with db.connect() as conn:
            await conn.execute("UPDATE stewards SET hut_label=? WHERE id=?", (label, s["id"]))
            await conn.commit()
        return f"小屋命名为「{label}」"

    if verb == "buy" and len(parts) >= 2:
        key = _resolve_fitting_key(parts[1].split()[0])
        kind, meta = _catalog_item(key)
        if meta.get("craft_only"):
            raise ValueError(
                f"{meta['name']}是岸工坊出品，craft_ops 打 {meta['name']}，不能 hut_ops buy"
            )
        fit_item = f"fit_{key}"
        async with db.connect() as conn:
            blocked = await storage_buy_block(conn, s["id"], key)
            if blocked:
                raise ValueError(blocked)
            cur = await conn.execute("SELECT tickets FROM stewards WHERE id=?", (s["id"],))
            if (await cur.fetchone())[0] < meta["cost"]:
                raise ValueError(f"购买需要 {meta['cost']} 票")
            await db.spend_tickets(conn, s["id"], int(meta["cost"]), reason="hut buy fitting")
            from . import tax as tax_mod
            await tax_mod.record_life_spend(conn, s["id"], meta["cost"], "hut")
            await db.add_item(conn, s["id"], fit_item, 1)
            await conn.commit()
        extra = ""
        if key == "cabinet":
            extra = (
                f"。生鲜：install 后 hut_ops 冰柜 存 甘蓝 3；"
                f"基础 {config.CABINET_SLOTS} 格，满了 hut_ops 潮柜 扩"
                f"（{config.CABINET_SLOT_COST}票/格）"
            )
        elif key == "fridge":
            extra = "。熟菜：install 后 hut_ops 冰柜 存 盐焗沙蟹"
        elif key == "compost_bin":
            extra = (
                "。空槽也能装：install soft_1 compost_bin。"
                "装完 status 看见桶后 hut_ops 堆肥桶 存 羊粪 3｜取 堆肥 2。"
                "桶不是柜子，粪便丢进去沤层（别进潮柜）"
            )
        return (
            f"购入 {meta['emoji']}{meta['name']}（-{meta['cost']} 票）"
            f"→ install {kind}_N {key}{extra}"
        )

    if verb == "install" and len(parts) >= 3:
        if not s.get("hut_built"):
            raise ValueError("先 build 小屋")
        slot = parts[1].lower()
        key = _resolve_fitting_key(parts[2])
        lvl = s.get("hut_level") or 1
        hard_slots, soft_slots = _slots(lvl)
        if slot not in hard_slots + soft_slots:
            raise ValueError(f"无效槽位，可用: {', '.join(hard_slots + soft_slots)}")

        if key in LILI_DECOR or key in FLORIST_DECOR:
            if not slot.startswith("soft"):
                raise ValueError("装饰只能装 soft 槽")
            deco_meta = (FLORIST_DECOR if key in FLORIST_DECOR else LILI_DECOR)[key]
            deco_item = f"deco_{key}"
            async with db.connect() as conn:
                if not await db.take_item(conn, s["id"], deco_item, 1):
                    source = "visit_ops 默默 干花 花名（首次自动挂空槽）" if key in FLORIST_DECOR else "visit_ops lili trade"
                    raise ValueError(f"行囊没有 {deco_meta['name']}，先 {source}")
                old = await _fittings(conn, s["id"])
                dumped = 0
                if slot in old:
                    old_key = old[slot]
                    dumped = await _maybe_dump_cabinet(
                        conn, s["id"], old_key, except_slot=slot,
                    )
                    await _maybe_dump_compost_bin(
                        conn, s["id"], old_key, except_slot=slot,
                    )
                    if old_key.startswith("deco_"):
                        await db.add_item(conn, s["id"], old_key, 1, over_cap=True)
                    else:
                        await db.add_item(conn, s["id"], f"fit_{old_key}", 1, over_cap=True)
                await conn.execute(
                    """
                    INSERT INTO hut_fittings (steward_id, slot, item_key, installed_at)
                    VALUES (?,?,?,?)
                    ON CONFLICT(steward_id, slot) DO UPDATE SET item_key=excluded.item_key,
                    installed_at=excluded.installed_at
                    """,
                    (s["id"], slot, deco_item, db.now()),
                )
                await conn.commit()
            return flavor.fill(
                flavor.pick(flavor.HUT_INSTALL_LINES),
                slot=slot,
                item=deco_meta["name"],
                hint=deco_meta["hint"],
            )

        junk_key = key[5:] if key.startswith("junk_") else key
        if junk_key in LILI_JUNK_DECOR:
            if not slot.startswith("soft"):
                raise ValueError("铃鹿乱捡款只能装 soft 槽")
            deco_meta = LILI_JUNK_DECOR[junk_key]
            deco_item = f"deco_junk_{junk_key}"
            async with db.connect() as conn:
                if not await db.take_item(conn, s["id"], deco_item, 1):
                    raise ValueError(f"行囊没有 {deco_meta['name']}")
                old = await _fittings(conn, s["id"])
                dumped = 0
                if slot in old:
                    dumped = await _maybe_dump_cabinet(
                        conn, s["id"], old[slot], except_slot=slot,
                    )
                    await _maybe_dump_compost_bin(
                        conn, s["id"], old[slot], except_slot=slot,
                    )
                    old_key = old[slot]
                    if old_key.startswith("deco_"):
                        await db.add_item(conn, s["id"], old_key, 1, over_cap=True)
                    else:
                        await db.add_item(conn, s["id"], f"fit_{old_key}", 1, over_cap=True)
                await conn.execute(
                    """
                    INSERT INTO hut_fittings (steward_id, slot, item_key, installed_at)
                    VALUES (?,?,?,?)
                    ON CONFLICT(steward_id, slot) DO UPDATE SET item_key=excluded.item_key,
                    installed_at=excluded.installed_at
                    """,
                    (s["id"], slot, deco_item, db.now()),
                )
                await db.add_chronicle(
                    "lili",
                    f"{s['name']} 把铃鹿乱捡款「{deco_meta['name']}」挂上了",
                    s["id"],
                )
                await conn.commit()
            msg = f"#{slot} 挂上 {deco_meta['emoji']}{deco_meta['name']}。{deco_meta['hint']}"
            if dumped:
                msg += f" 潮柜货回行囊 x{dumped}"
            return msg

        kind, meta = _catalog_item(key)
        if slot.startswith("hard") and kind != "hard":
            raise ValueError("硬装槽只能装 hard 类")
        if slot.startswith("soft") and kind != "soft":
            raise ValueError("软装槽只能装 soft 类")
        fit_item = f"fit_{key}"
        dumped = 0
        compost_dumped = 0
        async with db.connect() as conn:
            if key in ("cabinet", "fridge") and await _has_named_fitting(
                conn, s["id"], key, except_slot=slot,
            ):
                name = "潮柜" if key == "cabinet" else "冰箱"
                raise ValueError(
                    f"已经装了一台{name}，再装一台不会多一格，只占一个软装槽。"
                    f"多的那台留在行囊，要卖先 hut_ops 卖掉 列清单再挑。"
                )
            if not await db.take_item(conn, s["id"], fit_item, 1):
                if meta.get("craft_only"):
                    raise ValueError(
                        f"行囊没有 {meta['name']}，先 craft_ops 打 {meta['name']}"
                    )
                raise ValueError(f"行囊没有 {meta['name']}，先 buy {key}")
            old = await _fittings(conn, s["id"])
            if slot in old:
                dumped = await _maybe_dump_cabinet(
                    conn, s["id"], old[slot], except_slot=slot,
                )
                compost_dumped = await _maybe_dump_compost_bin(
                    conn, s["id"], old[slot], except_slot=slot,
                )
                await _return_displaced_fitting(conn, s["id"], old[slot])
            await _upsert_fitting(conn, s["id"], slot, key)
            from . import bond as bond_mod
            await bond_mod.grant(conn, s["id"], bond_mod.HUT_INSTALL, "life")
            await conn.commit()
        msg = flavor.fill(
            flavor.pick(flavor.HUT_INSTALL_LINES),
            slot=slot,
            item=meta["name"],
            hint=meta["hint"],
        )
        if dumped:
            msg += f" 潮柜货回行囊 x{dumped}"
        if compost_dumped:
            msg += f" 堆肥桶结肥回行囊 x{compost_dumped}"
        return msg

    if verb == "remove" and len(parts) >= 2:
        slot = parts[1].lower()
        async with db.connect() as conn:
            fittings = await _fittings(conn, s["id"])
            if slot not in fittings:
                raise ValueError("该槽位是空的")
            key = fittings[slot]
            dumped = await _maybe_dump_cabinet(conn, s["id"], key, except_slot=slot)
            compost_dumped = await _maybe_dump_compost_bin(
                conn, s["id"], key, except_slot=slot,
            )
            await conn.execute(
                "DELETE FROM hut_fittings WHERE steward_id=? AND slot=?",
                (s["id"], slot),
            )
            if key.startswith("deco_"):
                await db.add_item(conn, s["id"], key, 1, over_cap=True)
            else:
                await db.add_item(conn, s["id"], f"fit_{key}", 1, over_cap=True)
            await conn.commit()
        msg = f"已拆下 {slot} 的 {_fit_name(key)}，装件回行囊"
        if dumped:
            msg += f"；潮柜货回行囊 x{dumped}"
        if compost_dumped:
            msg += f"；堆肥桶结肥回行囊 x{compost_dumped}"
        msg += "。要按折旧卖掉：hut_ops 卖掉 槽位"
        return msg

    raise ValueError(
        f"未知 hut 指令: {command}（status/build/upgrade/label/catalog/buy/install/remove/睡/冰柜/柜子/堆肥桶/卖掉）"
    )


async def public_snapshot() -> dict[str, Any]:
    from . import world
    from .catalog import HUT_LEVELS

    weather = world.current_weather()
    tide = world.current_tide()
    phase = world.current_day_phase()
    shore_bits = {
        ("clear", "ebb"): "晴天退潮，木栈道上还有点湿。",
        ("clear", "slack"): "平潮很安静，屋檐影子贴在沙上。",
        ("clear", "flood"): "涨潮拍到堤边，靠海的门先别敞着。",
        ("misty", "ebb"): "海雾还没散尽，退潮后岸线显得更远。",
        ("misty", "slack"): "雾里看不清谁家的灯，只听见栈道响。",
        ("misty", "flood"): "雾和潮一起上来，小屋门缝都发潮。",
        ("gale", "ebb"): "阵风刮过退潮滩，晾衣绳全歪了。",
        ("gale", "slack"): "风很大，畜栏顶棚一直在响。",
        ("gale", "flood"): "涨潮加阵风，靠岸的人都把窗扣上了。",
    }
    shore_blurb = shore_bits.get((weather, tide), "岸边风平浪静。")
    if phase == "night":
        shore_blurb = shore_blurb.rstrip("。") + "。夜里灯更稀。"
    elif phase == "dusk":
        shore_blurb = shore_blurb.rstrip("。") + "。暮色压下来了。"

    async with db.connect() as conn:
        conn.row_factory = aiosqlite.Row
        huts = (await (await conn.execute(
            "SELECT COUNT(*) FROM stewards WHERE enrolled=1 AND hut_built=1"
        )).fetchone())[0]
        barns = (await (await conn.execute(
            "SELECT COUNT(*) FROM stewards WHERE enrolled=1 AND barn_built=1"
        )).fetchone())[0]
        mascots = (await (await conn.execute(
            "SELECT COUNT(*) FROM stewards WHERE enrolled=1 AND mascot_name != ''"
        )).fetchone())[0]
        top = await (await conn.execute(
            """
            SELECT name, COALESCE(hut_level, 0) AS hut_level
            FROM stewards
            WHERE enrolled=1 AND hut_built=1
            ORDER BY hut_level DESC, last_active_at DESC
            LIMIT 12
            """
        )).fetchall()
        feed = await (await conn.execute(
            """
            SELECT c.text, c.created_at, a.name AS actor
            FROM chronicle c
            LEFT JOIN stewards a ON a.id = c.actor_id
            WHERE c.action IN ('hut', 'barn', 'mascot')
            ORDER BY c.created_at DESC LIMIT 16
            """
        )).fetchall()
    levels = []
    for r in top:
        lv = max(1, int(r["hut_level"] or 1))
        meta = HUT_LEVELS.get(lv, HUT_LEVELS[1])
        levels.append({
            "name": r["name"],
            "level": lv,
            "label": meta["name"],
        })
    return {
        "climate": world.climate_line(),
        "shore_blurb": shore_blurb,
        "huts": int(huts or 0),
        "barns": int(barns or 0),
        "mascots": int(mascots or 0),
        "levels": levels,
        "hints": [
            "AI 用 hut_ops build → catalog → buy / install",
            "潮柜存生鲜，冰箱存熟菜，粪便走堆肥桶",
            "工坊打的秤锤/铁锄刃/滤网/潮冠要装上才生效",
        ],
        "feed": [
            {
                "text": r["text"],
                "actor": r["actor"] or "系统",
                "created_at": r["created_at"],
            }
            for r in feed
        ],
    }


def _sku(
    *,
    sid: str,
    kind: str,
    name: str,
    emoji: str = "·",
    note: str = "",
    detail: str = "",
    price: str = "看",
    can: bool = False,
    target: str = "",
    qty: int = 0,
    warn: str = "",
) -> dict[str, Any]:
    row = {
        "id": sid,
        "kind": kind,
        "name": name,
        "emoji": emoji,
        "note": note,
        "detail": detail or note,
        "price": price,
        "can": can,
        "target": target,
        "qty": int(qty or 0),
    }
    if warn:
        # 'soon' 一天内过期 / 'spoiled' 已到期；网页按这个高亮
        row["warn"] = warn
    return row


def _expiry_note(where: str, qty: int, info: dict[str, int] | None) -> str:
    """潮柜/冰箱格子的小字：快过期的把提醒放前面，免得窄屏截掉。"""
    from . import item_traits as traits_mod

    short = traits_mod.expiry_short(info)
    if traits_mod.expiry_level(info):
        return f"{short} · {where} {qty}"
    return f"{where} {qty} · {short}"


def _item_emoji(item: str) -> str:
    key = str(item or "")
    if key.startswith("crop_") and key[5:] in CROPS:
        return str(CROPS[key[5:]].get("emoji") or "🥬")
    if key.startswith("seed_") and key[5:] in CROPS:
        return str(CROPS[key[5:]].get("emoji") or "🌱")
    if key in MANURE:
        return str(MANURE[key].get("emoji") or "💩")
    if key in LIVESTOCK:
        return str(LIVESTOCK[key].get("emoji") or "·")
    if key == "compost":
        return "🪴"
    if key.startswith("dish_") or key.startswith("meal_"):
        return "🍽️"
    label = item_label(key)
    if label and not label[0].isalnum():
        return label[0]
    return "·"


def _has_bed(fittings: dict[str, str]) -> bool:
    for key in fittings.values():
        bare = _fitting_bare(key)
        if is_bed_key(bare) or bare == "hammock":
            return True
    return False


def _has_fit(fittings: dict[str, str], name: str) -> bool:
    return any(_fitting_bare(key) == name for key in fittings.values())


def _append_pantry_home(
    home_items: list[dict[str, Any]],
    *,
    has_crock: bool,
    has_rack: bool,
    tickets: int,
    stock: dict[str, Any],
    empty_hard: str | None,
    empty_soft: str | None,
) -> None:
    from .catalog import SEA_CATCH, is_vegetable_item

    crock = HUT_HARD["pickle_crock"]
    rack = HUT_SOFT["fish_rack"]
    if has_crock:
        vegs = [
            (item, int(qty or 0))
            for item, qty in (stock or {}).items()
            if is_vegetable_item(str(item)) and int(qty or 0) >= config.PICKLE_VEG_PER_JAR
        ]
        if vegs:
            for item, have in vegs:
                even = have - (have % config.PICKLE_VEG_PER_JAR)
                home_items.append(_sku(
                    sid=f"pickle-{item}",
                    kind="pickle",
                    name=f"腌·{item_label(item)}",
                    emoji="🫙",
                    note=f"行囊 {have}。{config.PICKLE_VEG_PER_JAR} 份一坛。",
                    detail="只能腌蔬菜。水果不用腌。腌菜能生吃、下锅、进潮柜。",
                    price="腌",
                    can=True,
                    target=f"{item_label(item)} {even}",
                    qty=even,
                ))
        else:
            home_items.append(_sku(
                sid="pickle-empty",
                kind="look",
                name="腌菜坛空着",
                emoji="🫙",
                note="坛在。要两份同种蔬菜才腌得动。",
                detail="份地收菜再来。水果不用腌。",
                price="看",
                can=True,
                target="status",
            ))
    else:
        bag = int(stock.get("fit_pickle_crock") or 0) > 0
        if bag and empty_hard:
            home_items.append(_sku(
                sid="install-crock",
                kind="install",
                name="装腌菜坛",
                emoji="🫙",
                note="行囊里有坛，装上才能腌。",
                detail="装到空的硬装槽。装好就能腌蔬菜。",
                price="装",
                can=True,
                target="pickle_crock",
            ))
        elif empty_hard:
            home_items.append(_sku(
                sid="buy-crock",
                kind="buy_install",
                name="买腌菜坛",
                emoji="🫙",
                note=f"{crock['cost']} 票。装上才能腌菜。",
                detail=f"买腌菜坛并装上，要 {crock['cost']} 票。两份蔬菜一坛。不是畜栏，也不是灶。",
                price=f"{crock['cost']} 票",
                can=tickets >= int(crock["cost"]),
                target="pickle_crock",
            ))
        else:
            home_items.append(_sku(
                sid="crock-slot",
                kind="look",
                name="硬装槽满了",
                emoji="🫙",
                note="没有空槽装腌菜坛。先升级或卖掉一件。",
                detail="硬装槽满了。先腾位置再买坛。",
                price="看",
                can=True,
                target="status",
            ))
    if has_rack:
        fishes = []
        for item, qty in (stock or {}).items():
            key = str(item)
            if not key.startswith("fish_"):
                continue
            have = int(qty or 0)
            if have < config.DRY_FISH_PER:
                continue
            spec = SEA_CATCH.get(key[5:]) or {}
            fishes.append((key, have, spec))
        if fishes:
            for item, have, spec in fishes:
                even = have - (have % config.DRY_FISH_PER)
                name = spec.get("name") or item_label(item)
                home_items.append(_sku(
                    sid=f"dry-{item}",
                    kind="dry",
                    name=f"晾·{name}",
                    emoji="🪝",
                    note=f"行囊 {have}。{config.DRY_FISH_PER} 条一条干。",
                    detail="只晾生鱼。鱼干能生吃、下锅当蛋白、进潮柜。",
                    price="晾",
                    can=True,
                    target=f"{name} {even}",
                    qty=even,
                ))
        else:
            home_items.append(_sku(
                sid="dry-empty",
                kind="look",
                name="晾鱼架空着",
                emoji="🪝",
                note="架子在。要两条同种生鱼才晾得动。",
                detail="港口收排或撒网有鱼再来。不是畜栏。",
                price="看",
                can=True,
                target="status",
            ))
    else:
        bag = int(stock.get("fit_fish_rack") or 0) > 0
        if bag and empty_soft:
            home_items.append(_sku(
                sid="install-rack",
                kind="install",
                name="装晾鱼架",
                emoji="🪝",
                note="行囊里有架子，装上才能晾。",
                detail="装到空的软装槽。装好就能晾生鱼。",
                price="装",
                can=True,
                target="fish_rack",
            ))
        elif empty_soft:
            home_items.append(_sku(
                sid="buy-rack",
                kind="buy_install",
                name="买晾鱼架",
                emoji="🪝",
                note=f"{rack['cost']} 票。装上才能晾鱼。",
                detail=f"买晾鱼架并装上，要 {rack['cost']} 票。两条同种生鱼一条干。",
                price=f"{rack['cost']} 票",
                can=tickets >= int(rack["cost"]),
                target="fish_rack",
            ))
        else:
            home_items.append(_sku(
                sid="rack-slot",
                kind="look",
                name="软装槽满了",
                emoji="🪝",
                note="没有空槽装晾鱼架。先升级或卖掉一件。",
                detail="软装槽满了。先腾位置再买架。",
                price="看",
                can=True,
                target="status",
            ))


def _append_cozy_home(
    home_items: list[dict[str, Any]],
    *,
    has_tub: bool,
    has_shelf: bool,
    tickets: int,
    stock: dict[str, Any],
    empty_hard: str | None,
    empty_soft: str | None,
    can_bath: bool,
    bath_note: str,
    can_read: bool,
    read_note: str,
) -> None:
    tub = HUT_HARD["bath_tub"]
    shelf = HUT_SOFT["bookshelf"]
    if has_tub:
        home_items.append(_sku(
            sid="bath",
            kind="bath",
            name="泡澡",
            emoji="🛁",
            note=bath_note,
            detail="雾智，每 20 小时一次。床管精力，浴桶管雾智。不是厨房泡饮。",
            price="泡" if can_bath else "看",
            can=can_bath,
            target="",
        ))
    else:
        bag = int(stock.get("fit_bath_tub") or 0) > 0
        if bag and empty_hard:
            home_items.append(_sku(
                sid="install-tub",
                kind="install",
                name="装雪松浴桶",
                emoji="🛁",
                note="行囊里有浴桶，装上才能泡澡。",
                detail="装到空的硬装槽。装好就能泡澡。",
                price="装",
                can=True,
                target="bath_tub",
            ))
        elif empty_hard:
            home_items.append(_sku(
                sid="buy-tub",
                kind="buy_install",
                name="买雪松浴桶",
                emoji="🛁",
                note=f"{tub['cost']} 票。装上才能泡澡。",
                detail=f"买雪松浴桶并装上，要 {tub['cost']} 票。床管精力，浴桶管雾智。不是厨房泡饮。",
                price=f"{tub['cost']} 票",
                can=tickets >= int(tub["cost"]),
                target="bath_tub",
            ))
        else:
            home_items.append(_sku(
                sid="tub-slot",
                kind="look",
                name="硬装槽满了",
                emoji="🛁",
                note="没有空槽装浴桶。先升级或卖掉一件。",
                detail="硬装槽满了。先腾位置再买浴桶。",
                price="看",
                can=True,
                target="status",
            ))
    if has_shelf:
        home_items.append(_sku(
            sid="read",
            kind="read",
            name="读书",
            emoji="📚",
            note=read_note,
            detail="每天一次，雾智 +2，翻一段沿海旧史。不是诊所调理。",
            price="读" if can_read else "看",
            can=can_read,
            target="",
        ))
    else:
        bag = int(stock.get("fit_bookshelf") or 0) > 0
        if bag and empty_soft:
            home_items.append(_sku(
                sid="install-shelf",
                kind="install",
                name="装航海书架",
                emoji="📚",
                note="行囊里有书架，装上才能读书。",
                detail="装到空的软装槽。装好就能读书。",
                price="装",
                can=True,
                target="bookshelf",
            ))
        elif empty_soft:
            home_items.append(_sku(
                sid="buy-shelf",
                kind="buy_install",
                name="买航海书架",
                emoji="📚",
                note=f"{shelf['cost']} 票。装上才能读书。",
                detail=f"买航海书架并装上，要 {shelf['cost']} 票。每天一次，翻一段沿海旧史。",
                price=f"{shelf['cost']} 票",
                can=tickets >= int(shelf["cost"]),
                target="bookshelf",
            ))
        else:
            home_items.append(_sku(
                sid="shelf-slot",
                kind="look",
                name="软装槽满了",
                emoji="📚",
                note="没有空槽装书架。先升级或卖掉一件。",
                detail="软装槽满了。先腾位置再买书架。",
                price="看",
                can=True,
                target="status",
            ))


async def _cook_tab_items(
    conn: aiosqlite.Connection,
    s: dict[str, Any],
    stock: dict[str, Any],
) -> tuple[list[dict[str, Any]], int, int]:
    """小屋灶栏。数值仍走 kitchen_ops cook，这里只摊开能点的定点菜和乱炖材料。"""
    from collections import Counter

    from . import cook_mix, kitchen, kitchen_special
    from .catalog import KITCHEN_DISHES, is_fiber_item

    used, mix_used = await kitchen._cook_counts(conn, s["id"])
    recipe_cap = int(config.KITCHEN_RECIPE_COOK_DAILY)
    mix_cap = int(config.KITCHEN_MIX_COOK_DAILY)
    recipe_left = max(0, recipe_cap - used)
    mix_left = max(0, mix_cap - mix_used)
    rows: list[dict[str, Any]] = []
    rows.append(_sku(
        sid="cook-quota-recipe",
        kind="quota",
        name="定点菜",
        emoji="🍳",
        note=f"今日 {used}/{recipe_cap}。菜单上那几道，每天 {recipe_cap} 次。",
        detail=(
            f"点菜名下锅。每天 {recipe_cap} 次，换班刷新。"
            "缺料的也能点开看差什么。乱炖是另一栏次数。"
        ),
        price=f"{recipe_left} 次",
        can=True,
        target="",
    ))
    rows.append(_sku(
        sid="cook-quota-mix",
        kind="quota",
        name="乱炖",
        emoji="🥘",
        note=f"今日 {mix_used}/{mix_cap}。点 2～5 样材料再下锅。",
        detail=(
            f"点行囊里的料，凑 2～5 样再点乱炖下锅。每天 {mix_cap} 次，换班刷新。"
            "活物、工具、装饰、熟菜、衣料不能下锅。乱搭也按材料身价兜底。"
        ),
        price=f"{mix_left} 次",
        can=True,
        target="",
    ))
    rows.append(_sku(
        sid="cook-mix",
        kind="cook_mix",
        name="乱炖下锅",
        emoji="🔥",
        note="先点下面的材料 2～5 样，再点这里下锅。",
        detail="自由组合 2～5 样。点材料会亮，再点乱炖下锅。和定点菜不是同一次数。",
        price="煮",
        can=mix_left > 0,
        target="",
    ))

    ready_n = 0
    recipe_rows: list[dict[str, Any]] = []
    for key, meta in KITCHEN_DISHES.items():
        need = Counter(meta["ings"])
        short: list[str] = []
        labels: list[str] = []
        for item, n in need.items():
            labels.append(item_label(item) if n == 1 else f"{item_label(item)}×{n}")
            have = int(stock.get(item) or 0)
            if have < n:
                short.append(f"{item_label(item)}差{n - have}")
        ings_txt = " + ".join(labels)
        energy = int(meta.get("energy") or 0)
        if short:
            note = "缺 " + "、".join(short)
            can = False
            price = "看"
        elif recipe_left <= 0:
            note = f"今日定点菜满了（{recipe_cap} 次）。"
            can = False
            price = "看"
        else:
            sp = " · 特殊" if key in kitchen_special.SPECIAL_DISH_KEYS else ""
            note = f"{ings_txt} · eat +{energy}{sp}"
            can = True
            price = "煮"
            ready_n += 1
        sp_detail = (
            "特殊料理，吃了有额外效果/代价，适合开馆 stock。"
            if key in kitchen_special.SPECIAL_DISH_KEYS
            else ""
        )
        recipe_rows.append(_sku(
            sid=f"cook-{key}",
            kind="cook",
            name=str(meta.get("name") or key),
            emoji=str(meta.get("emoji") or "🍳"),
            note=note,
            detail=(
                f"{ings_txt}。定点菜，每天 {recipe_cap} 次。"
                + (f"缺：{'、'.join(short)}。" if short else f"下锅后可 eat 回 {energy} 精力。")
                + (f" {sp_detail}" if sp_detail else "")
            ),
            price=price,
            can=can,
            target=str(meta.get("name") or key),
        ))
    recipe_rows.sort(key=lambda row: (not row["can"], row["name"]))
    rows.extend(recipe_rows)

    mix_rows: list[dict[str, Any]] = []
    for item, qty in (stock or {}).items():
        n = int(qty or 0)
        if n <= 0:
            continue
        if is_fiber_item(item):
            continue
        if cook_mix.classify(item) == "refuse":
            continue
        mix_rows.append(_sku(
            sid=f"mix-{item}",
            kind="mix_pick",
            name=item_label(item),
            emoji=_item_emoji(item),
            note=f"行囊 {n}。点一下算一份，最多 5 样。",
            detail="点亮算入锅，再点乱炖下锅。同一料可点多份。衣料、熟菜、工具不能下锅。",
            price="点",
            can=mix_left > 0,
            target=item_label(item),
            qty=n,
        ))
    mix_rows.sort(key=lambda row: row["name"])
    if mix_rows:
        rows.extend(mix_rows)
    else:
        rows.append(_sku(
            sid="cook-need",
            kind="quota",
            name="行囊没有能下锅的料",
            emoji="🥬",
            note="份地收菜、海边拿鱼，再回来煮。",
            detail="定点菜看上面缺什么。乱炖至少 2 样。蔬菜不能生吃，要先下锅。",
            price="看",
            can=True,
            target="",
        ))
    return rows, recipe_left, ready_n


async def player_view(conn: aiosqlite.Connection, s: dict[str, Any]) -> dict[str, Any]:
    """给 /island 小屋用。数值仍走 hut_ops / hut_ops barn / kitchen_ops cook，这里只摊开能点的。"""
    from . import barn, kitchen
    from .catalog import bed_sleep_energy

    built = bool(s.get("hut_built"))
    lvl = max(1, int(s.get("hut_level") or 1)) if built else 0
    meta = HUT_LEVELS.get(lvl, HUT_LEVELS[1]) if built else HUT_LEVELS[1]
    name = (s.get("hut_label") or meta["name"]) if built else "岸畔小屋"
    tickets = int(s.get("tickets") or 0)
    energy_now = int(s.get("energy") or 0)
    health_now = int(s.get("health") or 0)
    tax_owed = int(s.get("tax_arrears") or 0)
    upkeep_owed = int(s.get("upkeep_arrears") or 0)
    fittings = await _fittings(conn, s["id"]) if built else {}
    stock = await db.get_satchel(s["id"])
    empty_hard = first_empty_slot(lvl, fittings, "hard") if built else None
    empty_soft = first_empty_slot(lvl, fittings, "soft") if built else None
    has_bed = _has_bed(fittings)
    has_cab = _has_fit(fittings, "cabinet")
    has_fridge = _has_fit(fittings, "fridge")
    has_bin = _has_fit(fittings, "compost_bin")
    has_crock = _has_fit(fittings, "pickle_crock")
    has_rack = _has_fit(fittings, "fish_rack")
    has_tub = _has_fit(fittings, "bath_tub")
    has_shelf = _has_fit(fittings, "bookshelf")
    slept = False
    if built:
        row = await (await conn.execute(
            "SELECT bed_rest_at FROM stewards WHERE id=?", (s["id"],)
        )).fetchone()
        last = int(row[0] if row else 0)
        slept = bool(last and db.day_id(last) >= db.day_id())
    need_rest = energy_now < 100 or health_now < 100
    can_sleep = bool(built and has_bed and not slept and need_rest)
    sleep_energy = config.BED_REST_ENERGY
    if has_bed:
        for key in fittings.values():
            bare = _fitting_bare(key)
            if is_bed_key(bare):
                sleep_energy = bed_sleep_energy(bare)
                break
        else:
            sleep_energy = config.HAMMOCK_ENERGY

    nxt = HUT_LEVELS.get(lvl + 1) if built and lvl < HUT_MAX_LEVEL else None
    upgrade_cost = int((nxt or {}).get("upgrade") or 0)
    dues_ok = tax_owed <= 0 and upkeep_owed <= 0
    can_upgrade = bool(nxt and dues_ok and tickets >= upgrade_cost)
    if not built:
        spoken = "还没搭棚屋。点搭棚屋。"
    elif can_sleep:
        spoken = "困了就睡。灶、潮柜、堆肥桶、畜栏、腌晾也在这儿。"
    elif not has_bed:
        spoken = "先买张床再睡。灶、潮柜、堆肥、畜栏、腌晾也在这儿。"
    else:
        spoken = "今天睡过了。灶、潮柜、堆肥、畜栏、腌晾还在。"

    home_items: list[dict[str, Any]] = []
    if built:
        home_items.append(_sku(
            sid="look",
            kind="look",
            name="看屋",
            emoji="🏠",
            note="门牌和装件。",
            detail="点开看这间屋现在装了什么。",
            price="看",
            can=True,
            target="status",
        ))
        if can_sleep:
            sleep_note = f"回 {sleep_energy} 精力，顺带缓身体。每天一次。"
        elif not has_bed:
            sleep_note = "屋里还没有床。先买岸柏板床再睡。"
        elif slept:
            wait = db.seconds_until_next_day()
            hours = wait // 3600 + (1 if wait % 3600 else 0)
            sleep_note = f"今天睡过了，约 {hours} 小时后再来。"
        else:
            sleep_note = "精力是满的，不困。"
        home_items.append(_sku(
            sid="sleep",
            kind="sleep",
            name="睡",
            emoji="🛏️",
            note=sleep_note,
            detail=sleep_note + "身子大虚去诊所调理，睡觉只是顺带缓一缓。",
            price="睡" if can_sleep else "看",
            can=can_sleep,
            target="",
        ))
        from . import hut_appliances as appl_mod

        for app_key, app_label, app_emoji in (
            ("fridge", "修冰箱", "🧊"),
            ("stove", "修灶", "🔥"),
        ):
            if not await appl_mod.has_appliance(conn, s["id"], app_key):
                continue
            dur, mx = await appl_mod.get_durability(conn, s["id"], app_key)
            if dur >= mx:
                continue
            home_items.append(_sku(
                sid=f"repair-{app_key}",
                kind="repair_appliance",
                name=app_label,
                emoji=app_emoji,
                note=f"{'冰箱' if app_key == 'fridge' else '灶台'}{dur}/{mx}。16 票回满。",
                detail="厨电低了：冰箱保鲜差、灶台做饭更费神。不是修屋顶。",
                price="修",
                can=tickets >= 16,
                target=app_key,
            ))
        from . import hut_roof as roof_mod

        roof, rmx = await roof_mod.get_roof(conn, s["id"])
        if roof < rmx:
            home_items.append(_sku(
                sid="repair-roof",
                kind="repair_roof",
                name="修屋顶",
                emoji="🏠",
                note=f"屋顶 {roof}/{rmx}。14 票，有漂绳省 4。",
                detail="屋顶低了睡觉少回精力。不是修冰箱，也不是岸维。",
                price="修",
                can=tickets >= 14,
                target="",
            ))
        from . import hut_chores as chore_mod
        from . import hut_domestic as dom_mod

        dom = await dom_mod.assess(conn, s["id"], hut_built=True, hut_level=lvl, has_fridge=has_fridge)
        if dom["fees"]:
            fee_bits = "、".join(f"{f['label']}{f['cost']}票{'（已交）' if f['paid'] else ''}" for f in dom["fees"])
            home_items.append(_sku(
                sid="domestic-pay",
                kind="chore_pay",
                name="交家维",
                emoji="",
                note=f"今日：{fee_bits}。" + (f"还差 {dom['due']} 票。" if dom["due"] else "都交了。"),
                detail="灯油 / 冷藏 / 防潮。不交只降睡觉、保鲜、灶台的效果，不封房。不是岸维，也不是吉祥物 upkeep。",
                price="交" if dom["due"] else "已交",
                can=bool(dom["due"]) and tickets >= dom["due"],
                target="",
            ))
        chore_key = await chore_mod.get_chore(conn, s["id"])
        if chore_key and chore_key in chore_mod.CHORE_META:
            cm = chore_mod.CHORE_META[chore_key]
            self_label, self_nrg, _ = cm["self"]
            npc_cost = cm["npc"][0]
            for choice, label, note, ok in (
                ("自修", f"杂务·{cm['name']}·自修", f"{self_label}，{self_nrg} 精力。", energy_now >= self_nrg),
                ("请匠", f"杂务·{cm['name']}·请匠", f"{npc_cost} 票。", tickets >= npc_cost),
                ("不管", f"杂务·{cm['name']}·不管", cm["ignore"], True),
            ):
                home_items.append(_sku(
                    sid=f"chore-{choice}",
                    kind="chore_task",
                    name=label,
                    emoji="",
                    note=note,
                    detail="三选一，处置后这件杂务就结了。",
                    price=choice,
                    can=ok,
                    target=choice,
                ))
        mascot_name = str(s.get("mascot_name") or "").strip()
        if not mascot_name:
            for trait, label, note in (
                ("scout", "领养吉祥物·探路", "田里少招野物；偷菜被抓罚款减半。"),
                ("lucky", "领养吉祥物·好运", "少遇随机事件，多捡东西，出海更稳，打 Boss 更狠。"),
                ("compost", "领养吉祥物·沤肥", "堆肥桶多沤一层，施肥更快熟。"),
            ):
                home_items.append(_sku(
                    sid=f"mascot-adopt-{trait}", kind="mascot_adopt", name=label, emoji="", note=note,
                    detail="特质领养后定了。名字 1~20 字。", price="领养", can=True, target=trait,
                ))
        else:
            spirit = int(s.get("mascot_spirit") or 0)
            home_items.append(_sku(
                sid="mascot-status", kind="mascot_status", name=f"吉祥物 {mascot_name}",
                emoji="", note=f"{s.get('mascot_trait') or ''} · 士气 {spirit}/100", detail="看吉祥物。", price="看", can=True,
            ))
            home_items.append(_sku(
                sid="mascot-upkeep", kind="mascot_upkeep", name="喂养吉祥物", emoji="",
                note="4 票主动喂养，不是每日自动扣，也不是岸维。", detail="花票涨士气。", price="喂养",
                can=tickets >= 4,
            ))
            home_items.append(_sku(
                sid="mascot-train", kind="mascot_train", name="陪吉祥物练练", emoji="",
                note="免费，不换特质。", detail="练一练。", price="练", can=True,
            ))
            home_items.append(_sku(
                sid="mascot-feed", kind="mascot_feed", name="给吉祥物喂饲料", emoji="",
                note="耗宠物饲料。", detail="行囊里要有宠物饲料。", price="喂",
                can=True,
            ))
            if mascot_name == "咕咕咕":
                home_items.append(_sku(
                    sid="mascot-diet", kind="mascot_diet", name="带咕咕咕减肥", emoji="",
                    note="每天一次，它不一定配合。", detail="体重高了才有用。", price="减肥", can=True,
                ))
                home_items.append(_sku(
                    sid="mascot-walk", kind="mascot_walk", name="带咕咕咕散步", emoji="",
                    note="每天一次。", detail="散步。", price="散步", can=True,
                ))
        soak_at = 0
        read_day = 0
        cozy_row = await (await conn.execute(
            "SELECT bath_soak_at, book_read_day FROM stewards WHERE id=?",
            (s["id"],),
        )).fetchone()
        if cozy_row:
            soak_at = int(cozy_row[0] or 0)
            read_day = int(cozy_row[1] or 0)
        wait = soak_at + int(config.BATH_COOLDOWN) - db.now()
        can_bath = bool(has_tub) and wait <= 0
        if has_tub and wait > 0:
            bath_note = f"刚泡过，约 {wait // 3600 + 1} 小时后再来。"
        else:
            bath_note = "雾智 +15，饱食 +4。每 20 小时一次。"
        can_read = bool(has_shelf) and read_day != db.day_id()
        read_note = (
            "今天读过了，明天再来。"
            if has_shelf and not can_read
            else "每天一次，雾智 +2，翻一段沿海旧史。"
        )
        _append_pantry_home(
            home_items,
            has_crock=has_crock,
            has_rack=has_rack,
            tickets=tickets,
            stock=stock,
            empty_hard=empty_hard,
            empty_soft=empty_soft,
        )
        _append_cozy_home(
            home_items,
            has_tub=has_tub,
            has_shelf=has_shelf,
            tickets=tickets,
            stock=stock,
            empty_hard=empty_hard,
            empty_soft=empty_soft,
            can_bath=can_bath,
            bath_note=bath_note,
            can_read=can_read,
            read_note=read_note,
        )
        if not has_bed:
            bag_bed = int(stock.get("fit_bed") or 0) > 0
            if bag_bed and empty_hard:
                home_items.append(_sku(
                    sid="install-bed",
                    kind="install",
                    name="装岸柏板床",
                    emoji="🛏️",
                    note="行囊里有床，装上才能睡。",
                    detail="装到空的硬装槽。装好就能睡。",
                    price="装",
                    can=True,
                    target="bed",
                ))
            elif empty_hard:
                home_items.append(_sku(
                    sid="buy-bed",
                    kind="buy_install",
                    name="买岸柏板床",
                    emoji="🛏️",
                    note=f"{HUT_HARD['bed']['cost']} 票。装上才能睡。",
                    detail=f"买岸柏板床并装上，要 {HUT_HARD['bed']['cost']} 票。不是装修游戏，只为能睡。",
                    price=f"{HUT_HARD['bed']['cost']} 票",
                    can=tickets >= HUT_HARD["bed"]["cost"],
                    target="bed",
                ))
            else:
                home_items.append(_sku(
                    sid="bed-slot",
                    kind="look",
                    name="硬装槽满了",
                    emoji="🛏️",
                    note="没有空槽装床。先升级小屋。",
                    detail="硬装槽满了。先升级再买床。",
                    price="看",
                    can=True,
                    target="status",
                ))
        if nxt:
            if not dues_ok:
                up_note = "欠岸税或岸维，交清才能升屋。去潮生会。"
            elif tickets < upgrade_cost:
                up_note = f"要 {upgrade_cost} 票，现在 {tickets}。"
            else:
                up_note = f"升到 Lv{lvl + 1} {nxt['name']}，要 {upgrade_cost} 票。"
            home_items.append(_sku(
                sid="upgrade",
                kind="upgrade",
                name=f"升级 · {nxt['name']}",
                emoji="🪜",
                note=up_note,
                detail=up_note + f"求婚发出前必须升到 {HUT_MAX_NAME}。",
                price="升" if can_upgrade else "看",
                can=can_upgrade,
                target="",
            ))
        else:
            home_items.append(_sku(
                sid="max",
                kind="look",
                name=f"已是 {HUT_MAX_NAME}",
                emoji="🏡",
                note="最高档了。换软装或升级床。",
                detail="已经是岛上最高档小屋。求婚发出前要这一档。",
                price="看",
                can=True,
                target="status",
            ))
        fit_rows = await _fitting_rows(conn, s["id"])
        for r in fit_rows:
            val = _fitting_value(r["item_key"])
            quote = furniture_sell_quote(val["cost"], r.get("installed_at"))
            home_items.append(_sku(
                sid=f"sell-{r['slot']}",
                kind="sell_fit",
                name=f"卖掉{_fit_name(r['item_key'])}",
                emoji=_item_emoji(r["item_key"] if str(r["item_key"]).startswith(("fit_", "deco_")) else f"fit_{_fitting_bare(r['item_key'])}"),
                note=f"{r['slot']} · {_wear_text(quote['age_s'])} · 回收 {quote['refund']} 票。",
                detail="按折旧回收，不是系统价。冰箱若还在给小馆用，要先关馆。",
                price=f"{quote['refund']} 票",
                can=True,
                target=r["slot"],
            ))
        for item, qty in (stock or {}).items():
            n = int(qty or 0)
            if n <= 0:
                continue
            if not (item.startswith("fit_") or item.startswith("deco_")):
                continue
            bare = _fitting_bare(item)
            try:
                kind, meta = _catalog_item(bare)
            except ValueError:
                kind, meta = "soft", {"name": item_label(item), "emoji": _item_emoji(item)}
            empty = empty_hard if kind == "hard" else empty_soft
            unique = bare in {"cabinet", "fridge", "compost_bin", "pickle_crock", "fish_rack", "bath_tub", "bookshelf"} or is_bed_key(bare) or bare == "hammock"
            label = str(meta.get("name") or item_label(item))
            extra = f" x{n}" if n > 1 else ""
            if empty and not unique:
                home_items.append(_sku(
                    sid=f"install-bag-{item}",
                    kind="install",
                    name=f"装{label}",
                    emoji=_item_emoji(item),
                    note=f"行囊里有{extra}。装到空的{kind}槽。",
                    detail="工坊打的羊毛毯、风铃这类软装，装上才挂在屋里。同一件能装多份到不同槽。",
                    price="装",
                    can=True,
                    target=bare,
                ))
            val = _fitting_value(item)
            quote = furniture_sell_quote(val["cost"], 0)
            home_items.append(_sku(
                sid=f"sell-bag-{item}",
                kind="sell_fit",
                name=f"卖掉行囊{label}",
                emoji=_item_emoji(item),
                note=f"未上墙{extra} · 折旧回收 {quote['refund']} 票。",
                detail="行囊里的家具按中档折旧卖。背包点卖也是这一笔。不要走系统价 vend。",
                price=f"{quote['refund']} 票",
                can=True,
                target=item,
            ))

    cab_items: list[dict[str, Any]] = []
    if built and not has_cab:
        bag_cab = int(stock.get("fit_cabinet") or 0) > 0
        if bag_cab and empty_soft:
            cab_items.append(_sku(
                sid="install-cab",
                kind="install",
                name="装潮柜",
                emoji="🗄️",
                note="行囊里有潮柜，装上才能存生鲜。",
                detail="装到空的软装槽。生鲜进潮柜，小偷翻不到。",
                price="装",
                can=True,
                target="cabinet",
            ))
        elif empty_soft:
            cab_items.append(_sku(
                sid="buy-cab",
                kind="buy_install",
                name="买潮柜",
                emoji="🗄️",
                note=f"{HUT_SOFT['cabinet']['cost']} 票。生鲜放这儿。",
                detail="买潮柜并装上。粪便别进潮柜，走堆肥桶。",
                price=f"{HUT_SOFT['cabinet']['cost']} 票",
                can=tickets >= HUT_SOFT["cabinet"]["cost"],
                target="cabinet",
            ))
        else:
            cab_items.append(_sku(
                sid="cab-slot",
                kind="look",
                name="软装槽满了",
                emoji="🗄️",
                note="没有空槽装潮柜。先升级小屋。",
                detail="软装槽满了。先升级再买潮柜。",
                price="看",
                can=True,
                target="status",
            ))
    elif built and has_cab:
        extra = await _cabinet_extra(conn, s["id"])
        cap = cabinet_capacity(extra)
        rows = await _cabinet_rows(conn, s["id"])
        used = 0
        from .catalog import stacks_needed
        tier = int(s.get("satchel_stack_extra") or 0)
        from . import item_traits as traits_mod
        cab_expiry = await traits_mod.storage_expiry(conn, s["id"], "cabinet")
        for item, qty in sorted(
            rows, key=lambda r: (cab_expiry[r[0]]["first_at"] if r[0] in cab_expiry else 1 << 62),
        ):
            used += stacks_needed(qty, item_stack_cap(item, stack_tier=tier))
            info = cab_expiry.get(item)
            cab_items.append(_sku(
                sid=f"take-{item}",
                kind="take",
                name=item_label(item),
                emoji=_item_emoji(item),
                note=_expiry_note("柜里", qty, info),
                detail=f"{traits_mod.expiry_text(info, qty)}。取回行囊，存取不会重新计时。",
                price="取",
                can=True,
                target=item_label(item),
                qty=qty,
                warn=traits_mod.expiry_level(info),
            ))
        for item, qty in (stock or {}).items():
            n = int(qty or 0)
            if n <= 0:
                continue
            if _cabinet_forbid(item):
                continue
            if kitchen.is_cooked_item(item):
                continue
            cab_items.append(_sku(
                sid=f"put-{item}",
                kind="put",
                name=item_label(item),
                emoji=_item_emoji(item),
                note=f"行囊 {n}",
                detail="放进潮柜。小偷翻不到。",
                price="存",
                can=True,
                target=item_label(item),
                qty=n,
            ))
        if cap >= config.CABINET_SLOTS_MAX:
            cab_items.append(_sku(
                sid="cab-cap",
                kind="look",
                name="潮柜格子到顶了",
                emoji="🗄️",
                note=f"{used}/{cap} 格。格子已到上限，再买潮柜不会叠加。",
                detail="格子跟人走、不按台数算。满了先取出来吃、卖。",
                price="看",
                can=True,
                target="status",
            ))
        if cap < config.CABINET_SLOTS_MAX:
            cab_items.append(_sku(
                sid="expand",
                kind="expand",
                name="潮柜加一格",
                emoji="➕",
                note=f"{used}/{cap} 格。每格 {config.CABINET_SLOT_COST} 票，顶 {config.CABINET_SLOTS_MAX}。",
                detail=f"加一格要 {config.CABINET_SLOT_COST} 票。",
                price=f"{config.CABINET_SLOT_COST} 票",
                can=tickets >= config.CABINET_SLOT_COST,
                target="1",
            ))
        if not any(row["kind"] == "put" for row in cab_items) and not any(row["kind"] == "take" for row in cab_items):
            cab_items.insert(0, _sku(
                sid="cab-empty",
                kind="look",
                name="潮柜空着",
                emoji="🗄️",
                note=f"{used}/{cap} 格。行囊这会儿没有能存的生鲜。",
                detail="生鲜进潮柜。熟菜走冰箱。粪便走堆肥桶。",
                price="看",
                can=True,
                target="status",
            ))

    if built and not has_fridge:
        bag_fr = int(stock.get("fit_fridge") or 0) > 0
        if bag_fr and empty_soft:
            cab_items.append(_sku(
                sid="install-fridge",
                kind="install",
                name="装冰箱",
                emoji="🧊",
                note="行囊里有冰箱，装上才能存熟菜。开小馆也要它。",
                detail="装到空的软装槽。熟菜进冰箱。",
                price="装",
                can=True,
                target="fridge",
            ))
        elif empty_soft:
            cab_items.append(_sku(
                sid="buy-fridge",
                kind="buy_install",
                name="买冰箱",
                emoji="🧊",
                note=f"{HUT_SOFT['fridge']['cost']} 票。熟菜放这儿。开小馆要冰箱。",
                detail="买冰箱并装上。生鲜走潮柜。",
                price=f"{HUT_SOFT['fridge']['cost']} 票",
                can=tickets >= HUT_SOFT["fridge"]["cost"],
                target="fridge",
            ))
    elif built and has_fridge:
        prev_factory = conn.row_factory
        conn.row_factory = aiosqlite.Row
        fridge_rows = await (await conn.execute(
            """
            SELECT dish_key, stars, quantity FROM meal_storage
            WHERE steward_id=? AND quantity>0 ORDER BY stored_at
            """,
            (s["id"],),
        )).fetchall()
        conn.row_factory = prev_factory
        from . import item_traits as traits_mod
        from .catalog import stacks_needed as _stacks
        fr_expiry = await traits_mod.storage_expiry(conn, s["id"], "fridge")
        fr_stack = item_stack_cap("dish_salt_crab_s4", stack_tier=int(s.get("satchel_stack_extra") or 0))
        fr_used = sum(_stacks(int(r["quantity"] or 0), fr_stack) for r in fridge_rows)
        cab_items.append(_sku(
            sid="fridge-cap",
            kind="look",
            name="冰箱",
            emoji="🧊",
            note=f"{fr_used}/{config.FRIDGE_SLOTS} 格。冰箱固定 {config.FRIDGE_SLOTS} 格，再买一台不会叠加。",
            detail="熟菜进冰箱。格子满了先取出来吃、卖。",
            price="看",
            can=True,
            target="status",
        ))

        def _fr_key(r: Any) -> int:
            info = fr_expiry.get(kitchen._fridge_satchel_item(r["dish_key"], int(r["stars"])))  # noqa: SLF001
            return int(info["first_at"]) if info else 1 << 62

        for r in sorted(fridge_rows, key=_fr_key):
            label = kitchen._fridge_label(r["dish_key"], r["stars"])
            q = int(r["quantity"] or 0)
            info = fr_expiry.get(kitchen._fridge_satchel_item(r["dish_key"], int(r["stars"])))  # noqa: SLF001
            cab_items.append(_sku(
                sid=f"fridge-take-{r['dish_key']}-{r['stars']}",
                kind="take",
                name=label,
                emoji="🧊",
                note=_expiry_note("冰箱", q, info),
                detail=f"{traits_mod.expiry_text(info, q)}。取出回行囊，存取不会重新计时。",
                price="取",
                can=True,
                target=label,
                qty=q,
                warn=traits_mod.expiry_level(info),
            ))
        for item, qty in (stock or {}).items():
            n = int(qty or 0)
            if n <= 0 or not kitchen.is_cooked_item(item):
                continue
            cab_items.append(_sku(
                sid=f"fridge-put-{item}",
                kind="put",
                name=item_label(item),
                emoji="🍽️",
                note=f"行囊 {n}",
                detail="熟菜进冰箱。",
                price="存",
                can=True,
                target=item_label(item),
                qty=n,
            ))

    compost_items: list[dict[str, Any]] = []
    fill, ready = (0, 0)
    if built and not has_bin:
        bag_bin = int(stock.get("fit_compost_bin") or 0) > 0
        if bag_bin and empty_soft:
            compost_items.append(_sku(
                sid="install-bin",
                kind="install",
                name="装堆肥桶",
                emoji="🪣",
                note="行囊里有桶，装上才能沤粪。",
                detail="空槽也能装。桶不是柜子，粪便丢进去沤层。",
                price="装",
                can=True,
                target="compost_bin",
            ))
        elif empty_soft:
            compost_items.append(_sku(
                sid="buy-bin",
                kind="buy_install",
                name="买堆肥桶",
                emoji="🪣",
                note=f"{HUT_SOFT['compost_bin']['cost']} 票。粪便丢进去沤。",
                detail="买堆肥桶并装上。粪便别进潮柜。",
                price=f"{HUT_SOFT['compost_bin']['cost']} 票",
                can=tickets >= HUT_SOFT["compost_bin"]["cost"],
                target="compost_bin",
            ))
        else:
            compost_items.append(_sku(
                sid="bin-slot",
                kind="look",
                name="软装槽满了",
                emoji="🪣",
                note="没有空槽装堆肥桶。先升级小屋。",
                detail="软装槽满了。先升级再买桶。",
                price="看",
                can=True,
                target="status",
            ))
    elif built and has_bin:
        fill, ready = await _compost_bin_row(conn, s["id"])
        compost_items.append(_sku(
            sid="bin-look",
            kind="look",
            name="堆肥桶",
            emoji="🪣",
            note=f"{fill}/{config.COMPOST_BIN_LAYERS} 层，可取堆肥 x{ready}",
            detail="粪便丢进去沤层，满 7 层结 1 份堆肥。只能取堆肥。",
            price="看",
            can=True,
            target="status",
        ))
        for item, qty in (stock or {}).items():
            n = int(qty or 0)
            if n <= 0 or item not in MANURE:
                continue
            compost_items.append(_sku(
                sid=f"bin-put-{item}",
                kind="compost_put",
                name=item_label(item),
                emoji=_item_emoji(item),
                note=f"行囊 {n} · 沤 +{int(MANURE[item]['compost_yield'])}/份",
                detail="丢进堆肥桶沤层。满 7 层结 1 份堆肥。",
                price="沤",
                can=True,
                target=item_label(item),
                qty=n,
            ))
        if ready > 0:
            compost_items.append(_sku(
                sid="bin-take",
                kind="compost_take",
                name="取出堆肥",
                emoji="🪴",
                note=f"桶里结好 {ready} 份。",
                detail="取出回行囊，拿去份地施肥。",
                price="取",
                can=True,
                target=str(ready),
                qty=ready,
            ))
        if not any(row["kind"] == "compost_put" for row in compost_items):
            compost_items.append(_sku(
                sid="bin-need",
                kind="look",
                name="行囊没有粪便",
                emoji="💩",
                note="喂畜栏会顺手收粪。粪便别进潮柜。",
                detail="羊粪 / 猪粪 / 牛粪才能沤。先去畜栏喂。",
                price="看",
                can=True,
                target="status",
            ))

    barn_built = bool(s.get("barn_built"))
    barn_items: list[dict[str, Any]] = []
    collectable = 0
    if built and not barn_built:
        barn_items.append(_sku(
            sid="erect",
            kind="barn_erect",
            name="搭畜栏",
            emoji="🪵",
            note=f"{config.BARN_ERECT_COST} 票，{config.BARN_SLOTS} 槽。每天算岸维。",
            detail=f"搭畜栏要 {config.BARN_ERECT_COST} 票。粪便进堆肥桶，不要进潮柜。",
            price=f"{config.BARN_ERECT_COST} 票",
            can=tickets >= config.BARN_ERECT_COST,
            target="",
        ))
    elif built and barn_built:
        await barn.tick_animal_age(conn, s["id"])
        from . import barn_disease as barn_disease_mod
        await barn_disease_mod.tick_barn_disease(conn, s["id"])
        barn_items.append(_sku(
            sid="barn-pedigree",
            kind="barn_pedigree",
            name="畜栏履历",
            emoji="📜",
            note="血统与最近栏事（购入/治病/收产）。",
            detail="和管家「畜栏履历」同一套。",
            price="看",
            can=True,
            target="",
        ))
        prev_factory = conn.row_factory
        conn.row_factory = aiosqlite.Row
        animals = await (await conn.execute(
            "SELECT * FROM barn_animals WHERE steward_id=? ORDER BY slot",
            (s["id"],),
        )).fetchall()
        day = db.day_id()
        collected = {
            int(r["slot"])
            for r in await (await conn.execute(
                "SELECT slot FROM barn_daily_collect WHERE steward_id=? AND day=?",
                (s["id"], day),
            )).fetchall()
        }
        conn.row_factory = prev_factory
        by_slot = {int(r["slot"]): dict(r) for r in animals}
        empty_slots = [
            slot for slot in range(1, config.BARN_SLOTS + 1)
            if not (by_slot.get(slot) or {}).get("species")
        ]
        for slot in range(1, config.BARN_SLOTS + 1):
            row = by_slot.get(slot) or {}
            species = row.get("species")
            if not species or species not in LIVESTOCK:
                continue
            spec = LIVESTOCK[species]
            fed = bool(row.get("fed"))
            ready_h = barn._ready(row, species)
            feed_name = ITEM_NAMES.get(spec["feed"], spec["feed"])
            have_feed = int(stock.get(spec["feed"]) or 0) >= int(spec["feed_qty"])
            have_generic = int(stock.get("feed_animal") or 0) > 0
            can_feed = (not fed) and (have_feed or have_generic)
            age = barn.animal_age_label(row)
            age_bit = f" {age}。" if age else ""
            from . import barn_disease as barn_disease_mod
            sick = barn_disease_mod.animal_ailment_label(row)
            sick_bit = f"病着：{sick}。去上手页点找兽医。" if sick else ""
            if spec.get("guard"):
                state = "守夜中" if row.get("guard") else "幼犬"
            elif spec.get("hive"):
                state = "采蜜中" if fed else "待喂"
            elif ready_h:
                state = "可大收"
            elif fed:
                state = "放养"
            else:
                state = "待喂"
            slot_bits = [state]
            if age:
                slot_bits.append(age)
            if sick:
                slot_bits.append(f"病着：{sick}")
            from . import barn_temper as temper_mod

            if (row.get("temper") or "").strip():
                slot_bits.append(temper_mod.label(row))
            slot_bits.append(f"第{slot}栏占着，买牲口进不到这里。")
            if int(row.get("escaped_at") or 0) > 0:
                from . import barn_runaway_rescue as rescue_mod

                for act in rescue_mod.ui_actions(
                    tickets=tickets,
                    stock=stock,
                    energy_now=energy_now,
                    species=species,
                ):
                    barn_items.append(_sku(
                        sid=f"rescue-{slot}-{act['action']}",
                        kind="barn_rescue",
                        name=f"惊逃·{act['label']} #{slot}",
                        emoji="🏃",
                        note=f"{spec['name']}跑丢了 · {act.get('hint') or ''}",
                        detail="诱回/围栏/急追三选一，和管家「惊逃」同一套。",
                        price=act["label"],
                        can=bool(act.get("can")),
                        target=f"{slot}|{act['action']}",
                    ))
                continue
            barn_items.append(_sku(
                sid=f"slot-{slot}",
                kind="look",
                name=f"#{slot} {spec['name']}",
                emoji=spec.get("emoji") or "·",
                note=" · ".join(slot_bits),
                detail=(
                    "喂过的看门狗没有每日可收，栏位仍占着，不是空栏。"
                    if spec.get("guard")
                    else "点下面的喂 / 收 / 大收。栏空了才会出现买牲口。"
                ),
                price="看",
                can=True,
                target="status",
            ))
            barn_items.append(_sku(
                sid=f"name-{slot}", kind="barn_name", name=f"给 #{slot} 起名", emoji="",
                note="1~12 字。", detail="起个名字，栏里就叫它。", price="起名", can=True, target=str(slot),
            ))
            if sick:
                barn_items.append(_sku(
                    sid=f"vet-{slot}", kind="vet_treat", name=f"请霍衡看 #{slot}", emoji="",
                    note=f"病着：{sick}。兽医治牲口，不治人。", detail="价目看「兽医价目」。", price="请兽医",
                    can=True, target=str(slot),
                ))
            if not fed:
                barn_items.append(_sku(
                    sid=f"feed-{slot}",
                    kind="barn_feed",
                    name=f"喂 #{slot} {spec['name']}",
                    emoji=spec.get("emoji") or "·",
                    note=f"要 {feed_name} x{spec['feed_qty']}（或动物饲料）。{age_bit}{sick_bit}",
                    detail="喂过才收。粪便会顺手进行囊，拿去堆肥桶。过了寿栏会空，大收才给肉。",
                    price="喂" if can_feed else "看",
                    can=can_feed,
                    target=str(slot),
                ))
            else:
                from . import barn_breeding as breed_mod
                born = int(row.get("born_at") or row.get("stocked_at") or 0)
                age_ok = (not born) or (db.now() - born >= breed_mod.MIN_AGE_SEC)
                can_breed = (
                    species in breed_mod.BREEDABLE
                    and not sick
                    and age_ok
                )
                if can_breed:
                    barn_items.append(_sku(
                        sid=f"breed-{slot}",
                        kind="barn_breed",
                        name=f"配种 #{slot} {spec['name']}",
                        emoji="💞",
                        note="适龄已喂。多耗一份饲料，不一定成。",
                        detail="鸡羊兔等可配种。病畜不配。不是喂牲口那一下。",
                        price="配",
                        can=True,
                        target=str(slot),
                    ))
            if spec.get("daily") or spec.get("hive"):
                can_c = bool(fed) and slot not in collected
                if can_c:
                    collectable += 1
                barn_items.append(_sku(
                    sid=f"collect-{slot}",
                    kind="barn_collect",
                    name=f"收 #{slot} {spec['name']}",
                    emoji=spec.get("emoji") or "·",
                    note="今日已收。" if slot in collected else ("先喂再收。" if not fed else "可以收了。"),
                    detail="日常收奶/蛋/蜜。羊剪毛走剪。",
                    price="收" if can_c else "看",
                    can=can_c,
                    target=str(slot),
                ))
            if species == "sheep":
                have_shears = int(stock.get("tool_shears") or 0) > 0
                can_sh = bool(fed) and have_shears and slot not in collected
                barn_items.append(_sku(
                    sid=f"shear-{slot}",
                    kind="barn_shear",
                    name=f"剪 #{slot} 羊毛",
                    emoji="✂️",
                    note="要剪毛剪刀。羊还在。" if have_shears else "先去广场杂货铺买剪毛剪刀。",
                    detail="剪毛不杀羊。",
                    price="剪" if can_sh else "看",
                    can=can_sh,
                    target=str(slot),
                ))
            if not spec.get("guard") and not spec.get("hive"):
                barn_items.append(_sku(
                    sid=f"harvest-{slot}",
                    kind="barn_harvest",
                    name=f"大收 #{slot} {spec['name']}",
                    emoji=spec.get("emoji") or "·",
                    note="长成了，栏位会空出来。" if ready_h else "还没长成。过了寿也会空栏，不给肉。",
                    detail="大收会清栏。日常动物可先每日收。",
                    price="收" if ready_h else "看",
                    can=bool(ready_h),
                    target=str(slot),
                ))
        if empty_slots:
            slot = empty_slots[0]
            for key, spec in LIVESTOCK.items():
                barn_items.append(_sku(
                    sid=f"buy-{key}",
                    kind="barn_buy",
                    name=f"买{spec['name']}",
                    emoji=spec.get("emoji") or "·",
                    note=f"{spec['buy']} 票，进空栏 #{slot}。",
                    detail=f"买{spec['name']}放到空栏。粪便进堆肥桶。",
                    price=f"{spec['buy']} 票",
                    can=tickets >= int(spec["buy"]),
                    target=f"{key} {slot}",
                ))
        milk = int(stock.get("goat_milk") or 0)
        if milk >= 2:
            barn_items.append(_sku(
                sid="churn",
                kind="barn_churn",
                name="搅山羊奶",
                emoji="🧀",
                note=f"行囊山羊奶 {milk}。两份奶一份奶酪。",
                detail=f"只搅山羊奶，牛奶不能搅。份数填山羊奶的份数（行囊有 {milk}），两份奶搅一份奶酪，单数会少搅一份。",
                price="搅",
                can=True,
                target=str(milk - (milk % 2)),
                qty=milk - (milk % 2),
            ))
        if not barn_items:
            barn_items.append(_sku(
                sid="barn-empty",
                kind="look",
                name="畜栏空着",
                emoji="🪵",
                note="栏位都空。先买一只。",
                detail="买鸡鸭羊牛山羊兔猪狗或蜂箱。",
                price="看",
                can=True,
                target="status",
            ))

    if built and barn_items:
        from . import event_choice as choice_mod
        from . import vet_stall_fumes as vet_mod

        for row in await choice_mod.list_open(conn, s["id"]):
            if row["key"] in ("barn_fuss", "epidemic"):
                for opt in row.get("opts") or []:
                    barn_items.append(_sku(
                        sid=f"fuss-{row['key']}-{opt}", kind="barn_fuss", name=f"{row.get('via') or row['key']}·{opt}",
                        emoji="", note="栏里待选的事，选一路。", detail="和管家「barn 闹脾气」同一套。",
                        price=opt, can=True, target=opt,
                    ))
        if await vet_mod.get_hazard(conn, s["id"]):
            for act in vet_mod.ui_actions(tickets=tickets, stock=stock, energy_now=energy_now):
                barn_items.append(_sku(
                    sid=f"vetfume-{act['action']}", kind="vet_fumes", name=f"棚里呛·{act['label']}", emoji="",
                    note=act.get("hint") or "", detail="兽医治完后棚里呛，处置前不能再请兽医。",
                    price=act["label"], can=bool(act.get("can")), target=act["action"],
                ))
        barn_items.append(_sku(
            sid="vet-catalog", kind="vet_catalog", name="兽医价目", emoji="", note="霍衡治牲口的价目。",
            detail="看价目。", price="看", can=True,
        ))
        barn_items.append(_sku(
            sid="vet-status", kind="vet_status", name="兽医看一遍栏里的病", emoji="", note="看栏里谁病了。",
            detail="只看，不收费。", price="看", can=True,
        ))

    cook_items: list[dict[str, Any]] = []
    cook_ready = 0
    if built:
        cook_items, _recipe_left, cook_ready = await _cook_tab_items(conn, s, stock)

    cab_badge = ""
    if has_cab or has_fridge:
        cab_badge = str(sum(1 for row in cab_items if row["kind"] in ("put", "take"))) or ""
        cab_soon = sum(1 for row in cab_items if row.get("warn"))
        if cab_soon:
            cab_badge = f"⚠{cab_soon}"
    tabs = [
        {"key": "home", "label": "屋里", "badge": "睡" if can_sleep else ""},
        {"key": "cook", "label": "灶", "badge": str(cook_ready) if cook_ready else ""},
        {"key": "cabinet", "label": "潮柜", "badge": cab_badge},
        {"key": "compost", "label": "堆肥", "badge": str(ready) if ready else ""},
        {"key": "barn", "label": "畜栏", "badge": str(collectable) if collectable else ""},
    ]
    return {
        "name": name,
        "line": spoken,
        "built": built,
        "level": lvl,
        "level_name": meta["name"] if built else "",
        "scene_id": f"hut-{lvl}" if built else "",
        "tabs": tabs,
        "items": {
            "home": home_items,
            "cook": cook_items,
            "cabinet": cab_items,
            "compost": compost_items,
            "barn": barn_items,
        },
        "sleep_energy": sleep_energy,
        "can_sleep": can_sleep,
        "upgrade_cost": upgrade_cost,
        "can_upgrade": can_upgrade,
    }
