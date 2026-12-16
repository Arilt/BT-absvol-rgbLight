#!/usr/bin/env python3
"""构建 LSPosed 模块 bt-absvol-hook（旧版 Xposed API 82），不依赖 Gradle。

流程（全部用本地命令行工具，JDK 17 + Android build-tools 28 + platform android-9）：
    aapt2 compile/link → 生成 R.java 与资源 APK
    javac             → 编译 AbsVolHook.java（classpath: android.jar + api-82.jar）
    d8                → 转 classes.dex（min-api 28）
    zip + zipalign    → 合并进 APK 并 4 字节对齐
    apksigner         → 签名（首次自动生成自签名 keystore，之后复用同一把钥匙）

工具链目录布局（--toolchain 指向根目录即可自动识别）：
    <tc>/jdk/jdk-17.0.2/bin/javac.exe
    <tc>/bt/android-9/{aapt2.exe,zipalign.exe,lib/d8.jar,lib/apksigner.jar}
    <tc>/plat/android-9/android.jar
    <tc>/dl/api-82.jar

也可以分别用 --jdk / --build-tools / --platform / --xposed-api 指定。

用法：
    python scripts/persist/build_xposed_module.py --toolchain ../../toolchain --out build
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_DIR = ROOT / "xposed" / "bt-absvol-hook"
# 阿里云 Maven 镜像的 de.robv.android.xposed:api:82（编译期 API，不会打进 APK）
XP_API_SHA256 = "f48c635f1c7469fdec0e00ad2ea0b7a6b2f5b55065784a35b7ca3a84615e8e25"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, env=None, cwd=None, quiet=False):
    cmd = [str(c) for c in cmd]
    if not quiet:
        print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, env=env, cwd=str(cwd) if cwd else None, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    if r.returncode != 0:
        if out:
            print(out, file=sys.stderr)
        if err:
            print(err, file=sys.stderr)
        raise SystemExit(f"命令失败({r.returncode}): {cmd[0]}")
    if out and not quiet:
        print(out)
    if err and not quiet:
        print(err, file=sys.stderr)
    return r


def find_dir(parent: Path, marker: str) -> Path | None:
    if not parent.is_dir():
        return None
    for cand in [parent, *sorted(p for p in parent.iterdir() if p.is_dir())]:
        if (cand / marker).exists():
            return cand
    return None


def resolve_toolchain(a) -> dict:
    tc = Path(a.toolchain) if a.toolchain else None

    jdk = Path(a.jdk) if a.jdk else (find_dir(tc / "jdk", "bin/javac.exe") if tc else None)
    bt = Path(a.build_tools) if a.build_tools else (find_dir(tc / "bt", "aapt2.exe") if tc else None)
    plat = Path(a.platform) if a.platform else (find_dir(tc / "plat", "android.jar") if tc else None)
    api = Path(a.xposed_api) if a.xposed_api else (tc / "dl" / "api-82.jar" if tc else None)

    missing = [n for n, v in (("jdk", jdk), ("build-tools", bt), ("platform", plat), ("xposed-api", api))
               if not v or not Path(v).exists()]
    if missing:
        raise SystemExit("工具链缺失: " + ", ".join(missing) + "\n请用 --toolchain 或单独参数指定（见文件头说明）")

    # build-tools 的可执行文件可能在 bt 根目录，也可能在 bt/bin 子目录；
    # Windows 本地工具链带 .exe，Linux(CI) 不带后缀。两种布局都自动识别。
    def find_exe(base: Path, name: str) -> Path:
        for cand in (base / name, base / f"{name}.exe",
                     base / "bin" / name, base / "bin" / f"{name}.exe"):
            if cand.exists():
                return cand
        return base / (f"{name}.exe" if os.name == "nt" else name)

    exe_suffix = ".exe" if os.name == "nt" else ""
    lib_dir = bt / "lib" if (bt / "lib" / "d8.jar").exists() else bt / "bin" / "lib"
    res = {
        "java": jdk / "bin" / f"java{exe_suffix}",
        "javac": jdk / "bin" / f"javac{exe_suffix}",
        "keytool": jdk / "bin" / f"keytool{exe_suffix}",
        "aapt2": find_exe(bt, "aapt2"),
        "zipalign": find_exe(bt, "zipalign"),
        "d8_jar": lib_dir / "d8.jar",
        "apksigner_jar": lib_dir / "apksigner.jar",
        "android_jar": plat / "android.jar",
        "api_jar": api,
    }
    for k in ("java", "javac", "keytool", "aapt2", "zipalign", "d8_jar", "apksigner_jar"):
        if not Path(res[k]).exists():
            raise SystemExit(f"工具不存在: {k} = {res[k]}")
    return res


def manifest_version(manifest: Path) -> str:
    m = re.search(r'versionName\s*=\s*"([^"]+)"', manifest.read_text(encoding="utf-8"))
    return m.group(1) if m else "0.0.0"


def version_code(ver: str) -> int:
    """与 Magisk 模块 sync_version 一致：主版本*10000 + 次版本*100 + 修订号。"""
    parts = [int(x) for x in ver.split(".")[:3]] + [0, 0, 0]
    return parts[0] * 10000 + parts[1] * 100 + parts[2]


def stage_manifest(manifest: Path, work: Path, ver: str) -> Path:
    """把 VERSION 的版本号写进临时 manifest，保证 APK 版本与项目版本一致
    （Xposed 模块仓库 XMR 要求 Release tag = VersionCode-VersionName）。"""
    text = manifest.read_text(encoding="utf-8")
    code = version_code(ver)
    text, n1 = re.subn(r'(android:versionCode\s*=\s*)"[^"]*"', rf'\g<1>"{code}"', text)
    text, n2 = re.subn(r'(android:versionName\s*=\s*)"[^"]*"', rf'\g<1>"{ver}"', text)
    if n1 != 1 or n2 != 1:
        raise SystemExit(f"manifest 版本号字段数量异常: versionCode={n1}, versionName={n2}")
    staged = work / "AndroidManifest.xml"
    staged.write_text(text, encoding="utf-8")
    return staged


def ensure_keystore(tc: dict, ks: Path, alias: str, storepass: str) -> None:
    if ks.exists():
        return
    ks.parent.mkdir(parents=True, exist_ok=True)
    run([tc["keytool"], "-genkeypair", "-keystore", ks, "-storetype", "PKCS12", "-alias", alias,
         "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
         "-storepass", storepass, "-keypass", storepass,
         "-dname", "CN=BT AbsVol Hook, O=local, C=CN"])
    print(f"[xposed] 已生成签名密钥: {ks}（请妥善保存；换钥匙后需先卸载旧 APK 才能安装）")


def main() -> None:
    ap = argparse.ArgumentParser(description="构建 bt-absvol-hook LSPosed 模块 APK")
    ap.add_argument("--toolchain", help="工具链根目录（含 jdk/ bt/ plat/ dl/）")
    ap.add_argument("--jdk")
    ap.add_argument("--build-tools")
    ap.add_argument("--platform")
    ap.add_argument("--xposed-api")
    ap.add_argument("--out", default=str(ROOT / "build"))
    ap.add_argument("--keystore", default=str(ROOT / "signing" / "btabsvol.p12"))
    ap.add_argument("--ks-alias", default="btabsvol")
    ap.add_argument("--ks-pass", default="android")
    a = ap.parse_args()

    tc = resolve_toolchain(a)
    api_sha = sha256_file(Path(tc["api_jar"]))
    if api_sha != XP_API_SHA256:
        raise SystemExit(f"Xposed API jar sha256 不符: {api_sha} != {XP_API_SHA256}")
    out_dir = Path(a.out)
    work = out_dir / "xposed_build"
    if work.exists():
        shutil.rmtree(work)
    (work / "gen").mkdir(parents=True)
    (work / "classes").mkdir(parents=True)
    (work / "dex").mkdir(parents=True)

    manifest = MODULE_DIR / "AndroidManifest.xml"
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    staged_manifest = stage_manifest(manifest, work, version)

    # 暂存 assets：复制原目录并注入 module_version（更新检查器读它比较版本）
    staged_assets = work / "assets"
    if staged_assets.exists():
        shutil.rmtree(staged_assets)
    shutil.copytree(MODULE_DIR / "assets", staged_assets)
    (staged_assets / "module_version").write_text(str(version_code(version)) + "\n", encoding="utf-8")

    res_zip = work / "res.zip"
    base_apk = work / "base.apk"

    # 1) 资源编译 + 链接（同时生成 R.java）
    run([tc["aapt2"], "compile", "--dir", MODULE_DIR / "res", "-o", res_zip])
    run([tc["aapt2"], "link", "-o", base_apk, "-I", tc["android_jar"], "--manifest", staged_manifest,
         "--java", work / "gen", "-A", staged_assets, "--min-sdk-version", "28",
         "--target-sdk-version", "28", res_zip])

    # 2) javac
    sources = sorted(MODULE_DIR.rglob("*.java")) + sorted((work / "gen").rglob("*.java"))
    run([tc["javac"], "-encoding", "UTF-8", "-source", "8", "-target", "8", "-Xlint:-options",
         "-bootclasspath", tc["android_jar"], "-cp", tc["api_jar"], "-d", work / "classes", *sources])

    # 3) d8 → classes.dex
    classes = sorted(p for p in (work / "classes").rglob("*.class"))
    run([tc["java"], "-cp", tc["d8_jar"], "com.android.tools.r8.D8", "--min-api", "28",
         "--lib", tc["android_jar"], "--output", work / "dex", *classes])
    dex = work / "dex" / "classes.dex"
    if not dex.exists():
        raise SystemExit("d8 未产出 classes.dex")

    # 4) 把 classes.dex 并入资源 APK
    with_dex = work / "with_dex.apk"
    shutil.copyfile(base_apk, with_dex)
    with zipfile.ZipFile(with_dex, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(dex, "classes.dex")

    # 5) zipalign + 签名
    aligned = work / "aligned.apk"
    run([tc["zipalign"], "-f", "-p", "4", with_dex, aligned])
    ks = Path(a.keystore)
    ensure_keystore(tc, ks, a.ks_alias, a.ks_pass)
    signed = work / "signed.apk"
    run([tc["java"], "-jar", tc["apksigner_jar"], "sign", "--ks", ks, "--ks-key-alias", a.ks_alias,
         "--ks-pass", f"pass:{a.ks_pass}", "--key-pass", f"pass:{a.ks_pass}",
         "--v1-signing-enabled", "true", "--v2-signing-enabled", "true",
         "--out", signed, aligned])
    v = run([tc["java"], "-jar", tc["apksigner_jar"], "verify", "--verbose", "--print-certs", signed], quiet=True)
    print(v.stdout.rstrip())

    final = out_dir / f"bt-absvol-hook-v{version}.apk"
    shutil.copyfile(signed, final)

    # 自检：APK 内必须能看到 xposed_init 与 classes.dex
    with zipfile.ZipFile(final) as zf:
        names = set(zf.namelist())
        for need in ("AndroidManifest.xml", "classes.dex", "assets/xposed_init", "resources.arsc"):
            if need not in names:
                raise SystemExit(f"产物缺少 {need}")
        entry = zf.read("assets/xposed_init").decode("utf-8").strip()
    print(f"[xposed] entry  = {entry}")
    print(f"[xposed] apk    = {final}  ({final.stat().st_size} bytes)")
    print(f"[xposed] sha256 = {sha256_file(final)}")


if __name__ == "__main__":
    main()
