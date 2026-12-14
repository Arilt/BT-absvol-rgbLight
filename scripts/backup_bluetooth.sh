#!/usr/bin/env bash
# 一键备份安卓手机蓝牙系统文件、配对数据与诊断信息。
# 用法: bash scripts/backup_bluetooth.sh [serial] [output_root]
# 也可设置环境变量 ADB_SERIAL / BACKUP_ROOT。

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

SERIAL="${1:-${ADB_SERIAL:-}}"
OUT_ROOT="${2:-${BACKUP_ROOT:-$REPO_ROOT/backup}}"

if ! command -v adb >/dev/null 2>&1; then
    echo "[ERROR] 未找到 adb，请先安装 Android Platform Tools 并加入 PATH。" >&2
    exit 1
fi

# 未指定序列号时，只在唯一一台在线设备的情况下自动选择
if [ -z "$SERIAL" ]; then
    mapfile -t DEVICES < <(adb devices | tr -d '\r' | awk 'NR>1 && $2=="device" {print $1}')
    if [ "${#DEVICES[@]}" -eq 1 ]; then
        SERIAL="${DEVICES[0]}"
    elif [ "${#DEVICES[@]}" -eq 0 ]; then
        echo "[ERROR] 没有在线设备。请用 USB 连接手机并确认 adb devices 可见。" >&2
        exit 1
    else
        echo "[ERROR] 检测到多台设备，请指定序列号：" >&2
        printf '  %s\n' "${DEVICES[@]}" >&2
        echo "用法: bash $0 <serial> [output_root]" >&2
        exit 1
    fi
fi

if ! adb -s "$SERIAL" get-state >/dev/null 2>&1; then
    echo "[ERROR] 设备 $SERIAL 不在线或不可访问。" >&2
    exit 1
fi

# 确认手机 shell 已获得 root 权限
if ! adb -s "$SERIAL" shell 'su -c id' 2>/dev/null | tr -d '\r' | grep -q 'uid=0'; then
    echo "[ERROR] 设备 $SERIAL 的 shell 未获得 root 权限，请在手机上授权 su/Magisk 后重试。" >&2
    exit 1
fi

# Windows(Git Bash/MSYS) 下 adb 是原生 exe，需要传入 Windows 风格路径
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) IS_WIN=1 ;;
    *) IS_WIN=0 ;;
esac

TS="$(date +%Y%m%d-%H%M%S)"
OUT_DIR="$OUT_ROOT/$SERIAL/$TS"
mkdir -p "$OUT_DIR"

if [ "$IS_WIN" -eq 1 ]; then
    export MSYS_NO_PATHCONV=1
    ADB_OUT_DIR="$(cygpath -w "$OUT_DIR" 2>/dev/null || printf '%s' "$OUT_DIR")"
else
    ADB_OUT_DIR="$OUT_DIR"
fi

STAGE="/data/local/tmp/bt_backup_$TS"
DEV_SCRIPT="/data/local/tmp/bt_backup_script_$TS.sh"

LOCAL_SCRIPT="$(mktemp)"
trap 'rm -f "$LOCAL_SCRIPT"; adb -s "$SERIAL" shell "su -c \"rm -rf $STAGE $DEV_SCRIPT\"" >/dev/null 2>&1 || true' EXIT

cat > "$LOCAL_SCRIPT" <<'DEVICE_SCRIPT'
#!/system/bin/sh
set -e
B="$1"
rm -rf "$B"
mkdir -p "$B"

SYS_PATHS=""
for f in \
  system/app/Bluetooth \
  system/lib64/android.hardware.bluetooth@1.0.so \
  system/lib64/android.hardware.bluetooth.a2dp@1.0.so \
  system/lib64/com.qualcomm.qti.bluetooth_audio@1.0.so \
  system/lib64/libMiuiBluetooth.so \
  system/lib64/libbluetooth-binder.so \
  system/lib64/libbluetooth.so \
  system/lib64/libbluetooth_jni.so \
  system/lib64/libbluetooth_qti.so \
  system/lib/android.hardware.bluetooth@1.0.so \
  system/lib/android.hardware.bluetooth.a2dp@1.0.so \
  system/lib/libbluetooth.so \
  system/lib/libbluetooth_jni.so \
  system/lib/libbluetooth_qti.so \
  system/etc/bluetooth; do
  [ -e "/$f" ] && SYS_PATHS="$SYS_PATHS $f"
done
tar czf "$B/system_bluetooth.tar.gz" -C / $SYS_PATHS

VEN_PATHS=""
for f in \
  vendor/lib64/android.hardware.bluetooth@1.0.so \
  vendor/lib64/android.hardware.bluetooth.a2dp@1.0.so \
  vendor/lib64/com.qualcomm.qti.bluetooth_audio@1.0.so \
  vendor/lib64/libbt-hidlclient.so \
  vendor/lib64/libbt-vendor.so \
  vendor/lib64/libbthost_if.so \
  vendor/lib64/libbtnv.so \
  vendor/lib/libbluetooth.so \
  vendor/etc/bluetooth; do
  [ -e "/$f" ] && VEN_PATHS="$VEN_PATHS $f"
done
[ -n "$VEN_PATHS" ] && tar czf "$B/vendor_bluetooth.tar.gz" -C / $VEN_PATHS

DATA_PATHS=""
for f in data/misc/bluedroid data/misc/bluetooth data/data/com.android.bluetooth; do
  [ -e "/$f" ] && DATA_PATHS="$DATA_PATHS $f"
done
tar czf "$B/data_bluetooth.tar.gz" -C / $DATA_PATHS

{
  echo "model=$(getprop ro.product.model)"
  echo "device=$(getprop ro.product.device)"
  echo "build_id=$(getprop ro.build.display.id)"
  echo "android=$(getprop ro.build.version.release)"
  echo "bluetooth_version=$(dumpsys package com.android.bluetooth 2>/dev/null | grep -E 'versionName|versionCode' | head -2 | tr '\n' ' ')"
  echo "vdex_sha256=$(sha256sum /system/app/Bluetooth/oat/arm64/Bluetooth.vdex 2>/dev/null)"
} > "$B/device_info.txt"

settings list global > "$B/settings_global.txt" 2>/dev/null || true
settings list secure > "$B/settings_secure.txt" 2>/dev/null || true
settings list system > "$B/settings_system.txt" 2>/dev/null || true
getprop > "$B/getprop.txt" 2>/dev/null || true
dumpsys bluetooth_manager > "$B/dumpsys_bluetooth_manager.txt" 2>/dev/null || true
dumpsys audio > "$B/dumpsys_audio.txt" 2>/dev/null || true
dumpsys media_session > "$B/dumpsys_media_session.txt" 2>/dev/null || true
pm list packages -f > "$B/packages.txt" 2>/dev/null || true

ls -1 "$B"
DEVICE_SCRIPT

echo "[1/5] 推送备份脚本到设备 $SERIAL ..."
if [ "$IS_WIN" -eq 1 ]; then
    ADB_LOCAL_SCRIPT="$(cygpath -w "$LOCAL_SCRIPT" 2>/dev/null || printf '%s' "$LOCAL_SCRIPT")"
else
    ADB_LOCAL_SCRIPT="$LOCAL_SCRIPT"
fi
adb -s "$SERIAL" push "$ADB_LOCAL_SCRIPT" "$DEV_SCRIPT" >/dev/null

echo "[2/5] 在设备上采集蓝牙系统文件与数据（需要 root）..."
adb -s "$SERIAL" shell "su -c \"sh $DEV_SCRIPT $STAGE\"" | tr -d '\r'

echo "[3/5] 拉取备份到本地 $OUT_DIR ..."
adb -s "$SERIAL" shell "ls -1 $STAGE" | tr -d '\r' | while IFS= read -r f; do
    [ -n "$f" ] || continue
    adb -s "$SERIAL" pull "$STAGE/$f" "$ADB_OUT_DIR/$f" >/dev/null
done

echo "[4/5] 校验归档完整性并生成 SHA-256 清单..."
for f in "$OUT_DIR"/*.tar.gz; do
    [ -e "$f" ] || continue
    gzip -t "$f" || { echo "[ERROR] 归档损坏: $f" >&2; exit 1; }
done
(
    cd "$OUT_DIR"
    for f in *; do
        [ "$f" = "sha256sums.txt" ] && continue
        sha256sum "$f"
    done > sha256sums.txt
)

echo "[5/5] 生成 MANIFEST.md ..."
{
    echo "# 蓝牙备份清单"
    echo
    echo "- 设备序列号: \`$SERIAL\`"
    echo "- 备份时间: $(date '+%Y-%m-%d %H:%M:%S %z')"
    echo "- 备份目录: \`$OUT_DIR\`"
    echo "- 包含内容: Bluetooth APK/odex/vdex、system 与 vendor 蓝牙原生库、蓝牙配置、配对与运行时数据、系统设置与诊断 dumps"
    echo
    echo "> 注意：备份包含配对密钥、设备地址、MAC 与设置等敏感信息。该目录已被 \`.gitignore\` 忽略，请勿提交或上传。"
    echo
    echo "## 校验"
    echo
    echo '```bash'
    echo 'sha256sum -c sha256sums.txt'
    echo '```'
    echo
    echo "## 文件"
    echo
    echo "| 文件 | 字节数 | SHA-256 |"
    echo "| --- | ---: | --- |"
    for f in "$OUT_DIR"/*; do
        [ "$(basename "$f")" = "MANIFEST.md" ] && continue
        name="$(basename "$f")"
        size="$(wc -c < "$f" | tr -d ' ')"
        hash="$(sha256sum "$f" | cut -d' ' -f1)"
        echo "| \`$name\` | $size | \`$hash\` |"
    done
    echo
    echo "恢复步骤见 \`docs/RESTORE_GUIDE.md\`；备份方式与注意事项见 \`docs/BACKUP_GUIDE.md\`。"
} > "$OUT_DIR/MANIFEST.md"

# 清理设备临时脚本和暂存目录
adb -s "$SERIAL" shell "su -c \"rm -rf $STAGE $DEV_SCRIPT\"" >/dev/null 2>&1 || true

echo
echo "[OK] 备份完成: $OUT_DIR"
echo "校验: cd \"$OUT_DIR\" && sha256sum -c sha256sums.txt"
