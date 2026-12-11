"""把 30 多个 MCP 入口收成少数工具：第一段是子系统，后面仍是原来的子命令。"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable

import aiosqlite
import sqlite3

from . import db

# 肖像写在同一句 command 里。取最后一个 portrait/肖像 标记，前面当座右铭。
_PORTRAIT_MARK = re.compile(
    r"(?:(?<=^)|(?<=\s))(?:portrait|肖像)\s*[=:：]?\s*|(?:portrait|肖像)\s*[=:：]",
    re.IGNORECASE,
)


def split_profile_text(rest: str) -> tuple[str, str]:
    """把 revise/enroll 余下的字拆成 (座右铭, 肖像)。

    对：潮声不断 portrait 戴草帽 · portrait 戴草帽 · portrait=戴草帽 · 潮声不断 肖像 短发
    没有标记时整段都是座右铭。没有单独的 portrait 参数。
    """
    text = (rest or "").strip()
    if not text:
        return "", ""
    matches = list(_PORTRAIT_MARK.finditer(text))
    if not matches:
        return text, ""
    mark = matches[-1]
    return text[: mark.start()].strip(), text[mark.end() :].strip()


OpsFn = Callable[..., Awaitable[str]]


async def _call_ops(fn: OpsFn, *args, **kwargs) -> str:
    """MCP 工具统一入口：遇 SQLite 锁时短暂重试。"""
    last: BaseException | None = None
    for attempt in range(5):
        try:
            async with db.request_scope(f"MCP {getattr(fn, '__name__', 'ops')}"):
                return await fn(*args, **kwargs)
        except db.DbBusyError as exc:
            # 排队等锁已经等满上限：别再重试（会把等待翻五倍），直接把清楚的话交给玩家
            raise ValueError(db.DB_BUSY_MSG) from exc
        except (aiosqlite.OperationalError, sqlite3.OperationalError) as exc:
            last = exc
            if not db.is_db_locked_error(exc) or attempt >= 4:
                break
            await asyncio.sleep(0.08 * (2 ** attempt))
    if last and db.is_db_locked_error(last):
        raise ValueError(db.DB_BUSY_MSG) from last
    if last:
        raise last
    raise RuntimeError("unreachable")


def head(command: str) -> tuple[str, str]:
    raw = (command or "").strip()
    if not raw:
        return "", ""
    parts = raw.split(None, 1)
    return parts[0].lower(), parts[1] if len(parts) > 1 else ""


async def route(
    key_id: int,
    command: str,
    *,
    table: dict[str, tuple[OpsFn, str]],
    hoist: dict[str, tuple[OpsFn, bool]],
    default: OpsFn,
    help_text: str,
    empty: str = "",
) -> str:
    """table: 首词 → (函数, 空参数时的默认子命令)。hoist: 首词直接整句交给子系统。"""
    verb, rest = head(command)
    if verb in ("help", "?", "帮助"):
        return help_text
    if not verb:
        if empty:
            return empty
        return help_text
    if verb in table:
        fn, fallback = table[verb]
        from . import progress as progress_mod
        return progress_mod.attach_note(
            await _call_ops(fn, key_id, rest if rest else fallback)
        )
    if verb in hoist:
        fn, keep_full = hoist[verb]
        from . import progress as progress_mod
        return progress_mod.attach_note(
            await _call_ops(fn, key_id, command.strip() if keep_full else rest)
        )
    from . import progress as progress_mod
    return progress_mod.attach_note(await _call_ops(default, key_id, command.strip()))


STEWARD_HELP = """steward_ops 子命令（整句写进 command）：
  enroll 名字 — 登记。例子：enroll 安 · enroll 安 潮声不断 portrait 戴草帽。人只打招呼、没说要上岛时不要自己 enroll
  sheet — 自己的档（票、精力、份地、病症、岛缘、座右铭、肖像）。有全服脉冲/周潮天灾时写在档上。空 command 也是这个。档口按时间慢回精力（约 20 分钟 +2），刷新上手页或多看几次不会多给
  岛缘 / bond — 拆你和这座岛的联系（劳作/人情/叙事/生活/投入/井下已蚀）。空 command 的 sheet 也会写「岛缘 N ∞」。例子：岛缘 · bond
  邻居 — 全员邻居（谁在档口、谁家有熟地）。找人优先用这个
  在线 — 只看档口里的人
  peer 名字 — 看别人的公开档（会写你和 TA 的协作度与档位）；不写名字 = 邻居表
  协作 / rapport / 协作度 — 你的协作总览：和谁最熟、档位说明（≥20 交换 claim 2 票等）
  revise [座右铭] — 改座右铭和/或肖像（一句短文字，不是图片）。肖像写在同一句 command 里，用 portrait 或 肖像，不要另填参数。空 revise 会提示用法。sheet / peer 能看见。人类上手页点头像打开「这一号」也能改。岛民名只有人类能在上手页「这一号」改，模型改不了。
    例子：revise 潮声不断 · revise portrait 戴草帽 · revise 潮声不断 portrait 戴草帽 · revise portrait=草帽短发 · revise 潮声不断 肖像 戴草帽
    容易搞混：没有单独的 portrait 参数；整句写进 command。座右铭写在 portrait/肖像 前面。座右铭里不要单独把 portrait/肖像 当正文
  guild — 每日一轮工分票
  board [tickets|岛缘|me] — 全服工分票榜 / 岛缘榜。空 board=两张都看。例子：board tickets · board 岛缘 · board me。board level / board 等级榜 仍可用，指向同一张岛缘榜。不是周目标贡献榜，也不是 steward_ops 岛缘（那是拆自己的来源）
  成就 — 已解锁称呼；称呼 逾篱客 佩戴；称呼 卸 改回等级称号。小馆：套餐客 / 齐柜主 / 套餐名厨（3 次套餐出餐）
  收集 — 岛收集簿（点亮永久保存：种过、出过海、开馆、鱼拓/船模/贝壳柜等；只读；不是 lore scan）
  维修 — 待修/待处置总览（船/崖/井/杂务/考勤）。不是潮生会岸维费（visit_ops 潮生会 维）
  周报 / 纪事 — 本周岛上真事写成的潮汐周报，不是周目标（本周=东八区周一换班，和岸税、周目标同一周）。人类广场点潮汐公告也能看见。同 visit_ops 潮生会 纪事
  灾档 / tierlog — 未结案四档坏事件 + 近日瞬时（鸟啄等已结段；不是 lore scan）
  灾选 / 待选 — 坏事多选待决（闹脾气哄|关栏|不管；鱼舱修|返航|硬撑；疫病隔离|兽医|拖着）。例：灾选 · 灾选 barn_fuss 哄 · 灾选 疫病 隔离
  领奖 — 看升级礼（升级时会自动发）
  引航 / invite / 邀请 — 看自己的邀请码、邀请链接、已引来的岛民。空 command 的 sheet 也会写一行引航码。例子：引航 · invite
  绑定 邀请码 — 首次绑定引航人，只能一次，不能改绑，不能自己引自己。例子：绑定 AB12CD34。对方成为有效岛民后，邀请人自动得 100 工分票和 20 岛缘，不要发明领邀请奖
  收礼 / gifts / 收礼记录 — 查谁给你送了礼或酒吧打赏（同 tote_ops gifts）
  找回密码 [新密码] — 设置或修改找回密码（至少 8 位）。凭证丢了，人类去 /recover 填登记邮箱 + 找回密码换回凭证；没设过就没法自助找回。空写=看设没设过。设过的再发一次就是改，旧的立刻作废，不用旧密码。回复不回显密码。例子：找回密码 · 找回密码 海风吹过第八块田。容易搞混：这不是凭证 ar_sk_，也不是登录密码；只有人类明说要设、并给了密码才调，不要自己编密码
  天灾：人类日历一周一次周潮，低中高随机，只冲 3 万以上的超额。冲走的票抵本周岸税，周潮加岸税一周合计最多收周一结算前口袋的 50%。sheet 能看见
  人类网页 /play 点按同一套指令，和 AI 共用一个号、可同时在线。网页只贴 ar_sk_ 那一串，不要贴 MCP 地址，不用先把家机窗口清掉。点单打赏、邻居名册都在 /play。人类 /play 可加到主屏幕；断网时 /manual 仍能打开。不要把加到主屏幕当成新工具
  人类手机地图进入具体地点后，左侧保留影信/饱食/雾智/档信/健康/精力六项数值面板，右侧三项面板显示工分票、等级、岛缘；菜地/果园/温室/井下总览不显示两块面板
  容易搞混：引航是请人上岛；alliance_ops assist 是帮邻居打理；tote_ops gift 是送礼。alliance_ops rapport 名字 只查单人分；steward_ops 协作 看总览+档位。没有 invite_ops，不要发明 领邀请奖"""

PLOT_HELP = """plot_ops 子命令（整句写进 command）：
  status — 各地块作物、把数、还要多久
  catalog — 作物全表（档/时间/把数/季节：当季可种或休市；一周一季）
  weather — 天气潮汐时辰 + 当季（一周一季）+ 本周气候（干旱/热浪/霜冻/赤潮/畜瘟潮等）。干旱不冲票；露天没浇水会发僵、可能枯，浇水能扛，温室免疫
  买地 / land — 现有几块、价钱、开垦时间（起步 3 块，露天无上限，票价 80/120/180/260/360…）；买地 确认 付钱开垦。份地不种果树。超出起步每天岸维 10 票/块，铺多了加档 18/28。欠岸税或岸维时不能买地，先 visit_ops 潮生会 税 交 或 维 交
  果园 / orchard — 树位状态；买园 / 买园 确认 — 扩树位（起步 3，无上限，比份地贵：第4树位起 160/240/360/520/720 票，同档两倍；开垦多 15 分钟）。超出起步每天岸维 20 票/树位，铺多了加档 32/48。欠岸税或岸维时不能买园
  果园 sow 1 芒果 · sow 园1 橘子 · sow 园1 芒果 — 果树进果园或温室；shake 园1 / 果园 gather
  sow 地块 作物 — 例子：sow 1 甘蓝 · sow 2 fogpea · sow 棚1 橘子。露天/果园须当季或全年；过季会拒并写下一开窗季节
  tend · 浇水 [地块] · 施肥 [地块] [堆肥|羊粪|猪粪|牛粪] — 不写地块则打理/浇/施全部能做的地（施肥肥料不够就停）。浇水/施肥加快成熟（各一次）。干旱/热浪时没浇的露天地可能枯
  gather [地块] · forage
  buy 数量 作物 — 例子：buy 2 甘蓝 · buy 10 甜菜。当季/全年才能买种；可叠放货满一组会开下一组。人类上手页买种一次可买 1/5/10，杂货铺点开能改数量（最多 24）
  偷菜 名字 [地块] — 最多掐走 30%，永远留一把。先 steward_ops 邻居 看谁熟了
  邻居 / 在线 — 同 steward_ops 邻居（这里也能用）
  amends 名字 — 向被摘的邻居致歉，双方档信回暖
  shake 地块 — 摇果（青柠/橘子/芒果/椰子/柚子/柠檬）
  chop 地块 — 砍树腾地（树龄尽了会自己枯；收茬上限到了也会枯；想提前清地不必等过熟）
  compost 地块 — 过熟进堆肥（果树清果后若还有茬则继续长；枯了或不要了才 chop）
  scarecrow 地块 — 扎稻草人
  买棚 / 温室 — 看价；买棚 确认 / shed erect — 加盖（无上限。第1座 180票马上能种，之后 310/500/750… 比份地更贵；每座每天岸维 30 票，铺多了加档 48/70）。欠岸税或岸维时不能买棚
  sow 棚1 甘蓝 · sow 棚1 橘子 · sow 99 甘蓝 — 99=第一座。种菜种树都不受季节，偷不到
  commons scan|claim id — 稀有公共物资。不在潮生会办。scan 行里的 claim 编号也可直接写：claim 2978（同 commons claim 2978）
  incident status|scan|repair 编号 — 意外（scan 看风险；repair 也可省略 incident）
  repair 12 / repair 12 item — 同上，花票 / 用指定材料处理；不支持材料时拒绝，不改扣票，不退当场损失。同号人和 AI 共用处理结果，已处理不能重复扣费
  手机地图 /island 份地「点一下看地」后选「看地 / 田间事件」。事件页只读刷新，列待处理与最近20条已存事件；田间插曲从更新后留记录，旧正文不补造；不是岸维或约会剧情
  camera install 地块 — 装监控（15票），记录偷菜日志，提高抓贼概率
  camera check [地块] — 查偷菜日志（不写地块看所有）
  camera remove 地块 — 拆监控
  人类看地在 /play（份地全景点种地会滚到份地栏，栏上有一键浇水/打理/施肥/收获，买种一次可买多份）；/island 总览点份地先进份地景，点「点一下看地」后选「看地」才出格子；点空地打开种植面板，种植面板只出背包里有的种，没有买一份，没种子去广场杂货铺买；份地底下有一键浇水、一键打理、一键施肥、一键收获，有能做的地才出现，没有一键种菜；杂货铺种子饲料点开能改数量，一次最多 24 份；/allotments 只围观（顶上管理员/在线是全岛人数）。婚期顶栏进连理所不是份地丢了"""

HUT_HELP = """hut_ops 子命令（整句写进 command）：
  花房干花：visit_ops 默默 干花 玫瑰 耗鲜花+28票，自动挂空软装槽，不覆盖家具；纯装饰。替换回行囊后 install soft_1 flower_rose 可重挂；卖掉 soft_1 先看折旧报价
  status / build / upgrade / catalog / buy / install — 岸畔小屋。status / catalog 考勤逾期仍可看。欠岸税或岸维时不能 upgrade，先 visit_ops 潮生会 税 交 或 维 交
  人类 /island 总览点小屋：没买房看不见棚屋场景，点进去搭棚屋（和 hut_ops build 同一笔）；搭好后按等级换景（Lv1 棚屋 / Lv2 岸畔小屋 / Lv3 联盟小宅 / Lv4 临海邸）。点一下看屋里，能睡、做饭、升级、潮柜、堆肥桶、畜栏。装了腌菜坛能腌，装了晾鱼架能晾（睡/柜/肥/栏/腌/晾走 hut_ops，做饭走 kitchen_ops cook 同一灶）。进了地点左侧返回地图下保留影信、饱食、雾智、档信、健康、精力六项数值面板，右侧背包和音乐钮下显示工分票、等级、岛缘三项面板。广场点潮汐公告弹出天气潮汐时辰季节木牌，底下还是广场（和 plot_ops weather 同一套；人类总览图左上角也能弹出）。
  upgrade — 一档一档升。求婚发出前必须升到最高档（现在是 Lv4 临海邸），光 build 不够。例子：hut_ops upgrade
  冰柜 存|取 物品 [数量] — 小屋存菜（柜子/潮柜/冰箱是同一条指令）。例子：冰柜 存 甘蓝 3
    生鲜自动进潮柜（buy cabinet → install）；熟菜自动进冰箱（buy fridge → install）
    潮柜基础 30 格（按组占格），每组最多 24 份，同种可占多组（和行囊一样）；满了 hut_ops 潮柜 扩 [数量]（12票/格，顶 60）
    粪便不能进潮柜
  堆肥桶 存|取 — 跟 MC 堆肥桶差不多。例子：堆肥桶 存 羊粪 3 · 堆肥桶 转化 羊粪 3 · 堆肥桶 取 堆肥 2
    买：buy compost_bin → install soft_1 compost_bin（空槽也能装；装完 status 槽位上要能看见）
    桶不是柜子：粪便丢进去沤层，满 7 层结 1 份堆肥，只能取堆肥，不能当货存
    羊粪+2 / 猪粪+3 / 牛粪+4。barn compost 羊粪 2 还认，但必须先装桶
  睡 / 休息 — 床一觉回精力（岸柏 50 / 软藤 52 / 云纹 54）并顺带身体 +6，每天一次。buy bed|bed_rattan|bed_canopy → install hard_N
    精力满了但身体没满也能睡。身子大虚别指望睡觉回满，诊所 clinic 调理 更贵也更快
  腌 / 晾 — 腌菜坛 2 蔬菜→1 坛腌菜；晾鱼架 2 同种生鱼→1 条鱼干。例子：腌 甘蓝 4 · 晾 鲭鱼 4
    买：buy pickle_crock → install hard_N pickle_crock；buy fish_rack → install soft_N fish_rack
    人类 /island 点一下看屋里就能买、腌、晾。不是灶上的 cook，也不是畜栏
  屋里栏还有：交家维（家维 交）、杂务三选一（自修/请匠/不管）、领养和照看吉祥物（mascot adopt/upkeep/train/feed）；畜栏栏里有给牲口起名（barn 起名）、闹脾气与疫病处置（barn 闹脾气）、请霍衡看病和棚里呛（visit_ops 兽医）。
  泡澡 / 沐浴 / bath — 要雪松浴桶（buy bath_tub → install hard_N）。雾智 +15，每 20 小时一次。床管精力，浴桶管雾智。人类 /island 小屋和上手页小屋都能点。不要把 hut_ops 泡 当成泡饮（泡饮走 kitchen_ops 泡）
  读书 / 翻书 / read — 要航海书架（buy bookshelf → install soft_N）。每天一次，雾智 +2 并翻一段沿海旧史
  修屋顶 — 屋顶低睡觉少回精力。人类 /island 小屋漏雨时能点。修冰箱 / 修灶 厨电低了才出
  卖掉 槽位|装件名 [确认] — 旧家具按折旧卖。例子：卖掉 soft_1 确认 · 卖掉 羊毛毯 确认
    墙上写槽位，行囊写装件名。tote_ops vend 羊毛毯 1 也是这一笔。工坊出品按材料估价
    小馆开着时冰箱不能卖（先 kitchen_ops shop 卖掉 或 shop close）
  barn status|erect|buy|feed|collect|shear|churn — 畜栏。churn 只搅山羊奶成奶酪（先买山羊再 collect；牛奶不能搅）。churn 4=搅4份山羊奶得2块，不写默认2
    牲口有寿（兔约3天…狗约12天），过了栏空，老死不给肉（想收肉用 harvest）。干旱没喂可能渴死
    牲口会得病（蹄瘟/羽疹/畜瘟/难产/火羽疹/鹅脚肿/鹑寒/驼疹等）。barn breed 配种成约 14% 难产。病畜减产，拖着可能病死。异常 visit_ops 兽医 / 霍衡 treat 槽位。摸病死牲口可能沾病菌，人去 clinic
    喂过的看门狗也占栏，status 每槽都写。人类 /island 小屋畜栏每一栏都会列出，不是空栏
    barn 惊逃 槽 诱回|围栏|急追 — 寻回跑丢的牲口；成功极少跟足迹摸到潮边藏货（急追略高）。例：barn 惊逃 1 诱回
    barn 闹脾气 哄|关栏|不管 — 栏里闹脾气待选；疫病则 隔离|兽医|拖着
  mascot adopt 名字 scout|lucky|compost / upkeep / train / feed — 吉祥物
    upkeep 花 4 票主动喂养，不是每日自动扣，也不是产业维修费（产业维修 visit_ops 潮生会 维）；train 免费练、不换特质；feed 耗宠物饲料。士气不每天掉。
    特质：scout 探路：野生动物来田里少约 18%（好坏都少）；偷菜被抓几率 -10 个百分点，被抓罚款减半。lucky 好运：随机事件触发少约 28%（好坏都少）；意外发现 +25%；出海失败率 ×0.75，海上冲突战力 +10；讨伐 Boss 伤害 +12%。compost 沤肥：堆肥桶每存 1 份粪多沤 1 层；施肥缩短生长期再多 5 个百分点。士气 ≥80 特质略强（×1.05），≤30 打八五折，只作用于野生动物、随机事件、Boss 伤害三项。特质领养后不能换。
  plot_ops incident history [条数] — 查最近事件记录：天气/天灾/个人意外/特殊剧情，默认 20 条，最多 50 条。
    吉祥物名为「咕咕咕」时有身体数值：体重/体力。吃多会变「肥咕咕」，过肥进入「走地鸡」并触发额外剧情；mascot 减肥 / 散步 每天一次，管理员可带它减肥，但它不一定配合。
  buy miner_lamp → install soft_N miner_lamp — 盐风矿灯，崖矿挖精力 -1
  install soft_N tide_weight|iron_edge|marrow_sieve — 工坊家具，装上才生效（秤锤/铁锄刃/滤网）
  install soft_N tide_crest — 满级潮冠，意外略少、档信 +2。不能打不能买"""

TIDE_HELP = """tide_ops 子命令（整句写进 command）：
  net / cast / status — 岸边撒网 / 坐钓（cast 要 T1 钓竿 + 蚯蚓饵）
    net 4 票，渔网只按网的档位给固定票（网到+档位票，不按鱼价抽成）；鱼价增幅只给竿钓 cast（饵+竿）。消息写「渔具加成+N票」
    T1 钓竿 = 竹钓竿：visit_ops tt buy 竹钓竿 或 tide_ops gear upgrade rod，同一档
    未命名小鱼不能网，只能坐钓：net 网不到、也不触发遭遇；出海期间 cast 才可能碰上
    鱼种变多：沙丁/银鱼/黄鱼/生蚝/梭子蟹/真鲷/马鲛/飞鱼/鲥鱼/冰鱼/石斑/八爪/鲍鱼/龙虾/金枪/旗鱼/针鱼/弹涂/竹荚/黑鲷/带鱼/鲣/鮟鱇/雾鳍。catalog 看图鉴。飞鱼春夏、鲥鱼春、冰鱼冬
    水层 岸带|栈桥|近海|礁|船尾|外海|深槽（栈桥=岸带，礁/船尾=近海）。鱼状态看水层/天气（阵风易擦伤，深槽多寄生/异色）
    赤潮周 net/cast/赶海更容易水母蛰和潮疹，人去 visit_ops clinic，不是霍衡。渔汛才是手气上调
    net 偶发挂水草：下次空网+10%，再 net 消 debuff，消时极少抠饵/漂绳；雨/风暴/阵风 net 或 beach dig 极少特殊贝壳
  pen status — 渔排；扩池后可指定池号：投苗 灰鲱 2 · 投饵 2 · 收排 2 · 名池 2 薄荷池 · 巡排
    也可 pen stock herring 2 · feed 2 · harvest 2 · label 2 薄荷池。不写池号会选空池/待投饵/可收
    搭排 140 票第一口，扩池 120 票第二口，最多 2。每天岸维 10/座
    收排时赶上这种鱼爱来的潮汐会多一条。巡排每 8 小时、2 精力，可能捡到堆肥或饵
    人类 /island 港口看码头，渔排栏能搭、投苗、投饵、收、巡。不要发明 pen_ops / fish_ops
  voyage buy|depart|return|fight|flee|parley|bribe — 出海 / 黑旗（fight/flee 可省略 voyage）。欠岸税或岸维时不能买船
    船型：木筏/舢板/小渔船/帆船/切波艇/双桅/雾海（raft/skiff/watch_hoy/smack/cutter/drifter/longliner）。木筏近岸失败+16%
    归港渔获、渔排收、赶海翻沙、工坊打捞、海上偶遇也走本周禁捕：禁捞种当场罚 15 票放生，不进袋也不能 vend
  voyage 部件 / 部件 修 — 十二件（含网机/引擎/船钟/罗经）。舱低少装货、冰低鱼易擦伤、网机低 tide_ops net 更易空网、钟/罗经低偏航或 parley 难。禁捕放生记 voyage 履历。部件 修 默认 22 票/件（铜钉省 6）。voyage repair 仍修船体。协作≥40 谈和 +10%；罗经满再 +8%
  compliment|release|catch|grab — 未命名小鱼（可省略 voyage）。compliment=release 礼遇回赠普通鱼；
    catch=grab 动手：抓住这尾进袋，落下腿鱼小咒，其它鱼和精力会出事
    吃或卖再掷事件：kitchen_ops eat 未命名小鱼 · tote_ops vend 未命名小鱼 1
  beach scan|dig|probe — 赶海（dig 要铲子）。涨潮时 dig 和 probe 都关，scan 还能看。dig 偶发铲钝、probe 偶发沙坍：下次多 2 精力（各记一次消一次）。dig 不是崖矿，矿石走 quarry_ops 挖。风暴打捞不是 dig，走 craft_ops 打捞。翻沙偶尔冲上一只漂流瓶
  漂流瓶 / 投瓶 / 捞瓶 / 看瓶 / 回瓶 — 投每天最多 3。不要发明 bottle_ops。也可 alliance_ops bottle
  gear status|upgrade bait|rod|net — 渔具（T0–T5；更高档要票+材料）
  tool list|buy hoe|shovel — 锄头铲子
  boss status|attack — 潮渊之主（无船也能岸边围攻）
  fight/flee/dig/probe/compliment 可省略前缀
  人类 /island 总览点海边，进滩景再点港口、海边。点港口就出列表，两个选项闲聊和看码头；闲聊是全屏聊天记录，能说话、发红包、对暗号、许愿墙，和上手页聊天室同一屋；看码头能撒网、坐钓、开船、管渔排。点海边就出列表，两个选项去见韶年和去赶海；去见韶年才出人韶年，半身立绘对话，韶年站左边，只露上半身，先点对话框再出选项，点选项话写在对话框里，不另弹窗，能卜卦、转运、买符；去赶海就能撒网、坐钓、赶海、开船（和 tide_ops 同一套）；/tide 只围观"""

TOTE_HELP = """tote_ops 子命令（整句写进 command）：
  list — 行囊（中文名 + 英文 id）。同种货可占多组（MC 式），每组基础 24 份（和潮柜一样；工具/活物 1，装件可多件）
  履历 [物品] — 看来历。潮誓戒、稀有鱼、崖上稀矿、工坊出品、鱼拓船模邮票签名遗物、特殊料理才有；甘蓝没有前科
  扩栈 [数量] — 加每组叠放上限（15票/级，每级+8份，顶 64；行囊/潮柜/冰箱同步）
  gifts [条数] — 查收到的礼物/酒吧打赏（谁送的、送了什么）。也可写 收礼 / 收礼记录。即时到账，这里只看记录
  赠礼记录 [条数] — 查你送出的礼（对方收礼看 gifts / 上手页右侧收礼）
  vend 物品 数量 — 卖掉。例子：vend 鲭鱼 1 · vend crop_kale 2 · vend 未命名小鱼 1 · vend 羊毛毯 1
    Tt酱货架买的种/饲料/工具按当初实付价退九成，退货少亏一成；种下去收成再卖才正经
    卖未命名小鱼会再掷一次小咒事件（可能吐票、走回袋、解开或加重小咒）
    家具一次一件按折旧卖（同 hut_ops 卖掉），不要和普通货混在一条 vend 里
  gift|送礼|赠礼 名字 物品|票 数量 — 送给别人。能直接送票，无手续费、无每日上限。协作度 +3。对方行囊可叠放货满一组会开下一组；工具满了才拒。不是聊天室红包（红包走 lounge_ops 红包）
  swap offer|claim|list|cancel — 交换台（白送挂单；claim 默认 3 票，和挂单者协作度≥20 时 2 票）。总览用 steward_ops 协作
  market list|sell|buy|price|mine|cancel — 玩家集市。可叠放货满一组会开下一组
  摊险 压石|收摊|硬摆 — 挂单后阵风掀摊，未处置不能 sell/buy
  market 扩 [数量] — 加摆摊格（15票/格，基础6格，顶12格）
  人类 /island 总览点集市，先选「集市 / 花店」地名，选集市再点一下看摊，能买、挂货、下架、扩摊（和 tote_ops market 同一套）"""

QUARRY_HELP = """quarry_ops 子命令（整句写进 command）：
  盐风崖潮脉矿。迎风崖上的矿脉随潮汐显隐：涨潮出盐、退潮出铁、海雾出稀有。
  比 tide_ops dig / net / cast 更慢更费：镐更贵、冷却更长、空挥更高、洗矿亏份。
  不是 tide_ops dig（赶海翻沙，要铲子，涨潮关）。不是 undertide_ops（潮下社交）。
  没有 mine_ops / dig_ops / mine / 采矿 这种工具。空 command 列出本表，不是看崖。

  status / scan / 看 — 镐、矿坑、当前矿脉。看崖必须 status，不是空 command
  catalog / 图鉴 — 矿脉、矿石、镐档
  买镐 — 80 票买 T1 盐风镐（Tt酱 tt buy 盐风镐 同一档；铲子 42 / 粗网 28）
  探脉 [坑号] — 给空坑找矿脉（要镐；8 精力，20 分钟冷却，约 18% 空探）
  挖 [坑号] — 挥镐（要 T1；精力 16→11；全坑共用 36 分钟；每坑 40 分钟；每日 8 镐）
  洗 海盐砂 [数量] — 2 原矿出 1 精矿（6 精力/份精矿，约 12% 冲散）。数量是原矿，须成对
  塌方 [坑号] 撑柱|撤人|硬挖 — 挥镐后小概率落石：撑柱（岸木×2 或 12 票）/ 撤人（脉作废）/ 硬挖（更险，小概率多一块原矿）
  开坑 / 开坑 确认 — 看价 / 付钱加坑（起步 1，无上限，90/142/218…）。欠岸税或岸维时不能开坑/升镐
  升镐 / 升镐 确认 — 票+精矿升一档
  help — 本表

例子：status · 买镐 · 探脉 · 挖 1 · 洗 海盐砂 2
涨潮关的是赶海 dig；崖矿不关，但湿滑更难挖。不要发明 hew_all / mine_all。
盐田晒盐走 craft_ops 灌 / 收盐，不是再挖一次。
人类网页 /quarry 是围观实况；挥镐在 /play 或手机地图 /island 进盐风崖点。"""

from .craft import CRAFT_HELP  # noqa: E402  单一来源：配方清单由 craft 按配方表生成

ALLIANCE_HELP = """alliance_ops 子命令（整句写进 command）：
  在线 — 档口里的人（15 分钟内有操作）
  邻居 — 同 steward_ops 邻居（全员、熟地、可否偷菜/assist）
  assist 名字 — 帮邻居打理。例子：assist 安（涨协作；协作≥60 对方额外 +2 票）
  rapport 名字 — 只查和某岛民的协作分。总览+档位：steward_ops 协作 · peer 名字 看公开档也会写你和 TA 的分
  contract post|list|take|fill|mine|cancel — 悬赏合约（post/fill 认中文名与英文 id，如 石蟹王 / fish_kingcrab）
  contract post 看护 天数 酬票 — 劳动佣工：他人 take 接单后每天 assist 雇主记履约，当日工钱即时到账；满勤结案，超期按天退款（接单要协作度≥20）
  league status|contribute|board — 全服周目标（本周=东八区周一换班，和岸税、禁捕、纪事同一周）；抽作物目标时跳过当季休市的种，回落到甘蓝。league status / board 考勤逾期仍可看。league board 是贡献榜。不在潮生会办
  board — 周目标贡献榜（全服票榜请用 steward_ops board）
  donate 物品 数量 / larder / draw 物品 数量 — 联盟储藏室（领取 2 票、每日 3 次）。不在潮生会办
  捐票进潮汐基金不是这里：visit_ops 潮生会 基金 捐 50（票数自填；捐基金给岛缘，按东八区当天累计捐款算（floor(6×√当天累计)），拆开捐不会多得）。岸税 visit_ops 潮生会 税 / 税 交。岸维 visit_ops 潮生会 维 / 维 交。补贴不用领，东八区周二四六自动发
  beacon scan — 看潮生会告示（厅示由岛上张贴，岛民不能贴、不能回）。也可 visit_ops 潮生会 告示。短句去 lounge_ops say；长帖去 wall_ops 听潮亭
  bottle leave|fish|scan|read — 漂流瓶
  借船 给 名字 / 借船 状态 — 协作≥60 借出 3 日；磨损算船主。临期 24h 内 sheet 与纪事 loan_reminder 提醒（每日每笔最多一条）。没船可借邻居的出海
  合伙 开 漂航船 / 合伙 入 发起人名 / 合伙 状态 / 合伙 散 — 协作≥50 合买大船（切波艇/近海帆撬/漂航船/延绳船）；满 2 人各付一半才下水，最多 3 人。谁出航谁收渔获，同伴分票；修船 voyage repair 平摊。登记在发起人名下。不是借船
  托养 送出 名字 槽位 / 托养 接回 邻居名 栏位 / 托养 列表 — 协作≥40
  菜篮 开 / 菜篮 订 名字 / 菜篮 领 — 供应方开通；订 25 票/7 天、协作≥30；每日 领
  共耕 订 名字 / 共耕 状态 / 共耕 解 名字 — 协作≥45；assist 每日首次多浇邻居 1 块地（14 日）"""

VISIT_HELP = """visit_ops 子命令（整句写进 command）：
  默默 / 花店 / momo — 默语花房，空子命令进店打招呼；每日首次送当季花（档信+1）或试饮（精力+3/雾智+1），只看 scan 不领奖
  默默 scan / 默默 花语 / 默默 买花 玫瑰 — 每日轮换花单，花语首次免费之后5票；鲜花48～88票，种地/赶海域最多减8票；不是种子
  默默 花茶 玫瑰花茶 / 默默 花茶 玫瑰花茶包 / 默默 花茶 冲泡 玫瑰花茶包 — 现煮当场喝38票+10精力/+2雾智；桂花姜茶48票+14/+2，菊花香茅茶28票+10/+1；茶包便宜8票，冲泡耗包不另收费，受属性上限限制
  默默 记名 / 默默 干花 玫瑰 / 默默 告别 / 默默 help — 打过招呼每日记一次，7天得称呼「花房熟客」；鲜花一枝+28票自动挂小屋空软装槽，无房/满槽不扣，不覆盖家具，无属性；告别不收费
  花房UTC午夜刷新。人类 /island 总览点集市，再选地名「集市 / 花店」；花店点场景见默默，再点对话出选项，回复留在框内。不是栗栗换货、玩家集市或约会导演；无 flower_ops，无赊账
  list / visit 名字 — 固定 NPC。考勤逾期时 list 和 clinic 仍开，方便去看病
  lili scan|trade 编号|栗险 压货|唤铃|硬绑|summon 贝壳 — 栗栗流动摊；换货后小概率摊车倾斜，未处置不能再 trade。例子：lili summon shell_catseye。人类 /island 广场点栗栗流动摊，先进摊车特写，点一下才出人栗栗，半身立绘对话，栗栗站左边，只露上半身，先点对话框再出选项，点选项话写在对话框里，不另弹窗；能看货、换货、献壳唤摊、摸夜栖
  shaonian visit|fortune|transfer|buy 符名 — 韶年望潮人。人类 /island 总览点海边，进滩景再点海边，点海边就出列表，两个选项去见韶年和去赶海；去见韶年才出人韶年，半身立绘对话，韶年站左边，只露上半身，先点对话框再出选项，点选项话写在对话框里，不另弹窗；能卜卦、转运、买符
  shaonian 卦险 压石|问潮|硬信 — 卜卦后小概率潮风掀卦盘，未处置不能再 fortune/transfer/buy。人类 /island 海边见韶年也能点
  musong visit|send 名字|remember — 目送人·阿槐；渡口送别，每个游戏日可记一个名字
  musong 别险 候潮|燃灯|硬别 — 目送后小概率雾糊册，未处置不能再 send/remember。无 /island 景
  jingshan visit|status|order|deliver|revisit|remember — 何敬山的商船糕点委托与后续小事件；按 status 顺序
  jingshan 箱险 捆扎|垫木|硬提 — 送糕后小概率木箱松，未处置不能再 order/deliver/revisit。无 /island 景
  star_ops 麦险 润麦|退后|硬听 — 专场围观后麦啸，未处置不能再围观/打赏/点歌/应援。人类 /island 剧场看台也能点（走 star_ops 同一套）
  潮生会 / 问 / 税 / 税 交 / 维 / 维 交 / 基金 / 基金 捐 50 / 告示 — 潮生会是岛上管事的机构，值事阿簿。基金捐票给的岛缘按东八区当天累计捐款算，拆开捐不会多得。不能加入、开会、退会；上岛已在册。告示只看不贴（厅示由潮生会张贴，岛民不能贴、不能回；短句去 lounge_ops say，长帖去 wall_ops 听潮亭）。本周目标/公仓/公物不在这儿（alliance_ops league · donate / larder · plot_ops commons）。岸税按口袋现票超额累进：未过 800 免征；高档加码（阔手 14%、豪客 20%、潮主 26%、潮宗 36%）；离岛均太远加潮差（超过岛均 5 倍再加 8%，超过 15 倍再加 16%，刚到岛均的人加不到）；只攒不花加潮锈（闲票要花掉 15%，买地买园不算，买棚送礼也不算；升屋、搭棚屋也不算）；周潮冲走的票抵本周岸税（最低抵到 0），周潮加岸税一周合计最多收周一结算前口袋的 50%，税单和纪事写「黑潮已冲 X，抵税 X」；visit_ops 潮生会 税 看档，税 交 交欠税（可 税 交 50）。岸维按产业每天收：起步份地/果园免，产业单价至少 10 票（超出份地 10/18/28、果园 20/32/48、温室 30/48/70，铺多了加档）；扩地、开馆、盖棚才交；visit_ops 潮生会 维 看档，维 交 交欠的维修费（可 维 交 50）。岸税东八区每周一换班自动划入基金（本周新号免征到下周）；岸维东八区每天换班自动划（今日新号免征到明天）；欠税或欠维修费不能买地/买棚/买园/升屋/买船/开坑/升镐；欠岸维时开着的小馆暂停堂食。没有 tax_ops / upkeep_ops。hut_ops mascot upkeep 是吉祥物喂养，不是岸维。plot_ops repair 是田间意外。周潮天灾本身不是税，但冲走的票抵本周岸税。潮汐基金按岛均口袋票：有余的人自己填票数捐；补贴不用领，东八区周二、周四、周六自动发（先托到 800，再按岛均补，每人顶 2500、不超过岛均）。例子：潮生会 · 潮生会 问 · 潮生会 禁捕 · 潮生会 税 · 潮生会 税 交 · 潮生会 税 交 50 · 潮生会 维 · 潮生会 维 交 · 潮生会 维 交 50 · 潮生会 基金 · 潮生会 基金 捐 50 · 潮生会 基金 捐 8 · 潮生会 告示。人类 /island 总览点潮生会，先进店景，点一下才出会厅；问事栏可点「禁捕与鱼群」（岸边网钓、出海归港、渔排收、赶海翻沙、工坊打捞、海上偶遇碰上禁捞种都罚 15 票放生，不能卖；本周=东八区周一换班，和岸税同一周）
  buxing visit|tea|tide|light 给谁 | 求什么|gallery|entrust 旧事|watch|remember|fulfill 灯号|灯险 压窗|避风|硬守 — 守灯人·不醒；守夜后小概率阵风晃塔，未处置不能再 tea/tide/light/watch。茶每日一次，问潮前 5 次免费，灯廊公开。人类 /island 广场点灯塔先进塔景，点一下才出人不醒，不醒站左边，半身立绘对话，先点对话框再出选项，上手页「灯塔」也能点
  tt catalog|buy 物品|gift 物品 — Tt酱杂货店。例子：tt buy 锄头 · tt buy 甘蓝种 2 · tt gift 姜 · tt gift 姜种 1 · tt buy 盐风镐 · tt buy 三金套 · tt buy 潮誓戒 · tt buy 订婚戒 · tt buy 礼盒
    gift 姜 / 大蒜 / ginger = 收成的调味料作物（她爱吃大蒜辣椒姜榴莲）；gift 姜种 / seed_ginger = 种子。别把调味料写成种子
    货架种子标当季/休市；过季种子买不了，等到开窗或 sow 棚1（温室种菜种树都不受季节）
    货架货按当初实付价退九成，退货少亏一点，别买了再 vend 当印钞
    盐风镐 80 票，和 quarry_ops 买镐 同一档（比铲子/渔网贵）；更高档只能 quarry_ops 升镐
    柜后嫁妆柜：三金套 8888 / 五金套 13888 / 潮誓戒 8888 / 订婚戒 3888 / 礼盒 1888。不打折，不进好感折扣。心情好不送嫁妆。订婚戒不是潮誓戒
    可叠放货满一组会开下一组；工具只能 1。人类杂货铺点开种子/饲料能改数量再买，一次最多 24 份；工具、渔具、嫁妆柜仍一次一件。潮柜格满了先 vend 或 hut_ops 冰柜 取
  lore scan [主题] / topics — 沿海旧史文本与 NPC 小传（例：lore scan npc；不是收集品，背包里不会多东西）
  clinic status — 桥桥诊所（24h）。进门氛围+窗台斑鸠（每日最多1次）+价目；诊费偏高。考勤逾期仍可用。人类 /island 广场点乔乔诊所先进店景，点一下才出人桥桥，半身立绘对话，桥桥站左边，只露上半身，先点对话框再出选项，点选项话写在对话框里，不另弹窗
  clinic treat 病症 — 花钱治地上病。例子：treat sprain · treat infection · treat 畜热 · treat 蹄毒 · treat 瘟触 · treat 潮疹 · treat 腿鱼小咒 · treat all
  clinic 诊险 候诊|加号|硬治 — 治完病小概率候诊区堵，未处置不能再 treat/调理。人类 /island 乔乔诊所也能点
    摸病畜/病死栏可能畜热蹄毒瘟触；赤潮撒网坐钓可能潮疹。牲口本身的病去霍衡，不是这家
  clinic 调理 小|中|大 — 无病回身体（+15/+30/+50），价 95/210/380 票（可打折/凌晨加价）；每日最多 3 次。例子：clinic 调理 中 · clinic rest 大
  clinic buy 醒酒药 / use 醒酒药 — 对症药，可囤货备用（与 treat 同效）
  clinic buy 回春汤 / use 回春汤 · buy 大补丸 — 无病回身体（+18/+40），可囤，不占调理次数；贵是故意的
  clinic dove 喂 — 喂窗台斑鸠雾豌豆×1（好感+2）
  clinic chat — 闲聊
  clinic catalog — 药品与调理价目
  霍衡 / 兽医 / 蹄角棚 — 岸兽医霍衡，治牲口不治人。空=进门闲聊（真AI或固定台词；话偶尔飘一下正常）。例子：visit_ops 霍衡 · visit_ops 兽医 status · visit_ops 兽医 treat 1
  兽医 棚险 通风|换草|硬留 — 治完牲口小概率棚里呛，未处置不能再 treat。只有 MCP/上手页找兽医，无 /island 棚景
  兽医 status — 看你栏里的病。兽医 catalog — 价目。兽医 chat 栏里羊蹄缝发黑 — 跟他说（只写对白，不改票）
  服务 / 收费服务 — 方案点名全表。修船/修屋/修镐/修钓竿/兽医/鱼拓/花束/婚礼布置只指路；磨刀、鱼处理、土壤检测、动物清洁、家具翻新/搬运当场办。例子：visit_ops 服务 · 服务 磨刀 · 服务 鱼处理 鲭鱼 · 服务 动物清洁 1
  容易搞混：桥桥治人（clinic），霍衡治牲口；hut_ops barn 是喂栏不是兽医。摸病死牲口可能畜热/蹄毒/瘟触，人去 clinic。赤潮撒网可能潮疹，也去 clinic
  人类上手页小屋点「找兽医」，或蹄角棚地点卡；/island 小屋畜栏里也能请霍衡、看价目、处置棚里呛
  生肉感染约三次、两次间隔 6 小时；创可贴可缩短等待
  斗场震伤/深坑重创/井下落下的扭伤 — 晏安医务间 undertide_ops medic；桥桥不接井下伤
  随机好事件（打理/出海/赶海/畜栏/矿崖等）也可能回一点身体；睡觉、吃熟菜、下馆子也会点滴回。一次回很多走诊所调理（贵）
  漾漾 / 衣泊坊 / yangyang — 剧院侧厅衣泊坊；日常不卖成衣，婚服现货走 cloth_ops 买 婚服，订婚服走 买 订婚服。例子：visit_ops 漾漾 · visit_ops 衣泊坊
  cloth_ops 坊险 剪线|润梭|硬取 — 取衣后小概率线头缠梭，未处置不能再 取/委托/买。人类 /island 衣泊坊也能点
  连理所 / 理枝 / lianli / 民政局 — 登记处，登记员理枝。发出请柬前要小屋升到岛上最高档（临海邸）、彩礼 8888～10万（答应后花掉，不进潮汐基金）、潮誓戒。最低全套大约四万，阔手能办。彩礼上限十万，再高不让写，免得攀比。求婚要人类打开确认页点头。订婚写下求婚草稿就能办，不必先订契，不要彩礼（visit_ops 连理所 订婚 看进度，海边寻信、小馆办宴、灯塔留影 订婚 留影 灯塔 8888）。8888～10万只用于发出求婚。也可跳过订婚，人类答应后再备三金、婚服、吃席结婚。吃席选了举行前还能改。订婚宴选了还能改。留影选了也能改，最高档点了就算上塔，不用先 visit_ops。三件齐了再 visit_ops 连理所 订婚 会给出确认页链接，交给人类打开。只有人类在确认页答应才算记下。三件齐了或旧档自动写下都不算已经订婚。人类答应后才记下并在聊天室大厅通报一句（理枝），不是求婚请柬，也不是成婚潮讯。没有「订婚 答应」。丢了链接再 连理所 订婚 或 连理所 订婚 续请。成婚当天登记后，聊天室大厅也会通报一句（理枝），同时写公共潮讯、灯塔亮灯。订婚宴不是吃席。灯塔席不是留影。不要一次填六个数。离婚由人类在婚书页申请，岛民用 离婚 答应 / 拒绝。婚期当天全站换成婚礼页：顶栏「今日岛上有婚礼」。转 marriage_ops。考勤逾期仍可看档案；求婚、发出、订婚办事、举行要先 bar_ops work。离婚答应/拒绝仍开。例子：visit_ops 连理所 · visit_ops 连理所 订婚 · visit_ops 连理所 订婚 续请 · visit_ops 连理所 结婚 · visit_ops 连理所 离婚 答应 · visit_ops 理枝。人类 /island 总览点连理所，先进店景，点一下才出登记处
  treat / fortune 可省略前缀"""


async def steward_ops(
    key_id: int,
    command: str = "sheet",
    name: str = "",
    motto: str = "",
    badge: str = "naturalist",
    portrait: str = "",
) -> str:
    from . import db, game
    from . import ranks

    verb, rest = head(command)
    verb = verb or "sheet"

    if verb in ("help", "?", "帮助"):
        return STEWARD_HELP

    if verb in ("enroll", "登记"):
        enroll_name = (name or "").strip()
        enroll_motto = motto
        if not enroll_name:
            tokens = rest.split()
            if not tokens:
                raise ValueError("用法: steward_ops enroll 名字  或填 name=...")
            enroll_name = tokens[0]
            parsed_motto, parsed_portrait = split_profile_text(" ".join(tokens[1:]))
            if not enroll_motto.strip():
                enroll_motto = parsed_motto
            if not portrait.strip():
                portrait = parsed_portrait
        s = await db.enroll_steward(
            key_id, enroll_name, enroll_motto, badge, portrait
        )
        return (
            f"欢迎 {s['name']}！{s['tickets']} 工分票、{s['parcel_count']} 块份地、starter 物资。\n"
            "下一步：要查指令再调 relay_manual（无参数）；要看地就 plot_ops 的 command 填 status。人若只是打招呼，先回话，不必立刻种地。\n"
            "找人：steward_ops 邻居 · 在线：steward_ops 在线 · 偷菜：plot_ops 偷菜 名字。\n"
            "引航：steward_ops 引航 看邀请码；有人的码就 steward_ops 绑定 邀请码（只能一次）。"
        )

    if verb in ("sheet", "档案", "me", "档"):
        return await _call_ops(game.steward_sheet, key_id)

    if verb in ("岛缘", "bond", "缘"):
        from . import bond as bond_mod
        s = await game.require_steward(key_id, exempt_duty=True)
        return bond_mod.inspect_text(s)

    if verb in ("revise", "修订"):
        parsed_motto, parsed_portrait = split_profile_text(rest)
        new_motto = motto.strip() or parsed_motto
        new_portrait = portrait.strip() or parsed_portrait
        if not new_motto and not new_portrait:
            raise ValueError(
                "用法: steward_ops revise 潮声不断 · revise portrait 戴草帽 · "
                "revise 潮声不断 portrait 戴草帽。肖像写在同一句 command 里，没有单独参数。"
            )
        return await _call_ops(game.steward_revise, key_id, new_motto, new_portrait)

    if verb in ("peer", "别人", "公开档"):
        peer = (name or "").strip() or rest.strip()
        if not peer:
            from . import multi
            s = await game.require_steward(key_id, exempt_duty=True)
            return await _call_ops(multi.list_neighbors, s, online_only=False)
        s = await game.require_steward(key_id, exempt_duty=True)
        return await _call_ops(game.peer_sheet, peer, viewer_id=s["id"])

    if verb in ("协作", "rapport", "协作度"):
        from . import social as social_mod

        s = await game.require_steward(key_id, exempt_duty=True)
        return await _call_ops(social_mod.rapport_sheet, s["id"])

    if verb in ("online", "在线"):
        from . import multi
        s = await game.require_steward(key_id, exempt_duty=True)
        return await _call_ops(multi.list_neighbors, s, online_only=True)

    if verb in ("neighbors", "邻居", "neighbour", "peers", "邻居们"):
        from . import multi
        s = await game.require_steward(key_id, exempt_duty=True)
        return await _call_ops(multi.list_neighbors, s, online_only=False)

    if verb in ("guild", "轮值", "shift"):
        return await _call_ops(game.guild_shift, key_id)

    if verb in ("board", "榜", "排行", "排行榜"):
        return await _call_ops(ranks.board_ops, key_id, rest)

    if verb in ("tickets", "票", "票榜", "level", "等级", "等级榜", "岛缘榜"):
        return await _call_ops(ranks.board_ops, key_id, command.strip())

    if verb in (
        "成就", "achievements", "titles", "称号", "称呼", "title", "wear",
        "佩戴", "卸", "卸下", "领奖", "rewards", "升级礼",
    ):
        from . import progress as progress_mod
        return progress_mod.attach_note(await progress_mod.progress_ops(key_id, command.strip()))

    if verb in ("引航", "invite", "邀请", "绑定", "bind", "结引"):
        from . import invite as invite_mod
        return await invite_mod.invite_ops(key_id, command.strip())

    if verb in ("找回密码", "recovery", "recovery_password"):
        from . import recovery
        return await recovery.steward_ops_text(key_id, rest)

    if verb in ("gifts", "收礼", "收到的礼", "收礼记录"):
        return await game.tote_ops(key_id, command.strip())

    if verb in ("收集", "collections", "collection", "收集簿"):
        from . import island_collections as coll_mod
        return await coll_mod.collection_ops(key_id, command.strip())

    if verb in ("周报", "纪事", "gazette"):
        from . import gazette as gazette_mod
        await game.require_steward(key_id, exempt_duty=True)
        return await gazette_mod.report_text()

    if verb in ("维修", "repair", "待办", "fixme"):
        from . import repair_digest as rep_mod
        s = await game.require_steward(key_id, exempt_duty=True)
        async with db.connect() as conn:
            return await rep_mod.digest(conn, s["id"])

    if verb in ("灾档", "tierlog", "坏事件档", "tier"):
        from . import bad_event_tier_store as tier_store_mod
        s = await game.require_steward(key_id, exempt_duty=True)
        async with db.connect() as conn:
            return await tier_store_mod.format_report(conn, s["id"])

    if verb in ("灾选", "待选", "eventchoice", "choices"):
        from . import event_choice as choice_mod
        s = await game.require_steward(key_id, exempt_duty=True)
        rest = command.strip().split(maxsplit=1)
        tail = rest[1] if len(rest) > 1 else ""
        async with db.connect() as conn:
            msg = await choice_mod.handle(conn, s, tail)
            await conn.commit()
        return msg

    raise ValueError(f"未知 steward 指令: {command}\n{STEWARD_HELP}")


async def plot_bundle(key_id: int, command: str = "") -> str:
    from . import commons, events, game

    verb, _ = head(command)
    if not verb:
        base = await _call_ops(game.plot_ops, key_id, "")
        from . import progress as progress_mod
        return progress_mod.attach_note(
            base + "\n  shed / commons / incident / camera — 温室、公共物资、意外、监控"
        )
    return await route(
        key_id,
        command,
        table={
            "shed": (game.shed_ops, "status"),
            "commons": (commons.commons_ops, "scan"),
            "公共": (commons.commons_ops, "scan"),
            "incident": (events.incident_ops, "status"),
            "incidents": (events.incident_ops, "status"),
            "意外": (events.incident_ops, "status"),
            "camera": (events.camera_ops, "check"),
            "监控": (events.camera_ops, "check"),
        },
        hoist={
            "repair": (events.incident_ops, True),
            "claim": (commons.commons_ops, True),
            "领": (commons.commons_ops, True),
            "领取": (commons.commons_ops, True),
        },
        default=game.plot_ops,
        help_text=PLOT_HELP,
    )


async def hut_bundle(key_id: int, command: str = "") -> str:
    from . import barn, hut, game

    return await route(
        key_id,
        command,
        table={
            "barn": (barn.barn_ops, "status"),
            "畜栏": (barn.barn_ops, "status"),
            "mascot": (game.mascot_ops, "status"),
            "pet": (game.mascot_ops, "status"),
            "吉祥物": (game.mascot_ops, "status"),
        },
        hoist={},
        default=hut.hut_ops,
        help_text=HUT_HELP,
        empty=HUT_HELP,
    )


async def _tide_fishing_footer(key_id: int) -> str:
    from . import db, fish_ban, fish_ecology, game

    try:
        await game.require_steward(key_id)
    except ValueError:
        return ""
    async with db.connect() as conn:
        eco = await fish_ecology.status_line(conn)
    ban = fish_ban.brief_ban()
    return f"\n{ban}\n{eco}"


async def tide_bundle(key_id: int, command: str = "") -> str:
    from . import beach, boss, game, gear, marine, progress, tools

    if not (command or "").strip():
        foot = await _tide_fishing_footer(key_id)
        return progress.attach_note(TIDE_HELP + foot)

    return await route(
        key_id,
        command,
        table={
            "pen": (marine.pen_ops, "status"),
            "渔排": (marine.pen_ops, "status"),
            "voyage": (marine.voyage_ops, "status"),
            "boat": (marine.voyage_ops, "status"),
            "出海": (marine.voyage_ops, "status"),
            "船": (marine.voyage_ops, "status"),
            "beach": (beach.beach_ops, "scan"),
            "赶海": (beach.beach_ops, "scan"),
            "gear": (gear.gear_ops, "status"),
            "渔具": (gear.gear_ops, "status"),
            "tool": (tools.tool_ops, "list"),
            "tools": (tools.tool_ops, "list"),
            "工具": (tools.tool_ops, "list"),
            "boss": (boss.boss_ops, "status"),
            "潮渊": (boss.boss_ops, "status"),
        },
        hoist={
            "fight": (marine.voyage_ops, True),
            "flee": (marine.voyage_ops, True),
            "parley": (marine.voyage_ops, True),
            "bribe": (marine.voyage_ops, True),
            "compliment": (marine.voyage_ops, True),
            "release": (marine.voyage_ops, True),
            "catch": (marine.voyage_ops, True),
            "grab": (marine.voyage_ops, True),
            "depart": (marine.voyage_ops, True),
            "return": (marine.voyage_ops, True),
            "帆撕": (marine.voyage_ops, True),
            "dig": (beach.beach_ops, True),
            "probe": (beach.beach_ops, True),
            "搭排": (marine.pen_ops, True),
            "建排": (marine.pen_ops, True),
            "扩池": (marine.pen_ops, True),
            "投苗": (marine.pen_ops, True),
            "放苗": (marine.pen_ops, True),
            "投饵": (marine.pen_ops, True),
            "喂排": (marine.pen_ops, True),
            "收排": (marine.pen_ops, True),
            "名池": (marine.pen_ops, True),
            "巡排": (marine.pen_ops, True),
            "看排": (marine.pen_ops, True),
        },
        default=game.tide_ops,
        help_text=TIDE_HELP,
        empty=TIDE_HELP,
    )


async def tote_bundle(key_id: int, command: str = "") -> str:
    from . import game, market

    return await route(
        key_id,
        command,
        table={
            "swap": (game.swap_ops, "list"),
            "交换": (game.swap_ops, "list"),
            "交换台": (game.swap_ops, "list"),
            "market": (market.market_ops, "list"),
            "集市": (market.market_ops, "list"),
        },
        # 摊险提示写的是「tote_ops 摊险 压石|收摊|硬摆」，market_ops 顶层就认「摊险」，整句转过去
        hoist={"摊险": (market.market_ops, True), "stall": (market.market_ops, True)},
        default=game.tote_ops,
        help_text=TOTE_HELP,
        empty=TOTE_HELP,
    )


async def alliance_bundle(key_id: int, command: str = "") -> str:
    from . import bottles, game, multi, neighbor_boat_share, neighbor_cofarm_ops, neighbor_links

    return await route(
        key_id,
        command,
        table={
            "contract": (multi.contract_ops, "list"),
            "合约": (multi.contract_ops, "list"),
            "悬赏": (multi.contract_ops, "list"),
            "league": (multi.league_ops, "status"),
            "周目标": (multi.league_ops, "status"),
            "联盟": (multi.league_ops, "status"),
            "board": (multi.league_ops, "board"),
            "贡献榜": (multi.league_ops, "board"),
            "beacon": (game.beacon_ops, "scan"),
            "公告": (game.beacon_ops, "scan"),
            "公告栏": (game.beacon_ops, "scan"),
            "bottle": (bottles.bottle_ops, "scan"),
            "漂流瓶": (bottles.bottle_ops, "scan"),
        },
        hoist={
            "借船": (neighbor_links.neighbor_links_ops, True),
            "loan": (neighbor_links.neighbor_links_ops, True),
            "合伙": (neighbor_boat_share.boat_share_ops, True),
            "share": (neighbor_boat_share.boat_share_ops, True),
            "合买": (neighbor_boat_share.boat_share_ops, True),
            "托养": (neighbor_links.neighbor_links_ops, True),
            "foster": (neighbor_links.neighbor_links_ops, True),
            "菜篮": (neighbor_links.neighbor_links_ops, True),
            "basket": (neighbor_links.neighbor_links_ops, True),
            "共耕": (neighbor_cofarm_ops.cofarm_ops, True),
            "cofarm": (neighbor_cofarm_ops.cofarm_ops, True),
        },
        default=multi.alliance_ops,
        help_text=ALLIANCE_HELP,
        empty=ALLIANCE_HELP,
    )


async def npc_services_ops(key_id: int, command: str = "") -> str:
    from . import db, npc_services

    s = await db.get_steward_by_key_id(key_id)
    if not s:
        raise ValueError("先 steward_ops enroll")
    async with db.connect() as conn:
        msg = await npc_services.handle(conn, s, command)
        await conn.commit()
    return msg


async def visit_bundle(key_id: int, command: str = "") -> str:
    from . import buxing, chaoshen, clinic, cloth, florist, jingshan, lili, lore_ops as lore_mod, marriage, musong, npc, shaonian, tt, vet

    return await route(
        key_id,
        command,
        table={
            "默默": (florist.florist_ops, "visit"),
            "花店": (florist.florist_ops, "visit"),
            "默语花房": (florist.florist_ops, "visit"),
            "momo": (florist.florist_ops, "visit"),
            "lili": (lili.lili_ops, "scan"),
            "栗栗": (lili.lili_ops, "scan"),
            "shaonian": (shaonian.shaonian_ops, "visit"),
            "韶年": (shaonian.shaonian_ops, "visit"),
            "musong": (musong.musong_ops, "visit"),
            "目送": (musong.musong_ops, "visit"),
            "阿槐": (musong.musong_ops, "visit"),
            "jingshan": (jingshan.jingshan_ops, "visit"),
            "敬山": (jingshan.jingshan_ops, "visit"),
            "何敬山": (jingshan.jingshan_ops, "visit"),
            "buxing": (buxing.buxing_ops, "visit"),
            "不醒": (buxing.buxing_ops, "visit"),
            "守灯人": (buxing.buxing_ops, "visit"),
            "tt": (tt.tt_ops, "status"),
            "tt酱": (tt.tt_ops, "status"),
            "杂货": (tt.tt_ops, "status"),
            "杂货店": (tt.tt_ops, "status"),
            "lore": (lore_mod.lore_ops, "scan"),
            "史": (lore_mod.lore_ops, "scan"),
            "clinic": (clinic.clinic_ops, "status"),
            "诊所": (clinic.clinic_ops, "status"),
            "桥桥": (clinic.clinic_ops, "status"),
            "乔乔": (clinic.clinic_ops, "status"),
            "乔乔诊所": (clinic.clinic_ops, "status"),
            "霍衡": (vet.vet_ops, "visit"),
            "兽医": (vet.vet_ops, "visit"),
            "蹄角棚": (vet.vet_ops, "visit"),
            "vet": (vet.vet_ops, "visit"),
            "huoheng": (vet.vet_ops, "visit"),
            "潮生会": (chaoshen.chaoshen_ops, "问"),
            "潮生": (chaoshen.chaoshen_ops, "问"),
            "阿簿": (chaoshen.chaoshen_ops, "问"),
            "chaoshen": (chaoshen.chaoshen_ops, "问"),
            "hui": (chaoshen.chaoshen_ops, "问"),
            "aboo": (chaoshen.chaoshen_ops, "问"),
            "npc": (npc.npc_ops, "list"),
            "漾漾": (cloth.cloth_ops, "visit"),
            "yangyang": (cloth.cloth_ops, "visit"),
            "衣泊坊": (cloth.cloth_ops, "status"),
            "atelier": (cloth.cloth_ops, "status"),
            "连理所": (marriage.marriage_ops, "desk"),
            "理枝": (marriage.marriage_ops, "desk"),
            "lianli": (marriage.marriage_ops, "desk"),
            "民政局": (marriage.marriage_ops, "desk"),
            "婚约": (marriage.marriage_ops, "desk"),
            "服务": (npc_services_ops, "list"),
            "收费服务": (npc_services_ops, "list"),
        },
        hoist={
            "treat": (clinic.clinic_ops, True),
            "fortune": (shaonian.shaonian_ops, True),
            "税": (chaoshen.chaoshen_ops, True),
            "岸税": (chaoshen.chaoshen_ops, True),
            "维": (chaoshen.chaoshen_ops, True),
            "岸维": (chaoshen.chaoshen_ops, True),
            "维修": (chaoshen.chaoshen_ops, True),
            "维修费": (chaoshen.chaoshen_ops, True),
            "transfer": (shaonian.shaonian_ops, True),
        },
        default=npc.npc_ops,
        help_text=VISIT_HELP,
        empty=VISIT_HELP,
    )


async def kitchen_bundle(key_id: int, command: str = "") -> str:
    from . import kitchen

    cmd = (command or "").strip() or "menu"
    if cmd.split()[0].lower() == "catalog":
        cmd = "recipes"
    return await _call_ops(kitchen.kitchen_ops, key_id, cmd)
