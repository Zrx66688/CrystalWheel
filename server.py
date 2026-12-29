# -*- coding: utf-8 -*-
"""
Crystal Wheel · 掌舵 —— 手机变电脑游戏方向盘（电脑端服务）

原理：
  手机浏览器 / App（HTTPS 页面）提供左下角虚拟方向盘转向 + 右下角线性踏板，
  通过局域网 WebSocket 把归一化的转向/油门/刹车/按键发给本程序；本程序用
  ViGEmBus 虚拟 Xbox 360 手柄（XInput）输出给游戏（欧卡2 等）。

用法：
  python server.py                 # 启动服务并自动打开电脑端面板
  python server.py --no-open       # 不自动打开面板
  python server.py --port 8443 --panel-port 8080
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import ctypes
import datetime as dt
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from ctypes import wintypes
from pathlib import Path

from aiohttp import WSMsgType, web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import qrcode

try:
    import update_check
except ImportError:  # pragma: no cover - 仅当独立拷贝缺少模块时
    update_check = None

try:
    import ets2_keys
except ImportError:  # pragma: no cover - 仅当独立拷贝缺少模块时
    ets2_keys = None

try:
    import diagnostics
except ImportError:  # pragma: no cover - 仅当独立拷贝缺少模块时
    diagnostics = None

try:
    import usb_link
except ImportError:  # pragma: no cover - 仅当独立拷贝缺少模块时
    usb_link = None

# 关键事件环形缓存：仅用于用户主动请求的诊断报告，不参与正常运行
DIAG_EVENTS: deque[str] = deque(maxlen=80)
_DIAG_EVENT_KEYS = ("FATAL", "失败", "异常", "恢复", "已连接", "已断开", "启动", "ViGEmBus", "遥测", "按键映射")

APP_NAME = "Crystal Wheel"
OLD_APP_NAMES = ("Phonewheel", "PocketWheel")
FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"


def _data_dir() -> Path:
    """数据目录：%LOCALAPPDATA%/Crystal Wheel；首次运行自动从旧版 Phonewheel / PocketWheel 迁移配对码与证书。"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    d = Path(base) / APP_NAME
    try:
        if not d.exists():
            import shutil
            for old_name in OLD_APP_NAMES:
                old = Path(base) / old_name
                if not old.is_dir():
                    continue
                d.mkdir(parents=True, exist_ok=True)
                for name in ("pair.txt", "ets2_autoswitch.json"):
                    try:
                        if (old / name).is_file() and not (d / name).exists():
                            shutil.copy2(old / name, d / name)
                    except Exception:
                        pass
                try:
                    if (old / "certs").is_dir() and not (d / "certs").exists():
                        shutil.copytree(old / "certs", d / "certs")
                except Exception:
                    pass
                break
    except Exception:
        pass
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


DATA_DIR = _data_dir()
CERT_DIR = DATA_DIR / "certs"
LOG_FILE = DATA_DIR / (APP_NAME + ".log")
PAIR_FILE = DATA_DIR / "pair.txt"
DISCOVERY_PORT = 47777  # 手机 App 局域网自动发现端口（UDP）
DISCOVERY_PROBE = "CRYSTALWHEEL_DISCOVER"
# 兼容旧版手机 App 的局域网发现探测（仅用于协议过渡，界面不再显示旧名称）
DISCOVERY_PROBE_OLD = "PHONEWHEEL_DISCOVER"
DISCOVERY_PROBE_LEGACY = "POCKETWHEEL_DISCOVER"


def load_or_create_pair(override: str = "") -> str:
    """配对码固定保存：重启电脑端后手机 App 无需重新配对。"""
    if override:
        pair = override.strip().upper()[:12]
        try:
            PAIR_FILE.write_text(pair, encoding="utf-8")
        except Exception:
            pass
        return pair
    try:
        p = PAIR_FILE.read_text(encoding="utf-8").strip().upper()
        if 4 <= len(p) <= 12 and p.isalnum():
            return p
    except Exception:
        pass
    pair = secrets.token_hex(3).upper()
    try:
        PAIR_FILE.write_text(pair, encoding="utf-8")
    except Exception:
        pass
    return pair


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    try:
        if any(k in msg for k in _DIAG_EVENT_KEYS):
            DIAG_EVENTS.append(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"[:400])
    except Exception:
        pass
    try:
        if not FROZEN:
            print(line, flush=True)
    except Exception:
        pass
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d')} {line}\n")
    except Exception:
        pass


def out(line: str = "") -> None:
    """启动信息输出：源码运行时打印到控制台，exe 无控制台时写入日志文件。"""
    try:
        if not FROZEN:
            print(line, flush=True)
    except Exception:
        pass
    if FROZEN:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass


UI_MODE = False       # True：由 desktop_ui.py 的原生窗口承载界面
FATAL_MSG = ""        # 最近一次致命错误信息（供原生窗口展示）


def fatal(msg: str) -> None:
    global FATAL_MSG
    FATAL_MSG = msg
    log("FATAL: " + msg)
    if UI_MODE:
        raise SystemExit(1)
    try:
        if FROZEN:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, APP_NAME, 0x10)
        else:
            print(msg, flush=True)
    except Exception:
        pass
    raise SystemExit(1)


# vgamepad 在 import 阶段就会创建全局 VBUS 并连接 ViGEmBus 驱动；
# 若此刻驱动尚未就绪（开机/休眠唤醒/驱动瞬断），import 本身就会抛错。
# 因此延迟导入 + 自愈重试，不在模块加载时直接 fatal 退出。
vg = None
BTN_NAMES = ["a", "b", "x", "y", "lb", "rb", "ls", "rs", "up", "down", "left", "right", "start", "back"]
# XUSB_BUTTON 位掩码（XInput 标准值，提前写死以免模块加载时依赖 vgamepad 初始化）
BTN_MAP: dict[str, int] = {
    "a": 4096, "b": 8192, "x": 16384, "y": 32768,
    "lb": 256, "rb": 512, "ls": 64, "rs": 128,
    "up": 1, "down": 2, "left": 4, "right": 8,
    "start": 16, "back": 32,
}


def _populate_btn_map(mod) -> None:
    global BTN_MAP
    X = mod.XUSB_BUTTON
    BTN_MAP = {
        "a": X.XUSB_GAMEPAD_A, "b": X.XUSB_GAMEPAD_B,
        "x": X.XUSB_GAMEPAD_X, "y": X.XUSB_GAMEPAD_Y,
        "lb": X.XUSB_GAMEPAD_LEFT_SHOULDER, "rb": X.XUSB_GAMEPAD_RIGHT_SHOULDER,
        "ls": X.XUSB_GAMEPAD_LEFT_THUMB, "rs": X.XUSB_GAMEPAD_RIGHT_THUMB,
        "up": X.XUSB_GAMEPAD_DPAD_UP, "down": X.XUSB_GAMEPAD_DPAD_DOWN,
        "left": X.XUSB_GAMEPAD_DPAD_LEFT, "right": X.XUSB_GAMEPAD_DPAD_RIGHT,
        "start": X.XUSB_GAMEPAD_START, "back": X.XUSB_GAMEPAD_BACK,
    }


def _load_vgamepad(force: bool = False):
    """加载 vgamepad；force=True 时清掉模块缓存重新加载（修复 import 阶段失败的 VBUS）。"""
    global vg
    if force:
        for name in list(sys.modules):
            if name == "vgamepad" or name.startswith("vgamepad."):
                sys.modules.pop(name, None)
        vg = None
    if vg is None:
        import vgamepad as _vg
        _populate_btn_map(_vg)
        vg = _vg
    return vg


# ---------------- ViGEmBus 驱动自愈 ----------------
_SC_MANAGER_CONNECT = 0x0001
_SERVICE_QUERY_STATUS = 0x0080
_SERVICE_START = 0x0010
_SERVICE_STOP = 0x0020
_SERVICE_RUNNING = 4
_SERVICE_STOPPED = 1
_SERVICE_START_PENDING = 2
_SERVICE_STOP_PENDING = 3


class _SERVICE_STATUS(ctypes.Structure):
    _fields_ = [("dwServiceType", wintypes.DWORD),
                ("dwCurrentState", wintypes.DWORD),
                ("dwControlsAccepted", wintypes.DWORD),
                ("dwWin32ExitCode", wintypes.DWORD),
                ("dwServiceSpecificExitCode", wintypes.DWORD),
                ("dwCheckPoint", wintypes.DWORD),
                ("dwWaitHint", wintypes.DWORD)]


def _vigem_service_query() -> tuple[str, int, bool]:
    """返回 (状态, Win32 错误码, 是否可控制服务)；只读查询无需管理员权限。"""
    try:
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        adv.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        adv.OpenSCManagerW.restype = wintypes.HANDLE
        adv.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
        adv.OpenServiceW.restype = wintypes.HANDLE
        adv.QueryServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(_SERVICE_STATUS)]
        adv.QueryServiceStatus.restype = wintypes.BOOL
        adv.CloseServiceHandle.argtypes = [wintypes.HANDLE]
        mgr = adv.OpenSCManagerW(None, None, _SC_MANAGER_CONNECT)
        if not mgr:
            return ("UNKNOWN", ctypes.get_last_error(), False)
        try:
            access = _SERVICE_QUERY_STATUS | _SERVICE_START | _SERVICE_STOP
            svc = adv.OpenServiceW(mgr, "ViGEmBus", access)
            can_ctl = bool(svc)
            if not svc:
                can_ctl = False
                svc = adv.OpenServiceW(mgr, "ViGEmBus", _SERVICE_QUERY_STATUS)
            if not svc:
                return ("NOT_INSTALLED", ctypes.get_last_error(), False)
            try:
                st = _SERVICE_STATUS()
                if adv.QueryServiceStatus(svc, ctypes.byref(st)):
                    name = {_SERVICE_RUNNING: "RUNNING", _SERVICE_STOPPED: "STOPPED",
                            _SERVICE_START_PENDING: "START_PENDING",
                            _SERVICE_STOP_PENDING: "STOP_PENDING"}.get(st.dwCurrentState, "OTHER")
                    return (name, 0, can_ctl)
                return ("UNKNOWN", ctypes.get_last_error(), False)
            finally:
                adv.CloseServiceHandle(svc)
        finally:
            adv.CloseServiceHandle(mgr)
    except Exception as exc:
        log("查询 ViGEmBus 服务状态失败: %r" % (exc,))
        return ("UNKNOWN", 0, False)


def _vigem_service_action(start: bool) -> bool:
    """启动或重启 ViGEmBus 驱动服务；无管理员权限时返回 False。"""
    try:
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        adv.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        adv.OpenSCManagerW.restype = wintypes.HANDLE
        adv.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
        adv.OpenServiceW.restype = wintypes.HANDLE
        adv.StartServiceW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]
        adv.StartServiceW.restype = wintypes.BOOL
        adv.ControlService.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(_SERVICE_STATUS)]
        adv.ControlService.restype = wintypes.BOOL
        adv.CloseServiceHandle.argtypes = [wintypes.HANDLE]
        mgr = adv.OpenSCManagerW(None, None, _SC_MANAGER_CONNECT)
        if not mgr:
            return False
        try:
            svc = adv.OpenServiceW(mgr, "ViGEmBus", _SERVICE_START | _SERVICE_STOP | _SERVICE_QUERY_STATUS)
            if not svc:
                return False
            try:
                if start:
                    return bool(adv.StartServiceW(svc, 0, None))
                st = _SERVICE_STATUS()
                adv.ControlService(svc, 1, ctypes.byref(st))  # SERVICE_CONTROL_STOP
                time.sleep(0.35)
                return bool(adv.StartServiceW(svc, 0, None))
            finally:
                adv.CloseServiceHandle(svc)
        finally:
            adv.CloseServiceHandle(mgr)
    except Exception as exc:
        log("操作 ViGEmBus 服务失败: %r" % (exc,))
        return False


def _reset_vgamepad_vbus() -> None:
    """重建 vgamepad 全局 VBUS，修复 import 阶段或休眠唤醒后残留的断连句柄。

    不手动调用 vigem_disconnect / vigem_free：VBus.__del__ 会正常释放，
    手动释放会导致析构时二次释放 C++ 句柄并崩溃。
    """
    import vgamepad.win.virtual_gamepad as vvp
    vvp.VBUS = vvp.VBus()


def ensure_vigem_ready(attempts: int = 8, delay: float = 0.35):
    """自愈 ViGEmBus 并返回一个可用的 VX360Gamepad；失败返回 (None, 诊断信息)。"""
    last = "未知错误"
    state = "UNKNOWN"
    for i in range(attempts):
        state, winerr, can_ctl = _vigem_service_query()
        if state == "NOT_INSTALLED":
            return None, "未检测到 ViGEmBus 驱动服务（可能尚未安装）"
        if state not in ("RUNNING", "START_PENDING") and winerr != 5:
            ok = _vigem_service_action(True)
            log("ViGEmBus 服务状态 %s，尝试启动: %s" % (state, "成功" if ok else "失败或未授权"))
            time.sleep(0.25)
        try:
            _load_vgamepad(force=(i > 0))
            _reset_vgamepad_vbus()
            pad = vg.VX360Gamepad()
            if i > 0:
                log("ViGEmBus 在第 %d 次重试后恢复连接" % (i + 1))
            return pad, ""
        except Exception as exc:
            last = repr(exc)
            log("ViGEmBus 连接失败（%d/%d，服务状态 %s）: %s" % (i + 1, attempts, state, last))
            if state == "RUNNING" and can_ctl and i in (2, 5):
                ok = _vigem_service_action(False)
                log("尝试重启 ViGEmBus 服务: %s" % ("成功" if ok else "失败或未授权"))
            time.sleep(delay)
    return None, "%s（服务状态 %s）" % (last, state)


def cleanup_stale_instances() -> int:
    """结束同一路径残留的旧 exe 实例，避免端口与虚拟手柄被假死进程占用。"""
    if not FROZEN:
        return 0
    killed = 0
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

        k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                   wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]

        snap = k32.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
        if snap == -1:
            return 0
        try:
            me = os.getpid()
            target = os.path.normcase(os.path.abspath(sys.executable))
            # PyInstaller 单文件 exe 会派生父子两个同路径进程；必须排除整条进程树，
            # 否则会把本次启动的父引导进程误杀，导致外层进程提前退出。
            parents: dict[int, int] = {}
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = k32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                parents[entry.th32ProcessID] = entry.th32ParentProcessID
                ok = k32.Process32NextW(snap, ctypes.byref(entry))
            family = {me}
            cur = me
            for _ in range(8):
                cur = parents.get(cur, 0)
                if not cur or cur in family:
                    break
                family.add(cur)
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = k32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                pid = entry.th32ProcessID
                if (pid not in family and entry.th32ParentProcessID not in family
                        and str(entry.szExeFile).lower() == "crystalwheel.exe"):
                    h = k32.OpenProcess(0x1000 | 0x0001, False, pid)  # QUERY_LIMITED_INFORMATION | TERMINATE
                    if h:
                        try:
                            buf = ctypes.create_unicode_buffer(32768)
                            size = wintypes.DWORD(len(buf))
                            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                                # 用户可能把新版下载到别的目录运行；只要不是本进程树，
                                # 所有 CrystalWheel.exe 都视为残留实例，避免旧进程占着
                                # UDP 47777 / HTTPS 端口导致手机自动发现失败。
                                if k32.TerminateProcess(h, 0):
                                    killed += 1
                                    log("已清理残留旧实例 pid=%d path=%s" % (pid, buf.value))
                        finally:
                            k32.CloseHandle(h)
                ok = k32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            k32.CloseHandle(snap)
    except Exception as exc:
        log("清理残留实例失败: %r" % (exc,))
    return killed
# 手机端只允许虚拟手柄按下 LB / RB（左/右转向灯）。
# 欧卡2 默认手柄布局里 X = 视角放大（放大舱内视角）、B = 仪表盘、A/Y/十字键也各有用途，
# 这里在服务端白名单拦截，任何前端缓存或旧版页面都发不出 X 等按键，避免误触视角放大。
PAD_SAFE_BTNS = {"lb", "rb"}
# 左右转向灯可设置为虚拟手柄 LB/RB（默认）或任意键盘按键
PAD_KEY_IDS = {"PAD_LB", "PAD_RB"}

# ---------------- 键盘快捷键注入（默认欧卡2 键位，可被手机端按键映射覆盖） ----------------
# 虚拟手柄只保留 LB / RB（左/右转向灯）与转向、油门、刹车；其余功能走键盘扫描码注入：
# 欧卡2 默认手柄布局里 X = 放大舱内视角、B = 仪表盘模式、十字键 = 视角/地图，
# 直接用手柄按钮会误触视角或界面，所以功能键都走键盘（手机端可在「设置 → 按键映射」改成任意键）。
_LETTER_SCAN = {
    "Q": 0x10, "W": 0x11, "E": 0x12, "R": 0x13, "T": 0x14, "Y": 0x15, "U": 0x16, "I": 0x17,
    "O": 0x18, "P": 0x19, "A": 0x1E, "S": 0x1F, "D": 0x20, "F": 0x21, "G": 0x22, "H": 0x23,
    "J": 0x24, "K": 0x25, "L": 0x26, "Z": 0x2C, "X": 0x2D, "C": 0x2E, "V": 0x2F, "B": 0x30,
    "N": 0x31, "M": 0x32,
}
# keyId -> (扫描码, 是否扩展键)
KEY_DEFS: dict[str, tuple[int, bool]] = {
    "Escape": (0x01, False), "Tab": (0x0F, False), "Enter": (0x1C, False), "Backspace": (0x0E, False),
    "Space": (0x39, False), "CapsLock": (0x3A, False),
    "PageUp": (0x49, True), "PageDown": (0x51, True), "Home": (0x47, True), "End": (0x4F, True),
    "Insert": (0x52, True), "Delete": (0x53, True),
    "ArrowUp": (0x48, True), "ArrowDown": (0x50, True), "ArrowLeft": (0x4B, True), "ArrowRight": (0x4D, True),
    "Digit1": (0x02, False), "Digit2": (0x03, False), "Digit3": (0x04, False), "Digit4": (0x05, False),
    "Digit5": (0x06, False), "Digit6": (0x07, False), "Digit7": (0x08, False), "Digit8": (0x09, False),
    "Digit9": (0x0A, False), "Digit0": (0x0B, False),
    "Minus": (0x0C, False), "Equal": (0x0D, False),
    "BracketLeft": (0x1A, False), "BracketRight": (0x1B, False),
    "Semicolon": (0x27, False), "Quote": (0x28, False), "Backquote": (0x29, False),
    "Backslash": (0x2B, False), "Comma": (0x33, False), "Period": (0x34, False), "Slash": (0x35, False),
    "F1": (0x3B, False), "F2": (0x3C, False), "F3": (0x3D, False), "F4": (0x3E, False),
    "F5": (0x3F, False), "F6": (0x40, False), "F7": (0x41, False), "F8": (0x42, False),
    "F9": (0x43, False), "F10": (0x44, False), "F11": (0x57, False), "F12": (0x58, False),
    "NumpadMultiply": (0x37, False), "NumpadSubtract": (0x4A, False), "NumpadAdd": (0x4E, False),
    "NumpadDecimal": (0x53, False), "NumpadDivide": (0x35, True), "NumpadEnter": (0x1C, True),
    "Numpad0": (0x52, False), "Numpad1": (0x4F, False), "Numpad2": (0x50, False),
    "Numpad3": (0x51, False), "Numpad4": (0x4B, False), "Numpad5": (0x4C, False),
    "Numpad6": (0x4D, False), "Numpad7": (0x47, False), "Numpad8": (0x48, False), "Numpad9": (0x49, False),
    "NumLock": (0x45, False), "ScrollLock": (0x46, False), "PrintScreen": (0x37, True),
    "ControlLeft": (0x1D, False), "ControlRight": (0x1D, True),
    "ShiftLeft": (0x2A, False), "ShiftRight": (0x36, False),
    "AltLeft": (0x38, False), "AltRight": (0x38, True),
    "MetaLeft": (0x5B, True), "MetaRight": (0x5C, True), "ContextMenu": (0x5D, True),
}
KEY_DEFS.update({f"Key{k}": (v, False) for k, v in _LETTER_SCAN.items()})

# 动作 id -> 默认按键（手机端「设置 → 按键映射」可整体覆盖；gearup / geardown 也可改）
DEFAULT_KEYMAP = {
    "lb": "PAD_LB", "rb": "PAD_RB",
    "hazard": "KeyF", "wipers": "KeyP", "horn": "KeyH", "parking": "Space", "camera": "Digit9",
    "gearup": "ShiftRight", "geardown": "ControlRight",
    "cruiseup": "PageUp", "cruisedown": "PageDown",
    "headlight": "KeyL", "flash": "KeyJ", "beacon": "KeyO", "lanekeep": "Numpad0", "acc": "KeyC",
}
KEY_SCAN = {a: KEY_DEFS[k][0] for a, k in DEFAULT_KEYMAP.items() if k in KEY_DEFS}
KEY_EXT = {a for a, k in DEFAULT_KEYMAP.items() if k in KEY_DEFS and KEY_DEFS[k][1]}
_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]{1,23}$")
_MAX_KEYMAP_ACTIONS = 48
# 换挡滑块挡位顺序（gear_loop 按当前挡位逐级升 / 降档）
GEAR_POS = {"R": 0, "N": 1, "D": 2}
# 手动换挡保护期（秒）：手机滑块拨动后，等待游戏实际换挡到位期间，
# 遥测不得把 gear / gear_target 拉回旧挡位（否则 N→D 会被瞬时拉回 N）。
# 比手机端 6000ms 保护期多留 2s 余量；遥测一旦到位立即提前解除。
GEAR_MANUAL_HOLD = 8.0


def clean_keymap(raw) -> dict[str, str]:
    """把手机端发来的按键映射洗成安全表：内置动作保留默认，未知/非法项丢弃。"""
    km = dict(DEFAULT_KEYMAP)
    if not isinstance(raw, dict):
        return km
    out: dict[str, str] = {}
    for action, key in raw.items():
        if len(out) >= _MAX_KEYMAP_ACTIONS:
            break
        if not isinstance(action, str) or not _ACTION_RE.match(action):
            continue
        if action.startswith("gear") and action not in ("gearup", "geardown"):
            continue
        if isinstance(key, str) and (key in KEY_DEFS or (action in PAD_SAFE_BTNS and key in PAD_KEY_IDS)):
            out[action] = key
    km.update(out)
    return km


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_SCANCODE = 0x0008
_KEYEVENTF_EXTENDEDKEY = 0x0001
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT


def send_key_scan(scan: int, up: bool, ext: bool = False) -> bool:
    """用 SendInput 注入一条键盘扫描码事件（游戏需在前台窗口）。"""
    flags = _KEYEVENTF_SCANCODE | (_KEYEVENTF_KEYUP if up else 0) | (_KEYEVENTF_EXTENDEDKEY if ext else 0)
    inp = _INPUT()
    inp.type = _INPUT_KEYBOARD
    inp.u.ki = _KEYBDINPUT(0, scan, flags, 0, 0)
    try:
        return bool(_user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))
    except Exception as exc:
        log("键盘注入失败: %r" % (exc,))
        return False


def send_action_key(action: str, down: bool, keymap: dict | None = None) -> None:
    kid = (keymap or DEFAULT_KEYMAP).get(action)
    d = KEY_DEFS.get(kid) if kid else None
    if not d:
        return
    send_key_scan(d[0], up=not down, ext=d[1])


def key_label(keymap: dict | None, action: str) -> str:
    kid = (keymap or DEFAULT_KEYMAP).get(action, "")
    return kid or "-"


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def num(v, default: float = 0.0) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if f == f else default  # NaN -> default


# ---------------- DirectInput 枚举：识别本程序虚拟手柄在游戏里的 GUID ----------------
_DI_MAX_PATH = 260


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    def fmt(self) -> str:
        d = self.Data4
        return "{%08X-%04X-%04X-%02X%02X-%02X%02X%02X%02X%02X%02X}" % (
            self.Data1, self.Data2, self.Data3, d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7])


class _DIDeviceInstanceW(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("guidInstance", _GUID), ("guidProduct", _GUID),
                ("dwDevType", wintypes.DWORD), ("tszInstanceName", wintypes.WCHAR * _DI_MAX_PATH),
                ("tszProductName", wintypes.WCHAR * _DI_MAX_PATH), ("guidFFDriver", _GUID),
                ("wUsagePage", wintypes.WORD), ("wUsage", wintypes.WORD)]


class _DIPROPHEADER(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("dwHeaderSize", wintypes.DWORD),
                ("dwObj", wintypes.DWORD), ("dwHow", wintypes.DWORD)]


class _DIPROPGUIDANDPATH(ctypes.Structure):
    _fields_ = [("diph", _DIPROPHEADER), ("guidClass", _GUID),
                ("wszPath", wintypes.WCHAR * _DI_MAX_PATH)]


_DIPROP_GUIDANDPATH = 12
_DI8DEVCLASS_GAMECTRL = 4
_DIEDFL_ATTACHEDONLY = 1


def di_enum_gamepads() -> list[dict]:
    """用 DirectInput 8 枚举当前在线的游戏控制器，返回 guid / product / name / path。"""
    dinput = ctypes.WinDLL("dinput8")
    k32 = ctypes.WinDLL("kernel32")
    k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    hinst = k32.GetModuleHandleW(None)
    iid = _GUID(0xBF798031, 0x483A, 0x4DA2,
                (ctypes.c_ubyte * 8)(0xAA, 0x99, 0x5D, 0x64, 0xED, 0x36, 0x97, 0x00))
    lpdi = ctypes.c_void_p()
    dinput.DirectInput8Create.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_GUID),
                                          ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    dinput.DirectInput8Create.restype = ctypes.c_long
    hr = dinput.DirectInput8Create(hinst, 0x0800, ctypes.byref(iid), ctypes.byref(lpdi), None)
    if hr != 0 or not lpdi.value:
        raise OSError("DirectInput8Create failed 0x%08X" % (hr & 0xFFFFFFFF))

    def vt(ptr):
        return ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents

    out: list[dict] = []
    CB = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(_DIDeviceInstanceW), ctypes.c_void_p)

    def _cb(pdi, _ref):
        di = pdi.contents
        out.append({"guid": di.guidInstance.fmt(), "product": di.guidProduct.fmt(),
                    "name": di.tszInstanceName, "pname": di.tszProductName,
                    "_guid": _GUID.from_buffer_copy(di.guidInstance)})
        return 1  # DIENUM_CONTINUE

    c_cb = CB(_cb)
    EnumProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint, CB,
                                   ctypes.c_void_p, ctypes.c_uint)
    hr = EnumProto(vt(lpdi)[4])(lpdi, _DI8DEVCLASS_GAMECTRL, c_cb, None, _DIEDFL_ATTACHEDONLY)
    if hr != 0:
        raise OSError("EnumDevices failed 0x%08X" % (hr & 0xFFFFFFFF))

    CreateProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID),
                                     ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
    GetPropProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint,
                                      ctypes.c_void_p, ctypes.c_uint)
    ReleaseProto = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
    for item in out:
        dev = ctypes.c_void_p()
        item["path"] = ""
        hr = CreateProto(vt(lpdi)[3])(lpdi, ctypes.byref(item["_guid"]), ctypes.byref(dev), None)
        if hr == 0 and dev.value:
            dvt = vt(dev)
            prop = _DIPROPGUIDANDPATH()
            prop.diph.dwSize = ctypes.sizeof(_DIPROPGUIDANDPATH)
            prop.diph.dwHeaderSize = ctypes.sizeof(_DIPROPHEADER)
            hr2 = GetPropProto(dvt[5])(dev, _DIPROP_GUIDANDPATH, ctypes.byref(prop), 0)
            if hr2 == 0:
                item["path"] = prop.wszPath
            ReleaseProto(dvt[2])(dev)
        item.pop("_guid", None)
    ReleaseProto(vt(lpdi)[2])(lpdi)
    return out


# 正在运行的头部追踪软件进程名（小写）。检测到任意一个时，CrystalWheel 不再借用
# TrackIR 轴做「绝对视角」，避免把 opentrack / TrackIR 的头部追踪顶掉。
HEADTRACK_PROCESS_NAMES = {
    "opentrack.exe", "trackir.exe", "freetrack.exe", "freetrackclient.exe",
    "facetracknoir.exe", "aitrack.exe", "smoothtrack.exe",
}


def _running_process_names() -> set[str]:
    """返回当前进程名集合（小写，Toolhelp32 快照，不弹窗）。"""
    names: set[str] = set()
    try:
        k32 = ctypes.WinDLL("kernel32")

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k32.Process32FirstW.restype = wintypes.BOOL
        k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k32.Process32NextW.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        if not snap or snap == wintypes.HANDLE(-1).value:
            return names
        try:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = k32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                names.add(pe.szExeFile.lower())
                ok = k32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            k32.CloseHandle(snap)
    except Exception:
        pass
    return names


def _ets2_running() -> bool:
    """是否有欧卡2 / 美卡进程正在运行。"""
    return bool(_running_process_names() & {"eurotrucks2.exe", "amtrucks.exe"})


def _headtrack_software_running() -> bool:
    """是否有 opentrack / TrackIR 等头部追踪软件正在运行。"""
    try:
        return bool(_running_process_names() & HEADTRACK_PROCESS_NAMES)
    except Exception:
        return False


# ---------------- BeyondCab 冲突检测 ----------------
# 欧卡2 的 BeyondCab 插件（下车步行）1.4.7 及更早版本在“找地面”（物理场景扫描）时存在
# 已知内存误判 bug：只要系统里有手柄（包括本程序的虚拟 Xbox 360 手柄），它就可能把别的
# 数据当成物理场景来调用，导致 eurotrucks2.exe 以 0xc0000374（堆损坏）闪退。
# BeyondCab 1.6.0 已修复（CHANGELOG：Absturz beim Aussteigen … falsche Speicherstelle）。
# 因此检测到旧版 BeyondCab 时：不创建虚拟手柄、不改 controls.sii，改用键盘驾驶兼容模式；
# BeyondCab 升级到 1.6.0+ 后重启本程序自动恢复虚拟手柄。
BEYONDCAB_SAFE_VERSION = (1, 6, 0)


def _parse_version(text: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in re.findall(r"\d+", text or "")[:4])
    except Exception:
        return ()


def _version_lt(a: tuple[int, ...], b: tuple[int, ...]) -> bool:
    if not a:
        return True
    n = max(len(a), len(b))
    pa = a + (0,) * (n - len(a))
    pb = b + (0,) * (n - len(b))
    return pa < pb


def _steam_library_dirs() -> list[Path]:
    """Steam 根目录与各库目录（只读注册表 / libraryfolders.vdf，不需要管理员）。"""
    roots: list[Path] = []
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            v, _ = winreg.QueryValueEx(k, name)
                            if v:
                                roots.append(Path(str(v).replace("/", "\\")))
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass
    libs: list[Path] = []
    for root in roots:
        try:
            if root.is_dir() and str(root).lower() not in {str(x).lower() for x in libs}:
                libs.append(root)
            vdf = root / "steamapps" / "libraryfolders.vdf"
            if vdf.is_file():
                text = vdf.read_text("utf-8", errors="replace")
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    p = Path(m.group(1).replace("\\\\", "\\"))
                    if p.is_dir() and str(p).lower() not in {str(x).lower() for x in libs}:
                        libs.append(p)
        except Exception:
            pass
    return libs


def _ets2_running_plugin_dirs() -> list[Path]:
    """若欧卡2/美卡正在运行，从进程映像路径推出它的 plugins 目录候选。"""
    dirs: list[Path] = []
    names = {"eurotrucks2.exe": "Euro Truck Simulator 2", "amtrucks.exe": "American Truck Simulator"}
    try:
        k32 = ctypes.WinDLL("kernel32")

        class PE32W(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k32.Process32FirstW.restype = wintypes.BOOL
        k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k32.Process32NextW.restype = wintypes.BOOL
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                   ctypes.POINTER(wintypes.DWORD)]
        k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        if not snap or snap == wintypes.HANDLE(-1).value:
            return dirs
        try:
            pe = PE32W()
            pe.dwSize = ctypes.sizeof(PE32W)
            ok = k32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                if pe.szExeFile.lower() in names:
                    h = k32.OpenProcess(0x1000, False, pe.th32ProcessID)  # QUERY_LIMITED_INFORMATION
                    if h:
                        try:
                            buf = ctypes.create_unicode_buffer(1024)
                            n = wintypes.DWORD(1024)
                            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                                exe = Path(buf.value)
                                for d in (exe.parent / "plugins",
                                          exe.parent.parent.parent / "bin" / "win_x64" / "plugins"):
                                    if str(d).lower() not in {str(x).lower() for x in dirs}:
                                        dirs.append(d)
                        finally:
                            k32.CloseHandle(h)
                ok = k32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            k32.CloseHandle(snap)
    except Exception:
        pass
    return dirs


def _ets2_running_plugins() -> list[Path]:
    """若欧卡2/美卡正在运行，从进程映像路径推出它的 plugins/beyondcab.dll。"""
    return [d / "beyondcab.dll" for d in _ets2_running_plugin_dirs()]


def _read_beyondcab_version(dll: Path) -> str:
    """BeyondCab 的 DLL 没有版本资源，版本号以明文嵌在程序里（如 “BeyondCab 1.4.7”）。"""
    try:
        data = dll.read_bytes()
    except Exception:
        return ""
    for pat in (rb"BeyondCab (\d+(?:\.\d+){1,3})", rb"Version (\d+(?:\.\d+){1,3}), game"):
        m = re.search(pat, data)
        if m:
            return m.group(1).decode("ascii", "ignore")
    return ""


def _beyondcab_version_from_docs() -> str:
    """兜底：从存档目录的 BeyondCab 日志 / 配置里读版本。"""
    for doc in _document_dirs():
        for name in ("Euro Truck Simulator 2", "American Truck Simulator"):
            d = doc / name / "BeyondCab"
            for fn, pat in (("beyondcab.log", rb"Version (\d+(?:\.\d+){1,3}), game"),
                            ("beyondcab.ini", rb"seen_version=(\d+(?:\.\d+){1,3})")):
                try:
                    raw = (d / fn).read_bytes()[-200000:]
                    m = re.search(pat, raw)
                    if m:
                        return m.group(1).decode("ascii", "ignore")
                except Exception:
                    pass
    return ""


def detect_beyondcab() -> dict:
    """检测欧卡2 是否装有旧版 BeyondCab（与本程序虚拟手柄冲突、会闪退）。"""
    info = {"found": False, "path": "", "version": "", "conflict": False}
    if os.environ.get("PW_BEYONDCAB_IGNORE") == "1":
        return info
    override = os.environ.get("PW_ETS2_GAME_DIR", "").strip()
    dlls: list[Path] = []
    if override:
        base = Path(override)
        dlls += [base / "bin" / "win_x64" / "plugins" / "beyondcab.dll",
                 base / "plugins" / "beyondcab.dll", base / "beyondcab.dll"]
    for lib in _steam_library_dirs():
        for game in ("Euro Truck Simulator 2", "American Truck Simulator"):
            root = lib / "steamapps" / "common" / game
            dlls += [root / "bin" / "win_x64" / "plugins" / "beyondcab.dll",
                     root / "plugins" / "beyondcab.dll"]
    dlls += _ets2_running_plugins()
    seen: set[str] = set()
    for p in dlls:
        key = str(p).lower()
        if key in seen:
            continue
        seen.add(key)
        if p.is_file():
            ver = _read_beyondcab_version(p) or _beyondcab_version_from_docs()
            info.update(found=True, path=str(p), version=ver)
            info["conflict"] = _version_lt(_parse_version(ver), BEYONDCAB_SAFE_VERSION) if ver else True
            return info
    return info


# ---------------- 欧卡2 遥测（SCS SDK 共享内存） ----------------
# 数据来源：RenCloud scs-telemetry 插件（随本程序附带，自动部署到 欧卡2/美卡 的
# bin/win_x64/plugins/），它把 SCS Telemetry SDK 的数据写进共享内存 "Local\SCSTelemetry"
# （结构 revid 12，大小 32KB）。这里用 ctypes 直接读，不依赖游戏进程注入。
TELEMETRY_MMF = "Local\\SCSTelemetry"
TELEMETRY_REVID = 12
TELEMETRY_DLL = "scs-telemetry.dll"


class _ScsValues(ctypes.Structure):
    _fields_ = [("telemetry_plugin_revision", ctypes.c_uint32), ("version_major", ctypes.c_uint32),
                ("version_minor", ctypes.c_uint32), ("game", ctypes.c_uint32),
                ("telemetry_version_game_major", ctypes.c_uint32),
                ("telemetry_version_game_minor", ctypes.c_uint32)]


class _CommonUi(ctypes.Structure):
    _fields_ = [("time_abs", ctypes.c_uint32)]


class _ConfigUi(ctypes.Structure):
    _fields_ = [("gears", ctypes.c_uint32), ("gears_reverse", ctypes.c_uint32),
                ("retarderStepCount", ctypes.c_uint32), ("truckWheelCount", ctypes.c_uint32),
                ("selectorCount", ctypes.c_uint32), ("time_abs_delivery", ctypes.c_uint32),
                ("maxTrailerCount", ctypes.c_uint32), ("unitCount", ctypes.c_uint32),
                ("plannedDistanceKm", ctypes.c_uint32)]


class _TruckUi(ctypes.Structure):
    _fields_ = [("shifterSlot", ctypes.c_uint32), ("retarderBrake", ctypes.c_uint32),
                ("lightsAuxFront", ctypes.c_uint32), ("lightsAuxRoof", ctypes.c_uint32),
                ("truck_wheelSubstance", ctypes.c_uint32 * 16),
                ("hshifterPosition", ctypes.c_uint32 * 32),
                ("hshifterBitmask", ctypes.c_uint32 * 32)]


class _GameplayUi(ctypes.Structure):
    _fields_ = [("jobDeliveredDeliveryTime", ctypes.c_uint32), ("jobStartingTime", ctypes.c_uint32),
                ("jobFinishedTime", ctypes.c_uint32)]


class _Zone2(ctypes.Structure):   # offset 40, size 460
    _fields_ = [("scs_values", _ScsValues), ("common_ui", _CommonUi), ("config_ui", _ConfigUi),
                ("truck_ui", _TruckUi), ("gameplay_ui", _GameplayUi), ("buffer_ui", ctypes.c_char * 48)]


class _CommonI(ctypes.Structure):
    _fields_ = [("restStop", ctypes.c_int)]


class _TruckI(ctypes.Structure):
    _fields_ = [("gear", ctypes.c_int), ("gearDashboard", ctypes.c_int),
                ("hshifterResulting", ctypes.c_int * 32)]


class _GameplayI(ctypes.Structure):
    _fields_ = [("jobDeliveredEarnedXp", ctypes.c_int)]


class _Zone3(ctypes.Structure):   # offset 500, size 200
    _fields_ = [("common_i", _CommonI), ("truck_i", _TruckI), ("gameplay_i", _GameplayI),
                ("buffer_i", ctypes.c_char * 56)]


class _CommonF(ctypes.Structure):
    _fields_ = [("scale", ctypes.c_float)]


class _ConfigF(ctypes.Structure):
    _fields_ = [("fuelCapacity", ctypes.c_float), ("fuelWarningFactor", ctypes.c_float),
                ("adblueCapacity", ctypes.c_float), ("adblueWarningFactor", ctypes.c_float),
                ("airPressureWarning", ctypes.c_float), ("airPressurEmergency", ctypes.c_float),
                ("oilPressureWarning", ctypes.c_float), ("waterTemperatureWarning", ctypes.c_float),
                ("batteryVoltageWarning", ctypes.c_float), ("engineRpmMax", ctypes.c_float),
                ("gearDifferential", ctypes.c_float), ("cargoMass", ctypes.c_float),
                ("truckWheelRadius", ctypes.c_float * 16), ("gearRatiosForward", ctypes.c_float * 24),
                ("gearRatiosReverse", ctypes.c_float * 8), ("unitMass", ctypes.c_float)]


class _TruckF(ctypes.Structure):
    _fields_ = [("speed", ctypes.c_float), ("engineRpm", ctypes.c_float), ("userSteer", ctypes.c_float),
                ("userThrottle", ctypes.c_float), ("userBrake", ctypes.c_float), ("userClutch", ctypes.c_float),
                ("gameSteer", ctypes.c_float), ("gameThrottle", ctypes.c_float), ("gameBrake", ctypes.c_float),
                ("gameClutch", ctypes.c_float), ("cruiseControlSpeed", ctypes.c_float),
                ("airPressure", ctypes.c_float), ("brakeTemperature", ctypes.c_float),
                ("fuel", ctypes.c_float), ("fuelAvgConsumption", ctypes.c_float),
                ("fuelRange", ctypes.c_float), ("adblue", ctypes.c_float), ("oilPressure", ctypes.c_float),
                ("oilTemperature", ctypes.c_float), ("waterTemperature", ctypes.c_float),
                ("batteryVoltage", ctypes.c_float), ("lightsDashboard", ctypes.c_float),
                ("wearEngine", ctypes.c_float), ("wearTransmission", ctypes.c_float),
                ("wearCabin", ctypes.c_float), ("wearChassis", ctypes.c_float),
                ("wearWheels", ctypes.c_float), ("truckOdometer", ctypes.c_float),
                ("routeDistance", ctypes.c_float), ("routeTime", ctypes.c_float),
                ("speedLimit", ctypes.c_float), ("truck_wheelSuspDeflection", ctypes.c_float * 16),
                ("truck_wheelVelocity", ctypes.c_float * 16), ("truck_wheelSteering", ctypes.c_float * 16),
                ("truck_wheelRotation", ctypes.c_float * 16), ("truck_wheelLift", ctypes.c_float * 16),
                ("truck_wheelLiftOffset", ctypes.c_float * 16)]


class _GameplayF(ctypes.Structure):
    _fields_ = [("jobDeliveredCargoDamage", ctypes.c_float), ("jobDeliveredDistanceKm", ctypes.c_float),
                ("refuelAmount", ctypes.c_float)]


class _JobF(ctypes.Structure):
    _fields_ = [("cargoDamage", ctypes.c_float)]


class _Zone4(ctypes.Structure):   # offset 700, size 800
    _fields_ = [("common_f", _CommonF), ("config_f", _ConfigF), ("truck_f", _TruckF),
                ("gameplay_f", _GameplayF), ("job_f", _JobF), ("buffer_f", ctypes.c_char * 28)]


class _ConfigB(ctypes.Structure):
    _fields_ = [("truckWheelSteerable", ctypes.c_bool * 16), ("truckWheelSimulated", ctypes.c_bool * 16),
                ("truckWheelPowered", ctypes.c_bool * 16), ("truckWheelLiftable", ctypes.c_bool * 16),
                ("isCargoLoaded", ctypes.c_bool), ("specialJob", ctypes.c_bool)]


class _TruckB(ctypes.Structure):
    _fields_ = [("parkBrake", ctypes.c_bool), ("motorBrake", ctypes.c_bool),
                ("airPressureWarning", ctypes.c_bool), ("airPressureEmergency", ctypes.c_bool),
                ("fuelWarning", ctypes.c_bool), ("adblueWarning", ctypes.c_bool),
                ("oilPressureWarning", ctypes.c_bool), ("waterTemperatureWarning", ctypes.c_bool),
                ("batteryVoltageWarning", ctypes.c_bool), ("electricEnabled", ctypes.c_bool),
                ("engineEnabled", ctypes.c_bool), ("wipers", ctypes.c_bool),
                ("blinkerLeftActive", ctypes.c_bool), ("blinkerRightActive", ctypes.c_bool),
                ("blinkerLeftOn", ctypes.c_bool), ("blinkerRightOn", ctypes.c_bool),
                ("lightsParking", ctypes.c_bool), ("lightsBeamLow", ctypes.c_bool),
                ("lightsBeamHigh", ctypes.c_bool), ("lightsBeacon", ctypes.c_bool),
                ("lightsBrake", ctypes.c_bool), ("lightsReverse", ctypes.c_bool),
                ("lightsHazard", ctypes.c_bool), ("cruiseControl", ctypes.c_bool),
                ("truck_wheelOnGround", ctypes.c_bool * 16), ("shifterToggle", ctypes.c_bool * 2),
                ("differentialLock", ctypes.c_bool), ("liftAxle", ctypes.c_bool),
                ("liftAxleIndicator", ctypes.c_bool), ("trailerLiftAxle", ctypes.c_bool),
                ("trailerLiftAxleIndicator", ctypes.c_bool)]


class _Zone5(ctypes.Structure):   # offset 1500, size 140
    _fields_ = [("config_b", _ConfigB), ("truck_b", _TruckB), ("gameplay_b", ctypes.c_bool * 2),
                ("buffer_b", ctypes.c_char * 25)]


# 自检：各分区大小必须与插件头文件里的偏移一致，防止 ctypes 对齐差异导致读错位
if (ctypes.sizeof(_Zone2) != 460 or ctypes.sizeof(_Zone3) != 200 or ctypes.sizeof(_Zone4) != 800
        or ctypes.sizeof(_Zone5) != 140):
    log("遥测结构尺寸异常: %d/%d/%d/%d" % (ctypes.sizeof(_Zone2), ctypes.sizeof(_Zone3),
                                        ctypes.sizeof(_Zone4), ctypes.sizeof(_Zone5)))


class TelemetryReader:
    """读取共享内存 Local\\SCSTelemetry（只读映射），返回归一化后的仪表数据。"""

    Z2_OFF, Z3_OFF, Z4_OFF, Z5_OFF = 40, 500, 700, 1500
    READ_SIZE = 1640

    def __init__(self) -> None:
        self.view = None
        self.handle = None
        self.next_try = 0.0
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
            k32.OpenFileMappingW.restype = wintypes.HANDLE
            k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                                          wintypes.DWORD, ctypes.c_size_t]
            k32.MapViewOfFile.restype = ctypes.c_void_p
            k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            k32.UnmapViewOfFile.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.restype = wintypes.BOOL
            self.k32 = k32
        except Exception:
            self.k32 = None

    def close(self) -> None:
        try:
            if self.view and self.k32:
                self.k32.UnmapViewOfFile(self.view)
            if self.handle and self.k32:
                self.k32.CloseHandle(self.handle)
        except Exception:
            pass
        self.view = None
        self.handle = None

    def _open(self) -> bool:
        if not self.k32:
            return False
        try:
            h = self.k32.OpenFileMappingW(0x0004, False, TELEMETRY_MMF)   # FILE_MAP_READ
            if not h:
                return False
            v = self.k32.MapViewOfFile(h, 0x0004, 0, 0, 0)
            if not v:
                self.k32.CloseHandle(h)
                return False
            self.handle, self.view = h, v
            return True
        except Exception:
            self.view = None
            self.handle = None
            return False

    def read(self, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        if not self.k32:
            return {"state": "off"}
        if self.view is None:
            if now < self.next_try:
                return {"state": "off"}
            self.next_try = now + 1.5
            if not self._open():
                return {"state": "off"}
        try:
            buf = ctypes.string_at(self.view, self.READ_SIZE)
        except Exception:
            self.close()
            return {"state": "off"}
        if len(buf) < self.READ_SIZE:
            self.close()
            return {"state": "off"}
        if buf[0] == 0:   # sdkActive = false：插件还没被游戏激活（菜单/加载/无人驾驶）
            return {"state": "wait"}
        z2 = _Zone2.from_buffer_copy(buf[self.Z2_OFF:self.Z2_OFF + ctypes.sizeof(_Zone2)])
        rev = int(z2.scs_values.telemetry_plugin_revision)
        if rev != TELEMETRY_REVID:
            return {"state": "badrev", "rev": rev}
        z3 = _Zone3.from_buffer_copy(buf[self.Z3_OFF:self.Z3_OFF + ctypes.sizeof(_Zone3)])
        z4 = _Zone4.from_buffer_copy(buf[self.Z4_OFF:self.Z4_OFF + ctypes.sizeof(_Zone4)])
        z5 = _Zone5.from_buffer_copy(buf[self.Z5_OFF:self.Z5_OFF + ctypes.sizeof(_Zone5)])

        cf, tf, tb = z4.config_f, z4.truck_f, z5.truck_b
        paused = buf[4] != 0
        speed = tf.speed * 3.6
        cruise = tf.cruiseControlSpeed * 3.6
        limit = tf.speedLimit * 3.6
        rpm_max = cf.engineRpmMax if cf.engineRpmMax > 100 else 2500.0
        fuel_cap = cf.fuelCapacity if cf.fuelCapacity > 1 else 0.0
        fuel_pct = (tf.fuel / fuel_cap * 100.0) if fuel_cap else 0.0
        gear = int(z3.truck_i.gear)
        if gear == 0 and z3.truck_i.gearDashboard != 0:
            gear = int(z3.truck_i.gearDashboard)
        return {
            "state": "ok",
            "rev": rev,
            "game": int(z2.scs_values.game),
            "paused": paused,
            "speed": round(abs(speed), 1),
            "speedRaw": round(speed, 1),
            "rpm": int(round(tf.engineRpm)),
            "rpmMax": int(round(rpm_max)),
            "gear": gear,
            "thr": round(clamp(tf.gameThrottle, 0.0, 1.0), 3),
            "brk": round(clamp(tf.gameBrake, 0.0, 1.0), 3),
            "cruise": int(round(cruise)),
            "cruiseOn": bool(cruise > 0.5 or tb.cruiseControl),
            "limit": int(round(limit)),
            "fuel": round(clamp(fuel_pct, 0.0, 100.0), 1),
            "fuelL": round(tf.fuel, 1),
            "fuelCap": round(fuel_cap, 1),
            "range": int(round(tf.fuelRange)),
            "avg": round(tf.fuelAvgConsumption * 100.0, 1),   # L/100km
            "air": round(tf.airPressure, 1),                  # psi
            "oilT": int(round(tf.oilTemperature)),
            "waterT": int(round(tf.waterTemperature)),
            "brakeT": int(round(tf.brakeTemperature)),
            "battery": round(tf.batteryVoltage, 1),
            "odo": round(tf.truckOdometer, 1),
            "routeKm": round(tf.routeDistance / 1000.0, 1),
            "routeMin": int(round(tf.routeTime / 60.0)),
            "adblue": round(tf.adblue, 1),
            "park": bool(tb.parkBrake),
            "engine": bool(tb.engineEnabled),
            "wipers": bool(tb.wipers),
            "wiperStage": 0,   # 由 telemetry_loop 结合手柄雨刷按键循环次数补全
            "blinkL": bool(tb.blinkerLeftOn),
            "blinkR": bool(tb.blinkerRightOn),
            "hazard": bool(tb.lightsHazard),
            "beam": bool(tb.lightsBeamHigh),
            "low": bool(tb.lightsBeamLow),
            "parkLights": bool(tb.lightsParking),
            "beacon": bool(tb.lightsBeacon),
            "auxFront": bool(int(z2.truck_ui.lightsAuxFront) != 0),
            "auxRoof": bool(int(z2.truck_ui.lightsAuxRoof) != 0),
            # 大灯阶段：0 关 / 1 示宽灯 / 2 近光灯 / 3 远光灯（与欧卡2 lightoff/lightpark/lighton/hblight 一致）
            "headStage": 3 if tb.lightsBeamHigh else (2 if tb.lightsBeamLow else (1 if tb.lightsParking else 0)),
            "warnFuel": bool(tb.fuelWarning),
            "warnAir": bool(tb.airPressureWarning),
            "warnOil": bool(tb.oilPressureWarning),
            "warnWater": bool(tb.waterTemperatureWarning),
            "warnBattery": bool(tb.batteryVoltageWarning),
            "warnAdblue": bool(tb.adblueWarning),
            "lane": None,   # 欧卡2 / SCS 遥测 SDK 不提供车道保持数据
        }


def _bundled_telemetry_dll() -> Path:
    cands = [BASE_DIR / TELEMETRY_DLL]
    if FROZEN:
        cands.append(Path(getattr(sys, "_MEIPASS", str(BASE_DIR))) / TELEMETRY_DLL)
    for p in cands:
        try:
            if p.is_file():
                return p
        except Exception:
            pass
    return cands[0]


def _ets2_game_dirs() -> list[Path]:
    """欧卡2 / 美卡 游戏根目录候选（Steam 库 + 正在运行的进程 + 环境变量覆盖）。"""
    dirs: list[Path] = []

    def add(p: Path) -> None:
        try:
            if p and p.is_dir() and str(p).lower() not in {str(x).lower() for x in dirs}:
                dirs.append(p)
        except Exception:
            pass

    override = os.environ.get("PW_ETS2_GAME_DIR", "").strip()
    if override:
        add(Path(override))
    for lib in _steam_library_dirs():
        for game in ("Euro Truck Simulator 2", "American Truck Simulator"):
            add(lib / "steamapps" / "common" / game)
    for plugin_dir in _ets2_running_plugin_dirs():
        try:
            if plugin_dir.name.lower() == "plugins" and plugin_dir.parent.name.lower() == "win_x64":
                add(plugin_dir.parents[2])
        except Exception:
            pass
    return dirs


def deploy_telemetry_plugin() -> dict:
    """把随程序附带的 scs-telemetry.dll 部署到 欧卡2/美卡 的 bin/win_x64/plugins/。"""
    info = {"state": "none", "path": "", "restart": False, "msg": "仪表遥测：未初始化"}
    if os.environ.get("PW_NO_TELEMETRY_DEPLOY") == "1":
        info.update(state="skip", msg="仪表遥测：已跳过插件部署")
        return info
    src = _bundled_telemetry_dll()
    try:
        if not src.is_file():
            info.update(state="missing", msg="仪表遥测：程序目录缺少 scs-telemetry.dll")
            return info
        src_bytes = src.read_bytes()
    except Exception as exc:
        info.update(state="missing", msg="仪表遥测：读取插件失败 %r" % (exc,))
        return info
    targets: list[Path] = []
    for root in _ets2_game_dirs():
        win64 = root / "bin" / "win_x64"
        try:
            if win64.is_dir():
                targets.append(win64 / "plugins" / TELEMETRY_DLL)
        except Exception:
            pass
    if not targets:
        info.update(state="nogame", msg="仪表遥测：未找到欧卡2 安装目录（进入游戏后才有数据）")
        return info
    running = _ets2_running()
    installed, present, failed = [], [], []
    for t in targets:
        try:
            if t.is_file():
                try:
                    if t.read_bytes() == src_bytes:
                        present.append(t)
                        continue
                except Exception:
                    pass
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(src_bytes)
            installed.append(t)
            log("遥测插件已部署: %s" % t)
        except Exception as exc:
            failed.append("%s: %r" % (t, exc))
            log("遥测插件部署失败 %s: %r" % (t, exc))
    all_paths = installed + present
    if all_paths:
        info["path"] = str(all_paths[0])
    if installed:
        info.update(state="installed", restart=bool(running))
        info["msg"] = ("仪表遥测：插件已%s，重启欧卡2 后生效" % ("更新" if present else "安装")) if running else \
                      ("仪表遥测：插件已%s，进入欧卡2 驾驶后显示数据" % ("更新" if present else "安装"))
    elif present:
        info.update(state="present", restart=bool(running))
        info["msg"] = "仪表遥测：插件就绪，进入欧卡2 驾驶后显示数据"
    else:
        info.update(state="failed", msg="仪表遥测：插件部署失败（%s）" % "; ".join(failed)[:120])
    return info


def _document_dirs() -> list[Path]:
    """Windows「文档」目录候选（含被重定向 / OneDrive 的情况）。"""
    dirs: list[Path] = []

    def add(p) -> None:
        if not p:
            return
        try:
            path = Path(p)
            if path.is_dir() and str(path).lower() not in {str(x).lower() for x in dirs}:
                dirs.append(path)
        except Exception:
            pass

    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            for name in ("Personal", "{F42EE2D3-909F-4907-8871-4C22FC0BF756}"):
                try:
                    val, _ = winreg.QueryValueEx(k, name)
                    if isinstance(val, str) and val:
                        add(Path(os.path.expandvars(val)))
                except OSError:
                    pass
    except Exception:
        pass
    home = Path.home()
    for p in (home / "Documents", home / "OneDrive" / "Documents",
              home / "OneDrive" / "文档", home / "文档"):
        add(p)
    return dirs


def find_ets2_controls_files() -> list[Path]:
    """找到欧卡2（及美卡）各存档下的 controls.sii。"""
    override = os.environ.get("PW_ETS2_DIR", "").strip()
    roots: list[Path] = [Path(override)] if override else [
        doc / name for doc in _document_dirs()
        for name in ("Euro Truck Simulator 2", "American Truck Simulator")
    ]
    files: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        for sub in ("steam_profiles", "profiles"):
            base = root / sub
            if not base.is_dir():
                continue
            try:
                entries = list(base.iterdir())
            except OSError:
                continue
            for prof in entries:
                f = prof / "controls.sii"
                try:
                    if not f.is_file():
                        continue
                    k = str(f.resolve()).lower()
                except OSError:
                    continue
                if k not in seen:
                    seen.add(k)
                    files.append(f)
    return files


# ETS2 各版本/存档对 c_asteersens、c_rsteersens、j_steer_c 的灵敏度解释不一致，
# 仅强制常量无法保证跨版本 1:1（自用正常、别人手柄推一半就满舵）。这里直接把
# mix steering 的手柄曲线归一化为「零死区、线性、无灵敏度放大」，并关闭 j_steer_c
# 中间灵敏度层，使手机方向盘转角与游戏转向严格 1:1，与游戏版本和存档设置无关。
_STEER_CURVE_RE = re.compile(
    rb'pow\(\s*normalize\(\s*abs\(\s*sel\(\s*c_jisteer\s*,\s*-j_steer\?0\s*,\s*j_steer\?0\s*\)\s*\)\s*,\s*c_steer_dz\s*\)\s*,\s*\(\s*1\.0\s*\+\s*c_steer_func\s*\*\s*0\.5\s*\)\s*\)')
_STEER_CURVE_LINEAR = b'normalize(abs(sel(c_jisteer, -j_steer?0, j_steer?0)), 0)'


def _unwrap_memory_steer(expr: bytes) -> bytes:
    """去掉 1.50 等版本的 memory(j_steer_c?1, X) 包装，保留内层 X。"""
    out = expr
    while True:
        m = re.search(rb'memory\(\s*j_steer_c\?\d+\s*,', out)
        if not m:
            return out
        start = m.start()
        depth = 0
        inner_start = m.end()
        end = -1
        for i in range(m.end() - 1, len(out)):
            if out[i:i + 1] == b"(":
                depth += 1
            elif out[i:i + 1] == b")":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end < 0:
            return out
        out = out[:start] + out[inner_start:end].strip() + out[end + 1:]


def _linear_steer_expr(expr: bytes) -> bytes:
    """将 mix steering 中的手柄转向曲线替换为严格线性直通，保留其余结构。"""
    return _unwrap_memory_steer(_STEER_CURVE_RE.sub(_STEER_CURVE_LINEAR, expr))


class Ets2AutoSwitch:
    """把欧卡2 存档里的主手柄自动切换为本程序的虚拟 Xbox 360 手柄，并在退出时还原。

    同时把虚拟手柄的操控映射校正为欧卡2 的「手柄 + 绝对值转向」配置（退出时一并还原）：
      · 转向 j_steer=joy.x、c_relatsteer=0：绝对值转向——手机方向盘转到哪，游戏内车轮就转到哪；
        手机方向盘回中时轴回 0，游戏内也跟着回正（原来 c_relatsteer=1 是“相对转向”，
        摇杆只控制转动速度，回中后方向会卡在原处，只有反打才回得去）。
        c_steer_dz=0、c_steer_func=0、c_asteersens=9、c_rsteersens=1.5（灵敏度上限），
        并把 mix steering 的手柄曲线归一化为线性直通、mix j_steer_c 归零：
        不依赖各 ETS2 版本对灵敏度常量的不同解释，保证手机满舵 = 游戏满舵且中途严格线性。
      · 油门/刹车对应 XInput 独立扳机轴 joy.rt / joy.lt（c_jz*=1、c_jithrottle=0 线性模拟量）：
        RT = 油门、LT = 刹车，不再出现“拉满才动、一松就抱死”。
        注意：DirectInput 手柄是合并轴 joy.z（RT 负向、LT 正向，需 c_jithrottle=1 取反）；
        设备一旦切到 xinput.xinput_gamepad_1，必须改用 joy.rt / joy.lt 且 c_jithrottle=0，
        否则 XInput 设备根本没有 joy.z，油门刹车会完全失效。
        同时数字通道 mix dforward / dbackward 不能混入 derived(joy.b8?0, joy.rt) 之类
        由扳机派生的按钮：forward = dforward + aforward，数字 1 会把模拟油门顶满，
        使 10% 与 100% 油门都变成全油门（刹车同理）；启动时自动还原为纯键盘键。
      · 视野：右摇杆 j_look_lr/ud = joy.rx/ry，并把 TrackIR 头动映射改为读取 looklranaraw /
        lookudanaraw（trackiron=1）——视线角度直接跟随右摇杆位置（绝对角度），摇杆回中即回正；
        原来的视角轴是累积速率，松手后视角会停在那里不动。
    """

    DEV_RE = re.compile(rb'(config_lines\[\d+\]:\s*"device joy\s+`)([^`]*)(`")')
    # 绑定为 XInput 手柄时，欧卡2 使用独立扳机轴 joy.rt / joy.lt（见 PAD_INPUTS）；
    # 绑定成 di8.'...' 时走 DirectInput 合并轴 joy.z。
    XINPUT_TOKEN = "xinput.xinput_gamepad_1"
    # ViGEmBus 可按 XInput 1~4 号槽位分配虚拟手柄；系统已有实体/其他虚拟手柄时
    # 本程序的手柄不一定是 1 号，存档必须跟随实际槽位（pad.get_index()）。
    XINPUT_TOKENS = tuple("xinput.xinput_gamepad_%d" % i for i in range(1, 5))

    PAD_INPUTS = {
        "j_steer": "joy.x",
        # XInput 设备下 RT/LT 是独立轴 joy.rt / joy.lt（joy.z 仅存在于 Di8 合并轴）
        "j_throttle": "joy.rt",
        "j_brake": "joy.lt",
        # 视野：右摇杆 → 游戏「视角左右 / 上下」轴，再经下面的 TrackIR 映射变成绝对角度
        "j_look_lr": "joy.rx",
        "j_look_ud": "joy.ry",
    }
    PAD_CONSTS = {
        "c_relatsteer": "0.000000",
        "c_steer_dz": "0.000000",
        "c_steer_func": "0.000000",
        # 注意：c_asteersens / c_rsteersens 的语义在 ETS2 不同版本间变化，
        # 单靠常量无法保证跨版本 1:1；真正的一致性由下面 PAD_LINES 中的
        # mix:steering 线性直通 + mix:j_steer_c 归零保证，本组常量仅作辅助。
        "c_asteersens": "9.000000",
        "c_rsteersens": "1.500000",
        "c_jisteer": "0.000000",
        "c_jzthrottle": "1.000000",
        "c_jithrottle": "0.000000",   # XInput joy.rt 已是正向，取反会让油门失效
        "c_jzbrake": "1.000000",
        "c_jibrake": "0.000000",
        "c_throt_dz": "0.000000",
        "c_brake_dz": "0.000000",
        "c_lr_dz": "0.020000",
        "c_ud_dz": "0.020000",
    }
    # 借用 TrackIR 头动变量做「绝对视角」：右摇杆偏离多少，视线就偏多少；
    # 摇杆回中 = 视野回正（原本的视角轴是累积速率，松手后视角会卡在原处）。
    # 0.9 / 0.35 = 满偏时的最大偏航(约 ±51°) / 俯仰(约 ±20°)，灵敏度在手机端调。
    PAD_MIX = {
        "trackiron": "1",
        "trackiryaw": "looklranaraw * 0.9",
        "trackirpitch": "lookudanaraw * 0.35",
    }
    # TrackIR 三行对应的键名与欧卡2 默认头部追踪绑定。
    # 这三行的改写只在「没有头部追踪软件在运行」时临时借用；还原时绝不会把
    # CrystalWheel 自己写入的改写值当成用户原值（见 _apply_profile / _restore_profile）。
    TRACKIR_KEYS = ("mix:trackiron", "mix:trackiryaw", "mix:trackirpitch")
    TRACKIR_DEFAULTS = {
        "mix:trackiron": "trackir.device.active?0",
        "mix:trackiryaw": "trackir.device.position.yaw?0",
        "mix:trackirpitch": "trackir.device.position.pitch?0",
    }
    PAD_LINES = [
        ("input:" + name,
         re.compile(rb'(config_lines\[\d+\]:\s*"input ' + re.escape(name.encode()) + rb'\s+`)([^`\r\n]*)(`")'),
         val.encode("utf-8"))
        for name, val in PAD_INPUTS.items()
    ] + [
        ("constant:" + name,
         re.compile(rb'(config_lines\[\d+\]:\s*"constant ' + re.escape(name.encode()) + rb'\s+)([^"\r\n]*)(")'),
         val.encode("utf-8"))
        for name, val in PAD_CONSTS.items()
    ] + [
        ("mix:" + name,
         re.compile(rb'(config_lines\[\d+\]:\s*"mix ' + re.escape(name.encode()) + rb'\s+`)([^`\r\n]*)(`")'),
         val.encode("utf-8"))
        for name, val in PAD_MIX.items()
    ] + [
        # 公式级归一化：不同 ETS2 版本/存档的手柄曲线与中间灵敏度层不一致，
        # 直接把 mix steering 的转向项线性化，并把 j_steer_c 归零，跨版本统一 1:1。
        ("mix:steering",
         re.compile(rb'(config_lines\[\d+\]:\s*"mix steering\s+\`)([^`\r\n]*)(\`")'),
         _linear_steer_expr),
        ("mix:j_steer_c",
         re.compile(rb'(config_lines\[\d+\]:\s*"mix j_steer_c\s+\`)([^`\r\n]*)(\`")'),
         lambda _: b"0"),
    ]
    # 只在数字油门/刹车混入了扳机派生按钮时才纠正为纯键盘键；纠正后不随退出还原，
    # 否则下次启动又被游戏写回 derived(...)，线性模拟量会再次被数字 1 顶满。
    PAD_FIX_ONLY = [
        ("fix:dforward",
         re.compile(rb'(config_lines\[\d+\]:\s*"mix dforward\s+`)([^`\r\n]*)(`")'),
         b"keyboard.uarrow?0 | keyboard.w?0",
         re.compile(rb'derived\s*\(|joy\.b8|joy\.rt')),
        ("fix:dbackward",
         re.compile(rb'(config_lines\[\d+\]:\s*"mix dbackward\s+`)([^`\r\n]*)(`")'),
         b"keyboard.darrow?0 | keyboard.s?0",
         re.compile(rb'derived\s*\(|joy\.b7|joy\.lt')),
    ]

    def __init__(self, token: str, pad_index: int = 1) -> None:
        self.token = token or ""
        self.pad_index = max(0, min(4, int(pad_index or 0)))
        self.device_token = (self.XINPUT_TOKENS[self.pad_index - 1]
                             if self.token and self.pad_index > 0 else "")
        # 识别全部 XInput 槽位：异常退出 / 换槽位 / 兼容模式切换后都能清理旧 token 残留；
        # 写入仍严格只写本次 device_token，不会误改用户其他手柄。
        self._tokens = {t for t in (self.token, self.device_token) if t}
        self._tokens.update(self.XINPUT_TOKENS)
        self.state_file = DATA_DIR / "ets2_autoswitch.json"
        self.orig: dict[str, str] = {}
        self.prof_orig: dict[str, dict[str, str]] = {}
        self.msg = ""
        self._lock = threading.RLock()
        self._last_trackir_look: bool | None = None
        self._recover_previous()

    def _recover_previous(self) -> None:
        """上次异常退出（未还原）时，把仍指向旧虚拟手柄的存档恢复原 token 与原操控配置。"""
        try:
            if not self.state_file.is_file():
                return
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            old_token = str(data.get("token") or "")
            orig = data.get("orig") if isinstance(data.get("orig"), dict) else {}
            prof = data.get("profile") if isinstance(data.get("profile"), dict) else {}
            if old_token and old_token in self._tokens:
                self.orig = {str(k): str(v) for k, v in orig.items() if v is not None}
                self.prof_orig = {str(k): {str(a): str(b) for a, b in v.items()}
                                  for k, v in prof.items() if isinstance(v, dict)}
                return
            for path_s in set(orig) | set(prof):
                p = Path(str(path_s))
                if not p.is_file():
                    continue
                try:
                    raw = p.read_bytes()
                    out = raw
                    if self._token_of(out) in self._tokens and orig.get(path_s) is not None:
                        out = self._sub_token(out, str(orig[path_s]))
                    po = prof.get(path_s)
                    if isinstance(po, dict) and po:
                        out, _ = self._restore_profile(out, {str(k): str(v) for k, v in po.items()})
                    if out != raw:
                        self._write_atomic(p, out)
                        log("已恢复上次遗留的欧卡2 手柄设置: %s" % p)
                except Exception:
                    pass
            self.state_file.unlink()
        except Exception:
            pass

    def _save_state(self) -> None:
        # 巡检每 1.5 秒会调用一次：内容未变化时不要反复写盘
        payload = json.dumps({"token": self.token, "orig": self.orig, "profile": self.prof_orig},
                             ensure_ascii=False, indent=1)
        try:
            if self.state_file.is_file() and self.state_file.read_text(encoding="utf-8") == payload:
                return
        except Exception:
            pass
        try:
            self.state_file.write_text(payload, encoding="utf-8")
        except Exception:
            pass

    @classmethod
    def _trackir_look_allowed(cls) -> bool:
        """是否允许把 TrackIR 三行临时改写为右摇杆「绝对视角」。

        PW_TRACKIR_LOOK=on/off 可强制开关；默认 auto：检测到 opentrack / TrackIR 等
        头部追踪软件正在运行时不占用 TrackIR 轴，保留真正的头部追踪。
        """
        mode = os.environ.get("PW_TRACKIR_LOOK", "auto").strip().lower()
        if mode in ("0", "off", "false", "no"):
            return False
        if mode in ("1", "on", "true", "yes"):
            return True
        try:
            return not _headtrack_software_running()
        except Exception:
            return False

    @classmethod
    def _token_of(cls, raw: bytes) -> str | None:
        m = cls.DEV_RE.search(raw)
        if not m:
            return None
        return m.group(2).decode("utf-8", "replace")

    @classmethod
    def _sub_token(cls, raw: bytes, token: str) -> bytes:
        return cls.DEV_RE.sub(
            lambda m: m.group(1) + token.encode("utf-8") + m.group(3), raw)

    @staticmethod
    def _write_atomic(path: Path, data: bytes) -> None:
        tmp = path.with_name(path.name + ".pw_tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, path)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass

    @classmethod
    def _apply_profile(cls, raw: bytes, orig: dict[str, str],
                       apply_trackir: bool = True) -> tuple[bytes, int]:
        """把操控相关的输入/常量校正为虚拟手柄最佳值；orig 记录首次见到的原值。

        TrackIR 三行只在 apply_trackir=True 时借用为右摇杆绝对视角；它们的原值始终先记录，
        且绝不把 CrystalWheel 自己写入的改写值当成用户原值（旧版本残留会被还原为默认绑定）。
        """
        out = raw
        n = 0
        # 先整理 TrackIR 三行的原值：历史版本可能把改写值写进了还原基线/残留存档里。
        for key, rx, forced in cls.PAD_LINES:
            if key not in cls.TRACKIR_KEYS or callable(forced):
                continue
            forced_s = forced.decode("utf-8", "replace")
            if orig.get(key) == forced_s:
                orig[key] = cls.TRACKIR_DEFAULTS[key]
            if key in orig:
                continue
            m = rx.search(raw)
            if not m:
                continue
            cur = m.group(2).decode("utf-8", "replace")
            orig[key] = cls.TRACKIR_DEFAULTS[key] if cur == forced_s else cur
        for key, rx, forced in cls.PAD_LINES:
            m = rx.search(out)
            if not m:
                continue
            want = forced(m.group(2)) if callable(forced) else forced
            if key in cls.TRACKIR_KEYS and not apply_trackir:
                # 不借用 TrackIR 轴：若存档里仍是我们上次留下的改写值，立即还原。
                old = orig.get(key)
                if old is not None and m.group(2) == want and m.group(2) != old.encode("utf-8"):
                    out = rx.sub(lambda mm, o=old.encode("utf-8"): mm.group(1) + o + mm.group(3), out, count=1)
                    n += 1
                continue
            if m.group(2) == want:
                continue
            if key not in orig:
                orig[key] = m.group(2).decode("utf-8", "replace")
            out = rx.sub(lambda mm, f=want: mm.group(1) + f + mm.group(3), out, count=1)
            n += 1
        for key, rx, forced, trigger in cls.PAD_FIX_ONLY:
            m = rx.search(out)
            if not m or m.group(2) == forced or not trigger.search(m.group(2)):
                continue
            out = rx.sub(lambda mm, f=forced: mm.group(1) + f + mm.group(3), out, count=1)
            n += 1
        return out, n

    @classmethod
    def _restore_profile(cls, raw: bytes, orig: dict[str, str]) -> tuple[bytes, int]:
        """只还原当前仍是我们写入值的项（用户在游戏里改过的设置保留不动）。"""
        out = raw
        n = 0
        for key, rx, forced in cls.PAD_LINES:
            old = orig.get(key)
            m = rx.search(out)
            if not m:
                continue
            if key in cls.TRACKIR_KEYS and not callable(forced):
                forced_s = forced.decode("utf-8", "replace")
                default_s = cls.TRACKIR_DEFAULTS[key]
                # 旧状态里可能把改写值记成了“原值”：这种基线必须按默认绑定处理。
                if old == forced_s:
                    old = default_s
                if old is None:
                    # 没有任何原值记录但仍是我们的改写值：还原为欧卡2 默认头部追踪绑定。
                    if m.group(2) == forced and m.group(2) != default_s.encode("utf-8"):
                        out = rx.sub(lambda mm, o=default_s.encode("utf-8"): mm.group(1) + o + mm.group(3), out, count=1)
                        n += 1
                    continue
            if old is None:
                continue
            old_b = old.encode("utf-8")
            want = forced(old_b) if callable(forced) else forced
            if m.group(2) != want or m.group(2) == old_b:
                continue
            out = rx.sub(lambda mm, o=old_b: mm.group(1) + o + mm.group(3), out, count=1)
            n += 1
        return out, n

    def ensure(self) -> str:
        with self._lock:
            return self._ensure_locked()

    def _ensure_locked(self) -> str:
        files = find_ets2_controls_files()
        if not self.device_token:
            self.msg = "欧卡2：未识别到虚拟手柄，请在游戏里手动选择控制器"
            return self.msg
        if not files:
            self.msg = "欧卡2：未找到存档（运行过一次欧卡2 后自动生效）"
            return self.msg
        running = _ets2_running()
        enforce = os.environ.get("PW_KEEP_GAME_CONTROLS") != "1"
        changed = 0
        failed = 0
        mapped = 0
        trackir_look = self._trackir_look_allowed()
        if self._last_trackir_look != trackir_look:
            self._last_trackir_look = trackir_look
            if trackir_look:
                log("未检测到头部追踪软件：视野操控临时借用 TrackIR 轴（退出时还原）")
            else:
                log("保留 TrackIR 头部追踪：不占用头部追踪轴（检测到 opentrack / TrackIR 等软件，或已禁用）")
        for f in files:
            key = str(f)
            try:
                raw = f.read_bytes()
                cur = self._token_of(raw)
                if cur is None:
                    continue
                out = raw
                tok_changed = False
                if cur != self.device_token:
                    if key not in self.orig:
                        self.orig[key] = cur
                    out = self._sub_token(out, self.device_token)
                    tok_changed = True
                if enforce:
                    po = self.prof_orig.get(key)
                    if po is None:
                        po = {}
                    out, nlines = self._apply_profile(out, po, apply_trackir=trackir_look)
                    if nlines:
                        mapped += nlines
                    if po and po != self.prof_orig.get(key):
                        self.prof_orig[key] = po
                    if cur == self.device_token and key not in self.orig:
                        # 存档原本已是 XInput 目标态（不是本次从 Di8 切过来的）：
                        # 以校正后的 XInput 映射作为还原基线，避免退出时还原成旧 Di8 的 joy.z。
                        # 但 TrackIR 三行绝不进这个基线：否则会把改写值当成原值永久固化。
                        base = {}
                        for pkey, rx, _forced in self.PAD_LINES:
                            if pkey in self.TRACKIR_KEYS:
                                continue
                            mm = rx.search(out)
                            if mm:
                                base[pkey] = mm.group(2).decode("utf-8", "replace")
                        for tk in self.TRACKIR_KEYS:
                            if tk in po:
                                base[tk] = po[tk]
                        if base != self.prof_orig.get(key):
                            self.prof_orig[key] = base
                if out != raw:
                    self._write_atomic(f, out)
                    if tok_changed:
                        changed += 1
                        log("欧卡2 手柄已自动切换: %s" % f.name)
            except Exception as exc:
                failed += 1
                log("欧卡2 自动切换失败 %s: %r" % (f, exc))
        if mapped:
            log("欧卡2 操控映射已校正: 绝对值转向(回中即回正) + XInput 线性油门/刹车（%d 项）" % mapped)
        self._save_state()
        if failed and not changed:
            self.msg = "欧卡2：自动切换失败（请检查存档文件权限）"
        elif running:
            self.msg = ("欧卡2：检测到游戏正在运行，请重启游戏后生效（虚拟手柄 %s）"
                        % self.device_token)
        else:
            self.msg = ("欧卡2：已自动切换到本程序虚拟手柄（%s）" % self.device_token)
        return self.msg

    def restore(self) -> None:
        with self._lock:
            self._restore_locked()

    def _restore_locked(self) -> None:
        for key in list(set(self.orig) | set(self.prof_orig)):
            p = Path(key)
            if not p.is_file():
                continue
            try:
                raw = p.read_bytes()
                out = raw
                if key in self.orig and self._token_of(out) in self._tokens:
                    out = self._sub_token(out, self.orig[key])
                if key in self.prof_orig:
                    out, _ = self._restore_profile(out, self.prof_orig[key])
                if out != raw:
                    self._write_atomic(p, out)
                    log("已恢复欧卡2 原手柄设置: %s" % p)
            except Exception:
                pass
        self.orig = {}
        self.prof_orig = {}
        try:
            if self.state_file.exists():
                self.state_file.unlink()
        except Exception:
            pass


# ---------------- 虚拟手柄 ----------------
# 键盘兼容模式（不插虚拟手柄）：欧卡2 默认键盘驾驶键（← / → 转向，W 油门，S 刹车）
KB_SCAN = {"left": 0x4B, "right": 0x4D, "thr": 0x11, "brk": 0x1F}
KB_EXT = {"left", "right"}


class PadController:
    def __init__(self, mode: str = "pad") -> None:
        """mode="pad"：虚拟 Xbox 360 手柄（默认）；"keyboard"：键盘兼容模式（不创建任何手柄）。"""
        self.mode = "keyboard" if mode == "keyboard" else "pad"
        self.pad = None
        self.di_token = ""
        self.di_path = ""
        self.di_index = 0
        # 雨刷档位：SCS 遥测只给 wipers 布尔值，档位由手机点按次数推进、以遥测布尔值兜底归零
        self.wiper_stage = 0         # 0=关 1=间歇 2=慢 3=中 4=快
        self.wiper_hold_until = 0.0
        self.pressed: set[str] = set()
        self.keys: set[str] = set()
        self.keymap: dict[str, str] = dict(DEFAULT_KEYMAP)
        self.held_key_ids: set[str] = set()
        self.lx = 0.0
        self.thr = 0.0
        self.brk = 0.0
        self.vx = 0.0   # 视野水平（右为正）
        self.vy = 0.0   # 视野垂直（上为正）
        self._kb: dict[str, bool] = {}
        self._last_sig = None  # 上一包输出签名：重复包直接跳过 IOCTL / 扫描码
        if self.mode == "keyboard":
            return
        before: set[str] = set()
        try:
            before = {d["guid"] for d in di_enum_gamepads()}
        except Exception as exc:
            log("DirectInput 预枚举失败: %r" % (exc,))
        self.pad, diag = ensure_vigem_ready()
        if self.pad is None:
            if "未检测到 ViGEmBus" in diag:
                fatal("虚拟 Xbox 360 手柄创建失败：%s\n"
                      "请先在电脑上安装 ViGEmBus 驱动（https://github.com/ViGEm/ViGEmBus/releases），"
                      "安装后点「重试启动」即可，无需重启电脑。" % diag)
            fatal("虚拟 Xbox 360 手柄创建失败：%s\n"
                  "ViGEmBus 驱动服务可能暂时未就绪（常见于开机 / 休眠唤醒 / 驱动瞬断），"
                  "程序已自动尝试恢复。请先点「重试启动」；若仍失败，按 Win+R 输入 services.msc "
                  "找到 ViGEmBus 点「启动」（或重启电脑），不必重装本程序。" % diag)
        self._prime_zero()
        try:
            self.di_index = int(self.pad.get_index())
        except Exception:
            self.di_index = 0
        self._resolve_di_identity(before)

    def _prime_zero(self) -> None:
        """把虚拟手柄真正归零。

        vgamepad 构造时会先发一帧全 0 报告；ViGEmBus 对与上一帧完全相同的报告会去重，
        而驱动初始轴值并不是 0（实测 LX=-3356 LY=-1869 RX=-3255 RY=-848），
        结果全 0 的更新被丢弃、虚拟手柄一直漂移（右摇杆偏转 → 进游戏后视角自动偏/放大）。
        先发一帧非零报告打破去重，再发全 0 报告让设备真正回到中位。
        """
        p = self.pad
        try:
            p.reset()
            p.left_joystick(x_value=1, y_value=0)
            p.update()
            p.reset()
            p.left_joystick(x_value=0, y_value=0)
            p.right_joystick(x_value=0, y_value=0)
            p.left_trigger(value=0)
            p.right_trigger(value=0)
            p.update()
        except Exception as exc:
            log("虚拟手柄归零失败: %r" % (exc,))

    def _resolve_di_identity(self, before: set[str]) -> None:
        """创建手柄后，对比 DirectInput 列表找出本程序的新手柄并拼出欧卡2 使用的 token。"""
        expected_ig = "&ig_%02x#" % ((self.di_index - 1) * 3) if self.di_index > 0 else ""
        candidate = None
        for _ in range(25):
            try:
                devs = di_enum_gamepads()
            except Exception as exc:
                log("DirectInput 枚举失败: %r" % (exc,))
                break
            new = [d for d in devs if d["guid"] not in before]
            if new:
                if expected_ig:
                    for d in new:
                        if expected_ig in d.get("path", "").lower():
                            candidate = d
                            break
                if candidate is None:
                    xbox = [d for d in new if "XBOX 360" in d.get("name", "").upper()]
                    candidate = (xbox or new)[0]
                break
            time.sleep(0.12)
        if candidate:
            self.di_token = "di8.'%s|%s'" % (candidate["guid"], candidate["product"])
            self.di_path = candidate.get("path", "")
            log("本程序虚拟手柄的 DirectInput 标识: %s" % self.di_token)
        else:
            log("未能识别虚拟手柄的 DirectInput 标识，欧卡2 自动切换不可用")

    def _kb_set(self, name: str, on: bool) -> None:
        if self._kb.get(name, False) == on:
            return
        self._kb[name] = on
        send_key_scan(KB_SCAN[name], up=not on, ext=(name in KB_EXT))

    def _kb_release_all(self) -> None:
        for name in list(self._kb):
            if self._kb.get(name):
                self._kb[name] = False
                try:
                    send_key_scan(KB_SCAN[name], up=True, ext=(name in KB_EXT))
                except Exception:
                    pass
        self._kb.clear()

    def set_keymap(self, raw) -> bool:
        """更新动作→键盘键映射；正在按住的键先松开，下一帧状态包会按新映射重按。"""
        new = clean_keymap(raw)
        if new == self.keymap:
            return False
        try:
            self._release_held_keys()
        except Exception as exc:
            log("按键映射切换释放旧键失败: %r" % (exc,))
        self.keymap = new
        self._last_sig = None
        return True

    def _release_held_keys(self) -> None:
        for kid in list(self.held_key_ids):
            d = KEY_DEFS.get(kid)
            if d:
                send_key_scan(d[0], up=True, ext=d[1])
        self.held_key_ids.clear()

    def _sync_keys(self) -> None:
        """按当前映射把 self.keys（动作集合）同步为物理按键按下/松开（同键多动作不会误松）。"""
        phys: set[str] = set()
        for a in self.keys:
            kid = self.keymap.get(a)
            if kid in KEY_DEFS:
                phys.add(kid)
        wipers_key = self.keymap.get("wipers")
        for kid in phys - self.held_key_ids:
            d = KEY_DEFS[kid]
            send_key_scan(d[0], up=False, ext=d[1])
            # 雨刷按键按档位循环：0 关 → 1 间歇 → 2 慢 → 3 中 → 4 快 → 0 关
            if kid == wipers_key:
                self.wiper_stage = (self.wiper_stage + 1) % 5
                self.wiper_hold_until = time.monotonic() + 0.45
        for kid in self.held_key_ids - phys:
            d = KEY_DEFS[kid]
            send_key_scan(d[0], up=True, ext=d[1])
        self.held_key_ids = phys

    def release_all(self) -> None:
        self.lx = self.thr = self.brk = 0.0
        self.vx = self.vy = 0.0
        if self.mode == "keyboard":
            try:
                self._kb_release_all()
            except Exception as exc:
                log("键盘兼容模式回中失败: %r" % (exc,))
            try:
                self._release_held_keys()
            except Exception as exc:
                log("键盘兼容模式功能键释放失败: %r" % (exc,))
            self.keys.clear()
            self.pressed.clear()
            return
        try:
            for b in list(self.pressed):
                try:
                    self.pad.release_button(BTN_MAP[b])
                except Exception:
                    pass
            self.pressed.clear()
            try:
                self._release_held_keys()
            except Exception as exc:
                log("功能键释放失败: %r" % (exc,))
            self.keys.clear()
            # 用 reset() 清掉全部按键位，再把所有轴显式写 0 后发送
            self.pad.reset()
            self.pad.left_joystick(x_value=0, y_value=0)
            self.pad.right_joystick(x_value=0, y_value=0)
            self.pad.left_trigger(value=0)
            self.pad.right_trigger(value=0)
            self.pad.update()
        except Exception as exc:
            log("手柄回中失败: %r" % (exc,))


    def apply(self, st: dict) -> bool:
        lx = clamp(num(st.get("lx")), -1.0, 1.0)
        thr = clamp(num(st.get("thr")), 0.0, 1.0)
        brk = clamp(num(st.get("brk")), 0.0, 1.0)
        vx = clamp(num(st.get("vx")), -1.0, 1.0)
        vy = clamp(num(st.get("vy")), -1.0, 1.0)
        raw_btn = st.get("btn")
        raw_pad = {b for b in (raw_btn if isinstance(raw_btn, list) else []) if b in PAD_SAFE_BTNS}
        raw_keys = st.get("keys")
        raw_key_acts = {k for k in (raw_keys if isinstance(raw_keys, list) else []) if isinstance(k, str)
                        and k in self.keymap and not k.startswith("gear")}
        # 左右转向灯按当前映射分流：PAD_LB/PAD_RB 走虚拟手柄 LB/RB，改成键盘键则走扫描码注入
        btn, keys = set(), set()
        for a in raw_pad | raw_key_acts:
            kid = self.keymap.get(a, "")
            if a in PAD_SAFE_BTNS and kid in PAD_KEY_IDS:
                btn.add(a)
            elif kid in KEY_DEFS:
                keys.add(a)
        # 输出量化到手柄实际分辨率后再去重：高刷手机连发相同包时不再反复打 ViGEmBus IOCTL
        sig = (int(round(lx * 32767)), int(round(thr * 255)), int(round(brk * 255)),
               int(round(vx * 32767)), int(round(vy * 32767)),
               frozenset(btn), frozenset(keys))
        if sig == getattr(self, "_last_sig", None):
            return True
        if self.mode == "keyboard":
            try:
                # 模拟量 → 方向键 / W / S（数字量，带迟滞避免在阈值附近抖动）
                cur_l = self._kb.get("left", False)
                cur_r = self._kb.get("right", False)
                self._kb_set("left", lx < -(0.08 if cur_l else 0.16))
                self._kb_set("right", lx > (0.08 if cur_r else 0.16))
                cur_t = self._kb.get("thr", False)
                self._kb_set("thr", thr > (0.03 if cur_t else 0.07))
                cur_b = self._kb.get("brk", False)
                self._kb_set("brk", brk > (0.03 if cur_b else 0.07))
            except Exception as exc:
                log("键盘兼容模式输出异常: %r" % (exc,))
                self._last_sig = None
                return False
            self.lx, self.thr, self.brk = lx, thr, brk
            self.vx = self.vy = 0.0   # 键盘兼容模式不支持右摇杆视野
            self.pressed = btn
            self.keys = keys
            try:
                self._sync_keys()
            except Exception as exc:
                # 扫描码注入可能被安全软件拦截；只记日志，不能让 WebSocket 崩溃或误驱动重建
                log("键盘兼容模式快捷键注入异常: %r" % (exc,))
            self._last_sig = sig
            return True
        try:
            # 左摇杆 X：转向；RT：油门；LT：刹车；右摇杆：视野（绝对角度，由 TrackIR 变量承载）
            self.pad.left_joystick(x_value=int(round(lx * 32767)), y_value=0)
            self.pad.right_joystick(x_value=int(round(vx * 32767)), y_value=int(round(vy * 32767)))
            self.pad.right_trigger(value=int(round(thr * 255)))
            self.pad.left_trigger(value=int(round(brk * 255)))
            for b in btn - self.pressed:
                self.pad.press_button(BTN_MAP[b])
            for b in self.pressed - btn:
                self.pad.release_button(BTN_MAP[b])
            self.pad.update()
        except Exception as exc:
            log("手柄输出异常: %r" % (exc,))
            self._last_sig = None
            return False
        self.lx, self.thr, self.brk = lx, thr, brk
        self.vx, self.vy = vx, vy
        self.pressed = btn
        # 键盘快捷键：按动作集合 → 物理键集合做差量，重复状态不重复注入
        self.keys = keys
        try:
            self._sync_keys()
        except Exception as exc:
            log("功能键扫描码注入异常: %r" % (exc,))
        self._last_sig = sig
        return True


def release_button_safe(pad: PadController) -> None:
    try:
        pad.release_all()
    except Exception:
        pass


# ---------------- 网络 / 状态 ----------------
class Hub:
    def __init__(self) -> None:
        self.beyondcab: dict = {"found": False, "version": "", "conflict": False, "path": ""}
        self.beyondcab_resolved = False
        self.notice = ""
        mode = "pad"
        if os.environ.get("PW_UI_DEMO"):
            if os.environ.get("PW_FORCE_SAFE") == "1":
                self.beyondcab = {"found": True, "version": "1.4.7", "conflict": True, "path": "demo"}
                mode = "keyboard"
        else:
            try:
                self.beyondcab = detect_beyondcab()
                if self.beyondcab.get("found"):
                    log("BeyondCab 检测: 版本 %s，%s（%s）" % (
                        self.beyondcab.get("version") or "未知",
                        "与虚拟手柄冲突" if self.beyondcab.get("conflict") else "兼容",
                        self.beyondcab.get("path") or ""))
            except Exception as exc:
                log("BeyondCab 检测失败: %r" % (exc,))
            if self.beyondcab.get("conflict"):
                if os.environ.get("PW_FORCE_PAD") == "1":
                    log("检测到旧版 BeyondCab，但 PW_FORCE_PAD=1，仍强制使用虚拟手柄（可能闪退）")
                else:
                    mode = "keyboard"
        self.pad_mode = mode
        self.pad_lock = threading.RLock()
        self.pad = PadController(mode)
        self.pair = secrets.token_hex(3).upper()  # 6 位配对码
        self.ip = "127.0.0.1"
        self.lan_ips: list[str] = []
        self.usb_ips: list[str] = []      # USB 网络共享（RNDIS）网卡地址
        self.usb_link: str = "wifi"       # 当前期望的连接方式：wifi / usb / adb
        self.https_port = 8443
        self.panel_port = 8080
        self.ws = None
        self.clients: set = set()   # 允许同一配对码下多台设备同时连接，避免互踢导致反复重连连不上
        self.discovery_ok = True
        self.connected = False
        self.last_seen = 0.0
        self.phone_addr = ""
        self.diag_mobile: dict = {}     # 最近一次手机端主动提交的诊断片段（仅用户点击时产生）
        self.diag_user_note: str = ""   # 用户填写的错误描述
        self.gear = "N"             # 当前指令挡位（D/N/R）：gear_loop 按它与 gear_target 的差逐级拨
        self.gear_target = "N"      # 手机换挡滑块目标挡位：gear_loop 逐级点按升/降档键
        self.gear_actual = "N"      # 遥测读到的游戏真实挡位（无遥测时沿用上次）
        self.gear_manual_until = 0.0  # 手动换挡保护截止时间（monotonic）
        self.stop_event: asyncio.Event | None = None
        self.ets2: Ets2AutoSwitch | None = None
        self.ets2_msg = ""
        self.telemetry = TelemetryReader()
        self.telemetry_now: dict = {"state": "off"}
        self.tele_deploy: dict = {"state": "skip", "restart": False, "msg": ""}
        if not os.environ.get("PW_UI_DEMO"):
            try:
                self.tele_deploy = deploy_telemetry_plugin()
                log(self.tele_deploy.get("msg") or self.tele_deploy.get("state", ""))
            except Exception as exc:
                log("遥测插件部署异常: %r" % (exc,))
        self._init_ets2_autoswitch()
        self._update_notice()

    def _update_notice(self) -> None:
        if self.pad_mode != "keyboard":
            self.notice = ""
            return
        ver = str((self.beyondcab or {}).get("version") or "旧版")
        if self.beyondcab_resolved:
            self.notice = (
                f"已检测到 BeyondCab {ver}（已修复该闪退问题）。重启 {APP_NAME} 后会自动恢复虚拟 Xbox 手柄"
                "（模拟量转向 / 油门 / 刹车）；当前这局仍使用键盘兼容模式。")
        else:
            self.notice = (
                f"防护模式：检测到旧版 BeyondCab {ver}。它与虚拟手柄同时使用会触发欧卡2 闪退"
                "（BeyondCab 1.6.0 已修复），已自动暂停虚拟手柄并改用键盘驾驶兼容模式："
                "←/→ 转向、W 油门、S 刹车（数字量，功能键与换挡仍走键盘）。"
                "把 BeyondCab 升级到 1.6.0 后重启本程序即可恢复虚拟手柄："
                "游戏内 Ctrl+F7 → 常规 → 更新，或打开 github.com/Ku3rb1s/BeyondCab/releases/latest 。")

    def _init_ets2_autoswitch(self) -> None:
        if os.environ.get("PW_UI_DEMO"):
            if self.pad_mode == "keyboard":
                ver = str((self.beyondcab or {}).get("version") or "旧版")
                self.ets2_msg = f"兼容模式：检测到 BeyondCab {ver}，已暂停虚拟手柄（键盘驾驶，不会闪退）"
            else:
                self.ets2_msg = "欧卡2：已自动切换到本程序虚拟手柄"
            return
        if self.pad_mode == "keyboard":
            # 兼容模式：不创建虚拟手柄，也不改写 controls.sii；
            # 仅清理上次异常退出可能遗留的虚拟手柄设备名（恢复为原手柄）。
            try:
                Ets2AutoSwitch("", 0)
            except Exception as exc:
                log("清理欧卡2 手柄残留失败: %r" % (exc,))
            ver = str((self.beyondcab or {}).get("version") or "旧版")
            self.ets2_msg = f"兼容模式：检测到 BeyondCab {ver}，已暂停虚拟手柄（键盘驾驶，不会闪退）"
            log("欧卡2 自动切换: " + self.ets2_msg)
            return
        token = getattr(self.pad, "di_token", "")
        pad_index = getattr(self.pad, "di_index", 1)
        if not token or not (1 <= int(pad_index or 0) <= 4):
            self.ets2_msg = "欧卡2：未识别到虚拟手柄 XInput 槽位，请在游戏里手动选择控制器"
            log("欧卡2 自动切换: " + self.ets2_msg)
            return
        try:
            self.ets2 = Ets2AutoSwitch(token, pad_index)
            self.ets2_msg = self.ets2.ensure()
            log("欧卡2 自动切换: " + self.ets2_msg)
        except Exception as exc:
            log("欧卡2 自动切换初始化失败: %r" % (exc,))
            self.ets2 = None
            self.ets2_msg = "欧卡2：自动切换初始化失败"

    def recover_pad(self) -> bool:
        """运行中 ViGEmBus 瞬断后自动重建虚拟手柄，避免用户必须重启软件或电脑。"""
        if self.pad_mode != "pad":
            return False
        log("检测到虚拟手柄输出异常，尝试自动恢复 ViGEmBus…")
        with self.pad_lock:
            try:
                self.pad.release_all()
            except Exception:
                pass
            old_keymap = dict(self.pad.keymap)
            try:
                new_pad = PadController(self.pad_mode)
            except SystemExit:
                log("虚拟手柄自动恢复失败：" + (FATAL_MSG or ""))
                return False
            except Exception as exc:
                log("虚拟手柄自动恢复失败: %r" % (exc,))
                return False
            new_pad.set_keymap(old_keymap)
            old_pad = self.pad
            self.pad = new_pad
            try:
                old_pad.pad = None  # 避免旧对象析构时再次操作已重建的 VBUS
            except Exception:
                pass
            token = getattr(new_pad, "di_token", "")
            if token:
                try:
                    self.ets2 = Ets2AutoSwitch(token, getattr(new_pad, "di_index", 1))
                    self.ets2_msg = self.ets2.ensure()
                except Exception as exc:
                    log("恢复后欧卡2 自动切换初始化失败: %r" % (exc,))
            log("虚拟手柄已自动恢复")
            return True

    @property
    def url(self) -> str:
        link = getattr(self, "usb_link", "wifi")
        if link == "adb":
            return f"https://127.0.0.1:{self.https_port}/?p={self.pair}"
        if link == "usb" and getattr(self, "usb_ips", []):
            return f"https://{self.usb_ips[0]}:{self.https_port}/?p={self.pair}"
        return f"https://{self.ip}:{self.https_port}/?p={self.pair}"


async def ws_handler(request: web.Request) -> web.StreamResponse:
    hub: Hub = request.app["hub"]
    p = (request.query.get("p") or "").strip().upper()
    if p != hub.pair:
        return web.Response(status=403, text="配对码无效，请重新扫描电脑端面板上的二维码。", charset="utf-8")
    ws = web.WebSocketResponse(heartbeat=20.0, max_msg_size=8192)
    await ws.prepare(request)
    try:
        # 关闭 Nagle 算法，避免小状态包被合并延迟（降低油门/刹车手感延迟）
        sock = request.transport.get_extra_info("socket")
        if sock is not None:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except Exception:
        pass

    # 旧实现会把上一台设备强制 close(4000)，手机端 1.2s 后自动重连又把新设备踢掉，
    # 两台设备（或同一手机重复打开页面）会陷入互踢死循环，表现为「连不上 / 一直重连中」。
    # 改为多客户端并存：所有设备共享状态并接收遥测，谁操作谁控制，互不踢线。
    hub.clients.add(ws)
    hub.ws = ws
    hub.connected = True
    hub.last_seen = time.monotonic()
    hub.phone_addr = request.remote or ""
    log(f"手机已连接: {hub.phone_addr}")
    try:
        await ws.send_json({"type": "hello", "ok": True, "pair": hub.pair, "mode": hub.pad_mode,
                            "app": APP_NAME, "ver": "2.1.1"})
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except (ValueError, TypeError):
                    continue
                if isinstance(data, dict):
                    if data.get("type") == "keymap":
                        if hub.pad.set_keymap(data.get("map")):
                            log("按键映射已更新: " + ", ".join(
                                f"{a}={k}" for a, k in sorted(hub.pad.keymap.items())))
                        continue
                    if data.get("type") == "ping":
                        await ws.send_json({"type": "pong", "t": data.get("t")})
                        continue
                    if data.get("type") == "diag":
                        # 仅由手机端「上传诊断日志」按钮主动触发
                        mob = data.get("data")
                        if isinstance(mob, dict):
                            hub.diag_mobile = dict(list(mob.items())[:40])
                        note = str(data.get("user_note") or "")[:diagnostics.MAX_NOTE_LEN] if diagnostics else ""
                        if note:
                            hub.diag_user_note = note
                        log("收到手机端诊断片段（用户主动提交）")
                        await ws.send_json({"type": "diag_ack", "ok": True})
                        continue
                    with hub.pad_lock:
                        ok = hub.pad.apply(data)
                    if not ok and hub.pad_mode == "pad":
                        hub._pad_fail = getattr(hub, "_pad_fail", 0) + 1
                        if (hub._pad_fail >= 12
                                and not getattr(hub, "_pad_recovering", False)
                                and time.monotonic() - getattr(hub, "_pad_recover_at", 0.0) > 10.0):
                            hub._pad_fail = 0
                            hub._pad_recover_at = time.monotonic()
                            hub._pad_recovering = True

                            def _recover_async():
                                try:
                                    hub.recover_pad()
                                finally:
                                    hub._pad_recovering = False

                            # 放到后台线程，避免 DirectInput 枚举 / 驱动重建阻塞事件循环造成方向盘卡顿
                            threading.Thread(target=_recover_async, name="pw-pad-recover", daemon=True).start()
                    else:
                        hub._pad_fail = 0
                    g = str(data.get("gear") or "").strip().upper()
                    if g in GEAR_POS and g != hub.gear_target:
                        hub.gear_target = g
                        # 从游戏真实挡位起步逐级拨，避免上一次乐观推进留下的错位导致少拨/多拨
                        hub.gear = hub.gear_actual
                        hub.gear_manual_until = time.monotonic() + GEAR_MANUAL_HOLD
                    hub.last_seen = time.monotonic()
                    hub.connected = True
            elif msg.type == WSMsgType.ERROR:
                break
    finally:
        hub.clients.discard(ws)
        if hub.ws is ws:
            hub.ws = next(iter(hub.clients), None)
        if not hub.clients:
            if hub.connected:
                log("手机已断开，自动回中")
            hub.connected = False
            hub.pad.release_all()
    return ws


async def gear_loop(hub: Hub) -> None:
    """换挡：把当前挡位逐级拨到手机滑块目标挡位（每级点按一次升档右 Shift / 降档右 Ctrl）。"""
    while True:
        await asyncio.sleep(0.04)
        target = hub.gear_target
        if target == hub.gear:
            continue
        cur = GEAR_POS.get(hub.gear, 2)
        tgt = GEAR_POS.get(target, 2)
        step = 1 if tgt > cur else -1
        action = "gearup" if step > 0 else "geardown"
        nxt = cur + step
        send_action_key(action, True, hub.pad.keymap)
        await asyncio.sleep(0.07)
        send_action_key(action, False, hub.pad.keymap)
        hub.gear = target if nxt == tgt else ("R", "N", "D")[nxt]
        await asyncio.sleep(0.09)


async def telemetry_loop(hub: Hub) -> None:
    """每 100ms 读取一次欧卡2 遥测并推给手机端（没有手机连接时不读、不推）。"""
    while True:
        await asyncio.sleep(0.1)
        targets = [c for c in list(getattr(hub, "clients", ()) or ()) if not c.closed]
        if not targets:
            continue
        ws = targets[0]  # 遥测只读取一次，随后向全部在线设备广播
        try:
            data = hub.telemetry.read()
        except Exception as exc:
            log("遥测读取异常: %r" % (exc,))
            try:
                hub.telemetry.close()
            except Exception:
                pass
            data = {"state": "off"}
        if data.get("state") != "ok":
            dep = hub.tele_deploy or {}
            data["hint"] = dep.get("msg") or ""
            if dep.get("state") == "nogame":
                now = time.monotonic()
                if now - getattr(hub, "_tele_retry", 0.0) > 20.0:
                    hub._tele_retry = now
                    try:
                        # 扫描 Steam 库 / 部署插件可能耗时几十毫秒，放线程里避免卡住状态包
                        info = await asyncio.to_thread(deploy_telemetry_plugin)
                        if info.get("state") != "nogame":
                            hub.tele_deploy = info
                            log(info.get("msg") or "")
                    except Exception:
                        pass
        # 与游戏内实际挡位同步：gear 为 SCS 遥测的真实挡位（0=空挡、负数=R、正数=前进挡）。
        # 手动换挡保护期内（手机滑块刚拨动、游戏尚未完成换挡）绝不能把 gear_target 拉回旧挡位，
        # 否则 N→D 会在 gear_loop 发出升档键后的第一次遥测读取中被打回 N；
        # 只有「实际挡位已到达目标」或「保护期结束仍未到位」才以游戏实际挡位为准。
        if data.get("state") == "ok":
            g = data.get("gear")
            if isinstance(g, int):
                mode = "R" if g < 0 else ("N" if g == 0 else "D")
                hub.gear_actual = mode
                if mode == hub.gear_target or time.monotonic() >= hub.gear_manual_until:
                    hub.gear = mode
                    hub.gear_target = mode
                    hub.gear_manual_until = 0.0
        # 雨刷档位同步：遥测布尔值权威判定开/关，档位由手机按键循环推进；
        # 如果玩家直接在游戏里打开雨刷，则兜底为 1 档（间歇）
        if data.get("state") == "ok":
            pad = hub.pad
            w_on = bool(data.get("wipers"))
            now = time.monotonic()
            if not w_on:
                pad.wiper_stage = 0
            elif pad.wiper_stage <= 0 and now >= pad.wiper_hold_until:
                pad.wiper_stage = 1
            data["wiperStage"] = max(0, min(4, int(pad.wiper_stage))) if w_on else 0
        hub.telemetry_now = data
        for c in targets:
            try:
                await c.send_json({"type": "telemetry", "data": data})
            except Exception:
                pass


async def watchdog(hub: Hub) -> None:
    """1.5 秒没有收到状态包就视为断线并自动回中（对应"断线后转向和踏板自动松开"）。"""
    last_ets = 0.0
    last_bc = 0.0
    while True:
        await asyncio.sleep(0.1)
        if hub.connected and time.monotonic() - hub.last_seen > 1.5:
            hub.connected = False
            hub.pad.release_all()
        # 兼容模式：复查 BeyondCab 是否已升级（升到 1.6.0+ 后提示重启本程序恢复虚拟手柄）
        if (hub.pad_mode == "keyboard" and hub.beyondcab.get("conflict")
                and not hub.beyondcab_resolved and time.monotonic() - last_bc > 4.0):
            last_bc = time.monotonic()
            try:
                info = await asyncio.to_thread(detect_beyondcab)
                if info.get("found") and not info.get("conflict"):
                    hub.beyondcab = info
                    hub.beyondcab_resolved = True
                    hub._update_notice()
                    hub.ets2_msg = ("已检测到 BeyondCab %s：重启本程序即可恢复虚拟手柄模式"
                                    % (info.get("version") or "新版"))
                    log("BeyondCab 已升级: " + hub.ets2_msg)
            except Exception as exc:
                log("BeyondCab 复查失败: %r" % (exc,))
        # 欧卡2 自动切换巡检：游戏退出写回旧配置 / 启动本程序时游戏已在运行 都能自动纠正
        if hub.ets2 is not None and time.monotonic() - last_ets > 1.5:
            last_ets = time.monotonic()
            try:
                # 放到线程里巡检：读存档/扫进程可能在磁盘忙（OneDrive 同步、杀软扫描）时卡住几十毫秒，
                # 直接在事件循环里同步执行会让 WebSocket 状态包整体停顿，表现为游戏内方向盘一顿一顿。
                msg = await asyncio.to_thread(hub.ets2.ensure)
                if msg != hub.ets2_msg:
                    hub.ets2_msg = msg
                    log("欧卡2 自动切换状态: " + msg)
            except Exception as exc:
                log("欧卡2 自动切换巡检异常: %r" % (exc,))


# ---------------- 静态文件（手机端页面） ----------------
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8", ".json": "application/json",
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


async def index_handler(request: web.Request) -> web.StreamResponse:
    return serve_web("index.html")


async def web_handler(request: web.Request) -> web.StreamResponse:
    name = request.match_info.get("name", "")
    if "/" in name or "\\" in name or not name:
        raise web.HTTPNotFound()
    return serve_web(name)


def serve_web(name: str) -> web.StreamResponse:
    path = WEB_DIR / name
    if not path.is_file():
        raise web.HTTPNotFound()
    ctype = MIME.get(path.suffix.lower(), "application/octet-stream")
    return web.Response(body=path.read_bytes(), content_type=None,
                        headers={"Content-Type": ctype, "Cache-Control": "no-cache"})


async def favicon(request: web.Request) -> web.StreamResponse:
    return web.Response(status=204)


async def check_update_handler(request: web.Request) -> web.StreamResponse:
    """手动检查更新（手机设置页调用）：返回电脑端与手机 APK 的更新建议。"""
    if update_check is None:
        return web.json_response({"ok": False, "title": "暂时无法检查更新",
                                  "detail": "当前程序缺少更新检查模块。", "apk_hint": ""},
                                 headers={"Cache-Control": "no-store"})
    try:
        data = await asyncio.to_thread(update_check.check)
    except Exception as exc:
        data = {"ok": False, "title": "暂时无法检查更新",
                "detail": "检查更新失败：%s" % (exc,), "apk_hint": ""}
    return web.json_response(data, headers={"Cache-Control": "no-store"})


async def ets2_keymap_handler(request: web.Request) -> web.StreamResponse:
    """读取欧卡2 档案 controls.sii 的按键绑定，返回推荐映射供手机端一键同步。"""
    if ets2_keys is None:
        return web.json_response({"ok": False, "reason": "缺少游戏按键读取模块", "map": {}},
                                 headers={"Cache-Control": "no-store"})
    try:
        data = await asyncio.to_thread(ets2_keys.read_game_keymap, DEFAULT_KEYMAP)
    except Exception as exc:
        data = {"ok": False, "reason": "读取游戏按键失败：%s" % (exc,), "map": {}, "count": 0, "diff": {}}
    return web.json_response(data, headers={"Cache-Control": "no-store"})


# ---------------- 诊断与日志上报（仅用户主动点击时触发） ----------------
def _diag_auth(request: web.Request) -> bool:
    hub: Hub = request.app["hub"]
    return (request.query.get("p") or "").strip().upper() == hub.pair


def _diag_build(hub: Hub, mobile=None, user_note: str = "") -> dict:
    if diagnostics is None:
        return {}
    return diagnostics.build_report(
        data_dir=DATA_DIR, log_file=LOG_FILE, hub=hub,
        recent_events=list(DIAG_EVENTS),
        mobile=mobile if mobile is not None else (hub.diag_mobile or None),
        user_note=user_note or getattr(hub, "diag_user_note", ""),
    )


async def diagnostics_post_handler(request: web.Request) -> web.StreamResponse:
    """接收手机端诊断片段（含用户填写的错误描述），落盘前统一脱敏。"""
    if not _diag_auth(request):
        return web.json_response({"ok": False, "error": "配对码无效"}, status=403,
                                 headers={"Cache-Control": "no-store"})
    if diagnostics is None:
        return web.json_response({"ok": False, "error": "缺少诊断模块"}, status=503,
                                 headers={"Cache-Control": "no-store"})
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "请求格式错误"}, status=400,
                                 headers={"Cache-Control": "no-store"})
    if not isinstance(body, dict):
        return web.json_response({"ok": False, "error": "请求格式错误"}, status=400,
                                 headers={"Cache-Control": "no-store"})
    hub: Hub = request.app["hub"]
    mob = body.get("mobile")
    note = str(body.get("user_note") or "")[:diagnostics.MAX_NOTE_LEN]
    if isinstance(mob, dict):
        hub.diag_mobile = dict(list(mob.items())[:40])
    if note:
        hub.diag_user_note = note
    report = _diag_build(hub, mobile=hub.diag_mobile or None, user_note=note)
    txt_path, _ = diagnostics.save_report(report, DATA_DIR)
    log("已生成手机端诊断报告（用户主动提交，未自动上传）")
    return web.json_response({
        "ok": True, "report_id": txt_path.stem,
        "diag_code": report.get("diag_code") or "",
        "upload_configured": bool(diagnostics.load_upload_url(DATA_DIR)),
    }, headers={"Cache-Control": "no-store"})


async def diagnostics_report_handler(request: web.Request) -> web.StreamResponse:
    """返回脱敏后的诊断报告文本或 JSON，供手机端/桌面端复制与预览。"""
    if not _diag_auth(request):
        return web.json_response({"ok": False, "error": "配对码无效"}, status=403,
                                 headers={"Cache-Control": "no-store"})
    if diagnostics is None:
        return web.json_response({"ok": False, "error": "缺少诊断模块"}, status=503,
                                 headers={"Cache-Control": "no-store"})
    hub: Hub = request.app["hub"]
    note = (request.query.get("note") or "")[:diagnostics.MAX_NOTE_LEN]
    report = _diag_build(hub, user_note=note)
    if request.query.get("format") == "text":
        return web.Response(text=diagnostics.format_report(report), content_type="text/plain",
                            headers={"Cache-Control": "no-store"})
    safe_report = {k: v for k, v in report.items() if k != "screenshot_base64"}
    return web.json_response({
        "ok": True, "report": safe_report, "text": diagnostics.format_report(report),
        "issue_url": diagnostics.ISSUE_URL,
        "upload_configured": bool(diagnostics.load_upload_url(DATA_DIR)),
    }, headers={"Cache-Control": "no-store"})


async def diagnostics_network_handler(request: web.Request) -> web.StreamResponse:
    """手机端连接诊断页：返回地址、备选 IP、证书 SAN 与服务端状态（仅配对后可见）。"""
    if not _diag_auth(request):
        return web.json_response({"ok": False, "error": "配对码无效"}, status=403,
                                 headers={"Cache-Control": "no-store"})
    hub: Hub = request.app["hub"]
    san: list[str] = []
    cert_days = 0
    try:
        cert = x509.load_pem_x509_certificate((CERT_DIR / "cert.pem").read_bytes())
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)
        san = [str(x) for x in san]
        cert_days = max(0, (cert.not_valid_after_utc - dt.datetime.now(dt.timezone.utc)).days)
    except Exception:
        pass
    ets2_steer = {}
    try:
        for f in find_ets2_controls_files()[:1]:
            raw = f.read_bytes()
            m = Ets2AutoSwitch.PAD_LINES[[k for k, _, _ in Ets2AutoSwitch.PAD_LINES].index("mix:steering")][1].search(raw)
            mc = Ets2AutoSwitch.PAD_LINES[[k for k, _, _ in Ets2AutoSwitch.PAD_LINES].index("mix:j_steer_c")][1].search(raw)
            ets2_steer = {
                "file": f.name,
                "linear": bool(m and _STEER_CURVE_RE.search(m.group(2)) is None and b"pow(" not in m.group(2)),
                "steering": m.group(2).decode("utf-8", "replace")[:220] if m else "",
                "j_steer_c": mc.group(2).decode("utf-8", "replace")[:120] if mc else "",
            }
            break
    except Exception:
        pass
    return web.json_response({
        "ok": True,
        "ets2_steer": ets2_steer,
        "ip": getattr(hub, "ip", ""),
        "lan_ips": list(getattr(hub, "lan_ips", []) or []),
        "usb_ips": list(getattr(hub, "usb_ips", []) or []),
        "usb_link": getattr(hub, "usb_link", "wifi"),
        "adb_available": bool(usb_link and usb_link.find_adb()),
        "https_port": getattr(hub, "https_port", None),
        "panel_port": getattr(hub, "panel_port", None),
        "cert_san": san,
        "cert_days": cert_days,
        "discovery_ok": bool(getattr(hub, "discovery_ok", True)),
        "pad_mode": getattr(hub, "pad_mode", ""),
        "pad_index": int(getattr(getattr(hub, "pad", None), "di_index", 0) or 0),
        "pad_token": str(getattr(getattr(hub, "ets2", None), "device_token", "") or ""),
        "ets2_msg": str(getattr(hub, "ets2_msg", "") or ""),
        "connected": bool(getattr(hub, "connected", False)),
        "phone_addr": getattr(hub, "phone_addr", ""),
        "vigem_bus": diagnostics._vigem_state() if diagnostics else "unknown",
        "notice": getattr(hub, "notice", ""),
        "recent_events": [diagnostics.redact(x) for x in list(DIAG_EVENTS)[-12:]] if diagnostics else [],
    }, headers={"Cache-Control": "no-store"})


async def diagnostics_upload_handler(request: web.Request) -> web.StreamResponse:
    """用户确认后上传脱敏报告；未配置地址时只保存本地报告。"""
    if not _diag_auth(request):
        return web.json_response({"ok": False, "error": "配对码无效"}, status=403,
                                 headers={"Cache-Control": "no-store"})
    if diagnostics is None:
        return web.json_response({"ok": False, "error": "缺少诊断模块"}, status=503,
                                 headers={"Cache-Control": "no-store"})
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    hub: Hub = request.app["hub"]
    report = _diag_build(hub, user_note=str(body.get("user_note") or "")[:diagnostics.MAX_NOTE_LEN])
    result = await asyncio.to_thread(
        diagnostics.upload_report, report, DATA_DIR, str(body.get("endpoint") or ""))
    result["text"] = diagnostics.format_report(report)
    result["issue_url"] = diagnostics.ISSUE_URL
    return web.json_response(result, headers={"Cache-Control": "no-store"})


# ---------------- 电脑端面板（仅本机 127.0.0.1） ----------------
def qr_image(data: str):
    """生成二维码 PIL 图像（不依赖 Qt 图片插件，供桌面端直接转 QImage）。"""
    qr = qrcode.QRCode(border=2, box_size=8, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="#0b0f14", back_color="#ffffff").convert("RGB")


def qr_png(data: str) -> bytes:
    buf = io.BytesIO()
    qr_image(data).save(buf, format="PNG")
    return buf.getvalue()


async def panel_index(request: web.Request) -> web.StreamResponse:
    return web.Response(text=PANEL_HTML, content_type="text/html",
                        headers={"Cache-Control": "no-cache"})


async def panel_qr(request: web.Request) -> web.StreamResponse:
    hub: Hub = request.app["hub"]
    return web.Response(body=qr_png(hub.url), content_type="image/png",
                        headers={"Cache-Control": "no-store"})


async def panel_status(request: web.Request) -> web.StreamResponse:
    hub: Hub = request.app["hub"]
    pad = hub.pad
    return web.json_response({
        "connected": hub.connected,
        "phone": hub.phone_addr,
        "thr": round(pad.thr, 3),
        "brk": round(pad.brk, 3),
        "lx": round(pad.lx, 3),
        "vx": round(getattr(pad, "vx", 0.0), 3),
        "vy": round(getattr(pad, "vy", 0.0), 3),
        "btn": sorted(pad.pressed),
        "keys": sorted(getattr(pad, "keys", ())),
        "gear": hub.gear,
        "mode": getattr(hub, "pad_mode", "pad"),
        "telemetry": hub.telemetry_now if isinstance(hub.telemetry_now, dict) else {},
        "telemetry_msg": (hub.tele_deploy or {}).get("msg", ""),
        "beyondcab": (hub.beyondcab or {}).get("version") or "",
        "notice": getattr(hub, "notice", "") or "",
        "pair": hub.pair,
        "ip": hub.ip,
        "port": hub.https_port,
        "url": hub.url,
        "usb_ips": list(getattr(hub, "usb_ips", []) or []),
        "usb_link": getattr(hub, "usb_link", "wifi"),
        "adb_available": bool(usb_link and usb_link.find_adb()),
    })


async def panel_shutdown(request: web.Request) -> web.StreamResponse:
    hub: Hub = request.app["hub"]
    # 退出时清理 USB 反向端口映射，避免残留占用
    if usb_link and getattr(hub, "usb_link", "") == "adb":
        usb_link.adb_reverse_remove(hub.https_port)
    if hub.stop_event is not None:
        hub.stop_event.set()
    return web.json_response({"ok": True})


async def panel_usb_status(request: web.Request) -> web.StreamResponse:
    """USB 数据线连接状态：RNDIS 网卡地址 + 内置 adb 设备状态。"""
    hub: Hub = request.app["hub"]
    st = usb_link.usb_status(hub.https_port) if usb_link else {
        "adb_available": False, "adb_bundled": False, "adb_path": "",
        "devices": [], "usb_ips": [], "reverse_ok": False, "reverse_addr": "",
    }
    ips = list(dict.fromkeys(list(getattr(hub, "usb_ips", []) or []) + list(st.get("usb_ips") or [])))
    st["usb_ips"] = ips
    st["usb_link"] = getattr(hub, "usb_link", "wifi")
    st["https_port"] = hub.https_port
    st["pair"] = hub.pair
    st["wifi_url"] = hub.url
    st["usb_url"] = f"https://{ips[0]}:{hub.https_port}/?p={hub.pair}" if ips else ""
    st["adb_url"] = f"https://127.0.0.1:{hub.https_port}/?p={hub.pair}"
    return web.json_response(st, headers={"Cache-Control": "no-store"})


async def panel_usb_reverse(request: web.Request) -> web.StreamResponse:
    """一键建立 ADB USB 直连：adb reverse tcp:<port> tcp:<port>。"""
    hub: Hub = request.app["hub"]
    if not usb_link:
        return web.json_response({"ok": False, "error": "USB 模块不可用"}, status=500)
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    serial = str(body.get("serial") or "").strip()
    ok, msg = usb_link.adb_reverse(hub.https_port, serial)
    if ok:
        hub.usb_link = "adb"
        log("USB 数据线直连已建立：127.0.0.1:%d（%s）" % (hub.https_port, serial or "默认设备"))
    else:
        log("USB 直连失败：%s" % msg)
    return web.json_response({
        "ok": ok, "msg": msg,
        "addr": f"127.0.0.1:{hub.https_port}" if ok else "",
        "url": f"https://127.0.0.1:{hub.https_port}/?p={hub.pair}" if ok else "",
        "pair": hub.pair,
    })


async def panel_usb_reverse_remove(request: web.Request) -> web.StreamResponse:
    hub: Hub = request.app["hub"]
    if usb_link:
        usb_link.adb_reverse_remove(hub.https_port)
    if getattr(hub, "usb_link", "") == "adb":
        hub.usb_link = "wifi"
    return web.json_response({"ok": True})


async def panel_usb_link(request: web.Request) -> web.StreamResponse:
    """切换桌面面板/二维码使用的连接方式。"""
    hub: Hub = request.app["hub"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    link = str(body.get("link") or "wifi").strip()
    if link not in ("wifi", "usb", "adb"):
        return web.json_response({"ok": False, "error": "未知连接方式"}, status=400)
    hub.usb_link = link
    if link == "usb" and getattr(hub, "usb_ips", []):
        url = f"https://{hub.usb_ips[0]}:{hub.https_port}/?p={hub.pair}"
    elif link == "adb":
        url = f"https://127.0.0.1:{hub.https_port}/?p={hub.pair}"
    else:
        url = hub.url
    return web.json_response({"ok": True, "link": link, "url": url})


# ---------------- 证书 ----------------
def _is_private_ipv4(s: str) -> bool:
    try:
        a = ipaddress.ip_address(s)
    except ValueError:
        return False
    return a.version == 4 and not a.is_loopback and (a.is_private or a.is_link_local)


def lan_ip_candidates(preferred: str = "") -> list[str]:
    """枚举本机可用于局域网连接的 IPv4 地址，按优先级排序。

    多网卡 / VPN / 加速器 / 虚拟交换机环境下，单一「UDP connect 8.8.8.8」拿到的
    可能是虚拟网卡地址，手机连不上。这里把所有活跃私网地址都收集起来：
    - 首选用户显式指定的 --ip；
    - 其次是默认路由出口 IP（与原先一致）；
    - 其余活跃私网 / 链路本地地址作为备选，写入证书 SAN 与 UDP 发现结果。
    """
    out: list[str] = []

    def add(s: str) -> None:
        s = str(s or "").strip()
        if not s or s in out or not _is_private_ipv4(s):
            return
        if s == "127.0.0.1":
            return
        out.append(s)

    if preferred:
        add(preferred)
    # 默认路由出口地址：沿用原 get_lan_ip 的行为作为主地址
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        add(s.getsockname()[0])
    except Exception:
        pass
    finally:
        s.close()
    # 本机主机名解析出的所有地址
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except Exception:
        pass
    # 常见私网网关 / 广播探测地址：通过 connect 拿到对应网卡的本机出口 IP
    for probe in ("192.168.1.1", "192.168.0.1", "10.0.0.1", "172.16.0.1", "169.254.1.1"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 80))
            add(s.getsockname()[0])
        except Exception:
            pass
        finally:
            s.close()
    # Windows 网卡枚举兜底（手机热点 / Hyper-V / WSL / 虚拟交换机等 socket 探测拿不到的地址）：
    # 证书 SAN 少一个 IP，Android WebView 的 WSS 握手就会失败（页面能开但一直连不上）。
    if os.name == "nt":
        try:
            text = subprocess.check_output(["ipconfig"], text=True, encoding="utf-8", errors="replace", timeout=3)
            for m in re.finditer(r"(?im)^\s*(?:IPv4|IP)\s*地址[^\n]*?:\s*(\d{1,3}(?:\.\d{1,3}){3})", text):
                add(m.group(1))
            for m in re.finditer(r"(?im)^\s*IPv4 Address[^\n]*?:\s*(\d{1,3}(?:\.\d{1,3}){3})", text):
                add(m.group(1))
        except Exception:
            pass
    # 按常见 Wi-Fi 网段优先排序：192.168.x > 10.x > 172.16~31 > 169.254
    def rank(ip: str) -> int:
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("10."):
            return 1
        if ip.startswith("172."):
            return 2
        return 3
    primary = out[0] if out else ""
    rest = sorted([x for x in out if x != primary], key=rank)
    return ([primary] if primary else []) + rest


def get_lan_ip(preferred: str = "") -> str:
    cands = lan_ip_candidates(preferred)
    if preferred:
        return preferred
    return cands[0] if cands else "127.0.0.1"


def ensure_cert(ip: str, extra_ips: tuple[str, ...] | list[str] = ()) -> tuple[Path, Path]:
    CERT_DIR.mkdir(exist_ok=True)
    cert_path = CERT_DIR / "cert.pem"
    key_path = CERT_DIR / "key.pem"
    meta_path = CERT_DIR / "meta.json"
    all_ips = [ip] + [x for x in extra_ips if x and x != ip]
    need = True
    if cert_path.exists() and key_path.exists() and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
            if meta.get("ip") == ip and meta.get("all_ips", [ip]) == all_ips:
                need = False
        except Exception:
            pass
    if need:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = dt.datetime.now(dt.timezone.utc)
        name = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, APP_NAME),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, APP_NAME + " Local"),
        ])
        san = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        try:
            host = socket.gethostname()
            if host and host.lower() != "localhost":
                san.append(x509.DNSName(host))
        except Exception:
            pass
        for x in all_ips:
            if x and x != "127.0.0.1":
                try:
                    san.append(x509.IPAddress(ipaddress.ip_address(x)))
                except ValueError:
                    pass
        cert = (
            x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .sign(key, hashes.SHA256())
        )
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ))
        meta_path.write_text(json.dumps({"ip": ip, "all_ips": all_ips}), "utf-8")
        log(f"已生成本地 HTTPS 证书（SAN 含 {', '.join(all_ips)}）")
    return cert_path, key_path


# ---------------- 启动 ----------------
def make_ssl_context(cert_path: Path, key_path: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    return ctx


async def start_https(app: web.Application, hub: Hub, port: int, ssl_ctx: ssl.SSLContext) -> bool:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    for p in range(port, port + 20):
        site = web.TCPSite(runner, "0.0.0.0", p, ssl_context=ssl_ctx)
        try:
            await site.start()
            hub.https_port = p
            hub._https_runner = runner
            hub._https_site = site
            return True
        except OSError:
            continue
    await runner.cleanup()
    return False


async def _reload_https_ssl(hub: Hub, ssl_ctx: ssl.SSLContext) -> None:
    """USB 网卡热插拔后重签证书并热替换 HTTPS 监听（保持端口不变）。"""
    runner = getattr(hub, "_https_runner", None)
    site = getattr(hub, "_https_site", None)
    if runner is None or site is None:
        return
    await site.stop()
    site = web.TCPSite(runner, "0.0.0.0", hub.https_port, ssl_context=ssl_ctx)
    await site.start()
    hub._https_site = site


async def usb_watch_loop(hub: Hub) -> None:
    """监测 Android USB 网络共享（RNDIS）网卡插入/拔出，自动把地址加入发现与证书 SAN。"""
    if usb_link is None:
        return
    while True:
        try:
            await asyncio.sleep(5)
            # ipconfig /all 是同步子进程（本机 90~150ms，慢机更久）。
            # 以前直接在事件循环里跑，每 3 秒冻结一次状态包处理，游戏内方向盘跟着一顿一顿。
            ips = await asyncio.to_thread(usb_link.usb_ip_candidates)
            if ips == list(getattr(hub, "usb_ips", []) or []):
                continue
            prev = list(getattr(hub, "usb_ips", []) or [])
            added = [x for x in ips if x not in prev]
            removed = [x for x in prev if x not in ips]
            hub.usb_ips = ips
            new_lan = [x for x in ips if x not in hub.lan_ips]
            if new_lan:
                hub.lan_ips = list(dict.fromkeys(hub.lan_ips + new_lan))
                try:
                    cert_path, key_path = await asyncio.to_thread(ensure_cert, hub.ip, hub.lan_ips)
                    await _reload_https_ssl(hub, make_ssl_context(cert_path, key_path))
                    log("USB 数据线网卡已就绪，已加入证书 SAN：%s" % ", ".join(new_lan))
                except Exception as exc:
                    log("USB 网卡证书更新失败（App 仍可直连）：%r" % (exc,))
            if added:
                log("检测到 USB 网络共享网卡：%s" % ", ".join(added))
            if removed:
                log("USB 网络共享网卡已断开：%s" % ", ".join(removed))
        except asyncio.CancelledError:
            raise
        except Exception:
            pass


async def start_panel(app: web.Application, hub: Hub, port: int) -> bool:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    for p in range(port, port + 20):
        site = web.TCPSite(runner, "127.0.0.1", p)
        try:
            await site.start()
            hub.panel_port = p
            return True
        except OSError:
            continue
    await runner.cleanup()
    return False


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    """响应手机 App 的局域网 UDP 探测，返回电脑端地址、端口与配对码（配对页可一键填入）。"""

    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.transport = None

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        probe = data.strip()
        if probe == DISCOVERY_PROBE.encode("ascii"):
            app_id = APP_NAME
        elif probe == DISCOVERY_PROBE_OLD.encode("ascii"):
            app_id = "Phonewheel"   # 兼容已安装的旧版手机 App
        elif probe == DISCOVERY_PROBE_LEGACY.encode("ascii"):
            app_id = "PocketWheel"  # 兼容更早期手机 App
        else:
            return
        usb_ips = [x for x in getattr(self.hub, "usb_ips", []) or []]
        alt_ips = [x for x in (list(getattr(self.hub, "lan_ips", []) or []) + usb_ips)
                   if x != self.hub.ip]
        info = json.dumps({
            "app": app_id, "name": socket.gethostname(),
            "ip": self.hub.ip, "https_port": self.hub.https_port,
            "panel_port": self.hub.panel_port,
            "pair": self.hub.pair,
            "alt_ips": list(dict.fromkeys(alt_ips)),
            "usb_ips": usb_ips,
            "link": getattr(self.hub, "usb_link", "wifi"),
        }, ensure_ascii=False).encode("utf-8")
        try:
            self.transport.sendto(info, addr)
        except Exception:
            pass


async def start_discovery(hub: Hub):
    loop = asyncio.get_running_loop()
    # 旧实例刚被结束时 UDP 端口可能尚未释放，重试数次再判定失败
    for attempt in range(10):
        try:
            transport, _ = await loop.create_datagram_endpoint(
                lambda: _DiscoveryProtocol(hub), local_addr=("0.0.0.0", DISCOVERY_PORT), allow_broadcast=True)
            hub.discovery_ok = True
            return transport
        except OSError as e:
            if attempt == 9:
                hub.discovery_ok = False
                log("局域网发现服务启动失败（手机自动搜索不可用，可手动输入电脑地址）: %r" % (e,))
                return None
            await asyncio.sleep(0.25)
    return None


async def run_async(args: argparse.Namespace, hub: Hub | None = None) -> int:
    hub = hub or Hub()
    hub.stop_event = asyncio.Event()
    hub.pair = load_or_create_pair(args.pair)
    hub.lan_ips = lan_ip_candidates(args.ip)
    if usb_link:
        try:
            hub.usb_ips = usb_link.usb_ip_candidates()
            hub.lan_ips = list(dict.fromkeys(hub.lan_ips + hub.usb_ips))
        except Exception:
            pass
    hub.ip = hub.lan_ips[0] if hub.lan_ips else (args.ip or "127.0.0.1")
    cert_path, key_path = ensure_cert(hub.ip, hub.lan_ips)
    ssl_ctx = make_ssl_context(cert_path, key_path)

    https_app = web.Application()
    https_app["hub"] = hub
    https_app.router.add_get("/", index_handler)
    https_app.router.add_get("/ws", ws_handler)
    https_app.router.add_get("/api/check-update", check_update_handler)
    https_app.router.add_get("/api/ets2-keymap", ets2_keymap_handler)
    https_app.router.add_post("/api/diagnostics", diagnostics_post_handler)
    https_app.router.add_get("/api/diagnostics/report", diagnostics_report_handler)
    https_app.router.add_get("/api/diagnostics/network", diagnostics_network_handler)
    https_app.router.add_post("/api/diagnostics/upload", diagnostics_upload_handler)
    https_app.router.add_get("/favicon.ico", favicon)
    https_app.router.add_get("/{name}", web_handler)

    panel_app = web.Application()
    panel_app["hub"] = hub
    panel_app.router.add_get("/", panel_index)
    panel_app.router.add_get("/panel", panel_index)
    panel_app.router.add_get("/qr.png", panel_qr)
    panel_app.router.add_get("/api/status", panel_status)
    panel_app.router.add_post("/api/shutdown", panel_shutdown)
    panel_app.router.add_get("/api/usb/status", panel_usb_status)
    panel_app.router.add_post("/api/usb/reverse", panel_usb_reverse)
    panel_app.router.add_post("/api/usb/reverse/remove", panel_usb_reverse_remove)
    panel_app.router.add_post("/api/usb/link", panel_usb_link)

    ok_https = await start_https(https_app, hub, args.port, ssl_ctx)
    ok_panel = await start_panel(panel_app, hub, args.panel_port)
    if not ok_https:
        fatal(f"端口 {args.port}~{args.port + 19} 全部被占用，无法启动手机端服务。")
    if not ok_panel:
        fatal(f"端口 {args.panel_port}~{args.panel_port + 19} 全部被占用，无法启动电脑端面板。")
    disc_transport = await start_discovery(hub)

    panel_url = f"http://127.0.0.1:{hub.panel_port}/panel"
    out("=" * 62)
    out(f"  {APP_NAME} · 掌舵 —— 电脑端服务已启动")
    out("-" * 62)
    out(f"  手机端地址 : {hub.url}")
    out(f"  配对码     : {hub.pair}")
    out(f"  调试面板   : {panel_url}")
    if hub.pad_mode == "keyboard":
        out("  ⚠ 已启用兼容模式（键盘驾驶）：检测到旧版 BeyondCab，避免虚拟手柄触发闪退")
        out(f"    {hub.notice}")
    if hub.ets2_msg and hub.pad_mode != "keyboard":
        out(f"  欧卡2 手柄 : {hub.ets2_msg}")
    tele_msg = (hub.tele_deploy or {}).get("msg") or ""
    if tele_msg:
        out(f"  车辆仪表   : {tele_msg}")
    out("-" * 62)
    out("  1. 手机和电脑连接同一个 Wi-Fi；也可只用一根 USB 数据线：")
    out("     手机开「USB 网络共享」，或点电脑端面板「USB 数据线」用内置 adb 一键直连")
    out("  2. 手机上打开 Crystal Wheel App：会自动搜到本电脑，输入配对码即可")
    out("     首次配对后自动记住，以后打开 App 直接进入驾驶界面")
    out("  3. 配对码已固定保存，重启本程序后手机不用重新配对")
    out("  4. Windows 防火墙弹窗请点「允许访问（专用网络）」")
    if hub.pad_mode == "keyboard":
        out("  5. 兼容模式：进欧卡2 后用 ←/→ 转向、W 油门、S 刹车；升级 BeyondCab 1.6.0 并重启本程序后恢复虚拟手柄")
    else:
        out("  5. 先启动本程序，再进欧卡2：手柄会自动切换为本程序的虚拟手柄，无需手动挑选")
    out("  6. 首次使用仪表盘需重启一次欧卡2（让随程序附带的遥测插件加载）")
    out("  退出：点窗口里的「退出程序」，或在此控制台按 Ctrl+C")
    out("=" * 62)

    if hub.stop_event is None:
        hub.stop_event = asyncio.Event()
    wd = asyncio.create_task(watchdog(hub))
    gl = asyncio.create_task(gear_loop(hub))
    tl = asyncio.create_task(telemetry_loop(hub))
    uw = asyncio.create_task(usb_watch_loop(hub))
    try:
        await hub.stop_event.wait()
    finally:
        wd.cancel()
        gl.cancel()
        tl.cancel()
        uw.cancel()
        if usb_link and getattr(hub, "usb_link", "") == "adb":
            try:
                usb_link.adb_reverse_remove(hub.https_port)
            except Exception:
                pass
        try:
            hub.telemetry.close()
        except Exception:
            pass
        if disc_transport is not None:
            try:
                disc_transport.close()
            except Exception:
                pass
        release_button_safe(hub.pad)
        if hub.ets2 is not None:
            try:
                hub.ets2.restore()
            except Exception as exc:
                log("恢复欧卡2 手柄设置失败: %r" % (exc,))
        log("服务已停止，手柄已回中")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Crystal Wheel 电脑端：手机变欧卡2方向盘")
    ap.add_argument("--port", type=int, default=8443, help="手机端 HTTPS 端口（默认 8443）")
    ap.add_argument("--panel-port", type=int, default=8080, help="电脑端面板端口（默认 8080，仅绑定本机）")
    ap.add_argument("--ip", default="", help="指定本机局域网 IP（多网卡时手动指定）")
    ap.add_argument("--pair", default="", help="自定义并保存配对码（默认沿用上次保存的配对码）")
    ap.add_argument("--no-ui", "--no-open", dest="no_ui", action="store_true",
                    help="只启动服务，不显示桌面窗口（调试/自动化用）")
    args = ap.parse_args()

    if not args.no_ui:
        try:
            import desktop_ui
        except Exception as exc:  # 桌面界面不可用时退化为控制台服务
            log("桌面界面加载失败，改用纯服务模式: %r" % (exc,))
        else:
            return desktop_ui.run(args, sys.modules[__name__])

    try:
        return asyncio.run(run_async(args))
    except KeyboardInterrupt:
        print("\n已退出，手柄已回中。")
        return 0


# ================= 电脑端面板页面 =================
PANEL_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Crystal Wheel · 电脑端</title>
<style>
:root{
  --bg:#0a0709; --card:#140c11; --card2:#110a0e; --line:#3a2232;
  --text:#f8eef4; --dim:#a58c98; --pink:#ffa1d6; --pink-rgb:255 161 214; --pink-d:#d66aa6; --pink-l:#ffd0ec;
  --violet:#c3b1ff; --violet-rgb:195 177 255; --orange:#ffa1d6; --red:#ff8f9b; --red-rgb:255 143 155; --blue:#c3b1ff;
}
*{box-sizing:border-box}
html,body{margin:0;background:
  radial-gradient(1100px 500px at 15% -10%, rgb(var(--pink-rgb) / .10), transparent 60%),
  radial-gradient(900px 500px at 95% 0%, rgb(var(--violet-rgb) / .08), transparent 55%), var(--bg);
  color:var(--text); font-family:"Segoe UI","Microsoft YaHei",system-ui,sans-serif;}
.wrap{max-width:1080px;margin:0 auto;padding:26px 22px 40px}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:20px}
.logo{font-size:22px;font-weight:800;letter-spacing:.14em}
.logo b{color:var(--pink)}
.logo small{display:block;font-size:11px;letter-spacing:.32em;color:var(--dim);font-weight:500;margin-top:3px}
.badge{display:inline-flex;align-items:center;gap:8px;padding:7px 14px;border-radius:999px;font-size:13px;font-weight:600;
  border:1px solid var(--line);background:var(--card2);color:var(--dim)}
.badge .dot{width:9px;height:9px;border-radius:50%;background:#7d6a74}
.badge.on{color:var(--pink);border-color:rgb(var(--pink-rgb) / .35);background:rgb(var(--pink-rgb) / .08)}
.badge.on .dot{background:var(--pink);box-shadow:0 0 10px var(--pink)}
.hright{display:flex;align-items:center;gap:10px}
#quit{background:#1c1219;border:1px solid #422536;color:#bfa9b4;border-radius:10px;padding:8px 14px;font-size:12.5px;cursor:pointer}
#quit:hover{border-color:var(--red);color:var(--red)}
.grid{display:grid;grid-template-columns:360px 1fr;gap:18px}
@media(max-width:900px){.grid{grid-template-columns:1fr}}
.card{background:linear-gradient(180deg,var(--card),var(--card2));border:1px solid var(--line);border-radius:18px;padding:18px 20px;
  box-shadow:0 12px 32px rgba(0,0,0,.35)}
.card h2{margin:0 0 12px;font-size:13px;letter-spacing:.14em;color:var(--dim);font-weight:700}
.qrbox{background:#fff;border-radius:14px;padding:10px;width:236px;height:236px;margin:2px auto 14px;display:block}
.qrbox img{width:100%;height:100%;display:block}
.urlrow{display:flex;gap:8px;align-items:center;background:#0f090c;border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin-bottom:8px}
.urlrow code{flex:1;font-size:11.5px;color:#ffb8d9;word-break:break-all;font-family:Consolas,monospace}
button.copy{background:#24161e;border:1px solid #452a39;color:#dccbd4;border-radius:8px;padding:6px 10px;font-size:12px;cursor:pointer}
button.copy:hover{border-color:var(--pink);color:var(--pink)}
.pairline{display:flex;justify-content:space-between;align-items:center;font-size:12.5px;color:var(--dim);margin-top:6px}
.pairline b{color:var(--orange);letter-spacing:.18em;font-family:Consolas,monospace;font-size:14px}
.pairwrap{display:flex;align-items:center;gap:8px}
button.iconcopy{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;padding:0;border-radius:7px;background:#24161e;border:1px solid #452a39;color:#dccbd4;cursor:pointer}
button.iconcopy:hover{border-color:var(--pink);color:var(--pink)}
.notes{margin-top:12px;padding-top:12px;border-top:1px dashed var(--line);font-size:12px;line-height:1.75;color:var(--dim)}
.notes b{color:#e0d0d8}
.tele{display:grid;grid-template-columns:1fr;gap:12px}
.row{display:flex;align-items:center;gap:12px}
.row .k{width:52px;font-size:12px;color:var(--dim);flex:none}
.row .v{width:62px;text-align:right;font-family:Consolas,monospace;font-size:13px;flex:none}
.bar{flex:1;height:14px;border-radius:999px;background:#0f090c;border:1px solid var(--line);overflow:hidden;position:relative}
.bar i{position:absolute;top:0;bottom:0;border-radius:999px;transition:width .08s linear}
.bar.steer::after{content:"";position:absolute;left:50%;top:0;bottom:0;width:1px;background:#422536}
.bar.steer i{background:linear-gradient(90deg,var(--pink),var(--pink-l));left:50%;transform:translateX(-50%)}
.bar.thr i{background:linear-gradient(90deg,var(--pink-d),var(--pink))}
.bar.brk i{background:linear-gradient(90deg,#a61b3b,var(--red))}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.chip{font-family:Consolas,monospace;font-size:12px;padding:5px 10px;border-radius:8px;border:1px solid var(--line);color:#8a7580;background:#0f090c;min-width:42px;text-align:center}
.chip.on{color:#260c1b;background:var(--pink);border-color:var(--pink);box-shadow:0 0 12px rgb(var(--pink-rgb) / .45)}
.mono{font-family:Consolas,monospace}
.tips{font-size:12px;color:var(--dim);line-height:1.7;margin-top:12px;padding-top:10px;border-top:1px dashed var(--line)}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:4px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid #2a1a23}
th{color:var(--dim);font-weight:600;font-size:12px;letter-spacing:.06em}
td b{color:var(--pink);font-family:Consolas,monospace}
td:last-child{color:#e0d0d8}
.steps{font-size:13px;line-height:1.9;color:#cfbcc6}
.steps b{color:var(--orange)}
.steps code{background:#0f090c;border:1px solid var(--line);border-radius:6px;padding:1px 6px;font-size:12px}
.wide{grid-column:1/-1}
#tutModal{display:none;position:fixed;inset:0;z-index:50;background:rgba(4,2,3,.74);padding:26px 18px;overflow-y:auto}
#tutModal.show{display:block}
.tutBox{max-width:980px;margin:0 auto;background:linear-gradient(180deg,var(--card),var(--card2));border:1px solid var(--line);border-radius:18px;padding:20px 24px 24px;box-shadow:0 20px 60px rgba(0,0,0,.55)}
.tutHead{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}
.tutHead h2{margin:0;font-size:16px;letter-spacing:.1em;color:var(--text)}
.tutBox h3{font-size:13px;letter-spacing:.1em;color:var(--pink);margin:20px 0 8px}
.tutBox table{margin-bottom:6px}
#bcWarn{display:none;margin-bottom:16px;padding:12px 16px;border-radius:14px;font-size:12.5px;line-height:1.75;
  color:#ffcf9a;border:1px solid rgba(255,180,84,.45);background:rgba(255,180,84,.08)}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="logo">CRYSTAL <b>WHEEL</b><small>掌舵 · 电脑端</small></div>
    <div class="hright">
      <div id="badge" class="badge"><span class="dot"></span><span id="badgeText">等待手机连接</span></div>
      <button class="copy" id="tutBtn">使用教程</button>
      <button class="copy" id="quit">退出程序</button>
    </div>
  </header>

  <div id="bcWarn"></div>

  <div class="grid">
    <div class="card" id="qrCard">
      <h2>手机扫码连接</h2>
      <div class="qrbox"><img id="qr" src="/qr.png" alt="二维码"></div>
      <div class="urlrow"><code id="url">-</code><button class="copy" id="copyUrl">复制</button></div>
      <div class="pairline"><span>配对码</span><span class="pairwrap"><b id="pair">------</b><button class="iconcopy" id="copyPair" title="复制配对码" aria-label="复制配对码"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg></button></span></div>
    </div>

    <div class="card">
      <h2>实时手柄输出</h2>
      <div class="tele">
        <div class="row"><span class="k">转向</span><div class="bar steer"><i id="barLx" style="width:0%"></i></div><span class="v" id="valLx">0%</span></div>
        <div class="row"><span class="k">油门</span><div class="bar thr"><i id="barThr" style="width:0%"></i></div><span class="v" id="valThr">0%</span></div>
        <div class="row"><span class="k">刹车</span><div class="bar brk"><i id="barBrk" style="width:0%"></i></div><span class="v" id="valBrk">0%</span></div>
        <div style="margin-top:4px">
          <div style="font-size:12px;color:var(--dim);margin-bottom:8px">按键状态（按下后高亮）</div>
          <div class="chips" id="chips"></div>
          <div style="margin-top:8px;font-size:12px;color:var(--dim)">当前挡位：<b id="gearNow" style="color:var(--pink);font-family:Consolas,monospace">N</b>　·　视野：<b id="lookNow" class="mono" style="color:#e0d0d8">0 / 0</b>　·　车辆仪表：<b id="teleNow" style="color:#e0d0d8;font-weight:600">等待游戏</b></div>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- 使用教程弹窗 -->
<div id="tutModal">
  <div class="tutBox">
    <div class="tutHead"><h2>使用教程</h2><button class="copy" id="tutClose">关闭</button></div>
    <h3>快速上手</h3>
    <div class="steps">
      1. 先启动本程序，再打开欧卡2（虚拟 Xbox 360 手柄需在游戏启动前就位）。<br>
      2. 手机与电脑连同一个 Wi-Fi：安装 <b>CrystalWheel.apk</b> 后打开会自动搜到本电脑，点搜到的电脑会同时填入地址与配对码（也可点「一键填入配对码」，或从手机剪贴板读取），连接一次，以后每次打开 App 自动连、全屏横屏驾驶；若 USB 调试已开启但找不到设备，程序会自动重启 adb 服务重试；也可用手机扫码浏览器打开（若提示“连接不是私密连接”，点「高级 → 继续前往」即可，仅一次）。<br>
      3. 欧卡2 → <b>选项 → 控制器</b> → 选择 <code>Xbox 360 手柄（XInput）</code>（手柄会自动切换为 Crystal Wheel 虚拟手柄，退出程序自动还原，直接进游戏即可；若启动本程序时欧卡2 已在运行，重启游戏后生效）。<br>
      4. 若某项功能没反应：在「选项 → 控制器 → 按键绑定」里点一下该功能，再操作手机上的对应控件即可录入。<br>
      5. 手机端横握进入驾驶界面：左下角方向盘转向，方向盘左右两侧为左转灯（LB）/ 右转灯（RB），方向盘正上方与右侧「视野」对称的位置固定四个常用键（大灯 / 车道保持 / 喇叭 / 视角）；右下角踏板油门 / 刹车，油门上方滑块换挡（默认 N 空挡，与游戏内实际挡位自动同步），挡位左侧「－ / ＋」定速巡航，上方触控板控制视野，中央为车辆仪表盘和固定两行的功能按键（默认最后两格空位可自定义名字和键盘按键，小屏自动收起次要按键）。程序会自动读取你欧卡2 档案（controls.sii）中实际设置的按键并套用到手机端，改过键也不用逐项对照；可在手机端「设置 → 按键映射」重新同步或恢复默认。<br>
      6. 功能按键默认走欧卡2 键盘快捷键：双闪 F、雨刷 P、喇叭 H、手刹 空格、视角 9、大灯 L、短亮远光 J、爆闪灯 O、车道保持 Num0（小键盘 0）、ACC 巡航 C、换挡 右 Shift / 右 Ctrl、定速 Page Up / Page Down，需让游戏窗口保持焦点；键位不同可在手机端「设置 → 功能按键」把每个功能改成你游戏里的实际按键，中央两个空位可自定义名字与按键，并可添加自定义文字按键；同一页点「调整按键顺序」还能自由排列中央网格每个按键（空位、功能键与自定义按键）的位置，方向盘上方四键位置固定；小屏设备会自动收起次要按键，配置不丢失。<br>
      7. <b>车辆仪表盘与按键状态同步</b>：程序自动把随附的 <code>scs-telemetry.dll</code> 安装到游戏 <code>bin/win_x64/plugins/</code>，首次使用请重启一次欧卡2；进入驾驶后手机中央显示时速 / 转速 / 定速巡航 / 限速 / 油量续航，超过限速时时速表周围亮起红色呼吸光晕，双闪 / 转向灯 / 手刹 / 爆闪灯 / ACC 巡航 / 大灯档位 / 雨刷档位会随游戏内实际状态高亮（大灯显示 关/示宽/近光/远光，雨刷显示 关/间歇/慢/中/快；欧卡2 不提供车道保持数据，显示「—」）。<br>
      8. <b>视野操控</b>：触控板按住拖动 = 右摇杆视角（绝对角度，往哪拖视线就往哪转，拖得越远看得越偏）；手指一松，视线立即按设定的回正速度平滑回到正前方；灵敏度 / 松手回正速度（0.5s / 1s / 2s / 3s / 5s）/ 方向反转可在手机端「设置」里调。视野操控会临时改写存档里的视角 / TrackIR 映射，退出本程序自动还原。
      9. <b>方向盘松手回正（仅卡车模式）</b>：手机端「设置 → 转向 → 方向盘回正速度」可选「自动」——按车速区间决定回正时间，默认车速越快回正越慢（如 0~30 km/h 约 0.8 秒、30~70 km/h 约 1.5 秒、70 km/h 以上约 2.5 秒），车速为 0 km/h 时不自动回正；每个速度区间的起止与回正秒数、回正时间上下限都可自定义；也可固定 0.5s / 1s / 2s / 3s / 5s；关闭「松手自动回正」则松手保持方向，可点仪表栏「方向盘回正」立即回正；其它驾驶预设保持原作者原有行为。<br>
      10. <b>界面自由布局（仅卡车模式）</b>：手机端「设置 → 界面布局 → 调整界面位置与大小」。卡车模式下不再整体移动 / 缩放「功能按键区」「方向盘上方四键」两个按键容器，而是直接调整里面每个小按键 / 小组件（功能按键区每个键、方向盘上方四键、左右转向灯、巡航加减速、回正按钮、信息卡片）：可单独拖到任意位置、单独缩放（右下角圆点等比缩放；「精细调节」里可分别调宽度与高度），不受所属大区域约束；顶部栏、方向盘、仪表盘、转速条、仪表状态栏、视野操控、定速巡航、换挡、刹车、油门等大模块仍可调整；顶部编辑条可展开「精细调节」微调，自动保存；新增或删除自定义按键不会重置已调好的布局。其它驾驶预设保持原作者原有界面与行为。
    </div>
    <h3>手机操作 → 输出 → 欧卡2 绑定（默认键位）</h3>
    <table>
      <thead><tr><th style="width:26%">手机操作</th><th style="width:30%">输出</th><th>欧卡2 绑定</th></tr></thead>
      <tbody>
        <tr><td>转向（左下角绕圈转动虚拟方向盘）</td><td><b>手柄 左摇杆 X 轴</b>（−100%..+100%）</td><td>转向（默认已绑定，松手回正）</td></tr>
        <tr><td>右下角油门踏板（向上滑动）</td><td><b>手柄 RT 右扳机</b>（0–100% 线性）</td><td>油门（默认已绑定）</td></tr>
        <tr><td>右下角刹车踏板（向上滑动）</td><td><b>手柄 LT 左扳机</b>（0–100% 线性）</td><td>刹车（默认已绑定）</td></tr>
        <tr><td>左转向灯</td><td><b>手柄 LB</b></td><td>左转向灯</td></tr>
        <tr><td>右转向灯</td><td><b>手柄 RB</b></td><td>右转向灯</td></tr>
        <tr><td>双闪</td><td>键盘 <b>F</b></td><td>危险报警闪光灯（默认 F）</td></tr>
        <tr><td>雨刷</td><td>键盘 <b>P</b></td><td>雨刷（默认 P）</td></tr>
        <tr><td>喇叭（按住）</td><td>键盘 <b>H</b></td><td>喇叭（默认 H）</td></tr>
        <tr><td>手刹（按住）</td><td>键盘 <b>空格</b></td><td>驻车制动（默认 Space）</td></tr>
        <tr><td>视角</td><td>键盘 <b>9</b></td><td>切换视角（默认 9，camcycle）</td></tr>
        <tr><td>大灯 / 灯光模式</td><td>键盘 <b>L</b></td><td>灯光模式（默认 L）</td></tr>
        <tr><td>短亮远光（闪灯）</td><td>键盘 <b>J</b></td><td>闪远光（默认 J）</td></tr>
        <tr><td>爆闪灯</td><td>键盘 <b>O</b></td><td>警示爆闪灯（默认 O）</td></tr>
        <tr><td>车道保持</td><td>键盘 <b>小键盘 0</b></td><td>车道辅助 / 车道保持（默认 Num0）</td></tr>
        <tr><td>ACC 巡航（定速开关）</td><td>键盘 <b>C</b></td><td>定速巡航开关（默认 C）</td></tr>
        <tr><td>换挡滑块 D / N / R（默认 N，与游戏挡位同步）</td><td>键盘 <b>右 Shift / 右 Ctrl</b></td><td>升档 / 降档（默认 RShift / RCtrl；真实自动挡下 D→N→R）</td></tr>
        <tr><td>定速巡航加减速（挡位左侧）</td><td>键盘 <b>Page Up / Page Down</b>（长按连发）</td><td>定速巡航 增速 / 减速（默认 Page Up / Page Down）</td></tr>
        <tr><td>视野操控触控板（换挡滑块上方）</td><td><b>手柄 右摇杆 X / Y</b>（−100%..+100%，松手按设定速度回正）</td><td>视角左右 / 上下（存档自动改写为 TrackIR 绝对映射，松开回正）</td></tr>
        <tr><td>视野松手自动回正（0.5s / 1s / 2s / 3s / 5s）</td><td>右摇杆平滑回中</td><td>视线回到正前方</td></tr>
        <tr><td>车辆仪表盘（中央）</td><td>只读：<b>Local\SCSTelemetry</b> 共享内存</td><td>SCS 遥测插件 scs-telemetry.dll（自动安装）</td></tr>
        <tr><td>方向盘上方四键（大灯 / 车道保持 / 喇叭 / 视角）</td><td>键盘 <b>L / Num0 / H / 9</b></td><td>位置固定，与右侧「视野」板左右对称；键位可在设置里改</td></tr>
        <tr><td>中央网格两个空位 / 自定义按键</td><td>任意键盘键（手机端「设置 → 功能按键」自定义名字 + 按键；最多 2 个空位、8 个自定义按键，显示在中央两行按键网格）</td><td>按玩家自定义绑定</td></tr>
        <tr><td>中央按键顺序（空位 / 功能键 / 自定义按键）</td><td>任意排列（手机端「设置 → 功能按键 → 调整按键顺序」，可一键恢复默认顺序）</td><td>仅影响手机端中央两行按键布局</td></tr>
      </tbody>
    </table>
    <div class="notes">
      转向 / 油门 / 刹车 / 视野走虚拟 Xbox 360 手柄（左摇杆 X、RT、LT、右摇杆），左右转向灯默认走手柄 LB / RB 且可在手机端「设置 → 功能按键」改成任意键盘按键；其余走欧卡2 键盘快捷键（可在手机端自由改键）。断线 1.5 秒自动回中。
    </div>
  </div>
</div>
<script>
const BTN_LABEL = {lb:"LB",rb:"RB",hazard:"F 双闪",wipers:"P 雨刷",horn:"H 喇叭",parking:"Space 手刹",camera:"9 视角",headlight:"L 大灯",flash:"J 闪远光",beacon:"O 爆闪灯",lanekeep:"Num0 车道保持",acc:"C ACC巡航",cruiseup:"PgUp 定速+",cruisedown:"PgDn 定速-"};
const chips = document.getElementById("chips");
for (const k of Object.keys(BTN_LABEL)) {
  const el = document.createElement("span");
  el.className = "chip"; el.id = "chip-" + k; el.textContent = BTN_LABEL[k];
  chips.appendChild(el);
}
document.getElementById("copyUrl").addEventListener("click", async () => {
  const t = document.getElementById("url").textContent;
  try { await navigator.clipboard.writeText(t); document.getElementById("copyUrl").textContent = "已复制"; }
  catch (e) { document.getElementById("copyUrl").textContent = "手动复制"; }
  setTimeout(() => document.getElementById("copyUrl").textContent = "复制", 1200);
});
const PAIR_COPY_SVG = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
const PAIR_CHECK_SVG = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>';
document.getElementById("copyPair").addEventListener("click", async () => {
  const t = document.getElementById("pair").textContent.trim();
  if (!t || t.startsWith("-")) return;
  const b = document.getElementById("copyPair");
  let ok = true;
  try { await navigator.clipboard.writeText(t); } catch (e) { ok = false; }
  b.innerHTML = ok ? PAIR_CHECK_SVG : PAIR_COPY_SVG;
  b.style.color = ok ? "var(--pink)" : "var(--orange)";
  b.title = ok ? "已复制配对码" : "复制失败，请手动选择";
  setTimeout(() => { b.innerHTML = PAIR_COPY_SVG; b.style.color = ""; b.title = "复制配对码"; }, 1200);
});
document.getElementById("tutBtn").addEventListener("click", () => { document.getElementById("tutModal").classList.add("show"); });
document.getElementById("tutClose").addEventListener("click", () => { document.getElementById("tutModal").classList.remove("show"); });
document.getElementById("tutModal").addEventListener("click", (e) => { if (e.target.id === "tutModal") e.target.classList.remove("show"); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") document.getElementById("tutModal").classList.remove("show"); });
document.getElementById("quit").addEventListener("click", async () => {
  if (!confirm("退出 Crystal Wheel？退出后手机将断开连接。")) return;
  try { await fetch("/api/shutdown", {method: "POST"}); } catch (e) {}
  document.getElementById("badgeText").textContent = "已退出 · 可关闭本页";
});
let lastPair = "";
async function tick() {
  try {
    const r = await fetch("/api/status", {cache: "no-store"});
    const s = await r.json();
    const badge = document.getElementById("badge");
    badge.classList.toggle("on", !!s.connected);
    document.getElementById("badgeText").textContent = s.connected ? ("手机已连接 " + (s.phone || "")) : "等待手机连接";
    document.getElementById("url").textContent = s.url;
    document.getElementById("pair").textContent = s.pair;
    if (s.pair !== lastPair) {
      lastPair = s.pair;
      document.getElementById("qr").src = "/qr.png?t=" + Date.now();
    }
    const lxPct = Math.round(s.lx * 100);
    document.getElementById("barLx").style.width = Math.abs(lxPct) + "%";
    document.getElementById("valLx").textContent = (lxPct > 0 ? "+" : "") + lxPct + "%";
    document.getElementById("barThr").style.width = Math.round(s.thr * 100) + "%";
    document.getElementById("valThr").textContent = Math.round(s.thr * 100) + "%";
    document.getElementById("barBrk").style.width = Math.round(s.brk * 100) + "%";
    document.getElementById("valBrk").textContent = Math.round(s.brk * 100) + "%";
    const active = new Set([...(s.btn || []), ...(s.keys || [])]);
    for (const k of Object.keys(BTN_LABEL)) {
      document.getElementById("chip-" + k).classList.toggle("on", active.has(k));
    }
    const gearNow = document.getElementById("gearNow");
    if (gearNow) gearNow.textContent = s.gear || "N";
    const lookNow = document.getElementById("lookNow");
    if (lookNow) lookNow.textContent = Math.round((s.vx || 0) * 100) + " / " + Math.round((s.vy || 0) * 100);
    const teleNow = document.getElementById("teleNow");
    if (teleNow) {
      const t = s.telemetry || {};
      if (t.state === "ok") teleNow.textContent = Math.round(t.speed || 0) + " km/h · " + (t.rpm || 0) + " rpm" + (t.cruiseOn ? " · 定速 " + t.cruise + " km/h" : "");
      else if (t.state === "wait") teleNow.textContent = "游戏菜单 / 加载中…";
      else teleNow.textContent = s.telemetry_msg || "等待欧卡2";
    }
    const bc = document.getElementById("bcWarn");
    if (bc) {
      if (s.notice) { bc.style.display = "block"; bc.textContent = s.notice; }
      else { bc.style.display = "none"; }
    }
  } catch (e) { /* 服务未就绪时静默 */ }
  setTimeout(tick, 350);
}
tick();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
