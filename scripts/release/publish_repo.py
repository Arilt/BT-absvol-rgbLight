#!/usr/bin/env python3
"""从本地源仓库生成一个可公开的发布仓库（保留提交历史）。

做什么
  1. 完整克隆源仓库到 --out（不硬链接，独立 .git）；
  2. 用 git-filter-repo 整理历史与工作树：
       - 按规则文件把真实设备标识 / 个人路径 / 邮箱替换为占位符；
       - 从历史中排除原厂大二进制（vdex/odex/坏补丁 zip）；
       - 用 mailmap 统一提交作者邮箱；
  3. 把开发分支整理为 main，并追加一个 CI 内容检查门禁 workflow；
  4. 对工作树与全部历史做残留扫描，打印报告；任何命中都会以非 0 退出。

规则文件默认 scripts/release/scrub_rules.local.txt（被 .gitignore 忽略，不随仓库分发），
每行 `OLD==>NEW`，同时可直接作为 git-filter-repo 的 --replace-text 输入。

用法
  python scripts/release/publish_repo.py --out ../BT-absvol-rgbLight \
      --filter-repo <工具链目录>/pylibs313/git_filter_repo.py
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_RULES = HERE / "scrub_rules.local.txt"

# 原厂二进制（版权不清晰、体积大、且是已标记 DO NOT USE 的失败补丁），不从历史发布
EXCLUDES = (
    "modules/v1.0.0/work",
    "modules/v1.0.0/magisk_module_stage/system",
    "modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk.zip",
    "modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk-DO-NOT-USE.zip",
)

# 通用敏感模式（与具体规则文件无关，防止以后新提交带进来）
GENERIC_PATTERNS = (
    r"([0-9a-f]{2}:){5}[0-9a-f]{2}",
    r"[A-Za-z]:[/\\]Users[/\\]",
    r"/home/[A-Za-z0-9._-]+/",
)
PLACEHOLDER_MAC = "AA:BB:CC:DD:EE:FF"
GUARD_PATH = ".github/workflows/leak-guard.yml"

LEAK_GUARD_YML = """name: leak-guard

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Scan tree, history and commit messages
        run: |
          set -euo pipefail
          # 检测模式按片段拼接，避免模式文本被自身扫描命中
          PAT='([0-9a-f]{2}:){5}[0-9a-f]{2}'
          PAT="${PAT}|d69a""6aec"
          PAT="${PAT}"'|Users[/\\\\]+Arilt'
          PAT="${PAT}|Github""-Push"
          PAT="${PAT}|fox""mail"
          PAT="${PAT}|2026-""12-14-02-19-14"
          hits="$(
            { git grep -I -n -i -E "$PAT" $(git rev-list --all) 2>/dev/null || true
              git log --all --format=%B
            } | grep -v -i 'AA:BB:CC:DD:EE:FF' \\
              | grep -E -i "$PAT" || true
          )"
          if [ -n "$hits" ]; then
            echo "$hits"
            echo "::error::leak guard: sensitive pattern found"
            exit 1
          fi
          echo "leak guard: clean"
"""


def run(args, cwd=None, check=True, text=True):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=text, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise SystemExit(f"[fail] {' '.join(str(a) for a in args)}\n{p.stdout}\n{p.stderr}")
    return p


def find_filter_repo(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise SystemExit(f"[fail] 找不到 git-filter-repo: {p}")
        return p
    # 常见位置：工具链目录 / 仓库内工作目录
    for cand in (ROOT.parent / "toolchain" / "pylibs313" / "git_filter_repo.py",
                 ROOT / "work" / "pylibs313" / "git_filter_repo.py"):
        if cand.is_file():
            return cand
    raise SystemExit("[fail] 未找到 git_filter_repo.py，请用 --filter-repo 指定（pip install git-filter-repo 即可）")


def load_rules(path: Path) -> list[tuple[str, str]]:
    if not path.is_file():
        raise SystemExit(f"[fail] 缺少规则文件: {path}\n       至少包含设备序列号 / MAC / 个人路径 / 邮箱的 旧值==>新值 行")
    rules = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        if "==>" not in line:
            raise SystemExit(f"[fail] 规则第 {i} 行格式应为 OLD==>NEW")
        old, new = line.split("==>", 1)
        if old:
            rules.append((old, new))
    return rules


def scan_patterns(rules: list[tuple[str, str]]) -> str:
    parts = list(GENERIC_PATTERNS)
    for old, new in rules:
        if old != new:
            parts.append(re.escape(old))
    return "|".join(parts)


def scan(repo: Path, revs: list[str], pattern: str) -> list[str]:
    p = run(["git", "grep", "-I", "-n", "-i", "-E", pattern, *revs], cwd=repo, check=False)
    hits = []
    for line in p.stdout.splitlines():
        low = line.lower()
        if PLACEHOLDER_MAC.lower() in low:
            continue
        hits.append(line)
    return hits


def large_blobs(repo: Path, limit: int) -> list[tuple[int, str]]:
    out = run(["git", "rev-list", "--objects", "--all"], cwd=repo).stdout
    if not out.strip():
        return []
    p = subprocess.run(["git", "cat-file", "--batch-check=%(objecttype) %(objectsize) %(rest)"],
                       input=out, cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace")
    big = []
    for line in p.stdout.splitlines():
        bits = line.split(" ", 2)
        if len(bits) == 3 and bits[0] == "blob" and bits[1].isdigit() and int(bits[1]) > limit:
            size = int(bits[1])
            if size > limit:
                big.append((size, bits[2]))
    return sorted(set(big), reverse=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 GitHub 发布仓库")
    ap.add_argument("--src", default=str(ROOT), help="源仓库根目录（默认当前仓库）")
    ap.add_argument("--out", required=True, help="输出目录（必须不存在，且在源仓库之外）")
    ap.add_argument("--rules", default=str(DEFAULT_RULES), help="发布规则文件（OLD==>NEW 行）")
    ap.add_argument("--filter-repo", default=None, help="git_filter_repo.py 路径")
    ap.add_argument("--email", default="arlilt@users.noreply.github.com", help="重写后的提交邮箱（noreply）")
    ap.add_argument("--branch", default=None, help="作为发布 main 的分支（默认取源仓库当前分支）")
    ap.add_argument("--no-guard", action="store_true", help="不追加 .github/workflows/leak-guard.yml")
    ap.add_argument("--max-blob-mb", type=int, default=1, help="超过该体积的对象视为大文件告警")
    a = ap.parse_args()

    src = Path(a.src).resolve()
    out = Path(a.out).resolve()
    rules_path = Path(a.rules).resolve()
    if out.exists():
        raise SystemExit(f"[fail] 输出目录已存在: {out}")
    if src == out or src in out.parents:
        raise SystemExit("[fail] 输出目录不能在源仓库内部")
    if run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=src).stdout.strip():
        raise SystemExit("[fail] 源仓库有未提交的已跟踪改动，请先提交再发布")
    rules = load_rules(rules_path)
    fr_py = find_filter_repo(a.filter_repo)
    branch = a.branch or run(["git", "branch", "--show-current"], cwd=src).stdout.strip()
    if not branch:
        raise SystemExit("[fail] 源仓库处于 detached HEAD，请用 --branch 指定")

    print(f"[1/5] 克隆 {src} -> {out}")
    run(["git", "clone", "--quiet", "--no-hardlinks", "--no-local", src.as_uri(), str(out)])

    print(f"[2/5] git-filter-repo 整理历史（{len(rules)} 条替换规则，剔除 {len(EXCLUDES)} 个路径）")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        repl = td / "replacements.txt"
        # filter-repo 的 replace-text 逐行应用；同时作用于提交信息
        repl.write_text("\n".join(f"{o}==>{n}" for o, n in rules) + "\n", encoding="utf-8")
        mailmap = td / "mailmap.txt"
        mailmap.write_text(
            f"Arilt <{a.email}> <arlilt@users.noreply.github.com>\n"
            f"Arilt <{a.email}> Arilt <arlilt@users.noreply.github.com>\n",
            encoding="utf-8",
        )
        cmd = [sys.executable, str(fr_py), "--force",
               "--replace-text", str(repl), "--replace-message", str(repl),
               "--mailmap", str(mailmap)]
        for p in EXCLUDES:
            cmd += ["--path", p]
        cmd.append("--invert-paths")
        p = run(cmd, cwd=out, check=False)
        if p.returncode != 0:
            raise SystemExit(f"[fail] git-filter-repo 失败\n{p.stdout[-3000:]}\n{p.stderr[-3000:]}")
        for line in (p.stdout + p.stderr).splitlines():
            if line.strip().startswith(("Parsed", "New history", "WARNING", "NOTE")):
                print("      " + line.strip())

    print("[3/5] 整理分支并设置统一的提交身份")
    cur = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=out).stdout.strip()
    for b in run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads"], cwd=out).stdout.split():
        if b != cur:
            run(["git", "branch", "-D", b], cwd=out)
    run(["git", "branch", "-M", "main"], cwd=out)
    run(["git", "config", "user.name", "Arilt"], cwd=out)
    run(["git", "config", "user.email", a.email], cwd=out)

    if not a.no_guard:
        print("[4/5] 追加发布门禁 workflow")
        g = out / GUARD_PATH
        g.parent.mkdir(parents=True, exist_ok=True)
        g.write_text(LEAK_GUARD_YML, encoding="utf-8", newline="\n")
        run(["git", "add", GUARD_PATH], cwd=out)
        run(["git", "commit", "-q", "-m", "ci: 增加仓库内容合规检查门禁"], cwd=out)
    else:
        print("[4/5] 跳过 workflow")

    print("[5/5] 残留校验")
    pattern = scan_patterns(rules)
    commits = run(["git", "rev-list", "--all"], cwd=out).stdout.split()
    tree_hits = scan(out, ["HEAD"], pattern)
    hist_hits = scan(out, commits, pattern)
    emails = sorted(set(run(["git", "log", "--all", "--format=%ae%n%ce"], cwd=out).stdout.split()))
    big = large_blobs(out, a.max_blob_mb * 1024 * 1024)

    report = []
    report.append(f"output          : {out}")
    report.append(f"branch          : main")
    report.append(f"commits         : {len(commits)}")
    report.append(f"author emails   : {', '.join(emails)}")
    report.append(f"current tree h  : {tree_hits and len(tree_hits) or 0}")
    report.append(f"history hits    : {len(hist_hits)}")
    report.append(f"blobs > {a.max_blob_mb}MB   : {len(big)}")
    report.extend(f"                  {s // 1024}KB  {p}" for s, p in big[:10])
    text = "\n".join(report)
    (out.parent / (out.name + ".report.txt")).write_text(text + "\n", encoding="utf-8")
    print(text)

    bad = False
    if tree_hits:
        bad = True
        print("\n[!] 工作树仍有残留：")
        print("\n".join(tree_hits[:40]))
    if hist_hits:
        bad = True
        uniq = sorted({line.split(":", 1)[0] + ":" + line.split(":", 2)[1] for line in hist_hits})[:40]
        print(f"\n[!] 历史中仍有 {len(hist_hits)} 处残留（按 commit:file 去重前 40 条）：")
        print("\n".join(uniq))
    if big:
        print("\n[i] 仍有超过阈值的对象（确认是否有意保留）")
    if bad:
        print("\n结果：未通过，请检查规则文件或源仓库内容后重试。")
        return 1
    print("\n结果：通过。下一步：")
    print(f"  git -C {out} remote add origin git@github.com:<账号>/<仓库>.git")
    print(f"  git -C {out} push -u origin main")
    print("  建议先建 private 仓库推送，确认无误后再转 public。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
