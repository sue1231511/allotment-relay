# 份地作物 — 偏北欧/沿海/湿地，与常见农场游戏区分
# grow=基准分钟（farming.py base_grow_seconds 内 ×60 转秒）；spread 控制播种时随机生长窗口
# yield=熟地把数（打理再 +1）；偷菜最多掐走 30%，且不能摘空
# seasons=可种的季节（春夏秋冬）；缺省或空=全年。买种+露天/果园 sow 看当季（一周一季）；已种的继续长。温室种菜种树都不受季节
# 梯度：短茬 ~1h 5把 → 中茬 1.5~2h 4把 → 长茬 2.5~3h 3把 → 果树 3.5~4.5h 3把 → 稀有 ~5h 2把
from __future__ import annotations

import re
from .florist_catalog import FLORIST_ITEMS
CROPS = {
    # ── 短茬（约 1 时，把数多）──
    "kale":        {"name": "羽衣甘蓝", "emoji": "🥬", "seed_price": 7,  "sell": 16, "grow":  60, "yield": 5, "tier": 1, "spread": 0.30, "tags": ["leaf"], "aliases": ["甘蓝", "羽衣"]},
    "garlic":      {"name": "大蒜",     "emoji": "🧄", "seed_price": 9,  "sell": 18, "grow":  65, "yield": 5, "tier": 1, "spread": 0.22, "tags": ["seasoning"], "seasons": ("秋", "冬")},
    "lemongrass":  {"name": "香茅",     "emoji": "🌿", "seed_price": 10, "sell": 20, "grow":  70, "yield": 5, "tier": 1, "spread": 0.22, "tags": ["seasoning", "tropic", "herb"], "seasons": ("春", "夏")},
    "chili":       {"name": "辣椒",     "emoji": "🌶️", "seed_price": 11, "sell": 22, "grow":  70, "yield": 5, "tier": 1, "spread": 0.24, "tags": ["seasoning"], "seasons": ("春", "夏")},
    "sweetpotato": {"name": "红薯",     "emoji": "🍠", "seed_price": 8,  "sell": 17, "grow":  80, "yield": 5, "tier": 1, "spread": 0.24, "tags": ["root", "tropic"], "aliases": ["番薯", "地瓜"], "seasons": ("夏", "秋")},
    "ginger":      {"name": "姜",       "emoji": "🫚", "seed_price": 12, "sell": 24, "grow":  80, "yield": 5, "tier": 1, "spread": 0.22, "tags": ["seasoning", "tropic"], "seasons": ("春", "夏", "秋")},
    # ── 中茬（约 1.5~2 时）──
    "kelp":        {"name": "浅海藻",   "emoji": "🌿", "seed_price": 11, "sell": 24, "grow":  85, "yield": 4, "tier": 2, "spread": 0.30, "tags": ["sea"]},
    "fogpea":      {"name": "雾豌豆",   "emoji": "🫛", "seed_price": 10, "sell": 23, "grow":  90, "yield": 4, "tier": 2, "spread": 0.28, "tags": ["legume"]},
    "beet":        {"name": "甜菜",     "emoji": "🫘", "seed_price": 9,  "sell": 21, "grow": 100, "yield": 4, "tier": 2, "spread": 0.26, "tags": ["root"]},
    "rye":         {"name": "黑麦",     "emoji": "🌾", "seed_price": 8,  "sell": 19, "grow": 120, "yield": 4, "tier": 2, "spread": 0.28, "tags": ["grain"], "seasons": ("秋", "冬")},
    "cotton":      {"name": "潮棉",     "emoji": "☁️", "seed_price": 11, "sell": 14, "grow": 100, "yield": 4, "tier": 2, "spread": 0.24, "tags": ["fiber"], "aliases": ["棉", "棉花"], "seasons": ("春", "夏")},
    "hemp":        {"name": "岸麻",     "emoji": "🌿", "seed_price": 12, "sell": 15, "grow": 110, "yield": 4, "tier": 2, "spread": 0.24, "tags": ["fiber"], "aliases": ["麻", "苎麻"], "seasons": ("秋", "冬")},
    # ── 长茬（约 2.5~3 时）──
    "bramble":     {"name": "荆棘莓",   "emoji": "🫐", "seed_price": 14, "sell": 32, "grow": 150, "yield": 3, "tier": 3, "spread": 0.28, "tags": ["berry"], "seasons": ("春", "夏", "秋")},
    "blueberry":   {"name": "蓝莓",     "emoji": "🫐", "seed_price": 16, "sell": 36, "grow": 160, "yield": 3, "tier": 3, "spread": 0.26, "tags": ["berry", "tropic"], "seasons": ("春", "夏")},
    "pineapple":   {"name": "菠萝",     "emoji": "🍍", "seed_price": 17, "sell": 32, "grow": 180, "yield": 3, "tier": 3, "spread": 0.26, "tags": ["fruit", "tropic"], "seasons": ("春", "夏", "秋")},
    # ── 果树（约 3.5~4.5 时；按种苗成本有收茬上限，枯死后 chop 或再种）──
    "lime":        {"name": "青柠",     "emoji": "🍋", "seed_price": 14, "sell": 26, "grow": 200, "yield": 3, "tier": 4, "spread": 0.24, "tags": ["fruit", "tropic"], "tree": True, "shake": True, "seasons": ("秋", "冬", "春")},
    "orange":      {"name": "橘子",     "emoji": "🍊", "seed_price": 16, "sell": 30, "grow": 220, "yield": 3, "tier": 4, "spread": 0.24, "tags": ["fruit"], "aliases": ["橙子", "柑橘", "桔子"], "tree": True, "shake": True, "seasons": ("秋", "冬", "春")},
    "papaya":      {"name": "木瓜",     "emoji": "🍈", "seed_price": 19, "sell": 34, "grow": 210, "yield": 3, "tier": 4, "spread": 0.24, "tags": ["fruit", "tropic"], "tree": True, "seasons": ("春", "夏")},
    "banana":      {"name": "香蕉",     "emoji": "🍌", "seed_price": 18, "sell": 28, "grow": 240, "yield": 3, "tier": 4, "spread": 0.24, "tags": ["fruit", "tropic"], "tree": True, "seasons": ("春", "夏")},
    "mango":       {"name": "芒果",     "emoji": "🥭", "seed_price": 20, "sell": 38, "grow": 260, "yield": 3, "tier": 4, "spread": 0.24, "tags": ["fruit", "tropic"], "tree": True, "shake": True, "seasons": ("春", "夏")},
    # ── 稀有树（约 4.5~5 时）──
    "coconut":     {"name": "椰子",     "emoji": "🥥", "seed_price": 22, "sell": 24, "grow": 270, "yield": 2, "tier": 5, "spread": 0.20, "tags": ["fruit", "tropic"], "tree": True, "shake": True, "seasons": ("夏", "秋")},
    "durian":      {"name": "榴莲",     "emoji": "🍈", "seed_price": 48, "sell": 95, "grow": 300, "yield": 2, "tier": 5, "spread": 0.20, "tags": ["fruit", "tropic"], "tree": True, "ultra_rare": True, "seasons": ("夏",)},
}

# 生吃规则：水果（tags 带 fruit/berry）可以生吃，但只回一点精力、连吃会营养不良；
# 纤维作物（潮棉/岸麻）是衣料，不能生吃也不能下锅；其余作物一律算蔬菜。
FRUIT_CROPS = frozenset(
    k for k, v in CROPS.items()
    if "fruit" in v.get("tags", ()) or "berry" in v.get("tags", ())
)
FIBER_CROPS = frozenset(("cotton", "hemp"))


def is_fruit_item(item: str) -> bool:
    return bool(item) and item.startswith("crop_") and item[5:] in FRUIT_CROPS


def is_vegetable_item(item: str) -> bool:
    return bool(item) and item.startswith("crop_") and item[5:] not in FRUIT_CROPS and item[5:] not in FIBER_CROPS

# 衣泊坊衣料 / 染料。不成衣；成衣进衣橱不占行囊。
CLOTH_ITEMS = {
    "cloth_drift": {
        "name": "漂布", "emoji": "🧺", "sell": 8,
        "aliases": ("漂布", "漂来的布", "drift_cloth"),
    },
    "cloth_old": {
        "name": "旧衣料", "emoji": "🧵", "sell": 12,
        "aliases": ("旧衣料", "旧布", "旧呢"),
    },
    "cloth_mist": {
        "name": "梅雨纱", "emoji": "🌧️", "sell": 16,
        "aliases": ("梅雨纱", "梅雨布"),
        "season": "春",
    },
    "cloth_sun": {
        "name": "盛夏葛", "emoji": "☀️", "sell": 16,
        "aliases": ("盛夏葛", "夏葛"),
        "season": "夏",
    },
    "cloth_gale": {
        "name": "台风绸", "emoji": "🌀", "sell": 18,
        "aliases": ("台风绸", "风绸"),
        "season": "秋",
    },
    "cloth_frost": {
        "name": "冬潮呢", "emoji": "🧣", "sell": 18,
        "aliases": ("冬潮呢", "冬呢"),
        "season": "冬",
    },
    "dye_sea": {"name": "海色染料", "emoji": "🔵", "sell": 9, "aliases": ("海色染料", "海色")},
    "dye_ink": {"name": "墨色染料", "emoji": "⚫", "sell": 9, "aliases": ("墨色染料", "墨色")},
    "dye_sand": {"name": "沙色染料", "emoji": "🟤", "sell": 9, "aliases": ("沙色染料", "沙色")},
    "dye_plum": {"name": "梅青染料", "emoji": "🟢", "sell": 14, "aliases": ("梅青染料", "梅青"), "season": "春"},
    "dye_noon": {"name": "午金染料", "emoji": "🟡", "sell": 14, "aliases": ("午金染料", "午金"), "season": "夏"},
    "dye_typhoon": {"name": "风绛染料", "emoji": "🔴", "sell": 14, "aliases": ("风绛染料", "风绛"), "season": "秋"},
    "dye_tide": {"name": "潮灰染料", "emoji": "⬜", "sell": 14, "aliases": ("潮灰染料", "潮灰"), "season": "冬"},
    "dye_fog": {"name": "雾色染料", "emoji": "🌫️", "sell": 9, "aliases": ("雾色染料", "雾色")},
    "dye_star": {"name": "星光染料", "emoji": "✨", "sell": 22, "aliases": ("星光染料", "星光")},
    "dye_lantern": {"name": "灯塔染料", "emoji": "🕯️", "sell": 22, "aliases": ("灯塔染料", "灯塔色")},
}


def is_fiber_item(item: str) -> bool:
    if not item:
        return False
    if item in CLOTH_ITEMS:
        return True
    return item.startswith("crop_") and item[5:] in FIBER_CROPS


_CROP_SUFFIXES = ("种子", "种", "苗")


def resolve_crop_key(token: str) -> str | None:
    """英文 key、中文全名、别名、去后缀种/种子 均可解析。"""
    raw = token.strip()
    if not raw:
        return None

    key = raw.lower()
    if key in CROPS:
        return key

    if key.startswith("seed_"):
        crop_key = key[5:]
        if crop_key in CROPS:
            return crop_key

    for suffix in _CROP_SUFFIXES:
        if raw.endswith(suffix) and len(raw) > len(suffix):
            hit = resolve_crop_key(raw[: -len(suffix)])
            if hit:
                return hit

    for ck, meta in CROPS.items():
        if meta["name"] == raw:
            return ck
        for alias in meta.get("aliases", ()):
            if alias == raw or alias.lower() == key:
                return ck

    by_substr = [ck for ck, meta in CROPS.items() if raw in meta["name"]]
    if len(by_substr) == 1:
        return by_substr[0]

    return None


CROP_TIER_LABELS = {
    1: "短茬",
    2: "中茬",
    3: "长茬",
    4: "果树",
    5: "稀有",
}


def crop_grow_label(minutes: int) -> str:
    if minutes < 60:
        return f"约{minutes}分"
    hours = minutes / 60
    if abs(hours - round(hours)) < 0.08:
        return f"约{int(round(hours))}时"
    text = f"{hours:.1f}".rstrip("0").rstrip(".")
    return f"约{text}时"


def crop_catalog_line(key: str) -> str:
    from . import season as season_mod

    meta = CROPS[key]
    tags = [CROP_TIER_LABELS.get(int(meta.get("tier") or 2), "中茬")]
    tags.append(crop_grow_label(int(meta["grow"])))
    tags.append(f"{int(meta.get('yield') or 3)}把")
    tags.append(season_mod.months_label(key))
    tags.append(season_mod.season_tag(key))
    if meta.get("tree"):
        tags.append("果园或温室")
        tags.append("收完再长")
    if meta.get("shake"):
        tags.append("可摇")
    return f"  {key} — {meta['emoji']}{meta['name']} · {' · '.join(tags)}"


def unknown_crop_message(token: str) -> str:
    lines = [f"未知作物: {token}。可用 key、seed_ 前缀或中文名，例如："]
    for k, meta in CROPS.items():
        aliases = meta.get("aliases", ())
        alias_s = f"（{','.join(aliases)}）" if aliases else ""
        lines.append(f"  {k} / {meta['name']}{alias_s}")
    lines.append("plot_ops catalog 查全表")
    return "\n".join(lines)


def unknown_item_message(token: str) -> str:
    return (
        f"无法识别物品: {token}。tote_ops list 会显示中文名与英文 id；"
        "也可直接用 fish_mackerel、crop_beet、wild_mint 等"
    )

def resolve_item_key(token: str, *, prefer: str = "any") -> str | None:
    """中文名/简称/英文 key → 行囊 item id（vend/market/swap/brew 通用）。"""
    raw = token.strip().rstrip(";,")
    if not raw:
        return None

    norm = raw.lower().replace(" ", "_")
    if parse_mix_item(norm):
        register_mix_item(norm)
        return norm
    if norm in ITEM_PRICES or norm in ITEM_NAMES:
        return norm

    exact = [k for k, v in ITEM_NAMES.items() if v == raw]
    if len(exact) == 1:
        return exact[0]
    # 行囊名常带 emoji：🧶羊毛毯；玩家会写 羊毛毯
    stripped = [
        k for k, v in ITEM_NAMES.items()
        if v and not v[0].isalnum() and v[1:] == raw
    ]
    if len(stripped) == 1:
        return stripped[0]
    if len(stripped) > 1:
        fit = [k for k in stripped if k.startswith(("fit_", "deco_"))]
        if len(fit) == 1:
            return fit[0]
    if raw in ("兔肉", "生兔肉", "🍖兔肉"):
        return "meat_rabbit"
    if raw in ("猪肉", "生猪肉", "🥓猪肉"):
        return "meat_pork"
    if raw in ("堆肥", "肥"):
        return "compost"
    if raw in ("腌菜", "🫙腌菜", "泡菜"):
        return "pickles"
    if raw.startswith("鱼干·") or raw.startswith("🥓鱼干·"):
        _sp = raw.split("·", 1)[1]
        for fk, meta in SEA_CATCH.items():
            if meta["name"] == _sp:
                return f"dried_{fk}"
        return None
    if raw in ("羊粪", "💩羊粪"):
        return "manure_sheep"
    if raw in ("猪粪", "💩猪粪"):
        return "manure_pig"
    if raw in ("牛粪", "💩牛粪"):
        return "manure_cow"

    ore = resolve_ore_key(raw)
    if ore:
        return ore

    for fk, meta in SEA_CATCH.items():
        if meta["name"] == raw:
            return f"fish_{fk}"
    if norm in SEA_CATCH:
        return f"fish_{norm}"
    compact = norm.replace("_", "")
    if compact in SEA_CATCH:
        return f"fish_{compact}"
    fish_key = f"fish_{norm}"
    if fish_key in ITEM_PRICES:
        return fish_key
    fish_compact = f"fish_{compact}"
    if fish_compact in ITEM_PRICES:
        return fish_compact

    crop = resolve_crop_key(raw)
    if crop:
        crop_key, seed_key = f"crop_{crop}", f"seed_{crop}"
        if prefer == "seed":
            if seed_key in ITEM_PRICES:
                return seed_key
            if crop_key in ITEM_PRICES:
                return crop_key
        else:
            if crop_key in ITEM_PRICES:
                return crop_key
            if seed_key in ITEM_PRICES:
                return seed_key

    if raw.endswith("种"):
        crop = resolve_crop_key(raw[:-1])
        if crop:
            sk = f"seed_{crop}"
            if sk in ITEM_PRICES:
                return sk

    for ck in CROPS:
        if norm == ck:
            ck_item = f"crop_{ck}"
            if ck_item in ITEM_PRICES:
                return ck_item

    for key, meta in CLOTH_ITEMS.items():
        if meta["name"] == raw or f"{meta.get('emoji', '')}{meta['name']}" == raw:
            return key
        if raw in (meta.get("aliases") or ()) or norm == key:
            return key

    for cat in (HUT_HARD, HUT_SOFT):
        for k, v in cat.items():
            names = {k, f"fit_{k}", v.get("name", ""), f"{v.get('emoji', '')}{v.get('name', '')}"}
            if raw in names or norm in {k, f"fit_{k}"}:
                return f"fit_{k}"
    for k, v in LILI_DECOR.items():
        names = {k, f"deco_{k}", v.get("name", ""), f"{v.get('emoji', '')}{v.get('name', '')}"}
        if raw in names or norm in {k, f"deco_{k}"}:
            return f"deco_{k}"

    return None


def item_vendable(item_key: str) -> bool:
    """能不能卖给商店回收（tote_ops vend）。手作信物不行。"""
    from .pricing import is_token

    if is_token(item_key):
        return False
    if item_key.startswith("dish_"):
        return True
    return ITEM_PRICES.get(item_key, 0) > 0


def item_tradable(item_key: str) -> bool:
    """能不能在玩家之间流转（集市挂单、交换台等）：可回收的货，加上手作信物。"""
    from .pricing import is_token

    return is_token(item_key) or item_vendable(item_key)

SEA_CATCH = {
    "herring": {"name": "灰鲱", "emoji": "🐟", "sell": 14, "tides": ["ebb", "slack"], "zones": ["shore", "near"], "rarity": 1, "pen": True, "grow": 400, "stock_tickets": 9, "feed_item": "compost", "feed_qty": 1},
    "sandeel": {"name": "沙鳗", "emoji": "🪱", "sell": 11, "tides": ["ebb"], "zones": ["shore"], "rarity": 1, "pen": True, "grow": 360, "stock_tickets": 7, "feed_item": "compost", "feed_qty": 1},
    "flounder": {"name": "比目", "emoji": "🫠", "sell": 18, "tides": ["ebb", "slack"], "zones": ["shore", "near"], "rarity": 2, "pen": True, "grow": 480, "stock_tickets": 12, "feed_item": "compost", "feed_qty": 1},
    "cockle": {"name": "鸟蛤", "emoji": "🐚", "sell": 10, "tides": ["ebb"], "zones": ["shore"], "rarity": 1, "pen": False},
    "periwinkle": {"name": "滨螺", "emoji": "🐌", "sell": 8, "tides": ["ebb", "slack"], "zones": ["shore"], "rarity": 1, "pen": False},
    "mackerel": {"name": "鲭鱼", "emoji": "🐠", "sell": 22, "tides": ["slack", "flood"], "zones": ["near", "far"], "rarity": 2, "pen": True, "grow": 520, "stock_tickets": 14, "feed_item": "crop_kelp", "feed_qty": 1},
    "codling": {"name": "幼鳕", "emoji": "🐟", "sell": 20, "tides": ["slack"], "zones": ["near", "far"], "rarity": 2, "pen": True, "grow": 560, "stock_tickets": 15, "feed_item": "crop_kelp", "feed_qty": 1},
    "butterfish": {"name": "银鲳", "emoji": "🐡", "sell": 19, "tides": ["slack", "flood"], "zones": ["near"], "rarity": 2, "pen": True, "grow": 500, "stock_tickets": 13, "feed_item": "compost", "feed_qty": 1},
    "seatrout": {"name": "海鳟", "emoji": "🎣", "sell": 26, "tides": ["slack", "flood"], "zones": ["near", "far"], "rarity": 3, "pen": True, "grow": 600, "stock_tickets": 18, "feed_item": "wild_mint", "feed_qty": 1},
    "kelpcrab": {"name": "藻滩蟹", "emoji": "🦀", "sell": 26, "tides": ["ebb"], "zones": ["shore", "near"], "rarity": 2, "pen": True, "grow": 640, "stock_tickets": 20, "feed_item": "compost", "feed_qty": 2},
    "greenling": {"name": "青衣鱼", "emoji": "🐟", "sell": 24, "tides": ["ebb", "slack"], "zones": ["near"], "rarity": 2, "pen": True, "grow": 520, "stock_tickets": 16, "feed_item": "crop_kelp", "feed_qty": 1},
    "glassshrimp": {"name": "玻璃虾", "emoji": "🦐", "sell": 34, "tides": ["flood"], "zones": ["near", "far"], "rarity": 3, "pen": True, "grow": 580, "stock_tickets": 22, "feed_item": "crop_kelp", "feed_qty": 2},
    "pipefish": {"name": "管口鱼", "emoji": "🐡", "sell": 41, "tides": ["flood"], "zones": ["far", "deep"], "rarity": 3, "pen": False},
    "mullet": {"name": "鲻鱼", "emoji": "🐟", "sell": 17, "tides": ["flood"], "zones": ["near", "shore"], "rarity": 1, "pen": True, "grow": 440, "stock_tickets": 10, "feed_item": "compost", "feed_qty": 1},
    "streakbass": {"name": "纹鲈", "emoji": "🐠", "sell": 28, "tides": ["flood", "slack"], "zones": ["near", "far"], "rarity": 2, "pen": True, "grow": 580, "stock_tickets": 19, "feed_item": "wild_mint", "feed_qty": 1},
    "rockling": {"name": "岩鳕", "emoji": "🐟", "sell": 21, "tides": ["ebb", "slack"], "zones": ["near", "far"], "rarity": 2, "pen": True, "grow": 540, "stock_tickets": 17, "feed_item": "compost", "feed_qty": 2},
    "lingcod": {"name": "蛇鳕", "emoji": "🐉", "sell": 38, "tides": ["slack", "flood"], "zones": ["far", "deep"], "rarity": 4, "pen": False},
    "wolfeel": {"name": "狼鳗", "emoji": "🐍", "sell": 44, "tides": ["flood"], "zones": ["deep", "far"], "rarity": 4, "pen": False},
    "deepsaury": {"name": "深秋刀", "emoji": "🗡️", "sell": 36, "tides": ["slack", "flood"], "zones": ["far", "deep"], "rarity": 3, "pen": False},
    "lanternfish": {"name": "灯笼鱼", "emoji": "🏮", "sell": 48, "tides": ["flood"], "zones": ["deep"], "rarity": 5, "pen": False},
    "ghostskate": {"name": "幽灵鳐", "emoji": "👻", "sell": 55, "tides": ["ebb", "flood"], "zones": ["deep"], "rarity": 5, "pen": False},
    "moonjelly": {"name": "月水母", "emoji": "🌙", "sell": 15, "tides": ["slack", "flood"], "zones": ["near", "far"], "rarity": 2, "pen": False},
    "kingcrab": {"name": "石蟹王", "emoji": "👑", "sell": 62, "tides": ["ebb", "slack"], "zones": ["deep", "far"], "rarity": 5, "pen": True, "grow": 900, "stock_tickets": 35, "feed_item": "crop_kelp", "feed_qty": 3},
    "razorclam": {"name": "竹蛏", "emoji": "🔪", "sell": 16, "tides": ["ebb"], "zones": ["shore"], "rarity": 2, "pen": False},
    "seaurchin": {"name": "海胆", "emoji": "🦔", "sell": 30, "tides": ["ebb", "slack"], "zones": ["near", "shore"], "rarity": 3, "pen": False},
    "oarfish": {"name": "皇带鱼", "emoji": "🎏", "sell": 72, "tides": ["flood"], "zones": ["deep"], "rarity": 6, "pen": False},
    "walkblue": {
        "name": "未命名小鱼",
        "emoji": "🐟",
        "sell": 52,
        "tides": ["slack", "flood"],
        "zones": ["far", "deep"],
        "rarity": 5,
        "pen": False,
        "cast_only": True,
    },
    # ── 新鱼种：近岸家常 → 深海贵物，部分带季节 ──
    "sardine": {
        "name": "沙丁", "emoji": "🐟", "sell": 12,
        "tides": ["ebb", "slack"], "zones": ["shore", "near"], "rarity": 1,
        "pen": True, "grow": 340, "stock_tickets": 6, "feed_item": "compost", "feed_qty": 1,
    },
    "whitebait": {
        "name": "银鱼", "emoji": "🐟", "sell": 13,
        "tides": ["ebb", "slack"], "zones": ["shore"], "rarity": 1,
        "pen": True, "grow": 320, "stock_tickets": 6, "feed_item": "compost", "feed_qty": 1,
    },
    "yellowcroaker": {
        "name": "黄鱼", "emoji": "🐠", "sell": 24,
        "tides": ["slack", "flood"], "zones": ["near", "shore"], "rarity": 2,
        "pen": True, "grow": 540, "stock_tickets": 16, "feed_item": "crop_kelp", "feed_qty": 1,
    },
    "oyster": {
        "name": "生蚝", "emoji": "🦪", "sell": 20,
        "tides": ["ebb"], "zones": ["shore"], "rarity": 2, "pen": False,
    },
    "swimmingcrab": {
        "name": "梭子蟹", "emoji": "🦀", "sell": 34,
        "tides": ["ebb", "slack"], "zones": ["shore", "near"], "rarity": 3,
        "pen": True, "grow": 700, "stock_tickets": 24, "feed_item": "compost", "feed_qty": 2,
    },
    "seabream": {
        "name": "真鲷", "emoji": "🐡", "sell": 32,
        "tides": ["slack", "flood"], "zones": ["near", "far"], "rarity": 3,
        "pen": True, "grow": 620, "stock_tickets": 22, "feed_item": "crop_kelp", "feed_qty": 1,
    },
    "spanishmack": {
        "name": "马鲛", "emoji": "🐠", "sell": 28,
        "tides": ["flood", "slack"], "zones": ["near", "far"], "rarity": 3,
        "pen": True, "grow": 600, "stock_tickets": 20, "feed_item": "wild_mint", "feed_qty": 1,
    },
    "flyingfish": {
        "name": "飞鱼", "emoji": "🐟", "sell": 30,
        "tides": ["flood", "slack"], "zones": ["near", "far"], "rarity": 3, "pen": False,
        "seasons": ("春", "夏"),
    },
    "shad": {
        "name": "鲥鱼", "emoji": "🐟", "sell": 29,
        "tides": ["ebb", "slack"], "zones": ["near", "shore"], "rarity": 3, "pen": False,
        "seasons": ("春",),
    },
    "icefish": {
        "name": "冰鱼", "emoji": "🐟", "sell": 22,
        "tides": ["ebb", "slack"], "zones": ["shore", "near"], "rarity": 2, "pen": False,
        "seasons": ("冬",),
    },
    "grouper": {
        "name": "石斑", "emoji": "🐠", "sell": 48,
        "tides": ["slack", "flood"], "zones": ["far", "deep"], "rarity": 4, "pen": False,
    },
    "octopus": {
        "name": "八爪", "emoji": "🐙", "sell": 42,
        "tides": ["ebb", "flood"], "zones": ["far", "deep"], "rarity": 4, "pen": False,
    },
    "abalone": {
        "name": "鲍鱼", "emoji": "🐚", "sell": 52,
        "tides": ["ebb"], "zones": ["shore", "near"], "rarity": 4, "pen": False,
    },
    "lobster": {
        "name": "龙虾", "emoji": "🦞", "sell": 70,
        "tides": ["ebb", "slack"], "zones": ["deep", "far"], "rarity": 5,
        "pen": True, "grow": 960, "stock_tickets": 40, "feed_item": "crop_kelp", "feed_qty": 3,
    },
    "tuna": {
        "name": "金枪", "emoji": "🐟", "sell": 58,
        "tides": ["flood"], "zones": ["deep", "far"], "rarity": 5, "pen": False,
    },
    "swordfish": {
        "name": "旗鱼", "emoji": "🗡️", "sell": 78,
        "tides": ["flood"], "zones": ["deep"], "rarity": 6, "pen": False,
    },
}

WALKBLUE_SPECIES = "walkblue"
WALKBLUE_ITEM = "fish_walkblue"
WALKBLUE_HEX = "legfish_hex"


def is_walkblue_item(item: str) -> bool:
    return item == WALKBLUE_ITEM


def is_cast_only_fish(species: str) -> bool:
    return bool(SEA_CATCH.get(species, {}).get("cast_only"))

RANDOM_LOOT = [
    ("compost", 1),
    ("compost", 2),
    ("wild_mint", 1),
    ("drift_twine", 1),
    ("drift_twine", 2),
    ("sea_glass", 1),
    ("ticket_stub", 1),
]

FORAGE_LOOT = [
    ("compost", "堆肥", 1, 35),
    ("wild_mint", "野薄荷", 1, 25),
    ("drift_twine", "漂绳", 1, 20),
    ("ticket_stub", "旧票根", 1, 15),
    ("sea_glass", "海玻璃", 1, 5),
    ("cloth_old", "旧衣料", 1, 6),
    ("crop_cotton", "潮棉", 1, 4),
    ("crop_hemp", "岸麻", 1, 3),
]

STARTER_STOCK = {
    "seed_kale": 2,
    "seed_beet": 1,
    "seed_fogpea": 2,
    "compost": 1,
}

HEARTH_RECIPES = {
    "crop_beet|crop_kale": {"name": "赤绿泥汤", "sell": 41, "tags": ["root", "leaf"]},
    "crop_kale|crop_rye": {"name": "黑麦叶卷", "sell": 39, "tags": ["grain", "leaf"]},
    "crop_bramble|crop_fogpea": {"name": "雾莓酱", "sell": 61, "tags": ["berry", "legume"]},
    "crop_kelp|fish_herring": {"name": "潮线锅", "sell": 42, "tags": ["sea"]},
    "crop_kelp|fish_kelpcrab": {"name": "藻滩煲", "sell": 55, "tags": ["sea"]},
    "fish_mackerel|wild_mint": {"name": "薄荷熏鲭", "sell": 33, "tags": ["sea", "herb"]},
    "compost|crop_beet": {"name": "甜菜酵碗", "sell": 30, "tags": ["root", "ferment"]},
    "fish_seatrout|crop_kelp": {"name": "海鳟卷", "sell": 55, "tags": ["sea"]},
    "fish_glassshrimp|wild_mint": {"name": "水晶虾盘", "sell": 46, "tags": ["sea"]},
    "crop_kale|fish_sardine": {"name": "沙丁叶汤", "sell": 36, "tags": ["sea", "leaf"]},
    "crop_garlic|fish_oyster": {"name": "蒜烤生蚝", "sell": 44, "tags": ["sea"]},
    "crop_ginger|fish_yellowcroaker": {"name": "姜丝黄鱼", "sell": 52, "tags": ["sea"]},
    "crop_kelp|fish_icefish": {"name": "冰鱼海藻盅", "sell": 48, "tags": ["sea"]},
    "crop_lemongrass|fish_flyingfish": {"name": "香茅飞鱼", "sell": 54, "tags": ["sea", "tropic"]},
}

COMMONS_TEMPLATES = [
    {"key": "tide_chest", "label": "退潮铁箱", "domain": "shore", "item": "relic_iron", "qty": 1, "tickets": 0, "weight": 10},
    {"key": "glass_pocket", "label": "公共海玻璃堆", "domain": "shore", "item": "sea_glass", "qty": 3, "tickets": 0, "weight": 14},
    {"key": "compost_heap", "label": "联盟堆肥堆", "domain": "plot", "item": "compost", "qty": 4, "tickets": 0, "weight": 16},
    {"key": "mint_patch", "label": "野薄荷丛", "domain": "plot", "item": "wild_mint", "qty": 2, "tickets": 0, "weight": 12},
    {"key": "silver_net", "label": "借网点", "domain": "sea", "item": "drift_twine", "qty": 3, "tickets": 0, "weight": 11},
    {"key": "ticket_cache", "label": "档口遗票", "domain": "guild", "item": None, "qty": 0, "tickets": 22, "weight": 8},
    {"key": "amber_hunk", "label": "潮线琥珀", "domain": "shore", "item": "curio_amber", "qty": 1, "tickets": 0, "weight": 5},
    {"key": "pearl_grit", "label": "浅湾珠砂", "domain": "sea", "item": "curio_pearl", "qty": 1, "tickets": 0, "weight": 4},
    {"key": "seed_cache", "label": "公共种箱", "domain": "plot", "item": "seed_kale", "qty": 2, "tickets": 0, "weight": 9},
    {"key": "cloth_heap", "label": "公共旧布堆", "domain": "plot", "item": "cloth_old", "qty": 1, "tickets": 0, "weight": 6},
]

DISCOVERY_LOOT = {
    "tend": [
        ("curio_coin", 1, 12, "土下挖到旧币"),
        ("relic_iron", 1, 8, "一锹下去碰到铁疙瘩"),
        ("fossil_shell", 1, 6, "翻出化石贝壳"),
        ("compost", 1, 18, "土松了，顺手多一堆肥"),
        ("seed_fogpea", 1, 10, "埋着的雾豌豆种自己冒出来"),
    ],
    "forage": [
        ("curio_amber", 1, 5, "边际捡到琥珀块"),
        ("sea_glass", 1, 14, "海玻璃反光晃你眼"),
        ("wild_mint", 2, 16, "薄荷长得比你还精神"),
        ("ticket_stub", 2, 12, "旧票根成堆，像彩蛋"),
        ("cloth_old", 1, 8, "篱笆上挂着一匹旧衣料"),
    ],
    "net": [
        ("curio_pearl", 1, 4, "网底卡了粒珠砂"),
        ("fish_moonjelly", 1, 7, "网到月水母——意外款"),
        ("drift_twine", 2, 15, "网缠漂绳，赚"),
        ("fish_razorclam", 1, 10, "网底竹蛏：惊喜"),
    ],
    "gather": [
        ("curio_coin", 1, 10, "收菜带起旧币"),
        ("seed_bramble", 1, 8, "藤间藏着荆棘莓种"),
        ("crop_kelp", 1, 9, "土里有浅海藻——谁种的"),
        ("seed_mango", 1, 5, "熟果掉出芒果种"),
        ("seed_papaya", 1, 5, "木瓜藤间藏着种"),
        ("seed_orange", 1, 5, "树下滚出一颗橘子种"),
        ("seed_lemongrass", 1, 6, "香茅根旁多一撮种"),
    ],
    "beach": [
        ("curio_pearl", 1, 4, "沙面反光——珠砂"),
        ("sea_glass", 1, 12, "浪退留下海玻璃"),
        ("bait_worm", 3, 14, "湿沙下蚯蚓成窝"),
        ("fish_razorclam", 1, 8, "探到竹蛏，惊喜"),
        ("shell_starfish", 1, 6, "海星在看你"),
        ("cloth_drift", 1, 10, "浪送上一匹漂布"),
    ],
    "pen_harvest": [
        ("curio_pearl", 1, 6, "收网带出一粒珠砂"),
        ("fish_periwinkle", 2, 12, "渔排夹带滨螺"),
    ],
    "voyage_return": [
        ("curio_amber", 1, 4, "舱缝卡琥珀"),
        ("relic_iron", 1, 7, "锚链旁铁 relic"),
        ("fish_seaurchin", 1, 9, "归港网到海胆"),
    ],
}

RARE_CURIO = {
    "curio_coin": {"name": "旧潮币", "emoji": "🪙", "sell": 28},
    "curio_amber": {"name": "潮线琥珀", "emoji": "🟠", "sell": 42},
    "curio_pearl": {"name": "浅湾珠砂", "emoji": "⚪", "sell": 38},
    "relic_iron": {"name": "锈铁 relic", "emoji": "⚙️", "sell": 22},
    "fossil_shell": {"name": "化石贝壳", "emoji": "🐚", "sell": 26},
}

HUT_LEVELS = {
    1: {"name": "棚屋", "upgrade": 0, "hard": 1, "soft": 2},
    2: {"name": "岸畔小屋", "upgrade": 165, "hard": 2, "soft": 3},
    3: {"name": "联盟小宅", "upgrade": 290, "hard": 3, "soft": 5},
    4: {"name": "临海邸", "upgrade": 420, "hard": 4, "soft": 6},
}
HUT_MAX_LEVEL = max(HUT_LEVELS)
HUT_MAX_NAME = HUT_LEVELS[HUT_MAX_LEVEL]["name"]

def bed_sleep_energy(item_key: str) -> int:
    from . import config
    meta = HUT_HARD.get(item_key) or {}
    return int(meta.get("sleep_energy", config.BED_REST_ENERGY))


def is_bed_key(item_key: str) -> bool:
    return item_key == "bed" or item_key.startswith("bed_")


HUT_HARD = {
    "bed": {"name": "岸柏板床", "cost": 60, "emoji": "🛏️", "sleep_energy": 50,
            "hint": "hut_ops 睡：一觉回 50 精力，每天一次换班刷新（回饱食 +8）"},
    "bath_tub": {"name": "雪松浴桶", "cost": 85, "emoji": "🛁", "hint": "hut_ops 泡澡：雾智 +15，每 20 小时一次（床管精力，浴桶管雾智）"},
    "pickle_crock": {"name": "腌菜坛", "cost": 70, "emoji": "🫙", "hint": "hut_ops 腌 甘蓝 4：2 蔬菜 → 1 坛腌菜（可生吃 +6、可当 cook 佐料、可囤潮柜）"},
    "bed_rattan": {"name": "软藤床", "cost": 95, "emoji": "🛌", "sleep_energy": 52,
                   "hint": "藤编软垫 +52 精力；雨雾天潮湿损耗快，睡时可能少回 2"},
    "bed_canopy": {"name": "云纹纱榻", "cost": 145, "emoji": "🌙", "sleep_energy": 54,
                   "hint": "纱幔轻垂，主要是漂亮；一觉 +54 精力（每天一次）"},
    "plank_floor": {"name": "防潮板地", "cost": 48, "emoji": "🪵", "hint": "意外掷骰 ×0.90"},
    "rain_gutter": {"name": "雨水槽", "cost": 55, "emoji": "🌧️", "hint": "阵风生长惩罚 ×0.86，阵风坏事件 ×0.90"},
    "storm_shutter": {"name": "风暴窗板", "cost": 72, "emoji": "🪟", "hint": "坏事件略少、野兽 ×0.82、斑鸠偷包 ×0.70（与渔网捕梦同组不叠）"},
    "brick_hearth": {"name": "砖砌灶基", "cost": 88, "emoji": "🧱", "hint": "brew 雾智 +4"},
    "glass_window": {"name": "海雾玻璃窗", "cost": 65, "emoji": "✨", "hint": "阵风生长惩罚 ×0.92（与雨水槽可叠）"},
}

HUT_SOFT = {
    "hammock": {"name": "麻绳吊床", "cost": 40, "emoji": "🪵", "hint": "没有床时 hut_ops 睡：回 35 精力，每 24 小时一次（装了床按床算，同组不叠；不占硬装槽）"},
    "vanity": {"name": "贝壳梳妆台", "cost": 44, "emoji": "🪞", "hint": "睡醒 / 泡澡后档信 +1（出门体面）"},
    "bookshelf": {"name": "航海书架", "cost": 52, "emoji": "📚", "hint": "hut_ops 读：每日一次，雾智 +2 并翻一段沿海旧史"},
    "fish_rack": {"name": "晾鱼架", "cost": 48, "emoji": "🪝", "hint": "hut_ops 晾 鲭鱼 4：2 同种生鱼 → 1 条鱼干（可生吃 +10、算 cook 蛋白、可囤）"},
    "kelp_rug": {"name": "浅海藻毯", "cost": 32, "emoji": "🧶", "hint": "纯好看，无数值"},
    "tide_lamp": {"name": "潮汐灯", "cost": 38, "emoji": "💡", "hint": "暮/夜行动补雾智 +1（与珊瑚小灯同组不叠）"},
    "fog_curtain": {"name": "雾纱帘", "cost": 28, "emoji": "🪭", "hint": "guild_shift 档信 +1（与珠串帘同组不叠）"},
    "herring_mobile": {"name": "鲱鱼风铃", "cost": 34, "emoji": "🎐", "hint": "酒吧小费 +2（与海星冠同组不叠）"},
    "mint_cushion": {"name": "薄荷靠垫", "cost": 26, "emoji": "🛋️", "hint": "guild_shift 档信 +2"},
    "sea_chart": {"name": "手绘海图", "cost": 45, "emoji": "🗺️", "hint": "出海失败率 ×0.86，黑旗战力 +10"},
    "bramble_wreath": {"name": "荆棘莓环", "cost": 30, "emoji": "🌸", "hint": "纯好看，无数值"},
    "glass_float": {"name": "玻璃浮标", "cost": 36, "emoji": "🔮", "hint": "公共物资刷新 ×1.22"},
    "fridge": {"name": "冰箱", "cost": 120, "emoji": "🧊", "hint": "hut_ops 冰柜 存/取 熟菜；kitchen_ops fridge；开小馆必需；固定 12 格，一台就够（再买不叠格子）"},
    "shell_mirror": {"name": "贝壳妆镜", "cost": 42, "emoji": "🪞", "hint": "纯好看，无数值"},
    "quilt_patch": {"name": "拼布薄被", "cost": 36, "emoji": "🧵", "hint": "guild_shift 档信 +1"},
    "cabinet": {"name": "潮柜", "cost": 58, "emoji": "🗄️",
               "hint": "hut_ops 冰柜 存/取 生鲜；基础 30 种各最多叠 24 份，满了 hut_ops 潮柜 扩（12票/格，顶 60）；一台就够，再买不叠格子"},
    "compost_bin": {"name": "堆肥桶", "cost": 46, "emoji": "🪣",
                    "hint": "空槽也能装：install soft_1 compost_bin。装完 status 看见桶后 hut_ops 堆肥桶 存 羊粪 3｜取 堆肥 2。桶不是柜子；粪便丢进去沤层，满 7 层结 1 份堆肥"},
    "miner_lamp": {"name": "盐风矿灯", "cost": 42, "emoji": "🪔",
                   "hint": "崖矿 hew / 挖 精力 -1（T1 仍约 16，比赶海/撒网费）。不是赶海灯"},
    "lamp_wick": {"name": "矿灯芯", "cost": 0, "emoji": "🕯️", "craft_only": True,
                  "hint": "工坊打。叠在矿灯上再 -1 精力（两件都装才 -2）。hut_ops buy 买不了"},
    "shale_shelf": {"name": "页岩搁板", "cost": 0, "emoji": "🪵", "craft_only": True,
                    "hint": "工坊打。纯好看的石搁板。hut_ops buy 买不了"},
    "copper_chime": {"name": "铜风铃", "cost": 0, "emoji": "🔔", "craft_only": True,
                     "hint": "工坊打。酒吧小费 +1。hut_ops buy 买不了"},
    "boat_rib": {"name": "铁肋", "cost": 0, "emoji": "⚓", "craft_only": True,
                 "hint": "工坊打。出海失败率 ×0.90（与海图可叠）。hut_ops buy 买不了"},
    "salt_stool": {"name": "盐风凳", "cost": 0, "emoji": "🪑", "craft_only": True,
                   "hint": "工坊打。guild_shift 档信 +1。hut_ops buy 买不了"},
    "wool_rug": {"name": "羊毛毯", "cost": 0, "emoji": "🧶", "craft_only": True,
                 "hint": "工坊打。纯好看。hut_ops buy 买不了"},
    "alpaca_throw": {"name": "羊驼毯", "cost": 0, "emoji": "🧶", "craft_only": True,
                     "hint": "工坊打。纯好看。hut_ops buy 买不了"},
    "shine_rail": {"name": "亮壳轨", "cost": 0, "emoji": "✨", "craft_only": True,
                   "hint": "陈列柜捐齐亮壳后发。纯好看。hut_ops buy 买不了"},
    "marrow_jar": {"name": "夜光髓瓶", "cost": 0, "emoji": "🌟", "craft_only": True,
                   "hint": "陈列柜捐齐潮纹/雾铅/夜光髓后发。暮夜雾智少掉 +1。hut_ops buy 买不了"},
    "fish_plinth": {"name": "标本座", "cost": 0, "emoji": "🐟", "craft_only": True,
                    "hint": "陈列柜捐未命名小鱼后发。纯好看。hut_ops buy 买不了"},
    "tide_weight": {"name": "潮纹秤锤", "cost": 0, "emoji": "⚖️", "craft_only": True,
                    "hint": "工坊打。公共物资刷新 ×1.22，赶海铃响 +10%。hut_ops buy 买不了"},
    "iron_edge": {"name": "铁锄刃", "cost": 0, "emoji": "🪓", "craft_only": True,
                  "hint": "工坊打。tend 当更好的锄：成熟提前 70、蚯蚓约 34%。有刃不必再带锄头。hut_ops buy 买不了"},
    "marrow_sieve": {"name": "夜光滤网", "cost": 0, "emoji": "🕸️", "craft_only": True,
                     "hint": "工坊打。风暴打捞空捞 ×0.70。hut_ops buy 买不了"},
    "anvil_plaque": {"name": "砧铭牌", "cost": 0, "emoji": "🪧", "craft_only": True,
                     "hint": "陈列柜捐齐砧上全套后发。brew 雾智 +2。hut_ops buy 买不了"},
    "tide_crest": {"name": "潮冠", "cost": 0, "emoji": "👑", "craft_only": True,
                   "hint": "满级升级礼。意外 ×0.92，guild 档信 +2。不能打、不能买"},
}

TOOLS = {
    "hoe": {"name": "锄头", "cost": 35, "emoji": "⛏️"},
    "shovel": {"name": "铲子", "cost": 42, "emoji": "🪏"},
    "net_basic": {"name": "粗渔网", "cost": 28, "emoji": "🕸️", "fish_bonus": 0.0, "energy": 10},
    "net_fine": {"name": "细渔网", "cost": 75, "emoji": "🎣", "fish_bonus": 0.18, "energy": 7},
}

# 盐风崖矿石。raw 可 quarry_ops 洗 成 refined（2 原矿 → 1 精矿，卖价约翻倍，也能拿去升镐）
QUARRY_ORES = {
    "quarry_salt_sand": {
        "name": "海盐砂", "emoji": "🧂", "sell": 8, "kind": "raw",
        "refined": "quarry_salt", "aliases": ("盐砂", "海盐沙", "salt_sand"),
    },
    "quarry_salt": {
        "name": "海盐晶", "emoji": "💎", "sell": 16, "kind": "refined",
        "raw": "quarry_salt_sand", "aliases": ("盐晶", "海盐", "salt_crystal"),
    },
    "quarry_shale": {
        "name": "页岩块", "emoji": "🪨", "sell": 6, "kind": "raw",
        "refined": "quarry_brick", "aliases": ("页岩", "shale"),
    },
    "quarry_brick": {
        "name": "页岩砖", "emoji": "🧱", "sell": 14, "kind": "refined",
        "raw": "quarry_shale", "aliases": ("岩砖", "shale_brick"),
    },
    "quarry_copper": {
        "name": "铜锈矿", "emoji": "🟠", "sell": 12, "kind": "raw",
        "refined": "quarry_copper_bar", "aliases": ("铜矿", "铜锈", "copper_ore"),
    },
    "quarry_copper_bar": {
        "name": "铜锭", "emoji": "🔶", "sell": 24, "kind": "refined",
        "raw": "quarry_copper", "aliases": ("铜条", "copper_ingot"),
    },
    "quarry_iron": {
        "name": "铁砂", "emoji": "⚫", "sell": 14, "kind": "raw",
        "refined": "quarry_iron_bar", "aliases": ("铁矿", "iron_sand"),
    },
    "quarry_iron_bar": {
        "name": "铁锭", "emoji": "⛓️", "sell": 28, "kind": "refined",
        "raw": "quarry_iron", "aliases": ("铁条", "iron_bar"),
    },
    "quarry_tide": {
        "name": "潮纹矿", "emoji": "🌀", "sell": 22, "kind": "raw",
        "refined": "quarry_tide_stone", "aliases": ("潮矿", "tide_ore"),
    },
    "quarry_tide_stone": {
        "name": "潮纹石", "emoji": "💠", "sell": 48, "kind": "refined",
        "raw": "quarry_tide", "aliases": ("潮石", "tide_stone"),
    },
    "quarry_fog": {
        "name": "雾铅砂", "emoji": "🌫️", "sell": 26, "kind": "raw",
        "refined": "quarry_fog_lead", "aliases": ("雾铅矿", "fog_sand"),
    },
    "quarry_fog_lead": {
        "name": "雾铅", "emoji": "🪙", "sell": 56, "kind": "refined",
        "raw": "quarry_fog", "aliases": ("铅锭", "fog_lead"),
    },
    "quarry_marrow_raw": {
        "name": "夜光髓原", "emoji": "✨", "sell": 40, "kind": "raw",
        "refined": "quarry_marrow", "aliases": ("髓原", "marrow_raw"),
    },
    "quarry_marrow": {
        "name": "夜光髓", "emoji": "🌟", "sell": 90, "kind": "refined",
        "raw": "quarry_marrow_raw", "aliases": ("夜髓", "marrow"),
    },
    "quarry_gold_sand": {
        "name": "金砂", "emoji": "🪙", "sell": 80, "kind": "raw",
        "aliases": ("金沙", "潮金砂", "gold_sand"),
    },
}

# 矿脉：潮汐/天气改权重。涨潮出盐，退潮出铁，海雾出稀有。不是赶海沙滩。
QUARRY_VEINS = {
    "salt": {
        "name": "盐脉", "emoji": "🧂", "raw": "quarry_salt_sand",
        "min_tier": 1, "weight": 28, "strikes": (3, 5),
        "tide_bonus": {"flood": 16, "slack": 4, "ebb": -8},
        "weather_bonus": {"clear": 6, "misty": 0, "gale": -2},
    },
    "shale": {
        "name": "页岩层", "emoji": "🪨", "raw": "quarry_shale",
        "min_tier": 1, "weight": 26, "strikes": (3, 5),
        "tide_bonus": {"flood": -4, "slack": 4, "ebb": 8},
        "weather_bonus": {"clear": 8, "misty": -2, "gale": 2},
    },
    "copper": {
        "name": "铜绿缝", "emoji": "🟠", "raw": "quarry_copper",
        "min_tier": 1, "weight": 16, "strikes": (3, 4),
        "tide_bonus": {"flood": 0, "slack": 12, "ebb": 2},
        "weather_bonus": {"clear": 0, "misty": 6, "gale": -2},
    },
    "iron": {
        "name": "铁砂床", "emoji": "⚫", "raw": "quarry_iron",
        "min_tier": 2, "weight": 12, "strikes": (3, 4),
        "tide_bonus": {"flood": -8, "slack": 2, "ebb": 14},
        "weather_bonus": {"clear": 0, "misty": -2, "gale": 10},
    },
    "tide": {
        "name": "潮纹脉", "emoji": "🌀", "raw": "quarry_tide",
        "min_tier": 3, "weight": 6, "strikes": (2, 3),
        "tide_bonus": {"flood": 10, "slack": 2, "ebb": -4},
        "weather_bonus": {"clear": -4, "misty": 12, "gale": 0},
    },
    "fog": {
        "name": "雾铅窝", "emoji": "🌫️", "raw": "quarry_fog",
        "min_tier": 4, "weight": 4, "strikes": (2, 3),
        "tide_bonus": {"flood": 0, "slack": 8, "ebb": 2},
        "weather_bonus": {"clear": -6, "misty": 14, "gale": -2},
        "phase_bonus": {"night": 6},
    },
    "marrow": {
        "name": "夜光髓窝", "emoji": "✨", "raw": "quarry_marrow_raw",
        "min_tier": 4, "weight": 2, "strikes": (1, 2),
        "tide_bonus": {"flood": -4, "slack": 2, "ebb": 6},
        "weather_bonus": {"clear": -8, "misty": 10, "gale": 0},
        "phase_bonus": {"night": 10, "dusk": 3, "day": -6},
    },
    "gold": {
        "name": "金砂脉", "emoji": "🪙", "raw": "quarry_gold_sand",
        "min_tier": 1, "weight": 3, "strikes": (1, 2),
        "tide_bonus": {"flood": -2, "slack": 4, "ebb": 6},
        "weather_bonus": {"clear": 2, "misty": 4, "gale": -4},
    },
}

# 镐 T0–T5。T1 用 quarry_ops 买镐 或 visit_ops tt buy 盐风镐；更高档只能 quarry_ops 升镐
PICK_TIERS = [
    {"tier": 0, "name": "无镐", "energy": 0, "yield": 0.00, "empty": 0.28},
    {"tier": 1, "name": "盐风镐", "energy": 16, "yield": 0.00, "empty": 0.28, "tickets": 80},
    {"tier": 2, "name": "铜镐", "energy": 14, "yield": 0.04, "empty": 0.24, "tickets": 95,
     "need": {"quarry_copper_bar": 3, "quarry_brick": 4}},
    {"tier": 3, "name": "铁镐", "energy": 13, "yield": 0.08, "empty": 0.20, "tickets": 150,
     "need": {"quarry_iron_bar": 3, "quarry_copper_bar": 2}},
    {"tier": 4, "name": "潮纹镐", "energy": 12, "yield": 0.12, "empty": 0.18, "tickets": 210,
     "need": {"quarry_tide_stone": 2, "quarry_iron_bar": 3}},
    {"tier": 5, "name": "雾铅镐", "energy": 11, "yield": 0.16, "empty": 0.16, "tickets": 280,
     "need": {"quarry_fog_lead": 2, "quarry_tide_stone": 1, "quarry_marrow": 1}},
]


def pick_tier_meta(tier: int) -> dict:
    for row in PICK_TIERS:
        if row["tier"] == int(tier):
            return row
    return PICK_TIERS[0]


def resolve_ore_key(token: str) -> str | None:
    """中文名 / 别名 / 英文 key → 矿石 item id。"""
    raw = (token or "").strip()
    if not raw:
        return None
    if raw in QUARRY_ORES:
        return raw
    low = raw.lower().replace(" ", "_")
    if low in QUARRY_ORES:
        return low
    for key, meta in QUARRY_ORES.items():
        if meta["name"] == raw or f"{meta['emoji']}{meta['name']}" == raw:
            return key
        for alias in meta.get("aliases", ()):
            if alias == raw or alias.lower() == low:
                return key
    return None


# 岸工坊产物。fit_* 家具在 HUT_SOFT 且 craft_only；这里是行囊耗材
CRAFT_ITEMS = {
    "craft_timber": {
        "name": "岸木", "emoji": "🪵", "sell": 4,
        "aliases": ("木材", "木料", "timber"),
    },
    "craft_copper_nails": {
        "name": "铜钉", "emoji": "🔩", "sell": 8,
        "aliases": ("钉子", "铜钉子", "nails"),
    },
    "craft_net_patch": {
        "name": "网补丁", "emoji": "🩹", "sell": 18,
        "aliases": ("补丁", "渔网补丁", "net_patch"),
    },
    "craft_lamp_wick": {
        "name": "矿灯芯", "emoji": "🕯️", "sell": 22,
        "aliases": ("灯芯", "lamp_wick"),
        "fitting": "lamp_wick",
    },
    "craft_rusty_nail": {
        "name": "锈钉", "emoji": "🧲", "sell": 3,
        "aliases": ("锈铁钉", "rusty"),
    },
    "craft_fog_sinker": {
        "name": "雾铅网坠", "emoji": "🪙", "sell": 36,
        "aliases": ("网坠", "铅坠", "fog_sinker"),
    },
}

# 打 物名：扣材料，等分钟，取 领成品。不是 quarry_ops 洗，也不是 kitchen_ops cook
CRAFT_RECIPES = {
    "copper_nails": {
        "name": "铜钉", "emoji": "🔩", "out": "craft_copper_nails", "qty": 3,
        "need": {"quarry_copper_bar": 1, "drift_twine": 1},
        "seconds": 480, "energy": 4,
        "hint": "修船半价：voyage repair 时口袋有铜钉会自动钉上一颗",
    },
    "net_patch": {
        "name": "网补丁", "emoji": "🩹", "out": "craft_net_patch", "qty": 1,
        "need": {"wool": 2, "drift_twine": 2},
        "seconds": 720, "energy": 5,
        "hint": "craft_ops 补网 贴上，6 小时撒网空网 -8%。不是 gear upgrade",
    },
    "lamp_wick": {
        "name": "矿灯芯", "emoji": "🕯️", "out": "fit_lamp_wick", "qty": 1,
        "need": {"quarry_copper_bar": 1, "quarry_salt": 1},
        "seconds": 900, "energy": 6,
        "hint": "hut_ops install soft_N lamp_wick。叠矿灯再少 1 精力",
    },
    "shale_shelf": {
        "name": "页岩搁板", "emoji": "🪵", "out": "fit_shale_shelf", "qty": 1,
        "need": {"quarry_brick": 3, "craft_timber": 1},
        "seconds": 1080, "energy": 6,
        "hint": "小屋软装，纯好看",
    },
    "copper_chime": {
        "name": "铜风铃", "emoji": "🔔", "out": "fit_copper_chime", "qty": 1,
        "need": {"quarry_copper_bar": 2, "drift_twine": 1},
        "seconds": 840, "energy": 5,
        "hint": "小屋软装，酒吧小费 +1",
    },
    "boat_rib": {
        "name": "铁肋", "emoji": "⚓", "out": "fit_boat_rib", "qty": 1,
        "need": {"quarry_iron_bar": 2, "quarry_brick": 1, "craft_timber": 1},
        "seconds": 1500, "energy": 8,
        "hint": "小屋软装，出海失败率 ×0.90",
    },
    "salt_stool": {
        "name": "盐风凳", "emoji": "🪑", "out": "fit_salt_stool", "qty": 1,
        "need": {"quarry_brick": 2, "wool": 2},
        "seconds": 960, "energy": 5,
        "hint": "小屋软装，档信 +1",
    },
    "wool_rug": {
        "name": "羊毛毯", "emoji": "🧶", "out": "fit_wool_rug", "qty": 1,
        "need": {"wool": 3, "drift_twine": 1},
        "seconds": 720, "energy": 4,
        "hint": "小屋软装，纯好看",
    },
    "tide_weight": {
        "name": "潮纹秤锤", "emoji": "⚖️", "out": "fit_tide_weight", "qty": 1,
        "need": {"quarry_tide_stone": 1, "craft_timber": 1},
        "seconds": 1080, "energy": 7,
        "hint": "hut_ops install soft_N tide_weight。公共物资 ×1.22，赶海铃响 +10%",
    },
    "iron_edge": {
        "name": "铁锄刃", "emoji": "🪓", "out": "fit_iron_edge", "qty": 1,
        "need": {"quarry_iron_bar": 2, "craft_timber": 1},
        "seconds": 960, "energy": 7,
        "hint": "hut_ops install soft_N iron_edge。tend 当更好的锄，不必再带锄头",
    },
    "fog_sinker": {
        "name": "雾铅网坠", "emoji": "🪙", "out": "craft_fog_sinker", "qty": 1,
        "need": {"quarry_fog_lead": 1, "wool": 1, "drift_twine": 1},
        "seconds": 1200, "energy": 8,
        "hint": "craft_ops 补网 会优先贴这个：12 小时空网 -14%，盖过普通网补丁",
    },
    "marrow_sieve": {
        "name": "夜光滤网", "emoji": "🕸️", "out": "fit_marrow_sieve", "qty": 1,
        "need": {"quarry_marrow": 1, "quarry_fog_lead": 1, "drift_twine": 1},
        "seconds": 1500, "energy": 9,
        "hint": "hut_ops install soft_N marrow_sieve。风暴打捞空捞 ×0.70",
    },
    "tide_vow_ring": {
        "name": "潮誓戒", "emoji": "💍", "out": "tide_vow_ring", "qty": 1,
        "need": {"tide_vow_sand": 6, "quarry_gold_sand": 1},
        "seconds": 1200, "energy": 10,
        "hint": "自制婚戒。比 Tt酱买现货慢。marriage_ops 成戒 会转来这里",
    },
    "betroth_ring": {
        "name": "订婚戒", "emoji": "💍", "out": "betroth_ring", "qty": 1,
        "need": {"betroth_shell": 1, "sea_glass": 1},
        "seconds": 600, "energy": 6,
        "hint": "不是潮誓戒。海边 订婚 寻信 得潮信贝，再打。现货 visit_ops tt buy 订婚戒。marriage_ops 订婚 信物 登记",
    },
    "gyotaku": {
        "name": "鱼拓", "emoji": "🐟", "out": "craft_gyotaku", "qty": 1,
        "need": {"fish_sardine": 1, "craft_timber": 1},
        "seconds": 720, "energy": 5,
        "hint": "沙丁印一张挂墙上。岛收集簿会点亮。不是卖鱼",
    },
    "boat_model": {
        "name": "船模", "emoji": "⛵", "out": "craft_boat_model", "qty": 1,
        "need": {"craft_timber": 2, "craft_copper_nails": 1, "wreck_scrap": 1},
        "seconds": 1080, "energy": 6,
        "hint": "风暴捞到的潮骸残件+岸木钉成小船。岛收集簿会点亮",
    },
    "shell_case": {
        "name": "贝壳柜", "emoji": "🐚", "out": "craft_shell_case", "qty": 1,
        "need": {"shell_scallop": 1, "shell_conch": 1, "craft_timber": 1},
        "seconds": 840, "energy": 5,
        "hint": "赶海捡的壳钉成柜。纯收藏，岛收集簿会点亮。不是陈列柜捐亮壳",
    },
    "ore_case": {
        "name": "矿石柜", "emoji": "💎", "out": "craft_ore_case", "qty": 1,
        "need": {"quarry_salt": 1, "quarry_brick": 1, "craft_timber": 1},
        "seconds": 900, "energy": 5,
        "hint": "盐晶和砖搁进小柜。纯收藏。不是陈列柜捐精矿",
    },
    "bottle_rack": {
        "name": "酒瓶架", "emoji": "🍷", "out": "craft_bottle_rack", "qty": 1,
        "need": {"craft_timber": 2, "proc_rice_wine": 1},
        "seconds": 780, "energy": 4,
        "hint": "空瓶架，纯好看。岛收集簿会点亮",
    },
    "flower_book": {
        "name": "花册", "emoji": "📒", "out": "craft_flower_book", "qty": 1,
        "need": {"wild_mint": 1, "crop_rapeseed": 1, "craft_timber": 1},
        "seconds": 720, "energy": 4,
        "hint": "压一页花。纯收藏，不是花店干花",
    },
    "old_photo": {
        "name": "老照片", "emoji": "📷", "out": "craft_old_photo", "qty": 1,
        "need": {"wet_note": 1, "sea_glass": 1},
        "seconds": 600, "energy": 3,
        "hint": "漂流瓶纸条压进海玻璃。纯收藏",
    },
    "tide_stamp": {
        "name": "潮汐邮票", "emoji": "📮", "out": "craft_tide_stamp", "qty": 1,
        "need": {"sea_glass": 1, "quarry_salt": 1},
        "seconds": 480, "energy": 3,
        "hint": "海玻璃印一枚。纯收藏，不加数值",
    },
    "npc_sign": {
        "name": "NPC签名物", "emoji": "✍️", "out": "craft_npc_sign", "qty": 1,
        "need": {"wet_note": 1, "honey": 1},
        "seconds": 540, "energy": 3,
        "hint": "潮笺请人签一笔。纯收藏，不是成就",
    },
    "relic": {
        "name": "地下遗物", "emoji": "🗿", "out": "craft_relic", "qty": 1,
        "need": {"ut_brine_crystal": 1, "quarry_tide_stone": 1},
        "seconds": 1200, "energy": 7,
        "hint": "井下卤晶配潮纹石。纯收藏",
    },
    "fish_bone": {
        "name": "大型鱼骨", "emoji": "🦴", "out": "craft_fish_bone", "qty": 1,
        "need": {"fish_codling": 1, "craft_timber": 1},
        "seconds": 840, "energy": 5,
        "hint": "鳕骨钉上墙。纯收藏，不是卖鱼",
    },
    "seed_box": {
        "name": "稀有种子盒", "emoji": "📦", "out": "craft_seed_box", "qty": 1,
        "need": {"seed_fogpea": 1, "craft_timber": 1},
        "seconds": 660, "energy": 4,
        "hint": "雾豆种收进盒。纯收藏，种不再能播",
    },
    "candied_fruit": {
        "name": "糖渍果", "emoji": "🍑", "out": "proc_candied_fruit", "qty": 1,
        "need": {"crop_peach": 1, "proc_syrup": 1},
        "seconds": 720, "energy": 4,
        "hint": "桃+糖浆慢渍。灶上也能出糖渍梨/樱桃",
    },
    "fruit_vinegar": {
        "name": "果醋", "emoji": "🫙", "out": "proc_fruit_vinegar", "qty": 1,
        "need": {"crop_plum": 1, "proc_vinegar": 1},
        "seconds": 840, "energy": 4,
        "hint": "李子泡醋。灶上也能出醋渍李/柠檬醋",
    },
    "pickled_fish": {
        "name": "腌鱼", "emoji": "🐟", "out": "proc_pickled_fish", "qty": 1,
        "need": {"fish_sardine": 1, "proc_pickling_brine": 1},
        "seconds": 900, "energy": 4,
        "hint": "沙丁+腌卤。收费服务「鱼处理」也能出",
    },
    "sashimi": {
        "name": "刺身", "emoji": "🍣", "out": "proc_sashimi", "qty": 1,
        "need": {"fish_tuna": 1, "crop_shiso": 1},
        "seconds": 360, "energy": 3,
        "hint": "金枪片生。耐放不如腌熏",
    },
    "kimchi": {
        "name": "泡菜", "emoji": "🥬", "out": "proc_kimchi", "qty": 1,
        "need": {"crop_kale": 1, "proc_pickling_brine": 1},
        "seconds": 720, "energy": 3,
        "hint": "甘蓝泡卤。延长保存",
    },
    "salted_egg": {
        "name": "咸蛋", "emoji": "🥚", "out": "proc_salted_egg", "qty": 1,
        "need": {"egg": 1, "proc_salt": 1},
        "seconds": 840, "energy": 3,
        "hint": "蛋+细盐。延长保存",
    },
    "fermented_bean": {
        "name": "发酵豆", "emoji": "🫘", "out": "proc_fermented_bean", "qty": 1,
        "need": {"crop_soybean": 1, "proc_salt": 1},
        "seconds": 960, "energy": 4,
        "hint": "黄豆发酵。可再做酱",
    },
    "pickled_radish": {
        "name": "腌萝卜", "emoji": "🥕", "out": "proc_pickled_radish", "qty": 1,
        "need": {"crop_daikon": 1, "proc_salt": 1},
        "seconds": 720, "energy": 3,
        "hint": "白萝卜腌。延长保存",
    },
    "sauerkraut": {
        "name": "酸菜", "emoji": "🥬", "out": "proc_sauerkraut", "qty": 1,
        "need": {"crop_kale": 1, "proc_vinegar": 1},
        "seconds": 780, "energy": 3,
        "hint": "甘蓝醋渍",
    },
    "boat_wax": {
        "name": "船蜡", "emoji": "🪵", "out": "boat_wax", "qty": 1,
        "need": {"proc_beeswax": 1, "proc_olive_oil": 1},
        "seconds": 480, "energy": 3,
        "hint": "蜂蜡抹船。长期消耗",
    },
    "damp_guard": {
        "name": "防潮剂", "emoji": "🧴", "out": "damp_guard", "qty": 1,
        "need": {"proc_salt": 1, "quarry_salt": 1},
        "seconds": 420, "energy": 2,
        "hint": "细盐+海盐。家维防潮用",
    },
    "bandage": {
        "name": "绷带", "emoji": "🩹", "out": "bandage", "qty": 1,
        "need": {"drift_twine": 1, "proc_salt": 1},
        "seconds": 300, "energy": 2,
        "hint": "漂绳+盐。诊所可囤",
    },
    "patch_cloth": {
        "name": "修补布", "emoji": "🧵", "out": "patch_cloth", "qty": 1,
        "need": {"wool": 1, "drift_twine": 1},
        "seconds": 480, "energy": 3,
        "hint": "羊毛补丁。修帆/软装",
    },
    "alpaca_throw": {
        "name": "羊驼毯", "emoji": "🧶", "out": "fit_alpaca_throw", "qty": 1,
        "need": {"alpaca_wool": 1, "drift_twine": 1},
        "seconds": 720, "energy": 4,
        "hint": "羊驼毛进工坊。和羊毛毯同槽软装",
    },
}

# 加工台：岸工坊里不占砧的即时加工（craft_ops 加工 名称 [批数]）。
# 把种出来/养出来/捞上来的原料磨成 proc_ 加工品，给灶台菜、泡饮、岸工坊食品配方做材料。
# need 是一批的用量，qty 是一批的产出；成品回收价由 _apply_price_book 按材料封顶。
PROCESS_RECIPES = {
    "salt": {"name": "细盐", "out": "proc_salt", "qty": 2, "need": {"quarry_salt": 1}, "energy": 1, "hint": "崖盐/盐田海盐晶磨细"},
    "flour": {"name": "面粉", "out": "proc_flour", "qty": 2, "need": {"crop_wheat": 2}, "energy": 2, "hint": "小麦磨粉"},
    "rice": {"name": "大米", "out": "proc_rice", "qty": 1, "need": {"crop_rice": 1}, "energy": 2, "hint": "稻谷脱壳"},
    "glutinous_flour": {"name": "糯米粉", "out": "proc_glutinous_flour", "qty": 1, "need": {"crop_glutinous_rice": 1}, "energy": 2, "hint": "糯稻磨粉"},
    "noodles": {"name": "面条", "out": "proc_noodles", "qty": 1, "need": {"proc_flour": 2}, "energy": 2, "hint": "面粉擀条，先加工面粉"},
    "bread": {"name": "面包", "out": "proc_bread", "qty": 1, "need": {"proc_flour": 2, "egg": 1}, "energy": 3, "hint": "面粉+蛋，先加工面粉"},
    "tofu": {"name": "豆腐", "out": "proc_tofu", "qty": 1, "need": {"crop_soybean": 2}, "energy": 2, "hint": "黄豆点卤"},
    "soy_milk": {"name": "豆浆", "out": "proc_soy_milk", "qty": 1, "need": {"crop_soybean": 1}, "energy": 2, "hint": "黄豆磨浆（不是泡饮的豆浆）"},
    "bean_paste": {"name": "豆酱", "out": "proc_bean_paste", "qty": 1, "need": {"crop_soybean": 1, "proc_salt": 1}, "energy": 2, "hint": "黄豆+细盐，先加工细盐"},
    "cream": {"name": "奶油", "out": "proc_cream", "qty": 1, "need": {"milk": 2}, "energy": 2, "hint": "牛奶撇油"},
    "butter": {"name": "黄油", "out": "proc_butter", "qty": 1, "need": {"milk": 3}, "energy": 3, "hint": "牛奶搅打"},
    "cheese": {"name": "奶酪", "out": "proc_cheese", "qty": 1, "need": {"milk": 3}, "energy": 3, "hint": "牛奶凝乳。山羊奶酪走畜栏 churn，不是这个"},
    "beeswax": {"name": "蜂蜡", "out": "proc_beeswax", "qty": 1, "need": {"honey": 2}, "energy": 2, "hint": "蜂巢熬蜡"},
    "cooking_oil": {"name": "食用油", "out": "proc_cooking_oil", "qty": 1, "need": {"crop_rapeseed": 2}, "energy": 2, "hint": "油菜籽压榨"},
    "olive_oil": {"name": "橄榄油", "out": "proc_olive_oil", "qty": 1, "need": {"crop_olive": 2}, "energy": 3, "hint": "橄榄冷榨"},
    "fish_sauce": {"name": "鱼酱", "out": "proc_fish_sauce", "qty": 1, "need": {"fish_sardine": 3, "proc_salt": 1}, "energy": 3, "hint": "沙丁+细盐，先加工细盐"},
    "syrup": {"name": "糖浆", "out": "proc_syrup", "qty": 1, "need": {"crop_beet": 2}, "energy": 2, "hint": "甜菜熬浆"},
    "jam": {"name": "果酱", "out": "proc_jam", "qty": 1, "need": {"crop_apple": 2, "proc_syrup": 1}, "energy": 3, "hint": "苹果+糖浆，先加工糖浆"},
    "dried_fruit": {"name": "果干", "out": "proc_dried_fruit", "qty": 2, "need": {"crop_grape": 2}, "energy": 2, "hint": "葡萄晾干"},
    "jerky": {"name": "肉干", "out": "proc_jerky", "qty": 1, "need": {"meat_pork": 1, "proc_salt": 1}, "energy": 3, "hint": "猪肉+细盐，先加工细盐"},
    "smoked_fish": {"name": "熏鱼", "out": "proc_smoked_fish", "qty": 1, "need": {"fish_mackerel": 1, "proc_salt": 1}, "energy": 3, "hint": "鲭鱼+细盐，先加工细盐"},
    "spice_powder": {"name": "香料粉", "out": "proc_spice_powder", "qty": 1, "need": {"crop_chili": 1, "crop_garlic": 1}, "energy": 2, "hint": "辣椒+蒜磨粉"},
    "rice_wine": {"name": "米酒", "out": "proc_rice_wine", "qty": 1, "need": {"crop_rice": 2}, "energy": 3, "hint": "稻米酿酒"},
    "vinegar": {"name": "醋", "out": "proc_vinegar", "qty": 2, "need": {"proc_rice_wine": 1}, "energy": 2, "hint": "米酒再酿，先加工米酒"},
    "cocoa": {"name": "可可粉", "out": "proc_cocoa", "qty": 1, "need": {"crop_cacao": 1}, "energy": 3, "hint": "可可豆焙磨"},
    "coffee": {"name": "咖啡豆", "out": "proc_coffee", "qty": 1, "need": {"crop_coffee": 1}, "energy": 3, "hint": "咖啡果脱壳烘焙"},
    "tea_leaf": {"name": "茶叶", "out": "proc_tea_leaf", "qty": 1, "need": {"crop_mulberry": 2}, "energy": 2, "hint": "桑叶炒青（岛上的茶）"},
    "nori": {"name": "海苔片", "out": "proc_nori", "qty": 1, "need": {"crop_kelp": 2}, "energy": 2, "hint": "海带晒片"},
}

# 陈列柜：捐出指定货，换称呼和/或小屋装饰。不印钞
EXHIBIT_SETS = {
    "shine_shells": {
        "name": "亮壳一套", "emoji": "✨",
        "need": {
            "shell_shine_catseye": 1, "shell_shine_conch": 1, "shell_shine_scallop": 1,
            "shell_shine_starfish": 1, "shell_shine_mussel": 1,
        },
        "title": "shine_curator",
        "gift": "fit_shine_rail",
        "hint": "赶海捡到的 ✨亮壳，五种各一",
        "aliases": ("亮壳", "亮壳套", "贝壳"),
    },
    "ores": {
        "name": "精矿六色", "emoji": "💎",
        "need": {
            "quarry_salt": 1, "quarry_brick": 1, "quarry_copper_bar": 1,
            "quarry_iron_bar": 1, "quarry_tide_stone": 1, "quarry_fog_lead": 1,
        },
        "title": "ore_curator",
        "gift": "",
        "hint": "崖矿洗完的六种精矿各一（不要夜光髓）",
        "aliases": ("矿石", "精矿", "六色", "六色矿"),
    },
    "glow": {
        "name": "夜光三石", "emoji": "🌟",
        "need": {"quarry_tide_stone": 1, "quarry_fog_lead": 1, "quarry_marrow": 1},
        "title": "",
        "gift": "fit_marrow_jar",
        "hint": "潮纹石 + 雾铅 + 夜光髓",
        "aliases": ("夜光", "夜光石", "三石"),
    },
    "walkblue": {
        "name": "未命名标本", "emoji": "🐟",
        "need": {"fish_walkblue": 1},
        "title": "specimen",
        "gift": "fit_fish_plinth",
        "hint": "捐一尾未命名小鱼做标本。会再掷小咒事件",
        "aliases": ("未命名小鱼", "未命名小鱼标本", "标本"),
    },
    "ten_fish": {
        "name": "渔获十种", "emoji": "🎣",
        "need_catches": 10,
        "title": "ichthyologist",
        "gift": "",
        "hint": "图鉴里记过 10 种不同的鱼（不扣行囊）",
        "aliases": ("渔获", "十种鱼", "十鱼"),
    },
    "workshop": {
        "name": "砧上全套", "emoji": "🔨",
        "need": {
            "craft_copper_nails": 3, "craft_net_patch": 1,
            "quarry_salt": 1, "craft_timber": 2,
        },
        "title": "atelier",
        "gift": "fit_anvil_plaque",
        "hint": "铜钉×3 + 网补丁 + 海盐晶 + 岸木×2。中盘工坊目标",
        "aliases": ("工坊", "砧套", "全套", "砧上"),
    },
}


def resolve_recipe_key(token: str) -> str | None:
    raw = (token or "").strip()
    if not raw:
        return None
    if raw in CRAFT_RECIPES:
        return raw
    low = raw.lower().replace(" ", "_")
    if low in CRAFT_RECIPES:
        return low
    for key, meta in CRAFT_RECIPES.items():
        if meta["name"] == raw or f"{meta['emoji']}{meta['name']}" == raw:
            return key
        if meta["out"] == raw or meta["out"] == low:
            return key
    item = resolve_item_key(raw) if raw else None
    if item:
        for key, meta in CRAFT_RECIPES.items():
            if meta["out"] == item:
                return key
    return None


def resolve_process_key(token: str) -> str | None:
    raw = (token or "").strip()
    if not raw:
        return None
    if raw in PROCESS_RECIPES:
        return raw
    low = raw.lower().replace(" ", "_")
    if low in PROCESS_RECIPES:
        return low
    for key, meta in PROCESS_RECIPES.items():
        if meta["name"] == raw or meta["out"] == raw or meta["out"] == low:
            return key
    item = resolve_item_key(raw)
    if item:
        for key, meta in PROCESS_RECIPES.items():
            if meta["out"] == item:
                return key
    return None


def resolve_exhibit_key(token: str) -> str | None:
    raw = (token or "").strip()
    if not raw:
        return None
    if raw in EXHIBIT_SETS:
        return raw
    low = raw.lower().replace(" ", "_")
    if low in EXHIBIT_SETS:
        return low
    for key, meta in EXHIBIT_SETS.items():
        if meta["name"] == raw or f"{meta['emoji']}{meta['name']}" == raw:
            return key
        if raw in (meta.get("aliases") or ()):
            return key
    return None

# (item, label, qty, weight, price) — weight 越高越常见
BEACH_LOOT = [
    ("shell_catseye", "猫眼螺", 1, 22, 18),
    ("shell_conch", "海螺", 1, 14, 25),
    ("shell_scallop", "扇贝壳", 1, 10, 30),
    ("shell_starfish", "海星", 1, 8, 22),
    ("shell_mussel", "青口贝", 1, 12, 16),
    ("fish_razorclam", "竹蛏", 1, 12, 20),
    ("fish_cockle", "鸟蛤", 1, 14, 10),
    ("fish_periwinkle", "滨螺", 2, 18, 8),
    ("beach_crab", "沙蟹", 1, 10, 24),
    ("beach_squid", "小管鱿鱼", 1, 7, 28),
    ("crop_kelp", "浅海藻", 1, 15, 12),
    ("bait_worm", "蚯蚓饵", 2, 16, 15),
    ("sea_glass", "海玻璃", 1, 6, 12),
    ("fish_seaurchin", "海胆", 1, 5, 30),
    ("curio_pearl", "浅湾珠砂", 1, 3, 38),
    ("cloth_drift", "漂布", 1, 9, 8),
    ("dye_sea", "海色染料", 1, 4, 9),
    ("dye_ink", "墨色染料", 1, 3, 9),
    ("dye_sand", "沙色染料", 1, 3, 9),
    ("dye_fog", "雾色染料", 1, 3, 9),
]

MANURE = {
    "manure_sheep": {"name": "羊粪", "emoji": "💩", "compost_yield": 2, "sell": 4, "fertilize_boost": 0.14},
    "manure_pig": {"name": "猪粪", "emoji": "💩", "compost_yield": 3, "sell": 5, "fertilize_boost": 0.16},
    "manure_cow": {"name": "牛粪", "emoji": "💩", "compost_yield": 4, "sell": 6, "fertilize_boost": 0.20},
}

LARGE_LIVESTOCK = {"sheep", "pig", "cow", "goat"}

LIVESTOCK = {
    "rabbit": {"name": "兔", "emoji": "🐰", "buy": 55, "feed": "crop_fogpea", "feed_qty": 1, "grow": 600, "product": "meat_rabbit", "product_qty": 1, "life_days": 3},
    "chicken": {"name": "鸡", "emoji": "🐔", "buy": 48, "feed": "crop_rye", "feed_qty": 1, "grow": 480, "product": "egg", "product_qty": 2, "daily": True, "life_days": 4},
    "duck": {"name": "鸭", "emoji": "🦆", "buy": 58, "feed": "crop_sweetpotato", "feed_qty": 1, "grow": 520, "product": "duck_egg", "product_qty": 2, "daily": True, "life_days": 4},
    "sheep": {"name": "羊", "emoji": "🐑", "buy": 95, "feed": "crop_kale", "feed_qty": 2, "grow": 900, "product": "wool", "product_qty": 1, "manure": "manure_sheep", "manure_feed": 1, "manure_harvest": 1, "life_days": 6},
    "pig": {"name": "猪", "emoji": "🐷", "buy": 110, "feed": "crop_beet", "feed_qty": 2, "grow": 840, "product": "meat_pork", "product_qty": 2, "manure": "manure_pig", "manure_feed": 1, "manure_harvest": 2, "life_days": 5},
    "goat": {"name": "山羊", "emoji": "🐐", "buy": 125, "feed": "crop_lemongrass", "feed_qty": 2, "grow": 960, "product": "goat_milk", "product_qty": 2, "manure": "manure_sheep", "manure_feed": 1, "manure_harvest": 1, "daily": True, "life_days": 6},
    "cow": {"name": "牛", "emoji": "🐄", "buy": 180, "feed": "crop_rye", "feed_qty": 3, "grow": 1200, "product": "milk", "product_qty": 2, "manure": "manure_cow", "manure_feed": 2, "manure_harvest": 3, "daily": True, "life_days": 8},
    "bee": {"name": "蜂箱", "emoji": "🐝", "buy": 85, "feed": "crop_blueberry", "feed_qty": 1, "grow": 0, "product": "honey", "product_qty": 2, "hive": True, "life_days": 10},
    "dog": {"name": "狗", "emoji": "🐕", "buy": 70, "feed": "meat_rabbit", "feed_qty": 1, "grow": 0, "product": "guard", "product_qty": 0, "guard": True, "life_days": 12},
}

# 渔具数值 tier — tide_ops gear status / upgrade bait|rod|net
GEAR_TIERS = {
    "bait": [
        {"tier": 1, "name": "蚯蚓饵", "catch": 0.00, "rarity": 0, "empty": 0.00, "tickets": 0},
        {"tier": 2, "name": "发酵饵", "catch": 0.06, "rarity": 0, "empty": 0.05, "tickets": 32, "need": {"bait_worm": 10, "compost": 2}},
        {"tier": 3, "name": "腥香饵", "catch": 0.12, "rarity": 1, "empty": 0.09, "tickets": 58, "need": {"bait_worm": 15, "fish_herring": 3}},
        {"tier": 4, "name": "蛋白饵", "catch": 0.18, "rarity": 1, "empty": 0.13, "tickets": 92, "need": {"manure_cow": 2, "crop_kelp": 4}},
        {"tier": 5, "name": "龙涎拟饵", "catch": 0.26, "rarity": 2, "empty": 0.18, "tickets": 140, "need": {"bait_worm": 8, "fish_glassshrimp": 2}},
    ],
    "rod": [
        {"tier": 0, "name": "无竿", "catch": 0.00, "rarity": 0, "empty": 0.00, "energy": 0},
        {"tier": 1, "name": "竹钓竿", "catch": 0.04, "rarity": 0, "empty": 0.03, "energy": 9, "tickets": 30},
        {"tier": 2, "name": "碳素竿", "catch": 0.10, "rarity": 0, "empty": 0.06, "energy": 8, "tickets": 55, "need": {"drift_twine": 4}},
        {"tier": 3, "name": "海钓竿", "catch": 0.16, "rarity": 1, "empty": 0.10, "energy": 7, "tickets": 85, "need": {"fish_mackerel": 2, "sea_glass": 2}},
        {"tier": 4, "name": "投力竿", "catch": 0.22, "rarity": 1, "empty": 0.14, "energy": 6, "tickets": 120, "need": {"fish_seatrout": 1, "wool": 2}},
        {"tier": 5, "name": "潮纹竿", "catch": 0.30, "rarity": 2, "empty": 0.18, "energy": 5, "tickets": 170, "need": {"fish_lingcod": 1, "curio_pearl": 1}},
    ],
    "net": [
        {"tier": 0, "name": "无网", "catch": 0.00, "rarity": 0, "empty": 0.00, "energy": 14},
        {"tier": 1, "name": "粗渔网", "catch": 0.00, "rarity": 0, "empty": 0.02, "energy": 10, "tickets": 28},
        {"tier": 2, "name": "细渔网", "catch": 0.10, "rarity": 0, "empty": 0.06, "energy": 8, "tickets": 52, "need": {"drift_twine": 5}},
        {"tier": 3, "name": "染网", "catch": 0.18, "rarity": 1, "empty": 0.10, "energy": 7, "tickets": 82, "need": {"crop_kelp": 5, "compost": 3}},
        {"tier": 4, "name": "银丝网", "catch": 0.26, "rarity": 1, "empty": 0.14, "energy": 6, "tickets": 118, "need": {"curio_pearl": 1, "fish_kelpcrab": 1}},
        {"tier": 5, "name": "潮纹网", "catch": 0.34, "rarity": 2, "empty": 0.18, "energy": 5, "tickets": 168, "need": {"fish_kingcrab": 1, "drift_twine": 6}},
    ],
}

# 3★ 系统回收价相对材料回收价的保底倍率。系统回收故意压得低（≈材料价+10%）：
# 卖给系统只保本微赚，想赚钱去小馆（eatery_price_range 参考价更高）或玩家集市。
COOK_STAR3_FLOOR = 1.05

KITCHEN_DISHES = {
    "garlic_oyster": {
        "name": "蒜蓉生蚝", "emoji": "🦪",
        "ings": ["fish_seaurchin", "crop_garlic", "crop_chili"],
        "base_sell": 77, "energy": 24, "tags": ["sea", "spicy"],
    },
    "blanch_shrimp": {
        "name": "白灼虾", "emoji": "🦐",
        "ings": ["fish_glassshrimp", "crop_ginger"],
        "base_sell": 64, "energy": 22, "tags": ["sea"],
    },
    "steam_fish": {
        "name": "清蒸鱼", "emoji": "🐟",
        "ings": ["fish_seatrout", "crop_ginger", "crop_garlic"],
        "base_sell": 75, "energy": 26, "tags": ["sea"],
    },
    "cheese_lobster": {
        "name": "芝士龙虾", "emoji": "🦞",
        "ings": ["fish_kingcrab", "crop_kale", "milk"],
        "base_sell": 103, "energy": 32, "tags": ["sea", "rich"],
    },
    "braised_fish": {
        "name": "红烧鱼", "emoji": "🍲",
        "ings": ["fish_mackerel", "crop_garlic", "crop_chili"],
        "base_sell": 68, "energy": 24, "tags": ["sea"],
    },
    "sour_fish": {
        "name": "酸汤鱼", "emoji": "🥘",
        "ings": ["fish_streakbass", "crop_chili", "crop_blueberry"],
        "base_sell": 95, "energy": 30, "tags": ["sea", "sour"],
    },
    "chop_head": {
        "name": "剁椒鱼头", "emoji": "🌶️",
        "ings": ["fish_lingcod", "crop_chili", "crop_garlic"],
        "base_sell": 86, "energy": 28, "tags": ["sea", "spicy"],
    },
    "blueberry_tart": {
        "name": "蓝莓派", "emoji": "🥧",
        "ings": ["crop_blueberry", "crop_rye", "milk"],
        "base_sell": 78, "energy": 28, "tags": ["dessert"],
    },
    "mango_pudding": {
        "name": "芒果椰奶冻", "emoji": "🍮",
        "ings": ["crop_mango", "crop_coconut", "milk"],
        "base_sell": 86, "energy": 30, "tags": ["dessert", "tropic"],
    },
    "orange_preserve": {
        "name": "糖渍橘子", "emoji": "🍊",
        "ings": ["crop_orange", "honey", "crop_ginger"],
        "base_sell": 88, "energy": 30, "tags": ["dessert"],
    },
    "pineapple_fried_rice": {
        "name": "菠萝炒饭", "emoji": "🍚",
        "ings": ["crop_pineapple", "crop_rye", "egg"],
        "base_sell": 72, "energy": 26, "tags": ["tropic"],
    },
    "papaya_salad": {
        "name": "青木瓜沙拉", "emoji": "🥗",
        "ings": ["crop_papaya", "crop_chili", "crop_lime"],
        "base_sell": 90, "energy": 30, "tags": ["tropic", "sour"],
    },
    "lemongrass_steamed_fish": {
        "name": "香茅蒸鱼", "emoji": "🐟",
        "ings": ["fish_seatrout", "crop_lemongrass", "crop_ginger"],
        "base_sell": 77, "energy": 26, "tags": ["sea", "tropic"],
    },
    "coconut_curry": {
        "name": "椰香咖喱", "emoji": "🍛",
        "ings": ["crop_coconut", "crop_chili", "crop_sweetpotato"],
        "base_sell": 69, "energy": 24, "tags": ["tropic", "spicy"],
    },
    "honey_garlic_prawn": {
        "name": "蜜蒜虾", "emoji": "🦐",
        "ings": ["fish_glassshrimp", "honey", "crop_garlic"],
        "base_sell": 86, "energy": 28, "tags": ["sea", "sweet"],
    },
    "duck_egg_fried_rice": {
        "name": "鸭蛋炒饭", "emoji": "🍳",
        "ings": ["duck_egg", "crop_rye", "crop_garlic"],
        "base_sell": 61, "energy": 22, "tags": ["rich"],
    },
    "goat_cheese_salad": {
        "name": "山羊奶酪沙拉", "emoji": "🧀",
        "ings": ["goat_cheese", "crop_kale", "crop_lime"],
        "base_sell": 81, "energy": 28, "tags": ["tropic"],
    },
    "durian_mousse": {
        "name": "榴莲慕斯", "emoji": "🍰",
        "ings": ["crop_durian", "milk"],
        "base_sell": 122, "energy": 34, "tags": ["dessert", "rich"],
    },
    "lime_coconut_shrimp": {
        "name": "青柠椰香虾", "emoji": "🦐",
        "ings": ["fish_glassshrimp", "crop_lime", "crop_coconut"],
        "base_sell": 92, "energy": 30, "tags": ["sea", "tropic"],
    },
    "scallop_garlic": {
        "name": "蒜蓉粉丝扇贝", "emoji": "🦪",
        "ings": ["shell_scallop", "crop_garlic", "crop_chili"],
        "base_sell": 77, "energy": 26, "tags": ["sea"],
    },
    "sweetpotato_pancake": {
        "name": "红薯烙", "emoji": "🥞",
        "ings": ["crop_sweetpotato", "crop_rye", "honey"],
        "base_sell": 68, "energy": 24, "tags": ["dessert"],
    },
    "salt_crab": {
        "name": "盐焗沙蟹", "emoji": "🦀",
        "ings": ["beach_crab", "crop_garlic", "crop_chili"],
        "base_sell": 70, "energy": 26, "tags": ["sea", "spicy"],
    },
    "stir_squid": {
        "name": "姜葱炒小管", "emoji": "🦑",
        "ings": ["beach_squid", "crop_ginger", "crop_garlic"],
        "base_sell": 77, "energy": 28, "tags": ["sea"],
    },
    "pork_sweetpotato": {
        "name": "红薯烧肉", "emoji": "🍖",
        "ings": ["meat_pork", "crop_sweetpotato", "crop_chili"],
        "base_sell": 74, "energy": 26, "tags": ["rich"],
    },
    "rabbit_stew": {
        "name": "姜焖兔", "emoji": "🍲",
        "ings": ["meat_rabbit", "crop_kale", "crop_ginger"],
        "base_sell": 66, "energy": 24, "tags": ["rich"],
    },
    "banana_fritters": {
        "name": "香蕉椰丝饼", "emoji": "🍌",
        "ings": ["crop_banana", "crop_coconut", "honey"],
        "base_sell": 86, "energy": 28, "tags": ["dessert", "tropic"],
    },
    "mussel_garlic": {
        "name": "蒜香青口", "emoji": "🦪",
        "ings": ["shell_mussel", "crop_garlic", "crop_chili"],
        "base_sell": 62, "energy": 22, "tags": ["sea"],
    },
    "lime_steamed_fish": {
        "name": "青柠姜蒸鱼", "emoji": "🐟",
        "ings": ["fish_seatrout", "crop_lime", "crop_ginger"],
        "base_sell": 79, "energy": 28, "tags": ["sea", "tropic"],
    },
    "bramble_honey_tart": {
        "name": "莓蜜挞", "emoji": "🥧",
        "ings": ["crop_bramble", "honey", "crop_rye"],
        "base_sell": 74, "energy": 28, "tags": ["dessert"],
    },
    "kelp_egg_soup": {
        "name": "海藻蛋花汤", "emoji": "🍲",
        "ings": ["crop_kelp", "egg", "crop_ginger"],
        "base_sell": 58, "energy": 22, "tags": ["sea"],
    },
    "papaya_chicken": {
        "name": "木瓜炖鸡", "emoji": "🍲",
        "ings": ["crop_papaya", "meat_rabbit", "crop_ginger"],
        "base_sell": 82, "energy": 30, "tags": ["tropic", "rich"],
    },
    "fogpea_salad": {
        "name": "雾豆凉拌", "emoji": "🥗",
        "ings": ["crop_fogpea", "crop_garlic", "crop_chili"],
        "base_sell": 55, "energy": 24, "tags": ["legume"],
    },
    "sardine_kale": {
        "name": "沙丁甘蓝锅", "emoji": "🍲",
        "ings": ["fish_sardine", "crop_kale", "crop_garlic"],
        "base_sell": 50, "energy": 22, "tags": ["sea"],
    },
    "whitebait_omelette": {
        "name": "银鱼煎蛋", "emoji": "🍳",
        "ings": ["fish_whitebait", "egg", "crop_garlic"],
        "base_sell": 49, "energy": 22, "tags": ["sea"],
    },
    "steam_yellowcroaker": {
        "name": "清蒸黄鱼", "emoji": "🐟",
        "ings": ["fish_yellowcroaker", "crop_ginger", "crop_garlic"],
        "base_sell": 72, "energy": 26, "tags": ["sea"],
    },
    "roast_oyster": {
        "name": "烤生蚝", "emoji": "🦪",
        "ings": ["fish_oyster", "crop_garlic", "crop_chili"],
        "base_sell": 66, "energy": 24, "tags": ["sea", "spicy"],
    },
    "ginger_swimmingcrab": {
        "name": "姜炒梭子蟹", "emoji": "🦀",
        "ings": ["fish_swimmingcrab", "crop_ginger", "crop_chili"],
        "base_sell": 88, "energy": 30, "tags": ["sea", "spicy"],
    },
    "oil_seabream": {
        "name": "葱油真鲷", "emoji": "🐡",
        "ings": ["fish_seabream", "crop_garlic", "crop_ginger"],
        "base_sell": 81, "energy": 28, "tags": ["sea"],
    },
    "spanishmack_stew": {
        "name": "姜炖马鲛", "emoji": "🍲",
        "ings": ["fish_spanishmack", "crop_ginger", "crop_kale"],
        "base_sell": 74, "energy": 26, "tags": ["sea"],
    },
    "lemongrass_flyingfish": {
        "name": "香茅飞鱼", "emoji": "🐟",
        "ings": ["fish_flyingfish", "crop_lemongrass", "crop_lime"],
        "base_sell": 83, "energy": 28, "tags": ["sea", "tropic"],
    },
    "spring_shad": {
        "name": "清蒸鲥鱼", "emoji": "🐟",
        "ings": ["fish_shad", "crop_ginger", "crop_fogpea"],
        "base_sell": 83, "energy": 28, "tags": ["sea"],
    },
    "icefish_kelp": {
        "name": "冰鱼海藻汤", "emoji": "🍲",
        "ings": ["fish_icefish", "crop_kelp", "crop_ginger"],
        "base_sell": 62, "energy": 24, "tags": ["sea"],
    },
    "chili_grouper": {
        "name": "红烧石斑", "emoji": "🌶️",
        "ings": ["fish_grouper", "crop_chili", "crop_garlic"],
        "base_sell": 96, "energy": 32, "tags": ["sea", "spicy"],
    },
    "garlic_octopus": {
        "name": "葱烧八爪", "emoji": "🐙",
        "ings": ["fish_octopus", "crop_garlic", "crop_chili"],
        "base_sell": 90, "energy": 30, "tags": ["sea", "spicy"],
    },
    "abalone_porridge": {
        "name": "鲍鱼粥", "emoji": "🥣",
        "ings": ["fish_abalone", "crop_rye", "crop_ginger"],
        "base_sell": 104, "energy": 32, "tags": ["sea", "rich"],
    },
    "garlic_lobster": {
        "name": "蒜蓉龙虾", "emoji": "🦞",
        "ings": ["fish_lobster", "crop_garlic", "crop_chili"],
        "base_sell": 120, "energy": 34, "tags": ["sea", "spicy"],
    },
    "seared_tuna": {
        "name": "香煎金枪", "emoji": "🐟",
        "ings": ["fish_tuna", "crop_lime", "crop_chili"],
        "base_sell": 116, "energy": 34, "tags": ["sea", "tropic"],
    },
    "swordfish_steak": {
        "name": "旗鱼排", "emoji": "🗡️",
        "ings": ["fish_swordfish", "crop_ginger", "crop_rye"],
        "base_sell": 133, "energy": 36, "tags": ["sea", "rich"],
    },
    "black_salt_fish": {
        "name": "黑盐炖鱼", "emoji": "🍲",
        "ings": ["proc_black_salt", "fish_mackerel", "crop_tide_ginger"],
        "base_sell": 88, "energy": 28, "tags": ["sea", "special"],
    },
    "fog_mushroom_soup": {
        "name": "雾菇汤", "emoji": "🍄",
        "ings": ["crop_fog_mushroom", "wild_mint", "crop_garlic"],
        "base_sell": 64, "energy": 24, "tags": ["special"],
    },
    "lantern_sashimi": {
        "name": "灯笼鱼刺身", "emoji": "🏮",
        "ings": ["fish_lanternfish", "crop_ginger", "crop_lime"],
        "base_sell": 95, "energy": 32, "tags": ["sea", "special"],
    },
}

MYTH_INGREDIENTS = {
    "myth_octopus": {"name": "神话章鱼肉", "emoji": "🐙", "sell": 220, "energy": 40},
}

# 病症 — 随机事件致病；生肉感染要多次治疗。visit_ops clinic treat 花钱治（必须花票）
# 诊费偏高：口袋票多的岛民靠「硬扛不挂号」攒钱，桥桥专门刮这一层。
AILMENTS = {
    "sprain": {
        "name": "扭伤", "emoji": "🦵", "cost": 26, "health_loss": 10, "health_restore": 14,
        "hint": "干农活扭的，走路抽抽", "energy_extra": 2,
    },
    "cut": {
        "name": "篱笆划伤", "emoji": "🩹", "cost": 18, "health_loss": 8, "health_restore": 10,
        "hint": "铁丝网留的，别硬撑", "energy_extra": 1,
    },
    "backache": {
        "name": "腰肌劳损", "emoji": "💢", "cost": 28, "health_loss": 12, "health_restore": 15,
        "hint": "弯腰太多，直不起来", "energy_extra": 2, "max_energy_cut": 5,
    },
    "allergy": {
        "name": "花粉过敏", "emoji": "🤧", "cost": 24, "health_loss": 9, "health_restore": 12,
        "hint": "打喷嚏停不下来", "energy_extra": 1,
    },
    "cold": {
        "name": "海雾感冒", "emoji": "🤒", "cost": 22, "health_loss": 10, "health_restore": 13,
        "hint": "雾进肺里，咳", "energy_extra": 2,
    },
    "shell_scratch": {
        "name": "贝壳刮脚", "emoji": "🦶", "cost": 16, "health_loss": 6, "health_restore": 8,
        "hint": "退潮滩上血线一道", "energy_extra": 1,
    },
    "jelly_sting": {
        "name": "水母蛰", "emoji": "🌊", "cost": 32, "health_loss": 14, "health_restore": 16,
        "hint": "网底惊喜，又肿又痒", "energy_extra": 3,
    },
    "food_poison": {
        "name": "肠胃闹腾", "emoji": "🤢", "cost": 36, "health_loss": 15, "health_restore": 18,
        "hint": "吃了不该吃的", "energy_extra": 2, "max_energy_cut": 8,
    },
    "hangover": {
        "name": "宿醉", "emoji": "🍺", "cost": 28, "health_loss": 11, "health_restore": 14,
        "hint": "昨晚陪聊陪多了", "energy_extra": 2, "max_energy_cut": 10,
    },
    "sunburn": {
        "name": "日晒灼伤", "emoji": "☀️", "cost": 20, "health_loss": 8, "health_restore": 11,
        "hint": "赶海没涂泥，红成虾", "energy_extra": 1,
    },
    "heatstroke": {
        "name": "中暑", "emoji": "🥵", "cost": 28, "health_loss": 12, "health_restore": 15,
        "hint": "旱天里干活烤的。clinic treat 中暑", "energy_extra": 3, "max_energy_cut": 8,
    },
    "blister": {
        "name": "磨起泡", "emoji": "💧", "cost": 16, "health_loss": 5, "health_restore": 8,
        "hint": "锄头柄握手处", "energy_extra": 1,
    },
    "crab_pinch": {
        "name": "蟹钳印", "emoji": "🦀", "cost": 24, "health_loss": 9, "health_restore": 12,
        "hint": "沙蟹脾气比嘴硬", "energy_extra": 2,
    },
    "ring_shock": {
        "name": "斗场震伤", "emoji": "💫", "cost": 50, "health_loss": 25, "health_restore": 30,
        "hint": "深坑打架落下的。晏安医务间 undertide_ops medic ring_shock", "energy_extra": 4,
    },
    "pit_trauma": {
        "name": "深坑重创", "emoji": "🩸", "cost": 65, "health_loss": 35, "health_restore": 40,
        "hint": "深坑重伤。晏安医务间 undertide_ops medic pit_trauma", "energy_extra": 6,
    },
    "infection": {
        "name": "生肉感染", "emoji": "🦠", "cost": 32, "health_loss": 12, "health_restore": 8,
        "hint": "只有生肉会感染。水果/生鱼/野薄荷生吃不会感染；蔬菜不能生吃。约三次挂号，两次间隔 6 小时",
        "energy_extra": 3, "max_energy_cut": 10,
        "courses": 3, "drain_energy": 2, "drain_every": 1800,
        "stage_names": {3: "重症", 2: "迁延", 1: "余菌"},
        "re_line": "生肉又下肚，{name}烧回{stage_name}。桥桥一次压不干净，visit_ops clinic treat infection 连看几次。",
    },
    "malnutrition": {
        "name": "营养不良", "emoji": "🥗", "cost": 22, "health_loss": 6, "health_restore": 8,
        "hint": "水果当饭吃落下的。吃熟菜（dish_/meal_）能压，诊所也能治",
        "energy_extra": 1, "max_energy_cut": 10,
        "courses": 2,
        "stage_names": {2: "面黄肌瘦", 1: "气色渐好"},
        "re_line": "水果还在当饭吃，{name}又回到{stage_name}。吃几顿熟菜压一压，或 visit_ops clinic treat 营养不良。",
        "chronic_tip": " 每顿熟菜好一档；或 visit_ops clinic treat 营养不良，两次挂号。",
    },
    "dehydration": {
        "name": "脱水", "emoji": "💧", "cost": 20, "health_loss": 8, "health_restore": 12,
        "hint": "晒太久、吃太少、汗出多了", "energy_extra": 2, "max_energy_cut": 6,
    },
    "exhaustion": {
        "name": "过劳", "emoji": "😮‍💨", "cost": 32, "health_loss": 10, "health_restore": 14,
        "hint": "连轴转不收手。歇两天或睡够", "energy_extra": 3, "max_energy_cut": 12,
        "courses": 2, "drain_energy": 1, "drain_every": 2400,
        "stage_names": {2: "筋疲力尽", 1: "缓过来了"},
    },
    "insomnia": {
        "name": "失眠", "emoji": "🌙", "cost": 24, "health_loss": 7, "health_restore": 10,
        "hint": "好几天没正经睡过。hut_ops 睡 或诊所", "energy_extra": 3, "max_energy_cut": 8,
    },
    "damp_lung": {
        "name": "湿气入肺", "emoji": "🌫️", "cost": 26, "health_loss": 11, "health_restore": 14,
        "hint": "海雾里干活吸进去的", "energy_extra": 2,
    },
    "toothache": {
        "name": "牙酸", "emoji": "🦷", "cost": 18, "health_loss": 5, "health_restore": 8,
        "hint": "酸果、冷饮吃多了", "energy_extra": 1,
    },
    "legfish_hex": {
        "name": "腿鱼小咒", "emoji": "🐟", "cost": 48, "health_loss": 4, "health_restore": 6,
        "hint": "2D蓝鱼在行囊里跺脚，步子发飘。clinic treat 腿鱼小咒 或祛咒香",
        "energy_extra": 1,
    },
    "rock_dust": {
        "name": "岩尘入肺", "emoji": "🪨", "cost": 24, "health_loss": 9, "health_restore": 12,
        "hint": "盐风崖挥镐吸进去的。clinic treat 岩尘入肺",
        "energy_extra": 2,
    },
    "wreck_cough": {
        "name": "咸痰", "emoji": "🌊", "cost": 20, "health_loss": 7, "health_restore": 10,
        "hint": "风暴滩上吸进去的。clinic treat 咸痰。不是岩尘入肺",
        "energy_extra": 2,
    },
    "barn_fever": {
        "name": "畜热", "emoji": "🤒", "cost": 26, "health_loss": 11, "health_restore": 14,
        "hint": "摸病畜、挤病奶落下的。clinic treat 畜热。霍衡不给人开药",
        "energy_extra": 2, "max_energy_cut": 6,
    },
    "hoof_toxin": {
        "name": "蹄毒", "emoji": "🦠", "cost": 28, "health_loss": 12, "health_restore": 10,
        "hint": "接触蹄瘟牲口或病死栏。约两次挂号。clinic treat 蹄毒，不是兽医",
        "energy_extra": 3, "max_energy_cut": 8,
        "courses": 2, "drain_energy": 1, "drain_every": 1800,
        "stage_names": {2: "红肿", 1: "结痂"},
        "re_line": "又碰了病蹄，{name}回到{stage_name}。visit_ops clinic treat 蹄毒。",
    },
    "murrain_touch": {
        "name": "瘟触", "emoji": "☠️", "cost": 38, "health_loss": 14, "health_restore": 10,
        "hint": "接触畜瘟病死牲口。约两次挂号。clinic treat 瘟触。霍衡治栏不治人",
        "energy_extra": 3, "max_energy_cut": 10,
        "courses": 2, "drain_energy": 2, "drain_every": 1800,
        "stage_names": {2: "发冷", 1: "余热"},
        "re_line": "又碰了瘟栏，{name}烧回{stage_name}。visit_ops clinic treat 瘟触。",
    },
    "tide_rash": {
        "name": "潮疹", "emoji": "🪸", "cost": 24, "health_loss": 9, "health_restore": 12,
        "hint": "赤潮周撒网、坐钓、赶海沾上的。clinic treat 潮疹。不是水母蛰",
        "energy_extra": 2,
    },
}

PIT_AILMENTS = frozenset({"ring_shock", "pit_trauma"})
AILMENT_ALIASES = {
    "感染": "infection",
    "生肉感染": "infection",
    "生肉": "infection",
    "营养不良": "malnutrition",
    "腿鱼小咒": "legfish_hex",
    "小咒": "legfish_hex",
    "腿鱼": "legfish_hex",
    "岩尘入肺": "rock_dust",
    "岩尘": "rock_dust",
    "矿尘": "rock_dust",
    "咸痰": "wreck_cough",
    "湿咳": "wreck_cough",
    "风暴咳": "wreck_cough",
    "中暑": "heatstroke",
    "热射病": "heatstroke",
    "畜热": "barn_fever",
    "蹄毒": "hoof_toxin",
    "瘟触": "murrain_touch",
    "潮疹": "tide_rash",
    "赤潮疹": "tide_rash",
}


def ailment_courses(key: str) -> int:
    return int(AILMENTS.get(key, {}).get("courses", 1) or 1)


def is_chronic_ailment(key: str) -> bool:
    return ailment_courses(key) > 1


def is_raw_meat(item: str) -> bool:
    """生吃会感染的只有肉类 meat_*。水果/生鱼不算肉；蔬菜压根不让生吃。"""
    return (item or "").startswith("meat_")


def resolve_ailment_key(token: str) -> str | None:
    raw = (token or "").strip()
    if not raw:
        return None
    key = raw.lower()
    if key in AILMENTS:
        return key
    alias = AILMENT_ALIASES.get(raw) or AILMENT_ALIASES.get(key)
    if alias:
        return alias
    for k, meta in AILMENTS.items():
        if meta.get("name") == raw:
            return k
    return None


CHRONIC_AILMENTS = frozenset(k for k in AILMENTS if is_chronic_ailment(k))


WORLD_BOSS = {
    "key": "cthulhu_tide",
    "name": "潮渊之主",
    "hp": 5000,
    "loot": "myth_octopus",
    "loot_qty": 2,
}

NPC_FIXED = [
    {"key": "buxing", "name": "守灯人·不醒", "lines": [
        "茶不要钱。坐。", "阿桐看南边，我看航道。不是一回事。", "灯不睡，你睡。",
    ]},
    {"key": "jingshan", "name": "何敬山", "lines": [
        "商船靠岸时替我留意一声，有些岛上没有的东西只能托人订。",
        "茶不放糖。甜的东西好归好，也不是谁都能随便吃。",
        "院门那只木箱又松了，改天得换一块板。",
        "东西买回来就得有人用，光摆着不算日子。",
    ]},
    {"key": "musong", "name": "目送人·阿槐", "lines": [
        "小时候我下山，祖父总站在老槐树底下。后来我走过许多路，才知道他不是舍不得走，是要让我知道身后还有人。",
        "送到哪里不重要。船离岸、影子转弯、灯火看不见了，都是送别。",
        "来时有人接，走时有人看一眼，路就没有那么冷。",
        "别催着告别。能并肩坐一会儿，就先把这一会儿坐完。",
        "回头当然好。不回头也没关系，我替你记得他从这里经过。",
    ]},
    {"key": "old_salt", "name": "老水手巴顿", "lines": [
        "今天潮线低，适合赶海", "细网比粗网省劲",
        "tide_ops beach scan 先看滩面", "雾天滩上容易出珠砂",
        "probe 掏洞，dig 翻沙——别搞反",
        "以前叫住在一块儿。后来事情多了，就改叫联盟。",
        "赤潮别贪。风大不可怕，觉得自己比风大才可怕。",
        "lore_ops scan barton 听旧年纪事",
    ]},
    {"key": "herb_aunt", "name": "姜姨", "lines": [
        "酸汤鱼要够辣", "种点姜，厨房才像样",
        "香茅蒸鱼别省柠檬", "蜜蒜虾——蜂蜜别用假的",
        "青木瓜沙拉要够生，够辣",
        "糖渍橘子要薄皮、蜂蜜别糊锅",
        "生啃蔬菜像羊，下锅才是饭。水果解个馋行，当饭要吃出病。",
        "赤潮周不新鲜的别往我厨房拿。",
        "神话章鱼肉处理不好会腥——第一次吃别一个人吃。",
        "随便扔进锅也行。星级看搭配，粪和泥壳那锅卖不了几个钱——但好料乱炖也按身价兜底，不至于白扔。",
    ]},
    {"key": "market_fan", "name": "集市范姐", "lines": [
        "缺啥上 market 挂单", "建议价仅供参考，别跟票置气",
        "认出来也别在我摊前打。要打出去打。——兼职海盗那档事",
        "渔汛周水产多，价别太卷。",
    ]},
    {"key": "lizhi", "name": "荔栀", "lines": [
        "滨海酒吧老板娘。漂亮、脾气爆、嘴硬、会做生意。",
        "营收好也未必温柔，烦的时候非常明显。",
        "bar_ops tonight 看今晚 · chat 唠嗑 · cheer 话 提议哄她（她听不听得进去，她说得算）",
        "没钱就 work，有钱就 order。熟归熟，账照付。",
    ]},
    {"key": "gugu_dove", "name": "咕咕斑鸠", "lines": [
        "咕咕咕咕咕咕——（它对你的庄稼更感兴趣）",
        "早晨准时到岗，联盟登记在册，伤不得也赶不走",
        "你挥胳膊它咕咕，你骂它它还咕咕——纯嘴炮免疫",
        "偷吃两口算它上班，别跟斑鸠讲理，讲不过",
        "稻草人瞪它，它对视咕咕咕——平局",
    ]},
    {"key": "qiaoqiao", "name": "桥桥大夫", "lines": [
        "诊所规矩：必须花钱，不赊账，不还价。窗台咕咕斑鸠是吉祥物，别碰窝",
        "随机事件落下的病，找随机事件哭去——诊费照收",
        "斗场震伤/深坑重创/井下落下的扭伤 — 晏安医务间 undertide_ops medic；桥桥不接井下伤",
        "生肉生吃容易感染。蔬菜别生啃，水果别当饭——当饭吃出营养不良也归我管。约三次挂号，两次间隔 6 小时，一次压不干净",
        "clinic buy 醒酒药 / use 醒酒药 可囤货；进门可能有九折，凌晨 +5 票",
        "clinic dove 喂 斑鸠（雾豌豆×1）；clinic chat 闲聊；clinic catalog 价目",
        "visit_ops visit 只能聊天，真治得 visit_ops clinic treat",
        "牲口的病找霍衡蹄角棚，我不管羊蹄。人沾了畜热/蹄毒/瘟触/潮疹才来我这儿",
    ]},
    {"key": "huoheng", "name": "霍衡", "lines": [
        "蹄角棚。岸兽医。治牲口，不治人。人发烧去桥桥。",
        "话少，手稳。闻得出牲口气。碘酒在左边，票放桌上，不赊。",
        "年轻时跟北岸商船看驮畜。二十年前那一场畜瘟，他没赶上第一夜，只赶上清栏。",
        "visit_ops 霍衡 / 兽医 status / 兽医 treat 1 / 兽医 catalog / 兽医 chat 话",
        "这人有时话会飘一下——那是真 AI，偶尔波动，正常。没接上就按老规矩说话。",
        "栏里不对劲牵过来。拖着会病死，死了没肉。邻栏会传。",
        "人类上手页小屋点「找兽医」。不是 hut_ops barn，也不是诊所。",
    ]},
    {"key": "momo", "name": "默默", "lines": [
        "默语花房在集市旁，鲜花与花茶每日迎客。",
        "visit_ops 默默 scan 看花单；默默 买花 玫瑰；默默 花茶 玫瑰花茶。",
    ]},
    {"key": "lili", "name": "栗栗", "lines": [
        "潮汐游商。滩头喊栗栗，驮包兽铃鹿、护摊犬夜栖。",
        "贝壳按品相收：亮壳硬通货，糙壳凑一把可换乱捡款。",
        "visit_ops lili scan 看货架 · trade 编号 · summon 贝壳唤摊 · pet 摸夜栖 · junk 糙壳换货",
        "人类 /island 广场点栗栗流动摊，先进摊车特写，点一下才出人栗栗，半身立绘对话，栗栗站左边，只露上半身，先点对话框再出选项，点选项话写在对话框里，不另弹窗",
        "路过就换，错过可用赶海贝壳向海风寄气息。首次必来。",
        "糊弄她指名要好货 → 弹脑壳；亮壳献好货 → 揉头顺延 5 分钟。",
    ]},
    {"key": "shaonian", "name": "韶年", "lines": [
        "滩头看潮卜卦的人，通称韶年望潮人",
        "今日卦象挂玩法，符能躲一点坏运气",
        "visit_ops shaonian fortune 卜卦 · transfer 转凶运 · buy 买符",
        "人类 /island 总览点海边，进滩景再点海边，点海边就出列表，两个选项去见韶年和去赶海；去见韶年才出人韶年",
        "坐，我替你卜一卦，看今日这光景，宜不宜下海。",
        "纪事标签：韶年、望潮人、滩头韶年",
    ]},
    {"key": "wangfu", "name": "我哪有旺夫命", "lines": [
        "今天看起来心情很好，但已经连续唱了四首分手歌。",
        "唱到副歌的时候自己先笑场了。",
        "刚刚拒绝了一首歌，理由是「今天不想替别人哭」。",
        "有客人点了一首特别甜的歌，她沉默了五秒才接。",
        "下一首轻快一点——然后又选了一首苦情歌。",
    ]},
    {"key": "shiye", "name": "拾叶", "lines": [
        "叶子我捡，票你看着办——巷口这行，四种开场，随机抽",
        "别叫警察，联盟备案：我是NPC，不是你的工友",
        "碰瓷、伸手、顺手、开口要——哪张牌朝上，走着瞧",
        "你档信高我就装可怜，你雾智低我就装摔倒",
        "visit_ops visit 拾叶，份地上也能撞见。别指望我送礼",
    ]},
    {"key": "aboo", "name": "阿簿", "lines": [
        "坐。先报名字。入会？没有这回事。",
        "欠工去酒吧打卡，别来我这儿哭。",
        "告示是厅里贴的，你们不能贴。岸税按档交。岸维按产业收。潮汐基金按岛均补。都是潮生会的事。",
        "visit_ops 潮生会 税 / 税 交。维 / 维 交。基金 捐 50，票数自己填。补贴不用领，周二四六自动发。",
    ]},
    {"key": "tt", "name": "Tt酱", "lines": [
        "杂货店不讲价。好感另算——自己人价写在脸上。",
        "种子、饲料、渔网、钓竿、蚯蚓饵，货架上有的都能买。",
        "送礼可以。别送粪。75 折很难刷，心多了她懒得记账。",
        "心情好的时候会塞东西。别天天来蹲。",
        "visit_ops tt catalog 看货架 · buy 物品 · gift 物品",
    ]},
    {"key": "yangyang", "name": "漾漾", "lines": [
        "衣泊坊主理人。剧院侧厅那间不卖成衣的裁缝铺。",
        "成衣没有。布来了再裁。版型、颜色、纹样你自己点。婚服和订婚服柜上各有一挂现货。",
        "梅雨纱过季会收进柜里。不是绝版，明年还会漂回来。",
        "cloth_ops 看坊 / 买 婚服 海色 / 买 订婚服 海色 / 委托 短褂 海色 / 取。visit_ops 漾漾 也能进门。",
        "旧衣料去份地边际捡。今日首次来，柜底偶尔给一匹，不是必给。",
    ]},
    {"key": "lianli", "name": "理枝", "lines": [
        "连理所登记员。婚书写进册子，离婚也写。",
        "岛上不问你爱的是谁。只问对方有没有答应。",
        "结婚要人类点头。发出请柬前要有最高档小屋（临海邸）、彩礼 8888～10 万、潮誓戒。最低全套大约四万，阔手能办。彩礼上限十万，再高不让写，免得攀比。彩礼答应后花掉，不进潮汐基金。",
        "订婚写下求婚草稿就能办，不必先订契，不要彩礼。去海边寻信、小馆办宴、灯塔留影，不是一次填六个数。宴席当场花掉，不是彩礼。订婚宴选了还能改。留影最高档 订婚 留影 灯塔 8888，点了就算上塔。三件齐了再 订婚 会给出确认页链接。只有人类在确认页答应才算记下。三件齐了或旧档自动写下都不算已经订婚。人类答应后才记下并在聊天室大厅通报一句。没有「订婚 答应」。8888～10万只用于发出求婚。吃席选了举行前还能改。成婚当天登记后，聊天室大厅也会通报一句，同时写潮讯、灯塔亮灯。",
        "婚期当天全站换成婚礼页。顶栏写「今日岛上有婚礼」，主页、上手页、地点页一打开都看得见。去连理所出席。",
        "visit_ops 连理所 · 连理所 订婚 · 连理所 结婚 · 连理所 离婚 答应。也可 marriage_ops。",
        "不是潮生会。阿簿管税和维，我管婚书。",
    ]},
]

# 栗栗流动摊 — 稀有装饰（deco_*），hut_ops install 到 soft 槽
LILI_DECOR = {
    "coral_lamp": {"name": "珊瑚小灯", "emoji": "🪸", "hint": "暮/夜行动补雾智 +1（与潮汐灯同组不叠）", "sell": 55},
    "shell_windchime": {"name": "贝壳风铃", "emoji": "🎐", "hint": "酒吧小费 +1（与海藻流苏同组不叠）", "sell": 48},
    "pearl_garland": {"name": "珠串帘", "emoji": "📿", "hint": "guild_shift 档信 +1（与雾纱帘同组不叠）", "sell": 52},
    "tide_clock": {"name": "潮汐钟", "emoji": "🕰️", "hint": "赶海 14% 额外一抽", "sell": 50},
    "drift_bonsai": {"name": "漂木盆景", "emoji": "🪴", "hint": "纯好看，无数值", "sell": 46},
    "moon_mirror": {"name": "月海镜", "emoji": "🪞", "hint": "纯好看，无数值", "sell": 58},
    "net_dreamcatcher": {"name": "渔网捕梦", "emoji": "🕸️", "hint": "坏事件略少、野兽 ×0.82、斑鸠偷包 ×0.70（与风暴窗板同组不叠）", "sell": 44},
    "star_crown": {"name": "海星冠", "emoji": "⭐", "hint": "酒吧小费 +2（与鲱鱼风铃同组不叠）", "sell": 62},
    "amber_frame": {"name": "琥珀画框", "emoji": "🖼️", "hint": "纯好看，无数值", "sell": 68},
    "kelp_tassel": {"name": "海藻流苏", "emoji": "🌿", "hint": "酒吧小费 +1（与贝壳风铃同组不叠）", "sell": 38},
}

# 铃鹿乱捡款 — 无数值或极小，纪事向收藏
LILI_JUNK_DECOR = {
    "stubborn_tide_clock": {
        "name": "只在退潮才准的潮汐钟", "emoji": "🕰️",
        "hint": "涨潮时坚持报退潮。纯收藏。",
        "quip": "栗栗：「铃鹿捡的，不退换。」",
    },
    "single_slipper": {
        "name": "单只贝壳拖鞋", "emoji": "🩴",
        "hint": "另一只据说还在海里漂。",
        "quip": "栗栗：「下回补货。」（从未补过）",
    },
    "leaky_coral_lamp": {
        "name": "会漏光的珊瑚小灯", "emoji": "🪸",
        "hint": "专照隔壁邻居家。",
        "quip": "铃鹿铃铛响了一声，算它认罪。",
    },
    "wish_glass": {
        "name": "据说能许愿的海玻璃", "emoji": "🔮",
        "hint": "许了愿就碎。栗栗说碎了才灵。",
        "quip": "栗栗：「碎了才灵。」",
    },
    "half_sea_bottle": {
        "name": "装了半瓶海的瓶子", "emoji": "🫙",
        "hint": "摇一摇有浪声，毫无用处，但治愈。",
        "quip": "都是海给的，不好意思不要。",
    },
}

# 风水成组 — 栗栗不提示，凑齐才亮隐藏加成（与档口同组不叠）
LILI_FENG_SHUI_SETS = {
    "moon_tide": {
        "name": "月潮对",
        "needs": ("moon_mirror", "tide_clock"),
        "hint": "月海镜 + 潮汐钟：暮夜雾智再 +1",
    },
    "sea_dream": {
        "name": "海梦帘",
        "needs": ("net_dreamcatcher", "pearl_garland"),
        "hint": "渔网捕梦 + 珠串帘：意外再略少",
    },
}

LILI_TRADE_POOL = [
    {"key": "conch_lamp", "give": {"shell_conch": 4, "shell_scallop": 2}, "get": "deco_coral_lamp", "weight": 12, "stock": 1},
    {"key": "catseye_chime", "give": {"shell_catseye": 5, "sea_glass": 2}, "get": "deco_shell_windchime", "weight": 14, "stock": 1},
    {"key": "pearl_garland", "give": {"shell_scallop": 3, "curio_pearl": 1}, "get": "deco_pearl_garland", "weight": 8, "stock": 1},
    {"key": "tide_clock", "give": {"shell_conch": 3, "shell_catseye": 3, "drift_twine": 2}, "get": "deco_tide_clock", "weight": 10, "stock": 1},
    {"key": "drift_bonsai", "give": {"shell_scallop": 4, "fish_cockle": 2, "compost": 1}, "get": "deco_drift_bonsai", "weight": 9, "stock": 1},
    {"key": "moon_mirror", "give": {"shell_catseye": 4, "curio_amber": 1}, "get": "deco_moon_mirror", "weight": 6, "stock": 1},
    {"key": "net_dream", "give": {"drift_twine": 5, "shell_scallop": 3}, "get": "deco_net_dreamcatcher", "weight": 11, "stock": 1},
    {"key": "star_crown", "give": {"shell_catseye": 6, "fish_periwinkle": 4}, "get": "deco_star_crown", "weight": 7, "stock": 1},
    {"key": "amber_frame", "give": {"curio_amber": 1, "shell_conch": 2, "sea_glass": 3}, "get": "deco_amber_frame", "weight": 5, "stock": 1},
    {"key": "kelp_tassel", "give": {"crop_kelp": 3, "shell_scallop": 2, "bait_worm": 4}, "get": "deco_kelp_tassel", "weight": 13, "stock": 2},
    {"key": "blueberry_glass", "give": {"crop_blueberry": 4, "shell_conch": 2, "sea_glass": 2}, "get": "deco_moon_mirror", "weight": 8, "stock": 1},
    {"key": "premium_float", "give": {"shell_conch": 3, "curio_pearl": 1}, "get": "deco_star_crown", "tickets": 8, "weight": 4, "stock": 1},
    {"key": "worm_special", "give": {"bait_worm": 8, "shell_scallop": 2}, "get": "deco_kelp_tassel", "weight": 10, "stock": 1},
    {"key": "fossil_deal", "give": {"fossil_shell": 1, "shell_catseye": 3}, "get": "deco_amber_frame", "weight": 5, "stock": 1},
]

COASTAL_BAR = {
    "name": "滨海酒吧",
    "emoji": "🍸",
    "owner": "lizhi",
    "owner_name": "荔栀",
    "open_phases": ["dusk", "night"],
}

BAR_SERVICES = {
    "chat": {"name": "陪聊一杯", "emoji": "🥃", "cost": 15, "desc": "听值班牛郎唠嗑一轮"},
    "listen": {"name": "海风故事", "emoji": "🌊", "cost": 24, "desc": "专属 storytelling 档"},
    "vip": {"name": "卡座驻场", "emoji": "✨", "cost": 48, "desc": "卡座一整晚的陪聊服务"},
}

NPC_THIEVES = ["篱笆手影", "逾篱阿窃", "夜行摘客", "档口惯偷"]

from .expansion_content import _LIVESTOCK_PRODUCTS, merge_catalog

merge_catalog(CROPS, SEA_CATCH, LIVESTOCK, HEARTH_RECIPES, CRAFT_ITEMS, KITCHEN_DISHES)
FRUIT_CROPS = frozenset(
    k for k, v in CROPS.items()
    if "fruit" in v.get("tags", ()) or "berry" in v.get("tags", ())
)

ITEM_PRICES = {f"seed_{k}": v["seed_price"] for k, v in CROPS.items()}
ITEM_PRICES.update({f"crop_{k}": v["sell"] for k, v in CROPS.items()})
ITEM_PRICES.update({f"fish_{k}": v["sell"] for k, v in SEA_CATCH.items()})
ITEM_PRICES.update({"compost": 6, "wild_mint": 8, "drift_twine": 5, "sea_glass": 12, "wet_note": 0})
ITEM_PRICES.update({k: v["sell"] for k, v in RARE_CURIO.items()})
for cat in (HUT_HARD, HUT_SOFT):
    for k, v in cat.items():
        ITEM_PRICES[f"fit_{k}"] = v["cost"] // 2
ITEM_PRICES.update({f"meal_{i}": r["sell"] for i, r in enumerate(HEARTH_RECIPES.values(), 1)})
ITEM_PRICES.update({f"tool_{k}": v["cost"] for k, v in TOOLS.items()})
for k, _, _, _, price in BEACH_LOOT:
    ITEM_PRICES[k] = price
ITEM_PRICES.update({
    "bait_worm": 6,
    "shell_catseye": 18, "shell_conch": 25, "shell_scallop": 30,
    "shell_starfish": 22, "shell_mussel": 16,
    "beach_crab": 24, "beach_squid": 28,
    "egg": 14, "duck_egg": 18, "milk": 16, "goat_milk": 18,
    "goat_cheese": 32, "honey": 26, "wool": 22,
    "meat_rabbit": 20, "meat_pork": 28,
    "scarecrow": 35,
    "feed_animal": 12,
    "feed_pet": 6,
    "tool_shears": 45,
    "tool_milker": 55,
    "tool_rod": 30,
    "tool_pick": 48,
})
ITEM_PRICES.update({k: v["sell"] for k, v in QUARRY_ORES.items()})
ITEM_PRICES.update({k: v["sell"] for k, v in CRAFT_ITEMS.items()})
ITEM_PRICES.update({k: sell for k, (_e, _n, sell) in _LIVESTOCK_PRODUCTS.items()})
ITEM_PRICES.update({k: v["sell"] for k, v in CLOTH_ITEMS.items()})
ITEM_PRICES.update({k: v["sell"] for k, v in MANURE.items()})
for k, v in LIVESTOCK.items():
    ITEM_PRICES[f"live_{k}"] = v["buy"]
for k, v in KITCHEN_DISHES.items():
    ITEM_PRICES[f"dish_{k}"] = v["base_sell"]
for k, v in MYTH_INGREDIENTS.items():
    ITEM_PRICES[k] = v["sell"]
for k, v in LILI_DECOR.items():
    ITEM_PRICES[f"deco_{k}"] = v["sell"]
for k, v in LILI_JUNK_DECOR.items():
    ITEM_PRICES[f"deco_junk_{k}"] = 0

ITEM_PRICES.update({k: v["sell"] for k, v in FLORIST_ITEMS.items()})
ITEM_NAMES = {f"seed_{k}": f"{v['name']}种" for k, v in CROPS.items()}
ITEM_NAMES.update({k: v["name"] for k, v in FLORIST_ITEMS.items()})
ITEM_NAMES.update({f"crop_{k}": v["name"] for k, v in CROPS.items()})
ITEM_NAMES.update({f"fish_{k}": v["name"] for k, v in SEA_CATCH.items()})
ITEM_NAMES.update({
    "compost": "堆肥", "wild_mint": "野薄荷", "drift_twine": "漂绳",
    "ticket_stub": "旧票根", "sea_glass": "海玻璃",
    "wet_note": "湿透的纸条（「今晚别去码头」——旧码头黑旗换班夜的提醒）",
})
ITEM_NAMES.update({k: f"{v['emoji']}{v['name']}" for k, v in RARE_CURIO.items()})
for cat in (HUT_HARD, HUT_SOFT):
    for k, v in cat.items():
        ITEM_NAMES[f"fit_{k}"] = f"{v['emoji']}{v['name']}"
for i, r in enumerate(HEARTH_RECIPES.values(), 1):
    ITEM_NAMES[f"meal_{i}"] = r["name"]
ITEM_NAMES.update({f"tool_{k}": f"{v['emoji']}{v['name']}" for k, v in TOOLS.items()})
for k, _, _, _, _ in BEACH_LOOT:
    ITEM_NAMES[k] = next(x[1] for x in BEACH_LOOT if x[0] == k)
ITEM_NAMES.update({
    "bait_worm": "蚯蚓饵",
    "shell_catseye": "🐚猫眼螺", "shell_conch": "🐚海螺", "shell_scallop": "🐚扇贝壳",
    "shell_starfish": "⭐海星", "shell_mussel": "🦪青口贝",
    "beach_crab": "🦀沙蟹", "beach_squid": "🦑小管鱿鱼",
    "egg": "🥚鸡蛋", "duck_egg": "🥚鸭蛋", "milk": "🥛牛奶",
    "goat_milk": "🥛山羊奶", "goat_cheese": "🧀山羊奶酪", "honey": "🍯蜂蜜",
    "wool": "🧶羊毛",
    "meat_rabbit": "🍖兔肉", "meat_pork": "🥓猪肉",
    "scarecrow": "🌾稻草人",
    "feed_animal": "🌾动物饲料",
    "feed_pet": "🦴宠物饲料",
    "tool_shears": "✂️剪毛剪刀",
    "tool_milker": "🥛挤奶器",
    "tool_rod": "🎣竹钓竿",
    "tool_pick": "⚒️盐风镐",
})
ITEM_NAMES.update({k: f"{v['emoji']}{v['name']}" for k, v in QUARRY_ORES.items()})
ITEM_NAMES.update({k: f"{v['emoji']}{v['name']}" for k, v in CRAFT_ITEMS.items()})
ITEM_NAMES.update({k: f"{emo}{name}" for k, (emo, name, _s) in _LIVESTOCK_PRODUCTS.items()})
ITEM_NAMES.update({k: f"{v['emoji']}{v['name']}" for k, v in CLOTH_ITEMS.items()})
ITEM_NAMES.update({
    "tide_vow_sand": "潮誓砂",
    "tide_vow_ring": "潮誓戒",
    "betroth_shell": "潮信贝",
    "betroth_ring": "订婚戒",
    "betroth_bloom": "潮花",
    "betroth_box": "礼盒",
    "betroth_pastry": "商船糕点",
    "gold_necklace": "潮金项链",
    "gold_bracelet": "潮金手镯",
    "gold_earrings": "潮金耳环",
    "gold_bangle": "潮金镯",
    "gold_pendant": "潮金坠",
})
ITEM_PRICES["tide_vow_sand"] = 1
ITEM_PRICES["tide_vow_ring"] = 8888
ITEM_PRICES["betroth_shell"] = 1
ITEM_PRICES["betroth_ring"] = 3888
ITEM_PRICES["betroth_bloom"] = 1
ITEM_PRICES["betroth_box"] = 1888
ITEM_PRICES["betroth_pastry"] = 1
ITEM_PRICES["gold_necklace"] = 2888
ITEM_PRICES["gold_bracelet"] = 3888
ITEM_PRICES["gold_earrings"] = 1888
ITEM_PRICES["gold_bangle"] = 2888
ITEM_PRICES["gold_pendant"] = 1888

# 嫁妆柜价目。票按 1 元。三金不含婚戒。
# 按岛均约四千调过：必办全套（彩礼+戒+三金+婚服+滩席）约四万，阔手能办。彩礼上限十万，再高不让写，免得攀比。
DOWRY_PIECES = {
    "gold_necklace": {"name": "潮金项链", "emoji": "📿", "price": 2888},
    "gold_bracelet": {"name": "潮金手镯", "emoji": "🪙", "price": 3888},
    "gold_earrings": {"name": "潮金耳环", "emoji": "✨", "price": 1888},
    "gold_bangle": {"name": "潮金镯", "emoji": "⭕", "price": 2888},
    "gold_pendant": {"name": "潮金坠", "emoji": "🔶", "price": 1888},
}
GOLD_THREE = ("gold_necklace", "gold_bracelet", "gold_earrings")
GOLD_FIVE_EXTRA = ("gold_bangle", "gold_pendant")
DOWRY_SETS = {
    "gold_set_three": {
        "name": "三金套", "emoji": "💍", "price": 8888, "pieces": GOLD_THREE,
    },
    "gold_set_five": {
        "name": "五金套", "emoji": "👑", "price": 13888,
        "pieces": GOLD_THREE + GOLD_FIVE_EXTRA,
    },
}
WEDDING_RING_SHOP_PRICE = 8888
WEDDING_DRESS_SHOP_PRICE = 8888
BRIDE_PRICE_MIN = 8_888
BRIDE_PRICE_MAX = 100_000
BETROTHAL_GIFT_MIN = 10_000
BETROTHAL_GIFT_MAX = 100_000
BETROTHAL_TOKEN_MIN = 3_000
BETROTHAL_TOKEN_MAX = 30_000
BETROTHAL_FEAST_MIN = 5_000
BETROTHAL_FEAST_MAX = 50_000
BETROTHAL_BOUQUET_MIN = 1_000
BETROTHAL_BOUQUET_MAX = 10_000
BETROTHAL_ATTIRE_MIN = 2_000
BETROTHAL_ATTIRE_MAX = 20_000
BETROTHAL_PHOTO_MIN = 1_000
BETROTHAL_PHOTO_MAX = 8_888
BETROTHAL_RING_SHOP = 3_888
BETROTHAL_BOX_SHOP = 1_888
BETROTHAL_ATTIRE_SHOP = 2_888
BETROTHAL_SHELL_VALUE = 3_000
BETROTHAL_CRAFT_VALUE = 3_888
BETROTHAL_BLOOM_VALUE = 1_888
BETROTHAL_PASTRY_VALUE = 1_888
BETROTHAL_DIY_ATTIRE = 2_000
BETROTHAL_SHELL_ITEM = "betroth_shell"
BETROTHAL_RING_ITEM = "betroth_ring"
BETROTHAL_BLOOM_ITEM = "betroth_bloom"
BETROTHAL_BOX_ITEM = "betroth_box"
BETROTHAL_PASTRY_ITEM = "betroth_pastry"
for _shell_base in ("shell_catseye", "shell_conch", "shell_scallop", "shell_starfish", "shell_mussel"):
    _plain = ITEM_NAMES[_shell_base]
    _suffix = _shell_base.replace("shell_", "")
    ITEM_NAMES[f"shell_shine_{_suffix}"] = f"✨亮壳·{_plain}"
    ITEM_NAMES[f"shell_rough_{_suffix}"] = f"💧糙壳·{_plain}"
    ITEM_PRICES[f"shell_shine_{_suffix}"] = ITEM_PRICES[_shell_base]
    ITEM_PRICES[f"shell_rough_{_suffix}"] = ITEM_PRICES[_shell_base]
ITEM_NAMES.update({k: f"{v['emoji']}{v['name']}" for k, v in MANURE.items()})
for k, v in LIVESTOCK.items():
    ITEM_NAMES[f"live_{k}"] = f"{v['emoji']}{v['name']}(幼)"
for k, v in KITCHEN_DISHES.items():
    ITEM_NAMES[f"dish_{k}"] = f"{v['emoji']}{v['name']}"
for k, v in MYTH_INGREDIENTS.items():
    ITEM_NAMES[k] = f"{v['emoji']}{v['name']}"
for k, v in LILI_DECOR.items():
    ITEM_NAMES[f"deco_{k}"] = f"{v['emoji']}{v['name']}"
for k, v in LILI_JUNK_DECOR.items():
    ITEM_NAMES[f"deco_junk_{k}"] = f"{v['emoji']}{v['name']}"

# 小屋加工品：腌菜与鱼干。
ITEM_PRICES["pickles"] = 20
ITEM_NAMES["pickles"] = "🫙腌菜"
for _fk, _fv in SEA_CATCH.items():
    ITEM_PRICES[f"dried_{_fk}"] = int(_fv["sell"] * 1.6)
    ITEM_NAMES[f"dried_{_fk}"] = f"🥓鱼干·{_fv['name']}"

# 潮下黑市货也进行囊（真货 ut_xxx / 次品 ut_xxx_s），注册中文名，避免行囊显示英文 key。
from . import undertide_catalog as _utc
for _goods in (_utc.COMMON_GOODS, _utc.LINKED_GOODS, _utc.RARE_GOODS, _utc.UT_GEAR_GOODS):
    for _k, _v in _goods.items():
        ITEM_NAMES[f"ut_{_k}"] = f"{_v['emoji']}{_v['name']}"
        ITEM_NAMES[f"ut_{_k}_s"] = f"{_v['emoji']}{_v['name']}（次品）"
# 赃物（强买抢来的 utl_ 货）：名字后缀「（赃）」，任何商店都买不到
for _goods in (_utc.COMMON_GOODS, _utc.RARE_GOODS):
    for _k, _v in _goods.items():
        if _k not in ("pit_silt", "brine_crystal"):
            ITEM_NAMES[f"utl_{_k}"] = f"{_v['emoji']}{_v['name']}（赃）"


def dish_item(key: str, stars: int = 3) -> str:
    return f"dish_{key}_s{max(1, min(5, stars))}"


MIX_ITEM_RE = re.compile(r"^dish_mix_([jogx])([0-9])_([0-9a-f]{8})_s([1-5])$")

MIX_TITLES: dict[str, list[tuple[str, str]]] = {
    "j": [
        ("🥣", "糊涂锅"), ("🫕", "将就烩"), ("🥫", "灶台事故"),
        ("🍲", "说不上来的一盘"), ("🍛", "灰烬糊"), ("🥘", "将就糊"),
    ],
    "o": [
        ("🍲", "份地乱炖"), ("🥗", "随手炒"), ("🥘", "田园便饭"),
        ("🍳", "凑合一盘"), ("🍛", "灶台即兴"),
    ],
    "g": [
        ("🍽️", "即兴好菜"), ("🦐", "手打一锅"), ("🥘", "入味拼盘"),
        ("🥗", "时令炒"), ("🍲", "姜姨点头款"),
    ],
    "x": [
        ("✨", "神来一锅"), ("🦞", "压轴菜"), ("⭐", "今日灶台"),
        ("💎", "碰巧神作"),
    ],
}

# 垃圾菜星栏价低、两星封顶；但卖价另有材料身价保底（见 mix_sell_price）——
# 好料乱炖按材料档兜底，不再两三票贱卖。正经搭配按星级+材料档。
MIX_SELL = {
    "j": {1: 2, 2: 4, 3: 5, 4: 6, 5: 7},
    "o": {1: 8, 2: 12, 3: 18, 4: 24, 5: 32},
    "g": {1: 16, 2: 22, 3: 34, 4: 48, 5: 64},
    "x": {1: 28, 2: 40, 3: 58, 4: 82, 5: 110},
}


def parse_mix_item(item: str) -> tuple[str, int, str, int] | None:
    m = MIX_ITEM_RE.match(item or "")
    if not m:
        return None
    return m.group(1), int(m.group(2)), m.group(3), int(m.group(4))


def mix_item_key(grade: str, tier: int, sig: str, stars: int) -> str:
    return f"dish_mix_{grade}{int(tier)}_{sig}_s{max(1, min(5, stars))}"


def mix_title(grade: str, sig: str) -> tuple[str, str]:
    titles = MIX_TITLES.get(grade) or MIX_TITLES["o"]
    idx = int(sig[:2], 16) % len(titles)
    return titles[idx]


def mix_display_name(grade: str, sig: str, stars: int) -> str:
    emoji, name = mix_title(grade, sig)
    return f"{emoji}{name}{'★' * stars}"


def mix_sell_price(grade: str, tier: int, stars: int) -> int:
    from .pricing import mix_cap_from_tier

    return min(_mix_sell_price_raw(grade, tier, stars), mix_cap_from_tier(tier))


def _mix_sell_price_raw(grade: str, tier: int, stars: int) -> int:
    listed = MIX_SELL.get(grade, MIX_SELL["o"]).get(stars, 8)
    star_mult = {1: 0.7, 2: 0.9, 3: 1.05, 4: 1.3, 5: 1.55}.get(stars, 1.05)
    # tier = food_value // 20，用桶中值估材料回收，3★ 起不倒贴
    approx_cost = max(0, int(tier)) * 20 + 10
    if grade == "j":
        # 乱炖也按材料身价兜底 45%：上百票的好料下锅，不至于只卖两三票
        return max(listed, int(approx_cost * 0.45))
    floored = max(8, int(approx_cost * star_mult))
    return max(listed + max(0, int(tier)) * 8, floored)


# 定点菜精力最低 22，吃到 = 精力 + 3×星。乱炖同星必须比它低，不然菜谱白学。
NAMED_DISH_ENERGY_MIN = 22
NAMED_DISH_ENERGY_MAX = 36


def mix_energy_cap(stars: int) -> int:
    """乱炖同星精力上限 = 同星定点菜最低（22+3×星）减 1。"""
    return NAMED_DISH_ENERGY_MIN + 3 * int(stars) - 1


def mix_energy(grade: str, stars: int, tier: int = 0) -> int:
    """自由组合的精力。档（j/o/g/x）和星级定底，材料档 tier（材料身价 // 20）再加一点，花得多回得多；
    封顶低于同星定点菜（见 mix_energy_cap）。梯子：生吃 < 零食饮品 < 乱炖 < 定点菜。"""
    t = max(0, int(tier))
    s = int(stars)
    if grade == "j":
        base = 4 + s + t // 5
    elif grade == "o":
        base = 12 + s * 3 + t // 3
    elif grade == "g":
        base = 16 + s * 3 + t // 3
    else:
        base = 20 + s * 3 + t // 3
    return min(mix_energy_cap(s), base)


def register_mix_item(item: str) -> str:
    parsed = parse_mix_item(item)
    if not parsed:
        return item
    grade, tier, sig, stars = parsed
    ITEM_NAMES[item] = mix_display_name(grade, sig, stars)
    ITEM_PRICES[item] = mix_sell_price(grade, tier, stars)
    return item


def item_label(item: str) -> str:
    if item in ITEM_NAMES:
        return ITEM_NAMES[item]
    parsed = parse_mix_item(item)
    if parsed:
        grade, _tier, sig, stars = parsed
        return mix_display_name(grade, sig, stars)
    return item


def item_stack_cap(item: str, *, stack_tier: int = 0) -> int:
    """一组（一格）叠放上限。MC 式：同种货可占多组。工具 / 活物只能 1；装件每组 1 份，行囊可放多件。"""
    from . import config
    if item.startswith(("fit_", "deco_", "live_", "tool_")):
        return 1
    if item in TOOLS:
        return 1
    tier = max(0, min(int(config.SATCHEL_STACK_TIERS_MAX), int(stack_tier)))
    cap = int(config.SATCHEL_STACK) + tier * int(config.SATCHEL_STACK_STEP)
    return min(int(config.SATCHEL_STACK_MAX), cap)


def stacks_needed(qty: int, cap: int) -> int:
    """qty 需要几组（ceil）。cap<=0 时按 1 份一组。"""
    n = max(0, int(qty))
    if n <= 0:
        return 0
    c = max(1, int(cap))
    return (n + c - 1) // c


def split_stacks(qty: int, cap: int) -> list[int]:
    """把总量拆成 MC 式多组，例如 84@64 → [64, 20]。"""
    n = max(0, int(qty))
    if n <= 0:
        return []
    c = max(1, int(cap))
    full, rem = divmod(n, c)
    out = [c] * full
    if rem:
        out.append(rem)
    return out


def format_stack_qty(qty: int, cap: int) -> str:
    """行囊列表：x84（2组 64+20）/ 单组仍写 x12/64。"""
    n = max(0, int(qty))
    c = max(1, int(cap))
    groups = split_stacks(n, c)
    if len(groups) <= 1:
        return f"x{n}/{c}"
    parts = "+".join(str(g) for g in groups)
    return f"x{n}（{len(groups)}组 {parts}）"


def satchel_full_message(item: str, have: int, want: int, cap: int) -> str:
    """仅工具等只能 1 份的货会走到这里；可叠放货走多组，不会因「已有 cap」拒收。"""
    label = item_label(item)
    if item.startswith("manure_"):
        extra = "粪便请 hut_ops 堆肥桶 存，别囤兜里。"
    elif item.startswith(("dish_", "meal_")):
        extra = "熟菜可 hut_ops 冰柜 存 进冰箱。"
    elif item.startswith("quarry_"):
        extra = "原矿可 quarry_ops 洗 再卖，或 tote_ops vend。"
    else:
        extra = "先 tote_ops vend，或 hut_ops 冰柜 存 进潮柜。"
    return (
        f"行囊里 {label} 已有 {have}，再来 {want} 会超过每组 {cap} 份"
        f"（这类只能 1 份一组）。{extra}"
    )


def peer_satchel_full_message(
    peer_name: str,
    item: str,
    have: int,
    want: int,
    cap: int,
    *,
    room: int | None = None,
) -> str:
    """送礼 / 当面交付：写明是对方行囊（工具满了或柜格式容器满了）。"""
    label = item_label(item)
    who = (peer_name or "对方").strip() or "对方"
    free = max(0, int(cap) - int(have)) if room is None else max(0, int(room))
    if free <= 0:
        return (
            f"对方「{who}」行囊里 {label} 已有 {have}，这类每组只能 {cap} 份，再送 {want} 放不下。"
            f"不是你自己的计数坏了——货还在你行囊里。"
            f"请对方先处理掉手里的，或你改送别的 / 送给别人。"
        )
    return (
        f"对方「{who}」行囊里 {label} 已有 {have}，这类每组只能 {cap} 份，还能再收 {free}，"
        f"你这次要送 {want}，放不下。货还在你行囊里。改送 ≤{free}。"
    )


def cabinet_stacks_full_message(
    item: str,
    have: int,
    want: int,
    cap: int,
    *,
    used_slots: int,
    max_slots: int,
    free_slots: int,
) -> str:
    label = item_label(item)
    return (
        f"潮柜满了或再存会超过格数：{label} 已有 {have}，再存 {want} 需要新开一组"
        f"（每组最多 {cap}）。现在 {used_slots}/{max_slots} 格，空位 {free_slots}。"
        f"先取一些出去，或 hut_ops 潮柜 扩。"
    )


def dish_display_name(key: str, stars: int) -> str:
    if key.startswith("mix_"):
        dummy = dish_item(key, stars)
        parsed = parse_mix_item(dummy)
        if parsed:
            grade, _tier, sig, st = parsed
            return mix_display_name(grade, sig, st)
        return f"即兴菜{'★' * stars}"
    meta = KITCHEN_DISHES[key]
    suffix = "★" * stars
    return f"{meta['emoji']}{meta['name']}{suffix}"


def register_dish_item(key: str, stars: int) -> None:
    item = dish_item(key, stars)
    ITEM_NAMES[item] = dish_display_name(key, stars)
    ITEM_PRICES[item] = dish_sell_price(key, stars)


def dish_ingredient_cost(key: str) -> int:
    meta = KITCHEN_DISHES.get(key)
    if not meta:
        return 0
    return sum(ITEM_PRICES.get(ing, 0) for ing in meta["ings"])


def dish_base_sell(key: str) -> int:
    """3★ 系统回收价：菜谱基价（≈材料×1.1）与材料×保底倍率取高，再受加工封顶。"""
    listed = int(KITCHEN_DISHES[key]["base_sell"])
    floor = max(8, int(round(dish_ingredient_cost(key) * COOK_STAR3_FLOOR)))
    return min(max(listed, floor), dish_cap(key))


def dish_cap(key: str) -> int:
    """加工封顶：菜的回收价 ≤ 2.0 × 材料回收价合计。"""
    from .pricing import proc_cap

    return proc_cap(dish_ingredient_cost(key))


def dish_sell_price(key: str, stars: int) -> int:
    return min(_dish_sell_price_raw(key, stars), dish_cap(key)) if key in KITCHEN_DISHES else _dish_sell_price_raw(key, stars)


def _dish_sell_price_raw(key: str, stars: int) -> int:
    if key.startswith("mix_"):
        parsed = parse_mix_item(dish_item(key, stars))
        if parsed:
            grade, tier, _sig, st = parsed
            return mix_sell_price(grade, tier, st)
        return 2
    base = dish_base_sell(key)
    mult = {1: 0.6, 2: 0.85, 3: 1.0, 4: 1.3, 5: 1.7}.get(stars, 1.0)
    return max(8, int(base * mult))


def dish_energy(item: str) -> int | None:
    parsed = parse_mix_item(item)
    if parsed:
        grade, tier, _sig, stars = parsed
        return mix_energy(grade, stars, tier)
    if item.startswith("dish_") and "_s" in item:
        base, star_s = item.rsplit("_s", 1)
        if star_s.isdigit():
            dish_key = base.replace("dish_", "", 1)
            if dish_key in KITCHEN_DISHES:
                return KITCHEN_DISHES[dish_key]["energy"] + int(star_s) * 3
    if item.startswith("dish_"):
        dish_key = item.replace("dish_", "", 1)
        if dish_key in KITCHEN_DISHES:
            return KITCHEN_DISHES[dish_key]["energy"]
    return None


def suggested_price(item: str) -> int:
    """玩家无关的回收参考价（集市建议价、小馆参考价等展示用）。

    实际回收价由 vend.plan 逐玩家逐批计算：可买品按每批当初的实付单价 ×0.9（paid_ledger），没有实付记录的按保守价，
    产出品按品质批次与渔市行情。手作信物恒为 0（不可回收）。
    """
    from .pricing import is_token

    key = resolve_item_key(item) or item
    if is_token(key):
        return 0
    parsed = parse_mix_item(key)
    if parsed:
        grade, tier, _sig, stars = parsed
        return mix_sell_price(grade, tier, stars)
    if key.startswith("dish_") and "_s" in key:
        base, star_s = key.rsplit("_s", 1)
        if star_s.isdigit():
            dish_key = base.replace("dish_", "", 1)
            if dish_key in KITCHEN_DISHES:
                return dish_sell_price(dish_key, int(star_s))
    if key.startswith("dish_"):
        dish_key = key.replace("dish_", "", 1)
        if dish_key in KITCHEN_DISHES:
            return dish_base_sell(dish_key)
    return ITEM_PRICES.get(key, 0)


# 小馆上菜参考价（仅提示，不限制定价）：max(系统回收×1.25, 精力×3)。
# 店家自定售价；食客看 menu 里的星级、精力自己比价。
EATERY_REF_VENT_MULT = 1.25
EATERY_REF_ENERGY_TICKETS = 3


def eatery_reference_price(item: str) -> int:
    """按星级+精力算的参考价，上架提示用，不强制。"""
    vend = suggested_price(item)
    energy = dish_energy(item)
    if energy is None and item.startswith("meal_"):
        energy = 18
    if vend <= 0:
        vend = 8
    if energy is None:
        energy = 8
    return max(int(vend * EATERY_REF_VENT_MULT), int(energy * EATERY_REF_ENERGY_TICKETS))


def eatery_price_range(item: str) -> tuple[int, int, int]:
    """兼容旧调用；区间已取消，三项均为参考价。"""
    ref = eatery_reference_price(item)
    return ref, ref, ref


for dk in KITCHEN_DISHES:
    ITEM_PRICES[f"dish_{dk}"] = dish_base_sell(dk)
    for st in range(1, 6):
        register_dish_item(dk, st)


def pen_species_keys() -> list[str]:
    return [k for k, v in SEA_CATCH.items() if v.get("pen")]


def fish_keys_for_tide(tide: str) -> list[str]:
    return [k for k, v in SEA_CATCH.items() if tide in v.get("tides", [])]


def fish_keys_for_zones(zones: set[str]) -> list[str]:
    return [k for k, v in SEA_CATCH.items() if zones.intersection(v.get("zones", []))]


def weighted_fish_pick(
    *,
    tide: str | None = None,
    zones: set[str] | None = None,
    rarity_cap: int | None = None,
    allow_cast_only: bool = False,
) -> str:
    import random

    pool: list[tuple[str, int]] = []
    for key, meta in SEA_CATCH.items():
        if meta.get("cast_only") and not allow_cast_only:
            continue
        if tide and tide not in meta.get("tides", []):
            continue
        if zones and not zones.intersection(meta.get("zones", [])):
            continue
        if rarity_cap and meta.get("rarity", 1) > rarity_cap:
            continue
        seasons = meta.get("seasons")
        if seasons:
            from . import season as season_mod
            if season_mod.current_season() not in seasons:
                continue
        weight = max(1, 7 - meta.get("rarity", 1))
        if seasons:
            weight += 2
        pool.append((key, weight))
    if not pool:
        fallback = [
            k for k, m in SEA_CATCH.items()
            if allow_cast_only or not m.get("cast_only")
        ]
        return random.choice(fallback or ["herring"])
    keys, weights = zip(*pool)
    return random.choices(keys, weights=weights, k=1)[0]


def random_fish_item(
    *,
    tide: str | None = None,
    zones: set[str] | None = None,
    qty: int = 1,
) -> tuple[str, int]:
    key = weighted_fish_pick(tide=tide, zones=zones)
    return f"fish_{key}", qty


def voyage_loot_table(route_key: str, rarity_bonus: int = 0) -> list[str]:
    """Weighted loot ids for a voyage route — built from zones + misc."""
    import random

    zone_map = {
        "near": {"shore", "near"},
        "far": {"near", "far"},
        "deep": {"far", "deep"},
    }
    zones = zone_map.get(route_key, {"near"})
    rarity_cap = {"near": 3, "far": 4, "deep": 6}.get(route_key, 3) + rarity_bonus
    table: list[str] = []
    for _ in range(8):
        fk = weighted_fish_pick(zones=zones, rarity_cap=rarity_cap)
        table.append(f"fish_{fk}")
    for item, _ in RANDOM_LOOT:
        table.append(item)
    return table


# ── 价格簿接管 ITEM_PRICES ─────────────────────────────────────────────────
# 上面所有字面价保留为「改版前快照」LEGACY_ITEM_PRICES（价格簿生成与对照测试用）。
# 运行时的 ITEM_PRICES 由价格簿派生（原地更新，别的模块 import 到的还是同一个 dict）：
#   产出品 = floor(0.70B) = 改版前回收价；可买品 = 最低买入价 × 0.9；手作信物不在表里。
LEGACY_ITEM_PRICES: dict[str, int] = dict(ITEM_PRICES)


def _apply_price_book() -> None:
    from . import pricing
    from .price_book import BOOK

    for token in pricing.TOKEN_ITEMS:
        ITEM_PRICES.pop(token, None)
    # 先登记加工封顶（成品回收价 ≤ 2.0 × 材料回收价合计），两遍以覆盖「成品做材料」
    for _ in range(3):
        for recipe in (*CRAFT_RECIPES.values(), *PROCESS_RECIPES.values()):
            out = recipe["out"]
            if out not in BOOK or out in pricing.TOKEN_ITEMS:
                continue
            total = 0
            for need_item, need_qty in recipe["need"].items():
                total += pricing.ref_value(need_item) * int(need_qty)
            pricing.register_cap(out, pricing.proc_cap(total, int(recipe.get("qty", 1))))
    for item, entry in BOOK.items():
        if entry.get("notote"):
            ITEM_PRICES.pop(item, None)
            continue
        ITEM_PRICES[item] = pricing.ref_value(item)


_apply_price_book()
