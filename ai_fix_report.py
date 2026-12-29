# -*- coding: utf-8 -*-
"""AI 本地修复回传工具。

当有人下载源码并用 AI 修复 Bug 后，运行本脚本即可一键生成：
  - AI_FIX_REPORT/fix.diff     完整补丁（含新增文件，可直接 git apply）
  - AI_FIX_REPORT/fix_report.md 修复说明（问题是什么 / 怎么改的 / 验证情况）
  - AI_FIX_REPORT/mailto.txt    已填好收件人与正文的邮件草稿链接

用法：
  python ai_fix_report.py \
    --problem "问题现象与根因" \
    --solution "逐文件说明怎么改的" \
    --verify "跑过哪些测试、结果如何" \
    --open-mail

只用 Python 标准库，无需安装依赖。
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import os
import platform
import subprocess
import sys
import urllib.parse
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", "AI_FIX_REPORT", "dist", "build", ".pytest_cache"}
SKIP_EXT = {".exe", ".apk", ".idsig", ".keystore", ".ico", ".pyc", ".zip", ".png", ".jpg", ".jpeg"}

ROOT = Path(__file__).resolve().parent
AUTHOR_EMAIL = "qwer1653Zhu@Gmail.com"
AUTHOR_QQ = "2213913336"
DEFAULT_OUT = ROOT / "AI_FIX_REPORT"


def git(*args: str, binary: bool = False):
    try:
        p = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, check=False)
    except FileNotFoundError:
        return None
    if binary:
        return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def diff_against_base(base: Path) -> tuple[bytes, list[str], str]:
    """无 Git 仓库时，与原始源码目录对比生成 unified diff（git apply 可直接应用）。"""
    def files_under(root: Path) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(root)
            if any(part in SKIP_DIRS for part in rel.parts) or p.suffix.lower() in SKIP_EXT:
                continue
            out[rel.as_posix()] = p
        return out

    a_files, b_files = files_under(base), files_under(ROOT)
    chunks: list[str] = []
    changed: list[str] = []
    for rel in sorted(set(a_files) | set(b_files)):
        a_text = a_files[rel].read_text("utf-8", "replace").splitlines(keepends=True) if rel in a_files else []
        b_text = b_files[rel].read_text("utf-8", "replace").splitlines(keepends=True) if rel in b_files else []
        if a_text == b_text:
            continue
        changed.append(rel)
        chunks.extend(difflib.unified_diff(
            a_text, b_text, fromfile="a/" + rel, tofile="b/" + rel,
            lineterm="\n"))
    return ("".join(chunks)).encode("utf-8"), changed, "%d files changed" % len(changed)


def collect_diff(base_dir: Path | None = None) -> tuple[bytes, list[str], str, str]:
    """收集工作区相对 HEAD 的完整改动（含未跟踪新文件）。"""
    rc, out, err = git("rev-parse", "--is-inside-work-tree")
    if rc != 0:
        if base_dir is not None:
            if not base_dir.is_dir():
                raise RuntimeError("原始源码目录不存在：%s" % base_dir)
            diff_bytes, changed, stat = diff_against_base(base_dir)
            status = "\n".join(" M " + c for c in changed)
            return diff_bytes, [], stat, status
        raise RuntimeError(
            "当前目录不是 Git 仓库（可能是下载的 ZIP 源码）。请二选一：\n"
            "  1) 改代码前先执行 git init && git add -A && git commit -m baseline，再运行本脚本；\n"
            "  2) 运行本脚本时加 --base <原始未修改源码目录>，直接对比生成 fix.diff。")

    rc, raw, err = git("ls-files", "--others", "--exclude-standard", "-z", binary=True)
    untracked = [x.decode("utf-8", "surrogateescape") for x in raw.split(b"\0") if x]
    added = []
    if untracked:
        # intent-to-add：让 git diff 把新增文件也算进去，但不暂存内容
        rc, _, err = git("add", "-N", "--", *untracked)
        if rc == 0:
            added = untracked
    try:
        has_head = git("rev-parse", "--verify", "HEAD")[0] == 0
        rc, diff_bytes, err = git("diff", "--binary", "HEAD" if has_head else "--cached", binary=True)
        if rc != 0:
            raise RuntimeError("生成 diff 失败：%s" % err.strip())
        rc, stat, _ = git("diff", "--stat", "HEAD" if has_head else "--cached")
        rc, status, _ = git("status", "--short")
    finally:
        if added:
            git("reset", "-q", "HEAD", "--", *added)
    return diff_bytes, added, stat.strip() if rc == 0 else "", status.strip()


def fill_or_placeholder(text: str | None, placeholder: str) -> str:
    value = (text or "").strip()
    return value if value else placeholder


def open_mailto(url: str) -> bool:
    try:
        if platform.system() == "Windows":
            os.startfile(url)  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", url])
        else:
            subprocess.Popen(["xdg-open", url])
        return True
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 AI 本地修复报告与 fix.diff，回传给作者")
    ap.add_argument("--problem", default="", help="问题是什么：现象、复现条件、根因")
    ap.add_argument("--solution", default="", help="怎么改的：逐文件说明修改内容与理由")
    ap.add_argument("--verify", default="", help="验证情况：跑过哪些测试、结果如何")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录（默认 AI_FIX_REPORT）")
    ap.add_argument("--open-mail", action="store_true", help="打开已填好收件人与正文的邮件草稿")
    ap.add_argument("--base", default="", help="ZIP 源码（无 .git）场景：原始未修改源码目录")
    args = ap.parse_args()

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)

    try:
        diff_bytes, added, stat, status = collect_diff(Path(args.base) if args.base else None)
    except RuntimeError as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 2

    diff_path = out / "fix.diff"
    diff_path.write_bytes(diff_bytes)

    problem = fill_or_placeholder(args.problem, "（请 AI 填写：问题现象、复现条件、根因，定位到具体文件/函数）")
    solution = fill_or_placeholder(args.solution, "（请 AI 填写：逐文件说明改了什么、为什么这么改）")
    verify = fill_or_placeholder(args.verify, "（请 AI 填写：运行了哪些回归测试或手工验证，结果如何）")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    changed = "\n".join("- `%s`" % line.strip() for line in status.splitlines() if line.strip()) or "- （未检测到改动）"

    body = f"""# Crystal Wheel · 掌舵 — AI 本地修复报告

- 生成时间：{now}
- 环境：{platform.system()} {platform.release()} / Python {platform.python_version()}
- 补丁文件：`{diff_path.name}`（在仓库根目录执行 `git apply {diff_path.name}` 即可应用）
- 收件人：{AUTHOR_EMAIL} / QQ {AUTHOR_QQ}

## 1. 问题是什么

{problem}

## 2. 怎么改的

{solution}

## 3. 修改文件清单

{changed}

```text
{stat or '（无 diff 统计）'}
```

## 4. 验证情况

{verify}

## 5. 提交给作者

把 `fix_report.md` 作为邮件正文、`fix.diff` 作为附件，发送至 **{AUTHOR_EMAIL}**，或发 QQ **{AUTHOR_QQ}**；
也欢迎直接提交 GitHub PR（`https://github.com/Zrx66688/CrystalWheel/pulls`）。
请不要自行发布 Release 或替换线上安装包，由作者核对并跑完回归后合并。
"""
    report_path = out / "fix_report.md"
    report_path.write_text(body, encoding="utf-8")

    subject = "Crystal Wheel AI 本地修复：" + (args.problem.strip().splitlines()[0][:60] if args.problem.strip() else "请查看 fix.diff")
    mailto = "mailto:%s?subject=%s&body=%s" % (
        AUTHOR_EMAIL,
        urllib.parse.quote(subject),
        urllib.parse.quote(body[:15000]),
    )
    (out / "mailto.txt").write_text(mailto, encoding="utf-8")

    if args.open_mail:
        opened = open_mailto(mailto)
        print("MAIL DRAFT:", "已打开默认邮件客户端" if opened else "无法自动打开，请手动复制 mailto.txt 的内容")
    print("REPORT:", report_path)
    print("DIFF:  ", diff_path, "(%d bytes)" % diff_path.stat().st_size)
    print("SEND:  ", AUTHOR_EMAIL, "/ QQ", AUTHOR_QQ, "（记得把 fix.diff 作为附件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
