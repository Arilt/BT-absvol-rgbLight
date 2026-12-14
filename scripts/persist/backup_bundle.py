#!/usr/bin/env python3
"""备份脚本：把离线重建所需的全部材料打成一个自包含的备份包（zip）。

和 `persist_ctl.py backup`（只做安装前快照）的区别：
  · 本脚本产出的是**可带走的单文件备份包**，用于在另一台机器（或手机已刷机/出手后）
    完全离线地重建两个持久化模块——不需要手机、不需要网络；
  · 包内自带重建所需源码快照（repo/）、原厂蓝牙库、校验清单、说明文档；
  · 可选带上 APK 签名密钥，重建出的 APK 与设备上已装的同签名，可直接覆盖安装。

用法（仓库根目录执行，Python 3.9+，仅用标准库）：
    python scripts/persist/backup_bundle.py              # 有设备：刷新快照后打包（推荐）
    python scripts/persist/backup_bundle.py --from-local # 无设备：只用 backup/persist/ 现有快照打包
    python scripts/persist/backup_bundle.py --no-lsposed # 不打包 LSPosed 配置库快照（含其它模块名）
    python scripts/persist/backup_bundle.py --no-source  # 不带源码快照（仅材料）
    python scripts/persist/backup_bundle.py --no-signing-key  # 不带 APK 签名密钥

输出：
    backup/bt-absvol-persist-backup-v<版本>-<时间戳>.zip
    backup/bt-absvol-persist-backup-v<版本>-<时间戳>.zip.sha256   （整包 SHA-256）

包内结构：
    README.txt                        校验 / 离线重建 / 装回 / 还原 步骤
    BACKUP_INFO.json                  版本、补丁参数、哈希、设备信息、文件清单
    SHA256SUMS                        除自身外所有文件的 SHA-256
    backup/persist/libbluetooth_qti.stock.so (+ .sha256 / manifest.json)
    backup/persist/lsposed_db/        可选：LSPosed 配置库快照
    signing/btabsvol.p12              可选：APK 签名密钥
    repo/                             可选：重建所需源码快照
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import persist_ctl as pc  # noqa: E402  复用其常量/Adb/快照逻辑，保持哈希口径一致

BUNDLE_SCHEMA = 1
DEVICE_PROPS = (
    "ro.product.model",
    "ro.product.device",
    "ro.product.brand",
    "ro.build.display.id",
    "ro.build.version.release",
    "ro.build.version.sdk",
    "ro.build.version.incremental",
    "ro.build.fingerprint",
    "ro.miui.ui.version.name",
    "ro.product.cpu.abi",
    "ro.product.cpu.abilist",
)
# 重建所需源码（相对仓库根）：文件或目录
SOURCE_ITEMS = (
    "VERSION",
    "magisk/bt-absvol-persist",
    "xposed/bt-absvol-hook",
    "scripts/persist/build_magisk_module.py",
    "scripts/persist/build_xposed_module.py",
    "scripts/persist/rebuild_offline.py",
    "scripts/persist/persist_ctl.py",
    "docs/INSTALL_GUIDE.md",
    "docs/PERSISTENCE_SOLUTION.md",
    "docs/ABS_VOLUME_SOLUTION.md",
)
SKIP_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}
SKIP_SUFFIX = {".pyc", ".pyo", ".class", ".tmp", ".bak", ".orig"}


def die(msg: str) -> None:
    print("错误: " + msg, file=sys.stderr, flush=True)
    raise SystemExit(1)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(p.read_bytes())


def git_info() -> dict:
    def run(*args: str) -> str:
        r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return r.stdout.strip() if r.returncode == 0 else ""

    dirty = run("status", "--porcelain", "--untracked-files=no")
    return {
        "commit": run("rev-parse", "HEAD"),
        "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(dirty),
        "dirty_files": dirty.splitlines()[:20] if dirty else [],
    }


# ----------------------------------------------------------------------------- 设备信息 / 快照
def collect_device_info(adb) -> dict:
    props = {}
    for k in DEVICE_PROPS:
        v = adb.shell(f"getprop {k}", check=False).strip()
        if v:
            props[k] = v
    magisk_ver = [ln.strip() for ln in adb.su("magisk -V; magisk -v", check=False).splitlines() if ln.strip()]
    lsp = adb.su(
        "for d in /data/adb/modules/zygisk_lsposed /data/adb/modules/riru_lsposed "
        "/data/adb/modules/lsposed; do [ -f $d/module.prop ] && grep -E '^(version|versionCode)=' $d/module.prop && break; done",
        check=False,
    )
    lib_sha = adb.su(f"sha256sum {pc.DEV_LIB}", check=False).split()
    mod_dir = adb.su(
        f"ls -d /data/adb/modules/{pc.MAGISK_ID} /data/adb/modules_update/{pc.MAGISK_ID} 2>/dev/null",
        check=False,
    ).strip()
    return {
        "serial": adb.serial,
        "props": props,
        "magisk_version": magisk_ver,
        "lsposed_prop": [ln.strip() for ln in lsp.splitlines() if ln.strip()],
        "lib_path": pc.DEV_LIB,
        "lib_sha256_on_device": lib_sha[0] if lib_sha else "",
        "lib_stat": adb.su(f"ls -laZ {pc.DEV_LIB}", check=False),
        "magisk_module_installed": bool(mod_dir),
        "apk_installed": bool(adb.shell(f"pm path {pc.PKG}", check=False).strip()),
    }


def refresh_snapshot(adb) -> None:
    """有设备：刷新 backup/persist/ 快照（原厂库 + LSPosed 配置库 + manifest）。"""
    stock = pc.BACKUP_DIR / "libbluetooth_qti.stock.so"
    dev_sha = adb.su(f"sha256sum {pc.DEV_LIB}", check=False).split()
    dev_sha = dev_sha[0] if dev_sha else ""
    ok_local = stock.is_file() and sha256_file(stock) == pc.STOCK_SHA256
    if not ok_local and dev_sha != pc.STOCK_SHA256:
        die(
            "本地没有通过校验的原厂库，且设备上的库也不是原厂 "
            f"(设备 sha256={dev_sha or '未知'})。\n"
            "      说明设备正被 Magisk 覆盖为补丁库；请先 `python scripts/persist/persist_ctl.py uninstall` 并重启，\n"
            "      再运行本脚本备份；或对已存在的原厂库备份使用 --from-local。"
        )
    pc.cmd_backup(adb, None)
    if not (stock.is_file() and sha256_file(stock) == pc.STOCK_SHA256):
        die(f"备份后的原厂库校验失败: {stock}")
    # 用更完整的设备信息覆盖 manifest（保留 cmd_backup 写入的字段）
    manifest_path = pc.BACKUP_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest["device"] = collect_device_info(adb)
    manifest["lib_sha256_expected_stock"] = pc.STOCK_SHA256
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def use_local_snapshot() -> None:
    """无设备：只校验现有本地快照，不访问 adb。"""
    stock = pc.BACKUP_DIR / "libbluetooth_qti.stock.so"
    if not stock.is_file():
        die(f"找不到本地原厂库备份: {stock}\n      请连上设备运行本脚本（不带 --from-local），或先放入该文件。")
    got = sha256_file(stock)
    if got != pc.STOCK_SHA256:
        die(f"本地原厂库校验失败: {got} != {pc.STOCK_SHA256}")
    (pc.BACKUP_DIR / "libbluetooth_qti.stock.so.sha256").write_text(
        f"{pc.STOCK_SHA256}  libbluetooth_qti.stock.so\n", encoding="utf-8")
    man = pc.BACKUP_DIR / "manifest.json"
    if not man.exists():
        man.write_text(json.dumps({
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "source": "local-snapshot",
            "lib_sha256_on_device": pc.STOCK_SHA256,
            "note": "由 backup_bundle.py --from-local 生成（未连接设备）",
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ----------------------------------------------------------------------------- 打包
def read_xposed_version() -> str:
    m = re.search(r'versionName\s*=\s*"([^"]+)"', (ROOT / "xposed" / "bt-absvol-hook" / "AndroidManifest.xml").read_text(encoding="utf-8"))
    return m.group(1) if m else "0.0.0"


def collect_source_entries() -> list[tuple[str, bytes, int]]:
    out: list[tuple[str, bytes, int]] = []

    def add(p: Path) -> None:
        rel = p.relative_to(ROOT).as_posix()
        mode = 0o100755 if p.suffix == ".sh" else 0o100644
        out.append((f"repo/{rel}", p.read_bytes(), mode))

    for item in SOURCE_ITEMS:
        p = ROOT / item
        if p.is_file():
            add(p)
        elif p.is_dir():
            for q in sorted(p.rglob("*")):
                if q.is_file() and not any(part in SKIP_NAMES for part in q.parts) and q.suffix not in SKIP_SUFFIX:
                    add(q)
        else:
            print(f"[warn] 源码快照缺少: {item}（跳过）", file=sys.stderr)
    return out


def make_readme(info: dict) -> str:
    t = info["target"]
    ver = info["tool_version"]
    commit = (info.get("git", {}).get("commit") or "")[:7]
    xver = t["xposed_version"]
    stock_note = "包含" if info["includes"]["signing_key"] else "未包含（重建时会新生成一把密钥，装到已有旧 APK 的设备上需先卸载旧 APK）"
    lsp_note = "包含" if info["includes"]["lsposed_snapshot"] else "未包含（重建不需要；需要还原 LSPosed 配置时另行备份）"
    return f"""蓝牙音箱绝对音量持久化 — 离线备份包
=====================================

生成时间 : {info['created']}
仓库版本 : v{ver}  (commit {commit})
生成脚本 : scripts/persist/backup_bundle.py

一、这个包是什么
  它是 bt_absvol_persist（Magisk 模块）与 io.github.arlilt.btabsvol（LSPosed 模块）的
  「离线重建材料」：不依赖手机、不依赖网络，只用本包 + Android 构建工具链，就能重新
  生成 Magisk 模块 zip 与 LSPosed 模块 apk。原厂蓝牙库从未被改写，所以本包也是
  核对系统库版本、确认补丁可安全复现的依据。

二、包内文件
  BACKUP_INFO.json                              版本、补丁参数、哈希、设备信息、文件清单
  SHA256SUMS                                    除本文件及自身外，包内所有文件的 SHA-256
  backup/persist/libbluetooth_qti.stock.so      原厂 /system/lib64/libbluetooth_qti.so（未修改）
  backup/persist/libbluetooth_qti.stock.so.sha256
  backup/persist/manifest.json                  备份时的设备状态与属性
  backup/persist/lsposed_db/                    LSPosed 配置库快照（{lsp_note}）
  signing/btabsvol.p12                          APK 签名密钥（{stock_note}）
  repo/                                         重建所需源码快照（VERSION、magisk/、xposed/、scripts/persist/、docs/）

  关键参数
    原厂库 sha256 : {t['stock_sha256']}
    补丁库 sha256 : {t['patched_sha256']}
    补丁点        : 文件偏移 {t['patch']['offset']}  {t['patch']['from']} (b.ne) -> {t['patch']['to']} (nop)

三、校验完整性
  1) 整包：与本 zip 同目录的 .zip.sha256 文件，内容为整包 SHA-256
  2) 包内：解压后在该目录执行      sha256sum -c SHA256SUMS      （Windows 可用 Git Bash）
     或交给重建脚本自动校验（第四节的脚本第一步就会校验）

四、离线重建（不需要手机、不需要网络；只需要 Python 3.9+ 与下列工具链）
  工具链（Windows 上可由仓库的 toolchain/ 目录提供，或自行下载后按布局摆放）：
    OpenJDK 17                    https://repo.huaweicloud.com/openjdk/17.0.2/openjdk-17.0.2_windows-x64_bin.zip
    Android build-tools 28.0.3    https://dl.google.com/android/repository/build-tools_r28.0.3-windows.zip
    Android platform android-9    https://dl.google.com/android/repository/platform-28_r06.zip
    Xposed API 82                 https://maven.aliyun.com/repository/public/de/robv/android/xposed/api/82/api-82.jar
  目录布局：
    <toolchain>/jdk/jdk-17.0.2/bin/javac.exe
    <toolchain>/bt/android-9/{{aapt2.exe,zipalign.exe,lib/d8.jar,lib/apksigner.jar}}
    <toolchain>/plat/android-9/android.jar
    <toolchain>/dl/api-82.jar

  先解压本包到一个目录 D，然后二选一：

  方式 A：直接对 zip 执行（把 <包>.zip 与 <包>.zip.sha256 放在同一目录）
    python D/repo/scripts/persist/rebuild_offline.py <包>.zip --toolchain <toolchain目录> --out D/out

  方式 B：对已解压目录执行
    python D/repo/scripts/persist/rebuild_offline.py --from-dir D --toolchain <toolchain目录> --out D/out

  产物（D/out/ 下）：
    bt-absvol-persist-magisk-v{ver}.zip    Magisk 模块（可直接 magisk --install-module 刷入）
    bt-absvol-hook-v{xver}.apk             LSPosed 模块（可直接 adb install -r 安装）

  重建脚本的自动校验：包校验和 -> 原厂库 sha256 -> 补丁后库 sha256 -> Magisk zip sha256
    （Magisk zip 完全可复现，哈希应与 BACKUP_INFO 记录一致；APK 因打包时间戳每次哈希不同，
      属正常现象，只要用的是包内同一把签名密钥即可覆盖安装）

五、重建后装回手机（需要 adb + root）
  1) 把 D/out 下的 zip 与 apk 复制到仓库 build/
  2) 把 backup/persist/libbluetooth_qti.stock.so 放回仓库 backup/persist/（若不在原位）
  3) 手机连电脑并授权 adb，在仓库根目录执行：
       python scripts/persist/persist_ctl.py install --reboot
  4) 只读体检：
       python scripts/persist/persist_ctl.py status

六、随时还原（不依赖本备份）
  python scripts/persist/persist_ctl.py uninstall --reboot
  原厂系统库从未被真正改写（Magisk 只做挂载覆盖），删模块即还原；
  LSPosed 配置库只删除本模块的 3 行记录，不整体回滚，避免误伤其它模块。

七、保密提示
  包内含 LSPosed 配置库快照（其它模块包名）与 APK 签名密钥（口令见 BACKUP_INFO.json），
  请仅保存在自己的离线介质上，不要公开分享或提交到公开仓库。
"""


def build_bundle(out_dir: Path, info_extra: dict, with_lsposed: bool, with_source: bool,
                 with_signing: bool) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    xver = read_xposed_version()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"bt-absvol-persist-backup-v{version}-{stamp}"
    zip_path = out_dir / f"{name}.zip"

    entries: list[tuple[str, bytes, int]] = []

    # 1) 原厂库与快照
    stock = pc.BACKUP_DIR / "libbluetooth_qti.stock.so"
    entries.append(("backup/persist/libbluetooth_qti.stock.so", stock.read_bytes(), 0o100644))
    entries.append(("backup/persist/libbluetooth_qti.stock.so.sha256",
                    f"{pc.STOCK_SHA256}  libbluetooth_qti.stock.so\n".encode(), 0o100644))
    man = pc.BACKUP_DIR / "manifest.json"
    if man.exists():
        entries.append(("backup/persist/manifest.json", man.read_bytes(), 0o100644))

    # 2) LSPosed 配置库快照（可选）
    lsp_included = False
    if with_lsposed:
        db = pc.LSP_BACKUP_DIR / "modules_config.db"
        if db.exists():
            entries.append(("backup/persist/lsposed_db/modules_config.db", db.read_bytes(), 0o100644))
            rows = pc.read_lsposed_rows(pc.LSP_BACKUP_DIR)
            entries.append(("backup/persist/lsposed_db/rows.json",
                            (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), 0o100644))
            lsp_included = True
        else:
            print("[warn] 没有 LSPosed 配置库快照，跳过（可先用 persist_ctl.py backup 刷新）", file=sys.stderr)

    # 3) 签名密钥（可选）
    ks = ROOT / "signing" / "btabsvol.p12"
    signing_included = False
    if with_signing and ks.is_file():
        entries.append(("signing/btabsvol.p12", ks.read_bytes(), 0o100600))
        signing_included = True

    # 4) 源码快照（可选）
    if with_source:
        entries.extend(collect_source_entries())

    files_meta = {arc: {"sha256": sha256_bytes(data), "size": len(data)} for arc, data, _ in entries}

    # 5) 构建产物记录（若 build/ 里已有，用于离线重建后比对）
    magisk_zip = sorted(pc.BUILD_DIR.glob(f"bt-absvol-persist-magisk-v{version}.zip"))
    apk = sorted(pc.BUILD_DIR.glob(f"bt-absvol-hook-v{xver}.apk"))
    products = {
        "magisk_zip": magisk_zip[-1].name if magisk_zip else None,
        "magisk_zip_sha256": sha256_file(magisk_zip[-1]) if magisk_zip else None,
        "apk": apk[-1].name if apk else None,
        "apk_sha256": sha256_file(apk[-1]) if apk else None,
        "apk_note": "APK 打包含时间戳，重建后哈希会变；仅用于记录当时产物",
    }

    info = {
        "schema": BUNDLE_SCHEMA,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tool_version": version,
        "git": git_info(),
        "target": {
            "magisk_module_id": pc.MAGISK_ID,
            "xposed_pkg": pc.PKG,
            "xposed_version": xver,
            "target_pkg": pc.TARGET_PKG,
            "lib_path": pc.DEV_LIB,
            "stock_sha256": pc.STOCK_SHA256,
            "stock_size": stock.stat().st_size,
            "patched_sha256": pc.PATCHED_SHA256,
            "patch": {"offset": "0xfc1dc", "from": "0x54000341", "to": "0xd503201f", "mask": "0x201"},
            "magisk_zip_sha256": products["magisk_zip_sha256"],
        },
        "includes": {
            "lsposed_snapshot": lsp_included,
            "signing_key": signing_included,
            "source_snapshot": bool(with_source),
        },
        "signing": {"keystore": "signing/btabsvol.p12", "alias": "btabsvol", "ks_pass": "android"},
        "products": products,
        "files": files_meta,
    }
    info.update(info_extra)

    # 6) README / BACKUP_INFO / SHA256SUMS
    info_bytes = (json.dumps(info, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    readme_bytes = make_readme(info).encode("utf-8")
    entries.append(("BACKUP_INFO.json", info_bytes, 0o100644))
    entries.append(("README.txt", readme_bytes, 0o100644))
    sums_lines = [f"{sha256_bytes(data)}  {arc}" for arc, data, _ in sorted(entries, key=lambda e: e[0])]
    sums_bytes = ("\n".join(sums_lines) + "\n").encode("utf-8")
    entries.append(("SHA256SUMS", sums_bytes, 0o100644))

    # 7) 写 zip（固定时间戳、Unix 属主位，跨平台一致）
    mtime = time.localtime()[:6]
    entry_date = (mtime[0], mtime[1], mtime[2], mtime[3], mtime[4], mtime[5])
    with zipfile.ZipFile(zip_path, "w") as zf:
        for arc, data, mode in entries:
            zi = zipfile.ZipInfo(arc, date_time=entry_date)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (mode & 0xFFFF) << 16
            zi.create_system = 3
            zf.writestr(zi, data)

    digest = sha256_file(zip_path)
    (out_dir / f"{zip_path.name}.sha256").write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")

    # 8) 回读自检（包内 SHA256SUMS + 整包 sidecar）
    verify_bundle(zip_path)
    sidecar = Path(str(zip_path) + ".sha256")
    if sidecar.read_text(encoding="utf-8").split()[0].lower() != digest:
        die("整包 sidecar 校验失败")
    return zip_path


def verify_bundle(zip_path: Path) -> int:
    """回读 zip：逐条核对包内 SHA256SUMS，返回校验的文件数。"""
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        if "SHA256SUMS" not in names:
            die("备份包缺少 SHA256SUMS")
        sums = zf.read("SHA256SUMS").decode("utf-8")
        n = 0
        for line in sums.splitlines():
            if not line.strip():
                continue
            h, rel = line.split(None, 1)
            rel = rel.strip()
            if rel not in names:
                die(f"备份包缺少文件: {rel}")
            got = sha256_bytes(zf.read(rel))
            if got != h:
                die(f"备份包内文件校验失败: {rel} ({got} != {h})")
            n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description="打一个可带走的离线备份包（含原厂库 + 重建源码 + 校验清单）")
    ap.add_argument("--serial", help="adb 序列号（默认取唯一在线设备）")
    ap.add_argument("--from-local", action="store_true", help="不连设备，只用 backup/persist/ 现有快照打包")
    ap.add_argument("--no-lsposed", action="store_true", help="不打包 LSPosed 配置库快照")
    ap.add_argument("--no-source", action="store_true", help="不打包重建源码快照")
    ap.add_argument("--no-signing-key", action="store_true", help="不打包 APK 签名密钥")
    ap.add_argument("--out", default=str(ROOT / "backup"), help="备份包输出目录（默认 backup/）")
    a = ap.parse_args()

    with_lsposed = not a.no_lsposed
    with_source = not a.no_source
    with_signing = not a.no_signing_key

    if not with_source and not with_lsposed and not with_signing:
        print("[提示] 未包含源码/配置库/密钥，仅原厂库与清单", flush=True)

    if a.from_local:
        print("[backup] 本地快照模式（不访问设备）", flush=True)
        use_local_snapshot()
        extra = {"source_mode": "local-snapshot"}
    else:
        adb = pc.Adb(a.serial)
        print(f"[backup] 设备 {adb.serial} 在线，刷新快照 ...", flush=True)
        refresh_snapshot(adb)
        man = json.loads((pc.BACKUP_DIR / "manifest.json").read_text(encoding="utf-8"))
        extra = {"source_mode": "device", "device": man.get("device", {})}

    zip_path = build_bundle(Path(a.out), extra, with_lsposed, with_source, with_signing)
    sidecar = Path(str(zip_path) + ".sha256")
    digest = sha256_file(zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        n = len(zf.namelist())
    print(f"[backup] 备份包 = {zip_path}  ({zip_path.stat().st_size} bytes, {n} 个文件)")
    print(f"[backup] sha256 = {digest}")
    print(f"[backup] 整包校验文件 = {sidecar}")
    print("[backup] 离线重建: python scripts/persist/rebuild_offline.py <备份包.zip> --toolchain <工具链目录> --out out")
    print("[backup] 完成自检：包内 SHA256SUMS 全部通过")


if __name__ == "__main__":
    main()
