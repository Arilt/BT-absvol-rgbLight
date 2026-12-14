#!/usr/bin/env python3
"""离线重建：用备份包里的原厂库 + 源码快照重新构建两个持久化模块（不需要手机、不需要网络）。

输入（二选一）：
    <bundle.zip>     backup_bundle.py 产出的备份包（同目录有 .zip.sha256 时先校验整包）
    --from-dir DIR   已解压的备份包目录（仍会校验 DIR/SHA256SUMS）

流程：
    1) 校验备份包：整包 sidecar（如有）→ 包内 SHA256SUMS 全部文件 → BACKUP_INFO.json 中的原厂库哈希/大小
    2) 解压到工作目录（<out>/_offline_bundle），读取原厂 libbluetooth_qti.so
    3) 调 build_magisk_module.py：检查原厂 sha256 + 5 处指令编码 → 打 4 字节补丁 → 出 Magisk zip
       → 再核对补丁库 sha256 与 Magisk zip sha256（与 BACKUP_INFO 记录一致才算通过）
    4) 调 build_xposed_module.py（需要工具链）：aapt2/javac/d8/zipalign/apksigner → 出 LSPosed apk
       包内带 signing/btabsvol.p12 时直接用它签名（与设备已装 APK 同签名，可覆盖安装）
    5) 自检产物结构并打印哈希

用法（仓库根目录，或解压后的备份包内 repo/ 目录均可）：
    python scripts/persist/rebuild_offline.py backup/bt-absvol-persist-backup-v1.4.1-xxxx.zip \
        --toolchain C:/path/to/toolchain --out out
    python scripts/persist/rebuild_offline.py --from-dir D:/unzipped_bundle \
        --toolchain C:/path/to/toolchain --out out
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

STOCK_SHA256 = "a45482b7996b34691475dbdd3944746f5766067a47166f55784c174026fb07cb"
PATCHED_SHA256 = "54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16"
STOCK_REL = "backup/persist/libbluetooth_qti.stock.so"


def die(msg: str) -> None:
    print("错误: " + msg, file=sys.stderr, flush=True)
    raise SystemExit(1)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def safe_extract(zf: zipfile.ZipFile, dst: Path) -> None:
    """解压到 dst，拒绝绝对路径 / 上跳路径 / 反斜杠路径。"""
    dst_res = dst.resolve()
    for zi in zf.infolist():
        name = zi.filename
        parts = Path(name.replace("\\", "/")).parts
        if name.startswith(("/", "\\")) or ".." in parts or ":" in name:
            die(f"备份包包含非法路径: {name}")
        target = (dst / name).resolve()
        if target != dst_res and dst_res not in target.parents:
            die(f"备份包路径越界: {name}")
        if zi.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(zi) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)


def verify_sums(base: Path) -> int:
    """校验 base/SHA256SUMS 列出的每个文件，返回文件数。"""
    sums = base / "SHA256SUMS"
    if not sums.is_file():
        die(f"缺少校验清单: {sums}")
    bad, n = [], 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        h, rel = line.split(None, 1)
        rel = rel.strip().lstrip("*")
        p = base / rel
        if not p.is_file():
            bad.append(f"  缺失: {rel}")
            continue
        got = sha256_file(p)
        if got != h.lower():
            bad.append(f"  不一致: {rel}\n    期望 {h}\n    实际 {got}")
        n += 1
    if bad:
        die("备份包校验失败:\n" + "\n".join(bad))
    return n


def check_sidecar(zip_path: Path) -> None:
    sc = Path(str(zip_path) + ".sha256")
    if not sc.is_file():
        print(f"[verify] 未找到整包校验文件 {sc.name}，跳过整包校验（包内 SHA256SUMS 仍会校验）", flush=True)
        return
    want = sc.read_text(encoding="utf-8").split()[0].lower()
    got = sha256_file(zip_path)
    if got != want:
        die(f"整包 SHA-256 不符:\n  期望 {want}\n  实际 {got}")
    print(f"[verify] 整包 sha256 通过: {got}", flush=True)


def resolve_source(a, out_dir: Path) -> Path:
    """把备份包放到本地目录（或直接使用已解压目录），返回包根目录。"""
    if a.from_dir:
        base = Path(a.from_dir)
        if not base.is_dir():
            die(f"--from-dir 不是目录: {base}")
        n = verify_sums(base)
        print(f"[verify] 已解压包 SHA256SUMS 通过: {n} 个文件  ({base})", flush=True)
        return base
    if not a.bundle:
        die("请给出备份包路径 <bundle.zip>，或使用 --from-dir <解压目录>")
    zip_path = Path(a.bundle)
    if not zip_path.is_file():
        die(f"找不到备份包: {zip_path}")
    check_sidecar(zip_path)
    base = out_dir / "_offline_bundle"
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            bad = zf.testzip()
            if bad:
                die(f"备份包 CRC 校验失败: {bad}")
            safe_extract(zf, base)
    except zipfile.BadZipFile as e:
        die(f"不是有效的 zip: {e}")
    n = verify_sums(base)
    print(f"[verify] 包内 SHA256SUMS 通过: {n} 个文件  (解压到 {base})", flush=True)
    return base


def require_repo_layout() -> None:
    need = [
        ROOT / "VERSION",
        ROOT / "magisk" / "bt-absvol-persist" / "module.prop",
        ROOT / "xposed" / "bt-absvol-hook" / "AndroidManifest.xml",
        HERE / "build_magisk_module.py",
        HERE / "build_xposed_module.py",
    ]
    miss = [str(p) for p in need if not p.is_file()]
    if miss:
        die("当前脚本不在完整的源码树内，缺少:\n  " + "\n  ".join(miss) +
            "\n请使用备份包内 repo/ 目录下的脚本，或在仓库根目录运行。")


def main() -> None:
    ap = argparse.ArgumentParser(description="从备份包离线重建 Magisk 模块与 LSPosed APK")
    ap.add_argument("bundle", nargs="?", help="备份包 zip（backup_bundle.py 产出）")
    ap.add_argument("--from-dir", help="已解压的备份包目录（与 bundle 二选一）")
    ap.add_argument("--toolchain", help="Android 工具链根目录（含 jdk/ bt/ plat/ dl/），APK 构建需要")
    ap.add_argument("--out", default=str(ROOT / "build"), help="产物输出目录（默认 <仓库>/build）")
    a = ap.parse_args()
    if a.bundle and a.from_dir:
        die("bundle 与 --from-dir 只能给一个")

    out_dir = Path(a.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    base = resolve_source(a, out_dir)

    info_path = base / "BACKUP_INFO.json"
    if not info_path.is_file():
        die(f"备份包缺少 BACKUP_INFO.json: {info_path}")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    tgt = info.get("target", {})

    # 原厂库三重核对：包内清单 -> BACKUP_INFO -> 本脚本内置常量
    stock = base / STOCK_REL
    if not stock.is_file():
        die(f"备份包缺少原厂库: {STOCK_REL}")
    stock_sha = sha256_file(stock)
    if stock_sha != STOCK_SHA256:
        die(f"原厂库 sha256 不符: {stock_sha} != {STOCK_SHA256}")
    if tgt.get("stock_sha256") and tgt["stock_sha256"] != stock_sha:
        die("原厂库与 BACKUP_INFO.json 记录不符")
    if tgt.get("stock_size") and tgt["stock_size"] != stock.stat().st_size:
        die(f"原厂库大小不符: {stock.stat().st_size} != {tgt['stock_size']}")
    print(f"[verify] 原厂库 sha256 通过: {stock_sha}  ({stock.stat().st_size} bytes)", flush=True)

    require_repo_layout()
    py = sys.executable
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    commit = (info.get("git", {}).get("commit") or "")[:7]
    print(f"[build] 仓库版本 v{version}（备份记录 commit {commit}），输出目录 {out_dir}", flush=True)

    # ---- 1) Magisk 模块 ----
    print("\n[build] === Magisk 模块 ===", flush=True)
    subprocess.run([py, str(HERE / "build_magisk_module.py"), "--stock", str(stock), "--out", str(out_dir)], check=True)
    patched = out_dir / "libbluetooth_qti.patched.so"
    if not patched.is_file() or sha256_file(patched) != PATCHED_SHA256:
        die("补丁库校验失败（产物缺失或哈希与预期不符）")
    magisk_zip = out_dir / f"bt-absvol-persist-magisk-v{version}.zip"
    if not magisk_zip.is_file():
        die(f"未生成 Magisk 模块: {magisk_zip}")
    zip_sha = sha256_file(magisk_zip)
    exp_zip = tgt.get("magisk_zip_sha256")
    if exp_zip:
        if zip_sha != exp_zip:
            die(
                "Magisk 模块 zip 哈希与备份记录不一致：\n"
                f"  期望（备份时）{exp_zip}\n  本次重建      {zip_sha}\n"
                f"  可能原因：备份后仓库 VERSION（当前 v{version}）或 magisk/ 模板、docs 之外的源码有改动。\n"
                "  若确认是新版本可忽略，否则请核对源码快照。"
            )
        print(f"[verify] Magisk zip 哈希与备份记录一致: {zip_sha}")
    else:
        print(f"[verify] 备份未记录 Magisk zip 哈希，仅校验补丁库: {zip_sha}")

    # ---- 2) LSPosed 模块 ----
    print("\n[build] === LSPosed 模块 ===", flush=True)
    cmd = [py, str(HERE / "build_xposed_module.py"), "--out", str(out_dir)]
    ks = base / "signing" / "btabsvol.p12"
    if ks.is_file():
        sign = info.get("signing") or {}
        cmd += ["--keystore", str(ks),
                "--ks-alias", sign.get("alias") or "btabsvol",
                "--ks-pass", sign.get("ks_pass") or "android"]
        print(f"[build] 使用备份包内签名密钥: {ks}（alias={sign.get('alias') or 'btabsvol'}）", flush=True)
    else:
        print("[build] 备份包未带签名密钥：将使用（或自动生成）当前仓库 signing/btabsvol.p12，\n"
              "        若与设备已装 APK 不同签名，需先卸载旧 APK 再安装。", flush=True)
    if a.toolchain:
        cmd += ["--toolchain", a.toolchain]
    subprocess.run(cmd, check=True)

    xver = (info.get("target") or {}).get("xposed_version", "")
    apk = out_dir / f"bt-absvol-hook-v{xver}.apk"
    if not apk.is_file():
        hits = sorted(out_dir.glob("bt-absvol-hook-*.apk"))
        if not hits:
            die("未生成 LSPosed APK")
        apk = hits[-1]
    with zipfile.ZipFile(apk) as zf:
        names = set(zf.namelist())
        for need in ("AndroidManifest.xml", "classes.dex", "assets/xposed_init", "resources.arsc"):
            if need not in names:
                die(f"APK 缺少 {need}")
        entry = zf.read("assets/xposed_init").decode("utf-8").strip()
    print(f"[verify] APK 结构通过，入口 = {entry}", flush=True)

    # ---- 3) 汇总 ----
    print("\n=========== 离线重建完成 ===========")
    print(f"Magisk 模块 : {magisk_zip}")
    print(f"              sha256 = {zip_sha}")
    print(f"LSPosed APK : {apk}")
    print(f"              sha256 = {sha256_file(apk)}  （含打包时间戳，每次不同属正常；签名密钥一致即可）")
    print(f"补丁库      : {patched}")
    print(f"              sha256 = {PATCHED_SHA256}")
    print("\n装回手机（仓库根目录，需 adb + root）:")
    print(f"  1) 将上面 zip / apk 复制到仓库 build/，原厂库存于 {STOCK_REL}")
    print("  2) python scripts/persist/persist_ctl.py install --reboot")
    print("  3) python scripts/persist/persist_ctl.py status")


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)
    except subprocess.CalledProcessError as e:
        die(f"子构建失败（退出码 {e.returncode}），见上方输出")
