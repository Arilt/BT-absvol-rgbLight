#!/usr/bin/env bash
# 临时应用"蓝牙音量曲线"（bind mount，重启后失效）
# 用途：先验证灯效与响度，确认后再执行 install_module.sh 固化
set -euo pipefail
export MSYS_NO_PATHCONV=1  # 防止 Git Bash 改写 /data、/vendor 等设备路径

DEV="${1:-SERIAL01}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/../../assets/audio/audio_policy_volumes.bt-curve.xml"
TMP=/data/local/tmp/apv_bt_curve.xml
TARGET=/vendor/etc/audio_policy_volumes.xml

# 设备路径需保护，本地路径仍要转成 Windows 形式才能被 adb 识别
winpath() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi; }


[ -f "$SRC" ] || { echo "缺少 $SRC"; exit 1; }

echo "== 设备 $DEV =="
adb -s "$DEV" shell 'su -c id' | grep -q "uid=0" || { echo "需要 root"; exit 1; }

echo "== 推送配置 =="
# 旧配置已被 bind mount 占住（busy），先卸载再覆盖；文件也可能归 root，需 su 删除
adb -s "$DEV" shell "su -c 'nsenter -t 1 -m -- umount $TARGET 2>/dev/null; nsenter -t 1 -m -- umount -l $TARGET 2>/dev/null; rm -f $TMP; true'"
adb -s "$DEV" push "$(winpath "$SRC")" "$TMP" >/dev/null
adb -s "$DEV" shell "su -c 'chmod 644 $TMP; chown root:root $TMP; chcon u:object_r:vendor_configs_file:s0 $TMP'"

echo "== 挂载到 init 命名空间 =="
adb -s "$DEV" shell "su -c 'nsenter -t 1 -m -- mount --bind $TMP $TARGET'"
adb -s "$DEV" shell "su -c 'grep -c \"lamp detection threshold\" $TARGET'" | tr -d '\r' | sed 's/^/  新曲线标记命中: /'
adb -s "$DEV" shell "su -c 'grep -A4 \"lamp detection threshold\" $TARGET | grep \"<point>\"'" | tr -d '\r' | sed 's/^/  曲线点: /'

echo "== 重启 audioserver =="
adb -s "$DEV" shell 'su -c "killall audioserver"' || true
sleep 6
adb -s "$DEV" shell 'pidof audioserver' | tr -d '\r' | sed 's/^/  audioserver pid: /'
echo "完成。请播放音乐并调节音量验证灯效。"
