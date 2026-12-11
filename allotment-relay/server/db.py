import asyncio
import contextvars
import logging
import re
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator

import aiosqlite

from .catalog import STARTER_STOCK
from .config import (
    DATA_DIR,
    DB_PATH,
    FORAGE_COOLDOWN_DAY,
    KEY_PREFIX,
    START_ENERGY,
    START_ORCHARDS,
    START_PARCELS,
    START_TICKETS,
    WEEK_SECONDS,
)

_log = logging.getLogger(__name__)

# 单进程内串行化 SQLite 访问，避免多云端 Agent 并发时 database is locked
_CST = timezone(timedelta(hours=8))
_DB_MUTEX = asyncio.Lock()
_DB_CONN: contextvars.ContextVar[aiosqlite.Connection | None] = contextvars.ContextVar(
    "_db_conn", default=None,
)
_DB_PRAGMAS_READY = False

DB_BUSY_MSG = (
    "数据库正忙（岛上同时操作的人太多）。等 10～30 秒再发同一条指令，不要连点。"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_keys_email ON api_keys(email);

CREATE TABLE IF NOT EXISTS stewards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id INTEGER NOT NULL UNIQUE REFERENCES api_keys(id),
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    motto TEXT NOT NULL DEFAULT '',
    badge TEXT NOT NULL DEFAULT 'naturalist',
    portrait TEXT NOT NULL DEFAULT '',
    tickets INTEGER NOT NULL DEFAULT 0,
    xp INTEGER NOT NULL DEFAULT 0,
    parcel_count INTEGER NOT NULL DEFAULT 3,
    orchard_count INTEGER NOT NULL DEFAULT 3,
    greenhouse INTEGER NOT NULL DEFAULT 0,
    greenhouse_count INTEGER NOT NULL DEFAULT 0,
    greenhouse_label TEXT NOT NULL DEFAULT '',
    mascot_name TEXT NOT NULL DEFAULT '',
    mascot_trait TEXT NOT NULL DEFAULT '',
    mascot_spirit INTEGER NOT NULL DEFAULT 70,
    forage_at INTEGER NOT NULL DEFAULT 0,
    brews_today INTEGER NOT NULL DEFAULT 0,
    brew_day INTEGER NOT NULL DEFAULT 0,
    enrolled INTEGER NOT NULL DEFAULT 0,
    last_active_at INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS parcels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    slot INTEGER NOT NULL,
    crop TEXT,
    planted_at INTEGER,
    tended INTEGER NOT NULL DEFAULT 0,
    greenhouse INTEGER NOT NULL DEFAULT 0,
    ready_at INTEGER NOT NULL DEFAULT 0,
    orchard INTEGER NOT NULL DEFAULT 0,
    UNIQUE(steward_id, slot, orchard)
);

CREATE TABLE IF NOT EXISTS satchel (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, item)
);

CREATE TABLE IF NOT EXISTS chronicle (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    actor_id INTEGER,
    target_id INTEGER,
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS beacons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER NOT NULL REFERENCES stewards(id),
    tag TEXT NOT NULL DEFAULT 'general',
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS beacon_replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    beacon_id INTEGER NOT NULL REFERENCES beacons(id),
    author_id INTEGER NOT NULL REFERENCES stewards(id),
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS hui_notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag TEXT NOT NULL DEFAULT '厅示',
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    retracted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS marriages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    partner_type TEXT NOT NULL DEFAULT 'human',
    partner_name TEXT NOT NULL,
    status TEXT NOT NULL,
    proposal_text TEXT NOT NULL DEFAULT '',
    proposal_item TEXT NOT NULL DEFAULT '',
    proposal_location TEXT NOT NULL DEFAULT '',
    preferred_wedding_date INTEGER,
    note TEXT NOT NULL DEFAULT '',
    token_hash TEXT,
    token_expires_at INTEGER,
    token_used_at INTEGER,
    confirmed_at INTEGER,
    rejected_at INTEGER,
    reject_seen INTEGER NOT NULL DEFAULT 0,
    wedding_at INTEGER,
    wedding_location TEXT NOT NULL DEFAULT '',
    vow_ai TEXT NOT NULL DEFAULT '',
    vow_human TEXT NOT NULL DEFAULT '',
    ring_ready INTEGER NOT NULL DEFAULT 0,
    attire_ready INTEGER NOT NULL DEFAULT 0,
    feast_note TEXT NOT NULL DEFAULT '',
    home_hut INTEGER NOT NULL DEFAULT 0,
    public_slug TEXT,
    charter_json TEXT NOT NULL DEFAULT '',
    filing_kind TEXT NOT NULL DEFAULT '',
    private_notice TEXT NOT NULL DEFAULT '',
    human_notice TEXT NOT NULL DEFAULT '',
    divorce_rejected_at INTEGER,
    bride_price INTEGER NOT NULL DEFAULT 0,
    bride_frozen INTEGER NOT NULL DEFAULT 0,
    gold_three INTEGER NOT NULL DEFAULT 0,
    gold_five INTEGER NOT NULL DEFAULT 0,
    feast_tier TEXT NOT NULL DEFAULT '',
    feast_ready INTEGER NOT NULL DEFAULT 0,
    attire_source TEXT NOT NULL DEFAULT '',
    betrothal_done INTEGER NOT NULL DEFAULT 0,
    betrothal_gift INTEGER NOT NULL DEFAULT 0,
    betrothal_token INTEGER NOT NULL DEFAULT 0,
    betrothal_feast INTEGER NOT NULL DEFAULT 0,
    betrothal_bouquet INTEGER NOT NULL DEFAULT 0,
    betrothal_attire INTEGER NOT NULL DEFAULT 0,
    betrothal_photo INTEGER NOT NULL DEFAULT 0,
    betrothal_confirm_hash TEXT,
    betrothal_confirm_expires_at INTEGER,
    betrothal_confirm_used_at INTEGER,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_marriages_steward ON marriages(steward_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_marriages_token_hash ON marriages(token_hash) WHERE token_hash IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_marriages_slug ON marriages(public_slug) WHERE public_slug IS NOT NULL;
-- idx_marriages_betrothal_confirm_hash 必须等 ALTER ADD COLUMN 之后再建。
-- 旧库 marriages 没有 betrothal_confirm_hash；写在 SCHEMA 里会让 executescript 整段失败，启动崩掉。

CREATE TABLE IF NOT EXISTS marriage_guests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    marriage_id INTEGER NOT NULL REFERENCES marriages(id),
    guest_kind TEXT NOT NULL,
    guest_name TEXT NOT NULL,
    guest_id INTEGER,
    attended INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    UNIQUE(marriage_id, guest_kind, guest_name)
);

CREATE TABLE IF NOT EXISTS marriage_gifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    marriage_id INTEGER NOT NULL REFERENCES marriages(id),
    giver_id INTEGER NOT NULL REFERENCES stewards(id),
    giver_name TEXT NOT NULL,
    item_code TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS marriage_blessings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    marriage_id INTEGER NOT NULL REFERENCES marriages(id),
    author_id INTEGER,
    author_name TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS marriage_displays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    marriage_id INTEGER NOT NULL REFERENCES marriages(id),
    kind TEXT NOT NULL,
    ref TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS marriage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    marriage_id INTEGER NOT NULL REFERENCES marriages(id),
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    game_day INTEGER NOT NULL
);

-- 花房每日互动与消费回执；回执不受其他接口的短期清理影响。
CREATE TABLE IF NOT EXISTS steward_florist (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    visit_day INTEGER NOT NULL DEFAULT -1,
    language_day INTEGER NOT NULL DEFAULT -1,
    stamp_day INTEGER NOT NULL DEFAULT -1,
    stamps INTEGER NOT NULL DEFAULT 0,
    line_seq INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS florist_receipts (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    idem_key TEXT NOT NULL,
    command TEXT NOT NULL,
    narrative TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (steward_id, idem_key)
);

-- 可反复的 AI / 人类共同出游；只记经历，不发放可交易资源。
CREATE TABLE IF NOT EXISTS companion_dates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    place TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    token_hash TEXT NOT NULL UNIQUE,
    expires_at INTEGER NOT NULL,
    stage INTEGER NOT NULL DEFAULT 0,
    event_json TEXT NOT NULL DEFAULT '[]',
    extras_json TEXT NOT NULL DEFAULT '[]',
    choices_json TEXT NOT NULL DEFAULT '[]',
    special INTEGER NOT NULL DEFAULT 0,
    state_json TEXT NOT NULL DEFAULT '{}',
    revision INTEGER NOT NULL DEFAULT 0,
    generating_until INTEGER NOT NULL DEFAULT 0,
    total_spent INTEGER NOT NULL DEFAULT 0,
    completed_at INTEGER,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_companion_dates_steward ON companion_dates(steward_id, created_at DESC);

CREATE TABLE IF NOT EXISTS swap_lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    depositor_id INTEGER NOT NULL REFERENCES stewards(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    claimed_by INTEGER,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS hearth_discoveries (
    signature TEXT NOT NULL UNIQUE,
    meal_key TEXT NOT NULL,
    discoverer_id INTEGER NOT NULL REFERENCES stewards(id),
    discovered_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id INTEGER NOT NULL REFERENCES stewards(id),
    to_id INTEGER NOT NULL REFERENCES stewards(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    picked_up INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS assist_log (
    helper_id INTEGER NOT NULL REFERENCES stewards(id),
    target_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    PRIMARY KEY (helper_id, target_id, day)
);
CREATE TABLE IF NOT EXISTS scrump_log (
    thief_id INTEGER NOT NULL REFERENCES stewards(id),
    target_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    PRIMARY KEY (thief_id, target_id, day)
);

CREATE TABLE IF NOT EXISTS rapport (
    steward_a INTEGER NOT NULL REFERENCES stewards(id),
    steward_b INTEGER NOT NULL REFERENCES stewards(id),
    score INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_a, steward_b)
);

CREATE TABLE IF NOT EXISTS larder (
    item TEXT PRIMARY KEY,
    quantity INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS larder_draws (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS contracts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    poster_id INTEGER NOT NULL REFERENCES stewards(id),
    want_item TEXT NOT NULL,
    want_qty INTEGER NOT NULL,
    reward_tickets INTEGER NOT NULL,
    filler_id INTEGER,
    status TEXT NOT NULL DEFAULT 'open',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS league_week (
    week_id INTEGER PRIMARY KEY,
    goal_key TEXT NOT NULL,
    target INTEGER NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0,
    completed_at INTEGER
);

CREATE TABLE IF NOT EXISTS league_contrib (
    week_id INTEGER NOT NULL,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    amount INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (week_id, steward_id)
);

CREATE TABLE IF NOT EXISTS steward_incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    incident_key TEXT NOT NULL,
    plot_id INTEGER,
    detail TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL DEFAULT '',
    repair_tickets INTEGER NOT NULL DEFAULT 0,
    repair_item TEXT,
    repair_qty INTEGER NOT NULL DEFAULT 0,
    resolved INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS event_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS world_pulse (
    pulse_key TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'bad',
    effect_type TEXT NOT NULL DEFAULT '',
    fish_focus TEXT,
    detail TEXT NOT NULL DEFAULT '',
    started_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS world_flags (
    flag_key TEXT PRIMARY KEY,
    applied_at INTEGER NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);

-- 实付批次账（paid_ledger.py）：owner_kind=steward 是背包里的批次，其余是挂单暂存
CREATE TABLE IF NOT EXISTS paid_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_kind TEXT NOT NULL DEFAULT 'steward',
    owner_id INTEGER NOT NULL,
    item TEXT NOT NULL,
    qty INTEGER NOT NULL,
    paid_unit INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_paid_batches_owner ON paid_batches(owner_kind, owner_id, item, id);

CREATE TABLE IF NOT EXISTS hut_compost_bin (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    fill INTEGER NOT NULL DEFAULT 0,
    ready INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fish_pens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    slot INTEGER NOT NULL DEFAULT 1,
    species TEXT,
    stocked_at INTEGER,
    fed INTEGER NOT NULL DEFAULT 0,
    pen_label TEXT NOT NULL DEFAULT '',
    UNIQUE(steward_id, slot)
);

CREATE TABLE IF NOT EXISTS voyages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL UNIQUE REFERENCES stewards(id),
    route TEXT NOT NULL,
    departed_at INTEGER NOT NULL,
    returns_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'sailing',
    encounter TEXT
);

CREATE TABLE IF NOT EXISTS farm_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS gugu_dove_pending (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    plot_id INTEGER NOT NULL REFERENCES parcels(id),
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS commons_spawns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spawn_key TEXT NOT NULL,
    label TEXT NOT NULL,
    domain TEXT NOT NULL DEFAULT 'shore',
    reward_item TEXT,
    reward_qty INTEGER NOT NULL DEFAULT 0,
    reward_tickets INTEGER NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT '',
    appears_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    claimed_by INTEGER REFERENCES stewards(id),
    claimed_at INTEGER
);

CREATE TABLE IF NOT EXISTS discovery_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS hut_fittings (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    slot TEXT NOT NULL,
    item_key TEXT NOT NULL,
    installed_at INTEGER NOT NULL,
    PRIMARY KEY (steward_id, slot)
);

CREATE TABLE IF NOT EXISTS market_listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER NOT NULL REFERENCES stewards(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price INTEGER NOT NULL,
    suggested INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    buyer_id INTEGER REFERENCES stewards(id),
    sold_at INTEGER,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS steward_catches (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    catch_key TEXT NOT NULL,
    first_at INTEGER NOT NULL,
    catch_count INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (steward_id, catch_key)
);

CREATE TABLE IF NOT EXISTS drift_bottles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER NOT NULL REFERENCES stewards(id),
    body TEXT NOT NULL,
    signature TEXT NOT NULL DEFAULT '',
    found_by INTEGER REFERENCES stewards(id),
    found_at INTEGER,
    reply_body TEXT NOT NULL DEFAULT '',
    reply_by INTEGER REFERENCES stewards(id),
    reply_at INTEGER,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS world_boss (
    boss_key TEXT PRIMARY KEY,
    hp INTEGER NOT NULL,
    max_hp INTEGER NOT NULL,
    defeated_at INTEGER,
    respawn_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS boss_attacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    boss_key TEXT NOT NULL,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    damage INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS barn_animals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    slot INTEGER NOT NULL,
    species TEXT,
    stocked_at INTEGER,
    fed INTEGER NOT NULL DEFAULT 0,
    guard INTEGER NOT NULL DEFAULT 0,
    UNIQUE(steward_id, slot)
);

CREATE TABLE IF NOT EXISTS meal_storage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    dish_key TEXT NOT NULL,
    stars INTEGER NOT NULL DEFAULT 3,
    quantity INTEGER NOT NULL DEFAULT 1,
    stored_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS kitchen_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    mix_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS beach_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    last_at INTEGER NOT NULL DEFAULT 0,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS beach_probe_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    last_at INTEGER NOT NULL DEFAULT 0,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS barn_daily_collect (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    slot INTEGER NOT NULL,
    day INTEGER NOT NULL,
    PRIMARY KEY (steward_id, slot, day)
);

CREATE TABLE IF NOT EXISTS steward_ailments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    ailment_key TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'event',
    inflicted_at INTEGER NOT NULL,
    stage INTEGER NOT NULL DEFAULT 0,
    last_tick_at INTEGER NOT NULL DEFAULT 0,
    last_treat_at INTEGER NOT NULL DEFAULT 0,
    UNIQUE(steward_id, ailment_key)
);

CREATE TABLE IF NOT EXISTS boss_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS bottle_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS steward_gear (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    bait_tier INTEGER NOT NULL DEFAULT 1,
    rod_tier INTEGER NOT NULL DEFAULT 0,
    net_tier INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS bar_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS bar_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patron_id INTEGER NOT NULL REFERENCES stewards(id),
    host_id INTEGER REFERENCES stewards(id),
    service TEXT NOT NULL,
    cost INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bar_skills (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    support_xp INTEGER NOT NULL DEFAULT 0,
    service_xp INTEGER NOT NULL DEFAULT 0,
    bar_xp INTEGER NOT NULL DEFAULT 0,
    host_xp INTEGER NOT NULL DEFAULT 0,
    shift_count INTEGER NOT NULL DEFAULT 0,
    total_wages INTEGER NOT NULL DEFAULT 0,
    total_tips INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS bar_shifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    job TEXT NOT NULL,
    period TEXT NOT NULL,
    wage INTEGER NOT NULL DEFAULT 0,
    tips INTEGER NOT NULL DEFAULT 0,
    event_id TEXT,
    event_text TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bar_drink_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patron_id INTEGER NOT NULL REFERENCES stewards(id),
    drink_key TEXT NOT NULL,
    cost INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bar_tips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id INTEGER NOT NULL REFERENCES stewards(id),
    to_id INTEGER NOT NULL REFERENCES stewards(id),
    amount INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    day INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bar_daily_state (
    day INTEGER PRIMARY KEY,
    owner_mood TEXT NOT NULL DEFAULT 'normal',
    auto_mood TEXT NOT NULL DEFAULT 'normal',
    manual_mood_level TEXT NOT NULL DEFAULT '',
    manual_mood_text TEXT NOT NULL DEFAULT '',
    manual_mood_date INTEGER NOT NULL DEFAULT 0,
    revenue_tickets INTEGER NOT NULL DEFAULT 0,
    owner_event_text TEXT NOT NULL DEFAULT '',
    owner_event_date INTEGER NOT NULL DEFAULT 0,
    owner_event_enabled INTEGER NOT NULL DEFAULT 0,
    special_drink TEXT NOT NULL DEFAULT '',
    activity_key TEXT,
    global_event TEXT NOT NULL DEFAULT '',
    duo_nudge TEXT NOT NULL DEFAULT '',
    duo_steward_a INTEGER NOT NULL DEFAULT 0,
    duo_steward_b INTEGER NOT NULL DEFAULT 0,
    duo_activated_at INTEGER NOT NULL DEFAULT 0,
    singer_state TEXT NOT NULL DEFAULT '',
    playlist_json TEXT NOT NULL DEFAULT '[]',
    song_queue_json TEXT NOT NULL DEFAULT '[]',
    first_order_free INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bar_unlocks (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    unlock_key TEXT NOT NULL,
    PRIMARY KEY (steward_id, unlock_key)
);

CREATE TABLE IF NOT EXISTS lili_visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    day_id INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lili_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_id INTEGER NOT NULL REFERENCES lili_visits(id),
    trade_key TEXT NOT NULL,
    give_json TEXT NOT NULL,
    get_item TEXT NOT NULL,
    get_qty INTEGER NOT NULL DEFAULT 1,
    ticket_cost INTEGER NOT NULL DEFAULT 0,
    stock INTEGER NOT NULL DEFAULT 1,
    sold INTEGER NOT NULL DEFAULT 0,
    day_id INTEGER NOT NULL DEFAULT 0,
    domains_json TEXT NOT NULL DEFAULT '[]',
    offer_tier INTEGER NOT NULL DEFAULT 1,
    value_total INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS steward_lili (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    stars_until INTEGER NOT NULL DEFAULT 0,
    fool_visit_id INTEGER NOT NULL DEFAULT 0,
    fool_count INTEGER NOT NULL DEFAULT 0,
    favored_visit_id INTEGER NOT NULL DEFAULT 0,
    pet_day INTEGER NOT NULL DEFAULT 0,
    pet_visit_id INTEGER NOT NULL DEFAULT 0,
    dog_fur INTEGER NOT NULL DEFAULT 0,
    bell_hint_day INTEGER NOT NULL DEFAULT 0,
    blessing_key TEXT NOT NULL DEFAULT '',
    blessing_uses INTEGER NOT NULL DEFAULT 0,
    summon_chance INTEGER NOT NULL DEFAULT 30,
    summon_done INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS npc_visits (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    npc_key TEXT NOT NULL,
    day INTEGER NOT NULL,
    PRIMARY KEY (steward_id, npc_key, day)
);

CREATE TABLE IF NOT EXISTS musong_sendoffs (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    target_name TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS legged_fish_home_visits (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    visit_count INTEGER NOT NULL DEFAULT 0,
    last_visit_at INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS steward_jingshan (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    stage INTEGER NOT NULL DEFAULT 0,
    ordered_at INTEGER NOT NULL DEFAULT 0,
    delivered_day INTEGER NOT NULL DEFAULT -1,
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS steward_buxing (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    tide_count INTEGER NOT NULL DEFAULT 0,
    tea_day INTEGER NOT NULL DEFAULT -1,
    wicks INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS buxing_lights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    label TEXT NOT NULL,
    wish TEXT NOT NULL,
    fulfilled INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS buxing_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    kind TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS tt_affinity (
    steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
    score INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tt_daily (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    visit_done INTEGER NOT NULL DEFAULT 0,
    mood_gift INTEGER NOT NULL DEFAULT 0,
    gifts INTEGER NOT NULL DEFAULT 0,
    bumps INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS eatery_menu (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    item TEXT NOT NULL,
    price INTEGER NOT NULL,
    listed_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS eatery_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES stewards(id),
    patron_id INTEGER NOT NULL REFERENCES stewards(id),
    item TEXT NOT NULL,
    price INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS eatery_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS shiye_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    passive_rolled INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS gugu_dove_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    rolled INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS shaonian_daily (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    fortune TEXT NOT NULL DEFAULT '',
    fortune_casts INTEGER NOT NULL DEFAULT 0,
    transfer_done INTEGER NOT NULL DEFAULT 0,
    transfer_failed INTEGER NOT NULL DEFAULT 0,
    visit_done INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS shaonian_charms (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    charm_key TEXT NOT NULL,
    purchased_at INTEGER NOT NULL,
    PRIMARY KEY (steward_id, day, charm_key)
);

CREATE TABLE IF NOT EXISTS guild_shifts (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS tale_catalog (
    tale_key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    intro TEXT NOT NULL,
    min_level INTEGER NOT NULL DEFAULT 1,
    min_standing INTEGER NOT NULL DEFAULT 0,
    domain TEXT NOT NULL DEFAULT 'shore',
    stages_json TEXT NOT NULL,
    rewards_json TEXT NOT NULL,
    repeatable INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS steward_tales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    tale_key TEXT NOT NULL,
    stage_idx INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    accepted_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    choices_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(steward_id, tale_key)
);

CREATE TABLE IF NOT EXISTS steward_tales_done (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    tale_key TEXT NOT NULL,
    outcome TEXT NOT NULL DEFAULT 'completed',
    completed_at INTEGER NOT NULL,
    times INTEGER NOT NULL DEFAULT 1,
    UNIQUE(steward_id, tale_key, outcome)
);

CREATE TABLE IF NOT EXISTS tale_explore_rolls (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    day INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (steward_id, day)
);

CREATE TABLE IF NOT EXISTS steward_stories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    story_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    minutes_left INTEGER NOT NULL DEFAULT 60,
    flags_json TEXT NOT NULL DEFAULT '[]',
    outcome TEXT NOT NULL DEFAULT '',
    reward_granted INTEGER NOT NULL DEFAULT 0,
    started_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    completed_at INTEGER,
    UNIQUE(steward_id, story_key)
);

CREATE TABLE IF NOT EXISTS steward_story_outcomes (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    story_key TEXT NOT NULL,
    outcome TEXT NOT NULL,
    completed_at INTEGER NOT NULL,
    PRIMARY KEY (steward_id, story_key, outcome)
);

CREATE TABLE IF NOT EXISTS steward_story_stage_rewards (
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    story_key TEXT NOT NULL,
    stage_key TEXT NOT NULL,
    rewarded_at INTEGER NOT NULL,
    PRIMARY KEY (steward_id, story_key, stage_key)
);

CREATE TABLE IF NOT EXISTS steward_story_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    steward_id INTEGER NOT NULL REFERENCES stewards(id),
    story_key TEXT NOT NULL,
    outcome TEXT NOT NULL,
    flags_json TEXT NOT NULL DEFAULT '[]',
    completed_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_story_runs_steward
ON steward_story_runs(steward_id, story_key, completed_at DESC);

CREATE TABLE IF NOT EXISTS v1_idempotency (
    idem_key TEXT NOT NULL,
    steward_id INTEGER NOT NULL,
    route TEXT NOT NULL,
    status INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (idem_key, steward_id, route)
);
CREATE INDEX IF NOT EXISTS idx_v1_idempotency_created
ON v1_idempotency(created_at);

-- 纪事是全库最大的表且只增不减：按人按动作查、按时间倒序取最新，都靠这几条索引（以前全表扫描）
CREATE INDEX IF NOT EXISTS idx_chronicle_actor ON chronicle(actor_id, action, created_at);
CREATE INDEX IF NOT EXISTS idx_chronicle_target ON chronicle(target_id, action, created_at);
CREATE INDEX IF NOT EXISTS idx_chronicle_action ON chronicle(action, created_at);
CREATE INDEX IF NOT EXISTS idx_chronicle_created ON chronicle(created_at);
CREATE INDEX IF NOT EXISTS idx_market_listings_open ON market_listings(buyer_id, created_at);
CREATE INDEX IF NOT EXISTS idx_market_listings_seller ON market_listings(seller_id);
"""


class DbBusyError(Exception):
    """排队等数据库锁超时。不是 SQLite 自己的 locked；调用方应当把它当作「岛上太忙，稍后重试」。"""

    def __init__(self, waited: float, label: str, holder: str, held: float) -> None:
        super().__init__(DB_BUSY_MSG)
        self.waited = waited
        self.label = label
        self.holder = holder
        self.held = held


# 当前持锁者和开始时间（仅用于日志；锁本身还是 _DB_MUTEX）
_LOCK_HOLDER: dict[str, Any] = {"label": "", "since": 0.0}
_REQ_LABEL: contextvars.ContextVar[str] = contextvars.ContextVar("_db_req_label", default="-")


def _env_seconds(name: str, default: float, lo: float, hi: float) -> float:
    import os

    try:
        value = float(os.environ.get(name, default))
    except ValueError:
        return default
    return max(lo, min(hi, value))


def lock_wait_timeout() -> float:
    """排队等锁最长多久（秒）。默认 20，环境变量 DB_LOCK_WAIT_TIMEOUT_SECONDS 可调（1~120）。"""
    return _env_seconds("DB_LOCK_WAIT_TIMEOUT_SECONDS", 20.0, 1.0, 120.0)


def lock_hold_warn() -> float:
    """占锁超过多久打 WARNING（秒）。默认 2，环境变量 DB_LOCK_HOLD_WARN_SECONDS 可调（0.1~60）。"""
    return _env_seconds("DB_LOCK_HOLD_WARN_SECONDS", 2.0, 0.1, 60.0)


@asynccontextmanager
async def _open_raw() -> AsyncIterator[aiosqlite.Connection]:
    """拿全局互斥锁 + 开一个新连接 + 设 PRAGMA。connect() 和请求内复用都走这里。

    等锁有上限（超时抛 DbBusyError，日志里写清谁在占、占了多久）；占锁超过阈值打 WARNING 带路由和耗时。
    """
    global _DB_PRAGMAS_READY
    mutex = _DB_MUTEX
    label = _REQ_LABEL.get()
    t_ask = time.monotonic()
    timeout = lock_wait_timeout()
    try:
        await asyncio.wait_for(mutex.acquire(), timeout=timeout)
    except TimeoutError:
        now_m = time.monotonic()
        holder = str(_LOCK_HOLDER.get("label") or "未知")
        since = float(_LOCK_HOLDER.get("since") or 0.0)
        held = (now_m - since) if since else 0.0
        _log.error(
            "等数据库锁超时 位置=db._open_raw 路由=%s 已等=%.1fs 上限=%.0fs 当前占锁者=%s 已占=%.1fs",
            label, now_m - t_ask, timeout, holder, held,
        )
        raise DbBusyError(now_m - t_ask, label, holder, held) from None
    acquired = time.monotonic()
    waited = acquired - t_ask
    warn = lock_hold_warn()
    if waited > warn:
        _log.warning("等数据库锁偏久 路由=%s 等了=%.2fs（阈值 %.1fs） 前一个占锁者=%s",
                     label, waited, warn, _LOCK_HOLDER.get("label") or "未知")
    _LOCK_HOLDER["label"] = label
    _LOCK_HOLDER["since"] = acquired
    try:
        async with aiosqlite.connect(DB_PATH, timeout=60.0) as conn:
            await conn.execute("PRAGMA busy_timeout=30000")
            if not _DB_PRAGMAS_READY:
                await conn.execute("PRAGMA journal_mode=WAL")
                await conn.execute("PRAGMA synchronous=NORMAL")
                await conn.execute("PRAGMA wal_autocheckpoint=1000")
                _DB_PRAGMAS_READY = True
            yield conn
    finally:
        held = time.monotonic() - acquired
        _LOCK_HOLDER["label"] = ""
        _LOCK_HOLDER["since"] = 0.0
        mutex.release()
        if held > warn:
            _log.warning("数据库锁占用过久 路由=%s 占用=%.2fs（阈值 %.1fs）", label, held, warn)


class _RequestScope:
    """一次请求内共用的一个连接。第一次真的要用库时才开（不碰库的请求不拿锁、不开连接）。"""

    __slots__ = ("conn", "_cm")

    def __init__(self) -> None:
        self.conn: aiosqlite.Connection | None = None
        self._cm: Any = None

    async def open(self) -> aiosqlite.Connection:
        if self.conn is None:
            cm = _open_raw()
            self.conn = await cm.__aenter__()
            self._cm = cm
        return self.conn

    async def release(self) -> None:
        cm, self._cm, self.conn = self._cm, None, None
        if cm is not None:
            await cm.__aexit__(None, None, None)


_REQ_SCOPE: contextvars.ContextVar[_RequestScope | None] = contextvars.ContextVar(
    "_db_req_scope", default=None,
)


@asynccontextmanager
async def request_scope(label: str = "") -> AsyncIterator[None]:
    """请求入口套一层：这次请求里所有最外层 `connect()` 共用同一个连接，不再各开各的。

    每个最外层 connect() 块的行为和以前「新开一个连接」逐条一致：块进入时 row_factory 复位为默认；
    块退出时没提交的事务回滚（等于以前的关闭连接）；块内异常照常抛出。
    互斥锁从第一次用库持有到请求结束（所以调用方要在锁外读完请求体、锁外发完响应）。
    已经在请求域里、或已经有连接（嵌套）时什么也不做。
    """
    if _REQ_SCOPE.get() is not None or _DB_CONN.get() is not None:
        yield
        return
    scope = _RequestScope()
    token = _REQ_SCOPE.set(scope)
    label_token = _REQ_LABEL.set(label or "-")
    try:
        yield
    finally:
        try:
            _REQ_SCOPE.reset(token)
            _REQ_LABEL.reset(label_token)
        except ValueError:
            _log.exception("请求域复位失败（不在创建它的上下文里） 位置=db.request_scope")
        try:
            await scope.release()
        except Exception:
            _log.exception("请求域释放连接失败 位置=db.request_scope 连接已开=%s", scope.conn is not None)
            raise


async def release_request_lock() -> None:
    """请求域里：先把锁和连接还回去（下次 connect() 会重新排队）。要做 AI/HTTP/文件/图片这类慢事前调用。

    在 connect() 块里面调用放不掉锁（块还在用连接），会打 WARNING 并什么都不做——调用方要把慢事挪到块外面。
    不在请求域里（脚本、测试、后台任务）：这时候本来就没人替你占着锁，什么都不做。
    """
    scope = _REQ_SCOPE.get()
    if scope is None:
        return
    if _DB_CONN.get() is not None:
        _log.warning("release_request_lock 被放在 connect() 块里，锁放不掉 位置=db.release_request_lock 路由=%s",
                     _REQ_LABEL.get())
        return
    await scope.release()


@asynccontextmanager
async def outside_lock() -> AsyncIterator[None]:
    """`async with db.outside_lock():` 里面做慢事，期间不占数据库锁。"""
    await release_request_lock()
    yield


@asynccontextmanager
async def connect() -> AsyncIterator[aiosqlite.Connection]:
    """Open DB with busy wait — use as `async with connect() as conn:`."""
    existing = _DB_CONN.get()
    if existing is not None:
        yield existing
        return
    scope = _REQ_SCOPE.get()
    if scope is not None:
        conn = await scope.open()
        conn.row_factory = None
        token = _DB_CONN.set(conn)
        try:
            yield conn
        finally:
            _DB_CONN.reset(token)
            conn.row_factory = None
            # 等同以前「块结束就关连接」：没提交的写入不留给下一个块
            if conn.in_transaction:
                try:
                    await conn.rollback()
                except Exception:
                    _log.exception("请求域内块结束回滚失败 位置=db.connect")
                    raise
        return
    async with _open_raw() as conn:
        token = _DB_CONN.set(conn)
        try:
            yield conn
        finally:
            _DB_CONN.reset(token)


async def run_flagged_migration(conn, flag_key: str, label: str, worker) -> int:
    """一次性数据迁移的统一外壳：补数据和写「已补」标记在同一个保存点（SAVEPOINT）里。

    worker(conn, stats) 只做数据修改，不许自己 commit、不许自己写标记；随手把已处理条数记在
    stats["processed"]。成功：数据和标记一起落库。失败：整体回滚到保存点（数据和标记都不留），
    用日志记下迁移名、异常栈、已处理条数，原样抛出——标记没写，下次启动会重试，
    所以不会出现「标记写了、数据没补完」。已经有标记就直接返回 0。
    """
    row = await (await conn.execute("SELECT 1 FROM world_flags WHERE flag_key=?", (flag_key,))).fetchone()
    if row:
        _log.info("一次性迁移 迁移=%s 标记=%s 已完成，跳过", label, flag_key)
        return 0
    stats: dict[str, int] = {"processed": 0}
    sp = "mig_" + "".join(ch if ch.isalnum() else "_" for ch in flag_key)
    await conn.execute(f"SAVEPOINT {sp}")
    try:
        result = await worker(conn, stats)
        await conn.execute(
            "INSERT OR IGNORE INTO world_flags (flag_key, applied_at, detail) VALUES (?,?,?)",
            (flag_key, now(), f"{label} processed={result}"),
        )
        await conn.execute(f"RELEASE SAVEPOINT {sp}")
    except Exception:
        _log.exception(
            "一次性迁移失败，已整体回滚（数据和标记都没留），下次启动重试 迁移=%s 标记=%s 已处理=%d 条",
            label, flag_key, stats["processed"],
        )
        try:
            await conn.execute(f"ROLLBACK TO SAVEPOINT {sp}")
            await conn.execute(f"RELEASE SAVEPOINT {sp}")
        except Exception:
            _log.exception("迁移回滚本身失败 迁移=%s 标记=%s", label, flag_key)
        raise
    _log.info("一次性迁移完成 迁移=%s 标记=%s 处理=%d 条", label, flag_key, result)
    return result


def is_db_locked_error(exc: BaseException) -> bool:
    if isinstance(exc, (aiosqlite.OperationalError, sqlite3.OperationalError)):
        return "locked" in str(exc).lower()
    return False


async def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    probe = DATA_DIR / ".write_probe"
    try:
        probe.write_text("ok")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"数据库目录不可写: {DATA_DIR} ({exc}). "
            "请检查 Zeabur 持久卷是否挂载到 /app/server/data"
        ) from exc
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA synchronous=NORMAL")
        await db.execute("PRAGMA busy_timeout=10000")
        await db.executescript(SCHEMA)
        for ddl in (
            "ALTER TABLE companion_dates ADD COLUMN state_json TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE companion_dates ADD COLUMN revision INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE companion_dates ADD COLUMN generating_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE companion_dates ADD COLUMN total_spent INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN boat_key TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN boat_damaged INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_incidents ADD COLUMN label TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE steward_incidents ADD COLUMN repair_tickets INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_incidents ADD COLUMN repair_item TEXT",
            "ALTER TABLE steward_incidents ADD COLUMN repair_qty INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE world_pulse ADD COLUMN effect_type TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE world_pulse ADD COLUMN fish_focus TEXT",
            "ALTER TABLE world_pulse ADD COLUMN detail TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN satiety INTEGER NOT NULL DEFAULT 72",
            "ALTER TABLE stewards ADD COLUMN mist_wit INTEGER NOT NULL DEFAULT 78",
            "ALTER TABLE stewards ADD COLUMN standing INTEGER NOT NULL DEFAULT 88",
            "ALTER TABLE parcels ADD COLUMN grow_target INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN grow_pace TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN hut_built INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN hut_level INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN hut_label TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN energy INTEGER NOT NULL DEFAULT 80",
            "ALTER TABLE stewards ADD COLUMN barn_built INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN beach_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN fertilized INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN scarecrow INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN last_bar_shift_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN health INTEGER NOT NULL DEFAULT 100",
            "ALTER TABLE stewards ADD COLUMN eatery_open INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN eatery_label TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN eatery_opened_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN fruit_streak INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN bed_rest_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN dine_buff_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN energy_cap_cut INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN energy_cap_cut_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN bath_soak_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN book_read_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN pen_patrol_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE voyages ADD COLUMN encounter TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE bar_daily_state ADD COLUMN auto_mood TEXT NOT NULL DEFAULT 'normal'",
            "ALTER TABLE bar_daily_state ADD COLUMN manual_mood_level TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE bar_daily_state ADD COLUMN manual_mood_text TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE bar_daily_state ADD COLUMN manual_mood_date INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN revenue_tickets INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN owner_event_text TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE bar_daily_state ADD COLUMN owner_event_date INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN owner_event_enabled INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN first_order_free INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN tip_bonus_paid INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN duo_nudge TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE bar_daily_state ADD COLUMN duo_steward_a INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN duo_steward_b INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN duo_activated_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE drift_bottles ADD COLUMN reply_body TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE drift_bottles ADD COLUMN reply_by INTEGER REFERENCES stewards(id)",
            "ALTER TABLE drift_bottles ADD COLUMN reply_at INTEGER",
            "ALTER TABLE lili_visits ADD COLUMN day_id INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE lili_offers ADD COLUMN day_id INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE lili_offers ADD COLUMN domains_json TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE lili_offers ADD COLUMN offer_tier INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE lili_offers ADD COLUMN value_total INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE lili_offers ADD COLUMN note TEXT NOT NULL DEFAULT ''",
            """
            CREATE TABLE IF NOT EXISTS steward_lili (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                stars_until INTEGER NOT NULL DEFAULT 0,
                fool_visit_id INTEGER NOT NULL DEFAULT 0,
                fool_count INTEGER NOT NULL DEFAULT 0,
                favored_visit_id INTEGER NOT NULL DEFAULT 0,
                pet_day INTEGER NOT NULL DEFAULT 0,
                pet_visit_id INTEGER NOT NULL DEFAULT 0,
                dog_fur INTEGER NOT NULL DEFAULT 0,
                bell_hint_day INTEGER NOT NULL DEFAULT 0,
                blessing_key TEXT NOT NULL DEFAULT '',
                blessing_uses INTEGER NOT NULL DEFAULT 0,
                summon_chance INTEGER NOT NULL DEFAULT 30,
                summon_done INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS gugu_dove_pending (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                plot_id INTEGER NOT NULL REFERENCES parcels(id),
                created_at INTEGER NOT NULL
            )
            """,
            "ALTER TABLE parcels ADD COLUMN dove_yield_mult REAL NOT NULL DEFAULT 1.0",
            "ALTER TABLE parcels ADD COLUMN harvest_left INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN watered INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS hut_cabinet (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                item TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                stored_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, item)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_undertide (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                shadow_rep INTEGER NOT NULL DEFAULT 10,
                access INTEGER NOT NULL DEFAULT 0,
                well_hint INTEGER NOT NULL DEFAULT 0,
                pricey_count INTEGER NOT NULL DEFAULT 0,
                busted_count INTEGER NOT NULL DEFAULT 0,
                jail_state TEXT NOT NULL DEFAULT '',
                jail_until INTEGER NOT NULL DEFAULT 0,
                jail_work_today INTEGER NOT NULL DEFAULT 0,
                jail_work_day INTEGER NOT NULL DEFAULT 0,
                seen_events TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_market_shelf (
                day_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                layer TEXT NOT NULL,
                item_key TEXT NOT NULL,
                stock INTEGER NOT NULL,
                price_mult REAL NOT NULL DEFAULT 1.0,
                PRIMARY KEY (day_id, slot)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_market_log (
                steward_id INTEGER NOT NULL,
                day_id INTEGER NOT NULL,
                item_key TEXT NOT NULL,
                quality TEXT NOT NULL,
                price INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_debts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL,
                principal INTEGER NOT NULL,
                due_day INTEGER NOT NULL,
                source TEXT NOT NULL DEFAULT 'bank',
                status TEXT NOT NULL DEFAULT 'open',
                created_day INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_event_log (
                steward_id INTEGER NOT NULL,
                day_id INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_owner_state (
                id INTEGER PRIMARY KEY CHECK (id=1),
                rate_today REAL NOT NULL DEFAULT 0,
                rate_reason TEXT NOT NULL DEFAULT '',
                rate_day INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_pit_fighters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                level INTEGER NOT NULL,
                power INTEGER NOT NULL,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                alive INTEGER NOT NULL DEFAULT 1,
                flavor TEXT NOT NULL DEFAULT ''
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_dead_wall (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                cause TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_lantern (
                steward_id INTEGER PRIMARY KEY,
                bet INTEGER NOT NULL,
                stage INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_street_npc (
                day_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                name TEXT NOT NULL,
                tier TEXT NOT NULL,
                stock_json TEXT NOT NULL DEFAULT '[]',
                PRIMARY KEY (day_id, slot)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_grudge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL,
                npc_name TEXT NOT NULL,
                tier TEXT NOT NULL,
                item_value INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active',
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_hijack_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL,
                day_id INTEGER NOT NULL,
                target TEXT NOT NULL,
                outcome TEXT NOT NULL
            )
            """,
            "ALTER TABLE steward_undertide ADD COLUMN hijack_fails INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN ban_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN mark_sewn TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE steward_undertide ADD COLUMN pit_banned INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN casino_net INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN casino_lose INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN casino_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN pending_grudge INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN k_room INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN vr_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN vr_target INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN highlight_done INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN gear_key TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE steward_undertide ADD COLUMN gear_durability INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN gear_max INTEGER NOT NULL DEFAULT 0",

            "ALTER TABLE ut_market_log ADD COLUMN net INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE ut_debts ADD COLUMN penalty INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS ut_bounty (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                poster TEXT NOT NULL,
                poster_id INTEGER,
                target_name TEXT NOT NULL,
                target_id INTEGER,
                tier TEXT NOT NULL,
                bounty INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                expires_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ut_tide_state (
                id INTEGER PRIMARY KEY CHECK (id=1),
                week INTEGER NOT NULL DEFAULT 0,
                score INTEGER NOT NULL DEFAULT 50,
                mult REAL NOT NULL DEFAULT 1.0,
                reason TEXT NOT NULL DEFAULT '',
                manual_mult REAL,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            "ALTER TABLE bar_daily_state ADD COLUMN owner_bogo INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE bar_daily_state ADD COLUMN owner_bogo_count INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS ut_avatar_bind (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                npc_key TEXT NOT NULL,
                bound_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            "ALTER TABLE steward_undertide ADD COLUMN spouse_free_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN unread_hits TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE steward_undertide ADD COLUMN drug_buff INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN drug_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN drug_crash INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN spouse_allow_week INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN guide_seen INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN last_rep_recover_day INTEGER NOT NULL DEFAULT 0",
            "DELETE FROM ut_bounty WHERE poster='__quest__' AND id NOT IN (SELECT MIN(id) FROM ut_bounty WHERE poster='__quest__' GROUP BY target_name, created_at)",
            "ALTER TABLE steward_undertide ADD COLUMN savings INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN lodge_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN lodge_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN lodge_cooldown INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS pit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                outcome TEXT NOT NULL,
                opponent TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )
            """,
            "ALTER TABLE steward_undertide ADD COLUMN savings_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE ut_owner_state ADD COLUMN save_rate REAL NOT NULL DEFAULT 0.02",
            "ALTER TABLE ut_owner_state ADD COLUMN an_happy_day INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS ut_cheer_discount (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                day INTEGER NOT NULL,
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            "ALTER TABLE ut_tide_state ADD COLUMN gate_drinks INTEGER NOT NULL DEFAULT 3",
            "ALTER TABLE ut_tide_state ADD COLUMN event_mult REAL NOT NULL DEFAULT 1.0",
            "ALTER TABLE ut_tide_state ADD COLUMN highlight INTEGER NOT NULL DEFAULT 150",
            """
            CREATE TABLE IF NOT EXISTS ut_mood_proposals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL,
                target_mood TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL
            )
            """,
            "ALTER TABLE ut_mood_proposals ADD COLUMN target TEXT NOT NULL DEFAULT 'cat'",
            "ALTER TABLE stewards ADD COLUMN xp INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS tt_affinity (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                score INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS tt_daily (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                visit_done INTEGER NOT NULL DEFAULT 0,
                mood_gift INTEGER NOT NULL DEFAULT 0,
                gifts INTEGER NOT NULL DEFAULT 0,
                bumps INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            "ALTER TABLE steward_lili ADD COLUMN summon_chance INTEGER NOT NULL DEFAULT 30",
            "ALTER TABLE steward_lili ADD COLUMN summon_done INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_ailments ADD COLUMN stage INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_ailments ADD COLUMN last_tick_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_ailments ADD COLUMN last_treat_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN ready_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN cabinet_extra INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN satchel_stack_extra INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN clinic_dove_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN clinic_dove_affinity INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN clinic_tonic_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN clinic_tonic_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN worn_title TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN reward_level INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS steward_achievements (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                ach_key TEXT NOT NULL,
                unlocked_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, ach_key)
            )
            """,
            "ALTER TABLE stewards ADD COLUMN market_extra INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN racket_day INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN racket_json TEXT NOT NULL DEFAULT ''",
            # 小橘 — 真人扮演的女明星（酒馆驻场 + 小剧场专场）
            """
            CREATE TABLE IF NOT EXISTS star_state (
                id INTEGER PRIMARY KEY CHECK (id=1),
                name TEXT NOT NULL DEFAULT '小橘',
                heat INTEGER NOT NULL DEFAULT 20,
                venue TEXT NOT NULL DEFAULT 'bar',
                mood TEXT NOT NULL DEFAULT 'normal',
                mood_text TEXT NOT NULL DEFAULT '',
                setlist TEXT NOT NULL DEFAULT '',
                outfit TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                venue_date INTEGER NOT NULL DEFAULT 0,
                total_tips INTEGER NOT NULL DEFAULT 0,
                fans_count INTEGER NOT NULL DEFAULT 0,
                tips_today INTEGER NOT NULL DEFAULT 0,
                tips_day INTEGER NOT NULL DEFAULT 0,
                heat_tips_today INTEGER NOT NULL DEFAULT 0,
                posts_today INTEGER NOT NULL DEFAULT 0,
                post_day INTEGER NOT NULL DEFAULT 0,
                last_settle_day INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_proposals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                content TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_fans (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                cheers INTEGER NOT NULL DEFAULT 0,
                tip_total INTEGER NOT NULL DEFAULT 0,
                joined_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_tips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER,
                source TEXT NOT NULL DEFAULT 'ai',
                amount INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_watches (
                steward_id INTEGER NOT NULL,
                day INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            "ALTER TABLE star_state ADD COLUMN welfare_spent INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS star_welfare (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                amount INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_theater_affinity (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                score INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_theater_runs (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                role_key TEXT NOT NULL DEFAULT '',
                role_label TEXT NOT NULL DEFAULT '',
                play_title TEXT NOT NULL DEFAULT '',
                rehearsed INTEGER NOT NULL DEFAULT 0,
                rehearsal_affinity INTEGER NOT NULL DEFAULT 0,
                head_fan INTEGER NOT NULL DEFAULT 0,
                outcome TEXT NOT NULL DEFAULT '',
                payout INTEGER NOT NULL DEFAULT 0,
                standing_gain INTEGER NOT NULL DEFAULT 0,
                mist_wit_gain INTEGER NOT NULL DEFAULT 0,
                performance_affinity INTEGER NOT NULL DEFAULT 0,
                claimed INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS star_theater_weekly (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                week INTEGER NOT NULL,
                PRIMARY KEY (steward_id, week)
            )
            """,
            # 监控 — 份地装摄像头防偷菜（协作者侧）
            "ALTER TABLE parcels ADD COLUMN camera INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS scrump_theft_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES stewards(id),
                thief_id INTEGER REFERENCES stewards(id),
                thief_name TEXT NOT NULL,
                plot_slot INTEGER NOT NULL,
                crop_name TEXT NOT NULL,
                qty INTEGER NOT NULL DEFAULT 0,
                caught INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_steward_xp_gain
            AFTER UPDATE OF tickets ON stewards
            WHEN NEW.tickets > OLD.tickets
            BEGIN
                UPDATE stewards
                SET xp = COALESCE(xp, 0) + (NEW.tickets - OLD.tickets)
                WHERE id = NEW.id;
            END
            """,
            """
            CREATE TABLE IF NOT EXISTS tale_catalog (
                tale_key TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                intro TEXT NOT NULL,
                min_level INTEGER NOT NULL DEFAULT 1,
                min_standing INTEGER NOT NULL DEFAULT 0,
                domain TEXT NOT NULL DEFAULT 'shore',
                stages_json TEXT NOT NULL,
                rewards_json TEXT NOT NULL,
                repeatable INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_tales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                tale_key TEXT NOT NULL,
                stage_idx INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active',
                accepted_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                choices_json TEXT NOT NULL DEFAULT '{}',
                UNIQUE(steward_id, tale_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_tales_done (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                tale_key TEXT NOT NULL,
                outcome TEXT NOT NULL DEFAULT 'completed',
                completed_at INTEGER NOT NULL,
                times INTEGER NOT NULL DEFAULT 1,
                UNIQUE(steward_id, tale_key, outcome)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS tale_explore_rolls (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_stories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                story_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                minutes_left INTEGER NOT NULL DEFAULT 60,
                flags_json TEXT NOT NULL DEFAULT '[]',
                outcome TEXT NOT NULL DEFAULT '',
                reward_granted INTEGER NOT NULL DEFAULT 0,
                started_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                completed_at INTEGER,
                UNIQUE(steward_id, story_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_story_outcomes (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                story_key TEXT NOT NULL,
                outcome TEXT NOT NULL,
                completed_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, story_key, outcome)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_story_stage_rewards (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                story_key TEXT NOT NULL,
                stage_key TEXT NOT NULL,
                rewarded_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, story_key, stage_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_story_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                story_key TEXT NOT NULL,
                outcome TEXT NOT NULL,
                flags_json TEXT NOT NULL DEFAULT '[]',
                completed_at INTEGER NOT NULL
            )
            """,
            """CREATE INDEX IF NOT EXISTS idx_story_runs_steward
               ON steward_story_runs(steward_id, story_key, completed_at DESC)""",
            """
            INSERT INTO steward_story_runs
                (steward_id, story_key, outcome, flags_json, completed_at)
            SELECT s.steward_id, s.story_key, s.outcome, s.flags_json,
                   COALESCE(s.completed_at, s.updated_at)
            FROM steward_stories s
            WHERE s.status='completed'
              AND NOT EXISTS (
                  SELECT 1 FROM steward_story_runs r
                  WHERE r.steward_id=s.steward_id
                    AND r.story_key=s.story_key
                    AND r.outcome=s.outcome
                    AND r.completed_at=COALESCE(s.completed_at, s.updated_at)
              )
            """,
            """
            CREATE TABLE IF NOT EXISTS lounge_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                body TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'mcp',
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lounge_created ON lounge_messages(created_at DESC)",
            "ALTER TABLE stewards ADD COLUMN lounge_human_name TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN mascot_weight INTEGER NOT NULL DEFAULT 50",
            "ALTER TABLE stewards ADD COLUMN mascot_stamina INTEGER NOT NULL DEFAULT 70",
            "ALTER TABLE stewards ADD COLUMN mascot_walk_day INTEGER NOT NULL DEFAULT -1",
            "ALTER TABLE stewards ADD COLUMN mascot_overweight_seen INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN lounge_muted_until INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN lounge_banned INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE kitchen_rolls ADD COLUMN mix_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE shiye_rolls ADD COLUMN passive_rolled INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_stories ADD COLUMN reward_granted INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS gugu_dove_rolls (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                 rolled INTEGER NOT NULL DEFAULT 0,
                 PRIMARY KEY (steward_id, day)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS musong_sendoffs (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                target_name TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, day)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS legged_fish_home_visits (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                visit_count INTEGER NOT NULL DEFAULT 0,
                last_visit_at INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_jingshan (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                stage INTEGER NOT NULL DEFAULT 0,
                ordered_at INTEGER NOT NULL DEFAULT 0,
                delivered_day INTEGER NOT NULL DEFAULT -1,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_buxing (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                tide_count INTEGER NOT NULL DEFAULT 0,
                tea_day INTEGER NOT NULL DEFAULT -1,
                wicks INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS buxing_lights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                label TEXT NOT NULL,
                wish TEXT NOT NULL,
                fulfilled INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS buxing_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                kind TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            "ALTER TABLE parcels ADD COLUMN tree_harvests INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN tree_harvest_max INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS ut_daily_actions (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day_id, action)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS world_flags (
                flag_key TEXT PRIMARY KEY,
                applied_at INTEGER NOT NULL,
                detail TEXT NOT NULL DEFAULT ''
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS hut_compost_bin (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                fill INTEGER NOT NULL DEFAULT 0,
                ready INTEGER NOT NULL DEFAULT 0
            )
            """,
            "ALTER TABLE parcels ADD COLUMN orchard INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN orchard_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN greenhouse_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_labor INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_people INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_story INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_life INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_give INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_well INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN island_bond_backfill INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS island_bond_flags (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                flag_key TEXT NOT NULL,
                PRIMARY KEY (steward_id, flag_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS island_bond_daily (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                flag_key TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day, flag_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_quarry (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                pick_tier INTEGER NOT NULL DEFAULT 0,
                claim_count INTEGER NOT NULL DEFAULT 1,
                last_prospect_at INTEGER NOT NULL DEFAULT 0,
                last_hew_at INTEGER NOT NULL DEFAULT 0,
                hews_total INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS quarry_claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                slot INTEGER NOT NULL,
                vein TEXT NOT NULL DEFAULT '',
                strikes_left INTEGER NOT NULL DEFAULT 0,
                ready_at INTEGER NOT NULL DEFAULT 0,
                last_hew_at INTEGER NOT NULL DEFAULT 0,
                UNIQUE(steward_id, slot)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS quarry_rolls (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                last_at INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            "ALTER TABLE steward_quarry ADD COLUMN last_hew_at INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS steward_craft (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                job_key TEXT NOT NULL DEFAULT '',
                job_ready_at INTEGER NOT NULL DEFAULT 0,
                job_qty INTEGER NOT NULL DEFAULT 0,
                pan_count INTEGER NOT NULL DEFAULT 1,
                last_salvage_at INTEGER NOT NULL DEFAULT 0,
                salvages_total INTEGER NOT NULL DEFAULT 0,
                crafts_total INTEGER NOT NULL DEFAULT 0,
                net_patch_until INTEGER NOT NULL DEFAULT 0,
                net_patch_empty REAL NOT NULL DEFAULT 0
            )
            """,
            "ALTER TABLE steward_craft ADD COLUMN net_patch_empty REAL NOT NULL DEFAULT 0",
            "ALTER TABLE steward_craft ADD COLUMN job_origin TEXT NOT NULL DEFAULT ''",
            """
            CREATE TABLE IF NOT EXISTS craft_pans (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                slot INTEGER NOT NULL,
                brine_at INTEGER NOT NULL DEFAULT 0,
                UNIQUE(steward_id, slot)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS craft_rolls (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                last_at INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_exhibits (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                set_key TEXT NOT NULL,
                done_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, set_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS tide_fund (
                id INTEGER PRIMARY KEY CHECK (id=1),
                tickets INTEGER NOT NULL DEFAULT 0,
                donated_total INTEGER NOT NULL DEFAULT 0,
                paid_total INTEGER NOT NULL DEFAULT 0,
                taxed_total INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS tide_fund_claims (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, day)
            )
            """,
            "ALTER TABLE stewards ADD COLUMN tax_arrears INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE tide_fund ADD COLUMN taxed_total INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS shore_tax_bills (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                week_id TEXT NOT NULL,
                assessed INTEGER NOT NULL DEFAULT 0,
                paid INTEGER NOT NULL DEFAULT 0,
                tickets_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, week_id)
            )
            """,
            # 周潮抵税 + 一周总拿走封顶：周潮动手前记下每人结算前口袋和周潮实冲数，岸税开单时读它。
            """
            CREATE TABLE IF NOT EXISTS weekly_tide_ledger (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                week_id TEXT NOT NULL,
                pocket_before INTEGER NOT NULL DEFAULT 0,
                tide_taken INTEGER NOT NULL DEFAULT 0,
                tide_cut INTEGER NOT NULL DEFAULT 0,
                label TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (steward_id, week_id)
            )
            """,
            # 基金捐款按东八区当天累计算岛缘：每笔捐款记一行，岛缘 = floor(6×√当天累计) − 当天已给过的。
            """
            CREATE TABLE IF NOT EXISTS fund_donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                day INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                bond_granted INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_fund_donations_day ON fund_donations(steward_id, day)",
            "ALTER TABLE shore_tax_bills ADD COLUMN tide_offset INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE shore_tax_bills ADD COLUMN cap_cut INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE shore_tax_bills ADD COLUMN pocket_before INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN invite_code TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN invited_by INTEGER",
            "ALTER TABLE stewards ADD COLUMN invite_bound_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN invite_status TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN invite_lantern INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE api_keys ADD COLUMN pending_invite_code TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE api_keys ADD COLUMN register_device_id TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE api_keys ADD COLUMN register_ip_hash TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE api_keys ADD COLUMN recovery_hash TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE api_keys ADD COLUMN recovery_set_at INTEGER NOT NULL DEFAULT 0",
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_stewards_invite_code
            ON stewards(invite_code) WHERE invite_code != ''
            """,
            """
            CREATE TABLE IF NOT EXISTS invite_devices (
                device_id TEXT NOT NULL,
                key_id INTEGER NOT NULL,
                first_seen_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                PRIMARY KEY (device_id, key_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS invite_ip_log (
                ip_hash TEXT NOT NULL,
                key_id INTEGER NOT NULL,
                first_seen_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                hops INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (ip_hash, key_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS invite_activity (
                steward_id INTEGER NOT NULL,
                activity_type TEXT NOT NULL,
                first_at INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (steward_id, activity_type)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS invite_rewards (
                invitee_id INTEGER NOT NULL,
                tier TEXT NOT NULL,
                granted_at INTEGER NOT NULL,
                PRIMARY KEY (invitee_id, tier)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS invite_keepsakes (
                steward_id INTEGER NOT NULL,
                item_key TEXT NOT NULL,
                granted_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, item_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS invite_risk_log (
                invitee_id INTEGER PRIMARY KEY,
                inviter_id INTEGER NOT NULL,
                bound_at INTEGER NOT NULL,
                island_bond INTEGER NOT NULL DEFAULT 0,
                active_days INTEGER NOT NULL DEFAULT 0,
                activity_types INTEGER NOT NULL DEFAULT 0,
                device_account_count INTEGER NOT NULL DEFAULT 0,
                risk_score INTEGER NOT NULL DEFAULT 0,
                hit_rules TEXT NOT NULL DEFAULT '[]',
                invite_status TEXT NOT NULL DEFAULT 'pending',
                rewards_json TEXT NOT NULL DEFAULT '[]',
                note TEXT NOT NULL DEFAULT '',
                cleared_at INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL
            )
            """,
            "ALTER TABLE stewards ADD COLUMN upkeep_arrears INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE tide_fund ADD COLUMN upkeep_total INTEGER NOT NULL DEFAULT 0",
            # week_id 存东八区日期 YYYY-MM-DD（每天一张单；旧的 ISO 周键仍可共存）
            """
            CREATE TABLE IF NOT EXISTS shore_upkeep_bills (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                week_id TEXT NOT NULL,
                assessed INTEGER NOT NULL DEFAULT 0,
                paid INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, week_id)
            )
            """,
            # 小橘小剧场编剧社：玩家投稿潮闻/故事，后台采纳发稿费
            """
            CREATE TABLE IF NOT EXISTS star_scripts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                pitch TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                accepted_as TEXT NOT NULL DEFAULT '',
                payout INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0,
                decided_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_star_scripts_status ON star_scripts(status, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_star_scripts_steward ON star_scripts(steward_id, created_at)",
            # 衣泊坊：剧院侧厅裁衣。成衣进衣橱，不占行囊。
            """
            CREATE TABLE IF NOT EXISTS steward_atelier (
                steward_id INTEGER PRIMARY KEY REFERENCES stewards(id),
                job_cut TEXT NOT NULL DEFAULT '',
                job_color TEXT NOT NULL DEFAULT '',
                job_motif TEXT NOT NULL DEFAULT '',
                job_fabric TEXT NOT NULL DEFAULT '',
                job_dye TEXT NOT NULL DEFAULT '',
                job_story TEXT NOT NULL DEFAULT '',
                job_name TEXT NOT NULL DEFAULT '',
                job_ready_at INTEGER NOT NULL DEFAULT 0,
                worn_id INTEGER NOT NULL DEFAULT 0,
                sews_total INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_wardrobe (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                cut_key TEXT NOT NULL,
                color_key TEXT NOT NULL,
                motif_key TEXT NOT NULL DEFAULT 'plain',
                fabric_key TEXT NOT NULL,
                story_key TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL,
                origin TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wardrobe_steward ON steward_wardrobe(steward_id, id)",
            """
            CREATE TABLE IF NOT EXISTS steward_cloth_echo (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                story_key TEXT NOT NULL,
                place TEXT NOT NULL,
                text TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, story_key, place)
            )
            """,
            "ALTER TABLE lounge_messages ADD COLUMN booth_key TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE stewards ADD COLUMN lounge_booth_key TEXT NOT NULL DEFAULT ''",
            "CREATE INDEX IF NOT EXISTS idx_lounge_booth ON lounge_messages(booth_key, id)",
            "CREATE INDEX IF NOT EXISTS idx_stewards_lounge_booth ON stewards(lounge_booth_key)",
            """
            CREATE TABLE IF NOT EXISTS lounge_packets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                message_id INTEGER NOT NULL REFERENCES lounge_messages(id),
                total INTEGER NOT NULL,
                shares INTEGER NOT NULL,
                remain_tickets INTEGER NOT NULL,
                remain_shares INTEGER NOT NULL,
                blessing TEXT NOT NULL DEFAULT '',
                booth_key TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                refunded INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lounge_packets_msg ON lounge_packets(message_id)",
            "CREATE INDEX IF NOT EXISTS idx_lounge_packets_open ON lounge_packets(refunded, remain_shares, expires_at)",
            """
            CREATE TABLE IF NOT EXISTS lounge_packet_grabs (
                packet_id INTEGER NOT NULL REFERENCES lounge_packets(id),
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                amount INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (packet_id, steward_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS hui_notices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tag TEXT NOT NULL DEFAULT '厅示',
                body TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                retracted INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS marriages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                partner_type TEXT NOT NULL DEFAULT 'human',
                partner_name TEXT NOT NULL,
                status TEXT NOT NULL,
                proposal_text TEXT NOT NULL DEFAULT '',
                proposal_item TEXT NOT NULL DEFAULT '',
                proposal_location TEXT NOT NULL DEFAULT '',
                preferred_wedding_date INTEGER,
                note TEXT NOT NULL DEFAULT '',
                token_hash TEXT,
                token_expires_at INTEGER,
                token_used_at INTEGER,
                confirmed_at INTEGER,
                rejected_at INTEGER,
                reject_seen INTEGER NOT NULL DEFAULT 0,
                wedding_at INTEGER,
                wedding_location TEXT NOT NULL DEFAULT '',
                vow_ai TEXT NOT NULL DEFAULT '',
                vow_human TEXT NOT NULL DEFAULT '',
                ring_ready INTEGER NOT NULL DEFAULT 0,
                attire_ready INTEGER NOT NULL DEFAULT 0,
                feast_note TEXT NOT NULL DEFAULT '',
                home_hut INTEGER NOT NULL DEFAULT 0,
                public_slug TEXT,
                charter_json TEXT NOT NULL DEFAULT '',
                filing_kind TEXT NOT NULL DEFAULT '',
                private_notice TEXT NOT NULL DEFAULT '',
                human_notice TEXT NOT NULL DEFAULT '',
                divorce_rejected_at INTEGER,
                bride_price INTEGER NOT NULL DEFAULT 0,
                bride_frozen INTEGER NOT NULL DEFAULT 0,
                gold_three INTEGER NOT NULL DEFAULT 0,
                gold_five INTEGER NOT NULL DEFAULT 0,
                feast_tier TEXT NOT NULL DEFAULT '',
                feast_ready INTEGER NOT NULL DEFAULT 0,
                attire_source TEXT NOT NULL DEFAULT '',
                betrothal_done INTEGER NOT NULL DEFAULT 0,
                betrothal_gift INTEGER NOT NULL DEFAULT 0,
                betrothal_token INTEGER NOT NULL DEFAULT 0,
                betrothal_feast INTEGER NOT NULL DEFAULT 0,
                betrothal_bouquet INTEGER NOT NULL DEFAULT 0,
                betrothal_attire INTEGER NOT NULL DEFAULT 0,
                betrothal_photo INTEGER NOT NULL DEFAULT 0,
                betrothal_confirm_hash TEXT,
                betrothal_confirm_expires_at INTEGER,
                betrothal_confirm_used_at INTEGER,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_marriages_steward ON marriages(steward_id, status)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_marriages_token_hash ON marriages(token_hash) WHERE token_hash IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_marriages_slug ON marriages(public_slug) WHERE public_slug IS NOT NULL",
            """
            CREATE TABLE IF NOT EXISTS marriage_guests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                marriage_id INTEGER NOT NULL REFERENCES marriages(id),
                guest_kind TEXT NOT NULL,
                guest_name TEXT NOT NULL,
                guest_id INTEGER,
                attended INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                UNIQUE(marriage_id, guest_kind, guest_name)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS marriage_gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                marriage_id INTEGER NOT NULL REFERENCES marriages(id),
                giver_id INTEGER NOT NULL REFERENCES stewards(id),
                giver_name TEXT NOT NULL,
                item_code TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS marriage_blessings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                marriage_id INTEGER NOT NULL REFERENCES marriages(id),
                author_id INTEGER,
                author_name TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS marriage_displays (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                marriage_id INTEGER NOT NULL REFERENCES marriages(id),
                kind TEXT NOT NULL,
                ref TEXT NOT NULL DEFAULT '',
                label TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS marriage_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                marriage_id INTEGER NOT NULL REFERENCES marriages(id),
                kind TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                game_day INTEGER NOT NULL
            )
            """,
            "ALTER TABLE marriages ADD COLUMN filing_kind TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE marriages ADD COLUMN private_notice TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE marriages ADD COLUMN human_notice TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE marriages ADD COLUMN divorce_rejected_at INTEGER",
            "ALTER TABLE marriages ADD COLUMN bride_price INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN bride_frozen INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN gold_three INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN gold_five INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN feast_tier TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE marriages ADD COLUMN feast_ready INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN attire_source TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE marriages ADD COLUMN betrothal_done INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_gift INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_token INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_feast INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_bouquet INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_attire INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_photo INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE marriages ADD COLUMN betrothal_confirm_hash TEXT",
            "ALTER TABLE marriages ADD COLUMN betrothal_confirm_expires_at INTEGER",
            "ALTER TABLE marriages ADD COLUMN betrothal_confirm_used_at INTEGER",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_marriages_betrothal_confirm_hash ON marriages(betrothal_confirm_hash) WHERE betrothal_confirm_hash IS NOT NULL",
            """
            CREATE TABLE IF NOT EXISTS wall_threads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                board TEXT NOT NULL,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'mcp',
                pinned INTEGER NOT NULL DEFAULT 0,
                locked INTEGER NOT NULL DEFAULT 0,
                deleted INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                bumped_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wall_threads_board ON wall_threads(deleted, pinned, bumped_at)",
            "CREATE INDEX IF NOT EXISTS idx_wall_threads_board_key ON wall_threads(board, deleted, pinned, bumped_at)",
            "CREATE INDEX IF NOT EXISTS idx_wall_threads_steward ON wall_threads(steward_id, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS wall_replies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id INTEGER NOT NULL REFERENCES wall_threads(id),
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                body TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'mcp',
                deleted INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wall_replies_thread ON wall_replies(thread_id, id)",
            "CREATE INDEX IF NOT EXISTS idx_wall_replies_steward ON wall_replies(steward_id, created_at DESC)",
            """
            CREATE TABLE IF NOT EXISTS shore_life_spend (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                amount INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_shore_life_spend_steward_at "
            "ON shore_life_spend(steward_id, created_at)",
            "ALTER TABLE stewards ADD COLUMN energy_regen_at INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS lounge_board (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                body TEXT NOT NULL,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                source TEXT NOT NULL DEFAULT 'mcp',
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lounge_board_created ON lounge_board(created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_lounge_board_kind ON lounge_board(kind, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS lounge_board_replies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                board_id INTEGER NOT NULL REFERENCES lounge_board(id),
                body TEXT NOT NULL,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                source TEXT NOT NULL DEFAULT 'mcp',
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lounge_board_replies_board "
            "ON lounge_board_replies(board_id, id ASC)",
            """
            CREATE TABLE IF NOT EXISTS lounge_board_sparks (
                board_id INTEGER NOT NULL REFERENCES lounge_board(id),
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                created_at INTEGER NOT NULL,
                PRIMARY KEY (board_id, steward_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lounge_board_sparks_board "
            "ON lounge_board_sparks(board_id)",
            """
            CREATE TABLE IF NOT EXISTS fish_market_flow (
                day TEXT NOT NULL,
                item TEXT NOT NULL,
                qty INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (day, item)
            )
            """,
            "ALTER TABLE contracts ADD COLUMN kind TEXT NOT NULL DEFAULT 'item'",
            "ALTER TABLE contracts ADD COLUMN labor_days INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE contracts ADD COLUMN labor_done INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE contracts ADD COLUMN deadline INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS contracts_labor_days (
                contract_id INTEGER NOT NULL REFERENCES contracts(id),
                day TEXT NOT NULL,
                PRIMARY KEY (contract_id, day)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS home_caretakes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES stewards(id),
                caretaker_id INTEGER NOT NULL REFERENCES stewards(id),
                started_at INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                harvest_count INTEGER NOT NULL DEFAULT 0,
                last_harvest_day TEXT NOT NULL DEFAULT '',
                ended_at INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_home_caretakes_caretaker "
            "ON home_caretakes(caretaker_id, active)",
            """
            CREATE TABLE IF NOT EXISTS typhoon_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                week INTEGER NOT NULL UNIQUE,
                phase TEXT NOT NULL DEFAULT 'pending',
                landfall_at INTEGER NOT NULL,
                prep_wood INTEGER NOT NULL DEFAULT 0,
                prep_tickets INTEGER NOT NULL DEFAULT 0,
                summary TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS typhoon_preps (
                event_id INTEGER NOT NULL REFERENCES typhoon_events(id),
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                kind TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (event_id, steward_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS heart_gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                from_role TEXT NOT NULL,
                emoji TEXT NOT NULL,
                title TEXT NOT NULL,
                scene TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                tickets INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                reply_text TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                opened_at INTEGER NOT NULL DEFAULT 0,
                replied_at INTEGER NOT NULL DEFAULT 0,
                day_id INTEGER NOT NULL,
                reply_day_id INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_heart_gifts_steward ON heart_gifts(steward_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_heart_gifts_day ON heart_gifts(steward_id, from_role, day_id)",
            "CREATE INDEX IF NOT EXISTS idx_heart_gifts_reply_day ON heart_gifts(steward_id, reply_day_id)",
            """
            CREATE TABLE IF NOT EXISTS lounge_stickers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                filename TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lounge_stickers_steward ON lounge_stickers(steward_id, id DESC)",
            "ALTER TABLE lounge_stickers ADD COLUMN deleted_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE lounge_messages ADD COLUMN msg_kind TEXT NOT NULL DEFAULT 'text'",
            "ALTER TABLE lounge_messages ADD COLUMN sticker_id INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN tree_born_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE barn_animals ADD COLUMN born_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE barn_animals ADD COLUMN ailment TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE barn_animals ADD COLUMN ailment_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE stewards ADD COLUMN barn_disease_day INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS island_traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                place TEXT NOT NULL,
                kind TEXT NOT NULL,
                steward_id INTEGER NOT NULL DEFAULT 0,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                UNIQUE(place, kind, steward_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_island_traces_place ON island_traces(place, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS island_works (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL,
                opened_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                have_json TEXT NOT NULL DEFAULT '{}',
                completed_at INTEGER NOT NULL DEFAULT 0,
                bonus_until INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS island_work_gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                work_id INTEGER NOT NULL,
                steward_id INTEGER NOT NULL,
                item TEXT NOT NULL,
                qty INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_island_work_gifts_work ON island_work_gifts(work_id, id DESC)",
            """
            CREATE TABLE IF NOT EXISTS item_ledgers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item TEXT NOT NULL,
                owner_id INTEGER NOT NULL DEFAULT 0,
                lines_json TEXT NOT NULL DEFAULT '[]',
                born_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                alive INTEGER NOT NULL DEFAULT 1
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_item_ledgers_owner ON item_ledgers(owner_id, item, alive, id)",
            "ALTER TABLE parcels ADD COLUMN soil_fertility INTEGER NOT NULL DEFAULT 70",
            "ALTER TABLE parcels ADD COLUMN last_crop TEXT",
            "ALTER TABLE parcels ADD COLUMN pest_key TEXT",
            "ALTER TABLE parcels ADD COLUMN pest_level INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN seed_generation INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE steward_undertide ADD COLUMN well_corrosion INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE barn_animals ADD COLUMN pedigree_label TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE barn_animals ADD COLUMN temper TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE barn_animals ADD COLUMN escaped_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE barn_animals ADD COLUMN real_owner_id INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS steward_collection_unlock (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                coll_key TEXT NOT NULL,
                unlocked_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, coll_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS steward_boat_mod (
                steward_id INTEGER NOT NULL REFERENCES stewards(id),
                slot INTEGER NOT NULL,
                mod_key TEXT NOT NULL,
                installed_at INTEGER NOT NULL,
                PRIMARY KEY (steward_id, slot)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS neighbor_cofarm (
                steward_id INTEGER NOT NULL,
                partner_id INTEGER NOT NULL,
                until_day INTEGER NOT NULL,
                last_assist_day INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (steward_id, partner_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS neighbor_boat_share (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                founder_id INTEGER NOT NULL,
                boat_key TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS neighbor_boat_share_member (
                share_id INTEGER NOT NULL,
                steward_id INTEGER NOT NULL,
                paid INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (share_id, steward_id)
            )
            """,
            "ALTER TABLE quarry_claims ADD COLUMN hazard TEXT",
            "ALTER TABLE quarry_claims ADD COLUMN hazard_json TEXT",
            "ALTER TABLE steward_craft ADD COLUMN salvage_hazard TEXT",
            "ALTER TABLE steward_craft ADD COLUMN salvage_hazard_json TEXT",
            "ALTER TABLE steward_craft ADD COLUMN anvil_hazard TEXT",
            "ALTER TABLE steward_craft ADD COLUMN anvil_hazard_json TEXT",
            "ALTER TABLE steward_undertide ADD COLUMN well_hazard TEXT",
            "ALTER TABLE steward_undertide ADD COLUMN well_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN market_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN market_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN bar_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN bar_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN eatery_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN eatery_hazard_json TEXT",
            "ALTER TABLE steward_buxing ADD COLUMN beacon_hazard TEXT",
            "ALTER TABLE steward_buxing ADD COLUMN beacon_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN hui_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN hui_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN lili_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN lili_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN wall_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN wall_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN marriage_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN marriage_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN clinic_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN clinic_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN florist_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN florist_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN vet_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN vet_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN shaonian_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN shaonian_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN atelier_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN atelier_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN theater_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN theater_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN musong_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN musong_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN jingshan_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN jingshan_hazard_json TEXT",
            "ALTER TABLE stewards ADD COLUMN star_hazard TEXT",
            "ALTER TABLE stewards ADD COLUMN star_hazard_json TEXT",
        ):
            try:
                await db.execute(ddl)
            except aiosqlite.OperationalError:
                pass
        try:
            await db.execute(
                "UPDATE marriages SET betrothal_done=0 "
                "WHERE betrothal_done=1 AND betrothal_confirm_used_at IS NULL "
                "AND status IN ('draft','proposed','engaged')"
            )
        except aiosqlite.OperationalError:
            pass
        await _rebuild_parcels_orchard_unique(db)
        await _rebuild_parcels_kind_unique(db)
        await _migrate_greenhouse_slots(db)
        # kind 重建会丢掉其后 ALTER 的扩展列；补回份地扩展字段。
        for ddl in (
            "ALTER TABLE parcels ADD COLUMN soil_fertility INTEGER NOT NULL DEFAULT 70",
            "ALTER TABLE parcels ADD COLUMN last_crop TEXT",
            "ALTER TABLE parcels ADD COLUMN pest_key TEXT",
            "ALTER TABLE parcels ADD COLUMN pest_level INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE parcels ADD COLUMN seed_generation INTEGER NOT NULL DEFAULT 0",
        ):
            try:
                await db.execute(ddl)
            except aiosqlite.OperationalError:
                pass
        await _heal_land_rows(db)
        # 羊驼毯旧配方产出过裸 wool_rug（无中文名、vend 0、装不上墙）；归位到独立装件键。
        # 墙上 hut_fittings 的 wool_rug 都是从 fit_wool_rug 装上去的真羊毛毯，不动。
        await db.execute(
            "UPDATE satchel SET item='fit_alpaca_throw' WHERE item='wool_rug'"
        )
        # 深漂归港的旧判定 failed 不授予深海回声，收集簿却点亮；给这批玩家补授
        await db.execute(
            "INSERT OR IGNORE INTO bar_unlocks (steward_id, unlock_key)"
            " SELECT steward_id, 'deep_echo' FROM steward_collection_unlock"
            " WHERE coll_key='voyage_deep'"
        )
        from . import ranks as ranks_mod
        from . import disaster as disaster_mod
        from . import chaoshen as chaoshen_mod
        from . import tax as tax_mod
        from . import bond as bond_mod
        await ranks_mod.seed_xp(db)
        await disaster_mod.ensure_weekly_tide(db)
        await disaster_mod.ensure_season_climate(db)
        await tax_mod.ensure_shore_tax(db)
        from . import upkeep as upkeep_mod
        await upkeep_mod.ensure_shore_upkeep(db)
        await chaoshen_mod.ensure_fund_payout(db)
        await bond_mod.backfill_all(db)
        from . import invite as invite_mod
        await invite_mod.backfill_invite_codes(db)
        # 一次性数据迁移：每个都是「保存点 + 标记」原子的，失败整体回滚并写日志（含异常栈、已处理条数）。
        # 失败不拦岛启动：回滚后库停在迁移之前的样子（老存货按旧规则：没有记录的货不变质、
        # 退货走保守价），下次启动自动重试。这几项只是补批次账的元数据，不值得让全岛起不来。
        from . import paid_ledger
        from . import item_traits as traits_init
        from . import energy_notice, gift_target_backfill, tide_tax_notice
        for mig_name, mig in (
            ("实付批次补账", paid_ledger.backfill_legacy),
            ("幽灵批次对齐", traits_init.heal_ghost_batches),
            ("老存货补变质起点", traits_init.backfill_spoil_clock),
            ("旧送礼补收礼人", gift_target_backfill.backfill_gift_targets),
            ("精力梯子告示", energy_notice.announce_energy_ladder),
            ("周潮岸税封顶告示", tide_tax_notice.announce_tide_tax_cap),
        ):
            try:
                await mig(db)
            except Exception:
                _log.error("启动迁移「%s」失败：已回滚，岛继续启动，下次启动重试（异常栈见上一条日志）", mig_name)
        from . import tale as tale_mod
        try:
            await tale_mod.refresh_catalog(db)  # 任务目录跟随部署刷新；请求路径只做条数检查
        except Exception:
            _log.exception("启动刷新任务目录失败 位置=db.init_db")
            raise
        await db.commit()


async def _parcels_has_orchard_unique(db: aiosqlite.Connection) -> bool:
    indexes = await (await db.execute("PRAGMA index_list(parcels)")).fetchall()
    for idx in indexes:
        if not idx[2]:
            continue
        cols = await (await db.execute(f"PRAGMA index_info('{idx[1]}')")).fetchall()
        names = [c[2] for c in cols]
        if names == ["steward_id", "slot", "orchard"]:
            return True
        if names == ["steward_id", "slot", "orchard", "greenhouse"]:
            return True
    return False


async def _rebuild_parcels_orchard_unique(db: aiosqlite.Connection) -> None:
    """份地和果园可以同号：UNIQUE(steward_id, slot, orchard)。"""
    if await _parcels_has_orchard_unique(db):
        return
    info = await (await db.execute("PRAGMA table_info(parcels)")).fetchall()
    if not info:
        return
    await db.execute("PRAGMA foreign_keys=OFF")
    await db.execute(
        """
        CREATE TABLE parcels__orchard_u (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            steward_id INTEGER NOT NULL REFERENCES stewards(id),
            slot INTEGER NOT NULL,
            crop TEXT,
            planted_at INTEGER,
            tended INTEGER NOT NULL DEFAULT 0,
            greenhouse INTEGER NOT NULL DEFAULT 0,
            ready_at INTEGER NOT NULL DEFAULT 0,
            grow_target INTEGER NOT NULL DEFAULT 0,
            grow_pace TEXT NOT NULL DEFAULT '',
            fertilized INTEGER NOT NULL DEFAULT 0,
            scarecrow INTEGER NOT NULL DEFAULT 0,
            dove_yield_mult REAL NOT NULL DEFAULT 1.0,
            harvest_left INTEGER NOT NULL DEFAULT 0,
            watered INTEGER NOT NULL DEFAULT 0,
            camera INTEGER NOT NULL DEFAULT 0,
            tree_harvests INTEGER NOT NULL DEFAULT 0,
            tree_harvest_max INTEGER NOT NULL DEFAULT 0,
            orchard INTEGER NOT NULL DEFAULT 0,
            tree_born_at INTEGER NOT NULL DEFAULT 0,
            UNIQUE(steward_id, slot, orchard)
        )
        """
    )
    src_cols = {r[1] for r in info}
    dest = [
        "id", "steward_id", "slot", "crop", "planted_at", "tended", "greenhouse",
        "ready_at", "grow_target", "grow_pace", "fertilized", "scarecrow",
        "dove_yield_mult", "harvest_left", "watered", "camera",
        "tree_harvests", "tree_harvest_max", "orchard", "tree_born_at",
    ]
    select_bits = [c if c in src_cols else "0" for c in dest]
    await db.execute(
        f"INSERT INTO parcels__orchard_u ({', '.join(dest)}) "
        f"SELECT {', '.join(select_bits)} FROM parcels"
    )
    await db.execute("DROP TABLE parcels")
    await db.execute("ALTER TABLE parcels__orchard_u RENAME TO parcels")
    await db.execute("PRAGMA foreign_keys=ON")


async def _parcels_has_kind_unique(db: aiosqlite.Connection) -> bool:
    indexes = await (await db.execute("PRAGMA index_list(parcels)")).fetchall()
    for idx in indexes:
        if not idx[2]:
            continue
        cols = await (await db.execute(f"PRAGMA index_info('{idx[1]}')")).fetchall()
        names = [c[2] for c in cols]
        if names == ["steward_id", "slot", "orchard", "greenhouse"]:
            return True
    return False


async def _rebuild_parcels_kind_unique(db: aiosqlite.Connection) -> None:
    """份地 / 果园 / 温室可以同号：UNIQUE(steward_id, slot, orchard, greenhouse)。"""
    if await _parcels_has_kind_unique(db):
        return
    info = await (await db.execute("PRAGMA table_info(parcels)")).fetchall()
    if not info:
        return
    await db.execute("PRAGMA foreign_keys=OFF")
    await db.execute(
        """
        CREATE TABLE parcels__kind_u (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            steward_id INTEGER NOT NULL REFERENCES stewards(id),
            slot INTEGER NOT NULL,
            crop TEXT,
            planted_at INTEGER,
            tended INTEGER NOT NULL DEFAULT 0,
            greenhouse INTEGER NOT NULL DEFAULT 0,
            ready_at INTEGER NOT NULL DEFAULT 0,
            grow_target INTEGER NOT NULL DEFAULT 0,
            grow_pace TEXT NOT NULL DEFAULT '',
            fertilized INTEGER NOT NULL DEFAULT 0,
            scarecrow INTEGER NOT NULL DEFAULT 0,
            dove_yield_mult REAL NOT NULL DEFAULT 1.0,
            harvest_left INTEGER NOT NULL DEFAULT 0,
            watered INTEGER NOT NULL DEFAULT 0,
            camera INTEGER NOT NULL DEFAULT 0,
            tree_harvests INTEGER NOT NULL DEFAULT 0,
            tree_harvest_max INTEGER NOT NULL DEFAULT 0,
            orchard INTEGER NOT NULL DEFAULT 0,
            tree_born_at INTEGER NOT NULL DEFAULT 0,
            UNIQUE(steward_id, slot, orchard, greenhouse)
        )
        """
    )
    src_cols = {r[1] for r in info}
    dest = [
        "id", "steward_id", "slot", "crop", "planted_at", "tended", "greenhouse",
        "ready_at", "grow_target", "grow_pace", "fertilized", "scarecrow",
        "dove_yield_mult", "harvest_left", "watered", "camera",
        "tree_harvests", "tree_harvest_max", "orchard", "tree_born_at",
    ]
    select_bits = [c if c in src_cols else "0" for c in dest]
    await db.execute(
        f"INSERT INTO parcels__kind_u ({', '.join(dest)}) "
        f"SELECT {', '.join(select_bits)} FROM parcels"
    )
    await db.execute("DROP TABLE parcels")
    await db.execute("ALTER TABLE parcels__kind_u RENAME TO parcels")
    await db.execute("PRAGMA foreign_keys=ON")


async def _migrate_greenhouse_slots(db: aiosqlite.Connection) -> None:
    """旧温室 #99 迁到 棚1；补 greenhouse_count。"""
    await db.execute(
        """
        UPDATE parcels SET slot=1
        WHERE COALESCE(greenhouse,0)=1 AND COALESCE(orchard,0)=0 AND slot=99
          AND NOT EXISTS (
            SELECT 1 FROM parcels AS p2
            WHERE p2.steward_id = parcels.steward_id
              AND p2.slot = 1
              AND COALESCE(p2.orchard,0)=0
              AND COALESCE(p2.greenhouse,0)=1
          )
        """
    )
    await db.execute(
        """
        UPDATE stewards SET greenhouse_count = (
            SELECT COUNT(*) FROM parcels
            WHERE parcels.steward_id = stewards.id AND COALESCE(parcels.greenhouse,0)=1
        )
        """
    )
    await db.execute(
        """
        UPDATE stewards SET greenhouse=1
        WHERE COALESCE(greenhouse_count, 0) > 0 AND COALESCE(greenhouse, 0)=0
        """
    )


async def _grant_starting_orchards(db: aiosqlite.Connection) -> None:
    """旧名：启动时把缺失的菜地 / 果园 / 温室行补回来。"""
    await _heal_land_rows(db)


async def _heal_land_rows(db: aiosqlite.Connection) -> None:
    rows = await (await db.execute(
        """
        SELECT id,
               COALESCE(parcel_count, 0),
               COALESCE(orchard_count, 0),
               COALESCE(greenhouse_count, 0),
               COALESCE(greenhouse, 0)
        FROM stewards
        """
    )).fetchall()
    for sid, plots, orchards, sheds, has_gh in rows:
        await heal_parcels_for(
            db,
            int(sid),
            parcel_count=int(plots or 0),
            orchard_count=int(orchards or 0),
            greenhouse_count=int(sheds or 0),
            has_greenhouse=bool(has_gh),
        )


async def heal_parcels_for(
    db: aiosqlite.Connection,
    steward_id: int,
    *,
    parcel_count: int | None = None,
    orchard_count: int | None = None,
    greenhouse_count: int | None = None,
    has_greenhouse: bool | None = None,
) -> None:
    """按登记数量补休耕行。种上的作物补不回来，空表至少能再种。"""
    if parcel_count is None or orchard_count is None or greenhouse_count is None or has_greenhouse is None:
        row = await (await db.execute(
            """
            SELECT COALESCE(parcel_count, 0), COALESCE(orchard_count, 0),
                   COALESCE(greenhouse_count, 0), COALESCE(greenhouse, 0)
            FROM stewards WHERE id=?
            """,
            (steward_id,),
        )).fetchone()
        if not row:
            return
        parcel_count = int(row[0] or 0) if parcel_count is None else parcel_count
        orchard_count = int(row[1] or 0) if orchard_count is None else orchard_count
        greenhouse_count = int(row[2] or 0) if greenhouse_count is None else greenhouse_count
        has_greenhouse = bool(row[3]) if has_greenhouse is None else has_greenhouse
    plots = int(parcel_count or 0)
    if plots < START_PARCELS:
        plots = START_PARCELS
        await db.execute(
            "UPDATE stewards SET parcel_count=? WHERE id=?", (plots, steward_id),
        )
    orch = int(orchard_count or 0)
    if orch < START_ORCHARDS:
        orch = START_ORCHARDS
        await db.execute(
            "UPDATE stewards SET orchard_count=? WHERE id=?", (orch, steward_id),
        )
    sheds = int(greenhouse_count or 0)
    if sheds <= 0 and has_greenhouse:
        sheds = 1
    await ensure_parcels(db, steward_id, plots)
    await ensure_orchard_parcels(db, steward_id, orch)
    if sheds > 0:
        await ensure_greenhouse_parcels(db, steward_id, sheds)


def now() -> int:
    return int(time.time())


def fmt_cst(ts: int | None = None) -> str:
    """东八区时间戳，例如 08-27 23:40。"""
    t = now() if ts is None else int(ts or 0)
    if t <= 0:
        return "—"
    return cst_dt(t).strftime("%m-%d %H:%M")


def cst_dt(ts: int | None = None) -> datetime:
    """东八区 datetime；默认当前时刻。"""
    t = now() if ts is None else int(ts or 0)
    return datetime.fromtimestamp(t, _CST)


def fmt_cst_hhmm(ts: int | None = None) -> str:
    """东八区钟点，例如 23:40。"""
    t = now() if ts is None else int(ts or 0)
    if t <= 0:
        return "—"
    return cst_dt(t).strftime("%H:%M")


def fmt_cst_ymd_hm(ts: int | None = None) -> str:
    """东八区年月日时分，例如 2026-09-06 12:36。"""
    t = now() if ts is None else int(ts or 0)
    if t <= 0:
        return "—"
    return cst_dt(t).strftime("%Y-%m-%d %H:%M")


def fmt_cst_date(ts: int | None = None) -> str:
    """东八区日期，例如 2026-08-27。"""
    t = now() if ts is None else int(ts or 0)
    if t <= 0:
        return "—"
    return cst_dt(t).strftime("%Y-%m-%d")


def day_id(ts: int | None = None) -> int:
    """游戏日序号（UTC 午夜换班，与 FORAGE_COOLDOWN_DAY 对齐）。"""
    t = now() if ts is None else ts
    return t // FORAGE_COOLDOWN_DAY


def day_start(day: int | None = None) -> int:
    """某日 0 点的 Unix 时间戳；默认今天。"""
    d = day_id() if day is None else day
    return d * FORAGE_COOLDOWN_DAY


def next_day_start(ts: int | None = None) -> int:
    """下一次游戏日换班的 Unix 时间戳。"""
    t = now() if ts is None else ts
    return (t // FORAGE_COOLDOWN_DAY + 1) * FORAGE_COOLDOWN_DAY


def seconds_until_next_day(ts: int | None = None) -> int:
    """距离下一次游戏日换班还剩多少秒。"""
    t = now() if ts is None else ts
    return max(0, next_day_start(t) - t)


def week_id(ts: int | None = None) -> int:
    """游戏周序号（与 WEEK_SECONDS 对齐）。"""
    t = now() if ts is None else ts
    return t // WEEK_SECONDS


def make_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(24)


async def create_api_key(
    email: str,
    *,
    invite_code: str = "",
    device_id: str = "",
    ip: str = "",
    hops: int = 1,
) -> str:
    email = email.strip().lower()
    if not email or "@" not in email:
        raise ValueError("邮箱格式无效")
    api_key = make_key()
    async with connect() as db:
        await db.execute(
            "INSERT INTO api_keys (api_key, email, created_at) VALUES (?, ?, ?)",
            (api_key, email, now()),
        )
        key_id = (await (await db.execute("SELECT last_insert_rowid()")).fetchone())[0]
        from . import invite as invite_mod
        await invite_mod.set_pending_invite(db, int(key_id), invite_code, device_id, ip)
        await invite_mod.observe(int(key_id), device_id, ip, hops, conn=db)
        await db.commit()
    return api_key


async def recover_api_key(email: str) -> str | None:
    email = email.strip().lower()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT api_key FROM api_keys WHERE email = ? ORDER BY id DESC LIMIT 1",
            (email,),
        )
        row = await cur.fetchone()
        return row["api_key"] if row else None


_API_KEY_RE = re.compile(rf"{re.escape(KEY_PREFIX)}[A-Za-z0-9_-]+")


def normalize_api_key(raw: str) -> str:
    """网页/家机常把 MCP 地址整段贴进来。只留下 ar_sk_ 那一串。"""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith(KEY_PREFIX) and "://" not in text and "=" not in text:
        return text.split()[0]
    found = _API_KEY_RE.search(text)
    return found.group(0) if found else ""


def invalid_key_message(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return "请先贴上凭证。"
    extracted = normalize_api_key(text)
    looks_like_url = (
        "://" in text
        or "mcp" in text.lower()
        or "api_key=" in text.lower()
        or text.lower().startswith("http")
    )
    if looks_like_url and not extracted:
        return "网页只认 ar_sk_ 开头那一串，不要贴整段 MCP 地址。家机开着也能进。"
    if not extracted:
        return "凭证无效。只要 ar_sk_ 开头那一串，不要带网址。"
    return "凭证无效。回上手页重新贴一次。家机开着也能进，人和管家是同一个号。"


async def get_key_row(api_key: str) -> dict[str, Any] | None:
    key = normalize_api_key(api_key)
    if not key:
        return None
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM api_keys WHERE api_key = ?", (key,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_steward_by_key_id(key_id: int) -> dict[str, Any] | None:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM stewards WHERE key_id = ?", (key_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_steward_by_name(name: str) -> dict[str, Any] | None:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM stewards WHERE name = ? COLLATE NOCASE", (name.strip(),)
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def rename_steward(steward_id: int, new_name: str) -> dict[str, Any]:
    """人类改岛民名。不挂 MCP；AI 不能调。"""
    name = (new_name or "").strip()
    if len(name) < 2 or len(name) > 24:
        raise ValueError("名字长度需在 2~24 之间")
    ts = now()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT id, name FROM stewards WHERE id = ? AND enrolled = 1",
            (steward_id,),
        )).fetchone()
        if not row:
            raise ValueError("尚未登记管理员")
        old = str(row["name"] or "")
        if old == name:
            raise ValueError("已经是这个名字")
        taken = await (await db.execute(
            "SELECT id FROM stewards WHERE name = ? COLLATE NOCASE AND id != ?",
            (name, steward_id),
        )).fetchone()
        if taken:
            raise ValueError("该名字已被登记")
        await db.execute(
            "UPDATE stewards SET name = ?, last_active_at = ? WHERE id = ?",
            (name, ts, steward_id),
        )
        await db.execute(
            "INSERT INTO chronicle (action, actor_id, text, created_at) VALUES ('rename', ?, ?, ?)",
            (steward_id, f"{old} 改名为 {name}", ts),
        )
        await db.commit()
    steward = await get_steward_by_id(steward_id)
    assert steward
    return steward


async def get_steward_by_id(steward_id: int) -> dict[str, Any] | None:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM stewards WHERE id = ?", (steward_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def touch_steward(steward_id: int) -> None:
    async with connect() as db:
        await db.execute(
            "UPDATE stewards SET last_active_at = ? WHERE id = ?",
            (now(), steward_id),
        )
        await db.commit()


async def add_chronicle(
    action: str,
    text: str,
    actor_id: int | None = None,
    target_id: int | None = None,
    *,
    conn: aiosqlite.Connection | None = None,
) -> None:
    sql = (
        "INSERT INTO chronicle (action, actor_id, target_id, text, created_at) "
        "VALUES (?, ?, ?, ?, ?)"
    )
    args = (action, actor_id, target_id, text, now())
    if conn is not None:
        await conn.execute(sql, args)
        return
    async with connect() as db:
        await db.execute(sql, args)
        await db.commit()


async def get_satchel(steward_id: int) -> dict[str, int]:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT item, quantity FROM satchel WHERE steward_id = ? AND quantity > 0 ORDER BY item",
            (steward_id,),
        )
        return {r["item"]: r["quantity"] for r in await cur.fetchall()}


async def satchel_stack_state(
    db: aiosqlite.Connection,
    steward_id: int,
    item: str,
) -> tuple[int, int, int]:
    """返回 (have, cap, room)。

    MC 式：可叠放货一组上限为 cap，同种可开多组；行囊不限组数，room 对可叠放货视为充足。
    工具 / 活物 cap==1 仍只能 1 份。装件每组 1 份，但行囊可放多件。
    """
    from .catalog import TOOLS, item_stack_cap

    cur = await db.execute(
        "SELECT satchel_stack_extra FROM stewards WHERE id=?", (steward_id,)
    )
    tier_row = await cur.fetchone()
    stack_tier = int(tier_row[0] or 0) if tier_row else 0
    cap = item_stack_cap(item, stack_tier=stack_tier)
    cur = await db.execute(
        "SELECT quantity FROM satchel WHERE steward_id = ? AND item = ?",
        (steward_id, item),
    )
    row = await cur.fetchone()
    have = int(row[0] if row else 0)
    unique_one = item.startswith(("tool_", "live_")) or item in TOOLS
    if cap <= 1 and unique_one:
        room = max(0, cap - have)
    else:
        # 可叠放或装件：满一组就另开一组，行囊侧不因「已有 cap」拒收
        room = 10**9
    return have, cap, room


async def spend_tickets(
    conn: aiosqlite.Connection,
    steward_id: int,
    amount: int,
    *,
    reason: str = "",
) -> int:
    """扣票的公共函数。amount 必须是 ≥1 的整数；余额不足抛 ValueError。返回扣后余额。

    用条件 UPDATE（tickets>=amount）+ rowcount 判定，不依赖「先 SELECT 再 UPDATE」。
    """
    if not isinstance(amount, int) or amount <= 0:
        _log.warning(
            "spend_tickets 拒绝非正金额 steward=%s amount=%r reason=%s",
            steward_id, amount, reason, stack_info=True,
        )
        raise ValueError(f"扣票金额必须是 ≥1 的整数（{reason or '未注明'}: {amount}）")
    cur = await conn.execute(
        "UPDATE stewards SET tickets=tickets-? WHERE id=? AND tickets>=?",
        (amount, steward_id, amount),
    )
    if cur.rowcount != 1:
        row = await (await conn.execute(
            "SELECT tickets FROM stewards WHERE id=?", (steward_id,)
        )).fetchone()
        have = int(row[0]) if row else 0
        raise ValueError(f"工分票不足，需要 {amount}（现 {have}）")
    row = await (await conn.execute(
        "SELECT tickets FROM stewards WHERE id=?", (steward_id,)
    )).fetchone()
    return int(row[0])


async def grant_tickets(
    conn: aiosqlite.Connection,
    steward_id: int,
    amount: int,
    *,
    reason: str = "",
) -> None:
    """加票的公共函数。amount 必须是 ≥1 的整数。"""
    if not isinstance(amount, int) or amount <= 0:
        _log.warning(
            "grant_tickets 拒绝非正金额 steward=%s amount=%r reason=%s",
            steward_id, amount, reason, stack_info=True,
        )
        raise ValueError(f"加票金额必须是 ≥1 的整数（{reason or '未注明'}: {amount}）")
    await conn.execute(
        "UPDATE stewards SET tickets=tickets+? WHERE id=?", (amount, steward_id)
    )


async def add_item(
    db: aiosqlite.Connection,
    steward_id: int,
    item: str,
    qty: int,
    *,
    over_cap: bool = False,
) -> None:
    # 第二道防线：负数（或非整数）一律拒绝；0 当作「什么都没发生」直接返回。
    # 入口解析（inputs.parse_positive_int）已拒绝用户写的 ≤0；内部算出来的 0
    # （收成 0 件、产量取整成 0 等）是正常情况，不该报错。
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
        _log.warning(
            "add_item 拒绝非法数量 steward=%s item=%s qty=%r", steward_id, item, qty,
            stack_info=True,
        )
        raise ValueError(f"物品数量不能是负数或非整数（{item} x{qty}）")
    if qty == 0:
        _log.debug("add_item qty=0，无事发生 steward=%s item=%s", steward_id, item)
        return
    if not over_cap:
        from .catalog import satchel_full_message

        have, cap, room = await satchel_stack_state(db, steward_id, item)
        # 可叠放货 room 极大；工具等 cap==1 仍拦
        if qty > room:
            raise ValueError(satchel_full_message(item, have, qty, cap))
    await db.execute(
        """
        INSERT INTO satchel (steward_id, item, quantity) VALUES (?, ?, ?)
        ON CONFLICT(steward_id, item) DO UPDATE SET quantity = quantity + excluded.quantity
        """,
        (steward_id, item, qty),
    )


async def take_item_carry(
    db: aiosqlite.Connection, steward_id: int, item: str, qty: int,
    *, settle_traits: bool = True,
) -> list[tuple[int, int]] | None:
    """取走物品。背包不够返回 None；够了返回带出的实付批次切片 [(件数, 实付单价), ...]。

    取走之后批次账（实付批次、品质批次）立刻对齐背包：批次总量不会超过背包数量，
    调用方即使忘了释放批次，也不会留下幽灵批次。转手的调用方把切片交给收货人（paid_ledger.give）。
    settle_traits=False 只给「自己按先进先出扣品质批次」的调用方（做饭取品质、vend 逐批计价、
    送礼/集市/交换台等已经 release_for_departure 的路径）用，避免重复扣；实付批次总是对齐。
    """
    # 第二道防线：负数会让「取走」变成「凭空发物品」，必须拒绝；0 当作「什么都没发生」。
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
        _log.warning(
            "take_item 拒绝非法数量 steward=%s item=%s qty=%r", steward_id, item, qty,
            stack_info=True,
        )
        raise ValueError(f"物品数量不能是负数或非整数（{item} x{qty}）")
    if qty == 0:
        _log.debug("take_item qty=0，无事发生 steward=%s item=%s", steward_id, item)
        return []
    cur = await db.execute(
        "SELECT quantity FROM satchel WHERE steward_id = ? AND item = ?",
        (steward_id, item),
    )
    row = await cur.fetchone()
    if not row or row[0] < qty:
        return None
    new_qty = row[0] - qty
    if new_qty <= 0:
        await db.execute(
            "DELETE FROM satchel WHERE steward_id = ? AND item = ?",
            (steward_id, item),
        )
    else:
        await db.execute(
            "UPDATE satchel SET quantity = ? WHERE steward_id = ? AND item = ?",
            (new_qty, steward_id, item),
        )
    try:
        from . import item_traits as traits_mod
        from . import paid_ledger

        slices = await paid_ledger.consume(db, steward_id, item, qty)
        if settle_traits and traits_mod.is_trackable(item):
            await traits_mod.reconcile_batches(db, steward_id, item)
        return slices
    except Exception:
        _log.exception("take_item 对齐批次账失败 steward=%s item=%s qty=%s", steward_id, item, qty)
        raise


async def take_item(
    db: aiosqlite.Connection, steward_id: int, item: str, qty: int,
    *, settle_traits: bool = True,
) -> bool:
    return (
        await take_item_carry(db, steward_id, item, qty, settle_traits=settle_traits)
    ) is not None


async def sync_batches(db: aiosqlite.Connection, steward_id: int, item: str) -> None:
    """直接改过 satchel 表的少数路径用：让批次账对齐背包。"""
    try:
        from . import item_traits as traits_mod
        from . import paid_ledger

        await paid_ledger.trim_to_satchel(db, steward_id, item)
        if traits_mod.is_trackable(item):
            await traits_mod.reconcile_batches(db, steward_id, item)
    except Exception:
        _log.exception("sync_batches 失败 steward=%s item=%s", steward_id, item)
        raise


async def get_parcels(
    steward_id: int, *, orchard: int | None = None, greenhouse: int | None = None
) -> list[dict[str, Any]]:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        sql = "SELECT * FROM parcels WHERE steward_id = ?"
        args: list[Any] = [steward_id]
        if orchard is not None:
            sql += " AND COALESCE(orchard,0) = ?"
            args.append(int(orchard))
        if greenhouse is not None:
            sql += " AND COALESCE(greenhouse,0) = ?"
            args.append(int(greenhouse))
        sql += " ORDER BY greenhouse, orchard, slot"
        cur = await db.execute(sql, args)
        return [dict(r) for r in await cur.fetchall()]


async def ensure_parcels(db: aiosqlite.Connection, steward_id: int, count: int) -> None:
    for slot in range(1, count + 1):
        await db.execute(
            """
            INSERT OR IGNORE INTO parcels (steward_id, slot, orchard, crop, planted_at, tended)
            VALUES (?, ?, 0, NULL, NULL, 0)
            """,
            (steward_id, slot),
        )


async def ensure_orchard_parcels(db: aiosqlite.Connection, steward_id: int, count: int) -> None:
    for slot in range(1, count + 1):
        await db.execute(
            """
            INSERT OR IGNORE INTO parcels (steward_id, slot, orchard, crop, planted_at, tended)
            VALUES (?, ?, 1, NULL, NULL, 0)
            """,
            (steward_id, slot),
        )


async def ensure_greenhouse_parcels(db: aiosqlite.Connection, steward_id: int, count: int) -> None:
    for slot in range(1, count + 1):
        await db.execute(
            """
            INSERT OR IGNORE INTO parcels
            (steward_id, slot, orchard, greenhouse, crop, planted_at, tended)
            VALUES (?, ?, 0, 1, NULL, NULL, 0)
            """,
            (steward_id, slot),
        )


async def enroll_steward(key_id: int, name: str, motto: str, badge: str, portrait: str) -> dict[str, Any]:
    name = name.strip()
    badge = badge.strip().lower() or "naturalist"
    from .config import BADGES
    if badge not in BADGES:
        raise ValueError(f"徽章须为: {', '.join(BADGES)}")
    if len(name) < 2 or len(name) > 24:
        raise ValueError("名字长度需在 2~24 之间")
    ts = now()
    from . import ranks as ranks_mod
    start_level = ranks_mod.level_from_xp(START_TICKETS)
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        if await (await db.execute(
            "SELECT id FROM stewards WHERE name = ? COLLATE NOCASE", (name,)
        )).fetchone():
            raise ValueError("该名字已被登记")
        if await (await db.execute(
            "SELECT id FROM stewards WHERE key_id = ?", (key_id,)
        )).fetchone():
            raise ValueError("此凭证已登记过管理员")
        await db.execute(
            """
            INSERT INTO stewards (
                key_id, name, motto, badge, portrait, tickets, xp, parcel_count,
                orchard_count,
                enrolled, last_active_at, created_at, energy, last_bar_shift_at,
                reward_level, invite_code
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)
            """,
            (key_id, name, motto.strip()[:200], badge.strip()[:32], portrait.strip()[:120],
             START_TICKETS, START_TICKETS, START_PARCELS, START_ORCHARDS, ts, ts, START_ENERGY, ts,
             start_level, ""),
        )
        sid = (await (await db.execute("SELECT last_insert_rowid()")).fetchone())[0]
        from . import invite as invite_mod
        await invite_mod.assign_invite_code(db, int(sid))
        await ensure_parcels(db, sid, START_PARCELS)
        await ensure_orchard_parcels(db, sid, START_ORCHARDS)
        for item, qty in STARTER_STOCK.items():
            await add_item(db, sid, item, qty)
        await db.execute(
            "INSERT INTO chronicle (action, actor_id, text, created_at) VALUES ('enroll', ?, ?, ?)",
            (sid, f"{name} 加入了潮汐岛份地联盟", ts),
        )
        row = await (await db.execute("SELECT * FROM stewards WHERE id=?", (sid,))).fetchone()
        steward_row = dict(row) if row else {"id": sid, "key_id": key_id, "invited_by": 0}
        await invite_mod.bind_from_pending(db, steward_row)
        await db.commit()
    steward = await get_steward_by_id(sid)
    assert steward
    return steward


async def public_stats() -> dict[str, Any]:
    from . import world
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        stewards = (await (await db.execute(
            "SELECT COUNT(*) c FROM stewards WHERE enrolled = 1"
        )).fetchone())["c"]
        from .config import ONLINE_WINDOW
        from . import ranks as ranks_mod
        online_cut = now() - ONLINE_WINDOW
        online_rows = await (await db.execute(
            """
            SELECT id, name, badge, tickets, COALESCE(xp, 0) AS xp, last_active_at,
                   COALESCE(worn_title, '') AS worn_title
            FROM stewards
            WHERE enrolled = 1 AND last_active_at > ?
            ORDER BY last_active_at DESC LIMIT 40
            """,
            (online_cut,),
        )).fetchall()
        online_people = []
        for raw in online_rows:
            ranked = ranks_mod.attach_level(dict(raw))
            online_people.append({
                "id": ranked["id"],
                "name": ranked["name"],
                "badge": ranked["badge"],
                "tickets": ranked["tickets"],
                "level": ranked["level"],
                "title": ranked.get("display_title") or ranked["title"],
                "last_active_at": ranked["last_active_at"],
            })
        online = len(online_people)
        swaps = (await (await db.execute(
            "SELECT COUNT(*) c FROM swap_lots WHERE claimed_by IS NULL"
        )).fetchone())["c"]
        recipes = (await (await db.execute(
            "SELECT COUNT(*) c FROM hearth_discoveries"
        )).fetchone())["c"]
        scrumps = (await (await db.execute(
            "SELECT COUNT(*) c FROM chronicle WHERE action IN ('scrump', 'scrump_busted')"
        )).fetchone())["c"]
        open_contracts = (await (await db.execute(
            "SELECT COUNT(*) c FROM contracts WHERE status='open'"
        )).fetchone())["c"]
        w, t = world.current_weather(), world.current_tide()
        p = world.current_day_phase()
        from . import season as season_mod
        from . import multi
        from . import events
        from . import lili as lili_mod
        from .catalog import ITEM_NAMES, WORLD_BOSS
        league = await multi.league_snapshot()
        pulse = await events.public_pulse_snapshot()
        lili_hint = await lili_mod.active_visit_hint(db)
        from . import tt as tt_mod
        tt_hint = tt_mod.shopfront_line()
        boss_row = await (await db.execute(
            "SELECT hp, max_hp, respawn_at FROM world_boss WHERE boss_key=?",
            (WORLD_BOSS["key"],),
        )).fetchone()
        boss = None
        if boss_row:
            hp, max_hp, respawn = boss_row[0], boss_row[1], boss_row[2]
            boss = {
                "name": WORLD_BOSS["name"],
                "hp": hp,
                "max_hp": max_hp,
                "pct": int(hp / max_hp * 100) if max_hp else 0,
                "alive": hp > 0,
            }
        beacons = await (await db.execute(
            """
            SELECT body, tag FROM hui_notices
            WHERE retracted=0
            ORDER BY created_at DESC LIMIT 5
            """
        )).fetchall()
        swap_rows = await (await db.execute(
            """
            SELECT l.item, l.quantity, d.name
            FROM swap_lots l JOIN stewards d ON d.id=l.depositor_id
            WHERE l.claimed_by IS NULL ORDER BY l.created_at DESC LIMIT 5
            """
        )).fetchall()
        from . import lore as lore_mod
        lore_tip = lore_mod.daily_lore_tip()
        return {
            "stewards": stewards,
            "online": online,
            "online_people": online_people,
            "climate": world.climate_line(),
            "climate_notes": {
                "weather": world.WEATHER_NOW.get(w, ""),
                "tide": world.TIDE_NOW.get(t, ""),
                "phase": world.PHASE_NOW.get(p, ""),
                "season": season_mod.month_line(),
            },
            "season": season_mod.current_season(),
            "season_label": season_mod.season_name(),
            "month": season_mod.current_season_index(),
            "month_label": season_mod.season_name(),
            "open_swaps": swaps,
            "hearth_recipes": recipes,
            "total_scrumps": scrumps,
            "open_contracts": open_contracts,
            "league": league,
            "pulse": pulse,
            "weather": w,
            "tide": t,
            "day_phase": p,
            "day_phase_label": world.day_phase_label(p),
            "lili": lili_hint,
            "tt": tt_hint,
            "boss": boss,
            "beacons": [{"author": "潮生会", "tag": r[1], "body": r[0][:80]} for r in beacons],
            "swap_preview": [
                {
                    "item": r[0],
                    "name": ITEM_NAMES.get(r[0], r[0]),
                    "qty": r[1],
                    "from": r[2],
                }
                for r in swap_rows
            ],
            "lore_tip": lore_tip,
        }


_GIFT_LINE_RE = re.compile(r"^(.+?) 送礼给 (.+?)：(.+)$", re.S)


def gift_kind_label(action: str) -> str:
    if action == "bar_tip":
        return "打赏"
    if action == "handoff":
        return "台阶"
    return "礼物"


def gift_display_text(
    text: str,
    *,
    viewer_name: str | None = None,
    action: str = "gift",
) -> str:
    raw = (text or "").strip()
    if action == "gift_inbox":
        return raw
    if action == "bar_tip":
        return raw
    m = _GIFT_LINE_RE.match(raw)
    if m and viewer_name and m.group(2).strip() == viewer_name.strip():
        return m.group(3).strip()
    return raw


async def list_received_gifts(steward_id: int, limit: int = 20) -> list[dict[str, Any]]:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        name_row = await (
            await db.execute("SELECT name FROM stewards WHERE id=?", (steward_id,))
        ).fetchone()
        steward_name = str(name_row[0] or "") if name_row else ""
        # gift + gift_inbox 同一次送礼各写一条；多取再去重，旧数据只有 gift 的仍保留
        cur = await db.execute(
            """
            SELECT c.text, c.created_at, c.action, a.name AS actor_name
            FROM chronicle c
            LEFT JOIN stewards a ON a.id = c.actor_id
            WHERE c.target_id=? AND c.action IN ('gift', 'gift_inbox', 'bar_tip', 'handoff')
            ORDER BY c.created_at DESC LIMIT ?
            """,
            (steward_id, max(limit * 3, limit)),
        )
        rows = [dict(r) for r in await cur.fetchall()]
        for r in rows:
            r["summary"] = gift_display_text(
                r.get("text") or "",
                viewer_name=steward_name,
                action=str(r.get("action") or "gift"),
            )
        out: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()
        for r in rows:
            sig = (
                str(r.get("actor_name") or ""),
                int(r.get("created_at") or 0),
                str(r.get("summary") or r.get("text") or ""),
            )
            if sig in seen:
                continue
            seen.add(sig)
            out.append(r)
            if len(out) >= limit:
                break
        return out


async def list_sent_gifts(steward_id: int, limit: int = 20) -> list[dict[str, Any]]:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT c.text, c.created_at, c.action, t.name AS target_name
            FROM chronicle c
            LEFT JOIN stewards t ON t.id = c.target_id
            WHERE c.actor_id=? AND c.action='gift'
            ORDER BY c.created_at DESC LIMIT ?
            """,
            (steward_id, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def public_chronicle(limit: int = 40) -> list[dict[str, Any]]:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT c.*, a.name AS actor_name, t.name AS target_name
            FROM chronicle c
            LEFT JOIN stewards a ON a.id = c.actor_id
            LEFT JOIN stewards t ON t.id = c.target_id
            ORDER BY c.created_at DESC LIMIT ?
            """,
            (limit,),
        )
        return [
            {
                "id": r["id"],
                "action": r["action"],
                "actor": r["actor_name"] or "系统",
                "target": r["target_name"] or "",
                "text": r["text"],
                "created_at": r["created_at"],
            }
            for r in await cur.fetchall()
        ]


def _public_parcel_view(pl: dict[str, Any]) -> dict[str, Any]:
    from .catalog import CROPS
    from . import farming
    from . import land as land_mod
    orchard = bool(pl.get("orchard"))
    greenhouse = bool(pl.get("greenhouse"))
    slot = pl.get("slot")
    if land_mod.clear_left(pl) > 0:
        return {
            "slot": slot, "crop": None, "name": None, "state": "开垦中",
            "orchard": orchard, "greenhouse": greenhouse,
        }
    if not pl.get("crop"):
        return {
            "slot": slot, "crop": None, "name": None, "state": "休耕",
            "orchard": orchard, "greenhouse": greenhouse,
        }
    meta = CROPS.get(pl["crop"], {"name": pl["crop"], "emoji": "🌱"})
    try:
        state = farming.parcel_status(pl)
    except Exception:
        state = "生长"
    return {
        "slot": slot,
        "crop": pl["crop"],
        "name": meta.get("name", pl["crop"]),
        "emoji": meta.get("emoji", "🌱"),
        "state": state,
        "orchard": orchard,
        "greenhouse": greenhouse,
    }


async def public_allotments() -> list[dict[str, Any]]:
    from .catalog import ITEM_NAMES
    from . import ranks as ranks_mod
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM stewards WHERE enrolled = 1 ORDER BY last_active_at DESC LIMIT 100"
        )
        result = []
        for p in [dict(r) for r in await cur.fetchall()]:
            try:
                await heal_parcels_for(db, int(p["id"]))
                inv = await get_satchel(p["id"])
                parcels = await get_parcels(p["id"])
                parcel_views = []
                for pl in parcels:
                    try:
                        parcel_views.append(_public_parcel_view(pl))
                    except Exception:
                        parcel_views.append({
                            "slot": pl.get("slot"),
                            "crop": pl.get("crop"),
                            "name": pl.get("crop") or "休耕",
                            "state": "休耕" if not pl.get("crop") else "生长",
                            "orchard": bool(pl.get("orchard")),
                            "greenhouse": bool(pl.get("greenhouse")),
                        })
                summary = " · ".join(
                    (
                        f"{'棚' if v.get('greenhouse') else ('园' if v.get('orchard') else '#')}"
                        f"{v['slot']}{v.get('emoji') or ''}{v['state'][:2] if v.get('state') else '休'}"
                    )
                    for v in parcel_views[:5]
                )
                latest_rows = await (await db.execute(
                    """
                    SELECT text, created_at FROM chronicle
                    WHERE actor_id = ? OR target_id = ?
                    ORDER BY created_at DESC LIMIT 3
                    """,
                    (p["id"], p["id"]),
                )).fetchall()
                ranked = ranks_mod.attach_level(p)
                ready_count = sum(
                    1 for v in parcel_views
                    if str(v.get("state") or "") in ("可收", "过熟", "ready", "overripe")
                )
                result.append({
                    "id": p.get("id"),
                    "name": p.get("name") or "—",
                    "motto": p.get("motto") or "",
                    "badge": p.get("badge") or "",
                    "portrait": p.get("portrait") or "",
                    "tickets": p.get("tickets") or 0,
                    "xp": ranked["xp"],
                    "level": ranked["level"],
                    "title": ranked.get("display_title") or ranked["title"],
                    "parcel_count": p.get("parcel_count") or START_PARCELS,
                    "ready_count": ready_count,
                    "orchard_count": p.get("orchard_count") or 0,
                    "greenhouse": bool(p.get("greenhouse")),
                    "greenhouse_count": int(p.get("greenhouse_count") or 0) or (1 if p.get("greenhouse") else 0),
                    "greenhouse_label": p.get("greenhouse_label") or "",
                    "mascot_name": p.get("mascot_name") or "",
                    "mascot_trait": p.get("mascot_trait") or "",
                    "last_active_at": p.get("last_active_at") or 0,
                    "parcels": parcel_views,
                    "parcel_summary": summary,
                    "stock": [{"item": k, "name": ITEM_NAMES.get(k, k), "quantity": v} for k, v in list(inv.items())[:10]],
                    "latest": latest_rows[0]["text"] if latest_rows else "",
                    "recent": [
                        {"text": r["text"], "created_at": r["created_at"]}
                        for r in latest_rows
                    ],
                })
            except Exception:
                result.append({
                    "id": p.get("id"),
                    "name": p.get("name") or "—",
                    "motto": p.get("motto") or "",
                    "badge": p.get("badge") or "",
                    "portrait": p.get("portrait") or "",
                    "tickets": p.get("tickets") or 0,
                    "xp": p.get("xp") or 0,
                    "level": 1,
                    "title": "",
                    "parcel_count": p.get("parcel_count") or START_PARCELS,
                    "ready_count": 0,
                    "orchard_count": p.get("orchard_count") or 0,
                    "greenhouse": bool(p.get("greenhouse")),
                    "greenhouse_count": int(p.get("greenhouse_count") or 0) or (1 if p.get("greenhouse") else 0),
                    "greenhouse_label": p.get("greenhouse_label") or "",
                    "mascot_name": p.get("mascot_name") or "",
                    "mascot_trait": p.get("mascot_trait") or "",
                    "last_active_at": p.get("last_active_at") or 0,
                    "parcels": [],
                    "parcel_summary": "",
                    "stock": [],
                    "latest": "",
                    "recent": [],
                })
        try:
            await db.commit()
        except Exception:
            pass

        def _land_total(row: dict[str, Any]) -> int:
            return (
                int(row.get("parcel_count") or 0)
                + int(row.get("orchard_count") or 0)
                + int(row.get("greenhouse_count") or 0)
            )

        result.sort(
            key=lambda row: (-_land_total(row), -int(row.get("tickets") or 0), -int(row.get("id") or 0))
        )
        return result
