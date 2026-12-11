"""厨房 — 星级料理、吃饭回精力、冰箱保鲜。"""

from __future__ import annotations

import random
import re
from typing import Any

import aiosqlite

from . import config, db, energy, flavor, social, survival, upkeep
from .inputs import parse_positive_int
from . import vend as vend_mod
from .catalog import (
    HEARTH_RECIPES,
    ITEM_NAMES,
    ITEM_PRICES,
    KITCHEN_DISHES,
    dish_display_name,
    dish_energy,
    dish_ingredient_cost,
    dish_item,
    dish_sell_price,
    is_fiber_item,
    is_fruit_item,
    is_vegetable_item,
    item_label,
    parse_mix_item,
    register_mix_item,
    resolve_item_key,
    suggested_price,
    unknown_item_message,
    is_raw_meat,
    item_stack_cap,
)
from .game import require_steward

EAT_RULES = (
    "eat 可吃：熟菜 dish_/meal_（回精力大头）；水果可生吃但只回一点、连吃会营养不良；"
    "生鱼/野薄荷生吃安全；蔬菜不能生吃（cook/brew 下锅）；潮棉/岸麻/漂布是衣料，去衣泊坊 cloth_ops 委托，别下锅；"
    "只有生肉 meat_* 可能感染。"
)


def _day_id() -> int:
    return db.day_id()


async def _ate_raw_fruit(conn: aiosqlite.Connection, steward_id: int) -> str | None:
    """生吃一口水果：连击 +1；攒够阈值落营养不良，连击清零重新数。"""
    cur = await conn.execute(
        "SELECT fruit_streak FROM stewards WHERE id=?", (steward_id,)
    )
    row = await cur.fetchone()
    streak = int(row[0] if row else 0) + 1
    await conn.execute(
        "UPDATE stewards SET fruit_streak=? WHERE id=?", (streak, steward_id)
    )
    if streak < config.FRUIT_EAT_STREAK_LIMIT:
        left = config.FRUIT_EAT_STREAK_LIMIT - streak
        return (
            f"水果当零嘴（连吃第 {streak} 口）。再连吃 {left} 口要营养不良——"
            "吃顿熟菜就清零。"
        )
    await conn.execute(
        "UPDATE stewards SET fruit_streak=0 WHERE id=?", (steward_id,)
    )
    from . import health as health_mod
    line = await health_mod.inflict(conn, steward_id, "malnutrition", source="fruit")
    tip = "吃熟菜（dish_/meal_）能压下去，visit_ops clinic treat 营养不良 也能治。"
    return f"{line}\n{tip}" if line else tip


async def ate_cooked_meal(conn: aiosqlite.Connection, steward_id: int) -> str | None:
    """熟菜下肚：水果连击清零；营养不良吃熟菜压一档，一档一档吃好。"""
    await conn.execute(
        "UPDATE stewards SET fruit_streak=0 WHERE id=?", (steward_id,)
    )
    cur = await conn.execute(
        "SELECT stage FROM steward_ailments WHERE steward_id=? AND ailment_key='malnutrition'",
        (steward_id,),
    )
    row = await cur.fetchone()
    if not row:
        return None
    stage = int(row[0] or 2)
    if stage <= 1:
        await conn.execute(
            "DELETE FROM steward_ailments WHERE steward_id=? AND ailment_key='malnutrition'",
            (steward_id,),
        )
        await conn.execute(
            "UPDATE stewards SET health=MIN(100, health+6) WHERE id=?",
            (steward_id,),
        )
        return "热乎饭下肚，🥗营养不良好利索了（身体 +6）。别再拿水果当饭。"
    await conn.execute(
        """
        UPDATE steward_ailments SET stage=1, last_treat_at=0
        WHERE steward_id=? AND ailment_key='malnutrition'
        """,
        (steward_id,),
    )
    return "热乎饭把营养不良压下一档。再吃一顿熟菜就利索了（或 visit_ops clinic treat 营养不良）。"


def _roll_stars(
    steward: dict[str, Any],
    dish_key: str,
    *,
    quality_bonus: int = 0,
) -> int:
    meta = KITCHEN_DISHES[dish_key]
    base = 3
    if steward.get("hut_built") and steward.get("hut_level", 0) >= 2:
        base += 1
    if "seasoning" in str(meta.get("tags", [])) or any(
        ing.startswith("crop_garlic") or ing.startswith("crop_chili") or ing.startswith("crop_ginger")
        for ing in meta["ings"]
    ):
        base += random.randint(0, 1)
    base += quality_bonus
    if random.random() < 0.08:
        base += 1
    if random.random() < 0.03:
        base += 1
    return max(1, min(5, base))


async def _has_fridge(conn: aiosqlite.Connection, steward_id: int) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM hut_fittings WHERE steward_id=? AND item_key='fridge'",
        (steward_id,),
    )
    return await cur.fetchone() is not None


def is_cooked_item(item: str) -> bool:
    return item.startswith("dish_") or item.startswith("meal_")


def _meal_core_name(label: str) -> str:
    """熟菜展示名去掉 emoji 前缀和星级后缀，便于「手打一锅」对上「🦐手打一锅★★★★」。"""
    text = (label or "").strip().rstrip("★☆*").strip()
    m = re.search(r"[\u4e00-\u9fff].*", text)
    return m.group(0).rstrip("★☆*").strip() if m else text


def meal_token_matches_label(token: str, label: str) -> bool:
    raw = (token or "").strip()
    if not raw:
        return False
    bare = raw.rstrip("★☆*").strip()
    label_bare = (label or "").strip().rstrip("★☆*").strip()
    if raw == label or bare == label_bare:
        return True
    tc, lc = _meal_core_name(bare), _meal_core_name(label_bare)
    return bool(tc and lc and tc == lc)


def _has_star_suffix(item: str) -> bool:
    if "_s" not in item:
        return False
    _, star = item.rsplit("_s", 1)
    return star.isdigit() and 1 <= int(star) <= 5


def _resolve_cooked_token(token: str) -> str | None:
    raw = (token or "").strip()
    if not raw:
        return None
    if is_cooked_item(raw):
        return raw
    resolved = resolve_item_key(raw)
    if resolved and is_cooked_item(resolved):
        return resolved
    from . import cook_mix
    dish = cook_mix.resolve_dish_key(raw.rstrip("★☆*"))
    if dish:
        return f"dish_{dish}"
    bare = raw.rstrip("★☆*").strip()
    fuzzy: list[str] = []
    for item, name in ITEM_NAMES.items():
        if is_cooked_item(item) and meal_token_matches_label(raw, name):
            fuzzy.append(item)
    if len(fuzzy) == 1:
        return fuzzy[0]
    return resolved


def _fridge_parts(item: str) -> tuple[str, int]:
    mix = parse_mix_item(item)
    if mix:
        grade, tier, sig, stars = mix
        return f"mix_{grade}{tier}_{sig}", stars
    if item.startswith("meal_"):
        return item, 3
    if item.startswith("dish_"):
        if _has_star_suffix(item):
            base, star_s = item.rsplit("_s", 1)
            return base.replace("dish_", "", 1), int(star_s)
        return item.replace("dish_", "", 1), 3
    raise ValueError("冰箱只收熟菜")


def _fridge_satchel_item(dish_key: str, stars: int) -> str:
    if dish_key.startswith("meal_"):
        return dish_key
    return dish_item(dish_key, stars)


def _fridge_label(dish_key: str, stars: int) -> str:
    if dish_key.startswith("meal_"):
        return item_label(dish_key)
    try:
        return dish_display_name(dish_key, stars)
    except KeyError:
        return item_label(_fridge_satchel_item(dish_key, stars))


async def _pick_cooked_satchel(
    conn: aiosqlite.Connection, steward_id: int, token: str
) -> str:
    resolved = _resolve_cooked_token(token) or token
    cur = await conn.execute(
        "SELECT quantity FROM satchel WHERE steward_id=? AND item=? AND quantity>0",
        (steward_id, resolved),
    )
    if await cur.fetchone():
        return resolved
    if resolved.startswith("dish_") and not _has_star_suffix(resolved):
        cur = await conn.execute(
            """
            SELECT item FROM satchel
            WHERE steward_id=? AND quantity>0 AND item LIKE ?
            ORDER BY item DESC
            """,
            (steward_id, resolved + "_s%"),
        )
        for (item,) in await cur.fetchall():
            if item.startswith(resolved + "_s") and _has_star_suffix(item):
                return item
    cur = await conn.execute(
        """
        SELECT item FROM satchel
        WHERE steward_id=? AND quantity>0
          AND (item LIKE 'dish_%' OR item LIKE 'meal_%')
        """,
        (steward_id,),
    )
    label_hits: list[str] = []
    for (item,) in await cur.fetchall():
        if meal_token_matches_label(token, item_label(item)):
            label_hits.append(item)
    if len(label_hits) == 1:
        return label_hits[0]
    if len(label_hits) > 1:
        shown = "、".join(item_label(i) for i in label_hits[:3])
        raise ValueError(f"行囊里有多道类似熟菜（{shown}），请写全名或英文 id")
    raise ValueError("行囊里没有这道菜")


def _fridge_need_msg() -> str:
    return (
        "熟菜放冰箱。先 hut_ops buy fridge → install soft_N fridge，"
        "再 hut_ops 冰柜 存 菜名。kitchen_ops store 也能存。"
    )


async def fridge_status_text(s: dict[str, Any]) -> str:
    from .catalog import format_stack_qty, stacks_needed

    tier = int(s.get("satchel_stack_extra") or 0)
    stack_cap = item_stack_cap("dish_salt_crab_s4", stack_tier=tier)
    from . import item_traits as traits_mod

    async with db.connect() as conn:
        installed = await _has_fridge(conn, s["id"])
        spoiled = await traits_mod.purge_storage(conn, s["id"], "fridge") if installed else []
        await conn.commit()
        expiry = await traits_mod.storage_expiry(conn, s["id"], "fridge") if installed else {}
        conn.row_factory = aiosqlite.Row
        rows = await (await conn.execute(
            """
            SELECT dish_key, stars, quantity, stored_at FROM meal_storage
            WHERE steward_id=? ORDER BY stored_at
            """,
            (s["id"],),
        )).fetchall()
    spoil_line = ("变质丢弃：" + "；".join(spoiled) + "\n") if spoiled else ""
    if not installed:
        return (
            "冰箱：未装 — hut_ops buy fridge → install soft_N fridge。"
            "熟菜用 hut_ops 冰柜 存 盐焗沙蟹"
        )
    if not rows:
        return spoil_line + (
            f"冰箱空（{config.FRIDGE_SLOTS} 格；每组最多 {stack_cap}，同种可占多组）。"
            "hut_ops 冰柜 存 盐焗沙蟹 · kitchen_ops store 菜名"
        )
    used = sum(stacks_needed(int(r["quantity"] or 0), stack_cap) for r in rows)
    lines = [f"{spoil_line}冰箱 {used}/{config.FRIDGE_SLOTS} 格（每组最多 {stack_cap}，同种可多组）:"]
    soon = 0
    for r in rows:
        q = int(r["quantity"] or 0)
        info = expiry.get(_fridge_satchel_item(r["dish_key"], int(r["stars"])))
        if traits_mod.expiry_level(info):
            soon += 1
        lines.append(
            f"  {_fridge_label(r['dish_key'], r['stars'])} {format_stack_qty(q, stack_cap)}"
            f" · {traits_mod.expiry_text(info, q)}"
        )
    if soon:
        lines.append(f"⚠ {soon} 样一天内过期，先吃先卖：hut_ops 冰柜 快过期")
    lines.append("取：hut_ops 冰柜 取 菜名 · kitchen_ops take 菜名")
    return "\n".join(lines)


async def fridge_put(s: dict[str, Any], token: str, qty: int = 1) -> str:
    from .catalog import stacks_needed

    qty = max(1, int(qty))
    tier = int(s.get("satchel_stack_extra") or 0)
    async with db.connect() as conn:
        if not await _has_fridge(conn, s["id"]):
            raise ValueError(_fridge_need_msg())
        try:
            item = await _pick_cooked_satchel(conn, s["id"], token)
        except ValueError:
            raise ValueError(
                f"{token} 不是熟菜。生鲜请 hut_ops 冰柜 存（进潮柜）；熟菜才进冰箱。"
            ) from None
        if not is_cooked_item(item):
            raise ValueError(
                f"{token} 不是熟菜。生鲜请 hut_ops 冰柜 存（进潮柜）；熟菜才进冰箱。"
            )
        cur = await conn.execute(
            "SELECT quantity FROM satchel WHERE steward_id=? AND item=?",
            (s["id"], item),
        )
        row = await cur.fetchone()
        have = row[0] if row else 0
        if have < qty:
            raise ValueError("行囊里没有这么多熟菜")
        dish_key, stars = _fridge_parts(item)
        stack_cap = item_stack_cap(item, stack_tier=tier)
        cur = await conn.execute(
            """
            SELECT id, quantity FROM meal_storage
            WHERE steward_id=? AND dish_key=? AND stars=?
            ORDER BY id LIMIT 1
            """,
            (s["id"], dish_key, stars),
        )
        existing = await cur.fetchone()
        all_rows = await (await conn.execute(
            "SELECT quantity FROM meal_storage WHERE steward_id=?",
            (s["id"],),
        )).fetchall()
        used = sum(stacks_needed(int(r[0] or 0), stack_cap) for r in all_rows)
        stacked = int(existing[1] or 0) if existing else 0
        used -= stacks_needed(stacked, stack_cap)
        need = stacks_needed(stacked + qty, stack_cap)
        if used + need > config.FRIDGE_SLOTS:
            raise ValueError(
                f"冰箱满了或再存会超过 {config.FRIDGE_SLOTS} 格"
                f"（每组最多 {stack_cap}，同种可占多组；已用约 {used + stacks_needed(stacked, stack_cap)} 格）。"
                f"先 eat / 取走一些，或 tote_ops 扩栈 让每组更厚。"
            )
        if not await db.take_item(conn, s["id"], item, qty, settle_traits=False):
            raise ValueError("行囊里没有这么多熟菜")
        from . import item_traits as traits_mod
        await traits_mod.store_into(conn, s["id"], item, qty, "fridge")
        if existing:
            await conn.execute(
                "UPDATE meal_storage SET quantity=quantity+? WHERE id=?",
                (qty, existing[0]),
            )
        else:
            await conn.execute(
                """
                INSERT INTO meal_storage (steward_id, dish_key, stars, quantity, stored_at)
                VALUES (?,?,?,?,?)
                """,
                (s["id"], dish_key, stars, qty, db.now()),
            )
        from . import hut_appliances as appl_mod

        await appl_mod.wear_fridge(conn, s["id"])
        await conn.commit()
    return f"入冰箱 {_fridge_label(dish_key, stars)} x{qty}"


def _fridge_row_matches(row: dict[str, Any], token: str) -> bool:
    dish_key = row["dish_key"]
    stars = int(row["stars"])
    item = _fridge_satchel_item(dish_key, stars)
    raw = (token or "").strip()
    if meal_token_matches_label(raw, _fridge_label(dish_key, stars)):
        return True
    bare = raw.rstrip("★☆*")
    needles: set[str] = {raw, bare}
    resolved = _resolve_cooked_token(raw)
    if resolved:
        needles.add(resolved)
        if resolved.startswith("dish_"):
            needles.add(resolved.replace("dish_", "", 1))
            if _has_star_suffix(resolved):
                needles.add(resolved.rsplit("_s", 1)[0].replace("dish_", "", 1))
    from . import cook_mix
    dish = cook_mix.resolve_dish_key(bare)
    if dish:
        needles.add(dish)
        needles.add(f"dish_{dish}")
        if dish == dish_key:
            return True
    haystack = {
        item,
        dish_key,
        f"{dish_key}_s{stars}",
        f"dish_{dish_key}",
        f"dish_{dish_key}_s{stars}",
    }
    return bool(needles & haystack)


async def fridge_take(s: dict[str, Any], token: str, qty: int = 1) -> str:
    qty = max(1, int(qty))
    from . import item_traits as traits_mod

    async with db.connect() as conn:
        spoiled = await traits_mod.purge_storage(conn, s["id"], "fridge")
        await conn.commit()
        conn.row_factory = aiosqlite.Row
        rows = [dict(r) for r in await (await conn.execute(
            "SELECT * FROM meal_storage WHERE steward_id=? ORDER BY stored_at",
            (s["id"],),
        )).fetchall()]
        picked = None
        for r in rows:
            if _fridge_row_matches(r, token):
                picked = r
                break
        spoil_note = ("\n变质丢弃：" + "；".join(spoiled)) if spoiled else ""
        if not picked:
            raise ValueError(f"冰箱里没有这道菜{spoil_note}")
        have = int(picked["quantity"] or 1)
        if have < qty:
            raise ValueError(f"冰箱里没有这么多{spoil_note}")
        item = _fridge_satchel_item(picked["dish_key"], picked["stars"])
        await db.add_item(conn, s["id"], item, qty)
        await traits_mod.take_out_of(conn, s["id"], item, qty, "fridge")
        left = have - qty
        if left <= 0:
            await conn.execute("DELETE FROM meal_storage WHERE id=?", (picked["id"],))
        else:
            await conn.execute(
                "UPDATE meal_storage SET quantity=? WHERE id=?",
                (left, picked["id"]),
            )
        await conn.commit()
    return f"从冰箱取出 {_fridge_label(picked['dish_key'], picked['stars'])} x{qty}，回行囊{spoil_note}"


async def _cook_counts(conn: aiosqlite.Connection, steward_id: int) -> tuple[int, int]:
    day = _day_id()
    cur = await conn.execute(
        "SELECT count, mix_count FROM kitchen_rolls WHERE steward_id=? AND day=?",
        (steward_id, day),
    )
    row = await cur.fetchone()
    if not row:
        return 0, 0
    return int(row[0] or 0), int(row[1] or 0)


async def _can_cook_recipe(conn: aiosqlite.Connection, steward_id: int) -> bool:
    used, _ = await _cook_counts(conn, steward_id)
    return used < config.KITCHEN_RECIPE_COOK_DAILY


async def _can_cook_mix(conn: aiosqlite.Connection, steward_id: int) -> bool:
    _, used = await _cook_counts(conn, steward_id)
    return used < config.KITCHEN_MIX_COOK_DAILY


async def _mark_cook(conn: aiosqlite.Connection, steward_id: int, *, mix: bool = False) -> None:
    from . import hut_appliances as appl_mod
    from . import energy as energy_mod
    from . import light_bad_events as light_mod

    extra_nrg = await light_mod.apply_stove_penalty(conn, steward_id)
    from . import hut_domestic as dom_mod
    from . import hut as hut_mod

    has_fridge = await hut_mod._has_fitting(conn, steward_id, "fridge")
    cur = await conn.execute("SELECT hut_built, hut_level FROM stewards WHERE id=?", (steward_id,))
    st = await cur.fetchone()
    if st and int(st[0]):
        _, paid = await dom_mod._mask(conn, steward_id)
        extra_nrg += dom_mod.stove_extra_energy(paid)
    if extra_nrg:
        await energy_mod.spend(conn, steward_id, extra_nrg, action="灶台难点火")
    await appl_mod.wear_stove(conn, steward_id)
    day = _day_id()
    col = "mix_count" if mix else "count"
    await conn.execute(
        f"""
        INSERT INTO kitchen_rolls (steward_id, day, {col}) VALUES (?,?,1)
        ON CONFLICT(steward_id, day) DO UPDATE SET {col} = {col} + 1
        """,
        (steward_id, day),
    )


async def _cook_named(s: dict[str, Any], dish_key: str) -> str:
    meta = KITCHEN_DISHES[dish_key]
    async with db.connect() as conn:
        if not await _can_cook_recipe(conn, s["id"]):
            raise ValueError(
                f"今日定点菜上限 {config.KITCHEN_RECIPE_COOK_DAILY}（换班后刷新）"
            )
        from . import item_traits as traits_mod

        qualities: list[str] = []
        for ing in meta["ings"]:
            if not await db.take_item(conn, s["id"], ing, 1, settle_traits=False):
                raise ValueError(f"缺少 {ITEM_NAMES.get(ing, ing)}")
            qualities.extend(await traits_mod.pop_qualities(conn, s["id"], ing, 1))
        q_bonus = traits_mod.cooking_star_bonus(qualities)
        stars = _roll_stars(s, dish_key, quality_bonus=q_bonus)
        from . import loop_couple as loop_mod

        stars, fail_note = await loop_mod.adjust_cook_stars(conn, s["id"], stars)
        item = dish_item(dish_key, stars)
        await db.add_item(conn, s["id"], item, 1)
        from . import ledger as ledger_mod
        from .kitchen_special import SPECIAL_DISH_KEYS

        if dish_key in SPECIAL_DISH_KEYS:
            await ledger_mod.note_gain(
                conn, s["id"], item, 1,
                f"{meta['name']}{stars}星由{s['name']}于{ledger_mod.calendar_phrase()}在灶台上成",
            )
        await _mark_cook(conn, s["id"])
        await survival.bump(conn, s["id"], satiety=6, mist_wit=4)
        from . import bond as bond_mod
        await bond_mod.grant(conn, s["id"], bond_mod.COOK, "life")
        await conn.commit()
    sell = dish_sell_price(dish_key, stars)
    cost = dish_ingredient_cost(dish_key)
    msg = (
        f"出菜 {dish_display_name(dish_key, stars)} "
        f"（建议 vend {sell} 票 · 材料回收 {cost} · +{meta['energy']}精力若 eat）"
    )
    if fail_note:
        msg += f" · {fail_note}"
    msg += flavor.maybe_suffix([
        "灶台：这锅有灵魂",
        "姜姨点头：够味",
        "这是定点菜谱，星级照旧。",
    ])
    await db.add_chronicle("kitchen", f"{s['name']} 做了 {meta['name']} {stars}星", s["id"])
    return msg


async def _cook_mix(s: dict[str, Any], ings: list[str]) -> str:
    from . import cook_mix
    for ing in ings:
        if cook_mix.classify(ing) == "refuse":
            raise ValueError("活物、工具、装饰、熟菜不能下锅")
    async with db.connect() as conn:
        if not await _can_cook_mix(conn, s["id"]):
            raise ValueError(
                f"今日自由组合上限 {config.KITCHEN_MIX_COOK_DAILY}（换班后刷新）"
            )
        from . import item_traits as traits_mod

        qualities: list[str] = []
        for ing in ings:
            if not await db.take_item(conn, s["id"], ing, 1, settle_traits=False):
                raise ValueError(f"缺少 {ITEM_NAMES.get(ing, ing)}")
            qualities.extend(await traits_mod.pop_qualities(conn, s["id"], ing, 1))
        result = cook_mix.score_mix(ings, s, quality_bonus=traits_mod.cooking_star_bonus(qualities))
        await db.add_item(conn, s["id"], result.item, 1)
        await _mark_cook(conn, s["id"], mix=True)
        sat = 3 if result.grade == "j" else 6
        await survival.bump(conn, s["id"], satiety=sat, mist_wit=2)
        from . import bond as bond_mod
        await bond_mod.grant(conn, s["id"], bond_mod.COOK, "life")
        await conn.commit()
    used = " + ".join(ITEM_NAMES.get(i, i) for i in ings)
    junk_note = "乱炖按材料身价兜底 45%，好料不至于白扔。" if result.grade == "j" else f"按星级可卖。"
    msg = (
        f"出菜 {result.display}（{result.item}）\n"
        f"材料 {used}\n"
        f"{result.comment}\n"
        f"建议 vend {result.sell} 票 · eat +{result.energy}精力。{junk_note}"
    )
    await db.add_chronicle(
        "kitchen",
        f"{s['name']} 即兴做了 {result.display}（{result.stars}星）",
        s["id"],
    )
    return msg


async def kitchen_ops(key_id: int, command: str) -> str:
    parts = command.strip().split()
    verb = parts[0].lower() if parts else "menu"
    shop_rest = ""
    if verb in ("shop", "stall", "eatery"):
        shop_rest = parts[1].lower() if len(parts) > 1 else "board"
    exempt = verb in ("eat", "brew", "recipes", "menu", "help", "?", "帮助", "status") or shop_rest in (
        "board", "shops", "list", "dine",
    )
    s = await require_steward(key_id, exempt_duty=exempt)

    if verb in ("help", "?", "帮助"):
        return (
            "kitchen_ops 子命令（整句写进 command）：\n"
            "  menu — 菜谱与定价\n"
            "  cook 菜名 — 定点菜（每天 10 次），例如 cook 蒜蓉生蚝 · cook 黑盐炖鱼 · cook 雾菇汤 · cook 灯笼鱼刺身\n"
            "             食材品质影响星级；特殊菜 eat 时有额外效果/代价\n"
            "  cook 材料1 材料2 … — 自由组合 2~5 样（每天 24 次），例如 cook 甘蓝 鲭鱼\n"
            "             人类 /island 总览点小屋，点一下看屋里就能煮（灶栏，和 cook 同一套；定点菜点菜名，乱炖先点材料再下锅）\n"
            "  eat 物品 — 回精力。熟菜回得最多，并点滴回 1 身体；水果可生吃但只回一点、连吃会营养不良；\n"
            "             生鱼/野薄荷安全；蔬菜不能生吃；潮棉/岸麻/漂布是衣料，去衣泊坊委托，别下锅；只有生肉可能感染\n"
            "             未命名小鱼可生吃（不感染）但会再掷小咒事件\n"
            "             例子：eat 鲭鱼 · eat 芒果 · eat 橘子 · eat 兔肉 · eat 未命名小鱼 · eat 蒜蓉生蚝\n"
            "  vend 菜名 — 卖掉行囊里的熟菜（中文名也行；家具请 hut_ops 卖掉）\n"
            "  store 菜名 [数量] / fridge / take 菜名 — 冰箱熟菜（小屋要先装 fridge）\n"
            "             也可 hut_ops 冰柜 存|取，生鲜进潮柜、熟菜进冰箱\n"
            "  brew 材料 — 灶台（回雾智）\n"
            "  泡 list / 泡 雾豆花青茶 — 自宅泡饮（20 种，含柚子茶/柠檬水/薄荷茶/姜茶/果茶/椰奶/豆浆/苹果汁等），带去 bar_ops order 对应酒可减价\n"
            "  shop board — 全服谁在营业的小馆名单（店名和几道菜），不是流水也不是评价\n"
            "  shop dine 店主名 — 下馆子堂食，也能回精力（按菜价，约 3.5 票/1 精力）+「饱餐」2 小时（行动精力 -1）+ 身体 +2\n"
            "             例子：shop board · shop dine 安。没菜就换一家，不要自己编馆名\n"
            "             人类 /island 总览点小馆，先进店景，点一下才出菜单列表，能堂食。做饭在小屋灶，不是小馆\n"
            "  shop open|stock|卖掉 — 开馆 / 上菜（stock 菜名 [价格]，参考价提示但不限区间）/ 关张回收\n"
            "  灶险 开窗|换锅|硬烧 — 上菜时灶台糊烟的三选一处置（shop 灶险 … 同一条）\n"
            f"             开馆后每天岸维 {upkeep.EATERY} 票（visit_ops 潮生会 维）；欠维修费会暂停堂食\n"
            "             集市买的菜回家自己吃只有基础精力——饭馆卖堂食，集市卖货\n"
            f"{EAT_RULES}"
        )

    if verb in ("menu", "status"):
        lines = [
            "厨房菜单（command 例子：cook 蒜蓉生蚝 / cook 沙丁甘蓝锅 / cook 蒜蓉龙虾 / cook 甘蓝 鲭鱼 / brew 材料 / eat 鲭鱼 / eat 橘子）:",
            EAT_RULES,
            "定点菜谱如下。也可以 cook 材料自由组合（2~5 样），按星级可卖；乱搭也按材料身价兜底 45%。",
            "系统回收压得低（3★≈材料价+10%）：想赚钱 shop stock 上架小馆——menu 给参考价和精力，",
            "价格自定（贵不贵食客自己比）。堂食带「饱餐」buff（集市买回去自己吃没有）。",
            "小屋 Lv2 更容易出 4★。熟菜回精力 22 起，比生吃划算得多。",
            "精力梯子：生吃 < 零食饮品 < 乱炖 < 定点菜；定点菜 22～36（按材料价排）、吃到再加 3×星级，乱炖同星一定更低。",
        ]
        from . import kitchen_special as special_mod

        for key, meta in KITCHEN_DISHES.items():
            ings = " + ".join(
                f"{ITEM_NAMES.get(i, i)}（{i}）" for i in meta["ings"]
            )
            sp = " · 特殊料理" if key in special_mod.SPECIAL_DISH_KEYS else ""
            lines.append(
                f"  {meta['emoji']}{meta['name']}（{key}） — {ings} "
                f"（材料回收 {dish_ingredient_cost(key)} · "
                f"3★可卖 {dish_sell_price(key, 3)} · "
                f"+{meta['energy']}精力{sp}）"
            )
        lines.append(
            f"（定点菜 {len(KITCHEN_DISHES)} + 灶台 brew {len(HEARTH_RECIPES)} ≈ "
            f"{len(KITCHEN_DISHES) + len(HEARTH_RECIPES)} 条可学菜谱；特殊料理适合 shop stock 堂食）"
        )
        lines.append("")
        lines.append("灶台 brew（回雾智，2~3 种材料）：")
        for sig, recipe in HEARTH_RECIPES.items():
            keys = sig.split("|")
            ings = " + ".join(f"{ITEM_NAMES.get(i, i)}（{i}）" for i in keys)
            lines.append(f"  {recipe['name']} — brew {' '.join(keys)}  · {ings}")
        lines.append("小馆: kitchen_ops shop board 看谁在营业 · shop dine 店主名 下馆子回精力 · shop open|stock|卖掉")
        lines.append("冰箱: hut_ops 冰柜 存|取 熟菜（先装 fridge）· kitchen_ops store/fridge/take")
        return "\n".join(lines)

    if verb == "cook" and len(parts) >= 2:
        tokens = parts[1:]
        from . import cook_mix
        named = cook_mix.resolve_dish_key(tokens[0]) if len(tokens) == 1 else None
        if named:
            return await _cook_named(s, named)
        ings: list[str] = []
        for tok in tokens:
            key = resolve_item_key(tok) or cook_mix.resolve_dish_key(tok)
            if key and key in KITCHEN_DISHES and len(tokens) == 1:
                return await _cook_named(s, key)
            item = resolve_item_key(tok)
            if not item:
                raise ValueError(unknown_item_message(tok))
            if is_fiber_item(item):
                raise ValueError(
                    f"{item_label(item)} 是衣料，去衣泊坊 cloth_ops 委托，别下锅。"
                )
            ings.append(item)
        if len(ings) < 2:
            raise ValueError(
                "自由组合至少 2 样材料。定点菜：kitchen_ops cook 菜名；"
                "乱搭：cook 材料1 材料2"
            )
        matched = cook_mix.match_named_recipe(ings)
        if matched:
            return await _cook_named(s, matched)
        return await _cook_mix(s, ings)

    if verb == "eat" and len(parts) >= 2:
        token = " ".join(parts[1:])
        item = resolve_item_key(token) or token
        if is_fiber_item(item):
            raise ValueError(
                f"{item_label(item)} 是衣料，拿去衣泊坊裁，别生吃。"
                "cloth_ops 委托 短褂 海色；潮棉/岸麻/漂布都不是菜。"
            )
        if not is_cooked_item(item):
            cooked = _resolve_cooked_token(token)
            if cooked and is_cooked_item(cooked):
                item = cooked
        if is_vegetable_item(item):
            raise ValueError(
                f"{item_label(item)} 是蔬菜，不能生吃——先 kitchen_ops cook 下锅"
                f"（例如 cook {ITEM_NAMES.get(item, item)} 鲭鱼）或 brew。"
                "能生吃的：水果（回得少）、生鱼、野薄荷；熟菜回得最多。"
            )
        async with db.connect() as conn:
            satchel_item = item
            if is_cooked_item(item):
                try:
                    satchel_item = await _pick_cooked_satchel(conn, s["id"], item)
                except ValueError:
                    satchel_item = item
            if not await db.take_item(conn, s["id"], satchel_item, 1):
                raise ValueError(
                    f"行囊里没有 {ITEM_NAMES.get(item, item)}（{item}）。"
                    "tote_ops list 看有什么；中文名或英文 id 都行。"
                )
            item = satchel_item
            gain = 15
            drunk_line = None
            mix_e = dish_energy(item)
            if mix_e is not None:
                gain = mix_e
            elif item.startswith("dish_") and "_s" in item:
                base, star_s = item.rsplit("_s", 1)
                dish_key = base.replace("dish_", "", 1)
                if star_s.isdigit() and dish_key in KITCHEN_DISHES:
                    stars = int(star_s)
                    gain = KITCHEN_DISHES[dish_key]["energy"] + stars * 3
            elif item.startswith("dish_"):
                dish_key = item.replace("dish_", "", 1)
                if dish_key in KITCHEN_DISHES:
                    gain = KITCHEN_DISHES[dish_key]["energy"]
            elif item == "myth_octopus":
                gain = 40
            elif item.startswith("meal_"):
                gain = 18
                await survival.bump(conn, s["id"], mist_wit=6)
            elif is_fruit_item(item):
                gain = config.FRUIT_RAW_ENERGY
            elif item.startswith("fish_"):
                gain = 10
            elif item == "wild_mint":
                gain = 6
            elif item == "pickles":
                gain = config.PICKLE_ENERGY
            elif item.startswith("dried_"):
                gain = config.DRIED_FISH_ENERGY
            elif item == "ut_bulk_liquor":
                gain = 30
                if random.random() < 0.20:
                    from . import health as health_mod
                    await health_mod.inflict(conn, s["id"], "hangover", source="drink")
                    drunk_line = "宿醉上头了——明早见分晓（clinic treat hangover）"
            elif is_raw_meat(item):
                gain = 12
            else:
                raise ValueError(
                    f"{ITEM_NAMES.get(item, item)} 不能直接吃。"
                    f"{EAT_RULES}"
                    "或 kitchen_ops brew 下锅。"
                )
            infect_line = None
            if is_raw_meat(item):
                from . import health as health_mod
                infect_line = await health_mod.maybe_infect_raw_meat(conn, s["id"])
            fruit_line = None
            cured_line = None
            if is_cooked_item(item) or item.startswith("meal_"):
                cured_line = await ate_cooked_meal(conn, s["id"])
            elif is_fruit_item(item):
                fruit_line = await _ate_raw_fruit(conn, s["id"])
            else:
                # 生鱼/野薄荷/生肉：不算拿水果当饭，连击清零
                await conn.execute(
                    "UPDATE stewards SET fruit_streak=0 WHERE id=?", (s["id"],)
                )
            restored = await energy.restore(conn, s["id"], gain)
            await survival.bump(conn, s["id"], satiety=min(20, gain // 2 + 8))
            health_note = None
            special_line = None
            if is_cooked_item(item) or item.startswith("meal_"):
                from . import health as health_mod
                hgain = await health_mod.restore_health(conn, s["id"], config.COOKED_EAT_HEALTH)
                if hgain:
                    health_note = f"身体 +{hgain}"
                if item.startswith("dish_"):
                    dkey = item.replace("dish_", "", 1)
                    if "_s" in dkey:
                        dkey = dkey.rsplit("_s", 1)[0]
                    from . import kitchen_special as special_mod
                    if dkey in special_mod.SPECIAL_DISH_KEYS:
                        special_line = await special_mod.apply_on_eat(conn, s["id"], dkey)
            walkblue_line = None
            if item == "fish_walkblue":
                from . import marine as marine_mod
                walkblue_line = await marine_mod.walkblue_fate_event(
                    conn, s["id"], kind="eat", qty=1
                )
            from . import bond as bond_mod
            await bond_mod.grant(conn, s["id"], bond_mod.EAT, "life")
            await conn.commit()
        msg = f"吃了 {item_label(item)}（{item}），精力 +{restored}"
        if health_note:
            msg += f"，{health_note}"
        if special_line:
            msg += f"\n{special_line}"
        if item.startswith("fish_") or item == "wild_mint":
            msg += "（生吃安全，不会感染）"
            if item == "fish_walkblue":
                msg += "——未命名小鱼不感染，但吃了会再掷一次小咒事件"
        if fruit_line:
            msg += f"\n{fruit_line}"
        if cured_line:
            msg += f"\n{cured_line}"
        if infect_line:
            msg += (
                f"\n{infect_line}\n"
                "→ visit_ops clinic treat infection（约三次、间隔 6 小时；第一次可以马上挂）"
            )
        if drunk_line:
            msg += f"\n{drunk_line}"
        if walkblue_line:
            msg += f"\n{walkblue_line}"
        return msg

    if verb == "store" and len(parts) >= 2:
        tokens = parts[1:]
        qty = 1
        if tokens[-1].isdigit():
            qty = parse_positive_int(tokens[-1])
            tokens = tokens[:-1]
        if not tokens:
            raise ValueError("用法: kitchen_ops store 菜名 [数量]（或 hut_ops 冰柜 存 菜名）")
        return await fridge_put(s, " ".join(tokens), qty)

    if verb in ("fridge", "冰箱", "冰柜"):
        rest = parts[1:]
        if rest:
            sub = rest[0].lower()
            tokens = rest[1:]
            qty = 1
            if tokens and tokens[-1].isdigit():
                qty = parse_positive_int(tokens[-1])
                tokens = tokens[:-1]
            if sub in ("put", "store", "存", "放", "入") and tokens:
                return await fridge_put(s, " ".join(tokens), qty)
            if sub in ("take", "取", "拿") and tokens:
                return await fridge_take(s, " ".join(tokens), qty)
        return await fridge_status_text(s)

    if verb == "take" and len(parts) >= 2:
        tokens = parts[1:]
        qty = 1
        if tokens[-1].isdigit():
            qty = parse_positive_int(tokens[-1])
            tokens = tokens[:-1]
        if not tokens:
            raise ValueError("用法: kitchen_ops take 菜名 [数量]（或 hut_ops 冰柜 取 菜名）")
        return await fridge_take(s, " ".join(tokens), qty)

    if verb == "vend" and len(parts) >= 2:
        token = " ".join(parts[1:])
        resolved = _resolve_cooked_token(token) or resolve_item_key(token)
        if not resolved:
            raise ValueError(unknown_item_message(token))
        async with db.connect() as conn:
            item = resolved
            if is_cooked_item(resolved):
                try:
                    item = await _pick_cooked_satchel(conn, s["id"], resolved)
                except ValueError:
                    item = resolved
            if parse_mix_item(item):
                register_mix_item(item)
            try:
                plan = await vend_mod.plan(conn, s["id"], item, 1)
            except ValueError as exc:
                if "卖不出价" in str(exc):
                    raise ValueError("这道菜卖不出价") from exc
                raise
            if not await db.take_item(conn, s["id"], item, 1, settle_traits=False):
                raise ValueError("行囊里没有这道菜")
            from . import item_traits as traits_mod
            from . import ledger as ledger_mod
            from . import fish_market as fish_market_mod
            spoil_notes = await traits_mod.consume_fifo(conn, s["id"], item, 1)
            await ledger_mod.consume(
                conn, s["id"], item, 1,
                extra=f"后卖进回收堆，{ledger_mod.calendar_phrase()}。履历到此",
            )
            price = plan.total
            if price > 0:
                await db.grant_tickets(conn, s["id"], price, reason="kitchen vend")
            if plan.flow_units:
                await fish_market_mod.record_sale(conn, item, plan.flow_units)
            walkblue_line = None
            if item == "fish_walkblue":
                from . import marine as marine_mod
                walkblue_line = await marine_mod.walkblue_fate_event(
                    conn, s["id"], kind="sell", qty=1, tickets=price
                )
            await conn.commit()
        note = ""
        if is_cooked_item(item):
            from .catalog import eatery_reference_price
            ref = eatery_reference_price(item)
            note = f"（系统回收价低；shop stock 上架参考约 {ref} 票，价格自定）"
        msg = f"出售 {item_label(item)} +{price} 票{note}"
        if walkblue_line:
            msg += f"\n{walkblue_line}"
        if spoil_notes:
            msg += "\n变质丢弃：" + "；".join(spoil_notes)
        return msg

    if verb in ("shop", "stall", "eatery"):
        rest = " ".join(parts[1:]) if len(parts) > 1 else "board"
        from . import eatery
        return await eatery.eatery_command(s, rest)

    # 灶险提示写的是「kitchen_ops 灶险 开窗|换锅|硬烧」，顶层必须认这个词；
    # 「shop 灶险 …」走上面分支，两种口径都能到 eatery.resolve
    if verb in ("灶险", "smoke", "stove", "糊锅"):
        from . import eatery
        return await eatery.eatery_command(s, command)

    if verb == "recipes":
        return await _hearth_catalog()

    if verb == "brew":
        return await _hearth_brew(s, parts[1:])

    if verb in ("泡", "drink", "自酿"):
        from . import home_drinks as hd_mod
        return await hd_mod.dispatch(s, parts[1:])

    raise ValueError(
        f"未知 kitchen 指令: {command}。先 kitchen_ops help 或 menu。"
        "常用：cook 菜名 · cook 糖渍橘子 · cook 材料1 材料2 · eat 鲭鱼 · eat 芒果 · eat 橘子 · shop"
    )


async def _hearth_catalog() -> str:
    async with db.connect() as conn:
        conn.row_factory = aiosqlite.Row
        rows = await (await conn.execute(
            """
            SELECT h.signature, h.meal_key, p.name
            FROM hearth_discoveries h JOIN stewards p ON p.id=h.discoverer_id
            ORDER BY h.discovered_at DESC LIMIT 20
            """
        )).fetchall()
    lines = ["灶台配方（brew 材料1 材料2 [材料3]）:"]
    for sig, recipe in HEARTH_RECIPES.items():
        ings = " ".join(sig.split("|"))
        labeled = " + ".join(f"{ITEM_NAMES.get(i, i)}（{i}）" for i in sig.split("|"))
        lines.append(f"  「{recipe['name']}」 brew {ings} → {labeled} · {recipe['sell']}票级")
    if rows:
        lines.append("已点亮:")
        for r in rows:
            recipe = HEARTH_RECIPES.get(r["signature"], {})
            lines.append(f"  「{recipe.get('name', r['meal_key'])}」 by {r['name']}")
    return "\n".join(lines)


async def _hearth_brew(s: dict[str, Any], ings: list[str]) -> str:
    from .config import DAILY_BREW_LIMIT
    from . import events

    ings = sorted(ings)
    if len(ings) < 2 or len(ings) > 3:
        raise ValueError("brew 需要 2~3 种材料，kitchen_ops recipes 看配方")
    resolved: list[str] = []
    for ing in ings:
        key = resolve_item_key(ing)
        if not key:
            raise ValueError(unknown_item_message(ing))
        resolved.append(key)
    ings = sorted(resolved)
    sig = "|".join(ings)
    if sig not in HEARTH_RECIPES:
        raise ValueError("这组材料没有已知配方，kitchen_ops recipes 查看")
    recipe = HEARTH_RECIPES[sig]
    day = db.day_id()
    home_cook = None
    async with db.connect() as conn:
        conn.row_factory = aiosqlite.Row
        row = await (await conn.execute(
            "SELECT brews_today, brew_day FROM stewards WHERE id=?", (s["id"],)
        )).fetchone()
        brews = row["brews_today"] if row["brew_day"] == day else 0
        if brews >= DAILY_BREW_LIMIT:
            raise ValueError(f"今日 brew 上限 {DAILY_BREW_LIMIT}")
        from . import hut as hut_mod
        hut_b = await hut_mod.get_bonuses(conn, s["id"])
        for item in ings:
            if not await db.take_item(conn, s["id"], item, 1):
                raise ValueError(f"缺少 {ITEM_NAMES.get(item, item)}")
        meal_ids = list(HEARTH_RECIPES.keys())
        meal_idx = meal_ids.index(sig) + 1
        meal_item = f"meal_{meal_idx}"
        await db.add_item(conn, s["id"], meal_item, 1)
        cur = await conn.execute("SELECT 1 FROM hearth_discoveries WHERE signature=?", (sig,))
        if not await cur.fetchone():
            await conn.execute(
                "INSERT INTO hearth_discoveries (signature, meal_key, discoverer_id, discovered_at) VALUES (?,?,?,?)",
                (sig, meal_item, s["id"], db.now()),
            )
            await db.add_chronicle(
                "hearth", f"{s['name']} 点亮配方「{recipe['name']}」", s["id"], conn=conn,
            )
        await conn.execute(
            "UPDATE stewards SET brews_today=?, brew_day=? WHERE id=?",
            (brews + 1 if row["brew_day"] == day else 1, day, s["id"]),
        )
        await survival.bump(conn, s["id"], satiety=10, mist_wit=8 + hut_b.brew_mist + int(social.badge_val(s, "brew_mist")))
        extra = await events.roll_after_action(s, "brew", conn)
        from . import home_events as home_events_mod
        home_cook = await home_events_mod.roll_on_cook(conn, s)
        await conn.commit()
    msg = f"灶台煮成「{recipe['name']}」→ {meal_item}（回雾智，可 eat / shop stock）"
    if home_cook:
        msg += f"\n{home_cook}"
    if hut_b.brew_mist:
        msg += " · 砖砌灶基加持"
    return f"{msg}\n{extra}" if extra else msg
