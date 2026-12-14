#!/usr/bin/env bash
# 持久化：把蓝牙音量曲线做成 Magisk 模块，重启后仍生效
set -euo pipefail
export MSYS_NO_PATHCONV=1  # 防止 Git Bash 改写 /data、/vendor 等设备路径

DEV="${1:-SERIAL01}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/../../assets/audio/audio_policy_volumes.bt-curve.xml"
MODID=bt_pcm_volume_curve
MODDIR=/data/adb/modules/$MODID

# 设备路径需保护，本地路径仍要转成 Windows 形式才能被 adb 识别
winpath() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi; }


[ -f "$SRC" ] || { echo "缺少 $SRC"; exit 1; }
adb -s "$DEV" shell 'su -c id' | grep -q "uid=0" || { echo "需要 root"; exit 1; }

echo "== 创建模块目录 =="
adb -s "$DEV" shell "su -c 'rm -rf $MODDIR; mkdir -p $MODDIR/system/vendor/etc'"

cat > /tmp/module.prop <<'EOF'
id=bt_pcm_volume_curve
name=Bluetooth PCM Volume Curve
version=v1.0
versionCode=1
author=BT-absvol-rgbLight
description=Flattens STREAM_MUSIC volume curve for headset/A2DP category so PCM level stays usable for speaker DSP, while volume keys still work. Rollback: delete this module and reboot.
EOF

# /data/adb 仅 root 可写：先落到 /data/local/tmp，再提权复制
STAGE=/data/local/tmp/bt_curve_stage
adb -s "$DEV" shell "mkdir -p $STAGE"
adb -s "$DEV" push "$(winpath /tmp/module.prop)" "$STAGE/module.prop" >/dev/null
adb -s "$DEV" push "$(winpath "$SRC")" "$STAGE/audio_policy_volumes.xml" >/dev/null
adb -s "$DEV" shell "su -c 'cp -f $STAGE/module.prop $MODDIR/module.prop; cp -f $STAGE/audio_policy_volumes.xml $MODDIR/system/vendor/etc/audio_policy_volumes.xml; chmod 644 $MODDIR/module.prop $MODDIR/system/vendor/etc/audio_policy_volumes.xml; chown -R root:root $MODDIR'"
adb -s "$DEV" shell "rm -rf $STAGE"

echo "== 已安装 =="
adb -s "$DEV" shell "su -c 'ls -lR $MODDIR | head -20'"
echo
echo "重启后生效。如需立即生效，先执行 apply_volume_curve.sh。"
echo "卸载：su -c 'rm -rf $MODDIR' 然后重启。"
