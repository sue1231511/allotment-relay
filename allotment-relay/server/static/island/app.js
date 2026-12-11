import { api, loadKey } from "./api.js?v=mod-unify1";
import { openFarmEvents, closeFarmEvents } from "./ui/farm-events.js?v=farm-events3";
import { renderMarketHub } from "./scenes/market-hub.js?v=flowers1";
import { renderFlorist } from "./scenes/florist.js?v=flowers1";
import { mountDates, dateSceneChanged, resetDates } from "./ui/companion-date.js?v=date-forget1";
import { mountHearts, resetHearts, heartsPlaying } from "./ui/heart-gifts.js?v=hearts4";
import {
  applySnapshot,
  duesBlocked,
  landSnap,
  plotByToken,
  plotToken,
  ripeYard,
  thirstyYard,
  yardPlots,
  state,
  hutScene,
  tickGrow,
  tickQuarry,
  tickWorkshop,
} from "./store.js?v=island-modulefix2";
import { renderHud } from "./hud.js?v=dual-panels1";
import { renderMap } from "./map.js?v=hotspot-fix1";
import { renderHome, renderYards, syncHomeChrome } from "./scenes/home.js?v=home1";
import { renderShore, renderShoreYard, renderPortHub, renderBeachHub } from "./scenes/shore.js?v=island-modulefix2";
import { renderPlaza } from "./scenes/plaza.js?v=island-modulefix2";
import { renderPlace } from "./scenes/place.js?v=island-modulefix2";
import { hideClimateSheet, showClimateSheet } from "./ui/climate.js?v=story1";
import { openStories, resetStories } from "./ui/stories.js?v=story1";
import { mountStoryHook } from "./ui/story-hook.js?v=story1";
import { openProfile } from "./ui/profile.js?v=home1";
import { openField } from "./ui/field.js?v=home1";
import { hidePanel } from "./ui/panel.js?v=story1";
import { startEmojiSvg } from "./ui/emoji-svg.js?v=icons1";
import { renderHut } from "./scenes/hut.js?v=fridge-expiry1";
import { renderShop } from "./scenes/shop.js?v=tt-sprite1";
import { renderLili } from "./scenes/lili.js?v=island-modulefix2";
import { renderClinic } from "./scenes/clinic.js?v=island-modulefix2";
import { renderShaonian } from "./scenes/shaonian.js?v=island-modulefix2";
import { renderWorkshop } from "./scenes/workshop.js?v=workshop-process1";
import { renderQuarry } from "./scenes/quarry.js?v=quarry-collapse1";
import { renderBar } from "./scenes/bar.js?v=misc1";
import { renderTheater } from "./scenes/theater.js?v=island-modulefix2";
import { renderWriters } from "./scenes/writers.js?v=island-modulefix2";
import { renderAtelier } from "./scenes/atelier.js?v=misc1";
import { renderHall } from "./scenes/hall.js?v=island-modulefix2";
import { renderEatery } from "./scenes/eatery.js?v=island-modulefix2";
import { renderMarket } from "./scenes/market.js?v=island-modulefix2";
import { renderTing } from "./scenes/ting.js?v=island-modulefix2";
import { renderHui } from "./scenes/hui.js?v=island-modulefix2";
import { renderLianli } from "./scenes/lianli.js?v=island-modulefix2";
import { renderUndertide } from "./scenes/undertide.js?v=undertide-desks2";
let lighthouseMod = null;
async function lighthouseScene() {
  if (!lighthouseMod) lighthouseMod = await import("./scenes/lighthouse.js?v=island-modulefix2");
  return lighthouseMod;
}
import { renderBag } from "./ui/bag.js?v=island-modulefix2";
import { setBackChip, setBagChip } from "./ui/back-map.js?v=dual-panels1";
import { hidePlantPanel, renderPlantPanel } from "./ui/plant-panel.js?v=island-modulefix2";
import { popOut } from "./ui/pop.js?v=island-modulefix2";
import { bgmMuted, playBgm, setBgmMuted, startIslandBgm, stopBgm } from "./ui/bgm.js?v=undertide-bgm1";
import { careActs, hideModal, showActSheet, showBuySheet, showCareSheet, showCheerSheet, showExpandSheet, showEvent, showFormSheet, showHintSheet, showPickSheet, showVendSheet, toast } from "./ui/modal.js?v=mod-unify1";

const sceneEl = () => document.getElementById("island-scene");
const sheetEl = () => document.getElementById("island-sheet");
const plantEl = () => document.getElementById("island-plant");
const LIVE_SCENES = ["home", "yards", "hut"];
let growTimer = 0;
let workshopTimer = 0;
let quarryTimer = 0;
let bgmStartTimer = 0;

function paintBgmChip(on) {
  const btn = document.getElementById("island-bgm-chip");
  if (!btn) return;
  if (!on) {
    btn.hidden = true;
    return;
  }
  btn.hidden = false;
  btn.removeAttribute("hidden");
  const off = bgmMuted();
  btn.classList.toggle("is-muted", off);
  btn.setAttribute("aria-pressed", off ? "true" : "false");
  btn.setAttribute("aria-label", off ? "打开背景乐" : "关掉背景乐");
  const img = btn.querySelector("img");
  if (!img) return;
  const next = off
    ? (img.getAttribute("data-play") || "")
    : (img.getAttribute("data-pause") || img.getAttribute("data-src") || "");
  if (!next) return;
  img.setAttribute("data-src", next);
  if (img.getAttribute("src") !== next) img.src = next;
}

function bindBgmChip() {
  const btn = document.getElementById("island-bgm-chip");
  if (!btn || btn._bgmBound) return;
  btn._bgmBound = true;
  btn.addEventListener("click", (ev) => {
    ev.stopPropagation();
    setBgmMuted(!bgmMuted());
    paintBgmChip(true);
  });
}

function showPlay() {
  if (window.__islandBoot && typeof window.__islandBoot.showPlay === "function") {
    window.__islandBoot.showPlay();
  } else {
    document.body.classList.add("is-playing");
    const root = document.getElementById("island-root");
    if (root) root.classList.add("is-playing");
    document.getElementById("island-gate").classList.add("island-hidden");
    const stage = document.getElementById("island-stage");
    stage.classList.remove("island-hidden");
    stage.hidden = false;
    const dock = document.getElementById("island-dock");
    if (dock) dock.hidden = true;
    setBagChip(false);
  }
  paintBgmChip(true);
  heartsPlaying();
  clearTimeout(bgmStartTimer);
  // 首屏场景图先走，避免 6MB 音乐和移动网络抢带宽。
  bgmStartTimer = setTimeout(startIslandBgm, 900);
}

function showGate() {
  closeFarmEvents();
  hidePanel();
  resetStories();
  mountStoryHook("map", { enrolled: false });
  resetDates();
  resetHearts();
  state.florist = null;
  state.floristMeet = false;
  floristRetry = null;
  clearTimeout(bgmStartTimer);
  stopBgm();
  paintBgmChip(false);
  document.body.classList.remove("is-yards");
  if (window.__islandBoot && typeof window.__islandBoot.showGate === "function") {
    window.__islandBoot.showGate();
    return;
  }
  document.body.classList.remove("is-playing");
  const root = document.getElementById("island-root");
  if (root) root.classList.remove("is-playing");
  document.getElementById("island-gate").classList.remove("island-hidden");
  document.getElementById("island-stage").hidden = true;
  const dock = document.getElementById("island-dock");
  if (dock) dock.hidden = true;
  setBagChip(false);
  setBackChip(false);
}

function showBootVeil(text, withProgress = false) {
  if (window.__islandBoot && typeof window.__islandBoot.showVeil === "function") {
    window.__islandBoot.showVeil(text, withProgress);
  }
}

function hideBootVeil() {
  if (window.__islandBoot && typeof window.__islandBoot.hideVeil === "function") {
    window.__islandBoot.hideVeil();
  }
}

async function waitScenePics(root) {
  if (window.__islandBoot && typeof window.__islandBoot.waitPics === "function") {
    await window.__islandBoot.waitPics(root);
  }
}

function warmScenesLater() {
  const kick = () => {
    if (window.__islandBoot && typeof window.__islandBoot.warmScenesInBackground === "function") {
      window.__islandBoot.warmScenesInBackground();
    }
  };
  if (typeof requestIdleCallback === "function") requestIdleCallback(kick, { timeout: 1800 });
  else setTimeout(kick, 400);
}

let enterGen = 0;

async function bootFromServer() {
  showBootVeil("正在进入…");
  const pending = [api.me()];
  if (window.__islandBoot && typeof window.__islandBoot.preloadMap === "function") {
    pending.push(window.__islandBoot.preloadMap());
  } else if (window.__islandBoot && typeof window.__islandBoot.preload === "function") {
    pending.push(window.__islandBoot.preload());
  }
  const pair = await Promise.all(pending);
  applySnapshot(pair[0]);
  renderHud();
  showPlay();
  await enterScene(state.scene);
  warmScenesLater();
}

async function enterScene(name, opts) {
  const quiet = !!(opts && opts.quiet);
  if (name === "home") name = "yards";
  if (!quiet || name !== "yards") closeFarmEvents();
  let datePlace = name;
  const gen = quiet ? enterGen : ++enterGen;
  if (!quiet) {
    showBootVeil("正在进入…");
  }
  state.scene = name;
  playBgm(name === "undertide" ? "undertide" : "island");
  state.tab = "map";
  markDock("");
  hideSheet({ instant: true });
  if (name !== "port") hideIslandLounge();
  if (name !== "yards") {
    closePlant();
    hideModal();
  }
  const root = sceneEl();
  if (!root) {
    if (!quiet && gen === enterGen) hideBootVeil();
    toast("地图画布还没准备好。");
    return;
  }
  const bar = document.getElementById("island-actionbar");
  if (bar) bar.hidden = name === "map" || name === "yards";
  setYardsChrome(name === "yards");
  setBagChip(name !== "map" && name !== "undertide");
  setBackChip(name !== "map", () => enterScene(state.backTo || "map"), {
    showStats: name !== "yards" && name !== "undertide",
  });
  mountStoryHook(name);
  try {
    if (name === "yards") {
      stopWorkshopTick();
      stopQuarryTick();
      if (!quiet) state.yardsShelf = false;
      renderYards(root, {
        onTapPlot: tapPlot,
        onTapGrass: tapGrass,
        onCareBatch: careBatch,
        onSwitchYard: switchYard,
        onOpenField: () => openField(),
        onOpenEvents: wrap => openFarmEvents(wrap, data => {
          applySnapshot(data);
          renderHud();
          syncHomeChrome();
        }),
      });
      startGrowTick();
      if (state.plantOpen) openPlant();
    } else if (name === "undertide") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "map";
      renderUndertide(root, {
        onDetailChange: (isDetail, returnToUndertide) => {
          setBagChip(isDetail);
          setBackChip(true, isDetail ? returnToUndertide : () => enterScene("map"), { showStats: isDetail });
          if (isDetail) renderHud();
        },
      });
    } else if (name === "shore") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "map";
      setBackChip(true, () => enterScene("map"));
      renderShoreYard(root, {
        onOpen: (go) => {
          state.backTo = "shore";
          enterScene(go);
        },
      });
    } else if (name === "port") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "shore";
      state.portShelf = false;
      state.portPeek = true;
      state.portChatOpen = false;
      if (state.portTab === "chat") state.portTab = "cast";
      hideIslandLounge();
      await openPort(root);
    } else if (name === "beach") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "shore";
      state.shoreShelf = false;
      state.shaonianMeet = false;
      state.beachPeek = true;
      await openBeach(root);
    } else if (name === "plaza") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "map";
      setBackChip(true, () => enterScene("map"));
      renderPlaza(root, {
        onOpen: (go) => {
          if (go === "notice") {
            openClimateSheet();
            return;
          }
          state.backTo = "plaza";
          enterScene(go);
        },
      });
    } else if (name === "shop") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.shopShelf = false;
      await openShop(root);
    } else if (name === "lili") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.liliMeet = false;
      await openLili(root);
    } else if (name === "clinic") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.clinicMeet = false;
      await openClinic(root);
    } else if (name === "workshop") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.workshopShelf = false;
      await openWorkshop(root);
      startWorkshopTick();
    } else if (name === "quarry") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.quarryShelf = false;
      await openQuarry(root);
      startQuarryTick();
    } else if (name === "bar") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.barShelf = false;
      await openBar(root);
    } else if (name === "theater") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "map";
      setBackChip(true, () => enterScene("map"));
      renderTheater(root, {
        onOpen: (go) => {
          state.backTo = "theater";
          enterScene(go);
        },
      });
    } else if (name === "writers") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.writersShelf = false;
      await openWriters(root);
    } else if (name === "atelier") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.atelierShelf = false;
      await openAtelier(root);
    } else if (name === "hall") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.hallShelf = false;
      state.hallMeet = false;
      await openHall(root);
    } else if (name === "eatery") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.eateryShelf = false;
      await openEatery(root);
    } else if (name === "market") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "map";
      setBackChip(true, () => enterScene("map"));
      renderMarketHub(root, { onOpen: (place) => {
        state.backTo = "market";
        enterScene(place);
      } });
    } else if (name === "florist") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "market";
      setBackChip(true, () => enterScene("market"));
      state.floristMeet = false;
      await openFlorist();
    } else if (name === "market_stalls") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "market";
      setBackChip(true, () => enterScene("market"));
      state.marketShelf = false;
      await openMarket(root);
    } else if (name === "ting") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.tingShelf = false;
      await openTing(root);
    } else if (name === "hui") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.huiShelf = false;
      await openHui(root);
    } else if (name === "lianli") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.lianliShelf = false;
      await openLianli(root);
    } else if (name === "lighthouse") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.lighthouseMeet = false;
      await openLighthouse(root);
    } else if (name === "hut") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.hutShelf = false;
      await openHut();
    } else if (name === "notice") {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.scene = "plaza";
      state.backTo = "map";
      setBackChip(true, () => enterScene("map"));
      renderPlaza(root, {
        onOpen: (go) => {
          if (go === "notice") {
            openClimateSheet();
            return;
          }
          state.backTo = "plaza";
          enterScene(go);
        },
      });
      await openClimateSheet();
    } else if (PLACE_TITLES[name]) {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      renderPlaceScene(name);
    } else {
      stopGrowTick();
      stopWorkshopTick();
      stopQuarryTick();
      state.backTo = "map";
      renderMap(root, {
        onOpen: (go) => {
          state.backTo = "map";
          enterScene(go);
        },
      });
    }
  } catch (err) {
    toast(err.message || "这处场景没能打开。");
    datePlace = "map";
    state.backTo = "map";
    renderMap(root, {
      onOpen: (go) => {
        state.backTo = "map";
        enterScene(go);
      },
    });
  } finally {
    if (!quiet && gen === enterGen) {
      try {
        await waitScenePics(root);
      } catch {
        /* 单张底图超时也揭幕，避免卡死 */
      }
    }
    if (!quiet && gen === enterGen) hideBootVeil();
    if (!quiet && gen === enterGen) dateSceneChanged(datePlace);
  }
}

const PLACE_TITLES = {
  hut: "岸畔小屋",
  bar: "潮汐酒吧",
  theater: "潮汐剧场",
  writers: "编剧社",
  atelier: "衣泊坊",
  hall: "剧场看台",
  eatery: "岸畔小馆",
  market: "集市",
  market_stalls: "集市摊位",
  florist: "默语花房",
  ting: "听潮亭",
  lianli: "连理所",
  hui: "潮生会",
  workshop: "岸工坊",
  quarry: "盐风崖",
  shop: "杂货铺",
  lili: "栗栗流动摊",
  clinic: "乔乔诊所",
  lighthouse: "灯塔",
  notice: "潮汐公告",
};

function isIslandScene(name) {
  return name === "map" || name === "yards" || name === "home" || name === "undertide" || name === "shore"
    || name === "port" || name === "beach" || name === "plaza"
    || Boolean(PLACE_TITLES[name]);
}

function renderPlaceScene(name) {
  renderPlace(sceneEl(), { id: name, title: PLACE_TITLES[name] || name });
}

function closeClimate() {
  const sheet = sheetEl();
  if (sheet && sheet.classList.contains("is-climate")) {
    hideClimateSheet(sheet);
  }
  if (state.tab === "climate") state.tab = "map";
}

async function openClimateSheet() {
  const sheet = sheetEl();
  if (state.tab === "climate" && sheet && !sheet.hidden && sheet.classList.contains("is-climate")) {
    closeClimate();
    return;
  }
  try {
    const data = await api.world();
    applySnapshot(data);
    renderHud();
  } catch {
    /* 木牌用上次读到的海况 */
  }
  state.tab = "climate";
  showClimateSheet(sheet, {
    onClose: closeClimate,
    onStories: () => {
      closeClimate();
      openStories();
    },
  });
}

function paintHut(listTop = 0) {
  renderHut(sceneEl(), {
    onBuild: tapBuildHut,
    onAct: tapHut,
    onSwitchTab: (tab) => {
      state.hutTab = tab || "home";
      hideModal();
      paintHut(0);
    },
    onOpenShelf: () => {
      state.hutShelf = true;
      paintHut(0);
    },
    onCloseShelf: () => {
      state.hutShelf = false;
      hideModal();
      paintHut();
    },
    listTop,
  });
}

function tapBuildHut() {
  const info = hutScene();
  if (info.built) return;
  showActSheet({
    title: "搭棚屋",
    body: `还没买房，棚屋场景还锁着。搭好才看得见。要 ${info.cost} 票。`,
    confirm: "确认搭",
    onConfirm: () => act(() => api.buildHut()),
  });
}

async function openHut() {
  try {
    const data = await api.hut();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "屋门还没开。");
  }
  const tabs = (state.hut && state.hut.tabs) || [];
  if (!tabs.some((row) => row.key === state.hutTab)) {
    state.hutTab = (tabs[0] && tabs[0].key) || "home";
  }
  paintHut();
}

function hutRow(kind, target, id) {
  const shop = state.hut || {};
  const items = shop.items || {};
  for (const key of Object.keys(items)) {
    const hit = (items[key] || []).find((row) => row.id === id || (row.kind === kind && String(row.target) === String(target)));
    if (hit) return hit;
  }
  return null;
}

function tapHut(kind, target, id) {
  const row = hutRow(kind, target, id) || {};
  if (kind === "look") {
    lookHut(row);
    return;
  }
  if (kind === "quota") {
    showHintSheet({
      title: row.name || "灶",
      body: row.detail || row.note || "定点菜每天 10 次，乱炖每天 24 次。",
    });
    return;
  }
  if (kind === "cook_mix") {
    const ings = String(target || "").trim().split(/\s+/).filter(Boolean);
    if (ings.length < 2 || ings.length > 5) {
      showHintSheet({
        title: "乱炖",
        body: row.detail || "点 2～5 样材料再下锅。活物、工具、熟菜、衣料不能下锅。",
      });
      return;
    }
    showActSheet({
      title: "乱炖下锅",
      body: `材料：${ings.join("、")}。和定点菜不是同一次数。`,
      confirm: "煮",
      onConfirm: () => runHut("cook", ings.join(" ")),
    });
    return;
  }
  if (!row.can) {
    showHintSheet({
      title: row.name || "小屋",
      body: row.detail || row.note || "这会儿还不行。",
    });
    return;
  }
  if (kind === "barn_name" || kind === "mascot_adopt") {
    const isBarn = kind === "barn_name";
    showFormSheet({
      title: row.name || (isBarn ? "起名" : "领养吉祥物"),
      body: row.detail || row.note || "",
      fields: [{ id: "name", label: "名字", placeholder: isBarn ? "豆花" : "咕咕", max: isBarn ? 12 : 20, empty: "先写下名字。" }],
      confirm: row.price || "确认",
      onConfirm: (vals) => runHut(kind, `${row.target || target || ""}|${vals.name.replace(/\s+/g, "")}`),
    });
    return;
  }
  if (kind === "put" || kind === "take" || kind === "compost_put" || kind === "compost_take" || kind === "barn_churn" || kind === "expand" || kind === "pickle" || kind === "dry") {
    const have = Number(row.qty) || 0;
    if (have > 1 || kind === "expand") {
      showFormSheet({
        title: row.name || "小屋",
        body: row.detail || row.note || "",
        fields: [
          { id: "qty", label: "份数", placeholder: have ? String(have) : "1", max: 4, empty: "先写下份数。" },
        ],
        confirm: row.price || "确认",
        onConfirm: (vals) => {
          const raw = String(row.target || target || "").trim();
          const base = /^\d+$/.test(raw) ? "" : raw.replace(/\s+\d+$/, "");
          runHut(kind, `${base} ${vals.qty}`.trim());
        },
      });
      return;
    }
  }
  showActSheet({
    title: row.name || "小屋",
    body: row.detail || row.note || "",
    confirm: row.price || "确认",
    onConfirm: () => runHut(kind, row.target || target || ""),
  });
}

async function lookHut(row) {
  if (state.busy) return;
  state.busy = true;
  try {
    const data = await api.hutAct("look", (row && row.target) || "status");
    applySnapshot(data);
    renderHud();
    const text = (data.event && data.event.narrative) || (row && row.detail) || "先看看屋里。";
    showHintSheet({ title: (row && row.name) || "看屋", body: text });
    paintHut();
  } catch (err) {
    toast(err.message || "屋里看不清。");
  } finally {
    state.busy = false;
  }
}

async function runHut(kind, target) {
  const list = document.getElementById("island-hut-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.hutAct(kind, target), { keepHut: true, listTop, quiet: true });
}

async function openShop(root) {
  try {
    const data = await api.shop();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "店门还没开。");
  }
  const tabs = (state.shop && state.shop.tabs) || [];
  if (!tabs.some((row) => row.key === state.shopTab)) {
    state.shopTab = (tabs[0] && tabs[0].key) || "seed";
  }
  paintShop();
}

function switchShopTab(tab) {
  state.shopTab = tab || "seed";
  hideModal();
  paintShop(0);
}

function tapShopSku(item) {
  if (!item) return;
  if (!item.can_buy) {
    toast(item.note || "这件现在买不了。");
    return;
  }
  showBuySheet(item, { onConfirm: (qty) => buyShopSku(item, qty) });
}

function shopListTop() {
  const list = document.getElementById("island-shop-list");
  return list ? list.scrollTop : 0;
}

function paintShop(listTop = 0) {
  renderShop(sceneEl(), {
    onBuy: tapShopSku,
    onSwitchTab: switchShopTab,
    onOpenShelf: () => {
      state.shopShelf = true;
      paintShop(0);
    },
    onCloseShelf: () => {
      state.shopShelf = false;
      hideModal();
      paintShop();
    },
    listTop,
  });
}

async function openLili() {
  try {
    const data = await api.lili();
    applySnapshot(data);
    renderHud();
  } catch (err) {
    toast(err.message || "摊子还没支起来。");
  }
  paintLili();
}

function paintLili() {
  renderLili(sceneEl(), { onAct: tapLili, onMeet: meetLili });
}

function meetLili() {
  if (state.liliMeet) return;
  state.liliMeet = true;
  paintLili();
}

function speakLili(text) {
  hideModal();
  if (!state.lili) state.lili = {};
  state.lili.line = text || "……";
  state.lili.speaker = state.lili.speaker || "栗栗";
  paintLili();
}

function liliRow(kind, target, id) {
  const shop = state.lili || {};
  const items = shop.items || {};
  const rows = [
    ...(items.shelf || []),
    ...(items.summon || []),
    ...(items.side || []),
  ];
  return rows.find((row) =>
    (id && String(row.id) === String(id))
    || (row.kind === kind && String(row.target || "") === String(target || ""))
  ) || null;
}

function tapLili(kind, target, id) {
  const row = liliRow(kind, target, id) || {};
  const body = row.detail || row.note || (state.lili && state.lili.line) || "这会儿摊上没有这一下。";
  if (kind === "cart_tilt") {
    // 立绘对话不另弹窗：点不了的原因、执行的结果都用栗栗的话说
    if (!row.can) {
      speakLili(body);
      return;
    }
    runLili("cart_tilt", target);
    return;
  }
  if (kind === "look" || !row.can) {
    speakLili(body);
    return;
  }
  runLili(kind, target || row.target || "");
}

async function runLili(kind, target) {
  await act(() => api.liliAct(kind, target), { keepLili: true, quiet: true });
}

async function openClinic() {
  try {
    const data = await api.clinic();
    applySnapshot(data);
    renderHud();
  } catch (err) {
    toast(err.message || "诊室门还关着。");
  }
  const tabs = (state.clinic && state.clinic.tabs) || [];
  if (!tabs.some((row) => row.key === state.clinicTab)) {
    state.clinicTab = (tabs[0] && tabs[0].key) || "treat";
  }
  paintClinic();
}

function paintClinic() {
  renderClinic(sceneEl(), { onAct: tapClinic, onMeet: meetClinic });
}

function meetClinic() {
  if (state.clinicMeet) return;
  state.clinicMeet = true;
  paintClinic();
}

function speakClinic(text) {
  hideModal();
  if (!state.clinic) state.clinic = {};
  state.clinic.line = text || "……";
  state.clinic.speaker = state.clinic.speaker || "桥桥";
  paintClinic();
}

function clinicRow(kind, target, id) {
  const shop = state.clinic || {};
  const items = shop.items || {};
  const rows = [
    ...(items.treat || []),
    ...(items.tonic || []),
    ...(items.shelf || []),
    ...(items.dove || []),
  ];
  return rows.find((row) =>
    (id && String(row.id) === String(id))
    || (row.kind === kind && String(row.target || "") === String(target || ""))
  ) || null;
}

function tapClinic(kind, target, id) {
  const row = clinicRow(kind, target, id) || {};
  const body = row.detail || row.note || (state.clinic && state.clinic.line) || "这会儿诊所用不上这一下。";
  if (kind === "queue_jam") {
    // 立绘对话不另弹窗
    if (!row.can) {
      speakClinic(row.detail || row.note || body);
      return;
    }
    runClinic("queue_jam", target);
    return;
  }
  if (kind === "look" || !row.can) {
    speakClinic(body);
    return;
  }
  runClinic(kind, target || row.target || "");
}

async function runClinic(kind, target) {
  await act(() => api.clinicAct(kind, target), { keepClinic: true, quiet: true });
}

async function openWorkshop(root) {
  try {
    const data = await api.workshop();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "工坊门还没开。");
  }
  const tabs = (state.workshop && state.workshop.tabs) || [];
  if (!tabs.some((row) => row.key === state.workshopTab)) {
    state.workshopTab = (tabs[0] && tabs[0].key) || "anvil";
  }
  paintWorkshop();
}

function paintWorkshop(listTop = 0) {
  renderWorkshop(sceneEl(), {
    onAct: tapWorkshop,
    onSwitchTab: switchWorkshopTab,
    onOpenShelf: () => {
      state.workshopShelf = true;
      paintWorkshop(0);
    },
    onCloseShelf: () => {
      state.workshopShelf = false;
      hideModal();
      paintWorkshop();
    },
    listTop,
  });
}

function switchWorkshopTab(tab) {
  state.workshopTab = tab || "anvil";
  hideModal();
  paintWorkshop(0);
}

function workshopRow(kind, target) {
  const shop = state.workshop || {};
  if (kind === "craft") return (shop.recipes || []).find((row) => row.name === target);
  if (kind === "process") return (shop.process || []).find((row) => row.name === target);
  if (kind === "take") return shop.job;
  if (kind === "fill" || kind === "harvest") {
    return (shop.pans || []).find((row) => String(row.slot) === String(target));
  }
  if (kind === "open_pan") return shop.next_pan;
  if (kind === "salvage" || kind === "salvage_snag") return shop.salvage;
  if (kind === "anvil_quench") return shop.job;
  if (kind === "patch") return shop.patch;
  if (kind === "donate") return (shop.exhibits || []).find((row) => row.name === target);
  return null;
}

function workshopCan(kind, row) {
  if (!row) return false;
  if (kind === "craft") return Boolean(row.can_craft);
  if (kind === "process") return Boolean(row.can_process);
  if (kind === "take") return Boolean(row.can_take);
  if (kind === "fill") return Boolean(row.can_fill);
  if (kind === "harvest") return Boolean(row.can_harvest);
  if (kind === "open_pan") return Boolean(row.can_buy);
  if (kind === "salvage") return Boolean(row.can_salvage);
  if (kind === "salvage_snag") {
    const act = (row.snag_actions || []).find((a) => a.action === target);
    return Boolean(act && act.can);
  }
  if (kind === "anvil_quench") {
    const act = (row.quench_actions || []).find((a) => a.action === target);
    return Boolean(act && act.can);
  }
  if (kind === "patch") return Boolean(row.can_patch);
  if (kind === "donate") return Boolean(row.can_donate);
  return false;
}

function tapWorkshop(kind, target) {
  const row = workshopRow(kind, target);
  const body = (row && (row.detail || row.note)) || "做这一下？";
  if (!workshopCan(kind, row)) {
    showHintSheet({
      title: (row && row.name) || ({
        take: "砧上",
        fill: "盐田",
        harvest: "盐田",
        open_pan: "开池",
        salvage: "打捞",
        patch: "补网",
        donate: "陈列",
        craft: target || "砧上",
        process: target || "加工台",
      }[kind] || "岸工坊"),
      body,
    });
    return;
  }
  if (kind === "process") {
    showFormSheet({
      title: row.name || "加工台",
      body,
      fields: [
        { id: "qty", label: "批数（不写按 1 批）", placeholder: "1", max: 2, optional: true },
      ],
      confirm: "确认加工",
      onConfirm: (vals) => runWorkshop(kind, `${target} ${vals.qty}`.trim()),
    });
    return;
  }
  const pack = {
    craft: ["开打", body, "确认打"],
    take: ["取成品", body, "确认取"],
    fill: ["灌盐田", body, "确认灌"],
    harvest: ["收盐", body, "确认收"],
    open_pan: ["开新池", body, "确认开"],
    salvage: ["打捞", body, "确认捞"],
    salvage_snag: ["缠网", body, "确认"],
    donate: ["捐陈列", body, "确认捐"],
    patch: ["补网", body, "确认贴"],
  }[kind] || ["岸工坊", body, "确认"];
  showActSheet({
    title: pack[0],
    body: pack[1],
    confirm: pack[2],
    onConfirm: () => runWorkshop(kind, target),
  });
}

async function runWorkshop(kind, target) {
  const list = document.getElementById("island-workshop-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.workshopAct(kind, target), { keepWorkshop: true, listTop, quiet: true });
}

function startWorkshopTick() {
  stopWorkshopTick();
  workshopTimer = window.setInterval(() => {
    if (state.scene !== "workshop" || state.busy) return;
    const ready = tickWorkshop(1);
    const list = document.getElementById("island-workshop-list");
    paintWorkshop(list ? list.scrollTop : 0);
    if (!ready) return;
    api.workshop().then((data) => {
      applySnapshot(data);
      renderHud();
      const after = document.getElementById("island-workshop-list");
      paintWorkshop(after ? after.scrollTop : 0);
    }).catch(() => {});
  }, 1000);
}

function stopWorkshopTick() {
  if (workshopTimer) window.clearInterval(workshopTimer);
  workshopTimer = 0;
}

async function openQuarry(root) {
  try {
    const data = await api.quarry();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "崖门还没开。");
  }
  const tabs = (state.quarry && state.quarry.tabs) || [];
  if (!tabs.some((row) => row.key === state.quarryTab)) {
    state.quarryTab = (tabs[0] && tabs[0].key) || "pits";
  }
  paintQuarry();
}

function paintQuarry(listTop = 0) {
  renderQuarry(sceneEl(), {
    onAct: tapQuarry,
    onSwitchTab: switchQuarryTab,
    onOpenShelf: () => {
      state.quarryShelf = true;
      paintQuarry(0);
    },
    onCloseShelf: () => {
      state.quarryShelf = false;
      hideModal();
      paintQuarry();
    },
    listTop,
  });
}

function switchQuarryTab(tab) {
  state.quarryTab = tab || "pits";
  hideModal();
  paintQuarry(0);
}

function quarryRow(kind, target) {
  const q = state.quarry || {};
  if (kind === "prospect" || kind === "hew" || kind === "collapse") {
    const slot = String(kind === "collapse" ? String(target || "").split(/\s+/)[0] : target);
    return (q.pits || []).find((row) => String(row.slot) === slot);
  }
  if (kind === "wash") {
    const name = String(target || "").split(/\s+/)[0];
    return (q.raws || []).find((row) => row.name === name);
  }
  if (kind === "open_pit") return q.next_pit;
  if (kind === "buy_pick" || kind === "upgrade") return q.pick;
  return null;
}

function quarryCan(kind, row) {
  if (!row) return false;
  if (kind === "prospect") return Boolean(row.can_prospect);
  if (kind === "hew") return Boolean(row.can_hew);
  if (kind === "wash") return Boolean(row.can_wash);
  if (kind === "open_pit") return Boolean(row.can_buy);
  if (kind === "buy_pick") return Boolean(row.can_buy);
  if (kind === "upgrade") return Boolean(row.can_upgrade);
  if (kind === "collapse") {
    const act = String(target || "").split(/\s+/).slice(1).join(" ");
    return Boolean((row.collapse_actions || []).find((a) => a.action === act && a.can));
  }
  return false;
}

function tapQuarry(kind, target) {
  const row = quarryRow(kind, target);
  const body = (row && (row.detail || row.note || row.upgrade_note)) || "做这一下？";
  if (!quarryCan(kind, row)) {
    showHintSheet({
      title: (row && (row.name ? `坑${row.slot || ""} ${row.name}`.trim() : row.name)) || ({
        prospect: "探脉",
        hew: "挖",
        wash: "洗矿",
        open_pit: "开坑",
        buy_pick: "买镐",
        upgrade: "升镐",
      }[kind] || "盐风崖"),
      body,
    });
    return;
  }
  const pack = {
    prospect: ["探脉", body, "确认探"],
    hew: ["挥镐", body, "确认挖"],
    wash: ["洗矿", body, "确认洗"],
    open_pit: ["开新坑", body, "确认开"],
    buy_pick: ["买镐", body, "确认买"],
    upgrade: ["升镐", body, "确认升"],
    collapse: ["塌方", body, "确认"],
  }[kind] || ["盐风崖", body, "确认"];
  showActSheet({
    title: pack[0],
    body: pack[1],
    confirm: pack[2],
    onConfirm: () => runQuarry(kind, target),
  });
}

async function runQuarry(kind, target) {
  const list = document.getElementById("island-quarry-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.quarryAct(kind, target), { keepQuarry: true, listTop, quiet: true });
}

async function openBar(root) {
  try {
    const data = await api.bar();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "酒吧门还没开。");
  }
  const tabs = (state.bar && state.bar.tabs) || [];
  if (!tabs.some((row) => row.key === state.barTab)) {
    state.barTab = (tabs[0] && tabs[0].key) || "work";
  }
  paintBar();
}

function paintBar(listTop = 0) {
  renderBar(sceneEl(), {
    onAct: tapBar,
    onSwitchTab: switchBarTab,
    onOpenShelf: () => {
      state.barShelf = true;
      paintBar(0);
    },
    onCloseShelf: () => {
      state.barShelf = false;
      hideModal();
      paintBar();
    },
    listTop,
  });
}

function switchBarTab(tab) {
  state.barTab = tab || "work";
  hideModal();
  paintBar(0);
}

function barRow(kind, target) {
  const shop = state.bar || {};
  if (kind === "sink_flood") return shop.sink || {};
  if (kind === "work") return (shop.jobs || []).find((row) => row.cmd === target);
  if (kind === "order") return (shop.drinks || []).find((row) => row.name === target);
  if (kind === "cheer" || kind === "look") return shop.tonight || {};
  return null;
}

function barCan(kind, row, target = "") {
  if (!row) return false;
  if (kind === "sink_flood") {
    const act = (row.flood_actions || []).find((a) => a.action === target);
    return Boolean(act && act.can);
  }
  if (kind === "work") return Boolean(row.can_work);
  if (kind === "order") return Boolean(row.can_order);
  if (kind === "cheer") return Boolean(row.can_cheer);
  return false;
}

function tapBar(kind, target) {
  const row = barRow(kind, target);
  if (kind === "look") {
    const t = row || {};
    const pack = {
      singer: [t.singer || "驻唱", t.singer_line || `今晚歌单 ${t.songs || 0} 首`],
      special: ["今日特调", t.special || "今晚还没定"],
      activity: [t.activity || "今晚", t.activity_desc || t.mood || "先看看场子"],
    }[target] || ["今晚", t.cheer_note || "先看看场子"];
    showHintSheet({ title: pack[0], body: pack[1] });
    return;
  }
  const body = (row && (row.detail || row.note || row.cheer_note)) || "做这一下？";
  if (kind === "tonight" || kind === "staff" || kind === "song") {
    runBar(kind, "");
    return;
  }
  if (kind === "request_song") {
    showFormSheet({
      title: "点歌", body: "写一个歌名，驻唱听得到。",
      fields: [{ id: "song", label: "歌名", placeholder: "歌名", max: 40 }], confirm: "点",
      onConfirm: (v) => runBar("request_song", v.song),
    });
    return;
  }
  if (kind === "tip") {
    showFormSheet({
      title: "给员工小费", body: "写当班员工的名字和票数。协作度够高对方多收一点，加成从酒吧营业额池出，池空就没有；每对号每日有上限。",
      fields: [
        { id: "who", label: "员工名", placeholder: "名字", max: 24 },
        { id: "amount", label: "票数", placeholder: "10", max: 6 },
        { id: "note", label: "备注（可不写）", placeholder: "辛苦了", optional: true, max: 60 },
      ],
      confirm: "给",
      onConfirm: (v) => runBar("tip", `${v.who.replace(/\s+/g, "")} ${v.amount}${v.note ? ` ${v.note}` : ""}`),
    });
    return;
  }
  if (kind === "chat") {
    showFormSheet({
      title: "跟荔栀唠", body: "想聊什么，写一句（可不写）。",
      fields: [{ id: "topic", label: "话题", placeholder: "今晚人多不多", optional: true, max: 60 }], confirm: "唠",
      onConfirm: (v) => runBar("chat", v.topic || ""),
    });
    return;
  }
  if (kind === "lodge") {
    showActSheet({
      title: "包宿", body: "走投无路才收：管饭加工钱，干 6 小时，期间哪儿也去不了。真穷得叮当响才准。",
      confirm: "包宿", onConfirm: () => runBar("lodge", ""),
    });
    return;
  }
  if (kind === "sink_flood") {
    if (!barCan(kind, row, target)) {
      showHintSheet({ title: "碗险", body: (shop.sink && shop.sink.note) || body });
      return;
    }
    showActSheet({
      title: `碗险·${target}`,
      body: shop.sink?.note || body,
      confirm: "确认",
      onConfirm: () => runBar("sink_flood", target),
    });
    return;
  }
  if (!barCan(kind, row)) {
    showHintSheet({
      title: (row && row.name) || ({
        work: target || "上工",
        order: target || "酒单",
        cheer: "哄荔栀",
      }[kind] || "潮汐酒吧"),
      body,
    });
    return;
  }
  if (kind === "cheer") {
    showCheerSheet({
      title: "哄荔栀",
      body: body,
      presets: (row && row.cheer_presets) || ["今晚生意好", "杯子擦得亮", "辛苦了"],
      onConfirm: (line) => runBar("cheer", line),
    });
    return;
  }
  const pack = {
    work: ["洗碗打卡", body, "确认上工"],
    order: ["点酒", body, "确认点"],
  }[kind] || ["潮汐酒吧", body, "确认"];
  if (kind === "work") {
    pack[0] = (row && row.name) || "洗碗打卡";
  }
  showActSheet({
    title: pack[0],
    body: pack[1],
    confirm: pack[2],
    onConfirm: () => runBar(kind, target),
  });
}

async function runBar(kind, target) {
  const list = document.getElementById("island-bar-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.barAct(kind, target), { keepBar: true, listTop, quiet: true });
}

async function openWriters(root) {
  try {
    const data = await api.writers();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "编剧社门还没开。");
  }
  const tabs = (state.writers && state.writers.tabs) || [];
  if (!tabs.some((row) => row.key === state.writersTab)) {
    state.writersTab = (tabs[0] && tabs[0].key) || "desk";
  }
  paintWriters();
}

function paintWriters(listTop = 0) {
  renderWriters(sceneEl(), {
    onAct: tapWriters,
    onSwitchTab: (tab) => {
      state.writersTab = tab || "desk";
      hideModal();
      paintWriters(0);
    },
    onOpenShelf: () => {
      state.writersShelf = true;
      paintWriters(0);
    },
    onCloseShelf: () => {
      state.writersShelf = false;
      hideModal();
      paintWriters();
    },
    listTop,
  });
}

function tapWriters(kind, target) {
  const shop = state.writers || {};
  if (kind === "look") {
    const row = (shop.scripts || []).find((item) => String(item.id) === String(target));
    showHintSheet({
      title: row ? `《${row.title}》` : "编剧社",
      body: (row && (row.detail || row.note)) || shop.submit_note || "侧厅常开。稿费不是领薪。",
    });
    return;
  }
  if (kind === "script_jam") {
    const row = (shop.script_skus || []).find((item) => (item.cmd || item.target) === target);
    if (!row || !row.can_buy) {
      showHintSheet({
        title: (row && row.name) || "稿险",
        body: (row && (row.detail || row.note)) || shop.script_note || "稿槽还卡着。",
      });
      return;
    }
    showActSheet({
      title: row.name || `稿险·${target}`,
      body: row.note || shop.script_note || "先处置稿槽。",
      confirm: "确认",
      onConfirm: () => runWriters("script_jam", target),
    });
    return;
  }
  if (kind === "submit") {
    if (!shop.can_submit) {
      showHintSheet({ title: "投稿", body: shop.submit_note || "待审已经满了。" });
      return;
    }
    showPitchSheet({
      title: "投稿",
      body: shop.submit_note || "标题和正文分开写。不是接现有潮闻。",
      titleMin: shop.title_min || 2,
      bodyMin: shop.body_min || 40,
      onConfirm: (line) => runWriters("submit", line),
    });
    return;
  }
  if (kind === "withdraw") {
    const row = (shop.scripts || []).find((item) => String(item.id) === String(target));
    if (!row || !row.can_withdraw) {
      showHintSheet({ title: "撤回", body: (row && row.detail) || "这篇不能撤回。" });
      return;
    }
    showActSheet({
      title: "撤回稿件",
      body: `撤回《${row.title}》？待审才能撤。`,
      confirm: "确认撤回",
      onConfirm: () => runWriters("withdraw", String(row.id)),
    });
  }
}

async function runWriters(kind, target) {
  const list = document.getElementById("island-writers-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.writersAct(kind, target), { keepWriters: true, listTop, quiet: true });
}

async function openAtelier(root) {
  try {
    const data = await api.atelier();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "衣泊坊门还没开。");
  }
  const tabs = (state.atelier && state.atelier.tabs) || [];
  if (!tabs.some((row) => row.key === state.atelierTab)) {
    state.atelierTab = (tabs[0] && tabs[0].key) || "desk";
  }
  paintAtelier();
}

function paintAtelier(listTop = 0) {
  renderAtelier(sceneEl(), {
    onAct: tapAtelier,
    onSwitchTab: (tab) => {
      state.atelierTab = tab || "desk";
      hideModal();
      paintAtelier(0);
    },
    onOpenShelf: () => {
      state.atelierShelf = true;
      paintAtelier(0);
    },
    onCloseShelf: () => {
      state.atelierShelf = false;
      hideModal();
      paintAtelier();
    },
    listTop,
  });
}

function tapAtelier(kind, target) {
  const shop = state.atelier || {};
  const desk = shop.desk || {};
  if (kind === "look") {
    const body = target === "worn" ? (desk.worn_note || "没穿。") : (desk.take_note || "台上空闲。");
    showHintSheet({
      title: target === "worn" ? (desk.worn || "身上") : (desk.job || "看坊"),
      body,
    });
    return;
  }
  if (kind === "commission") {
    const desk2 = shop.desk || {};
    if (desk2.job !== "空闲") {
      showHintSheet({ title: "接委托", body: "台上有活，做完取了才能再接。" });
      return;
    }
    const cat = shop.catalog || {};
    const pickOf = (rows) => (rows || []).map((r) => ({ id: r.name, label: r.name }));
    showPickSheet({
      title: "选版型", body: "婚服、订婚服自己裁，料加倍、隔日取。",
      options: pickOf(cat.cuts),
      onConfirm: (cut) => showPickSheet({
        title: "选颜色", body: "当季色要对季节。", options: pickOf(cat.colors),
        onConfirm: (color) => showPickSheet({
          title: "选纹样", body: "素面不加料；有纹样多一份料、多一点时间。衣料按手里有的自动挑。", options: pickOf(cat.motifs),
          onConfirm: (motif) => showActSheet({
            title: "接委托", body: `${cut} · ${color} · ${motif}。布和染料从行囊扣，开始裁制。`, confirm: "交给漾漾",
            onConfirm: () => runAtelier("commission", motif === "素" ? `${cut} ${color}` : `${cut} ${color} ${motif}`),
          }),
        }),
      }),
    });
    return;
  }
  if (kind === "thread_snag") {
    const row = (shop.snag_skus || []).find((item) => (item.cmd || item.target) === target);
    if (!row || !row.can_buy) {
      showHintSheet({
        title: (row && row.name) || "坊险",
        body: (row && (row.detail || row.note)) || shop.snag_note || "梭子还缠着。",
      });
      return;
    }
    showActSheet({
      title: row.name || `坊险·${target}`,
      body: row.note || shop.snag_note || "线头缠梭，先处置。",
      confirm: "确认",
      onConfirm: () => runAtelier("thread_snag", target),
    });
    return;
  }
  if (kind === "take") {
    if (!desk.can_take) {
      showHintSheet({ title: "取衣", body: desk.take_note || "台上还没有做好的衣服。" });
      return;
    }
    showActSheet({
      title: "取衣",
      body: desk.take_note,
      confirm: "确认取",
      onConfirm: () => runAtelier("take", ""),
    });
    return;
  }
  if (kind === "remove") {
    if (!desk.can_remove) {
      showHintSheet({ title: "脱下", body: "本来就没穿。" });
      return;
    }
    showActSheet({
      title: "脱下",
      body: desk.worn_note || `脱下「${desk.worn}」。`,
      confirm: "确认脱",
      onConfirm: () => runAtelier("remove", ""),
    });
    return;
  }
  if (kind === "visit") {
    showActSheet({
      title: "见漾漾",
      body: desk.yangyang || "今日首次约三成给旧衣料，不是必给。",
      confirm: "去见",
      onConfirm: () => runAtelier("visit", ""),
    });
    return;
  }
  if (kind === "buy") {
    const row = (shop.goods || []).find((item) => item.cmd === target);
    if (!row || !row.can_buy) {
      showHintSheet({
        title: (row && row.name) || "现货",
        body: (row && (row.detail || row.note)) || "日常不卖成衣。",
      });
      return;
    }
    showActSheet({
      title: `买${row.name}`,
      body: row.detail || row.note,
      confirm: "确认买",
      onConfirm: () => runAtelier("buy", row.cmd),
    });
    return;
  }
  if (kind === "wear") {
    const row = (shop.closet || []).find((item) => String(item.id) === String(target));
    if (!row || !row.can_wear) {
      showHintSheet({
        title: (row && row.name) || "衣橱",
        body: (row && (row.detail || row.note)) || "衣橱空着。",
      });
      return;
    }
    showActSheet({
      title: "换衣服",
      body: `换上「${row.name}」。${row.note || ""}`,
      confirm: "确认穿",
      onConfirm: () => runAtelier("wear", String(row.id)),
    });
  }
}

async function runAtelier(kind, target) {
  const list = document.getElementById("island-atelier-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.atelierAct(kind, target), { keepAtelier: true, listTop, quiet: true });
}

async function openHall(root) {
  try {
    const data = await api.hall();
    applySnapshot(data);
    renderHud();
  } catch (err) {
    toast(err.message || "剧场门还没开。");
  }
  const tabs = (state.hall && state.hall.tabs) || [];
  if (!tabs.some((row) => row.key === state.hallTab)) {
    state.hallTab = (tabs[0] && tabs[0].key) || "board";
  }
  paintHall();
}

function paintHall() {
  renderHall(sceneEl(), { onAct: tapHall, onMeet: meetHall });
}

function meetHall() {
  if (state.hallMeet) return;
  state.hallMeet = true;
  paintHall();
}

function speakHall(text) {
  hideModal();
  if (!state.hall) state.hall = {};
  state.hall.line = text || "……";
  state.hall.speaker = state.hall.speaker || "小橘";
  paintHall();
}

function tapHall(kind, target) {
  const shop = state.hall || {};
  const board = shop.board || {};
  if (kind === "look") {
    if (target === "affinity") {
      const head = board.head_fan ? " · 头粉好感×2" : "";
      speakHall(`小橘好感 ${board.affinity ?? 0}/100${board.tier ? ` · ${board.tier}` : ""}${head}。`);
      return;
    }
    speakHall(board.note || "先看看今晚有没有专场。应援打赏围观就在看台。");
    return;
  }
  const star = (shop.stars || []).find((item) => item.id === kind);
  if (star) {
    if (!star.can_act) {
      speakHall(star.detail || star.note || "这会儿还不行。");
      return;
    }
    if (kind === "cheer") {
      showFormSheet({
        title: "应援",
        body: "每日一条，进她收件盒。要她本人点「看到」才算。",
        fields: [
          { id: "words", label: "好话", placeholder: "今晚很好听", max: 100, empty: "先写下一句好话。" },
        ],
        confirm: "递上去",
        onConfirm: (vals) => runHall("cheer", vals.words),
      });
      return;
    }
    if (kind === "tip") {
      showFormSheet({
        title: "打赏",
        body: "1～100 票。酒馆场荔栀抽三成，小剧场全归她。",
        fields: [
          { id: "amount", label: "票数", placeholder: "20", max: 3, empty: "先写下票数。" },
        ],
        confirm: "打赏",
        onConfirm: (vals) => runHall("tip", vals.amount),
      });
      return;
    }
    if (kind === "song") {
      showFormSheet({
        title: "点歌",
        body: "15 票，纸条递上台。她唱不唱，看她自己。",
        fields: [
          { id: "song", label: "歌名", placeholder: "歌名", max: 60, empty: "先写下歌名。" },
        ],
        confirm: "递纸条",
        onConfirm: (vals) => runHall("song", vals.song),
      });
      return;
    }
    runHall(kind, "");
    return;
  }
  if (kind === "mic_feedback") {
    const row = (shop.mic_choices || []).find((item) => item.target === target);
    if (!row || !row.can_act) {
      speakHall((row && (row.detail || row.note)) || "麦还在啸。");
      return;
    }
    runHall("mic_feedback", target);
    return;
  }
  if (kind === "curtain_jam") {
    const row = (shop.curtain_choices || []).find((item) => item.target === target);
    if (!row || !row.can) {
      speakHall((row && (row.detail || row.note)) || shop.curtain_note || "幕布还卡着。");
      return;
    }
    runHall("curtain_jam", target);
    return;
  }
  const row = (shop.jobs || []).find((item) => item.id === kind);
  const body = (row && (row.detail || row.note)) || "做这一下？";
  if (!row || !row.can_act) {
    speakHall(body);
    return;
  }
  runHall(kind, target);
}

async function runHall(kind, target) {
  await act(() => api.hallAct(kind, target), { keepHall: true, quiet: true });
}

async function openEatery(root) {
  try {
    const data = await api.eatery();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "小馆门还没开。");
  }
  const tabs = (state.eatery && state.eatery.tabs) || [];
  if (!tabs.some((row) => row.key === state.eateryTab)) {
    state.eateryTab = (tabs[0] && tabs[0].key) || "board";
  }
  paintEatery();
}

function paintEatery(listTop = 0) {
  renderEatery(sceneEl(), {
    onAct: tapEatery,
    onSwitchTab: (tab) => {
      state.eateryTab = tab || "board";
      hideModal();
      paintEatery(0);
    },
    onOpenShelf: () => {
      state.eateryShelf = true;
      paintEatery(0);
    },
    onCloseShelf: () => {
      state.eateryShelf = false;
      hideModal();
      paintEatery();
    },
    listTop,
  });
}

function eateryRow(kind, target) {
  const shop = state.eatery || {};
  const mine = shop.mine || {};
  if (kind === "dine") {
    const [host, id] = String(target || "").split("|");
    return (shop.dishes || []).find((row) => (
      row.shop === host
      && (String(row.id) === String(id) || row.combo_name === id)
    ));
  }
  if (kind === "stock") return (mine.stock || []).find((row) => row.item === target);
  if (kind === "unstock") return (mine.menu || []).find((row) => String(row.id) === String(target));
  if (kind === "open" || kind === "sell" || kind === "smoke_panic") return mine;
  return (shop.dishes || []).find((row) => `${row.shop}|${row.id}` === target)
    || (mine.stock || []).find((row) => row.item === target)
    || mine;
}

function tapEatery(kind, target) {
  const shop = state.eatery || {};
  const mine = shop.mine || {};
  if (kind === "look") {
    const row = eateryRow("look", target) || {};
    showHintSheet({
      title: row.name || shop.name || "岸畔小馆",
      body: row.detail || row.note || row.open_note || shop.line || "先看看谁在开火。",
    });
    return;
  }
  const row = eateryRow(kind, target);
  const body = (row && (row.detail || row.note || row.open_note || row.sell_note)) || "做这一下？";
  const smokeAct = kind === "smoke_panic"
    ? (mine.smoke_actions || []).find((a) => a.action === target)
    : null;
  const can = kind === "smoke_panic"
    ? Boolean(smokeAct && smokeAct.can)
    : {
      dine: Boolean(row && row.can_dine),
      stock: Boolean(row && row.can_stock),
      unstock: Boolean(row && row.can_unstock),
      open: Boolean(mine.can_open),
      sell: Boolean(mine.can_sell),
    }[kind];
  if (!can) {
    showHintSheet({
      title: (row && row.name) || ({
        dine: "堂食",
        stock: "上架",
        unstock: "撤菜单",
        open: "开馆",
        sell: "卖掉小馆",
        smoke_panic: "灶险",
      }[kind] || "岸畔小馆"),
      body,
    });
    return;
  }
  const pack = {
    dine: [row && row.is_combo ? "套餐堂食" : "堂食", body, row && row.is_combo ? "确认套餐" : "确认吃"],
    stock: ["上架", body, "确认上"],
    unstock: ["撤菜单", body, "确认撤"],
    open: ["开馆", mine.open_note || body, "确认开"],
    sell: ["卖掉小馆", mine.sell_note || body, "确认卖"],
    smoke_panic: ["灶险", "灶台糊烟，先处置。", "确认"],
  }[kind] || ["岸畔小馆", body, "确认"];
  showActSheet({
    title: pack[0],
    body: pack[1],
    confirm: pack[2],
    onConfirm: () => runEatery(kind, target),
  });
}

async function runEatery(kind, target) {
  const list = document.getElementById("island-eatery-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.eateryAct(kind, target), { keepEatery: true, listTop, quiet: true });
}

let floristRetry = null;

async function openFlorist() {
  try {
    const data = await api.florist();
    if (state.scene !== "florist") return;
    applySnapshot(data);
    renderHud();
  } catch (err) {
    state.florist = { line: err.message || "花房暂时没连上，点对话重试打招呼。" };
    state.floristMeet = true;
  }
  if (floristRetry) {
    state.florist = { ...state.florist, pending: true, line: "上次的结果还没确认，点对话重试。不会重复扣款。" };
    state.floristMeet = true;
  }
  if (state.scene === "florist") paintFlorist();
}

function paintFlorist() {
  renderFlorist(sceneEl(), {
    onMeet: () => runFlorist("visit"),
    onAct: runFlorist,
  });
}

async function runFlorist(kind, target = "") {
  if (state.busy) return;
  if (kind === "retry") {
    if (!floristRetry) return;
    ({ kind, target } = floristRetry);
  }
  const request = floristRetry || { kind, target, idem: globalThis.crypto?.randomUUID?.() || `flower-${Date.now()}-${Math.random()}` };
  const account = loadKey();
  floristRetry = request;
  state.busy = true;
  state.floristMeet = true;
  state.florist = { ...state.florist, line: "稍等，默默正在柜台后忙着…" };
  paintFlorist();
  try {
    const data = await api.floristAct(request.kind, request.target, request.idem);
    if (loadKey() !== account) return;
    floristRetry = null;
    applySnapshot(data);
    state.florist.line = data.event?.narrative || "好了。";
    renderHud();
  } catch (err) {
    if (loadKey() !== account) return;
    const uncertain = ["NETWORK", "TIMEOUT", "BAD_RESPONSE"].includes(err.code) || err.status >= 500;
    if (!uncertain) floristRetry = null;
    state.florist = { ...state.florist, pending: uncertain,
      line: uncertain ? "刚才的结果还没确认。点对话重试同一笔，不会重复扣款。" : (err.message || "这次没做成。") };
  } finally {
    state.busy = false;
    if (state.scene === "florist" && loadKey() === account) paintFlorist();
  }
}

async function openMarket() {
  try {
    const data = await api.market();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "集市门还没开。");
  }
  const tabs = (state.market && state.market.tabs) || [];
  if (!tabs.some((row) => row.key === state.marketTab)) {
    state.marketTab = (tabs[0] && tabs[0].key) || "board";
  }
  paintMarket();
}

function paintMarket(listTop = 0) {
  renderMarket(sceneEl(), {
    onAct: tapMarket,
    onSwitchTab: (tab) => {
      state.marketTab = tab || "board";
      hideModal();
      paintMarket(0);
    },
    onOpenShelf: () => {
      state.marketShelf = true;
      paintMarket(0);
    },
    onCloseShelf: () => {
      state.marketShelf = false;
      hideModal();
      paintMarket();
    },
    listTop,
  });
}

function marketRow(kind, target) {
  const shop = state.market || {};
  const mine = shop.mine || {};
  if (kind === "buy" || (kind === "look" && target)) {
    return (shop.listings || []).find((row) => String(row.id) === String(target))
      || (mine.listings || []).find((row) => String(row.id) === String(target))
      || (mine.goods || []).find((row) => row.item === target)
      || mine;
  }
  if (kind === "cancel") return (mine.listings || []).find((row) => String(row.id) === String(target));
  if (kind === "sell") return (mine.goods || []).find((row) => row.item === target);
  if (kind === "expand") return mine;
  if (kind === "stall_gust") return mine;
  return null;
}

function tapMarket(kind, target) {
  const shop = state.market || {};
  const mine = shop.mine || {};
  const row = marketRow(kind, target) || {};
  if (kind === "look") {
    showHintSheet({
      title: row.name || shop.name || "玩家集市",
      body: row.detail || row.note || mine.expand_note || shop.line || "先看看街上谁在卖。",
    });
    return;
  }
  if (kind === "sell") {
    if (!row.can_sell) {
      showHintSheet({ title: row.name || "挂摊", body: row.detail || row.note || "这会儿挂不了。" });
      return;
    }
    showFormSheet({
      title: `挂出 ${row.name}`,
      body: row.detail || `袋里 ${row.qty}。建议 ${row.suggested} 票/个。`,
      fields: [
        { id: "qty", label: "数量", placeholder: "1", max: 4, empty: "先写下数量。" },
        { id: "price", label: "单价（票）", placeholder: String(row.suggested || 8), max: 6, empty: "先写下单价。" },
      ],
      confirm: "挂上",
      onConfirm: (vals) => runMarket("sell", `${row.item} ${vals.qty} ${vals.price}`),
    });
    return;
  }
  const gustAct = kind === "stall_gust"
    ? (mine.gust_actions || []).find((a) => a.action === target)
    : null;
  const can = kind === "stall_gust"
    ? Boolean(gustAct && gustAct.can)
    : {
      buy: Boolean(row.can_buy),
      cancel: Boolean(row.can_cancel),
      expand: Boolean(mine.can_expand),
    }[kind];
  if (!can) {
    showHintSheet({
      title: row.name || ({ buy: "买", cancel: "下架", expand: "扩摊", stall_gust: "摊险" }[kind] || "集市"),
      body: row.detail || row.note || mine.expand_note || "这会儿还不行。",
    });
    return;
  }
  const pack = {
    buy: ["买下", row.detail || `一共 ${row.cost} 票（含手续费）。`, "确认买"],
    cancel: ["下架", row.detail || "货退回行囊。", "确认下架"],
    expand: ["扩一格", mine.expand_note || "加一格摊位。", "确认扩"],
    stall_gust: ["摊险", mine.expand_note || body, "确认"],
  }[kind] || ["集市", "做这一下？", "确认"];
  showActSheet({
    title: pack[0],
    body: pack[1],
    confirm: pack[2],
    onConfirm: () => runMarket(kind, target),
  });
}

async function runMarket(kind, target) {
  const list = document.getElementById("island-market-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.marketAct(kind, target), { keepMarket: true, listTop, quiet: true });
}

async function openTing() {
  try {
    const data = await api.ting();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "亭门还没开。");
  }
  const tabs = (state.ting && state.ting.tabs) || [];
  if (!tabs.some((row) => row.key === state.tingTab)) {
    state.tingTab = (tabs[0] && tabs[0].key) || "ask";
  }
  paintTing();
}

function paintTing(listTop = 0) {
  renderTing(sceneEl(), {
    onAct: tapTing,
    onSwitchTab: (tab) => {
      state.tingTab = tab || "ask";
      hideModal();
      paintTing(0);
    },
    onOpenShelf: () => {
      state.tingShelf = true;
      paintTing(0);
    },
    onCloseShelf: () => {
      state.tingShelf = false;
      hideModal();
      paintTing();
    },
    listTop,
  });
}

function tingThread(id) {
  const shop = state.ting || {};
  const mine = shop.mine || [];
  const hit = mine.find((row) => String(row.id) === String(id));
  if (hit) return hit;
  const boards = shop.boards || {};
  for (const key of Object.keys(boards)) {
    const rows = (boards[key] && boards[key].threads) || [];
    const row = rows.find((item) => String(item.id) === String(id));
    if (row) return row;
  }
  return null;
}

function tapTing(kind, target) {
  const shop = state.ting || {};
  if (kind === "plank_loose") {
    const actions = shop.plank_actions || [];
    const act = actions.find((row) => row.action === target) || {};
    if (!act.can) {
      showHintSheet({ title: `亭险·${target}`, body: act.disabled_reason || shop.plank_note || "这会儿处置不了。" });
      return;
    }
    showActSheet({
      title: `亭险·${target}`,
      body: act.hint || shop.plank_note || "木牌松了，先处置。",
      confirm: "确认",
      onConfirm: () => runTing("plank_loose", target),
    });
    return;
  }
  if (kind === "post") {
    if (shop.plank_block) {
      showHintSheet({ title: "钉一块", body: shop.plank_note || "木牌还松着，先处置亭险。" });
      return;
    }
    const board = target || state.tingTab || "ask";
    const meta = (shop.boards && shop.boards[board]) || {};
    const tab = (shop.tabs || []).find((row) => row.key === board);
    showFormSheet({
      title: `钉到${(tab && tab.label) || "木牌"}`,
      body: meta.hint || shop.post_note || "标题和正文分开写。不是聊天室，不是厅示。",
      fields: [
        { id: "title", label: "标题", max: shop.title_max || 36, min: shop.title_min || 2, empty: "标题至少 2 个字。" },
        { id: "body", label: "正文", type: "textarea", rows: 5, max: shop.body_max || 800, min: shop.body_min || 8, empty: "正文至少 8 个字。" },
      ],
      confirm: "钉上去",
      onConfirm: (vals) => runTing("post", `${board}|${vals.title}|${vals.body}`),
    });
    return;
  }
  if (kind === "look") {
    lookTing(target);
    return;
  }
  if (kind === "tear") {
    const row = tingThread(target);
    if (!row || !row.can_tear) {
      showHintSheet({ title: "撕牌", body: (row && row.note) || "只能撕自己钉的。" });
      return;
    }
    showActSheet({
      title: "撕下来",
      body: `撕《${row.title}》？整帖从墙上拿下。`,
      confirm: "确认撕",
      onConfirm: () => runTing("tear", String(row.id)),
    });
  }
}

async function lookTing(id) {
  if (state.busy) return;
  state.busy = true;
  try {
    const data = await api.tingAct("look", String(id));
    applySnapshot(data);
    renderHud();
    const row = tingThread(id) || {};
    const text = (data.event && data.event.narrative) || row.detail || "这块木牌看不清。";
    const title = row.title ? `《${row.title}》` : "木牌";
    if (row.can_reply) {
      showActSheet({
        title,
        body: text,
        confirm: "回一张",
        onConfirm: () => replyTing(row),
      });
    } else {
      showHintSheet({ title, body: text });
    }
  } catch (err) {
    toast(err.message || "这块木牌看不清。");
  } finally {
    state.busy = false;
  }
}

function replyTing(row) {
  const shop = state.ting || {};
  showFormSheet({
    title: row.title ? `回《${row.title}》` : "回帖",
    body: "回帖会钉在这块木牌下面。不是聊天室。",
    fields: [
      { id: "body", label: "回帖", type: "textarea", rows: 4, max: shop.reply_max || 400, min: shop.reply_min || 2, empty: "回帖至少 2 个字。" },
    ],
    confirm: "钉上去",
    onConfirm: (vals) => runTing("reply", `${row.id}|${vals.body}`),
  });
}

async function runTing(kind, target) {
  const list = document.getElementById("island-ting-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.tingAct(kind, target), { keepTing: true, listTop, quiet: true });
}

async function openPort() {
  try {
    const data = await api.shore();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "潮水还没退到岸边。");
  }
  const tabs = (state.port && state.port.tabs) || [];
  if (!tabs.some((row) => row.key === state.portTab)) {
    state.portTab = (tabs[0] && tabs[0].key) || "cast";
  }
  paintPort();
}

function bindPortBack() {
  setBackChip(true, () => {
    if (state.portChatOpen) {
      closePortChat();
      return;
    }
    enterScene(state.backTo || "shore");
  });
}

function showIslandLounge() {
  const el = document.getElementById("island-lounge");
  if (!el) {
    toast("聊天室还没铺好。");
    return;
  }
  const already = document.body.classList.contains("is-port-chat") && !el.hidden;
  el.hidden = false;
  document.body.classList.add("is-port-chat");
  hideActionBarSafe();
  bindPortBack();
  if (!already && window.playLounge && typeof window.playLounge.start === "function") {
    window.playLounge.start();
  }
}

function hideIslandLounge() {
  const el = document.getElementById("island-lounge");
  if (el) el.hidden = true;
  document.body.classList.remove("is-port-chat");
  ["lounge-packet-dialog", "lounge-board-dialog", "lounge-name-dialog"].forEach((id) => {
    const d = document.getElementById(id);
    if (d && typeof d.close === "function" && d.open) d.close();
  });
  const toolSheet = document.getElementById("lounge-tool-sheet");
  const toolBackdrop = document.getElementById("lounge-tool-backdrop");
  if (toolSheet) {
    toolSheet.classList.remove("is-open");
    toolSheet.setAttribute("aria-hidden", "true");
  }
  if (toolBackdrop) toolBackdrop.hidden = true;
  if (window.playLounge && typeof window.playLounge.stop === "function") {
    window.playLounge.stop();
  }
}

function hideActionBarSafe() {
  const bar = document.getElementById("island-actionbar");
  if (bar) {
    bar.innerHTML = "";
    bar.hidden = true;
  }
}

function openPortChat() {
  state.portChatOpen = true;
  state.portShelf = false;
  hideModal();
  paintPort();
}

function closePortChat() {
  state.portChatOpen = false;
  state.portPeek = true;
  hideIslandLounge();
  hideModal();
  paintPort();
}

function paintPort(listTop = 0) {
  bindPortBack();
  if (state.portChatOpen) {
    showIslandLounge();
    return;
  }
  hideIslandLounge();
  if (state.portShelf) {
    renderShore(sceneEl(), {
      place: "port",
      onAct: tapShore,
      onSwitchTab: (tab) => {
        state.portTab = tab || "cast";
        hideModal();
        paintPort(0);
      },
      onOpenShelf: () => {
        state.portShelf = true;
        paintPort(0);
      },
      onCloseShelf: () => {
        state.portShelf = false;
        state.portPeek = true;
        hideModal();
        paintPort();
      },
      listTop,
    });
    return;
  }
  renderPortHub(sceneEl(), {
    onPeek: () => {
      state.portPeek = true;
      paintPort();
    },
    onClose: () => {
      state.portPeek = false;
      hideModal();
      paintPort();
    },
    onChat: () => openPortChat(),
    onDock: () => {
      state.portShelf = true;
      hideModal();
      paintPort(0);
    },
  });
}

async function openBeach() {
  try {
    const data = await api.shore();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "潮水还没退到岸边。");
  }
  try {
    const desk = await api.shaonian();
    applySnapshot(desk);
    renderHud();
  } catch (err) {
    toast(err.message || "滩头还没见着韶年。");
  }
  const tabs = (state.shore && state.shore.tabs) || [];
  if (!tabs.some((row) => row.key === state.shoreTab)) {
    state.shoreTab = (tabs[0] && tabs[0].key) || "beach";
  }
  paintBeach();
}

function paintBeach(listTop = 0) {
  if (state.shoreShelf) {
    renderShore(sceneEl(), {
      place: "beach",
      onAct: tapShore,
      onSwitchTab: (tab) => {
        state.shoreTab = tab || "beach";
        hideModal();
        paintBeach(0);
      },
      onOpenShelf: () => {
        state.shoreShelf = true;
        paintBeach(0);
      },
      onCloseShelf: () => {
        state.shoreShelf = false;
        state.shaonianMeet = false;
        state.beachPeek = true;
        hideModal();
        paintBeach();
      },
      listTop,
    });
    return;
  }
  if (state.shaonianMeet) {
    renderShaonian(sceneEl(), { onAct: tapShaonian, onMeet: meetShaonian });
    return;
  }
  renderBeachHub(sceneEl(), {
    onPeek: () => {
      state.beachPeek = true;
      paintBeach();
    },
    onClose: () => {
      state.beachPeek = false;
      hideModal();
      paintBeach();
    },
    onMeet: () => meetShaonian(),
    onShore: () => {
      state.shoreShelf = true;
      hideModal();
      paintBeach(0);
    },
  });
}

function shoreShop() {
  return state.scene === "port" ? (state.port || {}) : (state.shore || {});
}

function shoreTitle() {
  return state.scene === "port" ? "港口" : "海边";
}

function shoreRow(kind, target, id) {
  const shop = shoreShop();
  const items = shop.items || {};
  for (const key of Object.keys(items)) {
    const hit = (items[key] || []).find((row) => row.id === id || (row.kind === kind && String(row.target) === String(target)));
    if (hit) return hit;
  }
  return null;
}

function tapShore(kind, target, id) {
  const row = shoreRow(kind, target, id) || {};
  if (kind === "look") {
    lookShore(target, row);
    return;
  }
  if (!row.can) {
    showHintSheet({ title: row.name || shoreTitle(), body: row.detail || row.note || "这会儿做不了。" });
    return;
  }
  if (kind === "投瓶") {
    showFormSheet({
      title: row.name || "投瓶",
      body: row.detail || "写下要扔进海里的那句。每天最多 3。",
      fields: [
        { id: "body", label: "正文", placeholder: "今晚浪很大", max: 180, empty: "瓶子里要写一句。" },
        { id: "signature", label: "署名", placeholder: "可空", max: 40, optional: true },
      ],
      confirm: "投瓶",
      onConfirm: (vals) => runShore("投瓶", vals.signature ? `${vals.body} — ${vals.signature}` : vals.body),
    });
    return;
  }
  if (kind === "回瓶") {
    const known = String(row.target || target || "").trim();
    showFormSheet({
      title: row.name || "回瓶",
      body: row.detail || "只有你捞到的瓶才能回。",
      fields: known
        ? [{ id: "body", label: "正文", placeholder: "海里见", max: 180, empty: "先写下回一句。" }]
        : [
            { id: "id", label: "编号", placeholder: "1", empty: "先写下瓶子编号。" },
            { id: "body", label: "正文", placeholder: "海里见", max: 180, empty: "先写下回一句。" },
          ],
      confirm: "回瓶",
      onConfirm: (vals) => runShore("回瓶", `${known || vals.id} ${vals.body}`.trim()),
    });
    return;
  }
  if (kind === "看瓶") {
    const known = String(row.target || target || "").trim();
    if (known) {
      runShore("看瓶", known);
      return;
    }
    showFormSheet({
      title: row.name || "看瓶",
      body: row.detail || "写下瓶子编号。",
      fields: [{ id: "id", label: "编号", placeholder: "1", empty: "先写下瓶子编号。" }],
      confirm: "看",
      onConfirm: (vals) => runShore("看瓶", vals.id),
    });
    return;
  }
  if (kind === "投苗") {
    const t = String(row.target || target || "").trim();
    if (/^\d+$/.test(t)) {
      showFormSheet({
        title: row.name || "投苗",
        body: row.detail || "写下要投的品种。深海鱼不能养。",
        fields: [
          { id: "species", label: "品种", placeholder: "灰鲱", max: 24, empty: "先写下要投的苗。" },
        ],
        confirm: "投苗",
        onConfirm: (vals) => runShore("投苗", `${vals.species} ${t}`.trim()),
      });
      return;
    }
  }
  if (kind === "名池") {
    showFormSheet({
      title: row.name || "名池",
      body: row.detail || "给这口池起个名字。",
      fields: [
        { id: "label", label: "池名", placeholder: "薄荷池", max: 40, empty: "先写下池名。" },
      ],
      confirm: "起名",
      onConfirm: (vals) => runShore("名池", `${row.target || target || ""} ${vals.label}`.trim()),
    });
    return;
  }
  showActSheet({
    title: row.name || shoreTitle(),
    body: row.detail || row.note || "点一下就办。",
    confirm: row.price && row.price !== "看" ? String(row.price) : "确认",
    onConfirm: () => runShore(kind, target),
  });
}

async function lookShore(target, row) {
  if (state.busy) return;
  state.busy = true;
  try {
    const data = await api.shoreAct("look", String(target));
    applySnapshot(data);
    renderHud();
    const text = (data.event && data.event.narrative) || (row && (row.detail || row.note)) || "潮水拍了一下岸。";
    showHintSheet({ title: (row && row.name) || shoreTitle(), body: text });
  } catch (err) {
    toast(err.message || "这会儿看不清。");
  } finally {
    state.busy = false;
  }
}

async function meetShaonian() {
  if (state.shaonianMeet || state.busy) return;
  state.shaonianMeet = true;
  paintBeach();
  await act(() => api.shaonianAct("visit"), { keepShaonian: true, quiet: true });
}

function speakShaonian(text) {
  hideModal();
  if (!state.shaonian) state.shaonian = {};
  state.shaonian.line = text || "……";
  state.shaonian.speaker = state.shaonian.speaker || "韶年";
  paintBeach();
}

function shaonianRow(kind, target, id) {
  const rows = (state.shaonian && state.shaonian.choices) || [];
  return rows.find((row) => row.id === id || (row.kind === kind && String(row.target || "") === String(target || ""))) || {};
}

function tapShaonian(kind, target, id) {
  if (kind === "beach") {
    state.shaonianMeet = false;
    state.shoreShelf = true;
    state.beachPeek = true;
    hideModal();
    paintBeach(0);
    return;
  }
  const row = shaonianRow(kind, target, id);
  if (kind === "look") {
    runShaonian(kind, target || row.target || "catalog");
    return;
  }
  if (kind === "omen_gust") {
    // 立绘对话不另弹窗：点不了的原因、执行的结果都用韶年的话说
    if (!row.can) {
      speakShaonian(row.detail || row.note || (state.shaonian && state.shaonian.omen_note) || "这会儿处置不了。");
      return;
    }
    runShaonian("omen_gust", target);
    return;
  }
  if (!row.can) {
    speakShaonian(row.detail || row.note || "这会儿卜不了。");
    return;
  }
  runShaonian(kind, target || row.target || "");
}

async function runShaonian(kind, target) {
  await act(() => api.shaonianAct(kind, target), { keepShaonian: true, quiet: true });
}

async function runShore(kind, target) {
  const listId = state.scene === "port" ? "island-port-list" : "island-shore-list";
  const list = document.getElementById(listId);
  const listTop = list ? list.scrollTop : 0;
  const keep = state.scene === "port" ? { keepPort: true } : { keepShore: true };
  await act(() => api.shoreAct(kind, target), { ...keep, listTop, quiet: true });
}

async function openHui() {
  try {
    const data = await api.hui();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "会厅门还没开。");
  }
  const tabs = (state.hui && state.hui.tabs) || [];
  if (!tabs.some((row) => row.key === state.huiTab)) {
    state.huiTab = (tabs[0] && tabs[0].key) || "ask";
  }
  paintHui();
}

function paintHui(listTop = 0) {
  renderHui(sceneEl(), {
    onAct: tapHui,
    onSwitchTab: (tab) => {
      state.huiTab = tab || "ask";
      hideModal();
      paintHui(0);
    },
    onOpenShelf: () => {
      state.huiShelf = true;
      paintHui(0);
    },
    onCloseShelf: () => {
      state.huiShelf = false;
      hideModal();
      paintHui();
    },
    listTop,
  });
}

function huiRow(kind, target, id) {
  const shop = state.hui || {};
  const items = shop.items || {};
  for (const key of Object.keys(items)) {
    const hit = (items[key] || []).find((row) => row.id === id || (row.kind === kind && String(row.target) === String(target)));
    if (hit) return hit;
  }
  return null;
}

function tapHui(kind, target, id) {
  const shop = state.hui || {};
  const row = huiRow(kind, target, id) || {};
  if (kind === "clerk_rush") {
    if (!row.can) {
      showHintSheet({ title: row.name || "会险", body: row.detail || row.note || shop.rush_note || "这会儿处置不了。" });
      return;
    }
    showActSheet({
      title: row.name || `会险·${target}`,
      body: row.detail || row.note || shop.rush_note || "交完票门口还挤，先处置。",
      confirm: "确认",
      onConfirm: () => runHui("clerk_rush", target),
    });
    return;
  }
  if (kind === "look") {
    lookHui(target, row);
    return;
  }
  if (kind === "donate") {
    if (!row.can) {
      showHintSheet({ title: row.name || "捐基金", body: row.detail || row.note || "口袋不高于岛均，捐不了。" });
      return;
    }
    const max = shop.fund_max || shop.max_donate || "";
    showFormSheet({
      title: "捐进潮汐基金",
      body: row.detail || `票数自己填。最少 ${shop.min_donate || 1}。`,
      fields: [
        { id: "amount", label: "票数", placeholder: max ? String(max) : "50", max: 8, empty: "先写下票数。" },
      ],
      confirm: "捐进去",
      onConfirm: (vals) => runHui("donate", String(vals.amount)),
    });
    return;
  }
  if (kind === "pay_part") {
    if (!row.can) {
      showHintSheet({ title: row.name || "交一部分", body: row.detail || row.note || "这会儿不欠。" });
      return;
    }
    showFormSheet({
      title: row.name || "交一部分",
      body: row.detail || row.note || "自己填票数。",
      fields: [
        { id: "amount", label: "票数", placeholder: "50", max: 8, empty: "先写下票数。" },
      ],
      confirm: "交",
      onConfirm: (vals) => runHui("pay", `${target}:${vals.amount}`),
    });
    return;
  }
  if (kind === "pay") {
    if (!row.can) {
      showHintSheet({ title: row.name || "交", body: row.detail || row.note || "这会儿不欠。" });
      return;
    }
    showActSheet({
      title: row.name || "交清",
      body: row.detail || row.note || "把欠的交上。",
      confirm: "确认交",
      onConfirm: () => runHui("pay", target),
    });
  }
}

async function lookHui(target, row) {
  if (state.busy) return;
  state.busy = true;
  try {
    const data = await api.huiAct("look", String(target));
    applySnapshot(data);
    renderHud();
    const text = (data.event && data.event.narrative) || (row && (row.detail || row.note)) || "阿簿把册子合上。";
    showHintSheet({ title: (row && row.name) || "会厅", body: text });
  } catch (err) {
    toast(err.message || "这会儿看不清。");
  } finally {
    state.busy = false;
  }
}

async function runHui(kind, target) {
  const list = document.getElementById("island-hui-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.huiAct(kind, target), { keepHui: true, listTop, quiet: true });
}

async function openLianli() {
  try {
    const data = await api.lianli();
    applySnapshot(data);
    renderHud();
    if (data.event) showEvent(data.event);
  } catch (err) {
    toast(err.message || "登记处门还没开。");
  }
  const tabs = (state.lianli && state.lianli.tabs) || [];
  if (!tabs.some((row) => row.key === state.lianliTab)) {
    state.lianliTab = (tabs[0] && tabs[0].key) || "desk";
  }
  paintLianli();
}

function paintLianli(listTop = 0) {
  renderLianli(sceneEl(), {
    onAct: tapLianli,
    onSwitchTab: (tab) => {
      state.lianliTab = tab || "desk";
      hideModal();
      paintLianli(0);
    },
    onOpenShelf: () => {
      state.lianliShelf = true;
      paintLianli(0);
    },
    onCloseShelf: () => {
      state.lianliShelf = false;
      hideModal();
      paintLianli();
    },
    listTop,
  });
}

function lianliRow(kind, target, id) {
  const shop = state.lianli || {};
  const items = shop.items || {};
  for (const key of Object.keys(items)) {
    const hit = (items[key] || []).find((row) => row.id === id || (row.kind === kind && String(row.target) === String(target)));
    if (hit) return hit;
  }
  return null;
}

function tapLianli(kind, target, id) {
  const row = lianliRow(kind, target, id) || {};
  if (kind === "desk_jam") {
    if (!row.can) {
      showHintSheet({ title: row.name || "所险", body: row.detail || row.note || (state.lianli && state.lianli.jam_note) || "这会儿处置不了。" });
      return;
    }
    showActSheet({
      title: row.name || `所险·${target}`,
      body: row.note || (state.lianli && state.lianli.jam_note) || "册子乱页，先处置。",
      confirm: "确认",
      onConfirm: () => runLianli("desk_jam", target),
    });
    return;
  }
  if (kind === "look") {
    if (row.can === false) {
      showHintSheet({ title: row.name || "登记处", body: row.detail || row.note || "这会儿还不行。" });
      return;
    }
    lookLianli(target, row);
    return;
  }
  if (kind === "bless") {
    if (!row.can) {
      showHintSheet({ title: row.name || "祝词", body: row.detail || row.note || "这会儿写不了。" });
      return;
    }
    showFormSheet({
      title: row.name || "祝词",
      body: row.note || "写下祝词，只进对方婚书。",
      fields: [
        { id: "body", label: "祝词", type: "textarea", rows: 4, max: 200, min: 2, empty: "祝词至少 2 个字。" },
      ],
      confirm: "留下",
      onConfirm: (vals) => runLianli("bless", `${target}|${vals.body}`),
    });
    return;
  }
  if (kind === "gift") {
    if (!row.can) {
      showHintSheet({ title: row.name || "送礼", body: row.detail || row.note || "这会儿送不了。" });
      return;
    }
    showFormSheet({
      title: row.name || "送礼",
      body: row.note || "写下行囊里的物品名。",
      fields: [
        { id: "item", label: "物品", placeholder: "海玻璃", max: 20, empty: "先写下物品名。" },
      ],
      confirm: "送出",
      onConfirm: (vals) => runLianli("gift", `${target}|${vals.item}`),
    });
    return;
  }
  if (!row.can) {
    showHintSheet({ title: row.name || "连理所", body: row.detail || row.note || "这会儿还不行。" });
    return;
  }
  const pack = kind === "buy"
    ? ["买下", row.detail || row.note || "Tt酱嫁妆柜，不打折。", "确认买"]
    : [row.name || "连理所", row.detail || row.note || "办这一下？", "确认"];
  showActSheet({
    title: pack[0],
    body: pack[1],
    confirm: pack[2],
    onConfirm: () => runLianli(kind, target),
  });
}

async function lookLianli(target, row) {
  if (state.busy) return;
  state.busy = true;
  try {
    const data = await api.lianliAct("look", String(target));
    applySnapshot(data);
    renderHud();
    const text = (data.event && data.event.narrative) || (row && (row.detail || row.note)) || "理枝把册子合上。";
    showHintSheet({ title: (row && row.name) || "登记处", body: text });
  } catch (err) {
    toast(err.message || "这会儿看不清。");
  } finally {
    state.busy = false;
  }
}

async function runLianli(kind, target) {
  const list = document.getElementById("island-lianli-list");
  const listTop = list ? list.scrollTop : 0;
  await act(() => api.lianliAct(kind, target), { keepLianli: true, listTop, quiet: true });
}

async function openLighthouse() {
  try {
    const data = await api.lighthouse();
    applySnapshot(data);
    renderHud();
  } catch (err) {
    toast(err.message || "塔门还没开。");
  }
  await paintLighthouse();
}

async function paintLighthouse() {
  const { renderLighthouse } = await lighthouseScene();
  renderLighthouse(sceneEl(), { onAct: tapLighthouse, onMeet: meetLighthouse });
}

async function meetLighthouse() {
  if (state.lighthouseMeet || state.busy) return;
  state.lighthouseMeet = true;
  await paintLighthouse();
  await act(() => api.lighthouseAct("visit"), { keepLighthouse: true, quiet: true });
}

function lighthouseChoice(kind) {
  const shop = state.lighthouse || {};
  return (shop.choices || []).find((row) => row.id === kind) || null;
}

function tapLighthouse(kind, target) {
  const shop = state.lighthouse || {};
  if (kind === "beacon_gust") {
    const actions = shop.beacon_actions || [];
    const act = actions.find((row) => row.action === target) || {};
    if (!act.can) {
      showHintSheet({ title: `灯险·${target}`, body: act.disabled_reason || shop.beacon_note || "这会儿处置不了。" });
      return;
    }
    showActSheet({
      title: `灯险·${target}`,
      body: act.hint || shop.beacon_note || "塔窗还在晃。",
      confirm: "确认",
      onConfirm: () => runLighthouse("beacon_gust", target),
    });
    return;
  }
  const row = lighthouseChoice(kind);
  if (kind === "light") {
    if (row && !row.can) {
      showHintSheet({ title: "点一盏守夜灯", body: row.detail || row.note || "灯油钱不够。" });
      return;
    }
    showFormSheet({
      title: "点一盏守夜灯",
      body: "名牌和愿望会挂上灯廊，全岛看得见。别写现实隐私。15 票，回 4 精力。",
      fields: [
        { id: "who", label: "给谁点的", placeholder: "妈妈", max: 24, empty: "先写下给谁点的。" },
        { id: "wish", label: "求什么", placeholder: "平安", max: 48, empty: "先写下求什么。" },
      ],
      confirm: "确认点灯",
      onConfirm: (vals) => runLighthouse("light", `${vals.who} | ${vals.wish}`),
    });
    return;
  }
  if (kind === "entrust") {
    showFormSheet({
      title: "托付旧事",
      body: "东西你留着，话记下。不要填写现实隐私。",
      fields: [
        { id: "text", label: "一件旧事", placeholder: "一把旧钥匙", max: 120, empty: "先写下一件旧事。" },
      ],
      confirm: "记下",
      onConfirm: (vals) => runLighthouse("entrust", vals.text),
    });
    return;
  }
  if (kind === "fulfill") {
    const open = (shop.lights || []).filter((item) => !item.fulfilled);
    if (!open.length) {
      showHintSheet({ title: "还愿", body: (row && (row.detail || row.note)) || "还没有自己点着的灯。" });
      return;
    }
    showPickSheet({
      title: "还愿",
      body: "在自己的灯旁记一个成了。",
      options: open.map((item) => ({
        id: String(item.id),
        label: `第 ${item.id} 盏 · 给${item.label}，求${item.wish}`,
      })),
      onConfirm: (id) => runLighthouse("fulfill", id),
    });
    return;
  }
  if (!row || !row.can) {
    showHintSheet({
      title: (row && row.label) || "灯塔",
      body: (row && (row.detail || row.note)) || "这会儿还不行。",
    });
    return;
  }
  if (row.confirm) {
    showActSheet({
      title: row.label,
      body: row.detail || row.note,
      confirm: row.confirm,
      onConfirm: () => runLighthouse(kind, ""),
    });
    return;
  }
  runLighthouse(kind, "");
}

async function runLighthouse(kind, target) {
  await act(() => api.lighthouseAct(kind, target), { keepLighthouse: true, quiet: true });
}

function startQuarryTick() {
  stopQuarryTick();
  quarryTimer = window.setInterval(() => {
    if (state.scene !== "quarry" || state.busy) return;
    const ready = tickQuarry(1);
    const list = document.getElementById("island-quarry-list");
    paintQuarry(list ? list.scrollTop : 0);
    if (!ready) return;
    api.quarry().then((data) => {
      applySnapshot(data);
      renderHud();
      const after = document.getElementById("island-quarry-list");
      paintQuarry(after ? after.scrollTop : 0);
    }).catch(() => {});
  }, 1000);
}

function stopQuarryTick() {
  if (quarryTimer) window.clearInterval(quarryTimer);
  quarryTimer = 0;
}

async function buyShopSku(item, qty = 1) {
  if (!item) return;
  const n = Math.max(1, Math.min(24, Number(qty) || 1));
  const listTop = shopListTop();
  await act(() => api.shopBuy(item.id, n), { keepShop: true, listTop, quiet: true });
}

function tapGrass() {
  closePlant();
  hideModal();
  if (duesBlocked()) {
    toast("欠岸税或岸维，交清才能开垦。先去潮生会。");
    return;
  }
  const snap = landSnap();
  if (!snap) {
    toast("这块还不能开垦。");
    return;
  }
  if (snap.clearing) {
    const label = [snap.clearing_label, "开垦中", snap.clearing_eta].filter(Boolean).join(" · ");
    toast(label);
    return;
  }
  if (!snap.offer) {
    toast("现在不能开垦。");
    return;
  }
  showExpandSheet(snap, { onConfirm: confirmExpand });
}

async function confirmExpand() {
  await act(() => api.expand(state.yard || "home"));
}

function tapPlot(token) {
  const plot = plotByToken(token);
  if (!plot) return;
  state.selectedSlot = token;
  closePlant();
  hideModal();
  if (plot.state === "clearing") {
    toast(plot.detail || "开垦中");
    return;
  }
  if (plot.can_sow || plot.state === "fallow") {
    openPlant();
    return;
  }
  if (plot.state === "growing" || plot.state === "tending") {
    const acts = careActs(plot);
    if (!acts.length) {
      toast("这一茬打理、浇水、施肥都做过了。等它熟再点这块地。");
      return;
    }
    showCareSheet(plot, { onAct: (kind) => careAct(kind, token) });
    return;
  }
  if (plot.state === "ready") {
    const acts = careActs(plot);
    if (acts.length === 1 && acts[0].id === "harvest") {
      act(() => api.harvest(token));
      return;
    }
    showCareSheet(plot, { onAct: (kind) => careAct(kind, token) });
    return;
  }
  if (plot.state === "overripe") {
    showCareSheet(plot, { onAct: (kind) => careAct(kind, token) });
    return;
  }
  toast(plot.detail || "这块地现在点不了。");
}

async function careAct(kind, token) {
  const fn = {
    tend: () => api.tend(token),
    water: () => api.water(token),
    fertilize: () => api.fertilize(token),
    harvest: () => api.harvest(token),
    compost: () => api.compost(token),
    shake: () => api.shake(token),
  }[kind];
  if (!fn) return;
  await act(fn);
}

function openPlant() {
  state.plantOpen = true;
  hideSheet();
  hideModal();
  renderPlantPanel(plantEl(), {
    onSelect: (key) => {
      state.plantKey = key;
      openPlant();
    },
    onPlant: sowSelected,
    onClose: closePlant,
  });
}

function closePlant() {
  state.plantOpen = false;
  hidePlantPanel(plantEl());
}

function switchYard(yard) {
  state.yard = yard || "home";
  state.yardPage = 0;
  state.selectedSlot = null;
  closePlant();
  hideModal();
  syncHomeChrome();
}

async function sowSelected(crop) {
  if (!crop) {
    toast("先点一块空地。");
    return;
  }
  const plot = plotByToken(state.selectedSlot);
  if (!plot || !plot.can_sow) {
    toast("先点一块空地。");
    return;
  }
  await act(() => api.sow(plotToken(plot), crop.name || crop.key), { keepPlant: false });
}

async function harvestAll() {
  await careBatch("harvest");
}

async function careBatch(kind) {
  const jobs = {
    harvest: { pick: ripeYard, call: (plot) => api.harvest(plotToken(plot)), many: "一键收获", one: "收获", empty: "还没有成熟的作物。" },
    water: { pick: thirstyYard, call: (plot) => api.water(plotToken(plot)), many: "一键浇水", one: "浇水", empty: "没有能浇的地。" },
    tend: { pick: () => yardPlots().filter((p) => p.can_tend), call: (plot) => api.tend(plotToken(plot)), many: "一键打理", one: "打理", empty: "没有待打理的地。" },
    fertilize: { pick: () => yardPlots().filter((p) => p.can_fertilize), call: (plot) => api.fertilize(plotToken(plot)), many: "一键施肥", one: "施肥", empty: "没有能施肥的地。堆肥或粪便不够也会停。" },
  };
  const job = jobs[kind];
  if (!job) return;
  const ready = job.pick();
  if (!ready.length) {
    toast(job.empty);
    return;
  }
  await runPlotBatch(ready, job.call, job.many, job.one);
}

async function runPlotBatch(plots, fn, manyTitle, oneTitle) {
  if (state.busy) return;
  state.busy = true;
  closePlant();
  hideModal();
  try {
    let last = null;
    const notes = [];
    for (const plot of plots) {
      last = await fn(plot);
      applySnapshot(last);
      if (last.event && last.event.narrative) notes.push(last.event.narrative);
    }
    renderHud();
    if (notes.length) {
      showEvent({
        title: notes.length > 1 ? manyTitle : oneTitle,
        narrative: notes.join("\n"),
        kind: "farm",
      });
    }
    await enterScene("yards", { quiet: true });
  } catch (err) {
    toast(err.message || "这次没做成。");
    await enterScene("yards", { quiet: true });
  } finally {
    state.busy = false;
  }
}

function closeBag() {
  hideSheet();
  state.tab = "map";
  markDock("");
  if (state.scene !== "map") {
    setBagChip(true);
    setBackChip(true, () => enterScene(state.backTo || "map"));
  }
}

function bagHandlers() {
  return { onEat: eatItem, onVend: tapVend, onClose: closeBag };
}

async function eatItem(item) {
  await act(() => api.eat(item), { keepTab: true });
}

function tapVend(item) {
  if (!item) return;
  if (item.can_vend === false) {
    toast("这件不能从行囊卖掉。家具回小屋卖掉。");
    return;
  }
  showVendSheet(item, { onConfirm: () => vendItem(item) });
}

async function vendItem(item) {
  const name = (item && (item.name || item.item)) || "";
  if (!name) return;
  await act(() => api.vend(name, 1), { keepTab: true });
}

async function act(fn, { refreshScene = false, keepPlant = false, keepTab = false, keepShop = false, keepWorkshop = false, keepQuarry = false, keepBar = false, keepWriters = false, keepAtelier = false, keepHall = false, keepEatery = false, keepMarket = false, keepTing = false, keepHui = false, keepHut = false, keepLianli = false, keepShore = false, keepPort = false, keepLighthouse = false, keepLili = false, keepClinic = false, keepShaonian = false, listTop = null, quiet = false } = {}) {
  if (state.busy) return;
  state.busy = true;
  try {
    const data = await fn();
    applySnapshot(data);
    renderHud();
    if (data.event && !quiet) showEvent(data.event);
    else if (quiet && data.event && data.event.narrative && !keepLighthouse && !keepHall && !keepClinic && !keepShaonian && !keepLili) toast(data.event.narrative);
    if (!keepPlant) closePlant();
    else state.plantOpen = true;
    if (keepTab) {
      if (state.tab === "bag") renderBag(sheetEl(), bagHandlers());
      return;
    }
    if (keepShop && state.scene === "shop") {
      paintShop(listTop);
      return;
    }
    if (keepLili && state.scene === "lili") {
      if (data.event && data.event.narrative && state.lili) {
        state.lili.line = data.event.narrative;
        state.lili.speaker = data.event.speaker || "栗栗";
      }
      paintLili();
      return;
    }
    if (keepClinic && state.scene === "clinic") {
      if (data.event && data.event.narrative && state.clinic) {
        state.clinic.line = data.event.narrative;
        state.clinic.speaker = data.event.speaker || "桥桥";
      }
      paintClinic();
      return;
    }
    if (keepWorkshop && state.scene === "workshop") {
      paintWorkshop(listTop);
      return;
    }
    if (keepQuarry && state.scene === "quarry") {
      paintQuarry(listTop);
      return;
    }
    if (keepBar && state.scene === "bar") {
      paintBar(listTop);
      return;
    }
    if (keepWriters && state.scene === "writers") {
      paintWriters(listTop);
      return;
    }
    if (keepAtelier && state.scene === "atelier") {
      paintAtelier(listTop);
      return;
    }
    if (keepHall && state.scene === "hall") {
      if (data.event && data.event.narrative && state.hall) {
        state.hall.line = data.event.narrative;
        state.hall.speaker = data.event.speaker || "小橘";
      }
      paintHall();
      return;
    }
    if (keepEatery && state.scene === "eatery") {
      paintEatery(listTop);
      return;
    }
    if (keepMarket && state.scene === "market_stalls") {
      paintMarket(listTop);
      return;
    }
    if (keepTing && state.scene === "ting") {
      paintTing(listTop);
      return;
    }
    if (keepHui && state.scene === "hui") {
      paintHui(listTop);
      return;
    }
    if (keepHut && state.scene === "hut") {
      paintHut(listTop);
      return;
    }
    if (keepPort && state.scene === "port") {
      paintPort(listTop);
      return;
    }
    if (keepShaonian && state.scene === "beach") {
      if (data.event && data.event.narrative && state.shaonian) {
        state.shaonian.line = data.event.narrative;
        state.shaonian.speaker = data.event.speaker || "韶年";
      }
      paintBeach();
      return;
    }
    if (keepShore && state.scene === "beach") {
      paintBeach(listTop);
      return;
    }
    if (keepLianli && state.scene === "lianli") {
      paintLianli(listTop);
      return;
    }
    if (keepLighthouse && state.scene === "lighthouse") {
      if (data.event && data.event.narrative && state.lighthouse) {
        state.lighthouse.line = data.event.narrative;
        state.lighthouse.speaker = data.event.speaker || "不醒";
      }
      await paintLighthouse();
      return;
    }
    if (refreshScene || LIVE_SCENES.includes(state.scene)) {
      await enterScene(state.scene, { quiet: true });
    }
  } catch (err) {
    const msg = err.message || "这次没做成。";
    if (keepHall && state.scene === "hall") speakHall(msg);
    else if (keepClinic && state.scene === "clinic") speakClinic(msg);
    else if (keepLili && state.scene === "lili") speakLili(msg);
    else if (keepShaonian && state.scene === "beach") speakShaonian(msg);
    else toast(msg);
    if (state.scene === "yards" && state.plantOpen) openPlant();
  } finally {
    state.busy = false;
  }
}

function startGrowTick() {
  stopGrowTick();
  growTimer = window.setInterval(async () => {
    if (state.scene !== "yards" || state.busy) return;
    const matured = tickGrow(1);
    syncHomeChrome();
    if (!matured) return;
    try {
      const data = await api.farm();
      applySnapshot(data);
      renderHud();
      syncHomeChrome();
      if (state.plantOpen) openPlant();
    } catch {
      /* 下一秒再试 */
    }
  }, 1000);
}

function stopGrowTick() {
  if (growTimer) window.clearInterval(growTimer);
  growTimer = 0;
}

function hideSheet({ instant = false } = {}) {
  const sheet = sheetEl();
  if (!sheet) return;
  const finish = () => {
    if (sheet._popTimer) {
      window.clearTimeout(sheet._popTimer);
      sheet._popTimer = 0;
      sheet._popOut = false;
    }
    sheet.hidden = true;
    sheet.classList.remove("is-bag", "is-climate", "is-pop", "is-out");
    document.body.classList.remove("is-bag-open", "is-climate-open");
    sheet.innerHTML = "";
  };
  if (instant || sheet.hidden || !(sheet.classList.contains("is-bag") || sheet.classList.contains("is-climate"))) {
    finish();
    return;
  }
  popOut(sheet, finish);
}

function markDock(tab) {
  document.querySelectorAll("#island-dock [data-tab]").forEach((btn) => {
    btn.classList.toggle("is-on", btn.getAttribute("data-tab") === tab);
  });
}

function setYardsChrome(on) {
  document.body.classList.toggle("is-yards", on);
  const bar = document.getElementById("island-actionbar");
  if (bar && on) {
    bar.hidden = true;
    bar.innerHTML = "";
  }
  const dock = document.getElementById("island-dock");
  if (dock) dock.hidden = true;
}

async function openTab(tab) {
  if (tab !== "bag") return;
  const sheet = sheetEl();
  if (state.tab === "bag" && sheet && !sheet.hidden) {
    closeBag();
    return;
  }
  state.tab = "bag";
  state.bagPage = 0;
  markDock("bag");
  closePlant();
  setBagChip(false);
  setBackChip(false);
  renderBag(sheet, bagHandlers());
}

async function startFromSnapshot(data, scene) {
  applySnapshot(data);
  renderHud();
  if (!data || !data.enrolled) {
    hideBootVeil();
    showGate();
    const enrollForm = document.getElementById("island-enroll-form");
    if (enrollForm) enrollForm.classList.remove("island-hidden");
    toast("先起一个岛上的名字。");
    return;
  }
  showPlay();
  try {
    if (data.event && scene === "home") showEvent(data.event);
  } catch {
    /* 弹窗失败不挡进图 */
  }
  try {
    await enterScene(scene || "map");
  } catch (err) {
    toast(err.message || "地图没能打开。");
    const root = sceneEl();
    if (root) {
      try {
        renderMap(root, { onOpen: enterScene });
      } catch {
        if (window.__islandBoot) window.__islandBoot.fallbackScene(err.message);
      }
    }
  }
  warmScenesLater();
}

function bindDock() {
  mountDates(enterScene);
  mountHearts();
  bindBgmChip();
  const bag = document.getElementById("island-bag-chip");
  if (bag) bag.addEventListener("click", () => openTab("bag"));
  const dock = document.getElementById("island-dock");
  if (dock) {
    dock.addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-tab]");
      if (btn) openTab(btn.getAttribute("data-tab"));
    });
  }
  document.getElementById("island-scene").addEventListener("click", (ev) => {
    const link = ev.target.closest("[data-href]");
    if (link) {
      window.location.href = link.getAttribute("data-href");
      return;
    }
    const pin = ev.target.closest("[data-go]");
    if (pin) {
      const go = pin.getAttribute("data-go");
      if (go && isIslandScene(go)) enterScene(go);
    }
  });
  const ribbon = document.getElementById("island-ribbon");
  if (ribbon) {
    ribbon.addEventListener("click", (ev) => {
      const go = ev.target.closest("[data-go]");
      if (go) enterScene(go.getAttribute("data-go"));
    });
  }
}

/** 点状态木牌（左：影信饱食…；右：工分票等级岛缘）打开「这一号」。 */
function bindProfileChips() {
  ["island-stats", "island-status"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.setAttribute("role", "button");
    el.setAttribute("tabindex", "0");
    const open = () => openProfile({ onChange: renderHud });
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      open();
    });
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        open();
      }
    });
  });
}

async function start() {
  startEmojiSvg();
  bindDock();
  bindProfileChips();
  window.__islandApp = true;
  window.__islandStart = startFromSnapshot;
  if (window.__islandPending) {
    const pending = window.__islandPending;
    window.__islandPending = null;
    await startFromSnapshot(pending.data, pending.scene);
    return;
  }
  const key = loadKey();
  if (!key) {
    showGate();
    return;
  }
  showBootVeil("正在进入…");
  const enterBtn = document.getElementById("island-enter");
  window.__islandBusy = true;
  if (enterBtn) {
    enterBtn.disabled = true;
    enterBtn.textContent = "正在进入…";
  }
  if (window.__islandBoot && window.__islandBoot.hint) {
    window.__islandBoot.hint("正在进入地图。");
  }
  try {
    await bootFromServer();
  } catch (err) {
    hideBootVeil();
    if (err.code === "NOT_ENROLLED") {
      showGate();
      document.getElementById("island-enroll-form").classList.remove("island-hidden");
      toast("先起一个岛上的名字。");
      return;
    }
    showGate();
    toast(err.message || "没能读到存档。再点一次进入地图。");
  } finally {
    window.__islandBusy = false;
    if (enterBtn) {
      enterBtn.disabled = false;
      enterBtn.textContent = "进入地图";
    }
    if (window.__islandBoot && window.__islandBoot.hint) {
      window.__islandBoot.hint("");
    }
  }
}

window.addEventListener("pageshow", () => {
  if (state.enrolled) {
    api.me().then((data) => {
      applySnapshot(data);
      renderHud();
      if (state.scene === "yards") syncHomeChrome();
    }).catch(() => {});
  }
});

start().catch((error) => {
  hideBootVeil();
  showGate();
  toast((error && error.message) || "地图没能打开。再点一次进入地图。");
});
