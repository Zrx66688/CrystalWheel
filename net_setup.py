# -*- coding: utf-8 -*-
"""Windows 局域网入站放行与网络环境自检。

手机 App 依赖两个本机入站端口：
- UDP 47777：手机配对页的局域网自动发现（广播探测）；
- TCP 8443~8459：手机驾驶页 HTTPS + WebSocket 长连接。

旧版本完全依赖 Windows 首次监听时的「允许访问」弹窗，用户点取消、
当前网络被识别为「公用网络」、或先前装过旧版残留规则，都会导致
「电脑端已启动但手机搜不到 / 连不上」。本模块提供静默检查、
自动放行与管理员提权一键修复。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

_NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

RULE_DISCOVERY = "Crystal Wheel Discovery (UDP 47777)"
RULE_PHONE = "Crystal Wheel Phone (TCP 8443-8459)"
RULES = (
    (RULE_DISCOVERY, "UDP", "47777"),
    (RULE_PHONE, "TCP", "8443-8459"),
)


def _run_netsh(args: list[str], timeout: float = 6.0) -> tuple[int, str]:
    try:
        p = subprocess.run(
            ["netsh"] + args,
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
        return 127, "未找到 netsh"
    except subprocess.TimeoutExpired:
        return 124, "netsh 执行超时"
    except Exception as exc:  # noqa: BLE001
        return 1, repr(exc)


def _rule_exists(name: str) -> bool:
    rc, text = _run_netsh(["advfirewall", "firewall", "show", "rule", f"name={name}"])
    if rc != 0:
        return False
    low = text.lower()
    return ("enable" in low and "yes" in low) or ("已启用" in text and "是" in text)


def _network_profiles() -> list[str]:
    """读取当前活动网卡的 Windows 网络配置文件类型（专用 / 公用）。"""
    if os.name != "nt":
        return []
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-NetConnectionProfile | Select-Object -ExpandProperty NetworkCategory"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=_NO_WIN,
        )
        return [x.strip() for x in (p.stdout or "").splitlines() if x.strip()]
    except Exception:
        return []


def firewall_status() -> dict[str, object]:
    """只读检查防火墙规则与网络类别，供诊断报告与面板展示。"""
    if os.name != "nt":
        return {"supported": False, "ok": True, "rules": [], "profiles": [],
                "hint": "非 Windows 系统，无需 Windows 防火墙规则"}
    existing = {name: _rule_exists(name) for name, _, _ in RULES}
    profiles = _network_profiles()
    ok = all(existing.values())
    hint = ""
    if not ok:
        missing = "、".join(name for name, good in existing.items() if not good)
        hint = "防火墙未放行：" + missing + "；点电脑端「修复局域网」一键放行"
    elif any(p.lower() == "public" or p == "公用网络" for p in profiles):
        hint = "当前网络为「公用网络」，如仍搜不到电脑，请改为「专用网络」或点「修复局域网」"
    return {
        "supported": True,
        "ok": ok,
        "rules": [{"name": name, "enabled": good, "protocol": proto, "ports": ports}
                  for name, proto, ports in RULES for good in [existing[name]]],
        "profiles": profiles,
        "hint": hint,
    }


def ensure_firewall_rules(elevate: bool = False) -> dict[str, object]:
    """尝试放行入站端口；非管理员且 elevate=True 时弹 UAC 提权执行一次。

    规则 profile=any，同时覆盖「专用网络」与「公用网络」，避免家用/热点/校园网
    被识别为公用网络时拦截手机发现与连接。规则名固定，重复启动不会重复添加。
    """
    if os.name != "nt":
        return {"ok": True, "need_admin": False, "msg": "非 Windows 系统，无需设置"}
    st = firewall_status()
    if st.get("ok"):
        return {"ok": True, "need_admin": False, "msg": "防火墙规则已就绪",
                "hint": st.get("hint", "")}

    enabled_map = {r["name"]: r["enabled"] for r in (st.get("rules") or [])}
    cmds = [
        ["advfirewall", "firewall", "add", "rule",
         f"name={name}", "dir=in", "action=allow",
         f"protocol={proto}", f"localport={ports}", "profile=any"]
        for name, proto, ports in RULES if not enabled_map.get(name)
    ]

    # 先静默尝试（程序以管理员身份运行时直接成功，不弹 UAC）
    for c in cmds:
        rc, text = _run_netsh(c)
        if rc != 0:
            if not elevate:
                return {"ok": False, "need_admin": True,
                        "msg": "需要管理员权限才能放行防火墙，请点「修复局域网」",
                        "detail": text[:200]}
            break
    else:
        return {"ok": True, "need_admin": False, "msg": "已自动放行 UDP 47777 与 TCP 8443-8459",
                "hint": firewall_status().get("hint", "")}

    if not elevate:
        return {"ok": False, "need_admin": True,
                "msg": "需要管理员权限才能放行防火墙，请点「修复局域网」"}

    # 用户主动点击修复：一次性提权执行所有缺失规则
    try:
        shell = ctypes_shell()
        parts = []
        for c in cmds:
            quoted = " ".join(('"' + x + '"' if " " in x else x) for x in c)
            parts.append("netsh " + quoted)
        cmdline = " /c " + " & ".join(parts)
        rc = shell(None, "runas", "cmd.exe", cmdline, None, 1)
        if rc > 32:
            return {"ok": True, "need_admin": False, "msg": "已请求管理员放行防火墙，请确认 UAC 弹窗",
                    "elevated": True}
        return {"ok": False, "need_admin": True, "msg": "管理员授权未完成或失败"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "need_admin": True, "msg": "提权失败：" + repr(exc)[:160]}


def ctypes_shell():
    import ctypes
    return ctypes.windll.shell32.ShellExecuteW
