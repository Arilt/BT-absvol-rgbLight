#!/usr/bin/env python3
"""持久化方案的备份 / 安装 / 卸载 / 状态检查（Magisk 模块 + LSPosed 模块）。

两个产物：
  build/bt-absvol-persist-magisk-v<版本>.zip  Magisk 模块：覆盖 libbluetooth_qti.so（b.ne→NOP）
  build/bt-absvol-hook-v<模块版本>.apk        LSPosed 模块：Java 侧强开绝对音量 + 通知 AudioService

用法（在仓库根目录执行，Windows / Git Bash 均可，Python 3.9+）：
    python scripts/persist/persist_ctl.py backup           # 安装前快照（原厂库 + LSPosed 配置库 + 模块清单）
    python scripts/persist/persist_ctl.py install --reboot # 安装两个模块并把本模块写入 LSPosed 配置，重启
    python scripts/persist/persist_ctl.py status           # 只读检查：挂载哈希 / 配置行 / 日志 / AudioService 状态
    python scripts/persist/persist_ctl.py uninstall --reboot  # 摘除两个模块并清理 LSPosed 配置行，重启还原

说明：
  · 写入 LSPosed 配置库前会先停掉 lspd（避免并发写坏 SQLite），改完写回后立刻重启，由 lspd 启动时重新加载。
  · 备份文件放在 backup/persist/（已被 .gitignore 忽略，仅保留本地）。
  · 卸载不依赖备份：原厂库根本没有被改动（Magisk 只做挂载覆盖），删模块即还原；
    LSPosed 配置库只删除本模块的 3 行记录，不整体回滚（避免覆盖你后来装的其他模块）。
  · 需要"单文件可带走的离线备份包"及离线重建，用同目录的 backup_bundle.py / rebuild_offline.py。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD_DIR = ROOT / "build"
BACKUP_DIR = ROOT / "backup" / "persist"
LSP_BACKUP_DIR = BACKUP_DIR / "lsposed_db"

PKG = "io.github.arlilt.btabsvol"
TARGET_PKG = "com.android.bluetooth"
MAGISK_ID = "bt_absvol_persist"
DEV_LIB = "/system/lib64/libbluetooth_qti.so"
LSP_DB_DIR = "/data/adb/lspd/config"

STOCK_SHA256 = "a45482b7996b34691475dbdd3944746f5766067a47166f55784c174026fb07cb"
PATCHED_SHA256 = "54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16"

ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}


def log(msg: str) -> None:
    print(msg, flush=True)


def die(msg: str) -> None:
    print("错误: " + msg, file=sys.stderr, flush=True)
    raise SystemExit(1)


class Adb:
    def __init__(self, serial: str | None):
        self.serial = serial or os.environ.get("ANDROID_SERIAL") or self._auto_serial()

    @staticmethod
    def _auto_serial() -> str:
        r = subprocess.run(["adb", "devices"], capture_output=True, text=True, env=ENV)
        devs = [ln.split("\t")[0] for ln in r.stdout.splitlines()[1:] if ln.endswith("\tdevice")]
        if not devs:
            die("没有已授权的 adb 设备")
        return devs[0]

    def raw(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run(["adb", "-s", self.serial, *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=ENV)
        if check and r.returncode != 0:
            die(f"adb {' '.join(args)} 失败:\n{r.stdout}\n{r.stderr}")
        return r

    def shell(self, cmd: str, check: bool = True) -> str:
        return self.raw("shell", cmd, check=check).stdout.replace("\r\n", "\n").strip()

    def su(self, cmd: str, check: bool = True) -> str:
        # 用单引号包住整条命令交给 su -c；命令里的单引号写作 '\''
        return self.shell("su -c '" + cmd.replace("'", "'\\''") + "'", check=check)

    def pull(self, remote: str, local: Path, check: bool = True) -> bool:
        local.parent.mkdir(parents=True, exist_ok=True)
        r = self.raw("pull", remote, str(local), check=False)
        if r.returncode != 0:
            if check:
                die(f"adb pull {remote} 失败: {r.stderr or r.stdout}")
            return False
        return True

    def push(self, local: Path, remote: str) -> None:
        self.raw("push", str(local), remote)

    def wait_boot(self, timeout: int = 180) -> None:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.shell("getprop sys.boot_completed", check=False) == "1":
                return
            time.sleep(2)
        die("等待开机超时")

    def reboot(self) -> None:
        self.raw("reboot", check=False)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def find_artifact(pattern: str) -> Path:
    hits = sorted(BUILD_DIR.glob(pattern))
    if not hits:
        die(f"找不到产物 build/{pattern}，请先运行 build 子命令")
    return hits[-1]


# ----------------------------------------------------------------------------- LSPosed 配置库
def pull_lsposed_db(adb: Adb, local_dir: Path) -> None:
    """把设备上的 modules_config.db(+wal/shm) 拷到本地目录（只读快照，覆盖旧文件）。"""
    local_dir.mkdir(parents=True, exist_ok=True)
    tmp = "/data/local/tmp/lspdb_snap"
    adb.su(f"rm -rf {tmp} && mkdir -p {tmp} && cp {LSP_DB_DIR}/modules_config.db* {tmp}/ 2>/dev/null; chmod 666 {tmp}/*")
    for name in ("modules_config.db", "modules_config.db-wal", "modules_config.db-shm"):
        ok = adb.pull(f"{tmp}/{name}", local_dir / name, check=False)
        if not ok:
            # 设备上没有该文件时清空本地旧副本，避免旧 WAL 混进新库
            p = local_dir / name
            if p.exists():
                os.truncate(p, 0)


def read_lsposed_rows(local_dir: Path) -> dict:
    db = local_dir / "modules_config.db"
    con = sqlite3.connect(str(db))
    try:
        cur = con.cursor()
        rows = {}
        for t in ("modules", "modules_state", "scope"):
            cur.execute(f"select * from {t}")
            rows[t] = [list(r) for r in cur.fetchall()]
        return rows
    finally:
        con.close()


def edit_lsposed_db(local_dir: Path, enable: bool, apk_path: str) -> None:
    """在本地副本上增/删本模块的配置行，并清掉 WAL（写回时只推主库文件）。"""
    db = local_dir / "modules_config.db"
    con = sqlite3.connect(str(db))
    try:
        cur = con.cursor()
        if enable:
            cur.execute("insert or ignore into modules(module_pkg_name, apk_path) values(?,?)", (PKG, apk_path))
            cur.execute("update modules set apk_path=? where module_pkg_name=?", (apk_path, PKG))
            cur.execute("insert or ignore into modules_state(module_pkg_name,user_id,enabled,scope_request_blocked) values(?,?,1,0)", (PKG, 0))
            cur.execute("update modules_state set enabled=1, scope_request_blocked=0 where module_pkg_name=? and user_id=0", (PKG,))
            cur.execute("insert or ignore into scope(module_pkg_name,app_pkg_name,user_id) values(?,?,?)", (PKG, TARGET_PKG, 0))
        else:
            for t in ("scope", "modules_state", "module_configs"):
                cur.execute(f"delete from {t} where module_pkg_name=?", (PKG,))
            cur.execute("delete from modules where module_pkg_name=?", (PKG,))
        con.commit()
        cur.execute("pragma wal_checkpoint(truncate)")
        con.commit()
    finally:
        con.close()
    # 只需推主库：checkpoint 后数据已全部合并进 .db；本地残留的 -wal/-shm 归零即可
    for suf in ("-wal", "-shm"):
        p = Path(str(db) + suf)
        if p.exists():
            os.truncate(p, 0)


def push_lsposed_db(adb: Adb, local_dir: Path) -> None:
    """把改好的主库写回设备（删除旧 -wal/-shm，由 lspd 重新生成）。"""
    new = "/data/local/tmp/lspdb_new/modules_config.db"
    adb.su("rm -rf /data/local/tmp/lspdb_new && mkdir -p /data/local/tmp/lspdb_new && chmod 777 /data/local/tmp/lspdb_new")
    adb.push(local_dir / "modules_config.db", new)
    adb.su(
        f"rm -f {LSP_DB_DIR}/modules_config.db-wal {LSP_DB_DIR}/modules_config.db-shm && "
        f"cp {new} {LSP_DB_DIR}/modules_config.db && "
        f"chown root:root {LSP_DB_DIR}/modules_config.db && chmod 600 {LSP_DB_DIR}/modules_config.db && "
        f"chcon u:object_r:system_file:s0 {LSP_DB_DIR}/modules_config.db 2>/dev/null; "
        f"ls -laZ {LSP_DB_DIR}/modules_config.db"
    )


def stop_lspd(adb: Adb) -> None:
    adb.su("killall lspd 2>/dev/null; sleep 1; true")


# ----------------------------------------------------------------------------- 子命令
def cmd_backup(adb: Adb, _a) -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    # 1) 原厂库（若设备当前已被覆盖，则保留已有备份、不覆盖）
    dst = BACKUP_DIR / "libbluetooth_qti.stock.so"
    dev_sha = adb.su(f"sha256sum {DEV_LIB}").split()[0]
    if dst.exists() and sha256_file(dst) == STOCK_SHA256:
        log(f"[backup] 原厂库备份已存在且校验通过: {dst}")
    elif dev_sha == STOCK_SHA256:
        adb.pull(DEV_LIB, dst)
        log(f"[backup] 已备份原厂库: {dst}  sha256={dev_sha}")
    else:
        die(f"设备上的库既非原厂也无数码备份（设备 sha256={dev_sha}），请先恢复到未打补丁状态再备份")
    (BACKUP_DIR / "libbluetooth_qti.stock.so.sha256").write_text(f"{STOCK_SHA256}  libbluetooth_qti.stock.so\n", encoding="utf-8")

    # 2) LSPosed 配置库快照 + 可读导出
    pull_lsposed_db(adb, LSP_BACKUP_DIR)
    rows = read_lsposed_rows(LSP_BACKUP_DIR)
    (LSP_BACKUP_DIR / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"[backup] LSPosed 配置库快照: {LSP_BACKUP_DIR}  (modules={len(rows['modules'])} scope={len(rows['scope'])})")

    # 3) 设备现状清单
    manifest = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "device_serial": adb.serial,
        "lib_sha256_on_device": dev_sha,
        "lib_stat": adb.su(f"ls -laZ {DEV_LIB}"),
        "magisk_modules": adb.su("ls /data/adb/modules").splitlines(),
        "magisk_version": adb.su("magisk -V; magisk -v"),
        "android": {
            "model": adb.shell("getprop ro.product.model"),
            "release": adb.shell("getprop ro.build.version.release"),
            "sdk": adb.shell("getprop ro.build.version.sdk"),
        },
    }
    (BACKUP_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"[backup] 清单已写入: {BACKUP_DIR / 'manifest.json'}")


def _install_apk(adb: Adb, apk: Path) -> str:
    r = adb.raw("install", "-r", str(apk), check=False)
    out = (r.stdout + r.stderr).strip()
    if "Success" not in out:
        die(f"APK 安装失败: {out}")
    return adb.shell(f"pm path {PKG}").strip()


def cmd_install(adb: Adb, a) -> None:
    magisk_zip = find_artifact("bt-absvol-persist-magisk-*.zip")
    apk = find_artifact("bt-absvol-hook-*.apk")

    # 0) 没有备份就先备份（要求设备此刻还是原厂库）
    if not (LSP_BACKUP_DIR / "modules_config.db").exists():
        log("[install] 未发现备份，先执行 backup")
        cmd_backup(adb, a)

    # 1) 安装 APK
    path_line = _install_apk(adb, apk)
    apk_path = path_line.split(":", 1)[1] if path_line.startswith("package:") else path_line
    log(f"[install] APK 已安装: {path_line}")

    # 2) 安装 Magisk 模块（magisk --install-module 会解压到 /data/adb/modules_update/<id>，重启后生效）
    remote_zip = f"/data/local/tmp/{magisk_zip.name}"
    adb.push(magisk_zip, remote_zip)
    out = adb.su(f"magisk --install-module {remote_zip}")
    log(out)
    if not (adb.su(f"ls -d /data/adb/modules_update/{MAGISK_ID} 2>/dev/null || ls -d /data/adb/modules/{MAGISK_ID} 2>/dev/null", check=False)):
        die("Magisk 模块安装后未找到模块目录")
    staged = adb.su(f"ls -la /data/adb/modules_update/{MAGISK_ID}/system/lib64/ /data/adb/modules/{MAGISK_ID}/system/lib64/ 2>/dev/null", check=False)
    log("[install] 模块目录:\n" + staged)

    # 3) 写入 LSPosed 配置（先停 lspd，改完的主库写回，清掉 wal/shm）
    log("[install] 停止 lspd 并写入 LSPosed 配置库 ...")
    stop_lspd(adb)
    work = BUILD_DIR / "lsposed_work"
    pull_lsposed_db(adb, work)
    before = read_lsposed_rows(work)
    edit_lsposed_db(work, True, apk_path)
    after = read_lsposed_rows(work)
    push_lsposed_db(adb, work)
    log(f"[install] LSPosed 配置: modules {len(before['modules'])}->{len(after['modules'])}, "
        f"state {len(before['modules_state'])}->{len(after['modules_state'])}, "
        f"scope {len(before['scope'])}->{len(after['scope'])}")
    log("[install] 本模块配置行: " + json.dumps({
        "modules": [r for r in after["modules"] if r[0] == PKG],
        "modules_state": [r for r in after["modules_state"] if r[0] == PKG],
        "scope": [r for r in after["scope"] if r[0] == PKG],
    }, ensure_ascii=False))

    if a.reboot:
        log("[install] 重启设备 ...")
        adb.reboot()
        time.sleep(8)
        adb.wait_boot()
        log("[install] 开机完成，运行 status 验证")
        cmd_status(adb, a)
    else:
        log("[install] 未指定 --reboot：Magisk 模块与 LSPosed 配置都需要重启后生效")


def cmd_uninstall(adb: Adb, a) -> None:
    # 1) 停用 / 删除 Magisk 模块
    adb.su(f"rm -rf /data/adb/modules/{MAGISK_ID} /data/adb/modules_update/{MAGISK_ID}")
    log("[uninstall] 已删除 Magisk 模块目录")

    # 2) 卸载 APK
    r = adb.raw("uninstall", PKG, check=False)
    log("[uninstall] adb uninstall: " + (r.stdout + r.stderr).strip())

    # 3) 清理 LSPosed 配置行
    stop_lspd(adb)
    work = BUILD_DIR / "lsposed_work"
    pull_lsposed_db(adb, work)
    before = read_lsposed_rows(work)
    edit_lsposed_db(work, False, "")
    after = read_lsposed_rows(work)
    push_lsposed_db(adb, work)
    log(f"[uninstall] LSPosed 配置: modules {len(before['modules'])}->{len(after['modules'])}, "
        f"state {len(before['modules_state'])}->{len(after['modules_state'])}, "
        f"scope {len(before['scope'])}->{len(after['scope'])}")

    if a.reboot:
        log("[uninstall] 重启设备 ...")
        adb.reboot()
        time.sleep(8)
        adb.wait_boot()
        cmd_status(adb, a)
    else:
        log("[uninstall] 未指定 --reboot：需重启后还原生效")


def cmd_status(adb: Adb, _a) -> None:
    ok = True

    def mark(cond: bool, text: str) -> None:
        nonlocal ok
        if not cond:
            ok = False
        log(("  [OK]   " if cond else "  [FAIL] ") + text)

    log("== 设备 ==")
    log("  " + adb.shell("getprop ro.product.model") + " / Android " + adb.shell("getprop ro.build.version.release"))

    log("== Magisk 模块 ==")
    mods = adb.su("ls /data/adb/modules").splitlines()
    mark(MAGISK_ID in mods, f"/data/adb/modules 含 {MAGISK_ID}（现有: {', '.join(mods)}）")
    lib_sha = adb.su(f"sha256sum {DEV_LIB}").split()[0]
    mark(lib_sha == PATCHED_SHA256, f"挂载后的 {DEV_LIB} sha256={lib_sha}（期望 patched={PATCHED_SHA256}）")
    log("  " + adb.su(f"ls -laZ {DEV_LIB}"))
    log("  " + adb.su(f"wc -c < {DEV_LIB}").replace("\n", " ") + " bytes (原厂 3827296)")

    log("== LSPosed 模块 ==")
    p = adb.shell(f"pm path {PKG}", check=False)
    mark(p.startswith("package:"), f"APK 已安装: {p or '未安装'}")
    if p.startswith("package:"):
        log("  " + adb.shell(f"dumpsys package {PKG} | grep -E 'versionName|versionCode' | head -2").replace("\n", " | "))
    snap = BUILD_DIR / "lsposed_status"
    pull_lsposed_db(adb, snap)
    try:
        rows = read_lsposed_rows(snap)
        mine_m = [r for r in rows["modules"] if r[0] == PKG]
        mine_s = [r for r in rows["modules_state"] if r[0] == PKG]
        mine_sc = [r for r in rows["scope"] if r[0] == PKG]
        mark(bool(mine_m), f"modules 行: {mine_m}")
        mark(bool(mine_s) and mine_s[0][2] == 1, f"modules_state 行(启用): {mine_s}")
        mark(any(r[1] == TARGET_PKG and r[2] == 0 for r in mine_sc), f"scope 行: {mine_sc}")
    except Exception as e:  # noqa: BLE001
        mark(False, f"读取 LSPosed 配置库失败: {e}")

    log("== 运行态（重启后需连上音箱、播放一下才有意义）==")
    lspd = adb.su("ps -A | grep -c '[l]spd'", check=False)
    mark(lspd.strip() not in ("", "0"), f"lspd 进程数={lspd.strip()}")
    log("  LSPosed 模块日志: " + (adb.su("cat /data/adb/lspd/log/modules_*.log 2>/dev/null | tail -5", check=False) or "(空)"))
    hook_log = adb.su("logcat -d -s BTAbsVolPersist:I | tail -15", check=False)
    mark(bool(hook_log.strip()), "logcat 中有 BTAbsVolPersist 日志:")
    if hook_log.strip():
        log("\n".join("    " + ln for ln in hook_log.splitlines()[-15:]))
    elif True:
        log("    (无；蓝牙进程可能未重启或模块未注入，可执行: su -c 'killall com.android.bluetooth' 后重连音箱)")
    absvol = adb.shell("dumpsys audio | grep -i mAvrcpAbsVolSupported | head -3", check=False)
    log("  AudioService: " + (absvol or "(未取到)"))
    a2dp = adb.shell("dumpsys bluetooth_manager | grep -E 'StateMachine: name=A2dpStateMachine' | head -2", check=False)
    log("  A2DP: " + (a2dp or "(未取到)"))
    log("== 结论: " + ("全部通过" if ok else "存在未通过项") + " ==")
    if not ok:
        raise SystemExit(2)


def cmd_build(_adb, a) -> None:
    py = sys.executable
    subprocess.run([py, str(ROOT / "scripts" / "persist" / "build_magisk_module.py"),
                    "--stock", str(BACKUP_DIR / "libbluetooth_qti.stock.so"), "--out", str(BUILD_DIR)], check=True)
    cmd = [py, str(ROOT / "scripts" / "persist" / "build_xposed_module.py"), "--out", str(BUILD_DIR)]
    if a.toolchain:
        cmd += ["--toolchain", a.toolchain]
    subprocess.run(cmd, check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="蓝牙绝对音量持久化：备份/构建/安装/卸载/状态")
    ap.add_argument("--serial", help="adb 序列号（默认取唯一在线设备）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup", help="安装前快照")
    b = sub.add_parser("build", help="重新构建 Magisk zip 与 LSPosed APK")
    b.add_argument("--toolchain", help="工具链根目录（传给 build_xposed_module.py）")
    i = sub.add_parser("install", help="安装两个模块并写入 LSPosed 配置")
    i.add_argument("--reboot", action="store_true", help="完成后重启并自动 status")
    u = sub.add_parser("uninstall", help="摘除两个模块并清理 LSPosed 配置")
    u.add_argument("--reboot", action="store_true", help="完成后重启并自动 status")
    sub.add_parser("status", help="只读检查当前持久化状态")
    a = ap.parse_args()

    if a.cmd == "build":
        cmd_build(None, a)
        return
    adb = Adb(a.serial)
    {"backup": cmd_backup, "install": cmd_install, "uninstall": cmd_uninstall, "status": cmd_status}[a.cmd](adb, a)


if __name__ == "__main__":
    main()
