#!/usr/bin/env bash
# 一键回滚：移除 Magisk 模块、解除 bind mount、恢复出厂音量曲线
set -euo pipefail
export MSYS_NO_PATHCONV=1  # 防止 Git Bash 改写 /data、/vendor 等设备路径

DEV="${1:-SERIAL01}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STOCK="$HERE/../../assets/audio/audio_policy_volumes.stock.xml"
TARGET=/vendor/etc/audio_policy_volumes.xml
MODDIR=/data/adb/modules/bt_pcm_volume_curve

adb -s "$DEV" shell 'su -c id' | grep -q "uid=0" || { echo "需要 root"; exit 1; }

echo "== 1. 卸载 Magisk 模块 =="
adb -s "$DEV" shell "su -c 'rm -rf $MODDIR; echo removed'" || true

echo "== 2. 解除 bind mount =="
adb -s "$DEV" shell "su -c 'nsenter -t 1 -m -- umount $TARGET 2>/dev/null; echo done'" || true

echo "== 3. 校验已回到原厂文件 =="
adb -s "$DEV" shell "su -c 'sha256sum $TARGET'" | tr -d '\r'
echo "   期望: 0bf3657349a50d7f78f6c4e532039a794264c015ad181a67c0cfcd3f871b19fe"
echo "   （若仍不同，说明还有其它覆盖层；可先重启再检查）"

echo "== 4. 重启 audioserver =="
adb -s "$DEV" shell 'su -c "killall audioserver"' || true
sleep 5
echo "回滚完成。Magisk 模块已删除，重启后保持原厂状态。"
