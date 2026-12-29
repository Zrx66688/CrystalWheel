/* Crystal Wheel · 掌舵 —— 手机端控制逻辑（左下虚拟方向盘 + 右下线性踏板 + 中央仪表盘 + 视野触控板） */
(() => {
'use strict';

/* ================= 常量 ================= */
// lock = 方向盘总行程（左右满舵合计），默认欧卡2 为 1080°；屏幕盘与游戏严格 1:1（每侧 ±lock/2）
// 手指绕圆心转多少度，屏幕方向盘就转多少度，游戏里也转多少度；没有可变转向比，可绕多圈
// deadzone / curve 保持 0 / 1.00 即严格线性对应；调大仅作柔化手感用
const PRESETS = [
  { id: 'standard', name: '标准', sub: '通用均衡 · 什么都好开',              lock: 900,  deadzone: 0, curve: 1.0,  pedalCurve: 1.0 },
  { id: 'truck',    name: '卡车', sub: '欧卡 · 美卡 · 转向沉稳、小油门细腻',   lock: 1080, deadzone: 0, curve: 1.0,  pedalCurve: 1.0 },
  { id: 'rally',    name: '拉力', sub: 'WRC · 尘埃 · 小幅打满、反打及时',      lock: 540,  deadzone: 0, curve: 1.0,  pedalCurve: 1.0 },
  { id: 'track',    name: '赛道', sub: '神力科莎 · F1 · 精准细腻',             lock: 540,  deadzone: 0, curve: 1.0,  pedalCurve: 1.0 },
  { id: 'offroad',  name: '越野', sub: '泥地碎石 · 大角度、转向幅度大',        lock: 900,  deadzone: 0, curve: 1.0,  pedalCurve: 1.0 },
  { id: 'casual',   name: '轻松', sub: '地平线 · 极品飞车 · GTA · 轻盈好开',   lock: 720,  deadzone: 0, curve: 1.0,  pedalCurve: 1.0 },
];
// 界面配色风格：只影响手机端界面颜色，不影响游戏
const THEMES = [
  { id: 'sakura',  name: '樱粉', c1: '#ffa1d6', c2: '#c3b1ff' },
  { id: 'rose',    name: '玫瑰', c1: '#ff8fb3', c2: '#ffc48f' },
  { id: 'mint',    name: '薄荷', c1: '#8fe8c9', c2: '#8fd3ff' },
  { id: 'sky',     name: '晴空', c1: '#8fc8ff', c2: '#b3a6ff' },
  { id: 'champ',   name: '香槟', c1: '#ffd28f', c2: '#ff9fc4' },
  { id: 'lilac',   name: '冰紫', c1: '#c7a6ff', c2: '#ff9fd6' },
  { id: 'lime',    name: '青柠', c1: '#c6ef8f', c2: '#7fe0d0' },
  { id: 'coral',   name: '珊瑚', c1: '#ff9f8f', c2: '#ffd08a' },
];
/* ---------- 键盘按键表（keyId 与服务端 KEY_DEFS 一一对应） ---------- */
const KEY_GROUPS = [
  { id: 'common', name: '常用' },
  { id: 'letters', name: '字母' },
  { id: 'digits', name: '数字' },
  { id: 'fkeys', name: 'F 键' },
  { id: 'others', name: '其他' },
];
// 左右转向灯默认走虚拟手柄 LB / RB，也可在设置里改成任意键盘按键
const PAD_KEY_DEFS = {
  PAD_LB: { id: 'PAD_LB', label: '手柄 LB（左转灯）', short: 'LB', group: 'pad' },
  PAD_RB: { id: 'PAD_RB', label: '手柄 RB（右转灯）', short: 'RB', group: 'pad' },
};
const KEY_DEFS = {};
function defKey(id, label, short, group) { KEY_DEFS[id] = { id, label, short: short || label, group }; }
(function buildKeyDefs() {
  [
    ['Space', '空格', '空格'], ['Enter', '回车', 'Enter'], ['Escape', 'Esc', 'Esc'], ['Tab', 'Tab', 'Tab'],
    ['Backspace', '退格', 'Bksp'], ['PageUp', 'Page Up', 'PgUp'], ['PageDown', 'Page Down', 'PgDn'],
    ['Home', 'Home', 'Home'], ['End', 'End', 'End'], ['Insert', 'Insert', 'Ins'], ['Delete', 'Delete', 'Del'],
    ['ArrowUp', '↑ 方向键', '↑'], ['ArrowDown', '↓ 方向键', '↓'], ['ArrowLeft', '← 方向键', '←'],
    ['ArrowRight', '→ 方向键', '→'], ['CapsLock', 'CapsLock', 'Caps'],
  ].forEach((a) => defKey(a[0], a[1], a[2], 'common'));
  for (const ch of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') defKey('Key' + ch, ch, ch, 'letters');
  for (const d of '1234567890') defKey('Digit' + d, d, d, 'digits');
  for (let i = 1; i <= 12; i++) defKey('F' + i, 'F' + i, 'F' + i, 'fkeys');
  [
    ['Minus', '- 减号', '-'], ['Equal', '= 等号', '='], ['BracketLeft', '[ 左括号', '['], ['BracketRight', '] 右括号', ']'],
    ['Semicolon', '; 分号', ';'], ['Quote', "' 引号", "'"], ['Backquote', '` 反引号', '`'], ['Backslash', '\\ 反斜杠', '\\'],
    ['Comma', ', 逗号', ','], ['Period', '. 句号', '.'], ['Slash', '/ 斜杠', '/'],
    ['Numpad0', '小键盘 0', 'Num0'], ['Numpad1', '小键盘 1', 'Num1'], ['Numpad2', '小键盘 2', 'Num2'], ['Numpad3', '小键盘 3', 'Num3'],
    ['Numpad4', '小键盘 4', 'Num4'], ['Numpad5', '小键盘 5', 'Num5'], ['Numpad6', '小键盘 6', 'Num6'], ['Numpad7', '小键盘 7', 'Num7'],
    ['Numpad8', '小键盘 8', 'Num8'], ['Numpad9', '小键盘 9', 'Num9'],
    ['NumpadAdd', '小键盘 +', 'Num+'], ['NumpadSubtract', '小键盘 -', 'Num-'], ['NumpadMultiply', '小键盘 *', 'Num*'],
    ['NumpadDivide', '小键盘 ÷', 'Num/'], ['NumpadDecimal', '小键盘 .', 'Num.'], ['NumpadEnter', '小键盘回车', 'NumEnt'],
    ['NumLock', 'NumLock', 'NumLk'], ['ScrollLock', 'ScrollLock', 'ScrLk'], ['PrintScreen', 'PrintScreen', 'PrtSc'],
    ['ControlLeft', '左 Ctrl', 'LCtrl'], ['ControlRight', '右 Ctrl', 'RCtrl'],
    ['ShiftLeft', '左 Shift', 'LShift'], ['ShiftRight', '右 Shift', 'RShift'],
    ['AltLeft', '左 Alt', 'LAlt'], ['AltRight', '右 Alt', 'RAlt'],
    ['MetaLeft', '左 Win', 'LWin'], ['MetaRight', '右 Win', 'RWin'], ['ContextMenu', '菜单键', 'Menu'],
  ].forEach((a) => defKey(a[0], a[1], a[2], 'others'));
})();

const DEFAULT_KEYMAP = {
  lb: 'PAD_LB', rb: 'PAD_RB',
  hazard: 'KeyF', wipers: 'KeyP', horn: 'KeyH', parking: 'Space', camera: 'Digit9',
  headlight: 'KeyL', flash: 'KeyJ', beacon: 'KeyO', lanekeep: 'Numpad0', acc: 'KeyC',
  trailer: 'KeyT', interact: 'Enter', engine: 'KeyE', map: 'KeyM',
  airhorn: 'KeyN', diff: 'KeyV', axle: 'KeyU', dashinfo: 'KeyI',
  cruiseup: 'PageUp', cruisedown: 'PageDown', gearup: 'ShiftRight', geardown: 'ControlRight',
};
const KEYMAP_ROWS = [
  { id: 'lb', name: '左转向灯' }, { id: 'rb', name: '右转向灯' },
  { id: 'hazard', name: '双闪' }, { id: 'wipers', name: '雨刷' }, { id: 'horn', name: '喇叭（按住）' },
  { id: 'parking', name: '手刹（按住）' }, { id: 'camera', name: '视角切换' },
  { id: 'headlight', name: '大灯 / 灯光模式' }, { id: 'flash', name: '短亮远光（闪灯）' }, { id: 'beacon', name: '爆闪灯' },
  { id: 'lanekeep', name: '车道保持' }, { id: 'acc', name: 'ACC 巡航（定速开关）' },
  { id: 'trailer', name: '挂车连接 / 分离' }, { id: 'interact', name: '交互（休息 / 确认）' },
  { id: 'engine', name: '点火 / 熄火' }, { id: 'map', name: '世界地图' },
  { id: 'airhorn', name: '气喇叭（按住）' }, { id: 'diff', name: '差速锁' },
  { id: 'axle', name: '升降车轴' }, { id: 'dashinfo', name: '仪表显示模式' },
  { id: 'cruiseup', name: '定速巡航 ＋ 加速' }, { id: 'cruisedown', name: '定速巡航 － 减速' },
  { id: 'gearup', name: '升档（换挡滑块）' }, { id: 'geardown', name: '降档（换挡滑块）' },
];
// 主界面功能按钮：btn 走虚拟手柄 LB/RB；key 走键盘动作 id（可在设置里改键）
const BUILTIN_ACTIONS = [
  { id: 'lb', btn: 'lb', ico: '◀', label: '左转灯', mode: 'pulse' },
  { id: 'rb', btn: 'rb', ico: '▶', label: '右转灯', mode: 'pulse' },
  { id: 'hazard', ico: '△', label: '双闪', mode: 'pulse' },
  { id: 'wipers', ico: '≋', label: '雨刷', mode: 'pulse' },
  { id: 'horn', ico: '◉', label: '喇叭', mode: 'hold' },
  { id: 'parking', ico: 'P', label: '手刹', mode: 'hold' },
  { id: 'camera', ico: '◎', label: '视角', mode: 'pulse' },
  { id: 'headlight', ico: '☀', label: '大灯', mode: 'pulse' },
  { id: 'flash', ico: '↯', label: '短亮远光', mode: 'pulse' },
  { id: 'beacon', ico: '✸', label: '爆闪灯', mode: 'pulse' },
  { id: 'lanekeep', ico: '⊣', label: '车道保持', mode: 'pulse' },
  { id: 'acc', ico: 'A', label: 'ACC巡航', mode: 'pulse' },
  // 备选按键：默认不占主界面，可在「调整按键顺序」的备选栏里拖入替换任意按键
  { id: 'trailer', ico: '⛓', label: '挂车连接', mode: 'pulse' },
  { id: 'interact', ico: '↵', label: '交互', mode: 'pulse' },
  { id: 'engine', ico: '⚡', label: '点火熄火', mode: 'pulse' },
  { id: 'map', ico: '▦', label: '世界地图', mode: 'pulse' },
  { id: 'airhorn', ico: '◈', label: '气喇叭', mode: 'hold' },
  { id: 'diff', ico: '⊞', label: '差速锁', mode: 'pulse' },
  { id: 'axle', ico: '⇅', label: '升降车轴', mode: 'pulse' },
  { id: 'dashinfo', ico: '▤', label: '仪表信息', mode: 'pulse' },
];
// 左右转向灯固定在方向盘左右两侧（虚拟手柄 LB / RB）
// 方向盘正上方四键默认布局（与右侧「视野」对称），换位模式下可与中央按键任意互换
const WHEEL_KEYS = ['headlight', 'lanekeep', 'horn', 'camera'];
const WHEEL_SLOTS = WHEEL_KEYS.length;
// 主界面中央按键网格：默认 6 个内置键 + 2 个自定义空位（默认排在最末），固定两行；拖动换位时可跨区互换
const SLOT_IDS = ['slot1', 'slot2'];
const ACTION_ORDER_DEFAULT = ['hazard', 'wipers', 'parking', 'flash', 'beacon', 'acc', 'slot1', 'slot2'];
const ACTION_ORDER_LEGACY = ['slot1', 'slot2', 'hazard', 'wipers', 'horn', 'parking', 'camera', 'headlight', 'flash', 'beacon', 'lanekeep', 'acc'];
// 小屏自动收起次要按键（优先收起这些，已配置的空位与自定义按键不收起）
const SLIM_HIDE_ORDER = ['flash', 'beacon', 'acc', 'parking', 'wipers', 'hazard', 'dashinfo', 'axle', 'diff', 'map', 'airhorn', 'interact', 'engine', 'trailer'];
const ACTION_RE = /^[a-z][a-z0-9_]{1,23}$/;
const MAX_CUSTOM = 8;
function keyDef(k) { return KEY_DEFS[k] || PAD_KEY_DEFS[k] || null; }
function validKeyId(k) { return typeof k === 'string' && !!keyDef(k); }
function validKeyboardKeyId(k) { return typeof k === 'string' && !!KEY_DEFS[k]; }
function keyShort(k) { const d = keyDef(k); return d ? d.short : (k || '—'); }
function keyLong(k) { const d = keyDef(k); return d ? d.label : (k || '未设置'); }
function padActionUsesKeyboard(a) {
  const kid = cfg.keymap[a] || DEFAULT_KEYMAP[a];
  return !(kid === 'PAD_LB' || kid === 'PAD_RB');
}
function normalizeCustom(arr) {
  const out = [];
  const seen = {};
  if (!Array.isArray(arr)) return out;
  for (const it of arr) {
    if (!it || typeof it !== 'object') continue;
    const id = String(it.id || '');
    if (!/^c[0-9a-z_]{1,12}$/.test(id) || seen[id]) continue;
    seen[id] = 1;
    const label = String(it.label || '').trim().slice(0, 8) || '自定义';
    out.push({ id, label, mode: it.mode === 'hold' ? 'hold' : 'pulse' });
    if (out.length >= MAX_CUSTOM) break;
  }
  return out;
}
function normalizeKeymap(raw, custom) {
  const km = Object.assign({}, DEFAULT_KEYMAP);
  if (raw && typeof raw === 'object') {
    for (const a in raw) {
      if (!ACTION_RE.test(a)) continue;
      const ok = (a === 'lb' || a === 'rb') ? validKeyId(raw[a]) : validKeyboardKeyId(raw[a]);
      if (!ok) continue;
      if (a.indexOf('gear') === 0 && a !== 'gearup' && a !== 'geardown') continue;
      km[a] = raw[a];
    }
  }
  const used = new Set(Object.values(km));
  for (const c of custom) {
    if (!validKeyId(km[c.id])) {
      const pick = ['KeyU', 'KeyI', 'KeyY', 'KeyT', 'KeyG', 'KeyV', 'KeyB', 'KeyM', 'F6', 'F7', 'F8', 'KeyZ', 'KeyX', 'KeyN', 'KeyJ', 'KeyK'].find((k) => !used.has(k)) || 'KeyU';
      km[c.id] = pick;
      used.add(pick);
    }
  }
  const allowed = new Set(Object.keys(DEFAULT_KEYMAP).concat(custom.map((c) => c.id), SLOT_IDS));
  // 用户新增的备选按键键位保存在 cfg.candidates 里，不进 keymap
  for (const a of Object.keys(km)) {
    if (!allowed.has(a)) delete km[a];
  }
  for (const sid of SLOT_IDS) { if (!validKeyId(km[sid])) delete km[sid]; }
  return km;
}
function normalizeSlotLabels(raw) {
  const out = ['', ''];
  if (Array.isArray(raw)) {
    for (let i = 0; i < SLOT_IDS.length; i++) {
      out[i] = String(raw[i] || '').trim().slice(0, 8);
    }
  }
  return out;
}
/* ================= 界面自由布局（位置 + 缩放）配置 ================= */
// 每一块 UI 都能独立改位置与大小；顺序即顶部选择器顺序
const UIE_KEYS = ['topbar', 'wheelKeys', 'wheel', 'gauge', 'rpm', 'tiles', 'dashFoot', 'actions', 'look', 'cruise', 'gear', 'brake', 'throttle'];
const UIE_SELECT = {
  topbar: '.topbar', wheelKeys: '#wheelKeys', wheel: '.wheel-wrap',
  gauge: '#gaugeWrap', rpm: '.rpm-row', tiles: '.tiles', dashFoot: '.dash-foot',
  actions: '#actions', look: '#lookPad', cruise: '#cruiseCtl', gear: '#gear',
  brake: '#brake', throttle: '#throttle',
};
const UIE_LABELS = {
  topbar: '顶部栏', wheelKeys: '方向盘四键', wheel: '方向盘与转向灯',
  gauge: '中央仪表盘', rpm: '转速条', tiles: '信息卡片', dashFoot: '仪表状态栏',
  actions: '功能按键区', look: '视野操控', cruise: '定速巡航加减速',
  gear: '换挡滑块', brake: '刹车踏板', throttle: '油门踏板',
};
/* ---- 模式范围：本构建的新功能仅在「卡车」模式生效；其它模式保持原作者行为 ---- */
const PRESET_IDS = ['standard', 'truck', 'rally', 'track', 'offroad', 'casual'];
const TRUCK_PRESET = 'truck';
function isTruckMode() {
  if (!cfg) return false;
  if (cfg.preset === TRUCK_PRESET) return true;
  // 「卡车」预设下微调滑杆后 preset 会变成 custom，此时按切换前的基准预设判断
  return cfg.preset === 'custom' && (cfg.presetBase || TRUCK_PRESET) === TRUCK_PRESET;
}
// 卡车模式：去掉按键容器大模块（功能按键区 / 方向盘四键）的整体调整，改为里面每个小按键独立调整
const UIE_KEYS_TRUCK = UIE_KEYS.filter((k) => k !== 'actions' && k !== 'wheelKeys');
function currentUiModuleKeys() { return isTruckMode() ? UIE_KEYS_TRUCK : UIE_KEYS; }
/* ---- 自动回正曲线（卡车模式）：车速区间 → 回正时间；默认车速越快回正越慢；0 km/h 不回正 ---- */
const WHEEL_BACK_AUTO_DEFAULT = {
  minSec: 0.3, maxSec: 5.0,
  bands: [
    { from: 0, to: 30, sec: 0.8 },
    { from: 30, to: 70, sec: 1.5 },
    { from: 70, to: 150, sec: 2.5 },
  ],
};
function normalizeWheelBackAuto(raw) {
  const d = WHEEL_BACK_AUTO_DEFAULT;
  const src = (raw && typeof raw === 'object') ? raw : {};
  const numOr = (v, dflt) => {
    if (v === null || v === undefined || String(v).trim() === '') return dflt;
    const n = Number(v);
    return Number.isFinite(n) ? n : dflt;
  };
  let minSec = +clamp(numOr(src.minSec, d.minSec), 0.1, 10).toFixed(2);
  let maxSec = +clamp(numOr(src.maxSec, d.maxSec), 0.1, 15).toFixed(2);
  if (maxSec < minSec) maxSec = minSec;
  const srcBands = Array.isArray(src.bands) ? src.bands : [];
  const bands = d.bands.map((db, i) => {
    const b = (srcBands[i] && typeof srcBands[i] === 'object') ? srcBands[i] : {};
    let from = +clamp(numOr(b.from, db.from), 0, 300).toFixed(1);
    let to = +clamp(numOr(b.to, db.to), 0, 300).toFixed(1);
    if (to <= from) to = Math.min(300, +(from + 1).toFixed(1));
    const sec = +clamp(numOr(b.sec, db.sec), minSec, maxSec).toFixed(2);
    return { from, to, sec };
  });
  return { minSec, maxSec, bands };
}
const UIE_XY_MAX = 0.45, UIE_S_MIN = 0.55, UIE_S_MAX = 2.0;
// 小按键 / 小组件的宽度与高度分别可调（各自独立倍率）
const UIE_W_MIN = 0.35, UIE_W_MAX = 2.5;
function defaultUiLayout() {
  const o = {};
  UIE_KEYS.forEach((k) => { o[k] = { x: 0, y: 0, s: 1 }; });
  return o;
}
function normalizeUiLayout(raw) {
  const out = defaultUiLayout();
  if (!raw || typeof raw !== 'object') return out;
  UIE_KEYS.forEach((k) => {
    const v = raw[k];
    if (!v || typeof v !== 'object') return;
    out[k] = {
      x: +clamp(+v.x || 0, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4),
      y: +clamp(+v.y || 0, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4),
      s: +clamp(+v.s || 1, UIE_S_MIN, UIE_S_MAX).toFixed(3),
    };
  });
  return out;
}
/* ---- 大模块内部的小按键 / 小组件：同样支持单独调位置与大小 ---- */
const UIE_ITEM_STATIC = [
  { key: 'btn:center', sel: '#centerBtn', label: '回正按钮' },
  { key: 'btn:turnL', sel: '.turn-btn.left', label: '左转向灯' },
  { key: 'btn:turnR', sel: '.turn-btn.right', label: '右转向灯' },
  { key: 'cc:cruisedown', sel: '.cc-btn[data-key="cruisedown"]', label: '巡航减速键' },
  { key: 'cc:cruiseup', sel: '.cc-btn[data-key="cruiseup"]', label: '巡航加速键' },
  { key: 'tile:cruise', sel: '#tileCruise', label: '卡片·定速巡航' },
  { key: 'tile:limit', sel: '#tileLimit', label: '卡片·限速' },
  { key: 'tile:lane', sel: '#tileLane', label: '卡片·车道保持' },
  { key: 'tile:fuel', sel: '#tileFuel', label: '卡片·油量续航' },
];
const UIE_ITEM_KEY_RE = /^(act:[0-9A-Za-z_]{1,24}|btn:(center|turnL|turnR)|cc:(cruisedown|cruiseup)|tile:(cruise|limit|lane|fuel))$/;
function isUiItemKey(k) { return typeof k === 'string' && UIE_ITEM_KEY_RE.test(k); }
function normalizeUiItems(raw) {
  const out = {};
  if (!raw || typeof raw !== 'object') return out;
  Object.keys(raw).forEach((k) => {
    const v = raw[k];
    if (!isUiItemKey(k) || !v || typeof v !== 'object') return;
    const numOr = (x, dflt) => {
      if (x === null || x === undefined || String(x).trim() === '') return dflt;
      const n = Number(x);
      return Number.isFinite(n) ? n : dflt;
    };
    const legacy = numOr(v.s, 1);
    const w = numOr(v.w, legacy);
    const h = numOr(v.h, legacy);
    out[k] = {
      x: +clamp(+v.x || 0, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4),
      y: +clamp(+v.y || 0, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4),
      w: +clamp(w, UIE_W_MIN, UIE_W_MAX).toFixed(3),
      h: +clamp(h, UIE_W_MIN, UIE_W_MAX).toFixed(3),
    };
  });
  return out;
}
function uiItemElements(key) {
  if (!isUiItemKey(key)) return [];
  if (key.indexOf('act:') === 0) {
    const id = key.slice(4);
    return Array.from(document.querySelectorAll('.act[data-oid="' + id + '"]'));
  }
  const st = UIE_ITEM_STATIC.find((x) => x.key === key);
  return st ? Array.from(document.querySelectorAll(st.sel)) : [];
}
function uiItemLabel(key) {
  if (key.indexOf('act:') === 0) {
    const els = uiItemElements(key);
    if (els.length) {
      const t = els[0].querySelector('.act-txt');
      const s = t ? (t.textContent || '').trim() : '';
      if (s) return '按键·' + s;
    }
    const m = candMeta(key.slice(4));
    return '按键·' + (m ? m.label : key.slice(4));
  }
  const st = UIE_ITEM_STATIC.find((x) => x.key === key);
  return st ? st.label : key;
}
function uiItemKeys() {
  const out = [];
  const seen = new Set();
  document.querySelectorAll('#wheelKeys .act, #actions .act').forEach((el) => {
    const id = el.dataset.oid;
    if (id && !seen.has('act:' + id)) { seen.add('act:' + id); out.push('act:' + id); }
  });
  UIE_ITEM_STATIC.forEach((it) => {
    if (!seen.has(it.key) && document.querySelector(it.sel)) { seen.add(it.key); out.push(it.key); }
  });
  return out;
}
function uiLabel(key) {
  if (UIE_LABELS[key]) return UIE_LABELS[key];
  return isUiItemKey(key) ? uiItemLabel(key) : key;
}
function uiStoreFor(key) {
  if (isUiItemKey(key)) {
    if (!cfg.uiItems) cfg.uiItems = {};
    return cfg.uiItems;
  }
  if (!cfg.uiLayout) cfg.uiLayout = defaultUiLayout();
  return cfg.uiLayout;
}
function defaultActionOrder(custom) {
  // 自定义按键排在内置键之后、两个空位之前；空位始终默认最末
  const base = ACTION_ORDER_DEFAULT.filter((id) => SLOT_IDS.indexOf(id) < 0);
  return base.concat((custom || []).map((c) => c.id), SLOT_IDS.slice());
}
function normalizeCandidates(raw) {
  const out = [];
  const seen = {};
  if (!Array.isArray(raw)) return out;
  for (const it of raw) {
    if (!it || typeof it !== 'object') continue;
    const id = String(it.id || '');
    if (!/^b[0-9a-z_]{1,12}$/.test(id) || seen[id]) continue;
    seen[id] = 1;
    const label = String(it.label || '').trim().slice(0, 8) || '备选';
    const key = validKeyId(it.key) ? it.key : 'KeyQ';
    out.push({ id, label, key, mode: it.mode === 'hold' ? 'hold' : 'pulse' });
    if (out.length >= 12) break;
  }
  return out;
}
function placeableIdSet(custom, candidates) {
  return new Set(BUILTIN_ACTIONS.filter((a) => !a.btn).map((a) => a.id)
    .concat(SLOT_IDS, (custom || []).map((c) => c.id), (candidates || []).map((c) => c.id)));
}
function normalizeWheelKeys(raw, custom, candidates) {
  const valid = placeableIdSet(custom, candidates);
  const out = [];
  if (Array.isArray(raw)) {
    for (const id of raw) {
      if (typeof id !== 'string' || !valid.has(id) || out.indexOf(id) >= 0) continue;
      out.push(id);
      if (out.length >= WHEEL_SLOTS) break;
    }
  }
  for (const id of WHEEL_KEYS) {
    if (out.length >= WHEEL_SLOTS) break;
    if (out.indexOf(id) < 0) out.push(id);
  }
  while (out.length < WHEEL_SLOTS) {
    const pick = Array.from(valid).find((id) => out.indexOf(id) < 0);
    if (!pick) break;
    out.push(pick);
  }
  return out;
}
function normalizeActionOrder(raw, custom, wheelKeys, candidates) {
  // 旧版默认顺序把两个空位放在最前：自动迁移到「空位在最末」，玩家手动调过的顺序不动
  if (Array.isArray(raw) && raw.slice(0, ACTION_ORDER_LEGACY.length).join(',') === ACTION_ORDER_LEGACY.join(',')) {
    raw = ACTION_ORDER_LEGACY.slice(2).concat(raw.slice(ACTION_ORDER_LEGACY.length), ['slot1', 'slot2']);
  }
  const valid = placeableIdSet(custom, candidates);
  const wheel = new Set(wheelKeys || WHEEL_KEYS);
  const out = [];
  if (Array.isArray(raw)) {
    for (const id of raw) {
      if (typeof id !== 'string' || !valid.has(id) || out.indexOf(id) >= 0 || wheel.has(id)) continue;
      out.push(id);
    }
  }
  // 新配置：补齐默认按键；旧配置（已有 wheelKeys/actionOrder）：只补新增自定义键和空位，不把用户挪到方向盘上的键塞回来
  const isLegacy = !Array.isArray(wheelKeys);
  if (isLegacy) {
    for (const id of defaultActionOrder(custom)) if (out.indexOf(id) < 0 && !wheel.has(id)) out.push(id);
  } else {
    for (const c of (custom || [])) if (out.indexOf(c.id) < 0 && !wheel.has(c.id)) out.push(c.id);
    for (const sid of SLOT_IDS) if (out.indexOf(sid) < 0 && !wheel.has(sid)) out.push(sid);
  }
  return out;
}
function defaultCfg() {
  return Object.assign({}, DEFAULT_CFG, {
    keymap: Object.assign({}, DEFAULT_KEYMAP), custom: [], candidates: [], slotLabels: ['', ''],
    wheelKeys: WHEEL_KEYS.slice(), actionOrder: defaultActionOrder([]), uiLayout: defaultUiLayout(), uiItems: {},
    wheelBackAuto: normalizeWheelBackAuto(DEFAULT_CFG.wheelBackAuto)
  });
}

const DEFAULT_CFG = {
  preset: 'truck', presetBase: 'truck', lock: 1080, deadzone: 0, curve: 1.0, pedalCurve: 1.0, autoCenter: true,
  // 方向盘松手回正速度：'auto' 按车速区间自动（默认车速越快回正越慢；0 km/h 不回正），也可选 0.5/1/2/3/5 秒
  wheelBack: 'auto',
  // 自动回正曲线：速度区间 → 回正时间（秒），并限制最快/最慢回正时间（仅卡车模式生效）
  wheelBackAuto: WHEEL_BACK_AUTO_DEFAULT,
  // 可变转向比：低速 1.0 保持 1:1 线性，高速平滑升到 varMax（转向比越大，同样转角输出越小、越稳）
  varRatio: true, varMax: 1.6,
  accent: '#ffa1d6', accent2: '#c3b1ff', theme: 'sakura', gear: 'N', gearInit: true,
  // 自定义背景（theme 主题 / color 纯色 / image 本机图片）与背景、界面透明度
  bgMode: 'theme', bgColor: '#140d11', bgOpacity: 1, uiOpacity: 1, bgImageName: '',
  // 视野操控（右上方触控板 + 可选手机陀螺仪）
  lookSens: 1.4, lookBack: 1, lookFlipX: false, lookFlipY: false,
  gyroLook: false, gyroSens: 1.0,
  // 转向方式：wheel=虚拟方向盘 / gyro=陀螺仪感应转向（与 gyroLook 互斥，左侧刹车、右侧油门）
  steerMode: 'wheel', gyroSteer: false, gyroSteerSens: 1.0,
  // 陀螺仪转向下踏板距屏幕边缘的水平距离（px，0=贴边，驾驶时可随时调）
  brakeX: 0, thrX: 0,
  // 界面自由布局：方向盘 / 仪表盘 / 刹车 / 油门 各自的位置（屏幕宽高比例）与缩放
  uiLayout: defaultUiLayout(),
  // 大模块内部小按键 / 小组件的独立布局（键：act:<动作id> / btn:center / btn:turnL / btn:turnR / cc:cruisedown / cc:cruiseup / tile:*）
  uiItems: {},
  // 功能按键映射（动作 id → 键盘键 id）、自定义按键、用户新增备选按键、空位名字、方向盘上方与中央按键布局
  keymap: Object.assign({}, DEFAULT_KEYMAP), custom: [], candidates: [], slotLabels: ['', ''],
  wheelKeys: WHEEL_KEYS.slice(), actionOrder: ACTION_ORDER_DEFAULT.slice()
};
const CFG_KEY = 'pw.cfg.v5';
const BG_IMG_KEY = 'pw.bgimg.v1';   // 自定义背景图单独存放，避免每次保存设置都序列化大图
const PAIR_KEY = 'pw.pair';
const TUT_KEY = 'pw.tut.seen.v1';   // 首次进入自动弹一次教程（App 内同时写入原生标记，跨配对页 / 驾驶页共享）
const GEAR_ORDER = ['D', 'N', 'R'];

/* ================= 工具 ================= */
const $ = (id) => document.getElementById(id);
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const round3 = (v) => Math.round(v * 1000) / 1000;
const round4 = (v) => Math.round(v * 10000) / 10000;
let toastTimer = null;
function toast(msg) {
  const t = $('toast');
  if (!t) return;
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 1800);
}

/* ---------- 通用确认弹窗（防止误触重置） ---------- */
let confirmCb = null;
let confirmInited = false;
function initConfirmDialog() {
  if (confirmInited) return;
  const ov = $('confirmOverlay'), ok = $('confirmOk'), cancel = $('confirmCancel');
  if (!ov || !ok || !cancel) return;
  confirmInited = true;
  const close = (accepted) => {
    if (ov.classList.contains('hidden')) return;
    ov.classList.add('hidden');
    const cb = confirmCb;
    confirmCb = null;
    if (accepted && cb) {
      try { cb(); } catch (e) { console.error(e); }
    }
  };
  ok.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); close(true); });
  cancel.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); close(false); });
  ov.addEventListener('click', (e) => { if (e.target === ov) close(false); });
  document.addEventListener('keydown', (e) => {
    if (!ov.classList.contains('hidden') && (e.key === 'Escape' || e.key === 'Esc')) close(false);
  });
  // 防止在弹窗上滑动时穿透滚动背后的设置页
  ov.addEventListener('touchmove', (e) => {
    if (e.cancelable) e.preventDefault();
  }, { passive: false });
}
function askConfirm(title, msg, okText, onOk) {
  const ov = $('confirmOverlay');
  if (!ov) { if (window.confirm(title + '\n' + msg)) { try { onOk(); } catch (e) { console.error(e); } } return; }
  initConfirmDialog();
  const t = $('confirmTitle'), m = $('confirmMsg'), ok = $('confirmOk'), cancel = $('confirmCancel');
  if (t) t.textContent = title || '确认重置？';
  if (m) m.textContent = msg || '';
  if (ok) ok.textContent = okText || '确认重置';
  confirmCb = onOk;
  ov.classList.remove('hidden');
  // 默认聚焦「取消」，避免误按回车二次确认
  try { if (cancel) cancel.focus(); } catch (_) {}
}

/* ================= 配置 ================= */
const HEX_RE = /^#[0-9a-f]{6}$/i;
function loadCfg() {
  try {
    const o = JSON.parse(localStorage.getItem(CFG_KEY) || 'null');
    if (o && typeof o === 'object') {
      const c = Object.assign({}, DEFAULT_CFG, o);
      c.lock = clamp(+c.lock || 1080, 360, 1800);
      c.deadzone = clamp(+c.deadzone || 0, 0, 12);
      c.curve = clamp(+c.curve || 1, 0.5, 2);
      c.pedalCurve = clamp(+c.pedalCurve || 1, 0.6, 2);
      c.varRatio = c.varRatio !== false;
      c.varMax = clamp(+c.varMax || 1.6, 1, 2.5);
      c.autoCenter = c.autoCenter !== false;
      c.wheelBack = (c.wheelBack === 'auto' || c.wheelBack === '' || c.wheelBack === undefined || c.wheelBack === null)
        ? 'auto' : clamp(+c.wheelBack || 1, 0.2, 8);
      c.wheelBackAuto = normalizeWheelBackAuto(o.wheelBackAuto);
      // 基准预设：用于「卡车模式」判断（在卡车预设下微调参数变成 custom 时仍按卡车处理）
      if (PRESET_IDS.indexOf(c.preset) >= 0) c.presetBase = c.preset;
      else if (c.preset === 'custom') c.presetBase = PRESET_IDS.indexOf(o.presetBase) >= 0 ? o.presetBase : TRUCK_PRESET;
      else c.presetBase = TRUCK_PRESET;
      c.lookSens = clamp(+c.lookSens || 1.4, 0.4, 3);
      c.lookBack = clamp(+c.lookBack || 1, 0.2, 8);
      c.lookFlipX = !!c.lookFlipX;
      c.lookFlipY = !!c.lookFlipY;
      c.gyroLook = !!c.gyroLook;
      c.gyroSens = clamp(+c.gyroSens || 1, 0.05, 3);
      // 兼容旧配置里单独的 gyroSteer 开关，统一由 steerMode 表达转向方式
      c.steerMode = (c.steerMode === 'gyro' || c.gyroSteer === true) ? 'gyro' : 'wheel';
      c.gyroSteer = c.steerMode === 'gyro';
      c.gyroSteerSens = clamp(+c.gyroSteerSens || 1, 0.05, 3);
      c.brakeX = clamp(+c.brakeX || 0, 0, 140);
      c.thrX = clamp(+c.thrX || 0, 0, 140);
      c.uiLayout = normalizeUiLayout(o.uiLayout);
      c.uiItems = normalizeUiItems(o.uiItems);
      // 两者互斥：同时开启时以陀螺仪转向为准（用户最后一次保存的选择）
      if (c.gyroSteer) c.gyroLook = false;
      if (!HEX_RE.test(c.accent || '')) c.accent = DEFAULT_CFG.accent;
      if (!HEX_RE.test(c.accent2 || '')) c.accent2 = DEFAULT_CFG.accent2;
      if (!THEMES.some((t) => t.id === c.theme)) c.theme = 'custom';
      c.bgMode = (c.bgMode === 'color' || c.bgMode === 'image') ? c.bgMode : 'theme';
      if (!HEX_RE.test(c.bgColor || '')) c.bgColor = DEFAULT_CFG.bgColor;
      c.bgOpacity = Number.isFinite(+c.bgOpacity) ? clamp(+c.bgOpacity, 0, 1) : 1;
      c.uiOpacity = Number.isFinite(+c.uiOpacity) ? clamp(+c.uiOpacity, 0.3, 1) : 1;
      c.bgImageName = String(c.bgImageName || '').slice(0, 60);
      // 旧配置首次升级：默认改为 N 空挡（之后尊重用户选择，并与游戏内挡位同步）
      if (!o.gearInit) { c.gear = 'N'; c.gearInit = true; cfgMigrated = true; }
      if (GEAR_ORDER.indexOf(c.gear) < 0) c.gear = 'N';
      c.custom = normalizeCustom(o.custom);
      c.candidates = normalizeCandidates(o.candidates);
      c.slotLabels = normalizeSlotLabels(o.slotLabels);
      c.keymap = normalizeKeymap(o.keymap, c.custom);
      c.wheelKeys = normalizeWheelKeys(o.wheelKeys, c.custom, c.candidates);
      c.actionOrder = normalizeActionOrder(o.actionOrder, c.custom, o.wheelKeys ? c.wheelKeys : null, c.candidates);
      return c;
    }
  } catch (_) {}
  return defaultCfg();
}
let cfgMigrated = false;
let cfg = loadCfg();
function saveCfg() {
  try { localStorage.setItem(CFG_KEY, JSON.stringify(cfg)); } catch (_) {}
}

/* ================= 界面配色 ================= */
function hexRgb(h) {
  if (!HEX_RE.test(h || '')) return null;
  return [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
}
function rgbHex(rgb) {
  return '#' + rgb.map((v) => clamp(Math.round(v), 0, 255).toString(16).padStart(2, '0')).join('');
}
function mixRgb(a, b, t) {
  return [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t));
}
function applyTheme() {
  const root = document.documentElement.style;
  const c1 = hexRgb(cfg.accent) || hexRgb(DEFAULT_CFG.accent);
  const c2 = hexRgb(cfg.accent2) || hexRgb(DEFAULT_CFG.accent2);
  root.setProperty('--pink', rgbHex(c1));
  root.setProperty('--pink-rgb', c1.join(' '));
  root.setProperty('--pink-d', rgbHex(mixRgb(c1, [0, 0, 0], 0.17)));
  root.setProperty('--pink-l', rgbHex(mixRgb(c1, [255, 255, 255], 0.36)));
  root.setProperty('--violet', rgbHex(c2));
  root.setProperty('--violet-rgb', c2.join(' '));
  // 整套深色基调都按主色着色：背景 / 卡片 / 边框 / 文字 / 方向盘 / 仪表盘跟随主题变化
  const P = (base, t) => rgbHex(mixRgb(base, c1, t));
  root.setProperty('--bg', P([8, 6, 9], 0.035));
  root.setProperty('--bg-deep', P([6, 4, 6], 0.02));
  root.setProperty('--s0', P([10, 7, 10], 0.035));
  root.setProperty('--s1', P([18, 13, 17], 0.045));
  root.setProperty('--s2', P([22, 15, 21], 0.05));
  root.setProperty('--s3', P([36, 26, 34], 0.06));
  root.setProperty('--line', P([32, 21, 29], 0.07));
  root.setProperty('--line2', P([46, 31, 43], 0.08));
  root.setProperty('--line3', P([66, 45, 61], 0.09));
  root.setProperty('--text', P([252, 245, 249], 0.10));
  root.setProperty('--text2', P([238, 226, 234], 0.10));
  root.setProperty('--text3', P([222, 208, 218], 0.09));
  root.setProperty('--dim', P([150, 140, 148], 0.12));
  root.setProperty('--muted', P([128, 118, 126], 0.12));
  root.setProperty('--muted2', P([110, 100, 108], 0.10));
  root.setProperty('--track', P([34, 22, 31], 0.07));
  root.setProperty('--disabled', P([78, 66, 74], 0.08));
  root.setProperty('--rim-hi', P([50, 30, 42], 0.22));
  root.setProperty('--rim-deep', P([22, 14, 20], 0.05));
  root.setProperty('--rim-1', P([64, 42, 58], 0.16));
  root.setProperty('--rim-2', P([44, 30, 42], 0.12));
  root.setProperty('--rim-3', P([24, 16, 22], 0.06));
  root.setProperty('--spoke', P([56, 38, 52], 0.12));
  root.setProperty('--spoke-hl', P([92, 68, 88], 0.18));
  root.setProperty('--hub-stroke', P([64, 42, 58], 0.16));
  root.setProperty('--hub-ring', P([40, 28, 38], 0.08));
}

/* ================= 自定义背景与透明度 ================= */
let bgImageData = '';
try { bgImageData = localStorage.getItem(BG_IMG_KEY) || ''; } catch (_) {}
function bgModeNorm() {
  return (cfg.bgMode === 'color' || cfg.bgMode === 'image') ? cfg.bgMode : 'theme';
}
function applyBackground() {
  const root = document.documentElement.style;
  const layer = $('bgLayer');
  const mode = bgModeNorm();
  const bgOp = clamp(Number.isFinite(+cfg.bgOpacity) ? +cfg.bgOpacity : 1, 0, 1);
  const uiOp = clamp(Number.isFinite(+cfg.uiOpacity) ? +cfg.uiOpacity : 1, 0.3, 1);
  root.setProperty('--bg-opacity', String(bgOp));
  root.setProperty('--ui-opacity', String(uiOp));
  if (!layer) return;
  layer.classList.remove('color', 'image');
  layer.style.backgroundColor = '';
  layer.style.backgroundImage = '';
  if (mode === 'color' && HEX_RE.test(cfg.bgColor || '')) {
    layer.style.display = 'block';
    layer.style.backgroundColor = cfg.bgColor;
    layer.classList.add('color');
  } else if (mode === 'image' && bgImageData) {
    layer.style.display = 'block';
    layer.style.backgroundImage = 'url("' + bgImageData + '")';
    layer.classList.add('image');
  } else {
    layer.style.display = 'none';
  }
}
function syncBgSettingsUI() {
  const mode = bgModeNorm();
  document.querySelectorAll('#bgModeSeg button').forEach((b) => {
    b.classList.toggle('on', b.getAttribute('data-bg') === mode);
  });
  const cp = $('bgColorPick');
  if (cp) cp.value = HEX_RE.test(cfg.bgColor || '') ? cfg.bgColor : DEFAULT_CFG.bgColor;
  const colorRow = $('bgColorRow');
  if (colorRow) colorRow.classList.toggle('hidden', mode !== 'color');
  const imgRow = $('bgImageRow');
  if (imgRow) imgRow.classList.toggle('hidden', mode !== 'image');
  const wrap = $('bgThumbWrap'), thumb = $('bgThumb'), nm = $('bgImgName');
  if (wrap) wrap.classList.toggle('hidden', !bgImageData);
  if (thumb) {
    if (bgImageData) {
      if (thumb.getAttribute('src') !== bgImageData) thumb.src = bgImageData;
    } else {
      thumb.removeAttribute('src');
    }
  }
  if (nm) nm.textContent = bgImageData ? (cfg.bgImageName || '背景图片（已保存）') : '尚未选择图片';
  const bo = $('bgOpacity'), bov = $('bgOpacityVal'), boRow = $('bgOpacityRow');
  const boPct = Math.round(clamp(Number.isFinite(+cfg.bgOpacity) ? +cfg.bgOpacity : 1, 0, 1) * 100);
  if (bo) bo.value = String(boPct);
  if (bov) bov.textContent = String(boPct);
  if (boRow) boRow.classList.toggle('off', mode === 'theme' || (mode === 'image' && !bgImageData));
  const uo = $('uiOpacity'), uov = $('uiOpacityVal');
  const uoPct = Math.round(clamp(Number.isFinite(+cfg.uiOpacity) ? +cfg.uiOpacity : 1, 0.3, 1) * 100);
  if (uo) uo.value = String(uoPct);
  if (uov) uov.textContent = String(uoPct);
}
function saveBgImageData(data, name) {
  try {
    if (data) localStorage.setItem(BG_IMG_KEY, data);
    else localStorage.removeItem(BG_IMG_KEY);
  } catch (_) {
    toast('图片太大，无法保存到本机，请换一张小一点的图片');
    return false;
  }
  bgImageData = data || '';
  cfg.bgImageName = data ? String(name || '背景图片').slice(0, 60) : '';
  if (data) cfg.bgMode = 'image';
  else if (cfg.bgMode === 'image') cfg.bgMode = 'theme';
  saveCfg();
  applyBackground();
  syncBgSettingsUI();
  return true;
}
function pickBgFile(file) {
  if (!file) return;
  if (!/^image\//i.test(file.type || '')) { toast('请选择图片文件（JPG / PNG / WebP）'); return; }
  if (file.size > 25 * 1024 * 1024) { toast('图片过大，请选择 25MB 以内的图片'); return; }
  const reader = new FileReader();
  reader.onerror = () => toast('读取图片失败，请重试');
  reader.onload = () => {
    const img = new Image();
    img.onerror = () => toast('无法解析这张图片，请换一张');
    img.onload = () => {
      try {
        const iw = img.naturalWidth || img.width || 1, ih = img.naturalHeight || img.height || 1;
        const k = Math.min(1, 1600 / Math.max(iw, ih));
        const cw = Math.max(1, Math.round(iw * k)), ch = Math.max(1, Math.round(ih * k));
        const cv = document.createElement('canvas');
        cv.width = cw; cv.height = ch;
        const g = cv.getContext('2d');
        if (!g) { toast('当前设备不支持处理图片'); return; }
        g.fillStyle = '#0a0709';
        g.fillRect(0, 0, cw, ch);
        g.drawImage(img, 0, 0, cw, ch);
        let data = cv.toDataURL('image/jpeg', 0.82);
        if (data.length > 4200000) data = cv.toDataURL('image/jpeg', 0.66);
        if (data.length > 4200000) { toast('图片压缩后仍过大，请换一张小一点的图片'); return; }
        if (saveBgImageData(data, String(file.name || '背景图片'))) toast('背景图片已保存到本机');
      } catch (_) {
        toast('处理图片失败，请换一张试试');
      }
    };
    img.src = String(reader.result || '');
  };
  reader.readAsDataURL(file);
}

/* ================= 配对码 ================= */
const qs = new URLSearchParams(location.search);
let pair = (qs.get('p') || localStorage.getItem(PAIR_KEY) || '').trim().toUpperCase();
if (qs.get('p')) { try { localStorage.setItem(PAIR_KEY, pair); } catch (_) {} }

/* ================= 诊断信息（仅内存缓存，用户点击后才上报） ================= */
const diagErrors = [];          // 最近 30 条页面异常
let diagLastDisconnect = '';    // 最近一次 WebSocket 断开原因
let diagLastDisconnectAt = 0;
let diagLatencyMs = 0;          // WebSocket 心跳往返延迟
let diagPingTimer = null;
function diagPushError(msg) {
  try {
    diagErrors.push(String(msg || '').slice(0, 260));
    if (diagErrors.length > 30) diagErrors.shift();
  } catch (_) {}
}
window.addEventListener('error', (e) => {
  diagPushError('error: ' + (e.message || 'unknown') + ' @' + (e.filename || '').split('/').pop() + ':' + (e.lineno || 0));
});
window.addEventListener('unhandledrejection', (e) => {
  diagPushError('rejection: ' + ((e.reason && e.reason.message) || e.reason || 'unknown'));
});

/* ================= 运行状态 ================= */
let wheelAngle = 0;            // 屏幕方向盘当前转角（度，右正左负）
let wheelTouching = false;     // 手指是否正按在方向盘上
let wheelRet = null;           // 方向盘松手回正动画 {a0, t0, dur}；null = 未在回正
let steerTarget = 0, steerDisp = 0;   // -1..1
let brake = 0, throttle = 0;      // 原始 0..1
let brakeOut = 0, thrOut = 0;     // 经踏板曲线后的输出
let running = false;
let lastFrame = 0;
const activeBtns = new Set();   // 走虚拟手柄的键（LB / RB）
const activeKeys = new Set();   // 走键盘快捷键的功能键（双闪 F / 雨刷 P / 喇叭 H / 手刹 Space / 视角 9）
let gear = cfg.gear || 'N';     // 换挡滑块当前挡位 D / N / R（默认 N，并与游戏内实际挡位同步）
let gearDragging = false;       // 手指是否正在拖动换挡滑块
let gearManualUntil = 0;        // 手动换挡后短暂保护，避免游戏尚未到位时被遥测反向覆盖
// 视野操控：lookX 向右为正、lookY 向上为正，范围 -1..1（对应右摇杆满偏）
// 按住手指拖动 → 视线跟到对应方向；松手 → 按设定的回正速度（lookBack 秒）平滑弹回正前方
let lookX = 0, lookY = 0;
let lookTouching = false;
let lookRet = null;             // 回正动画 {x0, y0, t0, dur}；null = 未在回正
// 陀螺仪视野：与触控板输出叠加，互不干扰
let gyroLookX = 0, gyroLookY = 0;
// 陀螺仪转向：-1..1（右正左负），与陀螺仪视野互斥、共用同一套传感器与方向映射
let gyroSteerVal = 0;
let serverMode = 'pad';         // 服务端输出模式：pad（虚拟手柄）/ keyboard（兼容模式）
// 遥测（服务端推来的车辆仪表数据）
let tele = { state: 'off' };
// 可变转向比：当前生效比值，1.0 = 严格 1:1 线性
let steerRatio = 1;
const VAR_START_SPD = 30;   // km/h：低于此速度保持 1.0
const VAR_FULL_SPD = 90;    // km/h：达到此速度升至设定上限

/* ================= 转向计算 ================= */
function targetSteerRatio() {
  if (!cfg.varRatio || tele.state !== 'ok') return 1;
  const max = clamp(+cfg.varMax || 1, 1, 2.5);
  if (max <= 1) return 1;
  const k = clamp(((+tele.speed || 0) - VAR_START_SPD) / (VAR_FULL_SPD - VAR_START_SPD), 0, 1);
  return 1 + (max - 1) * (k * k * (3 - 2 * k));  // smoothstep 平滑过渡
}
function shape(n) {
  n = clamp(n, -1, 1);
  const dz = clamp(cfg.deadzone / 100, 0, 0.35);
  const a = Math.abs(n);
  if (a <= dz) return 0;
  let m = (a - dz) / (1 - dz);
  m = Math.pow(m, cfg.curve);
  return (n < 0 ? -1 : 1) * m;
}
function computeSteer() {
  const half = (cfg.lock || 1080) / 2;
  if (cfg.gyroSteer) return shape(gyroSteerVal) / steerRatio;
  return shape(clamp(wheelAngle, -half, half) / half) / steerRatio;
}
function applyPedal(v) {
  return Math.pow(clamp(v, 0, 1), cfg.pedalCurve);
}
/* ================= 方向盘松手回正（仅卡车模式；自动模式按车速区间，0 km/h 不回正） ================= */
const WHEEL_BACK_NO_TELE = 1.0; // 秒：仪表遥测未就绪时的折中回正时间（仍受上下限约束）
const WHEEL_BACK_ZERO_KMH = 0.05; // km/h：≤ 此值视为停车（自动模式下不自动回正）
function wheelReturnSpeedKmh() {
  if (!(tele && tele.state === 'ok')) return null;   // 遥测未就绪：速度未知
  const v = +tele.speed;
  return Number.isFinite(v) ? Math.max(0, v) : 0;
}
function wheelReturnHeldAtZero() {
  if (!isTruckMode() || cfg.wheelBack !== 'auto') return false;
  const spd = wheelReturnSpeedKmh();
  return spd !== null && spd <= WHEEL_BACK_ZERO_KMH;  // 自动模式：车速为 0 时不自动回正
}
function wheelReturnSeconds() {
  const auto = normalizeWheelBackAuto(cfg.wheelBackAuto);
  if (cfg.wheelBack !== 'auto') return clamp(+cfg.wheelBack || 1, 0.2, 8);
  const spd = wheelReturnSpeedKmh();
  if (spd === null) return clamp(WHEEL_BACK_NO_TELE, auto.minSec, auto.maxSec);
  if (spd <= WHEEL_BACK_ZERO_KMH) return 0;          // 0 km/h → 不回正
  // 按玩家设定的速度区间匹配；不在任何区间内时取最近的一段
  let hit = auto.bands.find((b) => spd >= b.from && spd < b.to);
  if (!hit) {
    let best = null, bestD = Infinity;
    auto.bands.forEach((b) => {
      const d = spd < b.from ? b.from - spd : (spd > b.to ? spd - b.to : 0);
      if (d < bestD) { bestD = d; best = b; }
    });
    hit = best;
  }
  if (!hit) return clamp(WHEEL_BACK_NO_TELE, auto.minSec, auto.maxSec);
  return clamp(+hit.sec || WHEEL_BACK_NO_TELE, auto.minSec, auto.maxSec);
}
function startWheelReturn(now) {
  if (!isTruckMode()) { wheelRet = null; return; }
  if (!cfg.autoCenter || wheelTouching || Math.abs(wheelAngle) < 0.01 || wheelReturnHeldAtZero()) { wheelRet = null; return; }
  const sec = wheelReturnSeconds();
  if (!(sec > 0)) { wheelRet = null; return; }
  wheelRet = { a0: wheelAngle, t0: now, dur: Math.max(80, sec * 1000) };
}
function restartWheelReturn() {
  if (!isTruckMode()) { wheelRet = null; return; }
  if (cfg.autoCenter && !wheelTouching && Math.abs(wheelAngle) > 0.01) startWheelReturn(performance.now());
  else wheelRet = null;
}

/* ================= SVG 通用弧线 ================= */
function polarAt(cx, cy, r, deg) {
  const a = deg * Math.PI / 180;
  return [cx + r * Math.sin(a), cy - r * Math.cos(a)];
}
function arcAt(cx, cy, r, a0, a1) {
  const [x0, y0] = polarAt(cx, cy, r, a0), [x1, y1] = polarAt(cx, cy, r, a1);
  const large = Math.abs(a1 - a0) > 180 ? 1 : 0;
  const sweep = a1 > a0 ? 1 : 0;
  return `M ${x0.toFixed(2)} ${y0.toFixed(2)} A ${r} ${r} 0 ${large} ${sweep} ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

/* ================= 虚拟方向盘 ================= */
const WC = { cx: 120, cy: 120, r: 110, span: 135 };
const wheelUi = { rot: NaN, arcKey: '', gyroArcKey: '' };
function buildWheel() {
  const track = $('wTrack');
  if (track) track.setAttribute('d', arcAt(WC.cx, WC.cy, WC.r, -WC.span, WC.span));
  wheelUi.rot = NaN; wheelUi.arcKey = '';
  updateWheelVisual(true);
}
function updateWheelVisual(force) {
  const half = (cfg.lock || 1080) / 2;
  const a = clamp(wheelAngle, -half, half);
  if (force || Math.abs(a - wheelUi.rot) > 0.05) {
    wheelUi.rot = a;
    const rot = $('wheelRot');
    if (rot) rot.setAttribute('transform', 'rotate(' + a.toFixed(2) + ' ' + WC.cx + ' ' + WC.cy + ')');
  }
  const arcDeg = clamp(a / half, -1, 1) * WC.span;
  const show = Math.abs(arcDeg) >= 0.8;
  const key = show ? arcDeg.toFixed(1) : 'off';
  if (force || key !== wheelUi.arcKey) {
    wheelUi.arcKey = key;
    const arc = $('wArc');
    if (!arc) return;
    if (!show) {
      arc.setAttribute('opacity', 0);
      arc.setAttribute('d', 'M 0 0');
    } else {
      arc.setAttribute('d', arcAt(WC.cx, WC.cy, WC.r, 0, arcDeg));
      arc.setAttribute('stroke', arcDeg >= 0 ? 'var(--pink)' : 'var(--violet)');
      arc.setAttribute('opacity', 1);
    }
  }
}
let wheelPointer = null;
function setupWheel() {
  const el = $('wheel');
  if (!el) return;
  let cx = 0, cy = 0, radius = 90, lastAng = 0, nearCenter = false;
  const geom = () => {
    const r = el.getBoundingClientRect();
    cx = r.left + r.width / 2;
    cy = r.top + r.height / 2;
    radius = Math.min(r.width, r.height) / 2 || 90;
  };
  // 屏幕坐标（y 向下）里 atan2 顺时针为正：手指顺时针转 = 方向盘向右打（正角度）
  const angleOf = (e) => Math.atan2(e.clientY - cy, e.clientX - cx) * 180 / Math.PI;
  const distOf = (e) => Math.hypot(e.clientX - cx, e.clientY - cy);
  const nearOf = (d) => d < Math.max(14, radius * 0.22);
  el.addEventListener('pointerdown', (e) => {
    if (wheelPointer !== null) return;
    e.preventDefault();
    geom();
    const d = distOf(e);
    // 只有按在方向盘圆圈上（含外圈进度弧）才开始转向，按到角落空白处不响应
    if (d > radius * 1.12) return;
    wheelPointer = e.pointerId;
    try { el.setPointerCapture(wheelPointer); } catch (_) {}
    el.classList.add('active');
    wheelTouching = true;
    wheelRet = null;
    lastAng = angleOf(e);
    nearCenter = nearOf(d);
  });
  el.addEventListener('pointermove', (e) => {
    if (e.pointerId !== wheelPointer) return;
    e.preventDefault();
    const d = distOf(e);
    const ang = angleOf(e);
    // 手指滑近圆心（或从圆心附近出来）时角度没有意义：只更新基准角，不累计转角
    if (nearOf(d)) {
      nearCenter = true;
      lastAng = ang;
      return;
    }
    if (nearCenter) {
      nearCenter = false;
      lastAng = ang;
      return;
    }
    let delta = ang - lastAng;
    if (delta > 180) delta -= 360;
    else if (delta < -180) delta += 360;
    const half = (cfg.lock || 1080) / 2;
    // 1:1 严格跟手：手指绕圆心转多少度，方向盘就转多少度（可绕多圈），到总角度一半即满舵
    wheelAngle = clamp(wheelAngle + delta, -half, half);
    lastAng = ang;
    quickSteer();
  });
  const end = (e) => {
    if (e.pointerId !== wheelPointer) return;
    wheelPointer = null;
    wheelTouching = false;
    el.classList.remove('active');
    // 松手：autoCenter 打开时按「方向盘回正速度」（自动=按车速）平滑回正；关闭时保持当前方向
    if (cfg.autoCenter) startWheelReturn(performance.now()); else wheelRet = null;
    quickSteer(true);
  };
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', end);
  el.addEventListener('lostpointercapture', end);
}
function centerWheel() {
  if (cfg.gyroSteer) { calibrateGyro(); return; }
  wheelAngle = 0;
  wheelRet = null;
  steerTarget = 0;
  steerDisp = 0;
  updateWheelVisual(true);
  render(performance.now());
  send(true);
  toast('方向盘已回正');
}

/* ================= 视野操控（右摇杆绝对视角） ================= */
const lookUi = { kx: NaN, ky: NaN, dim: null };
function lookKnobDims() {
  const area = $('lookArea');
  const r = area ? area.getBoundingClientRect() : null;
  return {
    w: r && r.width ? r.width : 76,
    h: r && r.height ? r.height : 46,
  };
}
function updateLookKnob(force) {
  const knob = $('lookKnob');
  if (!knob) return;
  const d = lookKnobDims();
  const mx = Math.max(4, d.w / 2 - 10);
  const my = Math.max(3, d.h / 2 - 10);
  const lx = clamp(lookX + gyroLookX, -1, 1);
  const ly = clamp(lookY + gyroLookY, -1, 1);
  const kx = lx * mx;
  const ky = ly * my;
  if (force || Math.abs(kx - lookUi.kx) > 0.4 || Math.abs(ky - lookUi.ky) > 0.4) {
    lookUi.kx = kx; lookUi.ky = ky;
    knob.style.transform = 'translate(' + kx.toFixed(1) + 'px,' + (-ky).toFixed(1) + 'px)';
  }
  const dim = Math.abs(lx) < 0.004 && Math.abs(ly) < 0.004;
  if (force || dim !== lookUi.dim) {
    lookUi.dim = dim;
    knob.classList.toggle('off', dim);
  }
}
function updateLookLock() {
  const el = $('lookPad');
  if (!el) return;
  const locked = serverMode === 'keyboard';
  el.classList.toggle('locked', locked);
  if (locked) {
    lookX = lookY = 0;
    gyroLookX = gyroLookY = 0;
    lookRet = null;
    syncGyroLook();
    updateLookKnob(true);
  }
}
function startLookReturn() {
  lookTouching = false;
  if (Math.abs(lookX) < 0.002 && Math.abs(lookY) < 0.002) {
    lookX = lookY = 0;
    lookRet = null;
    updateLookKnob(true);
    return;
  }
  lookRet = {
    x0: lookX, y0: lookY,
    t0: performance.now(),
    dur: Math.max(0.2, +cfg.lookBack || 1) * 1000
  };
}
function setupLook() {
  const el = $('lookPad');
  if (!el) return;
  let pid = null, lastX = 0, lastY = 0, dims = { w: 76, h: 46 };
  const geom = () => { dims = lookKnobDims(); };
  el.addEventListener('pointerdown', (e) => {
    if (pid !== null || serverMode === 'keyboard') return;
    e.preventDefault();
    pid = e.pointerId;
    try { el.setPointerCapture(pid); } catch (_) {}
    geom();
    el.classList.add('active');
    lookTouching = true;
    lookRet = null;              // 回正途中再次按住：从当前位置继续拖
    lastX = e.clientX; lastY = e.clientY;
  });
  el.addEventListener('pointermove', (e) => {
    if (e.pointerId !== pid) return;
    e.preventDefault();
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    lastX = e.clientX; lastY = e.clientY;
    const sens = cfg.lookSens || 1;
    // 拖过整个触控板宽度 ≈ 水平满偏；拖过整个高度 ≈ 垂直满偏
    const kx = sens / Math.max(46, dims.w);
    const ky = sens / Math.max(34, dims.h);
    lookX = clamp(lookX + dx * kx, -1, 1);
    lookY = clamp(lookY - dy * ky, -1, 1);
    updateLookKnob(false);
    send(true);
  });
  const end = (e) => {
    if (e.pointerId !== pid) return;
    pid = null;
    el.classList.remove('active');
    startLookReturn();           // 松手：立即按设定速度自动回正
    send(true);
  };
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', end);
  el.addEventListener('lostpointercapture', end);
  updateLookKnob(true);
}

/* ---------- 手机陀螺仪（视野 / 方向盘，互斥，共用同一套传感器与方向映射） ---------- */
const GYRO_YAW_SPAN = 28;      // 度：视野水平满偏基准角度（越小越灵敏）
const GYRO_PITCH_SPAN = 22;    // 度：视野垂直满偏基准角度
const GYRO_STEER_SPAN = 30;    // 度：方向盘满舵基准角度（灵敏度 1.0 时右转 30° 打满）
const GYRO_SMOOTH_TAU = 55;    // ms：低通时间常数，滤掉手抖与传感器高频噪声，保留手动转向跟随
const GYRO_DEAD = 0.30;        // 度：稳定零位半宽（≤0.30° 严格归零，覆盖静止噪声，无迟滞状态）
const GYRO_SOFT = 0.50;        // 度：软起转过渡带（0.30°~0.80° 平滑起转，回正与再转向走同一条曲线）
let gyroActive = false;
let nativeGyroSeen = false;    // 收到原生旋转矢量数据后忽略 Web deviceorientation，避免双源
let gyroWebBase = null;        // Web 事件的姿态基准 {beta, gamma}
let gyroWebListener = null;
let gyroSmoothYaw = 0, gyroSmoothPitch = 0;
let gyroSmoothSteerDeg = 0;
let gyroLastAt = 0;
let gyroSuppressUntil = 0;     // 方向翻转 / 校准后的短暂冻结窗口，防止瞬间跳变
let gyroScreenAngle = null;    // 上次记录的屏幕方向角

function screenAngleDeg() {
  const o = screen.orientation && screen.orientation.angle;
  return typeof o === 'number' ? o : (typeof window.orientation === 'number' ? window.orientation : 0);
}
function wrapDeg(d) {
  return ((d + 180) % 360 + 360) % 360 - 180;
}
// 连续、无状态的软死区：零位附近稳定归零，小角度平滑起转，
// 不引入「进入/退出」迟滞状态，回正后立刻可以微调，也不会在回正时突然跳大
function gyroSoftDead(deg) {
  const a = Math.abs(deg);
  if (a <= GYRO_DEAD) return 0;
  const u = a - GYRO_DEAD;
  const t = u / GYRO_SOFT;
  const out = u >= GYRO_SOFT ? u : GYRO_SOFT * t * t * (2 - t);
  return deg < 0 ? -out : out;
}
// 由设备轴增量求「视野向右」yaw 与「视野向上」pitch（转向取 -yaw 得到「方向盘向右」）
function gyroYawPitch(ax, ay) {
  // 部分机型 / ROM 的 screen.orientation.angle 会带小偏差（89/91/269），
  // 按 90° 取整归类，避免落回 0° 分支导致陀螺仪方向错乱
  const ang = ((Math.round(screenAngleDeg() / 90) * 90) % 360 + 360) % 360;
  if (ang === 90) return { yaw: -ax, pitch: -ay };
  if (ang === 270) return { yaw: ax, pitch: ay };
  if (ang === 180) return { yaw: -ay, pitch: ax };
  return { yaw: ay, pitch: -ax };
}
function applyGyroAxes(ax, ay, worldYaw) {
  // ax / ay：相对校准姿态、绕设备 X / Y 轴的右手法则旋转角（度），用于视野俯仰 / 偏航
  // worldYaw：新版 APK 提供的「相对校准的世界水平转角」（俯视顺时针/手机往右转为正），
  //   与屏幕方向 0°/90°/180°/270° 完全无关，杜绝手机倒置翻转时陀螺仪方向反号。
  //   旧 APK 未传第三参数时回退到 -yaw（与屏幕方向映射一致）。
  const now = performance.now();
  if (now < gyroSuppressUntil) return;
  const dt = gyroLastAt ? clamp(now - gyroLastAt, 1, 100) : 16;
  gyroLastAt = now;
  const alpha = 1 - Math.exp(-dt / GYRO_SMOOTH_TAU);
  if (cfg.gyroLook) {
    const { yaw, pitch } = gyroYawPitch(ax, ay);
    // 一阶低通平滑：滤掉高频噪声与手抖，时间常数 90ms，主动转向几乎无延迟
    gyroSmoothYaw += (yaw - gyroSmoothYaw) * alpha;
    gyroSmoothPitch += (pitch - gyroSmoothPitch) * alpha;
    const s = clamp(+cfg.gyroSens || 1, 0.05, 3);
    gyroLookX = clamp((gyroSmoothYaw / GYRO_YAW_SPAN) * s, -1, 1);
    gyroLookY = clamp((gyroSmoothPitch / GYRO_PITCH_SPAN) * s, -1, 1);
    updateLookKnob(false);
    send(false);
  } else if (cfg.gyroSteer) {
    const steerDeg = (typeof worldYaw === 'number' && isFinite(worldYaw))
      ? worldYaw : -gyroYawPitch(ax, ay).yaw;
    gyroSmoothSteerDeg += (steerDeg - gyroSmoothSteerDeg) * alpha;
    // 连续软死区：零位稳定、小角度起转线性，回正与再转向同一条曲线，无迟滞卡顿
    const s = clamp(+cfg.gyroSteerSens || 1, 0.05, 3);
    gyroSteerVal = clamp((gyroSoftDead(gyroSmoothSteerDeg) / GYRO_STEER_SPAN) * s, -1, 1);
    quickSteer();
    updateGyroSteerUI();
  }
}
// 屏幕方向翻转会切换轴映射：立刻冻结传感器、重新校准基准并柔和归零，避免从最左瞬间跳到最右
function onGyroScreenChange() {
  const ang = screenAngleDeg();
  if (gyroScreenAngle === null) { gyroScreenAngle = ang; return; }
  if (ang === gyroScreenAngle) return;
  gyroScreenAngle = ang;
  if (!gyroActive || !(cfg.gyroLook || cfg.gyroSteer)) return;
  gyroSuppressUntil = performance.now() + 400;
  gyroSmoothYaw = gyroSmoothPitch = 0;
  gyroSmoothSteerDeg = 0;
  gyroLastAt = 0;
  gyroWebBase = null;
  gyroLookX = gyroLookY = 0;
  gyroSteerVal = 0;
  try { if (window.PW && typeof window.PW.calibrate === 'function') window.PW.calibrate(); } catch (_) {}
  updateLookKnob(true);
  updateGyroSteerUI();
  quickSteer(true);
  toast('屏幕方向已变化，已自动回正校准');
}
// 陀螺仪转向时锁定系统屏幕方向，从源头杜绝横屏 0°/180° 自动翻转（需新版 APK 支持）
function syncGyroOrientationLock() {
  try {
    if (window.PW && typeof window.PW.lockOrientation === 'function') {
      window.PW.lockOrientation(!!(running && cfg.gyroSteer));
    }
  } catch (_) {}
}
function updateGyroSteerUI() {
  const tip = $('gyroSteerTip');
  if (!tip) return;
  const deg = Math.round(Math.abs(gyroSteerVal) * ((cfg.lock || 1080) / 2));
  const txt = Math.abs(gyroSteerVal) < 0.015 ? '陀螺仪转向 · 回正'
    : (gyroSteerVal > 0 ? '陀螺仪转向 · 右 ' : '陀螺仪转向 · 左 ') + deg + '°';
  if (tip.textContent !== txt) tip.textContent = txt;
  // 中央仪表下方也显示当前转向角（方向盘隐藏时仍有直观反馈）
  const arc = $('wArc');
  if (arc && cfg.gyroSteer) {
    const half = (cfg.lock || 1080) / 2;
    const arcDeg = clamp(gyroSteerVal, -1, 1) * WC.span;
    const show = Math.abs(arcDeg) >= 0.8;
    const key = show ? arcDeg.toFixed(1) : 'off';
    if (key !== wheelUi.gyroArcKey) {
      wheelUi.gyroArcKey = key;
      arc.setAttribute('d', show ? arcAt(WC.cx, WC.cy, WC.r, 0, arcDeg) : 'M 0 0');
      arc.setAttribute('stroke', arcDeg >= 0 ? 'var(--pink)' : 'var(--violet)');
      arc.setAttribute('opacity', show ? 1 : 0);
    }
  }
}
// 陀螺仪转向布局：刹车滑块移到屏幕左侧，油门留在右侧，滑块大小不变
function syncGyroSteerLayout() {
  const on = !!cfg.gyroSteer;
  document.body.classList.toggle('gyro-steer', on);
  const brake = $('brake'), slot = $('brakeSlot'), pedals = $('pedals');
  if (brake && slot && pedals) {
    if (on) {
      if (brake.parentElement !== slot) slot.appendChild(brake);
    } else {
      if (brake.parentElement !== pedals) pedals.insertBefore(brake, $('gear'));
    }
  }
  if (on) {
    wheelAngle = 0;
    wheelUi.arcKey = '';
    wheelUi.gyroArcKey = '';
  } else {
    gyroSteerVal = 0;
    wheelUi.arcKey = '';
    wheelUi.gyroArcKey = '';
  }
  updateWheelVisual(true);
  updateGyroSteerUI();
  syncPedalOffsets();
}
// 踏板水平可调范围：不超过所在侧栏宽减去踏板自身宽度，随屏幕尺寸自适应
function pedalOffsetMax() {
  const stage = document.querySelector('.stage');
  const col = document.querySelector('.steer-col');
  const pw = stage ? parseFloat(getComputedStyle(stage).getPropertyValue('--pedal-w')) || 70 : 70;
  let colW = col ? col.clientWidth : 0;
  if (colW < 10) {
    // 启动阶段 #app 尚未显示、宽度为 0：按 .stage 的 grid 规则估算侧栏宽度
    const w = window.innerWidth;
    const dashW = clamp(w * 0.4, 300, 440);
    const gap = clamp(w * 0.012, 8, 14);
    colW = Math.max(0, (w - dashW - 2 * gap) / 2);
  }
  return Math.round(clamp(colW - pw, 24, 140));
}
function syncPedalOffsets() {
  const max = pedalOffsetMax();
  const bx = Math.round(clamp(+cfg.brakeX || 0, 0, max));
  const tx = Math.round(clamp(+cfg.thrX || 0, 0, max));
  cfg.brakeX = bx; cfg.thrX = tx;
  const root = document.documentElement.style;
  root.setProperty('--brake-x', bx + 'px');
  root.setProperty('--thr-x', tx + 'px');
  const bp = $('brakePos'), tp = $('thrPos');
  if (bp) { bp.max = String(max); bp.value = String(bx); }
  if (tp) { tp.max = String(max); tp.value = String(tx); }
  const bv = $('brakePosVal'), tv = $('thrPosVal');
  if (bv) bv.textContent = String(bx);
  if (tv) tv.textContent = String(tx);
}
/* 踏板水平位置调整：仅从「设置 → 调整踏板位置」进入，回到主界面高亮踏板并左右拖动 */
function enterPedalEdit() {
  if (!cfg.gyroSteer) return;
  closeSheets();
  pedalEdit = true;
  document.body.classList.add('pedal-edit');
  $('pedalEditBar').classList.remove('hidden');
  toast('左右拖动高亮的刹车 / 油门调整水平位置');
}
function exitPedalEdit() {
  pedalEdit = false;
  document.body.classList.remove('pedal-edit');
  $('pedalEditBar').classList.add('hidden');
  document.querySelectorAll('.pedal.pos-dragging').forEach((el) => el.classList.remove('pos-dragging'));
  saveCfg();
  toast('踏板位置已保存');
}
function setupPedalEdit() {
  let pid = null, el = null, x0 = 0, v0 = 0, dir = '';
  const onDown = (e) => {
    if (!pedalEdit || pid !== null || e.button > 0) return;
    const p = e.target && e.target.closest ? e.target.closest('.pedal') : null;
    if (!p || (p.id !== 'brake' && p.id !== 'throttle')) return;
    e.preventDefault();
    e.stopPropagation();
    pid = e.pointerId; el = p; x0 = e.clientX;
    dir = p.id === 'brake' ? 'brake' : 'thr';
    v0 = dir === 'brake' ? (+cfg.brakeX || 0) : (+cfg.thrX || 0);
    try { p.setPointerCapture(pid); } catch (_) {}
    p.classList.add('pos-dragging');
  };
  const onMove = (e) => {
    if (e.pointerId !== pid) return;
    e.preventDefault();
    e.stopPropagation();
    const dx = e.clientX - x0;
    const v = Math.round(clamp(v0 + (dir === 'brake' ? dx : -dx), 0, pedalOffsetMax()));
    if (dir === 'brake') cfg.brakeX = v; else cfg.thrX = v;
    syncPedalOffsets();
    saveCfg();
  };
  const onEnd = (e) => {
    if (e.pointerId !== pid) return;
    e.stopPropagation();
    if (el) el.classList.remove('pos-dragging');
    pid = null; el = null;
  };
  document.addEventListener('pointerdown', onDown, true);
  document.addEventListener('pointermove', onMove, true);
  document.addEventListener('pointerup', onEnd, true);
  document.addEventListener('pointercancel', onEnd, true);
  document.addEventListener('lostpointercapture', onEnd, true);
}
/* ================= 界面自由布局：拖动模块改位置/大小 + 顶部贴边精细调节栏 ================= */
let uiEdit = null;
let uiEditPrevSteerMode = null;
function uiBlockEl(key) {
  const sel = UIE_SELECT[key];
  if (sel) return document.querySelector(sel);
  return uiItemElements(key)[0] || null;
}
function rebuildUiTargetOptions() {
  const targetSel = $('uiTargetSel');
  if (!targetSel) return;
  const cur = uiEdit ? uiEdit.sel : '';
  targetSel.innerHTML = '';
  const g1 = document.createElement('optgroup');
  g1.label = isTruckMode() ? '大模块（不含按键容器）' : '大模块';
  currentUiModuleKeys().forEach((k) => {
    const o = document.createElement('option');
    o.value = k; o.textContent = UIE_LABELS[k] || k; g1.appendChild(o);
  });
  targetSel.appendChild(g1);
  const items = isTruckMode() ? uiItemKeys() : [];
  if (items.length) {
    const g2 = document.createElement('optgroup');
    g2.label = '小按键 / 小组件（可单独移动缩放）';
    items.forEach((k) => {
      const o = document.createElement('option');
      o.value = k; o.textContent = uiItemLabel(k); g2.appendChild(o);
    });
    targetSel.appendChild(g2);
  }
  if (cur && Array.from(targetSel.options).some((o) => o.value === cur)) targetSel.value = cur;
}
function syncUiModuleAttrs() {
  // 按键容器 actions / wheelKeys 只在非卡车模式作为大模块参与调整；卡车模式改为每个小按键独立调整
  ['actions', 'wheelKeys'].forEach((k) => {
    const el = document.querySelector(UIE_SELECT[k]);
    if (!el) return;
    if (isTruckMode()) {
      el.removeAttribute('data-uie'); el.removeAttribute('data-uie-label');
    } else if (!el.hasAttribute('data-uie')) {
      el.setAttribute('data-uie', k); el.setAttribute('data-uie-label', UIE_LABELS[k] || k);
    }
  });
}
function applyUiLayout() {
  if (!cfg.uiLayout) cfg.uiLayout = defaultUiLayout();
  if (!cfg.uiItems) cfg.uiItems = {};
  const W = window.innerWidth || 1, H = window.innerHeight || 1;
  const root = document.documentElement.style;
  let custom = false;
  const keys = currentUiModuleKeys();
  // 先复位全部大模块变量（切换预设后不残留上一种模式的位移/缩放）
  UIE_KEYS.forEach((k) => {
    root.setProperty('--uie-' + k + '-x', '0px');
    root.setProperty('--uie-' + k + '-y', '0px');
    root.setProperty('--uie-' + k + '-s', '1');
  });
  keys.forEach((k) => {
    const it = cfg.uiLayout[k] || { x: 0, y: 0, s: 1 };
    root.setProperty('--uie-' + k + '-x', ((+it.x || 0) * W).toFixed(1) + 'px');
    root.setProperty('--uie-' + k + '-y', ((+it.y || 0) * H).toFixed(1) + 'px');
    root.setProperty('--uie-' + k + '-s', String(+it.s || 1));
    if (Math.abs(+it.x || 0) > 1e-4 || Math.abs(+it.y || 0) > 1e-4 || Math.abs((+it.s || 1) - 1) > 1e-3) custom = true;
  });
  // 内部小按键 / 小组件：按钮会被动态重建，所以每次统一重设（用独立 translate/scale 属性，不覆盖按下时的 transform）
  document.querySelectorAll('.act, #centerBtn, .turn-btn, .cc-btn, .tile').forEach((el) => {
    el.style.removeProperty('translate');
    el.style.removeProperty('scale');
  });
  if (isTruckMode()) {
    Object.keys(cfg.uiItems).forEach((k) => {
      const it = cfg.uiItems[k];
      if (!it) return;
      const x = +it.x || 0, y = +it.y || 0;
      const legacyS = (it.s === undefined || it.s === null) ? 1 : (+it.s || 1);
      const w = (it.w === undefined || it.w === null) ? legacyS : (+it.w || 1);
      const h = (it.h === undefined || it.h === null) ? legacyS : (+it.h || 1);
      if (Math.abs(x) < 1e-4 && Math.abs(y) < 1e-4 && Math.abs(w - 1) < 1e-3 && Math.abs(h - 1) < 1e-3) return;
      uiItemElements(k).forEach((el) => {
        if (Math.abs(x) > 1e-4 || Math.abs(y) > 1e-4) el.style.translate = (x * W).toFixed(1) + 'px ' + (y * H).toFixed(1) + 'px';
        if (Math.abs(w - 1) > 1e-3 || Math.abs(h - 1) > 1e-3) el.style.scale = w + ' ' + h;
        custom = true;
      });
    });
  }
  syncUiModuleAttrs();
  document.body.classList.toggle('ui-custom', custom);
}
function uiFineSetText(id, text) {
  const el = $(id);
  if (el) el.textContent = text;
}
function syncUiFine() {
  const key = uiEdit && uiEdit.sel;
  const item = !!key && isUiItemKey(key);
  const it = (key && uiStoreFor(key)[key]) || (item ? { x: 0, y: 0, w: 1, h: 1 } : { x: 0, y: 0, s: 1 });
  const W = window.innerWidth || 1, H = window.innerHeight || 1;
  const xEl = $('uiFineX'), yEl = $('uiFineY'), sEl = $('uiFineS');
  const wEl = $('uiFineW'), hEl = $('uiFineH');
  const act = document.activeElement;
  if (xEl && act !== xEl) xEl.value = String(+it.x || 0);
  if (yEl && act !== yEl) yEl.value = String(+it.y || 0);
  if (sEl && !item && act !== sEl) sEl.value = String(+it.s || 1);
  const legacyS = (it.s === undefined || it.s === null) ? 1 : (+it.s || 1);
  const wv = (it.w === undefined || it.w === null) ? legacyS : (+it.w || 1);
  const hv = (it.h === undefined || it.h === null) ? legacyS : (+it.h || 1);
  if (wEl && act !== wEl) wEl.value = String(wv);
  if (hEl && act !== hEl) hEl.value = String(hv);
  const sRow = $('uiFineSRow'), wRow = $('uiFineWRow'), hRow = $('uiFineHRow');
  if (sRow) sRow.classList.toggle('hidden', item);
  if (wRow) wRow.classList.toggle('hidden', !item);
  if (hRow) hRow.classList.toggle('hidden', !item);
  const px = (v, span) => {
    const n = Math.round((+v || 0) * span);
    return (n > 0 ? '+' : '') + n + 'px';
  };
  uiFineSetText('uiFineXVal', px(it.x, W));
  uiFineSetText('uiFineYVal', px(it.y, H));
  uiFineSetText('uiFineSVal', ((+it.s || 1).toFixed(2)) + '×');
  uiFineSetText('uiFineWVal', (wv.toFixed(2)) + '×');
  uiFineSetText('uiFineHVal', (hv.toFixed(2)) + '×');
  uiFineSetText('uiFineName', key ? uiLabel(key) : '先点选一个模块');
  const sel = $('uiTargetSel');
  if (sel && key && sel.value !== key) sel.value = key;
}
function selectUiBlock(key) {
  if (!uiEdit) return;
  if (isUiItemKey(key)) { if (!uiItemElements(key).length) return; }
  else if (!cfg.uiLayout || !cfg.uiLayout[key]) return;
  uiEdit.sel = key;
  document.querySelectorAll('[data-uie].uie-sel').forEach((n) => n.classList.remove('uie-sel'));
  if (isUiItemKey(key)) uiItemElements(key).forEach((n) => n.classList.add('uie-sel'));
  else { const el = uiBlockEl(key); if (el) el.classList.add('uie-sel'); }
  syncUiFine();
}
function applyUiFineField(field, raw, commit) {
  const key = uiEdit && uiEdit.sel;
  if (!key) return;
  if (!isUiItemKey(key) && (!cfg.uiLayout || !cfg.uiLayout[key])) return;
  const item = isUiItemKey(key);
  const store = uiStoreFor(key);
  if (!store[key]) store[key] = item ? { x: 0, y: 0, w: 1, h: 1 } : { x: 0, y: 0, s: 1 };
  const it = store[key];
  if (field === 's') {
    const s = +clamp(+raw || 1, UIE_S_MIN, UIE_S_MAX).toFixed(3);
    if (item) { it.w = s; it.h = s; } else it.s = s;
  } else if (field === 'w' || field === 'h') {
    if (!item) return;
    it[field] = +clamp(+raw || 1, UIE_W_MIN, UIE_W_MAX).toFixed(3);
  } else {
    it[field] = +clamp(+raw || 0, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4);
  }
  applyUiLayout();
  syncUiFine();
  if (commit) saveCfg();
}
function toggleUiFine(force) {
  const panel = $('uiFinePanel'), btn = $('uiFineToggle');
  if (!panel || !btn) return;
  const show = typeof force === 'boolean' ? force : panel.classList.contains('hidden');
  panel.classList.toggle('hidden', !show);
  btn.textContent = show ? '收起 ▴' : '精细调节 ▾';
  btn.setAttribute('aria-expanded', show ? 'true' : 'false');
  if (show) syncUiFine();
}
function enterUiLayoutEdit() {
  if (uiEdit) return;
  if (typeof pedalEdit !== 'undefined' && pedalEdit) { try { exitPedalEdit(); } catch (_) {} }
  closeSheets();
  // 陀螺仪转向时方向盘隐藏、刹车停靠在左侧：编辑期间临时切回方向盘模式，退出后自动恢复
  uiEditPrevSteerMode = cfg.gyroSteer ? 'gyro' : null;
  if (uiEditPrevSteerMode) {
    cfg.steerMode = 'wheel'; cfg.gyroSteer = false;
    if (typeof syncGyroLook === 'function') syncGyroLook();
    else if (typeof syncGyroSteerLayout === 'function') syncGyroSteerLayout();
    send(true);
  }
  document.body.classList.add('ui-editing');
  const bar = $('uiEditBar');
  if (bar) bar.classList.remove('hidden');
  toggleUiFine(false);
  syncUiModuleAttrs();
  currentUiModuleKeys().forEach((k) => {
    const el = uiBlockEl(k);
    if (!el) return;
    if (!el.hasAttribute('data-uie')) {
      el.setAttribute('data-uie', k);
      if (!el.hasAttribute('data-uie-label')) el.setAttribute('data-uie-label', UIE_LABELS[k] || k);
    }
    if (!el.querySelector('.uie-resize')) {
      const h = document.createElement('span');
      h.className = 'uie-resize';
      h.setAttribute('aria-hidden', 'true');
      h.textContent = '⤡';
      el.appendChild(h);
    }
  });
  // 内部小按键 / 小组件（功能按键区与方向盘上方四键的每个按键、转向灯、巡航加减速、回正按钮、信息卡片）
  if (isTruckMode()) {
    uiItemKeys().forEach((k) => {
      uiItemElements(k).forEach((el) => {
        if (!el.hasAttribute('data-uie')) {
          el.setAttribute('data-uie', k);
          el.setAttribute('data-uie-label', uiLabel(k));
        }
        if (!el.querySelector('.uie-resize')) {
          const h = document.createElement('span');
          h.className = 'uie-resize';
          h.setAttribute('aria-hidden', 'true');
          h.textContent = '⤡';
          el.appendChild(h);
        }
      });
    });
  }
  rebuildUiTargetOptions();
  uiEdit = { sel: '', key: '', pid: null, mode: '', el: null };
  const def = (uiBlockEl('wheel') || uiBlockEl('gauge')) ? 'wheel' : UIE_KEYS[0];
  selectUiBlock(def);
  toast(isTruckMode()
    ? '点选任意小按键 / 小组件（或大模块）拖动改位置 · 拖右下角圆点等比缩放，展开顶部「精细调节」可分别调宽度 / 高度'
    : '点选任意模块拖动改位置 · 拖右下角圆点或展开顶部「精细调节」改大小');
}
function exitUiLayoutEdit(save) {
  if (!uiEdit) return;
  if (uiEdit.pid !== null) {
    try { if (uiEdit.el) uiEdit.el.classList.remove('uie-active'); } catch (_) {}
    if (uiEdit.el) { try { uiEdit.el.releasePointerCapture(uiEdit.pid); } catch (_) {} }
  }
  uiEdit = null;
  document.body.classList.remove('ui-editing');
  const bar = $('uiEditBar');
  if (bar) bar.classList.add('hidden');
  toggleUiFine(false);
  document.querySelectorAll('.uie-resize').forEach((n) => n.remove());
  document.querySelectorAll('[data-uie].uie-sel').forEach((n) => n.classList.remove('uie-sel'));
  document.querySelectorAll('[data-uie^="act:"],[data-uie^="btn:"],[data-uie^="cc:"],[data-uie^="tile:"]').forEach((n) => {
    n.removeAttribute('data-uie'); n.removeAttribute('data-uie-label');
  });
  if (uiEditPrevSteerMode === 'gyro') {
    cfg.steerMode = 'gyro'; cfg.gyroSteer = true; cfg.gyroLook = false;
    if (typeof syncGyroLook === 'function') syncGyroLook();
    else if (typeof syncGyroSteerLayout === 'function') syncGyroSteerLayout();
    send(true);
    try { syncSettingsUI(); } catch (_) {}
  }
  uiEditPrevSteerMode = null;
  applyUiLayout();
  if (save !== false) saveCfg();
}
function resetUiLayout() {
  cfg.uiLayout = defaultUiLayout();
  cfg.uiItems = {};
  applyUiLayout();
  if (uiEdit) { rebuildUiTargetOptions(); syncUiFine(); }
  saveCfg();
  toast('界面布局已恢复默认');
}
function setupUiLayoutEdit() {
  // 顶部下拉选择目标模块（元素被其他模块遮住时也能选到）
  const targetSel = $('uiTargetSel');
  rebuildUiTargetOptions();
  if (targetSel) targetSel.addEventListener('change', () => { selectUiBlock(targetSel.value); });
  // 顶部精细调节栏：展开/收起
  const fineToggle = $('uiFineToggle');
  if (fineToggle) fineToggle.addEventListener('click', () => toggleUiFine());
  // 滑块：左右 / 上下 / 大小（大模块）/ 宽度 / 高度（小按键与小组件分别可调）
  [['uiFineX', 'x'], ['uiFineY', 'y'], ['uiFineS', 's'], ['uiFineW', 'w'], ['uiFineH', 'h']].forEach(([id, field]) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('input', () => applyUiFineField(field, +el.value, false));
    el.addEventListener('change', () => applyUiFineField(field, +el.value, true));
  });
  // 正负微调按钮（控制按键），每点一次按当前屏幕尺寸小幅移动/缩放
  document.querySelectorAll('.uie-nudge').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (!uiEdit || !uiEdit.sel) return;
      const field = btn.getAttribute('data-uie-field');
      const dir = +btn.getAttribute('data-dir') || 0;
      const item = isUiItemKey(uiEdit.sel);
      const store = uiStoreFor(uiEdit.sel);
      if (!store[uiEdit.sel]) store[uiEdit.sel] = item ? { x: 0, y: 0, w: 1, h: 1 } : { x: 0, y: 0, s: 1 };
      const it = store[uiEdit.sel];
      if (!it || !field) return;
      const isScale = field === 's' || field === 'w' || field === 'h';
      const step = isScale ? 0.02 : 0.004;
      const base = isScale ? (+it[field] || 1) : (+it[field] || 0);
      applyUiFineField(field, base + dir * step, true);
    });
  });
  const onDown = (e) => {
    if (!uiEdit || !document.body.classList.contains('ui-editing')) return;
    if (uiEdit.pid !== null || e.button > 0) return;
    const hit = e.target && e.target.closest ? e.target.closest('[data-uie]') : null;
    if (!hit) return;
    let el = hit, key = hit.getAttribute('data-uie');
    // 内部小按键 / 小组件：直接用它的 item key，不再映射回父模块
    if (isUiItemKey(key)) {
      if (!uiItemElements(key).length) return;
    } else if (!UIE_SELECT[key] || uiBlockEl(key) !== hit) {
      // 兼容：万一某元素仍带旧 data-uie，映射到实际受控节点
      const controlled = Object.keys(UIE_SELECT).find((k) => uiBlockEl(k) === hit || (uiBlockEl(k) && uiBlockEl(k).contains(hit)));
      if (!controlled) return;
      key = controlled;
      el = uiBlockEl(key);
    }
    if (!key) return;
    if (!isUiItemKey(key) && (!cfg.uiLayout || !cfg.uiLayout[key])) return;
    const store = uiStoreFor(key);
    const isItem = isUiItemKey(key);
    if (!store[key]) store[key] = isItem ? { x: 0, y: 0, w: 1, h: 1 } : { x: 0, y: 0, s: 1 };
    e.preventDefault();
    e.stopPropagation();
    selectUiBlock(key);
    const cur = store[key];
    const r = el.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const d0 = Math.hypot(e.clientX - cx, e.clientY - cy);
    const isHandle = !!(e.target.closest && e.target.closest('.uie-resize'));
    uiEdit = {
      sel: key,
      key,
      store,
      pid: e.pointerId,
      el,
      mode: isHandle ? 'scale' : 'move',
      x0: e.clientX, y0: e.clientY,
      lx: +cur.x || 0, ly: +cur.y || 0, ls: +cur.s || 1,
      lw: (cur.w === undefined || cur.w === null) ? ((cur.s === undefined || cur.s === null) ? 1 : (+cur.s || 1)) : (+cur.w || 1),
      lh: (cur.h === undefined || cur.h === null) ? ((cur.s === undefined || cur.s === null) ? 1 : (+cur.s || 1)) : (+cur.h || 1),
      cx, cy, d0: Math.max(24, d0),
    };
    try { el.setPointerCapture(e.pointerId); } catch (_) {}
    el.classList.add('uie-active');
  };
  const onMove = (e) => {
    if (!uiEdit || uiEdit.pid === null || e.pointerId !== uiEdit.pid || !uiEdit.key) return;
    e.preventDefault();
    e.stopPropagation();
    const it = uiEdit.store && uiEdit.store[uiEdit.key];
    if (!it) return;
    const W = window.innerWidth || 1, H = window.innerHeight || 1;
    if (uiEdit.mode === 'move') {
      it.x = +clamp(uiEdit.lx + (e.clientX - uiEdit.x0) / W, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4);
      it.y = +clamp(uiEdit.ly + (e.clientY - uiEdit.y0) / H, -UIE_XY_MAX, UIE_XY_MAX).toFixed(4);
    } else {
      const d = Math.hypot(e.clientX - uiEdit.cx, e.clientY - uiEdit.cy);
      const ratio = Math.max(0.05, d / uiEdit.d0);
      if (isUiItemKey(uiEdit.key)) {
        // 拖右下角圆点：小按键 / 小组件整体等比缩放（宽高一起变）；要分别调长宽请用精细调节里的宽度 / 高度滑块
        it.w = +clamp(uiEdit.lw * ratio, UIE_W_MIN, UIE_W_MAX).toFixed(3);
        it.h = +clamp(uiEdit.lh * ratio, UIE_W_MIN, UIE_W_MAX).toFixed(3);
        if ('s' in it) delete it.s;
      } else {
        it.s = +clamp(uiEdit.ls * ratio, UIE_S_MIN, UIE_S_MAX).toFixed(3);
      }
    }
    applyUiLayout();
    syncUiFine();
  };
  const onEnd = (e) => {
    if (!uiEdit || uiEdit.pid === null || e.pointerId !== uiEdit.pid) return;
    try { if (uiEdit.el) uiEdit.el.classList.remove('uie-active'); } catch (_) {}
    uiEdit.pid = null;
    uiEdit.key = '';
    uiEdit.mode = '';
    uiEdit.el = null;
    saveCfg();
  };
  document.addEventListener('pointerdown', onDown, true);
  document.addEventListener('pointermove', onMove, true);
  document.addEventListener('pointerup', onEnd, true);
  document.addEventListener('pointercancel', onEnd, true);
  document.addEventListener('lostpointercapture', onEnd, true);
}
/* 设置页滑轨防误触：竖向滑动交给页面滚动，触控仅横向拖动或长按后拖动才解锁；鼠标与键盘保持原样 */
function setupSafeSliders() {
  document.querySelectorAll('.set-body .slider-row').forEach((row) => {
    const input = row.querySelector('input[type=range]');
    if (!input) return;
    let pid = null, x0 = 0, y0 = 0, downT = 0, engaged = false, holdX = null;
    const valueFromX = (x) => {
      const r = input.getBoundingClientRect();
      const pad = 10;                                // 约半个滑块手柄宽度
      const min = +input.min || 0, max = +input.max || 100, step = +input.step || 1;
      const t = clamp((x - r.left - pad) / Math.max(1, r.width - pad * 2), 0, 1);
      return clamp(Math.round((min + t * (max - min)) / step) * step, min, max);
    };
    const apply = (v) => {
      if (Math.abs(+input.value - v) < 1e-6) return;
      input.value = String(v);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    };
    const release = (id) => {
      try { if (row.hasPointerCapture(id)) row.releasePointerCapture(id); } catch (_) {}
    };
    row.addEventListener('pointerdown', (e) => {
      if (row.classList.contains('off') || e.button > 0) return;
      const r = input.getBoundingClientRect();
      if (e.clientY < r.top - 8 || e.clientY > r.bottom + 8) return;   // 标签区域不拦截
      pid = e.pointerId; x0 = e.clientX; y0 = e.clientY; downT = performance.now();
      engaged = false; holdX = null;
      // 触摸指针不显式捕获：Android WebView 下显式 setPointerCapture 会接管手势，
      // 导致整个设置页竖向划不动；只靠 touch-action:pan-y 让原生滚动优先。
      if (e.pointerType === 'mouse') {
        try { row.setPointerCapture(pid); } catch (_) {}
        engaged = true;
        row.classList.add('slider-active');
        apply(valueFromX(e.clientX));
      }
    });
    row.addEventListener('pointermove', (e) => {
      if (e.pointerId !== pid) return;
      const dx = e.clientX - x0, dy = e.clientY - y0;
      if (!engaged) {
        // 竖向滚动意图：立即彻底放行并释放捕获，绝不改动数值
        if (Math.abs(dy) > 7 && Math.abs(dy) > Math.abs(dx)) {
          const old = pid; pid = null; release(old);
          row.classList.remove('slider-active');
          return;
        }
        // 长按原地解锁，或明确的横向拖动解锁
        const hold = performance.now() - downT >= 260 && Math.hypot(dx, dy) < 10;
        if (!((Math.abs(dx) >= 12 && Math.abs(dx) >= Math.abs(dy) * 1.1) || hold)) return;
        engaged = true;
        holdX = hold ? e.clientX : null;
        row.classList.add('slider-active');
        if (e.pointerType === 'mouse') {
          try { row.setPointerCapture(pid); } catch (_) {}
        }
      }
      if (holdX !== null) {
        if (Math.abs(e.clientX - holdX) < 4) return;
        holdX = null;
      }
      e.preventDefault();
      apply(valueFromX(e.clientX));
    });
    const end = (e) => {
      release(e.pointerId);
      if (e.pointerId !== pid) return;
      pid = null; engaged = false; holdX = null;
      row.classList.remove('slider-active');
    };
    row.addEventListener('pointerup', end);
    row.addEventListener('pointercancel', end);
    row.addEventListener('lostpointercapture', end);
  });
  // 统一检测 APK 环境：__PW_APK__ 由原生 onPageFinished 注入，可能晚于 boot()，
  // 因此必须在每次 touchstart 动态读取，不能只在初始化时判断一次。
  const isApkWebView = () => !!(window.__PW_APK__ ||
    (document.body && document.body.classList.contains('pw-apk')) ||
    (window.PW && typeof window.PW.sensorInfo === 'function'));
  if (isApkWebView()) document.body.classList.add('pw-apk');
  // 所有弹层的滚动区统一纳入兜底：设置页滑不动时，用户打开的诊断弹层也可能被定制内核吞掉滚动。
  // 原生观察通道只滚当前可见、且可滚动的那个 .sheet-body，保证不双滚。
  window.__pwNeedNativeScroll = false;
  window.__pwNativeScrollHandlers = [];
  window.__pwNativeScroll = (dy) => {
    if (!window.__pwNeedNativeScroll) return;
    for (const h of window.__pwNativeScrollHandlers) {
      const el = h.el;
      const sheet = el.closest('.sheet');
      if (sheet && sheet.classList.contains('hidden')) continue;
      if (el.scrollHeight <= el.clientHeight + 2) continue;
      el.scrollTop += dy;
      window.__pwNativeScrollHits = (window.__pwNativeScrollHits || 0) + 1;
      h.markScrolling();
      return;
    }
  };
  document.querySelectorAll('.sheet-body').forEach((body) => {
    let t = null;
    const markScrolling = () => {
      body.classList.add('scrolling');
      clearTimeout(t);
      t = setTimeout(() => body.classList.remove('scrolling'), 140);
    };
    body.addEventListener('scroll', markScrolling, { passive: true });
    // 跨机型统一滚动接管：始终保留原生滚动优先；若手指竖划而 scrollTop 纹丝不动，
    // 说明该 WebView 吞掉了嵌套滚动，则由非 passive 的 touchmove 立即接管 scrollTop。
    let tid = null, x0 = 0, y0 = 0, prevY = 0, startTop = 0, pendingAt = 0;
    let manual = false, veto = false, apkTouch = false;
    window.__pwNativeScrollHandlers.push({ el: body, markScrolling });
    body.addEventListener('touchstart', (e) => {
      if (e.touches.length !== 1) { tid = null; manual = false; veto = false; pendingAt = 0; window.__pwNeedNativeScroll = false; return; }
      const p = e.touches[0];
      tid = p.identifier; x0 = p.clientX; y0 = prevY = p.clientY;
      startTop = body.scrollTop; manual = false; veto = false; pendingAt = 0;
      apkTouch = isApkWebView();
      // 只有文本类输入框需要保留自身手势；复选框/下拉框/颜色选择/按钮不再一票否决，
      // 否则手指恰好从这些控件起手时，原生滚动被控件吞掉、JS 又因 veto 不接管，整页划不动。
      if (e.target && e.target.closest('textarea, input[type=text], input[type=number], input[type=search], input[type=password], input:not([type])')) {
        veto = true;
        window.__pwNeedNativeScroll = false;
        return;
      }
      window.__pwNeedNativeScroll = true;
    }, { passive: true });
    body.addEventListener('touchmove', (e) => {
      if (tid === null || e.touches.length !== 1) return;
      const p = Array.from(e.touches).find((q) => q.identifier === tid);
      if (!p) return;
      window.__pwNeedNativeScroll = false;   // touchmove 已到达页面，原生兜底通道让位
      const dx = p.clientX - x0, dy = p.clientY - y0;
      if (!manual) {
        if (veto) return;
        if (Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy)) { veto = true; return; }  // 横向手势交给滑轨
        if (document.querySelector('.sheet-body .slider-row.slider-active')) { veto = true; return; }
        if (Math.abs(body.scrollTop - startTop) > 0.5) { veto = true; return; }  // 原生滚动正常，不双滚
        if (body.scrollHeight <= body.clientHeight + 2) { veto = true; return; }
        const minDy = apkTouch ? 6 : 18;
        if (Math.abs(dy) < minDy || Math.abs(dy) <= Math.abs(dx)) return;
        // 给原生滚动一帧（APK）/ 40ms（浏览器）启动机会，仍不动即透明接管累计位移
        const now = performance.now();
        if (!pendingAt) { pendingAt = now; return; }
        if (now - pendingAt < (apkTouch ? 16 : 40)) return;
        if (Math.abs(body.scrollTop - startTop) > 0.5) { veto = true; return; }
        manual = true;
        window.__pwJsScrollHits = (window.__pwJsScrollHits || 0) + 1;
        body.scrollTop = startTop + (y0 - p.clientY);
        prevY = p.clientY;
        markScrolling();
        e.preventDefault();
        return;
      }
      e.preventDefault();
      body.scrollTop += prevY - p.clientY;
      prevY = p.clientY;
      markScrolling();
    }, { passive: false });
    const endTouch = () => { tid = null; manual = false; veto = false; pendingAt = 0; window.__pwNeedNativeScroll = false; };
    body.addEventListener('touchend', endTouch, { passive: true });
    body.addEventListener('touchcancel', endTouch, { passive: true });
  });
}
function onWebOrientation(e) {
  if (!(cfg.gyroLook || cfg.gyroSteer) || nativeGyroSeen || e.beta == null || e.gamma == null) return;
  if (!gyroWebBase) gyroWebBase = { beta: e.beta, gamma: e.gamma };
  applyGyroAxes(wrapDeg(e.beta - gyroWebBase.beta), wrapDeg(e.gamma - gyroWebBase.gamma));
}
function syncGyroCalBtns() {
  const on = !!(cfg.gyroLook || cfg.gyroSteer);
  const txt = cfg.gyroSteer ? '以当前姿态校准方向盘' : '以当前姿态校准视野';
  document.querySelectorAll('.gyro-cal').forEach((el) => {
    el.classList.toggle('hidden', !on);
    if (el.id === 'gyroCalBtn') el.textContent = txt;
    else el.title = txt;
  });
}
function calibrateGyro() {
  gyroWebBase = null;
  gyroSmoothYaw = gyroSmoothPitch = 0;
  gyroSmoothSteerDeg = 0;
  gyroLastAt = 0;
  gyroSuppressUntil = performance.now() + 100;
  gyroScreenAngle = screenAngleDeg();
  gyroLookX = gyroLookY = 0;
  gyroSteerVal = 0;
  wheelAngle = 0;
  try {
    if (window.PW && typeof window.PW.calibrate === 'function') window.PW.calibrate();
    if (typeof DeviceOrientationEvent !== 'undefined' &&
        typeof DeviceOrientationEvent.requestPermission === 'function') {
      DeviceOrientationEvent.requestPermission().catch(() => {});
    }
  } catch (_) {}
  updateLookKnob(true);
  updateGyroSteerUI();
  quickSteer(true);
  toast(cfg.gyroSteer ? '方向盘已回正校准' : '视野已回正校准');
}
function syncGyroLook() {
  // 陀螺仪视野在键盘兼容模式下锁定；陀螺仪转向仍可用（lx 在键盘模式映射为左右方向键）
  const want = running && (!!cfg.gyroSteer || (!!cfg.gyroLook && serverMode !== 'keyboard'));
  if (want === gyroActive) {
    // 传感器保持开启，但模式互斥切换时清零另一通道的残留量
    if (!cfg.gyroLook && (gyroLookX || gyroLookY)) {
      gyroLookX = gyroLookY = 0;
      updateLookKnob(true);
      send(true);
    }
    if (!cfg.gyroSteer) {
      gyroSteerVal = 0;
      gyroSmoothSteerDeg = 0;
    }
    syncGyroSteerLayout();
    syncGyroOrientationLock();
    return;
  }
  gyroActive = want;
  if (want) {
    nativeGyroSeen = false;
    gyroWebBase = null;
    gyroSmoothYaw = gyroSmoothPitch = 0;
    gyroSmoothSteerDeg = 0;
    gyroLastAt = 0;
    gyroSuppressUntil = performance.now() + 100;
    gyroScreenAngle = screenAngleDeg();
    gyroLookX = gyroLookY = 0;
    gyroSteerVal = 0;
    try { if (window.PW && typeof window.PW.startSensor === 'function') window.PW.startSensor(); } catch (_) {}
    if (!gyroWebListener) {
      gyroWebListener = onWebOrientation;
      window.addEventListener('deviceorientation', gyroWebListener, true);
    }
  } else {
    gyroLookX = gyroLookY = 0;
    gyroSteerVal = 0;
    gyroSmoothYaw = gyroSmoothPitch = 0;
    gyroSmoothSteerDeg = 0;
    gyroLastAt = 0;
    if (gyroWebListener) {
      window.removeEventListener('deviceorientation', gyroWebListener, true);
      gyroWebListener = null;
    }
    try { if (window.PW && typeof window.PW.stopSensor === 'function') window.PW.stopSensor(); } catch (_) {}
  }
  syncGyroSteerLayout();
  syncGyroOrientationLock();
  updateLookKnob(true);
  send(true);
}
// APK 原生旋转矢量传感器回调（ax, ay 为设备轴相对角；worldYaw 为新版 APK 提供的世界水平转角）
window.__pwNatOrient = (ax, ay, worldYaw) => {
  if (!(cfg.gyroLook || cfg.gyroSteer) || !gyroActive) return;
  nativeGyroSeen = true;
  applyGyroAxes(ax, ay, worldYaw);
};
// APK 从后台 / 休眠恢复时重新校准：静默清零平滑量与输出，不弹提示打扰
window.__pwNatResume = () => {
  gyroWebBase = null;
  gyroSmoothYaw = gyroSmoothPitch = 0;
  gyroSmoothSteerDeg = 0;
  gyroLastAt = 0;
  gyroSuppressUntil = performance.now() + 100;
  gyroScreenAngle = screenAngleDeg();
  gyroLookX = gyroLookY = 0;
  gyroSteerVal = 0;
  updateLookKnob(true);
  updateGyroSteerUI();
  quickSteer(true);
};
if (screen.orientation && typeof screen.orientation.addEventListener === 'function') {
  screen.orientation.addEventListener('change', onGyroScreenChange);
}
window.addEventListener('orientationchange', onGyroScreenChange);

/* ================= 车辆仪表盘（SVG 车速表 + 遥测） ================= */
const SVG_NS = 'http://www.w3.org/2000/svg';
const G = { cx: 220, cy: 190, r: 138, span: 110, vbW: 440, vbH: 262, max: 140 };
const gaugeEls = {};
function polar(deg, r) {
  const a = deg * Math.PI / 180;
  return [G.cx + r * Math.sin(a), G.cy - r * Math.cos(a)];
}
function arcPath(a0, a1, r) {
  return arcAt(G.cx, G.cy, r, a0, a1);
}
function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const k in attrs) el.setAttribute(k, attrs[k]);
  return el;
}
function speedAngle(v) {
  return -G.span + (2 * G.span) * clamp(v / G.max, 0, 1);
}
function buildGauge() {
  const svg = $('gauge');
  svg.setAttribute('viewBox', `0 0 ${G.vbW} ${G.vbH}`);
  svg.innerHTML = '';

  // 超速光晕：沿仪表半圆弧的红色呼吸光晕（不改变任何原有 UI 配色）
  svg.appendChild(svgEl('path', { d: arcPath(-G.span, G.span, G.r), class: 'g-over-halo-soft' }));
  svg.appendChild(svgEl('path', { d: arcPath(-G.span, G.span, G.r), class: 'g-over-halo' }));

  // 底弧（0 → 140 km/h）
  svg.appendChild(svgEl('path', { d: arcPath(-G.span, G.span, G.r), class: 'g-track' }));
  svg.appendChild(svgEl('path', { d: arcPath(-G.span, G.span, G.r - 16), class: 'g-track2' }));

  // 刻度与数字：每 20 km/h 一格，每 40 标数字
  const ticks = svgEl('g', { class: 'g-ticks' });
  for (let i = 0; i <= 7; i++) {
    const v = i * 20;
    const deg = speedAngle(v);
    const major = i % 2 === 0;
    const [x1, y1] = polar(deg, G.r + 10);
    const [x2, y2] = polar(deg, G.r + (major ? 21 : 15));
    ticks.appendChild(svgEl('line', {
      x1: x1.toFixed(2), y1: y1.toFixed(2), x2: x2.toFixed(2), y2: y2.toFixed(2),
      'stroke-width': major ? 2.2 : 1.4, opacity: major ? 0.95 : 0.55
    }));
    if (major) {
      const [lx, ly] = polar(deg, G.r + 35);
      const t = svgEl('text', {
        x: lx.toFixed(1), y: (ly + 4).toFixed(1), class: 'g-label',
        'font-size': 12, 'text-anchor': 'middle'
      });
      t.textContent = String(v);
      svg.appendChild(t);
    }
  }
  svg.appendChild(ticks);

  // 激活弧（从左端 0 到当前车速）
  gaugeEls.arc = svgEl('path', { d: '', class: 'g-arc', opacity: 0 });
  svg.appendChild(gaugeEls.arc);

  // 弧上光标
  const [dx, dy] = polar(speedAngle(0), G.r);
  gaugeEls.ring = svgEl('circle', { cx: dx.toFixed(2), cy: dy.toFixed(2), r: 13, class: 'g-ring', opacity: 0 });
  gaugeEls.dot = svgEl('circle', { cx: dx.toFixed(2), cy: dy.toFixed(2), r: 6.5, class: 'g-dot', opacity: 0 });
  svg.appendChild(gaugeEls.ring);
  svg.appendChild(gaugeEls.dot);

  updateSpeedGauge(0, false);
}
function updateSpeedGauge(v, ok) {
  const g = gaugeEls;
  if (!g.arc) return;
  const show = ok && v > 0.5;
  const a = speedAngle(ok ? v : 0);
  g.arc.setAttribute('d', show ? arcPath(-G.span, a, G.r) : 'M 0 0');
  g.arc.setAttribute('opacity', show ? 1 : 0);
  const [dx, dy] = polar(a, G.r);
  g.dot.setAttribute('cx', dx.toFixed(2)); g.dot.setAttribute('cy', dy.toFixed(2));
  g.ring.setAttribute('cx', dx.toFixed(2)); g.ring.setAttribute('cy', dy.toFixed(2));
  g.dot.setAttribute('opacity', ok ? 1 : 0);
  g.ring.setAttribute('opacity', ok ? 1 : 0);
}

/* ---------- 遥测 → 仪表盘 DOM（只更新变化项） ---------- */
const tui = {
  spd: null, gear: null, odo: null, rpm: null, rpmPct: null, blink: null,
  cruise: null, cruiseOn: null, limit: null, limitWarn: null, over: null, fuel: null, range: null, fuelWarn: null,
  state: null, title: null, gaugeV: null, ratio: null,
};
function fmtInt(n) {
  const s = String(Math.round(Math.abs(+n || 0)));
  return s.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}
function renderTelemetry() {
  const ok = tele.state === 'ok';
  const paused = ok && tele.paused;
  // 车速
  const spd = ok ? Math.max(0, Math.round(+tele.speed || 0)) : 0;
  if (tui.spd !== spd || tui.gaugeOk !== ok) {
    tui.spd = spd; tui.gaugeOk = ok;
    const el = $('spdNum');
    if (el) el.textContent = ok ? String(spd) : '--';
    updateSpeedGauge(spd, ok);
  }
  // 可变转向比：仅在高速生效时显示当前比例
  const ratioTxt = cfg.varRatio && ok && steerRatio > 1.01 ? steerRatio.toFixed(2) + '×' : '';
  if (tui.ratio !== ratioTxt) {
    tui.ratio = ratioTxt;
    const el = $('ratioTag');
    if (el) { el.textContent = ratioTxt; el.classList.toggle('hidden', !ratioTxt); }
  }
  // 游戏挡位
  let gtxt = '--';
  if (ok) {
    const g = +tele.gear || 0;
    gtxt = g < 0 ? 'R' : g === 0 ? 'N' : String(g);
  }
  if (tui.gear !== gtxt) { tui.gear = gtxt; const el = $('dashGear'); if (el) el.textContent = gtxt; }
  // 里程
  const odo = ok ? fmtInt(tele.odo) + ' km' : '-- km';
  if (tui.odo !== odo) { tui.odo = odo; const el = $('dashOdo'); if (el) el.textContent = odo; }
  // 转向灯
  const bl = (ok && (tele.blinkL || tele.hazard)) ? 1 : 0;
  const br = (ok && (tele.blinkR || tele.hazard)) ? 1 : 0;
  const bkey = bl + '' + br;
  if (tui.blink !== bkey) {
    tui.blink = bkey;
    const l = $('blinkL'), r = $('blinkR');
    if (l) l.classList.toggle('on', !!bl);
    if (r) r.classList.toggle('on', !!br);
  }
  // 转速
  const rpm = ok ? Math.max(0, Math.round(+tele.rpm || 0)) : 0;
  const rpmMax = ok ? Math.max(500, +tele.rpmMax || 2500) : 2500;
  const rpmPct = ok ? Math.round(clamp(rpm / rpmMax, 0, 1) * 100) : 0;
  if (tui.rpm !== rpm || tui.rpmOk !== ok) {
    tui.rpm = rpm; tui.rpmOk = ok;
    const el = $('rpmNum'); if (el) el.textContent = ok ? String(rpm) : '--';
  }
  if (tui.rpmPct !== rpmPct) { tui.rpmPct = rpmPct; const el = $('rpmBar'); if (el) el.style.width = rpmPct + '%'; }
  // 定速巡航
  const cruiseOn = ok && !!tele.cruiseOn && (+tele.cruise || 0) > 0;
  const ctxt = cruiseOn ? String(Math.round(+tele.cruise || 0)) : (ok ? '关闭' : '--');
  const ckey = ctxt + '|' + cruiseOn;
  if (tui.cruise !== ckey) {
    tui.cruise = ckey;
    const v = $('cruiseVal'), u = $('cruiseUnit'), tile = $('tileCruise');
    if (v) v.textContent = ctxt;
    if (u) u.textContent = cruiseOn ? 'km/h' : '';
    if (tile) tile.classList.toggle('on', cruiseOn);
  }
  // 限速
  const limit = ok ? Math.round(+tele.limit || 0) : 0;
  const ltxt = limit > 0 ? String(limit) : '--';
  const lwarn = limit > 0 && spd > limit + 2;
  const lkey = ltxt + '|' + lwarn;
  if (tui.limit !== lkey) {
    tui.limit = lkey;
    const v = $('limitVal'), tile = $('tileLimit');
    if (v) v.textContent = ltxt;
    if (tile) { tile.classList.toggle('warn', lwarn); tile.classList.toggle('on', limit > 0 && !lwarn); }
  }
  if (tui.over !== lwarn) {
    tui.over = lwarn;
    const gw = $('gaugeWrap');
    if (gw) gw.classList.toggle('overspeed', lwarn);
  }
  // 油量 · 续航
  const fuel = ok ? Math.round(+tele.fuel || 0) : 0;
  const range = ok ? Math.round(+tele.range || 0) : 0;
  const ftxt = ok ? fuel + '%' : '--';
  const rtxt = ok && range > 0 ? '· ' + fmtInt(range) + ' km' : '';
  const fwarn = ok && !!tele.warnFuel;
  const fkey = ftxt + '|' + rtxt + '|' + fwarn;
  if (tui.fuel !== fkey) {
    tui.fuel = fkey;
    const v = $('fuelVal'), r = $('rangeVal'), tile = $('tileFuel');
    if (v) v.textContent = ftxt;
    if (r) r.textContent = rtxt;
    if (tile) tile.classList.toggle('warn', fwarn);
  }
  // 状态行
  let stxt, stitle = '';
  if (ok) {
    stxt = paused ? '仪表在线 · 游戏已暂停' : '仪表在线';
  } else if (tele.state === 'wait') {
    stxt = '仪表等待中 · 进入驾驶后显示';
  } else if (tele.state === 'badrev') {
    stxt = '遥测插件版本不匹配';
  } else {
    stxt = '仪表离线 · 打开欧卡2 并进入驾驶';
    stitle = tele.hint || '';
  }
  if (tui.state !== stxt) { tui.state = stxt; const el = $('teleState'); if (el) el.textContent = stxt; }
  if (tui.title !== stitle) { tui.title = stitle; const el = $('teleState'); if (el) el.title = stitle; }
}
/* ---------- 遥测 → 按键状态同步（开启即高亮，大灯/雨刷多档位各自区分） ---------- */
const HEAD_STAGE_LABELS = ['', '示宽', '近光', '远光'];
const WIPER_STAGE_LABELS = ['', '间歇', '慢', '中', '快'];
const SYNC_STATE_IDS = new Set(['lb', 'rb', 'hazard', 'wipers', 'parking', 'headlight', 'beacon', 'acc']);
let syncNodes = null;
let syncSig = '';
function invalidateSyncNodes() { syncNodes = null; syncSig = ''; }
function getSyncNodes() {
  if (syncNodes) return syncNodes;
  const app = $('app');
  const list = [];
  if (app) {
    app.querySelectorAll('[data-key],[data-btn]').forEach((el) => {
      const id = el.dataset.btn !== undefined ? el.dataset.btn : el.dataset.key;
      if (!SYNC_STATE_IDS.has(id)) return;
      list.push({
        id, el, sig: '',
        badge: (id === 'headlight' || id === 'wipers') ? el.querySelector('.act-stage') : null
      });
    });
  }
  syncNodes = list;
  return list;
}
function syncActionStates(force) {
  const ok = tele.state === 'ok';
  const hl = ok ? clamp(Math.round(+tele.headStage || 0), 0, 3) : 0;
  const wp = ok ? clamp(Math.round(+tele.wiperStage || 0), 0, 4) : 0;
  const bl = ok && (!!tele.blinkL || !!tele.hazard);
  const br = ok && (!!tele.blinkR || !!tele.hazard);
  const haz = ok && !!tele.hazard;
  const park = ok && !!tele.park;
  const beacon = ok && !!tele.beacon;
  const acc = ok && !!tele.cruiseOn;
  const aux = hl === 0 && ok && (!!tele.auxFront || !!tele.auxRoof);
  // 遥测 10Hz 推送，绝大多数帧状态不变；先比对签名，无变化直接返回，避免手机端频繁重排重绘
  const sig = [ok ? 1 : 0, hl, wp, bl ? 1 : 0, br ? 1 : 0, haz ? 1 : 0, park ? 1 : 0, beacon ? 1 : 0, acc ? 1 : 0, aux ? 1 : 0].join('|');
  if (!force && sig === syncSig) return;
  syncSig = sig;
  // 数值代表多阶段档位，布尔代表开/关；喇叭/视角/闪远光/车道保持/定速加减/换挡
  // 在欧卡2 SCS 遥测里不提供状态，保持「按住时 .down 点亮」
  const states = {
    lb: bl ? 1 : 0, rb: br ? 1 : 0,
    hazard: haz ? 1 : 0,
    wipers: wp,
    parking: park ? 1 : 0,
    headlight: hl,
    beacon: beacon ? 1 : 0,
    acc: acc ? 1 : 0,
  };
  for (const n of getSyncNodes()) {
    const v = states[n.id];
    const isStage = n.id === 'headlight' || n.id === 'wipers';
    const on = isStage ? v > 0 : !!v;
    const auxOn = n.id === 'headlight' && aux;
    const label = isStage ? (auxOn ? '辅灯' : (n.id === 'headlight' ? HEAD_STAGE_LABELS[v] : WIPER_STAGE_LABELS[v])) : '';
    const ns = v + '|' + (on || auxOn ? 1 : 0) + '|' + (label || '');
    if (ns === n.sig) continue;
    n.sig = ns;
    n.el.classList.toggle('on', on || auxOn);
    if (isStage) {
      if (n.el.dataset.stage !== String(v)) n.el.dataset.stage = String(v);
      for (let i = 1; i <= 4; i++) n.el.classList.remove('stage-' + i);
      if (on) n.el.classList.add('stage-' + v);
      if (n.badge) {
        if (n.badge.textContent !== (label || '')) n.badge.textContent = label || '';
        n.badge.classList.toggle('show', !!label);
      }
    }
  }
  const cc = $('cruiseCtl');
  if (cc) cc.classList.toggle('on', !!states.acc);
}
function applyTelemetry(t) {
  if (!t || typeof t !== 'object') return;
  tele = t;
  renderTelemetry();
  syncActionStates();
  syncGearFromTelemetry();
}

/* ================= 线性踏板（多点触控） ================= */
function setupPedal(el, setter) {
  let pid = null;
  const valueOf = (e) => {
    const r = el.getBoundingClientRect();
    return clamp(1 - (e.clientY - r.top) / r.height, 0, 1);
  };
  // 踏板变化立即推送，不等下一帧 rAF（降低油门/刹车延迟）
  const push = (v) => {
    setter(v);
    refreshPedals();
    send(true);
  };
  el.addEventListener('pointerdown', (e) => {
    if (pedalEdit || pid !== null) return;   // 位置调整模式下踏板不响应上下踩踏
    e.preventDefault();
    pid = e.pointerId;
    try { el.setPointerCapture(pid); } catch (_) {}
    el.classList.add('active');
    push(valueOf(e));
  });
  el.addEventListener('pointermove', (e) => {
    if (e.pointerId !== pid) return;
    e.preventDefault();
    push(valueOf(e));
  });
  const end = (e) => {
    if (e.pointerId !== pid) return;
    pid = null;
    el.classList.remove('active');
    push(0);
  };
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', end);
  el.addEventListener('lostpointercapture', end);
}

/* ================= 换挡磁吸滑块（D 前进 / N 空挡 / R 倒挡） ================= */
function syncGearUI(animate) {
  const el = $('gear'), track = $('gearTrack');
  if (!el || !track) return;
  const opts = track.querySelectorAll('.gear-opt');
  const i = Math.max(0, GEAR_ORDER.indexOf(gear));
  if (!animate) el.classList.add('dragging');              // 无过渡直接到位
  el.style.setProperty('--gpos', String(i));
  if (!animate) { void el.offsetWidth; el.classList.remove('dragging'); }
  opts.forEach((o) => o.classList.toggle('on', o.dataset.g === gear));
}
// 游戏内实际挡位 → 手机换挡滑块（D/N/R）：仅在非手动换挡保护期同步，避免打断逐级升降档
function syncGearFromTelemetry() {
  if (tele.state !== 'ok') return;
  const g = +tele.gear;
  if (!Number.isFinite(g) || !Number.isInteger(g)) return;
  const mode = g < 0 ? 'R' : (g === 0 ? 'N' : 'D');
  if (mode === gear) { gearManualUntil = 0; return; }
  if (gearDragging || performance.now() < gearManualUntil) return;
  gear = mode;
  if (cfg.gear !== mode) { cfg.gear = mode; saveCfg(); }
  syncGearUI(false);
  send(true);                     // 同步目标挡位，防止服务端 gear_loop 把游戏又拨回旧目标
}
function setupGear() {
  const el = $('gear'), track = $('gearTrack');
  if (!el || !track) return;
  let pid = null, dragPos = Math.max(0, GEAR_ORDER.indexOf(gear));
  // 指针 y → 0..2 连续位置（D=0 顶部，N=1 中间，R=2 底部）
  const posFromY = (y) => {
    const r = track.getBoundingClientRect();
    return clamp(((y - r.top) / (r.height || 1)) * 3 - 0.5, 0, 2);
  };
  const commit = () => {
    gearDragging = false;
    const g = GEAR_ORDER[clamp(Math.round(dragPos), 0, 2)];
    const changed = g !== gear;
    gear = g;
    gearManualUntil = performance.now() + 6000;            // 等游戏逐级换到目标挡位
    if (cfg.gear !== g) { cfg.gear = g; saveCfg(); }
    syncGearUI(true);                                      // 松手磁吸到最近挡位
    if (changed) {
      send(true);
      toast('换挡：' + g + (g === 'D' ? ' 前进挡' : g === 'N' ? ' 空挡' : ' 倒挡'));
    }
  };
  el.addEventListener('pointerdown', (e) => {
    if (pid !== null) return;
    e.preventDefault();
    pid = e.pointerId;
    try { el.setPointerCapture(pid); } catch (_) {}
    gearDragging = true;
    el.classList.add('active', 'dragging');
    dragPos = posFromY(e.clientY);
    el.style.setProperty('--gpos', dragPos.toFixed(3));
  });
  el.addEventListener('pointermove', (e) => {
    if (e.pointerId !== pid) return;
    e.preventDefault();
    dragPos = posFromY(e.clientY);
    el.style.setProperty('--gpos', dragPos.toFixed(3));
  });
  const end = (e) => {
    if (e.pointerId !== pid) return;
    pid = null;
    el.classList.remove('active', 'dragging');
    commit();
  };
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', end);
  el.addEventListener('lostpointercapture', end);
  syncGearUI(false);
}

/* ================= 欧卡面板按钮（内置功能键 + 定速巡航 + 自定义按键） ================= */
function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}
function actionKeyId(a) {
  const cand = candidateById(a);
  if (cand) return cand.key;
  return cfg.keymap[a] || DEFAULT_KEYMAP[a] || '';
}
function actionKeyLabel(a) { return keyShort(actionKeyId(a)); }
function customById(id) { return cfg.custom.find((c) => c.id === id); }
function nextCustomId() {
  for (let i = 1; i < 100; i++) { const id = 'c' + i; if (!cfg.custom.some((c) => c.id === id)) return id; }
  return 'c99';
}
function actionName(id) {
  const si = SLOT_IDS.indexOf(id);
  if (si >= 0) { const lab = cfg.slotLabels[si]; return '空位 ' + (si + 1) + (lab ? ' · ' + lab : ''); }
  const c = customById(id);
  if (c) return '自定义：' + c.label;
  const b = candidateById(id);
  if (b) return b.label;
  const row = KEYMAP_ROWS.find((r) => r.id === id);
  if (row) return row.name.replace(/（.*?）/g, '');
  const a = BUILTIN_ACTIONS.find((x) => x.id === id);
  return a ? a.label : id;
}
const pulseTimers = new Map();   // 按动作去重：按钮重渲染后旧定时器不会提前松开新按下状态
function bindActionBtn(btn) {
  const isKey = btn.dataset.key !== undefined;
  const name = isKey ? btn.dataset.key : btn.dataset.btn;
  if (!name) return;
  const mode = btn.dataset.mode;
  // 左右转向灯按当前映射动态分流：手柄 LB/RB 走 activeBtns，改成键盘键后走 activeKeys
  const poolFor = () => ((isKey || ((name === 'lb' || name === 'rb') && padActionUsesKeyboard(name)))
    ? activeKeys : activeBtns);
  const timerKey = () => (poolFor() === activeKeys ? 'k:' : 'b:') + name;
  btn.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    try { btn.setPointerCapture(e.pointerId); } catch (_) {}
    btn.classList.add('down');
    const pool = poolFor();
    const tkey = timerKey();
    clearTimeout(pulseTimers.get(tkey));
    pulseTimers.delete(tkey);
    // 连点同一个脉冲键时先松一次，保证服务端能识别为两次独立按键
    if (mode === 'pulse' && pool.has(name)) {
      pool.delete(name);
      send(true);
    }
    pool.add(name);
    send(true);
    if (mode === 'pulse') {
      pulseTimers.set(tkey, setTimeout(() => {
        pulseTimers.delete(tkey);
        pool.delete(name);
        btn.classList.remove('down');
        send(true);
      }, 150));
    }
  });
  const release = () => {
    if (mode === 'hold') {
      const pool = poolFor();
      clearTimeout(pulseTimers.get(timerKey()));
      pulseTimers.delete(timerKey());
      pool.delete(name);
      btn.classList.remove('down');
      send(true);
    }
  };
  btn.addEventListener('pointerup', release);
  btn.addEventListener('pointercancel', release);
  btn.addEventListener('lostpointercapture', release);
}
function openSlotConfig() {
  renderKeymapSheet();
  openSheet($('keysSheet'));
}
// 统一创建「方向盘上方」与「中央网格」共用按键元素（支持内置 / 备选 / 自定义 / 空位）
function createActionButton(id, zone, idx) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'act';
  b.dataset.oid = id;
  b.dataset.zone = zone;
  b.dataset.pos = String(idx);
  const si = SLOT_IDS.indexOf(id);
  if (si >= 0) {
    const keyId = cfg.keymap[id];
    const configured = validKeyId(keyId);
    b.classList.add('slot', configured ? 'ready' : 'empty');
    b.dataset.slot = id;
    if (configured) {
      b.dataset.keep = '1';
      b.dataset.key = id;
      b.dataset.mode = 'pulse';
      const lab = cfg.slotLabels[si] || ('自定义' + (si + 1));
      b.innerHTML = '<span class="act-ico">✦</span><span class="act-txt">' + escapeHtml(lab) +
        '</span><span class="act-key">' + escapeHtml(keyShort(keyId)) + '</span>';
      b.title = lab + ' · 当前按键：' + keyLong(keyId) + '（可在设置 → 功能按键里改名字 / 按键）';
    } else {
      b.innerHTML = '<span class="act-ico">＋</span><span class="act-txt">空位 ' + (si + 1) + '</span><span class="act-key">设置</span>';
      b.title = '自定义空位：点一下到设置里设置名字和键盘按键';
      b.addEventListener('click', openSlotConfig);
    }
    return b;
  }
  const c = customById(id);
  if (c) {
    b.classList.add('custom');
    b.dataset.keep = '1';
    b.dataset.key = c.id;
    b.dataset.mode = c.mode;
    b.innerHTML = '<span class="act-ico">✦</span><span class="act-txt">' + escapeHtml(c.label) +
      '</span><span class="act-key">' + escapeHtml(actionKeyLabel(c.id)) + '</span>';
    b.title = c.label + ' · 当前按键：' + keyLong(actionKeyId(c.id)) + ' · ' + (c.mode === 'hold' ? '按住触发' : '点按触发');
    return b;
  }
  const cb = candidateById(id);
  if (cb) {
    b.classList.add('custom');
    b.dataset.keep = '1';
    b.dataset.key = cb.id;
    b.dataset.mode = cb.mode;
    b.innerHTML = '<span class="act-ico">✦</span><span class="act-txt">' + escapeHtml(cb.label) +
      '</span><span class="act-key">' + escapeHtml(keyShort(cb.key)) + '</span>';
    b.title = cb.label + ' · 当前按键：' + keyLong(cb.key) + ' · ' + (cb.mode === 'hold' ? '按住触发' : '点按触发');
    return b;
  }
  const a = BUILTIN_ACTIONS.find((x) => x.id === id && !x.btn);
  if (!a) return null;
  b.dataset.key = a.id;
  b.dataset.mode = a.mode;
  const stageBadge = (a.id === 'headlight' || a.id === 'wipers') ? '<span class="act-stage"></span>' : '';
  b.innerHTML = '<span class="act-ico">' + a.ico + '</span><span class="act-txt">' + a.label +
    '</span>' + stageBadge + '<span class="act-key">' + escapeHtml(actionKeyLabel(a.id)) + '</span>';
  b.title = a.label + ' · 当前按键：' + keyLong(actionKeyId(a.id)) + '（可在设置 → 功能按键里改）';
  return b;
}
function renderWheelKeys() {
  const wrap = $('wheelKeys');
  if (!wrap) return;
  wrap.innerHTML = '';
  cfg.wheelKeys.forEach((id, idx) => {
    const b = createActionButton(id, 'wheel', idx);
    if (b) wrap.appendChild(b);
  });
  wrap.querySelectorAll('.act').forEach(bindActionBtn);
}
function renderActions() {
  const wrap = $('actions');
  if (!wrap) return;
  wrap.innerHTML = '';
  cfg.actionOrder.forEach((id, idx) => {
    const b = createActionButton(id, 'actions', idx);
    if (b) wrap.appendChild(b);
  });
  wrap.querySelectorAll('.act').forEach(bindActionBtn);
  const dashEl = $('dash');
  if (dashEl) dashEl.classList.toggle('many', cfg.actionOrder.length > 8);
  applyResponsiveActions();
  invalidateSyncNodes();
  syncActionStates(true);
  // 按键 DOM 是重建的，内联位移/缩放会丢；这里统一按已保存布局重新应用，避免新增/删改按键后看起来“布局被重置”
  try { applyUiLayout(); } catch (_) {}
}
function renderLayout() {
  renderWheelKeys();
  renderActions();
  updateKeyLabelsOnStatic();
  renderOptionalTray();
  try { applyUiLayout(); } catch (_) {}
}
/* ---------- 屏幕尺寸自适应：小屏自动收起一行（或两行）次要按键，不丢配置 ---------- */
function screenTier() {
  // 刘海屏 / 挖孔屏 + viewport-fit=cover 下 innerWidth 会把 cutout 算进去，
  // 用 visualViewport（若可用）取实际可视尺寸，避免小屏机型被误判为 full 而挤爆按钮
  const vv = window.visualViewport;
  const w = Math.min(window.innerWidth, vv && vv.width ? vv.width : window.innerWidth);
  const h = Math.min(window.innerHeight, vv && vv.height ? vv.height : window.innerHeight);
  if (w <= 540 || h <= 310) return 'tiny';   // 2 列 × 2 行 = 4 个核心按键
  if (w <= 780 || h <= 380) return 'slim';   // 4 列 × 1 行 = 4 个按键（收起次要按键）
  return 'full';                             // 4 列 × 2 行 = 8 个按键
}
function applyResponsiveActions() {
  const wrap = $('actions');
  if (!wrap) return;
  const tier = screenTier();
  wrap.classList.toggle('slim', tier === 'slim');
  wrap.classList.toggle('tiny', tier === 'tiny');
  const cap = tier === 'tiny' ? 4 : tier === 'slim' ? 4 : 8;
  const items = Array.from(wrap.querySelectorAll('.act'));
  let shown = items.length;
  for (const b of items) b.classList.remove('slim-hide');
  if (layoutEdit || shown <= cap) return;   // 换位模式展示全部按键，避免小屏隐藏导致无法拖放
  // 隐藏候选：未配置的空位 + 低优先级内置键（按 SLIM_HIDE_ORDER 从最不重要开始）；已配置空位和自定义键保留
  const cands = [];
  for (const b of items) {
    const id = b.dataset.oid;
    if (b.dataset.keep === '1') continue;
    if (SLOT_IDS.indexOf(id) >= 0) cands.push({ b, rank: -1 });
    else {
      const rank = SLIM_HIDE_ORDER.indexOf(id);
      if (rank >= 0) cands.push({ b, rank });
    }
  }
  cands.sort((x, y) => x.rank - y.rank);
  for (const c of cands) {
    if (shown <= cap) break;
    c.b.classList.add('slim-hide');
    shown--;
  }
}
/* ---------- 主界面按键拖放换位（方向盘上方 + 中央网格 + 右上角备选按键池） ---------- */
let layoutEdit = false;
let pedalEdit = false;          // 仅从设置进入的踏板水平位置调整模式
let armedCandidate = null;      // 点选备选按键后待放入的 id
let pendingCandKey = null;      // 新增备选按键时选中的键盘键
let drag = null;                // { src, candId, srcEl, ghost, target, startX, startY, moved, pid }
function placedIds() { return cfg.wheelKeys.concat(cfg.actionOrder); }
function arrFor(zone) { return zone === 'wheel' ? cfg.wheelKeys : cfg.actionOrder; }
function candidateById(id) { return (cfg.candidates || []).find((c) => c.id === id); }
function candMeta(id) {
  const si = SLOT_IDS.indexOf(id);
  if (si >= 0) {
    const kid = cfg.keymap[id];
    return { id, ico: '✦', label: actionName(id), keyTxt: validKeyId(kid) ? keyShort(kid) : '未设置' };
  }
  const c = customById(id);
  if (c) return { id, ico: '✦', label: c.label, keyTxt: actionKeyLabel(id) };
  const b = candidateById(id);
  if (b) return { id, ico: '✦', label: b.label, keyTxt: keyShort(b.key) };
  const a = BUILTIN_ACTIONS.find((x) => x.id === id && !x.btn);
  return a ? { id, ico: a.ico, label: a.label, keyTxt: actionKeyLabel(id) } : null;
}
function renderOptionalTray() {
  const list = $('optTrayList');
  if (!list) return;
  list.innerHTML = '';
  const placed = new Set(placedIds());
  const pool = placeableIdSet(cfg.custom, cfg.candidates);
  const ids = Array.from(pool).filter((id) => !placed.has(id));
  if (!ids.length) {
    const empty = document.createElement('div');
    empty.className = 'opt-empty';
    empty.textContent = '备选按键已全部放入界面，点右上角「＋ 新增」可创建更多';
    list.appendChild(empty);
    return;
  }
  ids.forEach((id) => {
    const m = candMeta(id);
    if (!m) return;
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'opt-chip' + (armedCandidate === id ? ' armed' : '') + (candidateById(id) ? ' user' : '');
    chip.dataset.cand = id;
    chip.innerHTML = '<span class="opt-ico">' + m.ico + '</span><span class="opt-name">' + escapeHtml(m.label) +
      '</span><span class="opt-key">' + escapeHtml(m.keyTxt) + '</span>' +
      (candidateById(id) ? '<span class="opt-del" title="删除这个备选按键">×</span>' : '');
    chip.title = m.label + ' · 拖到界面按键上替换，或先点选再点目标按键';
    list.appendChild(chip);
  });
}
function swapPlaced(a, b) {
  if (!a || !b || (a.zone === b.zone && a.idx === b.idx)) return;
  const A = arrFor(a.zone), B = arrFor(b.zone);
  if (!A || !B || a.idx < 0 || a.idx >= A.length || b.idx < 0 || b.idx >= B.length) return;
  const t = A[a.idx]; A[a.idx] = B[b.idx]; B[b.idx] = t;
  saveCfg(); renderLayout(); updateKeySummary();
  toast('已交换「' + actionName(A[a.idx]) + '」与「' + actionName(B[b.idx]) + '」');
}
function placeCandidate(id, dst) {
  if (!id || !dst) return;
  const arr = arrFor(dst.zone);
  if (!arr || dst.idx < 0 || dst.idx >= arr.length) return;
  const replaced = arr[dst.idx];
  arr[dst.idx] = id;
  armedCandidate = null;
  saveCfg(); renderLayout(); updateKeySummary();
  toast('已放入「' + actionName(id) + '」' + (replaced ? '，替换「' + actionName(replaced) + '」' : ''));
}
function cancelDrag() {
  if (!drag) return;
  if (drag.ghost) drag.ghost.remove();
  if (drag.target) drag.target.classList.remove('drop-target');
  if (drag.srcEl) drag.srcEl.classList.remove('dragging-src');
  drag = null;
}
function makeGhost(sourceEl, x, y) {
  const g = sourceEl.cloneNode(true);
  g.classList.add('drag-ghost');
  g.classList.remove('drop-target', 'armed');
  const r = sourceEl.getBoundingClientRect();
  g.style.width = Math.max(56, r.width) + 'px';
  g.style.height = Math.max(28, r.height) + 'px';
  g.style.left = x + 'px';
  g.style.top = y + 'px';
  document.body.appendChild(g);
  return g;
}
function targetFromPoint(x, y) {
  const el = document.elementFromPoint(x, y);
  const btn = el && el.closest ? el.closest('#app .act') : null;
  return btn && btn.dataset.zone ? btn : null;
}
function setDropTarget(el) {
  if (drag.target === el) return;
  if (drag.target) drag.target.classList.remove('drop-target');
  drag.target = el;
  if (el) el.classList.add('drop-target');
}
function onLayoutPointerDown(e) {
  if (!layoutEdit || !e.target || !e.target.closest) return;
  const chip = e.target.closest('.opt-chip');
  if (chip && chip.dataset.cand) {
    if (e.target.classList.contains('opt-del')) return;   // 删除按钮单独处理
    e.preventDefault();
    drag = { candId: chip.dataset.cand, srcEl: chip, startX: e.clientX, startY: e.clientY, moved: false, pid: e.pointerId };
    return;
  }
  const btn = e.target.closest('#app .act');
  if (btn && btn.dataset.zone) {
    e.preventDefault(); e.stopPropagation();   // 编辑模式屏蔽正常按键触发
    drag = {
      src: { zone: btn.dataset.zone, idx: +btn.dataset.pos, id: btn.dataset.oid },
      srcEl: btn, startX: e.clientX, startY: e.clientY, moved: false, pid: e.pointerId
    };
  }
}
function onLayoutPointerMove(e) {
  if (!drag || drag.pid !== e.pointerId) return;
  if (!drag.moved && Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) < 6) return;
  if (!drag.moved) {
    drag.moved = true;
    drag.ghost = makeGhost(drag.srcEl, drag.startX, drag.startY);
    if (drag.src) drag.srcEl.classList.add('dragging-src');
  }
  e.preventDefault();
  drag.ghost.style.left = (e.clientX - 28) + 'px';
  drag.ghost.style.top = (e.clientY - 17) + 'px';
  setDropTarget(targetFromPoint(e.clientX, e.clientY));
}
function onLayoutPointerUp(e) {
  if (!drag || drag.pid !== e.pointerId) return;
  const d = drag;
  const dst = targetFromPoint(e.clientX, e.clientY);
  const dstPos = dst ? { zone: dst.dataset.zone, idx: +dst.dataset.pos } : null;
  cancelDrag();
  if (d.moved) {
    if (d.candId && dstPos) placeCandidate(d.candId, dstPos);
    else if (d.src && dstPos) swapPlaced(d.src, dstPos);
  } else if (d.candId) {
    armedCandidate = armedCandidate === d.candId ? null : d.candId;
    renderOptionalTray();
    if (armedCandidate) toast('已选中「' + actionName(armedCandidate) + '」，点界面上要替换的按键');
  } else if (d.src && armedCandidate) {
    placeCandidate(armedCandidate, { zone: d.src.zone, idx: d.src.idx });
  }
}
function onLayoutClick(e) {
  if (!layoutEdit || !e.target || !e.target.closest) return;
  if (e.target.closest('.opt-del')) {
    e.preventDefault();
    const chip = e.target.closest('.opt-chip');
    if (chip && chip.dataset.cand) removeCandidate(chip.dataset.cand);
    return;
  }
  if (e.target.closest('#app .act')) { e.preventDefault(); e.stopPropagation(); }
}
function enterLayoutEdit() {
  closeSheets();
  layoutEdit = true;
  armedCandidate = null;
  document.body.classList.add('layout-edit');
  $('editBar').classList.remove('hidden');
  $('optionalTray').classList.remove('hidden');
  renderLayout();
  toast('拖动按键交换位置，右上角备选按键可拖入');
}
function exitLayoutEdit() {
  layoutEdit = false;
  armedCandidate = null;
  document.body.classList.remove('layout-edit');
  $('editBar').classList.add('hidden');
  $('optionalTray').classList.add('hidden');
  const form = $('candForm');
  if (form) form.classList.add('hidden');
  cancelDrag();
  renderLayout();
  updateKeySummary();
  toast('按键布局已保存');
}
function resetLayout() {
  cfg.wheelKeys = WHEEL_KEYS.slice();
  cfg.actionOrder = defaultActionOrder(cfg.custom);
  armedCandidate = null;
  saveCfg(); renderLayout(); updateKeySummary();
  toast('已恢复默认按键布局');
}
function nextCandidateId() {
  for (let i = 1; i < 99; i++) { const id = 'b' + i; if (!candidateById(id)) return id; }
  return 'b99';
}
function addCandidate() {
  const nameEl = $('candName');
  const label = (nameEl.value || '').trim().slice(0, 8);
  if (!label) { toast('请填写备选按键名字'); nameEl.focus(); return; }
  const key = validKeyId(pendingCandKey) ? pendingCandKey : 'KeyQ';
  cfg.candidates.push({ id: nextCandidateId(), label, key, mode: $('candHold').checked ? 'hold' : 'pulse' });
  pendingCandKey = null;
  nameEl.value = '';
  $('candForm').classList.add('hidden');
  saveCfg(); syncKeymap(); renderLayout(); updateKeySummary();
  const chip = document.querySelector('.opt-chip[data-cand="' + cfg.candidates[cfg.candidates.length - 1].id + '"]');
  if (chip && chip.scrollIntoView) chip.scrollIntoView({ block: 'nearest' });
  toast('已新增备选按键「' + label + '」，可拖入界面');
}
function removeCandidate(id) {
  cfg.candidates = cfg.candidates.filter((c) => c.id !== id);
  armedCandidate = null;
  saveCfg(); syncKeymap(); renderLayout(); updateKeySummary();
  toast('已删除备选按键');
}
function setupLayoutEdit() {
  document.addEventListener('pointerdown', onLayoutPointerDown, true);
  document.addEventListener('pointermove', onLayoutPointerMove, true);
  document.addEventListener('pointerup', onLayoutPointerUp, true);
  document.addEventListener('pointercancel', cancelDrag, true);
  document.addEventListener('click', onLayoutClick, true);
  const bar = $('editBar');
  if (bar) {
    $('editDoneBtn').addEventListener('click', exitLayoutEdit);
    $('editResetBtn').addEventListener('click', () => {
      askConfirm('恢复默认按键布局？',
        '按键顺序与空位设置会恢复默认，你拖放好的按键布局将丢失（键位映射与自定义按键保留）。',
        '确认重置', resetLayout);
    });
    $('editTrayBtn').addEventListener('click', () => {
      $('optionalTray').classList.toggle('hidden');
      renderOptionalTray();
    });
  }
  const tray = $('optionalTray');
  if (tray) {
    const addBtn = $('addCandBtn');
    if (addBtn) addBtn.addEventListener('click', () => {
      $('candForm').classList.toggle('hidden');
      if (!$('candForm').classList.contains('hidden')) $('candName').focus();
    });
    const keyBtn = $('candKeyBtn');
    if (keyBtn) keyBtn.addEventListener('click', () => openKeyPicker('__candidate__'));
    const saveBtn = $('candSaveBtn');
    if (saveBtn) saveBtn.addEventListener('click', addCandidate);
    const cancelBtn = $('candCancelBtn');
    if (cancelBtn) cancelBtn.addEventListener('click', () => {
      pendingCandKey = null;
      $('candForm').classList.add('hidden');
    });
  }
}

function updateKeyLabelsOnStatic() {
  document.querySelectorAll('.turn-btn[data-btn]').forEach((el) => {
    const a = el.dataset.btn;
    if (a !== 'lb' && a !== 'rb') return;
    el.title = (a === 'lb' ? '左转灯' : '右转灯') + ' · 当前按键：' + keyLong(actionKeyId(a)) +
      '（可在设置 → 功能按键里改键）';
  });
  document.querySelectorAll('.cc-k[data-k]').forEach((el) => {
    const a = el.dataset.k;
    el.textContent = keyShort(actionKeyId(a));
    const btn = el.closest('.cc-btn');
    if (btn) btn.title = '定速巡航 ' + (a === 'cruiseup' ? '加速' : '减速') + ' · 当前按键：' + keyLong(actionKeyId(a));
  });
  document.querySelectorAll('.wheel-keys .act-key[data-k]').forEach((el) => {
    const a = el.dataset.k;
    el.textContent = keyShort(actionKeyId(a));
    const btn = el.closest('.act');
    if (btn) btn.title = actionName(a) + ' · 当前按键：' + keyLong(actionKeyId(a)) + '（可在设置 → 功能按键里改）';
  });
}
function setupActions() {
  renderLayout();
  setupLayoutEdit();
  setupUiLayoutEdit();
  applyUiLayout();
  document.querySelectorAll('.cc-btn, .turn-btn').forEach(bindActionBtn);
}

/* ================= 按键映射 / 自定义按键（设置面板） ================= */
let kpAction = null, kpGroup = 'common';
function syncGearKeyBtns() {
  const up = $('gearUpKeyBtn'), dn = $('gearDownKeyBtn');
  if (!up && !dn) return;
  [['gearup', up, '升档'], ['geardown', dn, '降档']].forEach(([a, btn, label]) => {
    if (!btn) return;
    const kid = cfg.keymap[a] || DEFAULT_KEYMAP[a];
    btn.textContent = keyShort(kid);
    btn.title = '当前：' + keyLong(kid) + '（点一下改成欧卡2里实际的' + label + '键）';
    btn.classList.toggle('mod', kid !== DEFAULT_KEYMAP[a]);
  });
}
function updateKeySummary() {
  const el = $('keysSummary');
  if (!el) return;
  let mod = 0;
  for (const a in DEFAULT_KEYMAP) if (cfg.keymap[a] !== DEFAULT_KEYMAP[a]) mod++;
  const slotsOn = SLOT_IDS.filter((sid) => validKeyId(cfg.keymap[sid])).length;
  const defOrd = defaultActionOrder(cfg.custom);
  const ordMod = cfg.actionOrder.length !== defOrd.length || cfg.actionOrder.some((id, i) => id !== defOrd[i])
    || cfg.wheelKeys.some((id, i) => id !== WHEEL_KEYS[i]);
  el.textContent = (mod ? mod + ' 项已改' : '全部默认') + ' · 空位 ' + slotsOn + '/2 · 自定义 ' + cfg.custom.length +
    (cfg.candidates.length ? ' · 备选 ' + cfg.candidates.length + ' 个' : '') + (ordMod ? ' · 布局已调' : '');
}
function renderKeymapSheet() {
  const grid = $('kmGrid');
  if (!grid) return;
  grid.innerHTML = '';
  renderSlotConfig();
  KEYMAP_ROWS.forEach((r) => {
    const row = document.createElement('div');
    row.className = 'km-row';
    const nm = document.createElement('span');
    nm.className = 'km-name';
    nm.textContent = r.name;
    const kid = actionKeyId(r.id);
    const pill = document.createElement('button');
    pill.type = 'button';
    pill.className = 'key-pill' + (kid !== DEFAULT_KEYMAP[r.id] ? ' mod' : '');
    pill.dataset.action = r.id;
    pill.textContent = keyShort(kid);
    pill.title = '当前：' + keyLong(kid) + '（点一下修改）';
    pill.addEventListener('click', () => openKeyPicker(r.id));
    row.append(nm, pill);
    grid.appendChild(row);
  });
  renderCustomList();
  updateKeySummary();
  syncGearKeyBtns();
}
function renderSlotConfig() {
  const grid = $('slotGrid');
  if (!grid) return;
  grid.innerHTML = '';
  SLOT_IDS.forEach((sid, i) => {
    const row = document.createElement('div');
    row.className = 'km-row slot-row';
    const inp = document.createElement('input');
    inp.type = 'text';
    inp.className = 'custom-label slot-label';
    inp.maxLength = 8;
    inp.placeholder = '空位 ' + (i + 1) + ' 名字';
    inp.value = cfg.slotLabels[i] || '';
    inp.setAttribute('aria-label', '主界面空位 ' + (i + 1) + ' 名字');
    inp.addEventListener('input', () => {
      cfg.slotLabels[i] = inp.value.slice(0, 8);
      saveCfg();
      renderActions();
    });
    inp.addEventListener('blur', () => {
      cfg.slotLabels[i] = (inp.value || '').trim().slice(0, 8);
      inp.value = cfg.slotLabels[i];
      saveCfg();
      renderActions();
    });
    const kid = cfg.keymap[sid];
    const configured = validKeyId(kid);
    const pill = document.createElement('button');
    pill.type = 'button';
    pill.className = 'key-pill slot-pill' + (configured ? ' mod' : '');
    pill.dataset.action = sid;
    pill.textContent = configured ? keyShort(kid) : '设置';
    pill.title = configured ? '当前：' + keyLong(kid) + '（点一下修改）' : '点一下为这个空位设置键盘按键';
    pill.addEventListener('click', () => openKeyPicker(sid));
    const clr = document.createElement('button');
    clr.type = 'button';
    clr.className = 'slot-clear';
    clr.textContent = '×';
    clr.title = '清空这个空位（名字与按键）';
    clr.addEventListener('click', () => clearSlot(i));
    row.append(inp, pill, clr);
    grid.appendChild(row);
  });
}
function clearSlot(i) {
  const sid = SLOT_IDS[i];
  delete cfg.keymap[sid];
  cfg.slotLabels[i] = '';
  activeKeys.delete(sid);
  saveCfg();
  syncKeymap();
  renderKeymapSheet();
  send(true);
  toast('已清空空位 ' + (i + 1));
}
function renderCustomList() {
  const list = $('customList');
  if (!list) return;
  list.innerHTML = '';
  if (!cfg.custom.length) {
    const empty = document.createElement('div');
    empty.className = 'custom-empty';
    empty.textContent = '还没有自定义按键，可添加常用功能键（如挂车连接、车内灯、MOD 功能等），会显示在主界面按键网格里。';
    list.appendChild(empty);
  }
  cfg.custom.forEach((c) => {
    const row = document.createElement('div');
    row.className = 'custom-row';
    const inp = document.createElement('input');
    inp.type = 'text';
    inp.className = 'custom-label';
    inp.maxLength = 8;
    inp.value = c.label;
    inp.placeholder = '按钮文字（最多 8 字）';
    inp.setAttribute('aria-label', '自定义按键文字');
    inp.addEventListener('input', () => {
      c.label = inp.value.slice(0, 8);
      saveCfg();
      renderActions();
    });
    inp.addEventListener('blur', () => {
      if (!c.label.trim()) { c.label = '自定义'; inp.value = c.label; }
      c.label = c.label.trim().slice(0, 8) || '自定义';
      inp.value = c.label;
      saveCfg();
      renderActions();
    });
    const pill = document.createElement('button');
    pill.type = 'button';
    pill.className = 'key-pill' + (cfg.keymap[c.id] !== DEFAULT_KEYMAP[c.id] ? ' mod' : '');
    pill.textContent = keyShort(cfg.keymap[c.id]);
    pill.title = '当前：' + keyLong(cfg.keymap[c.id]) + '（点一下修改）';
    pill.addEventListener('click', () => openKeyPicker(c.id));
    const mode = document.createElement('button');
    mode.type = 'button';
    mode.className = 'custom-mode' + (c.mode === 'hold' ? ' hold' : '');
    mode.textContent = c.mode === 'hold' ? '按住' : '点按';
    mode.title = '点一下切换：点按（脉冲）/ 按住（长按保持）';
    mode.addEventListener('click', () => {
      c.mode = c.mode === 'hold' ? 'pulse' : 'hold';
      saveCfg();
      renderCustomList();
      renderActions();
    });
    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'custom-del';
    del.textContent = '×';
    del.title = '删除这个自定义按键';
    del.addEventListener('click', () => deleteCustom(c.id));
    row.append(inp, pill, mode, del);
    list.appendChild(row);
  });
  const add = $('addCustom');
  if (add) {
    add.disabled = cfg.custom.length >= MAX_CUSTOM;
    add.textContent = cfg.custom.length >= MAX_CUSTOM ? '已达上限（' + MAX_CUSTOM + ' 个）' : '＋ 添加自定义按键';
  }
}
const CUSTOM_FREE_KEYS = ['KeyY', 'KeyG', 'KeyQ', 'KeyB', 'F6', 'F7', 'F8', 'KeyZ', 'KeyX', 'KeyJ', 'KeyK', 'KeyR', 'KeyD', 'Comma', 'Period'];
function pickFreeKey(map) {
  const used = new Set(Object.values(map).concat(Object.values(DEFAULT_KEYMAP), cfg.candidates.map((c) => c.key)));
  return CUSTOM_FREE_KEYS.find((k) => !used.has(k)) || 'KeyQ';
}
function addCustom() {
  if (cfg.custom.length >= MAX_CUSTOM) return;
  const id = nextCustomId();
  const label = '自定义' + (cfg.custom.length + 1);
  cfg.custom.push({ id, label, mode: 'pulse' });
  cfg.keymap[id] = pickFreeKey(cfg.keymap);
  if (cfg.actionOrder.indexOf(id) < 0) {
    // 新自定义键默认插在空位之前，保持空位在最末（玩家手动调过的顺序只做最小插入）
    const slotAt = cfg.actionOrder.findIndex((x) => SLOT_IDS.indexOf(x) >= 0);
    if (slotAt < 0) cfg.actionOrder.push(id);
    else cfg.actionOrder.splice(slotAt, 0, id);
  }
  saveCfg();
  syncKeymap();
  renderKeymapSheet();
  renderActions();
  toast('已添加自定义按键：' + label);
  const list = $('customList');
  if (list) {
    const inputs = list.querySelectorAll('.custom-label');
    const last = inputs[inputs.length - 1];
    if (last) { try { last.focus(); last.select(); } catch (_) {} }
  }
}
function deleteCustom(id) {
  cfg.custom = cfg.custom.filter((c) => c.id !== id);
  cfg.actionOrder = cfg.actionOrder.filter((x) => x !== id);
  delete cfg.keymap[id];
  activeKeys.delete(id);
  saveCfg();
  syncKeymap();
  renderKeymapSheet();
  renderActions();
  send(true);
  toast('已删除自定义按键');
}
function openKeyPicker(actionId) {
  kpAction = actionId;
  const isTurn = actionId === 'lb' || actionId === 'rb';
  kpGroup = isTurn ? 'pad' : 'common';
  const cur = actionId === '__candidate__' ? (pendingCandKey || 'KeyQ')
    : (cfg.keymap[actionId] || DEFAULT_KEYMAP[actionId]);
  $('kpTitle').textContent = '选择按键 · ' + (actionId === '__candidate__' ? '新备选按键' : actionName(actionId));
  $('kpSub').textContent = '当前：' + keyLong(cur) + (isTurn
    ? '　可选手柄 LB/RB，或切到键盘分组改键'
    : '　点一下要改成的键盘按键');
  renderKeyPicker();
  $('keyPicker').classList.remove('hidden');
}
function closeKeyPicker() {
  const el = $('keyPicker');
  if (el) el.classList.add('hidden');
  kpAction = null;
}
function renderKeyPicker() {
  const tabs = $('kpTabs');
  if (!tabs) return;
  tabs.innerHTML = '';
  const isTurn = kpAction === 'lb' || kpAction === 'rb';
  const groups = isTurn ? [{ id: 'pad', name: '手柄' }].concat(KEY_GROUPS) : KEY_GROUPS;
  groups.forEach((g) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'kp-tab' + (g.id === kpGroup ? ' on' : '');
    b.textContent = g.name;
    b.addEventListener('click', () => { kpGroup = g.id; renderKeyPicker(); });
    tabs.appendChild(b);
  });
  const grid = $('kpGrid');
  grid.innerHTML = '';
  const cur = kpAction === '__candidate__' ? (pendingCandKey || 'KeyQ')
    : (kpAction ? (cfg.keymap[kpAction] || DEFAULT_KEYMAP[kpAction]) : '');
  if (isTurn && kpGroup === 'pad') {
    Object.keys(PAD_KEY_DEFS).forEach((id) => {
      const d = PAD_KEY_DEFS[id];
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'kp-key' + (id === cur ? ' on' : '');
      b.dataset.keyId = id;
      b.innerHTML = '<span>' + escapeHtml(d.label) + '</span><small>' + escapeHtml(d.short) + '</small>';
      b.addEventListener('click', () => pickKey(id));
      grid.appendChild(b);
    });
  }
  Object.keys(KEY_DEFS).forEach((id) => {
    const d = KEY_DEFS[id];
    if (d.group !== kpGroup) return;
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'kp-key' + (id === cur ? ' on' : '');
    b.dataset.keyId = id;
    b.innerHTML = '<span>' + escapeHtml(d.label) + '</span>' + (d.short !== d.label ? '<small>' + escapeHtml(d.short) + '</small>' : '');
    b.addEventListener('click', () => pickKey(id));
    grid.appendChild(b);
  });
}
function pickKey(keyId) {
  if (!kpAction || !validKeyId(keyId)) return;
  const act = kpAction;
  const isTurn = act === 'lb' || act === 'rb';
  if (!((act !== '__candidate__' && isTurn) ? validKeyId(keyId) : validKeyboardKeyId(keyId))) return;
  if (act === '__candidate__') {
    if (!validKeyboardKeyId(keyId)) return;
    pendingCandKey = keyId;
    const btn = $('candKeyBtn');
    if (btn) btn.textContent = keyShort(keyId);
    closeKeyPicker();
    return;
  }
  const others = Object.keys(cfg.keymap).filter((a) => a !== act && cfg.keymap[a] === keyId);
  cfg.keymap[act] = keyId;
  if (isTurn) { activeBtns.delete(act); activeKeys.delete(act); send(true); }
  const si = SLOT_IDS.indexOf(act);
  if (si >= 0 && !cfg.slotLabels[si]) cfg.slotLabels[si] = '自定义' + (si + 1);
  saveCfg();
  syncKeymap();
  renderKeymapSheet();
  renderActions();
  closeKeyPicker();
  toast(actionName(act) + ' → ' + keyLong(keyId) + (others.length ? '（与「' + actionName(others[0]) + '」同键）' : ''));
}
function resetKeymap() {
  for (const a in DEFAULT_KEYMAP) cfg.keymap[a] = DEFAULT_KEYMAP[a];
  for (const sid of SLOT_IDS) { delete cfg.keymap[sid]; activeKeys.delete(sid); }
  activeBtns.delete('lb'); activeBtns.delete('rb');
  activeKeys.delete('lb'); activeKeys.delete('rb');
  send(true);
  cfg.gameKeysSynced = false;
  cfg.slotLabels = ['', ''];
  const map = Object.assign({}, cfg.keymap);
  cfg.custom.forEach((c) => {
    const k = pickFreeKey(map);
    cfg.keymap[c.id] = k;
    map[c.id] = k;
  });
  saveCfg();
  syncKeymap();
  renderKeymapSheet();
  updateGameKeyBtn([], '');
  renderActions();
  toast('已恢复默认按键映射');
}
function currentKeymap() {
  const m = {};
  for (const a in DEFAULT_KEYMAP) m[a] = cfg.keymap[a] || DEFAULT_KEYMAP[a];
  cfg.custom.forEach((c) => { if (cfg.keymap[c.id]) m[c.id] = cfg.keymap[c.id]; });
  SLOT_IDS.forEach((sid) => { if (validKeyId(cfg.keymap[sid])) m[sid] = cfg.keymap[sid]; });
  return m;
}
function sendKeymap() {
  if (!wsOpen || !ws) return;
  try { ws.send(JSON.stringify({ type: 'keymap', map: currentKeymap() })); } catch (_) {}
}
function syncKeymap() {
  sendKeymap();
  renderLayout();
  updateKeySummary();
}

/* ---------- 从欧卡2 游戏档案自动读取并同步按键 ---------- */
let gameKeyAutoTried = false;
function gameKeyAllowed(action, kid) {
  return (action === 'lb' || action === 'rb') ? validKeyId(kid) : validKeyboardKeyId(kid);
}
function gameKeymapDiff(map) {
  const out = [];
  for (const a in map) {
    if (!(a in DEFAULT_KEYMAP) && !cfg.custom.some((c) => c.id === a)) continue;
    if (!gameKeyAllowed(a, map[a])) continue;
    const cur = cfg.keymap[a] || DEFAULT_KEYMAP[a] || '';
    if (cur !== map[a]) out.push({ a, from: cur, to: map[a] });
  }
  return out;
}
function updateGameKeyBtn(diff, info) {
  const btn = $('syncGameKeysBtn'), tip = $('syncGameKeysInfo');
  if (!btn) return;
  btn.classList.toggle('has-diff', !!(diff && diff.length));
  btn.textContent = diff && diff.length
    ? '⟳ 同步游戏按键（' + diff.length + ' 项不同）'
    : (cfg.gameKeysSynced ? '✓ 已同步游戏按键 · 点此重新读取' : '⟳ 从游戏档案读取按键');
  if (tip) tip.textContent = info || '';
}
async function fetchGameKeymap() {
  try {
    const resp = await fetch('/api/ets2-keymap', { cache: 'no-store' });
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    return await resp.json();
  } catch (e) {
    return { ok: false, reason: '读取失败：' + e.message };
  }
}
function applyGameKeymap(map) {
  let n = 0;
  for (const a in map) {
    if (!(a in DEFAULT_KEYMAP) && !cfg.custom.some((c) => c.id === a)) continue;
    if (!gameKeyAllowed(a, map[a])) continue;
    if (cfg.keymap[a] !== map[a]) { cfg.keymap[a] = map[a]; n++; }
  }
  if (n) {
    // 转向灯从手柄 LB/RB 改到键盘（或反向）时，清掉旧通道的残留按下状态
    for (const a of ['lb', 'rb']) {
      if (padActionUsesKeyboard(a)) activeBtns.delete(a);
      else activeKeys.delete(a);
    }
    saveCfg(); syncKeymap(); renderKeymapSheet(); send(true);
  }
  return n;
}
async function autoSyncGameKeys() {
  if (gameKeyAutoTried) return;
  gameKeyAutoTried = true;
  const r = await fetchGameKeymap();
  if (!r || !r.ok) { updateGameKeyBtn([], (r && r.reason) || '未检测到欧卡2 档案'); return; }
  const diff = gameKeymapDiff(r.map || {});
  const info = '档案：' + (r.profile || '默认') + ' · 共 ' + (r.count || 0) + ' 项';
  const userTouched = Object.keys(DEFAULT_KEYMAP).some((a) => cfg.keymap[a] !== DEFAULT_KEYMAP[a]);
  if (!cfg.gameKeysSynced && !userTouched && diff.length) {
    const n = applyGameKeymap(r.map);
    cfg.gameKeysSynced = true; saveCfg();
    updateGameKeyBtn([], info);
    toast('已按欧卡2 档案自动同步 ' + n + ' 项按键');
  } else {
    updateGameKeyBtn(diff, info + (diff.length ? ' · ' + diff.length + ' 项与当前不同' : ' · 已一致'));
  }
}
async function syncGameKeysClicked() {
  const r = await fetchGameKeymap();
  if (!r || !r.ok) { toast((r && r.reason) || '未找到欧卡2 按键档案'); return; }
  const diff = gameKeymapDiff(r.map || {});
  if (!diff.length) { updateGameKeyBtn([], '已与游戏档案一致'); toast('当前按键已与游戏档案一致'); return; }
  const lines = diff.slice(0, 8).map((d) => actionName(d.a) + '：' + keyShort(d.from) + ' → ' + keyShort(d.to));
  if (diff.length > 8) lines.push('…… 等共 ' + diff.length + ' 项');
  if (confirm('检测到欧卡2 档案中的按键与当前设置不同：\n\n' + lines.join('\n') + '\n\n是否一键同步？')) {
    const n = applyGameKeymap(r.map);
    cfg.gameKeysSynced = true; saveCfg();
    updateGameKeyBtn([], '已同步 ' + n + ' 项 · 档案 ' + (r.profile || ''));
    toast('已按游戏档案同步 ' + n + ' 项按键');
  }
}

/* ================= WebSocket ================= */
let ws = null, wsOpen = false, wsHandshakeFails = 0;
function setConn(cls, text) {
  $('connBadge').className = 'conn ' + cls;
  $('connText').textContent = text;
}
function connect() {
  if (!pair) return;
  let w;
  try {
    w = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') +
      location.host + '/ws?p=' + encodeURIComponent(pair));
  } catch (_) {
    setConn('err', '地址无效');
    return;
  }
  ws = w;
  let hadHello = false;
  w.onopen = () => {
    if (ws !== w) return;
    wsOpen = true;
    setConn('on', '已连接');
    sendKeymap();       // 连接后立即把手机端保存的按键映射发给电脑端
    diagPing();
    if (diagPingTimer) clearInterval(diagPingTimer);
    diagPingTimer = setInterval(() => { if (wsOpen) diagPing(); }, 10000);
  };
  w.onclose = (e) => {
    if (ws !== w) return;
    diagLastDisconnect = 'code=' + (e && e.code != null ? e.code : '?') +
      (e && e.reason ? ' reason=' + String(e.reason).slice(0, 80) : '');
    diagLastDisconnectAt = Date.now();
    wsOpen = false;
    // WSS 握手失败（证书 SAN 不含当前 IP / 防火墙拦截 / 配对码错误）不会触发
    // WebView 的 onReceivedError，页面会一直显示「重连中…」而看不出原因。
    if (hadHello) wsHandshakeFails = 0;
    else wsHandshakeFails++;
    if (wsHandshakeFails >= 3) {
      setConn('err', '连不上电脑，请检查同一 Wi-Fi / 防火墙');
      toast('连不上电脑：请确认同一 Wi-Fi、电脑端防火墙已放行，或在设置→连接诊断查看');
    } else {
      setConn('off', '重连中…');
    }
    tele = { state: 'off' };
    renderTelemetry();
    setTimeout(connect, 1200);
  };
  w.onerror = () => {};
  w.onmessage = (e) => {
    try {
      const m = JSON.parse(e.data);
      if (m && m.type === 'hello') {
        hadHello = true;
        wsHandshakeFails = 0;
        serverMode = m.mode === 'keyboard' ? 'keyboard' : 'pad';
        updateLookLock();
        setConn('on', '已连接');
      } else if (m && m.type === 'pong') {
        diagLatencyMs = Math.max(0, Math.round(performance.now() - Number(m.t || 0)));
      } else if (m && m.type === 'telemetry') {
        applyTelemetry(m.data);
      }
    } catch (_) {}
  };
}
let lastSendAt = 0;
let sendTailTimer = 0;
function refreshPedals() {
  thrOut = applyPedal(throttle);
  brakeOut = applyPedal(brake);
}
function send(force) {
  if (!wsOpen) return;
  const now = performance.now();
  if (!force && now - lastSendAt < 10) {
    // 节流窗口内的更新不能直接丢：安排窗口结束后补发最新值（尾帧补发）。
    // 否则手指慢转/停下前的最后一帧被吞掉，游戏内方向盘先停一拍再跳一下。
    if (!sendTailTimer) {
      sendTailTimer = setTimeout(() => {
        sendTailTimer = 0;
        send(false);
      }, Math.max(1, 10 - (now - lastSendAt)));
    }
    return;
  }
  if (sendTailTimer) {
    clearTimeout(sendTailTimer);
    sendTailTimer = 0;
  }
  lastSendAt = now;
  const fx = cfg.lookFlipX ? -1 : 1;
  const fy = cfg.lookFlipY ? -1 : 1;
  const lockLook = serverMode === 'keyboard';
  const vxRaw = clamp(lookX + gyroLookX, -1, 1);
  const vyRaw = clamp(lookY + gyroLookY, -1, 1);
  try {
    ws.send(JSON.stringify({
      lx: round4(steerDisp), thr: round3(thrOut), brk: round3(brakeOut),
      vx: lockLook ? 0 : round4(vxRaw * fx), vy: lockLook ? 0 : round4(vyRaw * fy),
      btn: Array.from(activeBtns), keys: Array.from(activeKeys), gear
    }));
  } catch (_) {}
}
// 方向盘/按键等即时输入：立刻跟随并推送（虚拟手柄走绝对值转向，手指到哪游戏内就到哪，不再二次平滑）
// 连续输入走 10ms 节流（100Hz，远高于 60Hz 屏幕刷新，手感无差别），避免 120/240Hz 触摸或
// 高频陀螺仪回调把 WebSocket 队列塞满；松手、校准、翻转等离散事件传 force=true 立即下发。
function quickSteer(force) {
  steerTarget = computeSteer();
  steerDisp = steerTarget;
  updateWheelVisual(false);
  send(!!force);
}

/* ================= 渲染 ================= */
const ui = { bPct: NaN, bCm: '', tPct: NaN, tCm: '', bH: 0, tH: 0 };
function renderPedal(el, pctEl, cmEl, raw, out, prefix) {
  const vKey = prefix + 'V';
  const vStr = out.toFixed(3);
  if (ui[vKey] !== vStr) {
    ui[vKey] = vStr;
    el.style.setProperty('--v', vStr);
  }
  const p = Math.round(out * 100);
  if (ui[prefix + 'Pct'] !== p) {
    ui[prefix + 'Pct'] = p;
    pctEl.innerHTML = p + '<small>%</small>';
  }
  // 缓存踏板高度：每帧读 clientHeight 会与上面的 style 写入形成强制重排，低端手机掉帧
  const hKey = prefix + 'H';
  if (!ui[hKey]) ui[hKey] = el.clientHeight || 200;
  const cm = raw * ui[hKey] / 37.795;
  const txt = cm >= 0.15 ? '滑了 ' + cm.toFixed(1) + ' cm' : '松开';
  if (ui[prefix + 'Cm'] !== txt) {
    ui[prefix + 'Cm'] = txt;
    cmEl.textContent = txt;
  }
}
function render(now) {
  updateWheelVisual(false);
  renderPedal($('brake'), $('brakePct'), $('brakeCm'), brake, brakeOut, 'b');
  renderPedal($('throttle'), $('thrPct'), $('thrCm'), throttle, thrOut, 't');
}

/* ================= 主循环 ================= */
function frame(now) {
  if (!running) return;
  const dt = clamp(now - lastFrame, 1, 100);
  lastFrame = now;

  if (!isTruckMode()) {
    // 非卡车模式（越野 / 标准 / 赛道 / 拉力 / 轻松）：保持原作者原有的回正行为，不受本构建新增设置影响
    wheelRet = null;
    if (cfg.autoCenter && !wheelTouching && wheelAngle !== 0) {
      wheelAngle += (0 - wheelAngle) * (1 - Math.pow(0.5, dt / 70));
      if (Math.abs(wheelAngle) < 0.05) wheelAngle = 0;
    }
  } else if (cfg.autoCenter && !wheelTouching && Math.abs(wheelAngle) > 0.01 && !wheelReturnHeldAtZero()) {
    // 卡车模式：按「方向盘回正速度」平滑弹回中间；自动模式按车速区间决定回正时间，0 km/h 不回正
    if (!wheelRet) startWheelReturn(now);
    if (wheelRet) {
      const k = clamp((now - wheelRet.t0) / wheelRet.dur, 0, 1);
      const e = 1 - Math.pow(1 - k, 3);
      wheelAngle = wheelRet.a0 * (1 - e);
      if (k >= 1) { wheelAngle = 0; wheelRet = null; }
    }
  } else {
    wheelRet = null;
  }
  // 可变转向比随车速平滑变化（约 0.18s 时间常数，避免速度跳变时手感突兀）
  const ratioTarget = targetSteerRatio();
  steerRatio += (ratioTarget - steerRatio) * (1 - Math.pow(0.5, dt / 180));
  if (Math.abs(steerRatio - ratioTarget) < 0.002) steerRatio = ratioTarget;

  steerTarget = computeSteer();
  // 直接跟随屏幕方向盘转角：手机端松手回正时 wheelAngle 本身已平滑回弹，这里不再叠加延迟
  steerDisp = steerTarget;

  // 视野回正动画：松手后按 lookBack 秒（三次缓出）平滑回到正前方
  if (lookRet) {
    const k = clamp((now - lookRet.t0) / lookRet.dur, 0, 1);
    const e = 1 - Math.pow(1 - k, 3);
    lookX = lookRet.x0 * (1 - e);
    lookY = lookRet.y0 * (1 - e);
    if (k >= 1) {
      lookX = 0; lookY = 0; lookRet = null;
    }
    updateLookKnob(false);
  }

  refreshPedals();
  render(now);
  send(false);
  requestAnimationFrame(frame);
}

/* ================= 面板 UI 绑定 ================= */
function presetById(id) { return PRESETS.find((p) => p.id === id); }

function buildPresets() {
  const grid = $('presetGrid');
  grid.innerHTML = '';
  PRESETS.forEach((p) => {
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'preset-card';
    card.dataset.id = p.id;
    card.innerHTML =
      '<div class="pc-head"><span class="pc-name">' + p.name + '</span>' +
      (p.id === 'truck' ? '<span class="pc-tag">欧卡推荐</span>' : '') +
      '</div>' +
      '<div class="pc-sub">' + p.sub + '</div>' +
      '<div class="pc-params">' + p.lock + '° 总角度 · 1:1 线性 · 死区 ' + p.deadzone + '% · 踏板 ' + p.pedalCurve.toFixed(2) + '</div>';
    card.addEventListener('click', () => applyPreset(p));
    grid.appendChild(card);
  });
}

function buildThemes() {
  const wrap = $('themeSwatches');
  if (!wrap) return;
  wrap.innerHTML = '';
  THEMES.forEach((t) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'swatch';
    b.dataset.id = t.id;
    b.innerHTML = '<i style="--sw1:' + t.c1 + ';--sw2:' + t.c2 + '"></i>' + t.name;
    b.addEventListener('click', () => {
      cfg.accent = t.c1;
      cfg.accent2 = t.c2;
      cfg.theme = t.id;
      saveCfg();
      applyTheme();
      syncSettingsUI();
      toast('配色：' + t.name);
    });
    wrap.appendChild(b);
  });
}
function updateThemeUI() {
  document.querySelectorAll('.swatch').forEach((b) => {
    const t = THEMES.find((x) => x.id === b.dataset.id);
    const on = !!t && cfg.theme === t.id &&
      (cfg.accent || '').toLowerCase() === t.c1 && (cfg.accent2 || '').toLowerCase() === t.c2;
    b.classList.toggle('on', on);
  });
}

function syncSettingsUI() {
  const p = presetById(cfg.preset);
  $('presetName').textContent = p ? p.name : '自定义';
  document.querySelectorAll('.preset-card').forEach((c) => {
    c.classList.toggle('active', c.dataset.id === cfg.preset);
  });
  $('lock').value = cfg.lock;
  $('lockVal').textContent = cfg.lock;
  $('deadzone').value = cfg.deadzone;
  $('dzVal').textContent = Math.round(cfg.deadzone * 10) / 10;
  $('curve').value = cfg.curve;
  $('curveVal').textContent = (+cfg.curve).toFixed(2);
  $('pedalCurve').value = cfg.pedalCurve;
  $('pedalCurveVal').textContent = (+cfg.pedalCurve).toFixed(2);
  $('varRatio').checked = !!cfg.varRatio;
  $('varMax').value = cfg.varMax;
  $('varMaxVal').textContent = (+cfg.varMax).toFixed(2);
  $('varMaxRow').classList.toggle('off', !cfg.varRatio);
  $('autoCenter').checked = !!cfg.autoCenter;
  {
    const truck = isTruckMode();
    const wb = cfg.wheelBack === 'auto' ? 'auto' : String(+cfg.wheelBack || 1);
    const wbVal = $('wheelBackVal');
    if (wbVal) wbVal.textContent = wb === 'auto' ? '自动' : ((+wb) + 's');
    document.querySelectorAll('#wheelBackSeg button').forEach((b) => {
      b.classList.toggle('on', String(b.dataset.v) === wb);
    });
    const wbRow = $('wheelBackRow');
    if (wbRow) {
      wbRow.classList.toggle('off', !cfg.autoCenter);
      wbRow.classList.toggle('hidden', !truck);   // 非卡车模式：隐藏本构建新增设置，保持原作者界面
    }
    const autoBox = $('wheelBackAutoBox');
    if (autoBox) autoBox.classList.toggle('hidden', !truck || wb !== 'auto');
    const ac = normalizeWheelBackAuto(cfg.wheelBackAuto);
    const setIn = (id, v) => { const el = $(id); if (el && document.activeElement !== el) el.value = String(v); };
    setIn('wbMinSec', ac.minSec);
    setIn('wbMaxSec', ac.maxSec);
    ac.bands.forEach((b, i) => {
      setIn('wbFrom' + i, b.from);
      setIn('wbTo' + i, b.to);
      setIn('wbSec' + i, b.sec);
    });
    const lk = $('lookBackLabel');
    if (lk) lk.textContent = truck ? '视野回正速度' : '松手回正速度';
    const ud = $('uiLayoutDesc');
    if (ud) ud.textContent = truck
      ? '顶部栏、方向盘、仪表盘、信息卡片、视野、换挡、踏板…大模块可拖动 / 缩放；按键小部件（功能按键区与方向盘上方四键的每个键、转向灯、巡航加减速、回正按钮、信息卡片）可单独选中拖动 / 缩放，顶部还可展开滑块精细微调，自动保存'
      : '顶部栏、方向盘、仪表盘、按键区、视野、换挡、踏板…每一块都可拖动 / 缩放，顶部还可展开滑块精细微调，自动保存';
  }
  $('lookSens').value = cfg.lookSens;
  $('lookSensVal').textContent = (+cfg.lookSens).toFixed(1);
  $('lookBackVal').textContent = (+cfg.lookBack).toFixed(+cfg.lookBack === Math.round(+cfg.lookBack) ? 0 : 1);
  document.querySelectorAll('#lookBackSeg button').forEach((b) => {
    b.classList.toggle('on', Math.abs(+b.dataset.v - +cfg.lookBack) < 0.01);
  });
  $('lookFlipX').checked = !!cfg.lookFlipX;
  $('lookFlipY').checked = !!cfg.lookFlipY;
  $('gyroLook').checked = !!cfg.gyroLook;
  $('gyroSens').value = cfg.gyroSens;
  $('gyroSensVal').textContent = (+cfg.gyroSens).toFixed(2).replace(/0$/, '');
  $('gyroSensRow').classList.toggle('off', !cfg.gyroLook);
  $('steerMode').value = cfg.steerMode === 'gyro' ? 'gyro' : 'wheel';
  $('gyroSteerSens').value = cfg.gyroSteerSens;
  $('gyroSteerSensVal').textContent = (+cfg.gyroSteerSens).toFixed(2).replace(/0$/, '');
  $('gyroSteerSensRow').classList.toggle('off', !cfg.gyroSteer);
  $('brakePosRow').classList.toggle('off', !cfg.gyroSteer);
  $('thrPosRow').classList.toggle('off', !cfg.gyroSteer);
  const ppb = $('pedalPosBtn');
  if (ppb) ppb.classList.toggle('hidden', !cfg.gyroSteer);
  syncGyroCalBtns();
  syncGyroSteerLayout();
  const ap = $('accentPick'), ap2 = $('accent2Pick');
  if (ap) ap.value = cfg.accent;
  if (ap2) ap2.value = cfg.accent2;
  updateThemeUI();
  syncBgSettingsUI();
  syncGearKeyBtns();
  updateWheelVisual(true);
}

function applyPreset(p) {
  cfg.preset = p.id;
  cfg.presetBase = p.id;
  cfg.lock = p.lock;
  cfg.deadzone = p.deadzone;
  cfg.curve = p.curve;
  cfg.pedalCurve = p.pedalCurve;
  wheelAngle = clamp(wheelAngle, -cfg.lock / 2, cfg.lock / 2);
  wheelRet = null;
  saveCfg();
  syncSettingsUI();
  applyUiLayout();
  closeSheets();
  toast('已切换预设：' + p.name);
}

/* ---------- 使用教程（首次进入自动弹出，之后在设置里查看） ---------- */
let tutorialOpen = false;
function tutorialSeen() {
  try { if (localStorage.getItem(TUT_KEY) === '1') return true; } catch (_) {}
  try {
    if (window.PW && typeof window.PW.tutorialSeen === 'function' && window.PW.tutorialSeen()) return true;
  } catch (_) {}
  return false;
}
function markTutorialSeen() {
  try { localStorage.setItem(TUT_KEY, '1'); } catch (_) {}
  try {
    if (window.PW && typeof window.PW.markTutorialSeen === 'function') window.PW.markTutorialSeen();
  } catch (_) {}
}
const TUT_STEPS = 4;
let tutStep = 0, tutFirstRun = false;
function renderTutorial() {
  const el = $('tutorialSheet');
  if (!el) return;
  el.querySelectorAll('.tut-tab').forEach((b) => b.classList.toggle('on', +b.dataset.step === tutStep));
  el.querySelectorAll('.tut-pane').forEach((p) => p.classList.toggle('active', +p.dataset.step === tutStep));
  const body = $('tutBody');
  if (body) body.scrollTop = 0;
  const prev = $('tutPrev'), next = $('tutNext'), step = $('tutStep');
  if (step) step.textContent = String(tutStep + 1);
  const last = tutStep === TUT_STEPS - 1;
  if (prev) prev.classList.toggle('hidden', tutStep === 0);
  if (next) next.textContent = last ? (tutFirstRun ? '我知道了，开始驾驶' : '关闭教程') : '下一步 →';
}
function tutGo(step) {
  tutStep = clamp(step, 0, TUT_STEPS - 1);
  renderTutorial();
}
function openTutorial(firstRun) {
  const el = $('tutorialSheet');
  if (!el) return;
  tutFirstRun = !!firstRun;
  const sub = el.querySelector('.sheet-sub');
  if (sub) sub.textContent = firstRun ? '第一次使用？跟着 4 步走一遍就会了' : '四步看懂全部操作';
  tutStep = 0;
  openSheet(el);
  tutorialOpen = true;
  el.dataset.mode = firstRun ? 'first' : 'view';
  renderTutorial();
}
async function checkUpdates() {
  const status = $('updateStatus');
  const title = $('updTitle'), detail = $('updDetail'), apk = $('updApk'), ver = $('updVer');
  if (status) status.textContent = '正在检查更新…';
  openSheet($('updateSheet'));
  if (title) title.textContent = '正在检查更新…';
  if (detail) detail.textContent = '正在连接 GitHub 获取最新版本信息…';
  if (apk) apk.textContent = '';
  try {
    const r = await fetch('/api/check-update', { cache: 'no-store' });
    const d = await r.json();
    if (status) status.textContent = d.ok ? (d.has_update ? '有可用更新，点此查看' : '已是最新版本') : '暂时无法检查更新';
    if (title) title.textContent = d.title || '检查更新';
    if (detail) detail.textContent = d.detail || '';
    if (apk) apk.textContent = d.apk_hint || '';
    if (ver) {
      ver.textContent = '当前版本 ' + (d.local_tag || 'v2.1.1');
      ver.dataset.url = d.release_url || 'https://github.com/Zrx66688/CrystalWheel/releases/latest';
    }
  } catch (e) {
    if (status) status.textContent = '网络不可用，暂时无法检查更新';
    if (title) title.textContent = '暂时无法检查更新';
    if (detail) detail.textContent = '请确认电脑能访问 GitHub 后重试。';
    if (apk) apk.textContent = '';
  }
}
/* ---------- 诊断日志与问题反馈（仅用户主动点击时触发） ---------- */
function diagApiUrl(path, extra) {
  return path + '?p=' + encodeURIComponent(pair || '') + (extra || '');
}
function diagPing() {
  try {
    if (ws && wsOpen && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: 'ping', t: performance.now() }));
    }
  } catch (_) {}
}
function diagNativeInfo() {
  try {
    if (window.PW && typeof window.PW.sensorInfo === 'function') {
      return JSON.parse(window.PW.sensorInfo() || '{}');
    }
  } catch (_) {}
  return {};
}
function diagCaptureShot() {
  return new Promise((resolve) => {
    try {
      if (!window.PW || typeof window.PW.captureScreen !== 'function') return resolve('');
      const fn = '(function(d){window.__diagShotCb&&window.__diagShotCb(d)})';
      window.__diagShotCb = (d) => resolve(String(d || ''));
      window.PW.captureScreen(fn);
      setTimeout(() => resolve(''), 2500);
    } catch (_) { resolve(''); }
  });
}
function diagCollectMobile() {
  const ua = navigator.userAgent || '';
  const wv = /Version\/([\d.]+).*Chrome\//.exec(ua);
  const vp = window.visualViewport;
  const nat = diagNativeInfo();
  return {
    ws_latency_ms: diagLatencyMs,
    native_sensor: nat.sensorName ? nat.sensorName : '',
    native_sensor_type: nat.sensorType != null ? nat.sensorType : '',
    native_sensor_registered: !!nat.sensorRegistered,
    android_release: nat.android || '',
    at: new Date().toLocaleString('zh-CN'),
    ua: ua.slice(0, 260),
    android: (navigator.os || navigator.platform || 'unknown') + '/' + (navigator.appVersion || '').slice(0, 60),
    webview_version: wv ? wv[1] : '',
    viewport: (screen ? screen.width + 'x' + screen.height : '?') +
      ' / inner ' + window.innerWidth + 'x' + window.innerHeight +
      (vp ? ' / visual ' + Math.round(vp.width) + 'x' + Math.round(vp.height) : ''),
    orientation: screen && screen.orientation ? screen.orientation.angle : (window.orientation ?? '?'),
    tier: typeof screenTier === 'function' ? screenTier() : '?',
    dpr: window.devicePixelRatio || 1,
    connected: !!wsOpen,
    server_mode: serverMode,
    last_disconnect: diagLastDisconnect ? (diagLastDisconnect +
      ' @' + new Date(diagLastDisconnectAt).toLocaleTimeString('zh-CN')) : '',
    gyro_native: typeof window.__pwNatResume === 'function',
    gyro_web_active: !!gyroActive,
    gyro_web_calibrated: !!gyroWebBase,
    steer_mode: (cfg && cfg.steerMode) || 'wheel',
    gyro_look: !!(cfg && cfg.gyroLook),
    scroll_probe: (() => {
      const b = document.querySelector('.set-body');
      if (!b) return null;
      return {
        apk_mark: !!window.__PW_APK__ || document.body.classList.contains('pw-apk'),
        touch_action: getComputedStyle(b).touchAction,
        scroll_height: b.scrollHeight, client_height: b.clientHeight,
        scroll_top: Math.round(b.scrollTop),
        native_scroll_hits: window.__pwNativeScrollHits || 0,
        js_scroll_hits: window.__pwJsScrollHits || 0,
        fallback_handlers: (window.__pwNativeScrollHandlers || []).length,
      };
    })(),
    errors: diagErrors.slice(-12),
    note: ($('diagNote') && $('diagNote').value.trim().slice(0, 1000)) || '',
  };
}
function diagRenderEnv() {
  const el = $('diagEnv');
  if (!el) return;
  const d = diagCollectMobile();
  const lines = [
    '连接状态：' + (d.connected ? '已连接' : '未连接') + '（' + d.server_mode + ' 模式）' +
      (d.ws_latency_ms ? ' · 延迟 ' + d.ws_latency_ms + 'ms' : ''),
    '屏幕：' + d.viewport + ' · 方向 ' + d.orientation + '° · 分级 ' + d.tier,
    '传感器：' + (d.native_sensor || (d.gyro_native ? '原生桥接' : '浏览器姿态')) +
      (d.native_sensor_registered ? '（已注册）' : ''),
    'WebView：' + (d.webview_version || '未知') + ' · ' + d.ua.slice(0, 90),
    '陀螺仪：原生 ' + (d.gyro_native ? '支持' : '不支持') + ' · Web ' + (d.gyro_web_active ? '启用' : '关闭'),
    '设置页滚动：' + (d.scroll_probe ?
      d.scroll_probe.scroll_height + '/' + d.scroll_probe.client_height +
      ' · touch-action ' + d.scroll_probe.touch_action +
      ' · 原生兜底 ' + d.scroll_probe.native_scroll_hits + ' 次 / JS 接管 ' + d.scroll_probe.js_scroll_hits + ' 次' : '未知'),
    '最近异常：' + (d.errors.length ? d.errors.length + ' 条' : '无'),
  ];
  if (d.last_disconnect) lines.push('上次断连：' + d.last_disconnect);
  el.textContent = lines.join('\n');
}
function diagOpen() {
  diagRenderEnv();
  const r = $('diagResult');
  if (r) r.textContent = '';
  openSheet($('diagSheet'));
}
async function diagFetchReportText(note) {
  const extra = '&format=text' + (note ? '&note=' + encodeURIComponent(note) : '');
  const r = await fetch(diagApiUrl('/api/diagnostics/report', extra), { cache: 'no-store' });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return await r.text();
}
function diagCopyText(text) {
  const fallback = () => new Promise((resolve, reject) => {
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.cssText = 'position:fixed;left:-9999px;top:0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      ok ? resolve() : reject(new Error('copy failed'));
    } catch (e) { reject(e); }
  });
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text).catch(fallback);
  }
  return fallback();
}
async function diagUpload() {
  const out = $('diagResult'), btn = $('diagUploadBtn');
  const note = ($('diagNote') && $('diagNote').value.trim().slice(0, 1000)) || '';
  if (btn) btn.disabled = true;
  if (out) out.textContent = '正在脱敏收集并生成诊断报告…';
  try {
    const d = diagCollectMobile();
    const shotEl = $('diagShot');
    if (shotEl && shotEl.checked) d.screenshot_base64 = await diagCaptureShot();
    const r1 = await fetch(diagApiUrl('/api/diagnostics'), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mobile: d, user_note: note }),
    });
    const j1 = await r1.json();
    if (!r1.ok || !j1.ok) throw new Error(j1.error || ('HTTP ' + r1.status));
    const r2 = await fetch(diagApiUrl('/api/diagnostics/upload'), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ user_note: note }),
    });
    const j2 = await r2.json();
    const code = j2.diag_code || j1.diag_code || '';
    if (j2.ok) {
      if (out) out.textContent = '上传成功！诊断码：' + code + '\n可把诊断码发给作者快速定位。';
      toast('诊断日志已上传');
    } else {
      const text = j2.text || await diagFetchReportText(note);
      if (out) out.textContent = (j2.detail || '未配置上传地址，已在本机生成报告。') +
        (code ? '\n诊断码：' + code : '') +
        '\n\n请点「复制诊断摘要」或「去 GitHub 反馈」把报告发给作者。';
      window.__diagLastText = text;
      toast('已生成脱敏诊断报告');
    }
    const st = $('diagStatus');
    if (st) st.textContent = '已生成诊断报告 · 仅手动触发';
  } catch (e) {
    if (out) out.textContent = '诊断报告生成失败：' + (e && e.message ? e.message : e) +
      '\n请确认手机与电脑处于同一网络且已连接。';
  } finally {
    if (btn) btn.disabled = false;
  }
}
async function diagCopy() {
  const out = $('diagResult');
  const note = ($('diagNote') && $('diagNote').value.trim().slice(0, 1000)) || '';
  try {
    const text = window.__diagLastText || await diagFetchReportText(note);
    await diagCopyText(text);
    if (out) out.textContent = '诊断摘要已复制到剪贴板，可直接粘贴到聊天或 Issue。';
    toast('诊断摘要已复制');
  } catch (e) {
    if (out) out.textContent = '复制失败：' + (e && e.message ? e.message : e);
  }
}
async function diagIssue() {
  const out = $('diagResult');
  const note = ($('diagNote') && $('diagNote').value.trim().slice(0, 1000)) || '';
  try {
    const text = window.__diagLastText || await diagFetchReportText(note);
    await diagCopyText(text);
    if (out) out.textContent = '诊断摘要已复制，打开 GitHub 反馈页后直接粘贴即可。';
    try {
      window.open('https://github.com/Zrx66688/CrystalWheel/issues/new?labels=diagnostics&title='
        + encodeURIComponent('[诊断] 问题描述：'), '_blank', 'noopener');
    } catch (_) {}
  } catch (e) {
    if (out) out.textContent = '准备反馈失败：' + (e && e.message ? e.message : e);
  }
}
/* ---------- 连接诊断（本地查看，不上传） ---------- */
let connDiagText = '';
async function connDiagOpen() {
  openSheet($('connDiagSheet'));
  await connDiagRefresh();
}
async function connDiagRefresh() {
  const env = $('connDiagEnv'), res = $('connDiagResult');
  if (env) env.textContent = '正在读取连接信息…';
  if (res) res.textContent = '';
  diagPing();
  try {
    const r = await fetch(diagApiUrl('/api/diagnostics/network'), { cache: 'no-store' });
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
    const mob = diagCollectMobile();
    const lines = [
      '【电脑端】',
      '主地址：' + (d.ip || '?') + ':' + d.https_port,
      '备选地址：' + ((d.lan_ips || []).join('、') || '无'),
      'USB 数据线：' + (d.usb_link === 'adb' ? 'ADB 直连（127.0.0.1）' :
        d.usb_link === 'usb' ? 'USB 网络共享' : 'Wi-Fi 局域网') +
        ' · USB 网卡：' + ((d.usb_ips || []).join('、') || '未检测到') +
        ' · 内置 adb：' + (d.adb_available ? '就绪' : '不可用'),
      '证书 SAN：' + ((d.cert_san || []).join('、') || '未知') + '（剩余 ' + (d.cert_days || '?') + ' 天）',
      'UDP 自动发现：' + (d.discovery_ok === false ? '失败（需手动输入电脑地址）' : '正常'),
      '手柄模式：' + (d.pad_mode || '?') + ' · ViGEmBus：' + (d.vigem_bus || '?'),
      '虚拟手柄槽位：XInput ' + (d.pad_index || '?') + ' · 存档目标：' + (d.pad_token || '无') +
        (d.ets2_msg ? ' · ' + d.ets2_msg : ''),
      '欧卡2 转向线性：' + (d.ets2_steer && d.ets2_steer.file ?
        (d.ets2_steer.linear ? '已统一 1:1（' + d.ets2_steer.file + '）' : '未生效（需重启电脑端）') : '未检测到存档'),
      '手机连接：' + (d.connected ? '已连接' : '未连接') + (d.phone_addr ? '（' + d.phone_addr + '）' : ''),
      '',
      '【手机端】',
      '连接状态：' + (mob.connected ? '已连接' : '未连接') +
        ' · WebSocket 延迟 ' + (mob.ws_latency_ms ? mob.ws_latency_ms + 'ms' : '待测'),
      '屏幕：' + mob.viewport + ' · 方向 ' + mob.orientation + '° · 分级 ' + mob.tier,
      'WebView：' + (mob.webview_version || '未知') + ' · ' + mob.ua.slice(0, 100),
      '陀螺仪：' + (mob.native_sensor || (mob.gyro_native ? '原生桥接' : '浏览器姿态')) +
        (mob.native_sensor_registered ? '（已注册）' : ''),
      '最近异常：' + (mob.errors.length ? mob.errors.length + ' 条' : '无'),
    ];
    if (mob.last_disconnect) lines.push('上次断连：' + mob.last_disconnect);
    if (d.notice) lines.push('环境提示：' + d.notice);
    if ((d.recent_events || []).length) {
      lines.push('', '【最近事件】');
      lines.push(...d.recent_events.slice(-6));
    }
    connDiagText = lines.join('\n');
    if (env) env.textContent = connDiagText;
  } catch (e) {
    const msg = '读取连接诊断失败：' + (e && e.message ? e.message : e);
    if (env) env.textContent = msg;
    connDiagText = msg;
  }
}
function openSheet(el) {
  closeSheets();
  $('mask').classList.remove('hidden');
  el.classList.remove('hidden');
}
function closeSheets() {
  $('mask').classList.add('hidden');
  $('presetSheet').classList.add('hidden');
  $('settingsSheet').classList.add('hidden');
  const ks = $('keysSheet');
  if (ks) ks.classList.add('hidden');
  closeKeyPicker();
  const tut = $('tutorialSheet');
  if (tut && !tut.classList.contains('hidden')) {
    tut.classList.add('hidden');
    if (tutorialOpen) { tutorialOpen = false; markTutorialSeen(); }
  }
  const dn = $('donateSheet');
  if (dn) dn.classList.add('hidden');
  const up = $('updateSheet');
  if (up) up.classList.add('hidden');
  const dg = $('diagSheet');
  if (dg) dg.classList.add('hidden');
  const cd = $('connDiagSheet');
  if (cd) cd.classList.add('hidden');
}

function markCustom() {
  if (cfg.preset !== 'custom') {
    cfg.presetBase = cfg.preset;
    cfg.preset = 'custom';
  }
}
function bindSettings() {
  $('presetBtn').addEventListener('click', () => openSheet($('presetSheet')));
  $('settingsBtn').addEventListener('click', () => openSheet($('settingsSheet')));
  // 设置页翻页按钮：不依赖触摸滑动的兜底，点一下滚一屏
  const setPage = (dir) => {
    const body = document.querySelector('.set-body');
    if (!body) return;
    const dy = Math.max(120, Math.round(body.clientHeight * 0.8)) * dir;
    // 直接改 scrollTop：不依赖旧 WebView 对 scrollBy 选项对象的支持
    body.scrollTop += dy;
  };
  const setScrollUpBtn = $('setScrollUp'), setScrollDownBtn = $('setScrollDown');
  if (setScrollUpBtn) setScrollUpBtn.addEventListener('click', () => setPage(-1));
  if (setScrollDownBtn) setScrollDownBtn.addEventListener('click', () => setPage(1));
  // 界面自由布局：设置入口 + 编辑模式（拖动改位置 / 拖右下角圆点改大小）
  const uiLayoutBtn = $('uiLayoutBtn');
  if (uiLayoutBtn) uiLayoutBtn.addEventListener('click', enterUiLayoutEdit);
  const uiLayoutResetBtn = $('uiLayoutResetBtn');
  if (uiLayoutResetBtn) uiLayoutResetBtn.addEventListener('click', () => {
    askConfirm('恢复默认界面布局？',
      '顶部栏、方向盘、仪表盘、按键、视野、换挡、踏板等所有模块的位置与大小都会恢复默认，当前自定义布局将丢失。',
      '确认重置', resetUiLayout);
  });
  const uiEditDone = $('uiEditDone');
  if (uiEditDone) uiEditDone.addEventListener('click', () => { exitUiLayoutEdit(true); toast('界面布局已保存'); });
  const uiEditReset = $('uiEditReset');
  if (uiEditReset) uiEditReset.addEventListener('click', () => {
    askConfirm('恢复默认界面布局？',
      '所有模块的位置与大小都会恢复默认，当前自定义布局将丢失。',
      '确认重置', resetUiLayout);
  });
  const donateBtn = $('donateBtn');
  if (donateBtn) donateBtn.addEventListener('click', () => openSheet($('donateSheet')));
  $('mask').addEventListener('click', closeSheets);
  document.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', closeSheets));
  $('saveCfg').addEventListener('click', () => { saveCfg(); closeSheets(); toast('设置已保存'); });

  // 功能按键 / 按键映射面板
  const openKeys = $('openKeysBtn');
  if (openKeys) openKeys.addEventListener('click', () => {
    renderKeymapSheet();
    openSheet($('keysSheet'));
  });
  // 换挡键快捷入口：点一下直接选键盘按键（与按键映射里的升档/降档同步）
  const gearUpBtn = $('gearUpKeyBtn'), gearDownBtn = $('gearDownKeyBtn');
  if (gearUpBtn) gearUpBtn.addEventListener('click', () => openKeyPicker('gearup'));
  if (gearDownBtn) gearDownBtn.addEventListener('click', () => openKeyPicker('geardown'));
  const syncGameKeys = $('syncGameKeysBtn');
  if (syncGameKeys) syncGameKeys.addEventListener('click', syncGameKeysClicked);
  const keysDone = $('keysDone');
  if (keysDone) keysDone.addEventListener('click', closeSheets);
  const addCustomBtn = $('addCustom');
  if (addCustomBtn) addCustomBtn.addEventListener('click', addCustom);
  const resetKeysBtn = $('resetKeys');
  if (resetKeysBtn) resetKeysBtn.addEventListener('click', () => {
    askConfirm('恢复默认按键映射？',
      '所有功能按键都会恢复为默认键位，你改过的键位将丢失（已添加的自定义按键会保留）。',
      '确认重置', resetKeymap);
  });
  const kpClose = $('kpClose');
  if (kpClose) kpClose.addEventListener('click', closeKeyPicker);
  const kpOverlay = $('keyPicker');
  if (kpOverlay) kpOverlay.addEventListener('click', (e) => { if (e.target === kpOverlay) closeKeyPicker(); });
  const openOrder = $('openOrderBtn');
  if (openOrder) openOrder.addEventListener('click', enterLayoutEdit);

  const checkUpdateBtn = $('checkUpdateBtn');
  if (checkUpdateBtn) checkUpdateBtn.addEventListener('click', checkUpdates);
  const diagBtn = $('diagBtn');
  if (diagBtn) diagBtn.addEventListener('click', diagOpen);
  // 零滚动直达：主界面顶栏与设置页头部常驻「诊断反馈」，设置页划不动也能直接上报手机端诊断
  const diagTopBtn = $('diagTopBtn');
  if (diagTopBtn) diagTopBtn.addEventListener('click', diagOpen);
  const diagQuickBtn = $('diagQuickBtn');
  if (diagQuickBtn) diagQuickBtn.addEventListener('click', diagOpen);
  const diagUploadBtn = $('diagUploadBtn');
  if (diagUploadBtn) diagUploadBtn.addEventListener('click', diagUpload);
  const diagCopyBtn = $('diagCopyBtn');
  if (diagCopyBtn) diagCopyBtn.addEventListener('click', diagCopy);
  const diagIssueBtn = $('diagIssueBtn');
  if (diagIssueBtn) diagIssueBtn.addEventListener('click', diagIssue);
  const connDiagBtn = $('connDiagBtn');
  if (connDiagBtn) connDiagBtn.addEventListener('click', connDiagOpen);
  const usbSetupBtn = $('usbSetupBtn');
  if (usbSetupBtn) usbSetupBtn.addEventListener('click', () => {
    if (window.PW && typeof window.PW.usbSetup === 'function') {
      try { window.PW.usbSetup(); } catch (e) { toast('切换失败：' + (e && e.message ? e.message : e)); }
    } else {
      toast('请在 Crystal Wheel App 内使用 USB 数据线连接');
    }
  });
  const connDiagRefreshBtn = $('connDiagRefreshBtn');
  if (connDiagRefreshBtn) connDiagRefreshBtn.addEventListener('click', connDiagRefresh);
  const connDiagCopyBtn = $('connDiagCopyBtn');
  if (connDiagCopyBtn) connDiagCopyBtn.addEventListener('click', async () => {
    try {
      await diagCopyText(connDiagText);
      const r = $('connDiagResult');
      if (r) r.textContent = '连接诊断已复制到剪贴板。';
      toast('连接诊断已复制');
    } catch (e) {
      const r = $('connDiagResult');
      if (r) r.textContent = '复制失败：' + (e && e.message ? e.message : e);
    }
  });
  const connDiagUploadBtn = $('connDiagUploadBtn');
  if (connDiagUploadBtn) connDiagUploadBtn.addEventListener('click', diagOpen);
  const updOpenBtn = $('updOpenBtn');
  if (updOpenBtn) updOpenBtn.addEventListener('click', () => {
    const url = $('updVer').dataset.url || 'https://github.com/Zrx66688/CrystalWheel/releases/latest';
    try { window.open(url, '_blank', 'noopener'); } catch (e) {}
  });

  const tutBtn = $('tutorialBtn');
  if (tutBtn) tutBtn.addEventListener('click', () => openTutorial(false));
  document.querySelectorAll('.tut-tab').forEach((b) => {
    b.addEventListener('click', () => tutGo(+b.dataset.step));
  });
  const tutPrev = $('tutPrev'), tutNext = $('tutNext');
  if (tutPrev) tutPrev.addEventListener('click', () => tutGo(tutStep - 1));
  if (tutNext) tutNext.addEventListener('click', () => {
    if (tutStep < TUT_STEPS - 1) tutGo(tutStep + 1);
    else closeSheets();           // 最后一步：关闭并记住已看过教程
  });

  const bindSlider = (id, key, after) => {
    $(id).addEventListener('input', (e) => {
      cfg[key] = +e.target.value;
      markCustom();
      saveCfg();
      if (after) after();
      syncSettingsUI();
    });
  };
  bindSlider('lock', 'lock', () => {
    wheelAngle = clamp(wheelAngle, -cfg.lock / 2, cfg.lock / 2);
  });
  bindSlider('deadzone', 'deadzone');
  bindSlider('curve', 'curve');
  bindSlider('pedalCurve', 'pedalCurve');

  $('autoCenter').addEventListener('change', (e) => {
    cfg.autoCenter = e.target.checked;
    if (cfg.autoCenter) { if (isTruckMode() && !wheelTouching && Math.abs(wheelAngle) > 0.01) startWheelReturn(performance.now()); }
    else { wheelRet = null; }
    saveCfg();
    syncSettingsUI();
  });
  // 方向盘松手回正速度：自动（按车速）/ 0.5s / 1s / 2s / 3s / 5s
  document.querySelectorAll('#wheelBackSeg button').forEach((b) => {
    b.addEventListener('click', () => {
      cfg.wheelBack = b.dataset.v === 'auto' ? 'auto' : (+b.dataset.v || 1);
      saveCfg();
      syncSettingsUI();
      restartWheelReturn();
      toast('方向盘回正速度：' + b.textContent);
    });
  });
  // 自动回正曲线：回正时间上下限 + 每个速度区间的回正秒数（仅卡车模式生效）
  const bindWbChange = (id, fn) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('change', () => {
      const cur = normalizeWheelBackAuto(cfg.wheelBackAuto);
      fn(cur, el.value);
      cfg.wheelBackAuto = normalizeWheelBackAuto(cur);
      saveCfg();
      syncSettingsUI();
      restartWheelReturn();
    });
  };
  bindWbChange('wbMinSec', (cur, v) => {
    cur.minSec = +clamp(+v || cur.minSec, 0.1, 10).toFixed(2);
    if (cur.maxSec < cur.minSec) cur.maxSec = cur.minSec;
  });
  bindWbChange('wbMaxSec', (cur, v) => {
    cur.maxSec = +clamp(+v || cur.maxSec, cur.minSec, 15).toFixed(2);
  });
  for (let i = 0; i < 3; i++) {
    [['wbFrom', 'from'], ['wbTo', 'to'], ['wbSec', 'sec']].forEach(([pre, field]) => {
      bindWbChange(pre + i, (cur, v) => {
        if (!cur.bands[i]) return;
        cur.bands[i][field] = Number(v);
      });
    });
  }

  // 可变转向比（全局设置，不随预设重置）
  $('varRatio').addEventListener('change', (e) => {
    cfg.varRatio = e.target.checked;
    saveCfg();
    syncSettingsUI();
  });
  $('varMax').addEventListener('input', (e) => {
    cfg.varMax = +e.target.value;
    saveCfg();
    syncSettingsUI();
  });

  // 陀螺仪视野 / 陀螺仪感应转向（互斥，全局设置，不随预设重置）
  $('gyroLook').addEventListener('change', (e) => {
    cfg.gyroLook = e.target.checked;
    if (cfg.gyroLook) { cfg.steerMode = 'wheel'; cfg.gyroSteer = false; }
    saveCfg();
    syncGyroLook();
    syncSettingsUI();
    toast(cfg.gyroLook ? '已开启陀螺仪视野（已关闭陀螺仪感应转向）' : '已关闭陀螺仪视野');
  });
  $('gyroSens').addEventListener('input', (e) => {
    cfg.gyroSens = +e.target.value;
    saveCfg();
    syncSettingsUI();
  });
  $('steerMode').addEventListener('change', (e) => {
    cfg.steerMode = e.target.value === 'gyro' ? 'gyro' : 'wheel';
    cfg.gyroSteer = cfg.steerMode === 'gyro';
    if (cfg.gyroSteer) cfg.gyroLook = false;
    saveCfg();
    syncGyroLook();
    syncSettingsUI();
    toast(cfg.gyroSteer ? '已切换陀螺仪感应转向（已关闭陀螺仪视野）· 请点校准回正' : '已切换虚拟方向盘转向');
  });
  $('gyroSteerSens').addEventListener('input', (e) => {
    cfg.gyroSteerSens = +e.target.value;
    saveCfg();
    syncSettingsUI();
  });
  $('brakePos').addEventListener('input', (e) => {
    cfg.brakeX = +e.target.value;
    saveCfg();
    syncPedalOffsets();
  });
  $('thrPos').addEventListener('input', (e) => {
    cfg.thrX = +e.target.value;
    saveCfg();
    syncPedalOffsets();
  });
  const pedalPosBtn = $('pedalPosBtn');
  if (pedalPosBtn) pedalPosBtn.addEventListener('click', enterPedalEdit);
  const pedalEditDone = $('pedalEditDoneBtn');
  if (pedalEditDone) pedalEditDone.addEventListener('click', exitPedalEdit);
  document.querySelectorAll('.gyro-cal').forEach((b) => {
    b.addEventListener('click', calibrateGyro);
  });

  // 视野操控设置
  const bindLook = (id, key, fmt) => {
    $(id).addEventListener('input', (e) => {
      cfg[key] = +e.target.value;
      saveCfg();
      syncSettingsUI();
    });
  };
  bindLook('lookSens', 'lookSens');
  // 松手回正速度：0.5s / 1s / 2s / 3s / 5s
  document.querySelectorAll('#lookBackSeg button').forEach((b) => {
    b.addEventListener('click', () => {
      cfg.lookBack = +b.dataset.v || 1;
      saveCfg();
      syncSettingsUI();
      toast('视野松手回正速度：' + b.textContent);
    });
  });
  $('lookFlipX').addEventListener('change', (e) => {
    cfg.lookFlipX = e.target.checked;
    saveCfg();
    send(true);
  });
  $('lookFlipY').addEventListener('change', (e) => {
    cfg.lookFlipY = e.target.checked;
    saveCfg();
    send(true);
  });

  // 界面配色：取色器自定义主色 / 辅色
  const bindPick = (id, key) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('input', (e) => {
      cfg[key] = String(e.target.value || '').toLowerCase();
      cfg.theme = 'custom';
      saveCfg();
      applyTheme();
      updateThemeUI();
    });
  };
  bindPick('accentPick', 'accent');
  bindPick('accent2Pick', 'accent2');

  // 自定义背景：主题 / 纯色 / 本机图片，以及背景、界面透明度
  const bgSeg = $('bgModeSeg');
  if (bgSeg) {
    bgSeg.querySelectorAll('button').forEach((b) => {
      b.addEventListener('click', () => {
        const mode = b.getAttribute('data-bg');
        if (mode === 'image' && !bgImageData) {
          cfg.bgMode = 'image';
          saveCfg();
          applyBackground();
          syncBgSettingsUI();
          const fi = $('bgFile');
          if (fi) { try { fi.value = ''; } catch (_) {} fi.click(); }
          toast('请选择一张背景图片');
          return;
        }
        cfg.bgMode = mode;
        saveCfg();
        applyBackground();
        syncBgSettingsUI();
      });
    });
  }
  const bgColorPick = $('bgColorPick');
  if (bgColorPick) {
    bgColorPick.addEventListener('input', (e) => {
      const v = String(e.target.value || '').toLowerCase();
      if (!HEX_RE.test(v)) return;
      cfg.bgColor = v;
      cfg.bgMode = 'color';
      saveCfg();
      applyBackground();
      syncBgSettingsUI();
    });
  }
  const bgPickBtn = $('bgPickBtn'), bgFile = $('bgFile');
  if (bgPickBtn && bgFile) {
    bgPickBtn.addEventListener('click', () => {
      try { bgFile.value = ''; } catch (_) {}
      bgFile.click();
    });
  }
  if (bgFile) {
    bgFile.addEventListener('change', () => {
      const f = bgFile.files && bgFile.files[0];
      if (f) pickBgFile(f);
      try { bgFile.value = ''; } catch (_) {}
    });
  }
  const bgClearBtn = $('bgClearBtn');
  if (bgClearBtn) {
    bgClearBtn.addEventListener('click', () => {
      if (saveBgImageData('', '')) {
        applyBackground();
        toast('已移除背景图片');
      }
    });
  }
  const bindBgOpacity = (id, key, valId, min) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('input', (e) => {
      const pct = clamp(+e.target.value || 0, min, 100);
      cfg[key] = pct / 100;
      const v = $(valId);
      if (v) v.textContent = String(Math.round(pct));
      applyBackground();
    });
    el.addEventListener('change', (e) => {
      const pct = clamp(+e.target.value || 0, min, 100);
      cfg[key] = pct / 100;
      const v = $(valId);
      if (v) v.textContent = String(Math.round(pct));
      applyBackground();
      saveCfg();
    });
  };
  bindBgOpacity('bgOpacity', 'bgOpacity', 'bgOpacityVal', 0);
  bindBgOpacity('uiOpacity', 'uiOpacity', 'uiOpacityVal', 30);

  $('resetCfg').addEventListener('click', () => {
    askConfirm('恢复默认设置？',
      '所有手感设置、界面布局、背景与透明度都会恢复默认，自定义背景图片也会清除（配对码保留）。',
      '确认重置', doResetCfg);
  });
  function doResetCfg() {
    cfg = defaultCfg();
    wheelAngle = 0;
    wheelRet = null;
    gear = 'N'; gearManualUntil = 0; syncGearUI(false);
    lookX = 0; lookY = 0; lookRet = null;
    gyroLookX = gyroLookY = 0; gyroSteerVal = 0;
    syncGyroLook();
    activeKeys.clear();
    try { localStorage.removeItem(BG_IMG_KEY); } catch (_) {}
    bgImageData = '';
    applyTheme();
    applyBackground();
    saveCfg();
    applyUiLayout();
    if (uiEdit) { rebuildUiTargetOptions(); syncUiFine(); }
    syncSettingsUI();
    syncKeymap();
    renderKeymapSheet();
    updateLookKnob(true);
    send(true);
    toast('已恢复默认设置');
  }
  $('centerBtn').addEventListener('click', centerWheel);

  // 仅在原生 App 内显示：断开当前电脑，回到配对页重新搜索
  const pairAgain = $('pairAgain');
  if (pairAgain && window.PW) {
    pairAgain.classList.remove('hidden');
    pairAgain.addEventListener('click', () => {
      closeSheets();
      if (window.PW.reset) window.PW.reset();
    });
  }
}

/* ================= 进入应用 ================= */
function enterApp() {
  $('app').classList.remove('hidden');
  syncPedalOffsets();
  connect();
  running = true;
  syncGyroLook();
  requestAnimationFrame((t) => {
    lastFrame = t;
    frame(t);
  });
}

/* ================= 启动 ================= */
function boot() {
  if (!pair) {
    $('needPair').classList.remove('hidden');
    return;
  }
  if (cfgMigrated) saveCfg();       // 旧配置迁移结果落盘，避免下次再读旧挡位
  applyTheme();
  applyBackground();
  initConfirmDialog();
  buildGauge();
  buildWheel();
  buildPresets();
  buildThemes();
  bindSettings();
  setupSafeSliders();
  setupWheel();
  setupLook();
  setupPedal($('brake'), (v) => { brake = v; });
  setupPedal($('throttle'), (v) => { throttle = v; });
  setupPedalEdit();
  setupGear();
  setupActions();
  syncSettingsUI();
  updateKeySummary();
  renderTelemetry();
  enterApp();
  // 自动读取欧卡2 档案按键：首次默认配置直接套用，已有自定义则只在设置页提示一键同步
  setTimeout(autoSyncGameKeys, 350);
  // 首次下载安装 / 首次进入：自动弹出使用教程（关掉后记住，不再打扰）
  if (!tutorialSeen()) {
    setTimeout(() => { if (!tutorialOpen) openTutorial(true); }, 280);
  }
}

let resizeTimer = null;
window.addEventListener('resize', () => {
  ui.bH = ui.tH = 0;
  syncPedalOffsets();
  applyUiLayout();
  if (uiEdit) syncUiFine();
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(applyResponsiveActions, 60);
});
window.addEventListener('orientationchange', () => { applyUiLayout(); if (uiEdit) syncUiFine(); setTimeout(applyResponsiveActions, 120); });

boot();
})();
