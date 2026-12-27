# -*- coding: utf-8 -*-
"""Crystal Wheel 版本更新检查。

区分两种情况：
1. 作者发布了新的 Release（tag 比本程序内置版本更高）：启动时主动提醒更新；
2. 仅在同一个 Release 里原地替换 exe / apk 附件：启动时不提醒，只有玩家手动点
   「检查更新」才显示有更新，并明确提示手机端是否需要重装 CrystalWheel.apk。

使用 GitHub 官方公开 API 的 releases/latest，不依赖第三方服务。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "Zrx66688/CrystalWheel"
API_URL = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASE_URL = "https://github.com/%s/releases/latest" % REPO
EXE_NAME = "CrystalWheel.exe"
APK_NAME = "CrystalWheel.apk"

# 本程序构建时的基线（随 exe 一起打包，原地迭代更新附件时由发布脚本同步维护）
BASELINE = {
    "tag": "v2.0.1",
    "apk_digest": "sha256:784cc2e3674bc260c2733b07f0888a2650f29e175b7c5e391af0320caa67cd25",
    "apk_size": 115560,
    "apk_version_code": 13,
    "apk_version_name": "2.0.1",
}

_BASELINE_CACHE: dict | None = None


def _base_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)


def baseline() -> dict:
    """读取随程序打包的版本基线 pw_version.json，缺失时回退内置常量。"""
    global _BASELINE_CACHE
    if _BASELINE_CACHE is not None:
        return _BASELINE_CACHE
    data = dict(BASELINE)
    try:
        p = _base_dir() / "pw_version.json"
        if p.is_file():
            data.update(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        pass
    _BASELINE_CACHE = data
    return data


def parse_version(text: str) -> tuple[int, ...]:
    m = re.search(r"(\d+(?:\.\d+){0,3})", str(text or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _fetch_release(timeout: float = 4.5) -> dict:
    # 绕过系统里可能损坏的 HTTP 代理（GitHub API 走 HTTP/1.1 直连更稳定）
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "CrystalWheel-Updater/1.0",
        },
    )
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read(512 * 1024).decode("utf-8"))


def _digest(asset: dict) -> str:
    return str(asset.get("digest") or "").strip().lower()


def _same_asset(asset: dict | None, digest: str, size: int | None = None) -> bool | None:
    """对比附件指纹；无法取得本地指纹时返回 None（未知）。"""
    if not asset or not digest:
        return None
    rem = _digest(asset)
    if rem and rem.startswith("sha256:"):
        return rem == digest.strip().lower()
    if size is not None and asset.get("size") is not None:
        return int(asset["size"]) == int(size)
    return None


def check(timeout: float = 4.5) -> dict:
    """返回更新检查结果；不会抛异常。"""
    base = baseline()
    local_tag = str(base.get("tag") or "v2.0.1")
    out = {
        "ok": False,
        "error": "",
        "local_tag": local_tag,
        "remote_tag": local_tag,
        "release_url": RELEASE_URL,
        "new_release": False,
        "has_update": False,
        "startup_prompt": False,
        "exe_update": False,
        "apk_update": False,
        "need_reinstall_apk": False,
        "title": "暂时无法检查更新",
        "detail": "当前无法连接 GitHub，请稍后重试。",
        "apk_hint": "",
    }
    try:
        data = _fetch_release(timeout)
    except urllib.error.HTTPError as exc:
        out["error"] = "GitHub 返回 HTTP %s" % exc.code
        out["detail"] = "检查更新失败（%s），请稍后重试。" % out["error"]
        return out
    except Exception as exc:
        out["error"] = str(exc) or type(exc).__name__
        out["detail"] = "当前无法连接 GitHub，请确认网络后重试。"
        return out

    out["ok"] = True
    remote_tag = str(data.get("tag_name") or local_tag)
    out["remote_tag"] = remote_tag
    out["release_url"] = str(data.get("html_url") or RELEASE_URL)
    assets = {str(a.get("name") or ""): a for a in (data.get("assets") or [])}
    exe_asset = assets.get(EXE_NAME)
    apk_asset = assets.get(APK_NAME)

    # 1) 新 Release：仅当远程 tag 严格高于本程序内置 tag 时成立
    new_release = parse_version(remote_tag) > parse_version(local_tag)
    out["new_release"] = new_release

    # 2) 电脑端 exe：运行时计算自身 exe 的 sha256，与 Release 附件对比
    exe_local_digest = ""
    exe_local_size = None
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable)
        try:
            exe_local_digest = file_sha256(exe_path)
            exe_local_size = exe_path.stat().st_size
        except Exception:
            pass
    else:
        # 源码运行时：若有同目录已构建的 exe，也做指纹对比
        for p in (_base_dir() / EXE_NAME, Path.cwd() / EXE_NAME):
            if p.is_file():
                try:
                    exe_local_digest = file_sha256(p)
                    exe_local_size = p.stat().st_size
                except Exception:
                    pass
                break
    exe_same = _same_asset(exe_asset, exe_local_digest, exe_local_size)
    out["exe_update"] = bool(exe_same is False or (new_release and exe_same is None))

    # 3) 手机端 APK：与随本 exe 分发的 APK 基线对比
    apk_same = _same_asset(apk_asset, str(base.get("apk_digest") or ""), base.get("apk_size"))
    out["apk_update"] = bool(apk_same is False or (new_release and apk_same is None))
    out["need_reinstall_apk"] = bool(out["apk_update"])

    out["has_update"] = bool(new_release or out["exe_update"] or out["apk_update"])
    # 启动时只在新 Release 发布时提醒；同 Release 原地更新附件不主动弹窗
    out["startup_prompt"] = bool(new_release)

    lines = []
    if new_release:
        out["title"] = "发现新版本 %s（当前 %s）" % (remote_tag, local_tag)
    elif out["has_update"]:
        out["title"] = "%s 有新的安装包更新（当前 %s）" % (remote_tag, local_tag)
    else:
        out["title"] = "已是最新版本（%s）" % local_tag

    if not out["has_update"]:
        lines.append("· 电脑端：CrystalWheel.exe 已是最新，无需更换。")
        lines.append("· 手机端：CrystalWheel.apk 无需重装，界面与功能会自动从电脑同步。")
        lines.append("打开下载页可查看版本说明与历史安装包。")
    else:
        if out["exe_update"]:
            lines.append("· 电脑端：有新的 CrystalWheel.exe，请重新下载并替换当前程序。")
        elif exe_same is True:
            lines.append("· 电脑端：CrystalWheel.exe 已是最新，无需更换。")
        else:
            lines.append("· 电脑端：新版本 %s 已发布，可前往下载页获取。" % remote_tag)
        if out["apk_update"]:
            lines.append("· 手机端：CrystalWheel.apk 有更新，需要重新安装手机 APK。")
        else:
            lines.append("· 手机端：CrystalWheel.apk 无需重装，界面与功能会自动从电脑同步。")

    out["detail"] = "\n".join(lines)
    if out["apk_update"]:
        old_ver = str(base.get("apk_version_name") or "")
        out["apk_hint"] = (
            "手机重装提醒：请下载新的 CrystalWheel.apk 覆盖安装（当前随包版本 %s）。"
            "若只是界面/按键功能更新而没有重装 APK，手机端会自动加载电脑上的新界面；"
            "只有 APK 本身变化时（如连接、传感器、全屏等原生功能）才需要重装。" % old_ver
            if old_ver else
            "手机重装提醒：请下载新的 CrystalWheel.apk 覆盖安装。"
        )
    else:
        out["apk_hint"] = "手机端无需重装 APK：本次变化会自动同步到手机界面。"
    return out


def startup_check(timeout: float = 3.5) -> dict | None:
    """启动时后台自动检查：只有发布了新 Release 才返回结果用于提醒。"""
    try:
        res = check(timeout)
    except Exception:
        return None
    if res.get("startup_prompt"):
        return res
    return None
