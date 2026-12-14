#!/usr/bin/env python3
"""构建 Magisk 模块 bt_absvol_persist（打补丁的 libbluetooth_qti.so 覆盖）。

背景（详见 docs/ABS_VOLUME_SOLUTION.md）：
  libbluetooth_qti.so 的 set_volume() 在文件偏移 0xFC1DC 处有一条条件分支：

      0xFC1C4  ldrh  w9, [x8, #4]     ; w9 = rcb[i].peer_features
      0xFC1D0  mov   w10, #0x201      ; 掩码 bit0 | bit9
      0xFC1D4  bics  wzr, w10, w9     ; (0x201 & ~features) != 0 ?
      0xFC1DC  b.ne  失败分支          ; 是 → 打印 "Abs Vol not supported"

  音箱上报的 peer_features = 0x4B（缺 bit9），于是永远走失败分支。
  Frida 版在 0xFC1C4 处把 [x8+4] 或上 0x201；这里做等价的事——
  把 0xFC1DC 的 b.ne（0x54000341）直接换成 NOP（0xD503201F），永远按“支持”走。

注意：该库被 strip，以上“偏移”是**文件偏移**（Frida 的 module.base + 偏移同值，
已用原厂库字节核对过指令编码）。本脚本只改 4 个字节，并做三重校验：
  1) 输入必须是已知原厂 sha256；
  2) 补丁点前后指令编码必须与预期一致；
  3) 输出必须与预计算的 patched sha256 一致（保证可复现）。

用法：
    python scripts/persist/build_magisk_module.py \
        --stock backup/persist/libbluetooth_qti.stock.so \
        --out build
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = ROOT / "magisk" / "bt-absvol-persist"

# 本机（小米 Note 3 / jason / Android 9）原厂 /system/lib64/libbluetooth_qti.so
STOCK_SHA256 = "a45482b7996b34691475dbdd3944746f5766067a47166f55784c174026fb07cb"
STOCK_SIZE = 3827296

# 关键指令（小端 u32），用于确认偏移没搞错 / 库版本没变
EXPECTED_WORDS = {
    0xFC1C0: 0x9B0922C8,  # madd  x8, x22, x9, x8      ; x8 = &rcb[i]
    0xFC1C4: 0x79400909,  # ldrh  w9, [x8, #4]         ; peer_features
    0xFC1D0: 0x5280402A,  # mov   w10, #0x201
    0xFC1D4: 0x6A29015F,  # bics  wzr, w10, w9
    0xFC1DC: 0x54000341,  # b.ne  +0x68 (失败分支)     ← 唯一被打平的指令
}
PATCH_OFFSET = 0xFC1DC
NOP = 0xD503201F
# 打补丁后的预期哈希（只改上面 4 字节，结果唯一确定）
EXPECTED_PATCHED_SHA256 = "54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def patch_library(stock: bytes) -> bytes:
    if len(stock) != STOCK_SIZE:
        raise SystemExit(f"原厂库大小不符: {len(stock)} != {STOCK_SIZE}")
    digest = sha256_bytes(stock)
    if digest != STOCK_SHA256:
        raise SystemExit(f"原厂库 sha256 不符（系统库版本变了？拒绝打补丁）: {digest}")
    for off, want in EXPECTED_WORDS.items():
        got = struct.unpack_from("<I", stock, off)[0]
        if got != want:
            raise SystemExit(f"偏移 {off:#x} 指令不符: {got:#010x} != {want:#010x}")
    patched = stock[:PATCH_OFFSET] + struct.pack("<I", NOP) + stock[PATCH_OFFSET + 4:]
    got_sha = sha256_bytes(patched)
    if got_sha != EXPECTED_PATCHED_SHA256:
        raise SystemExit(f"补丁产物 sha256 与预期不符: {got_sha} != {EXPECTED_PATCHED_SHA256}")
    return patched


def sync_version(stage: Path, version: str) -> None:
    """把 VERSION 同步进 module.prop（version + versionCode）。"""
    parts = [int(x) for x in version.split(".")[:3]] + [0, 0, 0]
    code = parts[0] * 10000 + parts[1] * 100 + parts[2]
    prop = stage / "module.prop"
    lines = []
    for line in prop.read_text(encoding="utf-8").splitlines():
        if line.startswith("version="):
            line = f"version=v{version}"
        elif line.startswith("versionCode="):
            line = f"versionCode={code}"
        lines.append(line)
    prop.write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_file(zf: zipfile.ZipFile, arcname: str, data: bytes, mode: int, mtime=(2026, 1, 1, 0, 0, 0)) -> None:
    zi = zipfile.ZipInfo(arcname, date_time=mtime)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = (mode & 0xFFFF) << 16
    zi.create_system = 3  # Unix，保证 external_attr 被 Magisk 的 unzip 识别
    zf.writestr(zi, data)


def build_zip(stage: Path, out_zip: Path) -> None:
    """按 Magisk 模块 zip 结构打包（module.prop 在根目录，magisk --install-module 可直接刷入）。"""
    files = sorted(p for p in stage.rglob("*") if p.is_file())
    order = {"module.prop": 0, "customize.sh": 1, "post-fs-data.sh": 2}
    files.sort(key=lambda p: (order.get(p.relative_to(stage).as_posix(), 9), p.as_posix()))
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w") as zf:
        for p in files:
            rel = p.relative_to(stage).as_posix()
            data = p.read_bytes()
            if rel == "system/lib64/libbluetooth_qti.so":
                # 库已是压缩不友好的大文件，直接存储更快；压缩亦可。保持 DEFLATED 以缩小 zip。
                mode = 0o100644
            elif rel.endswith(".sh"):
                mode = 0o100755
            else:
                mode = 0o100644
            add_file(zf, rel, data, mode)


def main() -> None:
    ap = argparse.ArgumentParser(description="构建 bt_absvol_persist Magisk 模块")
    ap.add_argument("--stock", default=str(ROOT / "backup" / "persist" / "libbluetooth_qti.stock.so"),
                    help="原厂 libbluetooth_qti.so（默认取 backup/persist/，可先运行 persist_ctl.py backup）")
    ap.add_argument("--out", default=str(ROOT / "build"), help="输出目录")
    a = ap.parse_args()

    stock_path = Path(a.stock)
    if not stock_path.is_file():
        raise SystemExit(f"找不到原厂库: {stock_path}\n先运行: python scripts/persist/persist_ctl.py backup")
    out_dir = Path(a.out)
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

    stock = stock_path.read_bytes()
    patched = patch_library(stock)

    stage = out_dir / "magisk_stage"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(TEMPLATE_DIR, stage)
    lib_dir = stage / "system" / "lib64"
    lib_dir.mkdir(parents=True, exist_ok=True)
    (lib_dir / "libbluetooth_qti.so").write_bytes(patched)
    sync_version(stage, version)

    out_zip = out_dir / f"bt-absvol-persist-magisk-v{version}.zip"
    build_zip(stage, out_zip)

    (out_dir / "libbluetooth_qti.patched.so").write_bytes(patched)
    stock_sha = sha256_bytes(stock)
    patched_sha = sha256_bytes(patched)
    sums = (
        f"{stock_sha}  libbluetooth_qti.stock.so\n"
        f"{patched_sha}  libbluetooth_qti.patched.so\n"
        f"{sha256_file(out_zip)}  {out_zip.name}\n"
    )
    (out_dir / "MAGISK_SHA256SUMS").write_text(sums, encoding="utf-8")

    print(f"[magisk] stock   sha256 = {stock_sha}")
    print(f"[magisk] patched sha256 = {patched_sha}")
    print(f"[magisk] patch   offset = {PATCH_OFFSET:#x}: 0x{EXPECTED_WORDS[PATCH_OFFSET]:08X} (b.ne) -> 0x{NOP:08X} (nop)")
    print(f"[magisk] module  zip    = {out_zip}  ({out_zip.stat().st_size} bytes)")
    print(f"[magisk] zip     sha256 = {sha256_file(out_zip)}")


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)
