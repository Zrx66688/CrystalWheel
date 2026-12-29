# -*- coding: utf-8 -*-
"""USB 数据线连接支持。

提供两条互不依赖的 USB 通道：
1. USB 网络共享（Android 原生「USB 网络共享 / RNDIS」）：
   手机开开关后 Windows 多出一块 USB 网卡，识别其 IPv4 并交给现有 HTTPS/WSS/UDP 链路。
   不需要 USB 调试、不需要 root、不需要任何额外驱动。
2. ADB 直连（内置 adb.exe）：
   手机开「USB 调试」，电脑执行 adb reverse tcp:<port> tcp:<port>，
   手机直接访问 https://127.0.0.1:<port>/?p=<配对码>，完全绕开 Wi-Fi / 路由器 / 防火墙。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Windows 下不弹出黑色控制台窗口
_NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
_USB_HINT_RE = re.compile(
    r"(?i)(rndis|usb\s*ethernet|usb\s*network|android.*usb|remote\s*ndis|"
    r"usb\s*以太网|远程\s*ndis|android|tethering|网络共享)"
)
_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
# Android USB 网络共享常见网段（手机侧通常 192.168.42.129 / 192.168.137.x）
_TETHER_NETS = ("192.168.42.", "192.168.137.")


def bundled_adb_dir() -> Path | None:
    """返回随程序内置的 adb 目录（兼容 PyInstaller 单文件解包目录）。"""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "adb")
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "adb")
    here = Path(__file__).resolve().parent
    candidates.append(here / "adb")
    candidates.append(Path.cwd() / "adb")
    for d in candidates:
        if (d / "adb.exe" if os.name == "nt" else d / "adb").is_file():
            return d
    return None


def find_adb() -> str:
    """按 内置 > 环境变量 > PATH > 常见安装目录 的顺序寻找 adb 可执行文件。"""
    name = "adb.exe" if os.name == "nt" else "adb"
    d = bundled_adb_dir()
    if d is not None:
        return str(d / name)
    env = os.environ.get("ADB_PATH", "").strip()
    if env and Path(env).is_file():
        return env
    found = shutil.which("adb")
    if found:
        return found
    if os.name == "nt":
        roots = [
            os.environ.get("LOCALAPPDATA", ""),
            os.environ.get("ProgramFiles", ""),
            os.environ.get("ProgramFiles(x86)", ""),
            os.environ.get("USERPROFILE", ""),
        ]
        for root in roots:
            if not root:
                continue
            for rel in (
                r"Android\Sdk\platform-tools\adb.exe",
                r"Android\android-sdk\platform-tools\adb.exe",
                r"adb\adb.exe",
            ):
                p = Path(root) / rel
                if p.is_file():
                    return str(p)
    return ""


def _run_adb(adb: str, args: list[str], timeout: float = 5.0) -> tuple[int, str]:
    try:
        p = subprocess.run(
            [adb] + args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_NO_WIN,
        )
        return p.returncode, (p.stdout or "").strip()
    except FileNotFoundError:
        return 127, "未找到 adb.exe"
    except subprocess.TimeoutExpired:
        return 124, "adb 执行超时"
    except Exception as e:  # noqa: BLE001
        return 1, repr(e)


def adb_devices(adb: str = "") -> list[dict[str, str]]:
    """返回已连接（含未授权）的 Android 设备列表。"""
    adb = adb or find_adb()
    if not adb:
        return []
    rc, text = _run_adb(adb, ["devices"])
    if rc != 0:
        return []
    out: list[dict[str, str]] = []
    for line in text.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] in ("device", "unauthorized", "offline", "recovery", "sideload"):
            out.append({"serial": parts[0], "state": parts[1]})
    return out


def adb_reverse(port: int, serial: str = "", adb: str = "") -> tuple[bool, str]:
    """把电脑本地端口反向映射到手机的 127.0.0.1:<port>。"""
    adb = adb or find_adb()
    if not adb:
        return False, "未找到内置 adb.exe"
    def authorized() -> list[dict[str, str]]:
        return [d for d in adb_devices(adb) if d.get("state") == "device"]
    auth = authorized()
    if not auth:
        # 常见坑：Android Studio / scrcpy 等留下的旧 adb 服务占着 5037 端口，内置 adb 直接复用它后
        # 找不到新插入的手机（adb.exe: no devices/emulators found）。用内置 adb 重启一次服务再检测。
        restart_adb_server(adb)
        auth = authorized()
    if not auth:
        devs = adb_devices(adb)
        if any(d.get("state") == "unauthorized" for d in devs):
            return False, "手机已连接但尚未授权 USB 调试：请在手机弹窗点「允许 USB 调试」（建议勾选「一律允许」），然后重试。"
        return False, ("未检测到已开启 USB 调试的手机。\n\n"
                       "请依次确认：\n"
                       "1) 手机已解锁，开发者选项 → 打开「USB 调试」（小米 / 红米还需打开「USB 调试（安全设置）」）；\n"
                       "2) 使用支持数据传输的 USB 数据线连接电脑，手机弹窗点「允许」；\n"
                       "3) 重新点「一键建立 USB 直连」。\n\n"
                       "如果不想开 USB 调试，请用上方「① USB 网络共享」。")
    if not serial:
        serial = str(auth[0].get("serial") or "")
    args = (["-s", serial] if serial else []) + ["reverse", f"tcp:{port}", f"tcp:{port}"]
    rc, text = _run_adb(adb, args, timeout=6.0)
    if rc == 0:
        return True, text or f"已建立 USB 直连：127.0.0.1:{port}"
    return False, text or "adb reverse 失败"


def restart_adb_server(adb: str = "") -> None:
    """用指定 adb 重启本机 adb 服务（清掉其他版本 adb 留下的旧服务 / 卡死的传输状态）。"""
    adb = adb or find_adb()
    if not adb:
        return
    try:
        _run_adb(adb, ["kill-server"], timeout=5.0)
        time.sleep(0.35)
        _run_adb(adb, ["start-server"], timeout=10.0)
        time.sleep(0.45)
    except Exception:
        pass


def adb_reverse_remove(port: int, serial: str = "", adb: str = "") -> None:
    """退出时清理反向端口映射。"""
    adb = adb or find_adb()
    if not adb:
        return
    args = (["-s", serial] if serial else []) + ["reverse", "--remove", f"tcp:{port}"]
    _run_adb(adb, args, timeout=3.0)


def _private_ip(s: str) -> bool:
    try:
        import ipaddress
        a = ipaddress.ip_address(s)
    except ValueError:
        return False
    return a.version == 4 and not a.is_loopback and not a.is_link_local and a.is_private


def usb_ip_candidates() -> list[str]:
    """识别 Android USB 网络共享（RNDIS）在电脑上产生的 IPv4 地址。"""
    out: list[str] = []

    def add(s: str) -> None:
        s = str(s or "").strip()
        if s and _private_ip(s) and s not in out:
            out.append(s)

    if os.name == "nt":
        try:
            text = subprocess.check_output(
                ["ipconfig", "/all"],
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=4,
                creationflags=_NO_WIN,
            )
            # 按空行切适配器块，块内含「描述 / Description」与 IPv4 地址
            blocks = re.split(r"\r?\n\s*\r?\n", text)
            for blk in blocks:
                if not _USB_HINT_RE.search(blk):
                    continue
                for m in _IPV4_RE.finditer(blk):
                    add(m.group(1))
        except Exception:
            pass
        # 描述可能本地化/不标准：按 Android USB 网络共享固定网段兜底扫描
        try:
            text = subprocess.check_output(
                ["ipconfig"],
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                creationflags=_NO_WIN,
            )
            for m in _IPV4_RE.finditer(text):
                ip = m.group(1)
                if ip.startswith(_TETHER_NETS):
                    add(ip)
        except Exception:
            pass
    else:
        # 非 Windows 平台：从网卡名里找 usb/rndis/android 接口
        try:
            import socket
            import psutil  # type: ignore
            for name, addrs in psutil.net_if_addrs().items():
                if not _USB_HINT_RE.search(name):
                    continue
                for a in addrs:
                    if getattr(a, "family", None) == socket.AF_INET:
                        add(a.address)
        except Exception:
            pass
    return out


def adb_reverse_list(serial: str = "", adb: str = "") -> list[str]:
    """查询当前已建立的 adb reverse 映射。"""
    adb = adb or find_adb()
    if not adb:
        return []
    args = (["-s", serial] if serial else []) + ["reverse", "--list"]
    rc, text = _run_adb(adb, args, timeout=4.0)
    if rc != 0:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip().startswith("tcp:")]


def usb_status(port: int, serial: str = "") -> dict[str, object]:
    """汇总 USB 数据线连接状态（只读，不建立/修改映射）。"""
    adb = find_adb()
    devices = adb_devices(adb) if adb else []
    authorized = [d for d in devices if d["state"] == "device"]
    pick = serial or (authorized[0]["serial"] if authorized else "")
    usb_ips = usb_ip_candidates()
    revs = adb_reverse_list(pick, adb) if adb and pick else []
    reverse_ok = any(f"tcp:{port}" in r for r in revs)
    return {
        "adb_available": bool(adb),
        "adb_bundled": bundled_adb_dir() is not None,
        "adb_path": adb,
        "devices": devices,
        "usb_ips": usb_ips,
        "reverse_ok": reverse_ok,
        "reverse_addr": f"127.0.0.1:{port}" if reverse_ok else "",
        "usb_addr": (f"https://{usb_ips[0]}:{port}/?p=" if usb_ips else ""),
    }
