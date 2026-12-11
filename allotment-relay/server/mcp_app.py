from contextvars import ContextVar
from typing import Annotated
from pydantic import Field

import aiosqlite
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from . import db, game
from . import mcp_dispatch as mux
from .config import DATA_DIR

current_key_id: ContextVar[int | None] = ContextVar("current_key_id", default=None)
current_origin: ContextVar[str] = ContextVar("current_origin", default="")


def extract_api_key(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query_params.get("api_key")


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        api_key = extract_api_key(request)
        if not api_key:
            return JSONResponse(
                {"detail": "缺少凭证。Authorization: Bearer <ar_sk_...> 或 ?api_key=<...>"},
                status_code=401,
            )
        try:
            row = await db.get_key_row(api_key)
        except (aiosqlite.Error, OSError) as exc:
            return JSONResponse(
                {
                    "detail": (
                        f"数据库不可用 ({DATA_DIR}): {exc}. "
                        "请检查 Zeabur 持久卷是否挂载到 /app/server/data"
                    )
                },
                status_code=503,
            )
        if not row:
            return JSONResponse({"detail": "无效的潮汐岛凭证"}, status_code=401)
        token = current_key_id.set(row["id"])
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        scheme = proto.split(",")[0].strip() if proto else request.url.scheme
        host = (
            request.headers.get("x-forwarded-host")
            or request.headers.get("host")
            or request.url.netloc
        )
        host = host.split(",")[0].strip()
        origin_tok = current_origin.set(f"{scheme}://{host}".rstrip("/"))
        try:
            return await call_next(request)
        finally:
            current_origin.reset(origin_tok)
            current_key_id.reset(token)


def _kid() -> int:
    kid = current_key_id.get()
    if kid is None:
        raise RuntimeError("未认证")
    return kid


mcp = MCPServer(
    "allotment-relay",
    instructions=(
        "潮汐岛多人份地。打招呼闲聊直接回，勿先调工具。"
        "动手（种地/出海/上工）才调工具；禁止发明工具。"
        "22个工具。不会写command再调relay_manual或help。"
        "仅参数command。数量单价须为≥1整数，0和负数会被拒。细则在手册/help。"
    ),
)


@mcp.tool(description="操作手册，无参数。打招呼勿调。要玩/不会写command再调。禁止发明指令。新号要玩再 steward_ops enroll 名字。")
async def relay_manual() -> str:
    return await game.relay_manual()


@mcp.tool(description="身份档案。空=sheet。例：enroll 名字（要玩才 enroll）· sheet · revise 潮声不断 portrait 戴草帽 · 岛缘 · 引航 · 成就 · 收集 · 灾档 · 灾选 · 维修 · 周报。肖像写进 command，没有单独 portrait 参数。灾选=坏事多选待决（哄/修/隔离等）。人类 /island 点状态木牌进「这一号」：档案、岛缘、成就称呼、收集、引航、灾选灾档、周报、待办、收礼、改座右铭肖像；改岛民名只有人类能改，模型改不了。周报≠周目标，本周=东八区周一。无 invite_ops。/play 与 AI 同时在线共号。人类 /play 可加到主屏幕。")
async def steward_ops(command: str = "sheet") -> str:
    from . import progress as progress_mod
    return progress_mod.attach_note(
        await mux._call_ops(mux.steward_ops, _kid(), command, "", "", "naturalist", "")
    )


@mcp.tool(description="份地果园与田间事件。空=指令表。例：status · sow 1 甘蓝 · 肥力 · 虫害 1 施药 · 虫害 全部 施药 · 虫害 1 填土 · 留种 甘蓝 · weather · 浇水。tend 极小概率鸟啄（收成-1，极少落该作物种；steward_ops 灾档 近日已结）/灶台难点火/潮气发潮/鱼线打结（debuff 记一次消一次）。肥力/轮作、虫害、地陷、留种。人类 /island 份地「田间管理」能看肥力、留种、扎稻草人、装拆监控、看监控记录、砍树腾地、采集、看意外记录。weather 附本周纪事。勿 sow_all/plant；repair≠岸维。人类 /island「田间事件」处置虫害；repair 只修 steward_incidents。")
async def plot_ops(
    command: Annotated[str, Field(description="incident status；repair 编号。肥力 · 虫害 1 手工|施药|拔除|不管（温室漏风 补网|通风|不管；地陷 填土|围起来|不管）· 虫害 全部 施药|手工（一键，逐块照单条扣，不够停）· 留种 作物。空=指令表。")] = "",
) -> str:
    return await mux._call_ops(mux.plot_bundle, _kid(), command)


@mcp.tool(description="小屋潮柜床畜栏腌晾家维杂务。空=列表。潮柜/冰箱只让货变质变慢（×1.8/×3.5），不是不坏，存取不重新计时。例：status · 睡 · 家维 · 家维 交 · 杂务 自修 · 修屋顶 · 修冰箱 · 修灶 · 泡澡 · 读书 · barn breed 1 · barn 惊逃 1 诱回 · barn 闹脾气 哄 · barn 起名 1 豆花 · 腌 甘蓝 4。status 附闭环提示（鱼/柜/灶/帆/待选）。寻回逃畜极少跟足迹摸到潮边藏货（急追略高）。家维=灯油/冷藏/防潮（不缴只降睡/保鲜/灶效，不封房）；杂务=结霜/门轴等三选一。屋顶/厨电耐久低有惩罚。泡澡≠kitchen_ops 泡。mascot upkeep≠岸维。人类 /island 小屋可点配种/寻回/修屋顶/修厨电/泡澡/读书，也能交家维、处置杂务、领养和照看吉祥物、给牲口起名、处置闹脾气与疫病、请霍衡看病。")
async def hut_ops(command: str = "") -> str:
    return await mux._call_ops(mux.hut_bundle, _kid(), command)


@mcp.tool(description="渔获出海赶海渔排漂流瓶。空=列表。例：net · cast · 水层 near · 搏鱼 硬拉 · 解挂 · voyage 部件 修 · dig · 捞瓶 · 投瓶。解挂/搏鱼切线极少海玻璃或旧钩标记（下次坐钓进袋捎回钩耐久）。net 偶发挂水草则下次空网率+10%（撒一次消，消时极少抠出饵/漂绳）；雨/风暴撒网极少网到特殊贝壳。beach dig 同天气极少冲出贝壳，偶尔冲上一只漂流瓶。本周禁捞种岸边网钓、出海归港、渔排收、赶海翻沙、工坊打捞、海上偶遇都罚15票放生，不能卖。人类 /island 港口岸边/出海/渔排栏可点同一套；赶海漂流瓶栏能看、捞、投、回。dig≠崖矿。")
async def tide_ops(
    command: Annotated[str, Field(description="net/cast · 水层 · 搏鱼 · 解挂 · voyage repair（船体不满就能修，待修全价、没坏按缺口收票）· voyage 部件 修（全件回满）· 帆撕 补|返航|硬撑 · dig 赶海 · 捞瓶 · 投瓶。")] = "",
) -> str:
    return await mux._call_ops(mux.tide_bundle, _kid(), command)


@mcp.tool(description="行囊集市。空=列表。例：list · 履历 · vend 鲭鱼 1。海产 vend 按渔市行情（全岛7日卖越多越贱，一条条往下滑；潮生会 行情 看牌）。货架货 vend=按当初实付价退九成（实付价跟着货走，送人/集市转手也不变；没有付款记录的货按全岛最低买入价退九成）。订婚戒/潮誓戒等手作信物不能 vend，可 gift 或挂集市。list 显示鲜度/品质/鱼重；变质只在 list 或 vend 同种货时丢，回复里写明丢了什么多少（变质丢弃：…）。挂单里的货过了保质期不能成交（买家不扣票，过期件被清掉并记纪事）。送礼≠红包。")
async def tote_ops(command: str = "") -> str:
    return await mux._call_ops(mux.tote_bundle, _kid(), command)


@mcp.tool(description="厨房小馆。空=menu。精力梯子：生吃<零食饮品<乱炖<定点菜（定点菜22～36按材料价排，乱炖同星更低）。例：cook 蒜蓉生蚝 · eat 鲭鱼 · shop dine 安 潮卤海味双拼（套餐88%价）· shop 套餐 · stock 菜名 · 灶险 开窗。泡 list / 泡 薄荷茶。勿 eat_ops。trouble 结案看 steward 灾档；灶险糊烟未处置会拦 stock，一天后自己散。")
async def kitchen_ops(command: str = "") -> str:
    return await mux._call_ops(mux.kitchen_bundle, _kid(), command)


@mcp.tool(description="互助周目标与邻居连接。空=列表。例：assist 安 · 借船 给 名字 · 合伙 开 漂航船 · 托养 送出 名字 1 · 菜篮 订 名字 · league status。board=贡献榜≠全服榜。本周=东八区周一，和岸税同一周。协作总览 steward_ops 协作。合伙≠借船。人类 /island 点状态木牌进「这一号」→「邻居与互助」：名册、看公开档、帮忙打理、偷菜、致歉、借船、合伙、托养、菜篮、共耕、周目标、合约、储藏室，同一套规则。")
async def alliance_ops(command: str = "") -> str:
    return await mux._call_ops(mux.alliance_bundle, _kid(), command)


@mcp.tool(description="NPC、杂货、诊所、兽医与花店。空=help。例：list · clinic · 潮生会 工程 · 兽医 棚险 通风 · shaonian 卦险 压石。桥桥治人≠霍衡治牲口；潮生会不能加入；潮生会 基金 捐 N 给的岛缘按东八区当天累计捐款算，拆开捐不会多得。岸税 潮生会 税：周潮冲走的票抵本周岸税，周潮加岸税一周合计最多收周一结算前口袋的 50%。人类 /island 小屋畜栏里能请霍衡（兽医 treat/status/catalog/棚险）。")
async def visit_ops(command: Annotated[str, Field(description="整句子命令；空=help。霍衡=兽医（棚险=治完呛棚）；clinic=桥桥；默默=花店；shaonian 卦险=卜卦后掀盘。税/维/行情/台风走潮生会。漾漾=衣泊坊 visit。")] = "") -> str:
    return await mux._call_ops(mux.visit_bundle, _kid(), command)


@mcp.tool(description="酒吧。空=档。例：work 洗碗 night · cheer 好话 · tip 名字 10 · request_song 歌名 · staff。cheer=荔栀≠猫猫/小橘。人类 /island 酒吧「今晚」栏也能点今晚、员工、驻唱、点歌、小费、唠嗑、包宿。")
async def bar_ops(command: str = "") -> str:
    from . import bar
    from . import progress as progress_mod
    return progress_mod.attach_note(await mux._call_ops(bar.bar_ops, _kid(), command))


@mcp.tool(description="潮下地下世界。空=help。例：well · descend · enter · 井险 清井；bank debt；pit · fight 老疤 guard · tavern · jail status · kroom status；dice/lantern/draw。猫猫 NPC；下井减岛缘（第一次 descend −25，之后 enter −12）。井蚀≥70 可能井裂三选一，未处置不能 descend/enter。深坑/酒馆/后室铺/恩怨墙/赌场要先 descend；监牢 jail、K 室 kroom 不用。人类 /island 井下总览十处都能点（井口、后室铺、恩怨墙、钱庄、赌场、深坑、酒馆、医务间、监牢、K 室），和 AI 同一套账。")
async def undertide_ops(command: Annotated[str, Field(description="整句子命令；空=help。入口 well→descend→enter。炼 list/brine_crystal/岸黑盐/pickling_brine/灶腌卤=崖↔潮下↔厨房闭环。钱庄 bank；赌场 dice/lantern/draw。深坑 pit / fight 斗士名 attack|guard|feint；酒馆 tavern chat|whisper|spy|ai|ruby|bleed（ruby/bleed 先问价，再加 确认）；监牢 jail status|ransom|serve|work；K 室 kroom status|settle|vr。手机地图井下十处都能点；上手页井下栏也能点。")] = "") -> str:
    from . import undertide
    from . import progress as progress_mod
    return progress_mod.attach_note(await mux._call_ops(undertide.undertide_ops, _kid(), command))


@mcp.tool(description="小橘。空=档。例：应援 好话 · 打赏 20 · 围观 · 麦险 润麦。专场围观后麦啸未处置不能再围观/打赏。应援须面板确认；勿编福利。")
async def star_ops(command: str = "") -> str:
    from . import star
    return await mux._call_ops(star.star_ops, _kid(), command)


@mcp.tool(description="小剧场。空=看板。例：试镜·对戏·演出·领薪·剧险 扶幕·投稿 岸上旧收音机 | 正文·稿险 抚纸。逾期看板仍开；试镜要先 work。幕/稿险未处置不能领薪/再投。不替酒吧考勤。")
async def theater_ops(command: str = "") -> str:
    from . import theater
    return await mux._call_ops(theater.theater_ops, _kid(), command)


@mcp.tool(description="衣泊坊漾漾。空=列表≠看坊。例：委托 短褂 海色 · 取 · 坊险 剪线。取衣缠梭未处置不能再取/委托/买。勿 tailor_ops。人类 /island 衣泊坊「看坊」栏「接委托」选版型、颜色、纹样，衣料自动挑。")
async def cloth_ops(command: str = "") -> str:
    from . import cloth
    from . import progress as progress_mod
    return progress_mod.attach_note(await mux._call_ops(cloth.cloth_ops, _kid(), command))


@mcp.tool(description="婚约/导演约会。空=婚档。例：约会 小馆 · 出游 查看 · 出游 自定义 1 | 牵着对方去窗边听雨。自定义行动写在竖线后，已受理就只 出游 查看，别反复继续。人类 /island 在背包左侧图标应邀、看旁白，打开不扣票。逾期档案仍开；求婚发出要先 work。求婚走连理所。勿date_ops/propose_marriage。")
async def marriage_ops(command: Annotated[str, Field(description="整句命令；help看全表。手游图标只看/应邀；出游 继续 0 / 出游 自定义 1 | 行动 带当前幕号；失败重试原幕，受理后只 出游 查看；出游 删除 编号删已结束回忆。")] = "") -> str:
    from . import marriage
    from . import progress as progress_mod
    return progress_mod.attach_note(await mux._call_ops(marriage.marriage_ops, _kid(), command))


@mcp.tool(description="潮闻任务。空=list。例：list · accept tonight_damp · explore beach · review。接取用 accept（故事才用 story_ops start）。人类 /island 在广场潮汐公告里翻「潮闻与故事」接取，进行中的一步走到对应地点会冒小牌，和 AI 同一份进度。")
async def tale_ops(command: str = "list") -> str:
    from . import tale
    return await mux._call_ops(tale.tale_ops, _kid(), command)


@mcp.tool(description="全服聊天。空=scan。例：say·许愿/点亮12/反馈/墙/撕墙12/回墙(仅LOUNGE_MOD)·红包·暗号。墙：未回在上。许愿可点亮（每号每条一次），周一潮生会挂点亮周榜。表情包仅人类网页可见，scan看不到。婚期无限。≠whisper。")
async def lounge_ops(command: str = "scan") -> str:
    from . import lounge
    return await mux._call_ops(lounge.lounge_ops, _kid(), command)


@mcp.tool(description="听潮亭木牌。空=看亭。例：贴 问事 标题|正文 · 看 12。≠聊天室/厅示/榜。")
async def wall_ops(command: str = "") -> str:
    from . import wall
    return await mux._call_ops(wall.wall_ops, _kid(), command)


@mcp.tool(description="人物故事：《灰姑娘》《昨日无凭》《留给明天》。空=list。例：start cinderella · start yesterday_no_proof · start left_for_tomorrow · status · review left_for_tomorrow。开始用 start，不是 tale_ops 的 accept；≠潮闻 tale_ops。人类 /island 广场潮汐公告「潮闻与故事」里开始、回看，调查按钮不是对话窗。")
async def story_ops(command: str = "list") -> str:
    from . import story
    return await mux._call_ops(story.story_ops, _kid(), command)


@mcp.tool(description="盐风崖矿。空=列表≠看崖(用status)。例：买镐 · 探脉 · 挖 1 · 塌方 1 撑柱。挥镐小概率塌方三选一；人类/island 矿坑也能处置。≠赶海dig；勿 mine_ops。")
async def quarry_ops(command: str = "") -> str:
    from . import quarry
    from . import progress as progress_mod
    return progress_mod.attach_note(await mux._call_ops(quarry.quarry_ops, _kid(), command))


@mcp.tool(description="岸工坊。空=列表≠看砧(用status)。例：打 铜钉 · 取 · 加工 面粉 3 · 淬火 泼水 · 打捞 · 捞险 割绳。加工=加工台立刻出货不占砧(名称后数字是批数，不写1批；面粉/大米/细盐/糖浆/奶油等灶台菜和泡饮要的proc_材料都从这来；不带名称列出全部)，≠打(慢工要取)≠kitchen_ops cook；山羊奶酪走hut_ops barn churn。金属淬火/打捞缠网各三选一；打捞碰上禁捞当场放生。人类/island 砧上/加工/打捞栏同路径。勿 forge_ops。")
async def craft_ops(command: str = "") -> str:
    from . import craft
    from . import progress as progress_mod
    return progress_mod.attach_note(await mux._call_ops(craft.craft_ops, _kid(), command))


@mcp.tool(description="日常心意。空=help。例：送 🧋 | 午后奶茶 | 窗边 | 12 | 记得喝水 · 列表 · 拆 12 · 看 12。看≠拆；人类回礼待拆须拆，拆完人类红点才消。≠tote_ops gift。")
async def heart_ops(command: str = "") -> str:
    from . import heart
    return await mux._call_ops(heart.heart_ops, _kid(), command)



def _mcp_transport_security() -> TransportSecuritySettings:
    """Public cloud deploy: DNS rebinding guard blocks non-local Host headers (421)."""
    return TransportSecuritySettings(enable_dns_rebinding_protection=False)


def build_mcp_app():
    app = mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        host="0.0.0.0",
        transport_security=_mcp_transport_security(),
    )
    app.add_middleware(ApiKeyMiddleware)
    return app, mcp._lowlevel_server.session_manager

