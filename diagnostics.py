# -*- coding: utf-8 -*-
"""Crystal Wheel 诊断与日志上报。

设计原则：
1. 绝不自动上传：只有用户主动点击「上传诊断日志」并确认后才收集/发送；
2. 先脱敏再落盘/发送：IP 只保留网段、用户名/路径/配对码/邮箱/手机号/令牌一律替换；
3. 零后端也能用：默认生成可复制的诊断报告，并附 GitHub Issue 反馈入口；
   开发者可在设置里填写自己的 HTTPS 接收地址，填写后即可一键上传。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = "Zrx66688/CrystalWheel"
ISSUE_URL = (
    "https://github.com/" + REPO + "/issues/new"
    "?labels=diagnostics&title=" + urllib.parse.quote("[诊断] 问题描述：")
)
APP_NAME = "Crystal Wheel"
DEFAULT_TAG = "v2.0.2"
MAX_NOTE_LEN = 1000
MAX_LOG_CHARS = 24000

_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_MAC_RE = re.compile(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_WIN_USER_RE = re.compile(r"(?i)([A-Za-z]:\\Users\\)([^\\\s\"'<>|]+)")
_POSIX_USER_RE = re.compile(r"(/Users/|/home/)([^/\s\"'<>|]+)")
_SECRET_RE = re.compile(
    r"(?i)\b(token|password|passwd|secret|api[_-]?key|authorization|bearer)\b"
    r"\s*[:=]\s*['\"]?[A-Za-z0-9_\-\.=/+]{4,}"
)
_PAIR_RE = re.compile(r"(?i)(配对码|pair(?:\s*code)?)\s*[:：=]?\s*([A-Za-z0-9]{4,12})")
_URL_USER_RE = re.compile(r"(?i)://([^:/\s@]+):[^@\s]+@")


def mask_ip(ip: str) -> str:
    """IPv4 只保留前三段，便于定位网段/多网卡问题但不暴露主机地址。"""
    s = str(ip or "").strip()
    if not s:
        return ""
    if s in ("127.0.0.1", "0.0.0.0", "255.255.255.255"):
        return s
    parts = s.split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return "<ip>"
    return ".".join(parts[:3] + ["x"])


def redact(text: str, pair: str = "") -> str:
    """脱敏文本：用户名、路径、IP、MAC、配对码、邮箱、手机号、令牌。"""
    s = str(text or "")
    if not s:
        return ""
    pair = str(pair or "").strip().upper()
    if len(pair) >= 4 and pair.isalnum():
        s = re.sub(r"(?i)\b" + re.escape(pair) + r"\b", "<pair>", s)
    s = _PAIR_RE.sub(r"\1=<pair>", s)
    s = _SECRET_RE.sub(r"\1=<redacted>", s)
    s = _URL_USER_RE.sub("://<redacted>@", s)
    s = _WIN_USER_RE.sub(r"\1<user>", s)
    s = _POSIX_USER_RE.sub(r"\1<user>", s)
    s = _EMAIL_RE.sub("<email>", s)
    s = _MAC_RE.sub("<mac>", s)
    s = _PHONE_RE.sub("<phone>", s)
    s = _IPV4_RE.sub(lambda m: mask_ip(m.group(0)), s)
    return s


def _tag_from(data_dir: Path | str) -> str:
    try:
        p = Path(data_dir) / "pw_version.json"
        if p.is_file():
            return str(json.loads(p.read_text(encoding="utf-8")).get("tag") or DEFAULT_TAG)
    except Exception:
        pass
    return DEFAULT_TAG


def _vigem_state() -> str:
    """只查询服务状态，不尝试启动/修改驱动。"""
    try:
        import ctypes
        adv = ctypes.windll.advapi32
        mgr = adv.OpenSCManagerW(None, None, 0x00000001)  # SC_MANAGER_CONNECT
        if not mgr:
            return "unknown(no-sc-manager)"
        try:
            svc = adv.OpenServiceW(mgr, "ViGEmBus", 0x00000001)  # SERVICE_QUERY_STATUS
            if not svc:
                return "not-installed"
            try:
                buf = ctypes.create_string_buffer(36)
                need = ctypes.c_uint(0)
                ok = adv.QueryServiceStatusEx(svc, 0, buf, 36, ctypes.byref(need))
                if not ok:
                    return "query-failed"
                state = int.from_bytes(buf.raw[4:8], "little")
                return {1: "stopped", 2: "start-pending", 3: "stop-pending",
                        4: "running", 5: "continue-pending", 6: "pause-pending",
                        7: "paused"}.get(state, "state-%d" % state)
            finally:
                adv.CloseServiceHandle(svc)
        finally:
            adv.CloseServiceHandle(mgr)
    except Exception as exc:
        return "query-error:%s" % type(exc).__name__


def collect_env(data_dir: Path | str, tag: str = "") -> dict:
    """采集电脑端环境信息（不含敏感原文，路径与 IP 均脱敏）。"""
    d = Path(data_dir)
    try:
        qt_ver = ""
        from PySide6 import __version__ as qt_ver  # noqa: F401
    except Exception:
        qt_ver = ""
    exe_mtime = ""
    try:
        exe = Path(sys.executable)
        exe_mtime = _dt.datetime.fromtimestamp(exe.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass
    return {
        "app": APP_NAME,
        "tag": tag or _tag_from(d),
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "qt": qt_ver,
        "frozen": bool(getattr(sys, "frozen", False)),
        "exe_mtime": exe_mtime,
        "data_dir": redact(str(d)),
        "vigem_bus": _vigem_state(),
    }


def _tail_lines(path: Path | str, max_chars: int = MAX_LOG_CHARS) -> list[str]:
    try:
        p = Path(path)
        if not p.is_file():
            return []
        raw = p.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()[-180:]
        text = "\n".join(lines)
        if len(text) > max_chars:
            text = text[-max_chars:]
        return text.splitlines()
    except Exception:
        return []


def _safe_dict(obj, max_len: int = 20000) -> dict:
    try:
        s = json.dumps(obj, ensure_ascii=False, default=str)
        if len(s) > max_len:
            s = s[:max_len] + "...(truncated)"
        return json.loads(s)
    except Exception:
        return {"_error": "serialize-failed"}


def build_report(
    *,
    data_dir: Path | str,
    log_file: Path | str,
    hub=None,
    recent_events: list[str] | None = None,
    mobile: dict | None = None,
    user_note: str = "",
    tag: str = "",
) -> dict:
    """组装脱敏诊断报告。user_note 为用户填写的错误描述。"""
    d = Path(data_dir)
    pair = ""
    try:
        pair = (d / "pair.txt").read_text(encoding="utf-8").strip().upper()
    except Exception:
        pass
    env = collect_env(d, tag)
    server_info = {}
    if hub is not None:
        server_info = {
            "ip": mask_ip(getattr(hub, "ip", "")),
            "lan_ips": [mask_ip(x) for x in (getattr(hub, "lan_ips", []) or [])],
            "https_port": getattr(hub, "https_port", None),
            "panel_port": getattr(hub, "panel_port", None),
            "url": redact(str(getattr(hub, "url", "")), pair),
            "pad_mode": getattr(hub, "pad_mode", ""),
            "notice": redact(str(getattr(hub, "notice", "")), pair),
            "connected": bool(getattr(hub, "ws", None)),
            "last_client": redact(str(getattr(hub, "last_client", "")), pair),
        }
    note = redact(str(user_note or "").strip()[:MAX_NOTE_LEN], pair)
    mob = _safe_dict(mobile) if mobile else {}
    if isinstance(mob, dict):
        mob = {k: (redact(v, pair) if isinstance(v, str) else v) for k, v in mob.items()}
    return {
        "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "user_note": note,
        "env": env,
        "server": server_info,
        "recent_events": [redact(str(x), pair) for x in (recent_events or [])[-60:]],
        "mobile": mob,
        "log_tail": [redact(x, pair) for x in _tail_lines(log_file)],
    }


def format_report(report: dict) -> str:
    """生成适合复制/粘贴到 Issue 或聊天窗口的纯文本报告。"""
    lines = ["=== Crystal Wheel · 掌舵 诊断报告 ==="]
    lines.append("时间: %s" % report.get("generated_at", ""))
    note = report.get("user_note") or "(未填写)"
    lines.append("问题描述: %s" % note)
    env = report.get("env") or {}
    lines.append("")
    lines.append("[电脑端环境]")
    for k, label in (("tag", "版本"), ("os", "系统"), ("python", "Python"),
                     ("qt", "Qt"), ("frozen", "exe 打包"), ("exe_mtime", "构建时间"),
                     ("vigem_bus", "ViGEmBus 服务"), ("data_dir", "数据目录")):
        if env.get(k) not in (None, ""):
            lines.append("  %s: %s" % (label, env[k]))
    srv = report.get("server") or {}
    if srv:
        lines.append("")
        lines.append("[服务状态]")
        for k, label in (("ip", "主地址"), ("lan_ips", "候选地址"), ("https_port", "HTTPS 端口"),
                         ("panel_port", "面板端口"), ("pad_mode", "手柄模式"),
                         ("connected", "手机已连接"), ("notice", "环境提示")):
            if srv.get(k) not in (None, ""):
                lines.append("  %s: %s" % (label, srv[k]))
    mob = report.get("mobile") or {}
    if mob:
        lines.append("")
        lines.append("[手机端]")
        for k, v in mob.items():
            lines.append("  %s: %s" % (k, v))
    ev = report.get("recent_events") or []
    if ev:
        lines.append("")
        lines.append("[关键事件]")
        lines.extend("  " + x for x in ev[-30:])
    tail = report.get("log_tail") or []
    if tail:
        lines.append("")
        lines.append("[服务端日志尾部（已脱敏）]")
        lines.extend(tail[-80:])
    lines.append("")
    lines.append("隐私说明: 本报告的 IP 仅保留网段，用户名/路径/配对码/令牌已自动隐藏。")
    return "\n".join(lines)


def save_report(report: dict, data_dir: Path | str) -> tuple[Path, Path]:
    """落盘诊断报告（txt + json），仅保留最近 20 份。"""
    d = Path(data_dir) / "diagnostics"
    d.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    txt_path = d / ("report-%s.txt" % stamp)
    json_path = d / ("report-%s.json" % stamp)
    txt_path.write_text(format_report(report), encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        files = sorted(d.glob("report-*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[20:]:
            old.unlink(missing_ok=True)
            old.with_suffix(".json").unlink(missing_ok=True)
    except Exception:
        pass
    return txt_path, json_path


def load_upload_url(data_dir: Path | str, override: str = "") -> str:
    """上传地址优先级：本次传入 > 环境变量 > 用户设置 > 本地配置文件。"""
    u = str(override or "").strip()
    if not u:
        u = str(os.environ.get("CRYSTALWHEEL_DIAG_UPLOAD_URL") or "").strip()
    if not u:
        try:
            cfg = Path(data_dir) / "diagnostics.json"
            if cfg.is_file():
                u = str(json.loads(cfg.read_text(encoding="utf-8")).get("upload_url") or "").strip()
        except Exception:
            pass
    if u and not (u.startswith("https://") or u.startswith("http://127.0.0.1") or u.startswith("http://localhost")):
        return ""  # 拒绝明文公网 HTTP，防止日志泄露
    return u


def set_upload_url(data_dir: Path | str, url: str) -> str:
    """保存用户填写的上传地址（留空则清除）。仅接受 HTTPS 或本机回环地址。"""
    u = str(url or "").strip()
    if u and not (u.startswith("https://") or u.startswith("http://127.0.0.1") or u.startswith("http://localhost")):
        raise ValueError("上传地址必须以 https:// 开头（本机调试可用 http://127.0.0.1）")
    cfg = Path(data_dir) / "diagnostics.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"upload_url": u}, ensure_ascii=False, indent=2), encoding="utf-8")
    return u


def upload_report(report: dict, data_dir: Path | str, endpoint: str = "", timeout: float = 12.0) -> dict:
    """用户确认后上传脱敏报告。未配置地址时仅保存本地报告，不擅自外发。"""
    txt_path, json_path = save_report(report, data_dir)
    url = load_upload_url(data_dir, endpoint)
    out = {"ok": False, "configured": bool(url), "saved": str(txt_path), "detail": ""}
    if not url:
        out["detail"] = "未配置上传地址，已在本机生成脱敏诊断报告，可直接复制或保存后发给作者。"
        return out
    try:
        body = json.dumps(report, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "User-Agent": "CrystalWheel-Diagnostics/1.0"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            out["ok"] = 200 <= resp.status < 300
            out["status"] = resp.status
            out["detail"] = "诊断报告已上传成功。" if out["ok"] else ("上传返回 HTTP %s" % resp.status)
    except urllib.error.HTTPError as exc:
        out["detail"] = "上传失败：服务器返回 HTTP %s" % exc.code
    except Exception as exc:
        out["detail"] = "上传失败：%s" % (exc.__class__.__name__,)
    return out
