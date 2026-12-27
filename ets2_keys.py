# -*- coding: utf-8 -*-
r"""从欧卡2 档案 controls.sii 自动读取游戏按键，映射到 Crystal Wheel 的动作键位。

ETS2 的按键绑定保存在「文档\Euro Truck Simulator 2\steam_profiles\<ID>\controls.sii」，
格式为 SII 文本：config_lines[N]: "mix <game_action> `keyboard.xxx?0 | ...`"。
本模块只做只读解析，不修改游戏档案；解析结果供手机端一键同步，省去手动对照键位。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# ETS2 keyboard.<name> -> 本项目 KEY_DEFS 的 keyId（与 web/app.js 保持一致）
SII_KEY_TO_DEFS: dict[str, str] = {
    **{c: "Key" + c.upper() for c in "abcdefghijklmnopqrstuvwxyz"},
    **{"key" + str(i): "Digit" + str(i) for i in range(10)},
    **{"num" + str(i): "Numpad" + str(i) for i in range(10)},
    "space": "Space", "enter": "Enter", "esc": "Escape", "tab": "Tab",
    "backspace": "Backspace", "del": "Delete", "ins": "Insert",
    "home": "Home", "end": "End", "pgup": "PageUp", "pgdn": "PageDown",
    "caps": "CapsLock", "scrollock": "ScrollLock", "numlock": "NumLock",
    "uarrow": "ArrowUp", "darrow": "ArrowDown", "larrow": "ArrowLeft", "rarrow": "ArrowRight",
    **{"f" + str(i): "F" + str(i) for i in range(1, 13)},
    "lshift": "ShiftLeft", "rshift": "ShiftRight",
    "lctrl": "ControlLeft", "rctrl": "ControlRight",
    "lalt": "AltLeft", "ralt": "AltRight",
    "lcmd": "MetaLeft", "rcmd": "MetaRight",
    "minus": "Minus", "equal": "Equal",
    "lbracket": "BracketLeft", "rbracket": "BracketRight",
    "semicolon": "Semicolon", "apostrophe": "Quote", "grave": "Backquote",
    "backslash": "Backslash", "comma": "Comma", "period": "Period", "slash": "Slash",
    "numplus": "NumpadAdd", "numminus": "NumpadSubtract",
    "nummultiply": "NumpadMultiply", "numdivide": "NumpadDivide",
    "numperiod": "NumpadDecimal", "numenter": "NumpadEnter",
}

# ETS2 mix 名 -> 本项目动作 id
ETS2_ACTION_MAP: dict[str, str] = {
    "flasher4way": "hazard",
    "wipers": "wipers",
    "horn": "horn",
    "parkingbrake": "parking",
    "camcycle": "camera",
    "light": "headlight",
    "lighthorn": "flash",
    "beacon": "beacon",
    "laneassist": "lanekeep",
    "cruiectrl": "acc",
    "cruiectrlinc": "cruiseup",
    "cruiectrldec": "cruisedown",
    "gearup": "gearup",
    "geardown": "geardown",
    "attach": "trailer",
    "activate": "interact",
    "engine": "engine",
    "navmap": "map",
    "airhorn": "airhorn",
    "diflock": "diff",
    "liftaxle": "axle",
    "display": "dashinfo",
    "lblinker": "lb",
    "rblinker": "rb",
}

# 左右转向灯默认仍走虚拟手柄 LB / RB（ETS2 中 joy.b5 / joy.b6）
TURN_PAD_DEFAULT = {"lb": "PAD_LB", "rb": "PAD_RB"}
PAD_JOY_BITS = {"lb": "joy.b5", "rb": "joy.b6"}

_LINE_RE = re.compile(r'^\s*config_lines\[\d+\]:\s*"mix\s+(\S+)\s+`([^`]*)`"\s*$')
# 不同键盘布局 / 地区设置下后缀可能是 ?0 / ?1 / ?2，也有不带后缀的写法
_SIMPLE_KEY_RE = re.compile(r"^keyboard\.([a-z0-9]+)(?:\?\d)?$")


def _documents_dirs() -> list[Path]:
    r"""含 Windows「文档」重定向（注册表 User Shell Folders\Personal）与其他常见位置。"""
    out: list[Path] = []
    seen: set[str] = set()

    def add(p: Path | None) -> None:
        if p is None:
            return
        try:
            p = Path(os.path.expandvars(str(p))).resolve()
        except Exception:
            return
        key = str(p).lower()
        if key not in seen and p.is_dir():
            seen.add(key)
            out.append(p)

    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, "Personal")
            add(Path(val))
    except Exception:
        pass
    add(Path.home() / "Documents")
    add(Path(os.environ.get("USERPROFILE", "")) / "Documents")
    return out


def find_controls_sii() -> Path | None:
    """返回最近活跃的 controls.sii；优先非 .bak 档案，其次按修改时间取最新。"""
    cands: list[tuple[float, int, Path]] = []
    for doc in _documents_dirs():
        base = doc / "Euro Truck Simulator 2"
        for parent in ("steam_profiles", "profiles"):
            root = base / parent
            if not root.is_dir():
                continue
            for f in root.glob("*/controls.sii"):
                if not f.is_file():
                    continue
                stale = 1 if ".bak" in parent.lower() or ".bak" in str(f.parent.name).lower() else 0
                try:
                    mt = f.stat().st_mtime
                except OSError:
                    mt = 0.0
                cands.append((mt, stale, f))
    if not cands:
        return None
    cands.sort(key=lambda x: (-x[1], -x[0]))
    return cands[0][2]


def _parse(path: str | Path) -> tuple[dict[str, list[str]], dict[str, str]]:
    keys: dict[str, list[str]] = {}
    exprs: dict[str, str] = {}
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        m = _LINE_RE.match(line)
        if not m:
            continue
        action, expr = m.group(1), m.group(2)
        if action not in ETS2_ACTION_MAP:
            continue
        exprs[action] = expr
        for branch in expr.split("|"):
            branch = branch.strip()
            # 跳过 modifier(...) / 组合键 / semantical / 设备轴等复杂表达式
            if "(" in branch or "&" in branch:
                continue
            km = _SIMPLE_KEY_RE.match(branch)
            if not km:
                continue
            kid = SII_KEY_TO_DEFS.get(km.group(1))
            if kid and kid not in keys.setdefault(action, []):
                keys[action].append(kid)
    return keys, exprs


def parse_controls_sii(path: str | Path) -> dict[str, list[str]]:
    """解析 controls.sii，返回 {ets2_mix_name: [keyId, ...]}（仅简单无修饰键绑定）。"""
    return _parse(path)[0]


def read_game_keymap(default_keymap: dict[str, str]) -> dict:
    """读取游戏档案并生成推荐映射；只返回与默认不同的项或受支持的项。

    返回 {"ok", "file", "map", "count", "diff"}：
      map  = 可直接覆盖手机端 keymap 的完整动作映射（含 lb/rb 手柄默认值）
      diff = {action: [当前默认, 档案值]}，仅含与默认不同的动作
    """
    path = find_controls_sii()
    if path is None:
        return {"ok": False, "file": "", "map": {}, "count": 0, "diff": {},
                "reason": "未找到欧卡2 档案 controls.sii"}
    raw, exprs = _parse(path)
    out: dict[str, str] = {}
    used: set[str] = set()

    # 优先处理转向灯：手柄 LB/RB 仍在（joy.b5 / joy.b6）或无键盘绑定时保持手柄默认
    for act in ("lb", "rb"):
        game = "lblinker" if act == "lb" else "rblinker"
        cand = raw.get(game, [])
        if PAD_JOY_BITS[act] in exprs.get(game, ""):
            out[act] = TURN_PAD_DEFAULT[act]
        elif cand:
            out[act] = cand[0]
            used.add(cand[0])
        else:
            out[act] = TURN_PAD_DEFAULT[act]

    for game, act in ETS2_ACTION_MAP.items():
        if act in ("lb", "rb"):
            continue
        cand = raw.get(game, [])
        if not cand:
            continue
        default = default_keymap.get(act)
        # 多键绑定时优先选与本项目默认一致的键（如 gearup 的 rshift），其次修饰键，最后第一个空闲键
        ordered = ([default] if default in cand else []) + [k for k in cand if k != default]
        if act in ("gearup", "geardown"):
            mods = [k for k in ordered if k.startswith(("Shift", "Control"))]
            ordered = mods + [k for k in ordered if k not in mods]
        pick = next((k for k in ordered if k not in used), None)
        if pick:
            out[act] = pick
            used.add(pick)

    diff = {a: [default_keymap.get(a, ""), k] for a, k in out.items()
            if a in default_keymap and default_keymap.get(a) != k}
    return {
        "ok": True,
        "file": str(path),
        "profile": path.parent.name,
        "map": out,
        "count": len(out),
        "diff": diff,
    }
