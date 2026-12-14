#!/usr/bin/env bash
# 一键回滚：移除 Magisk 模块、解除 bind mount、并把 /vendor 配置还原为原厂内容
#
# 注意：bind mount 只覆盖"当前看到的文件"，底层原文件可能已被早前的误写改动。
# 因此回滚必须显式把原厂内容写回去，并校验 sha256 与出厂值一致。
set -euo pipefail
export MSYS_NO_PATHCONV=1  # 防止 Git Bash 改写 /data、/vendor 等设备路径

DEV="${1:-SERIAL01}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STOCK="$HERE/../../assets/audio/audio_policy_volumes.stock.xml"
TARGET=/vendor/etc/audio_policy_volumes.xml
TMP=/data/local/tmp/apv_stock_restore.xml
MODDIR=/data/adb/modules/bt_pcm_volume_curve
FACTORY_SHA=0bf3657349a50d7f78f6c4e532039a794264c015ad181a67c0cfcd3f871b19fe

winpath() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi; }

[ -f "$STOCK" ] || { echo "缺少原厂配置 $STOCK"; exit 1; }
adb -s "$DEV" shell 'su -c id' | grep -q "uid=0" || { echo "需要 root"; exit 1; }

echo "== 1. 卸载 Magisk 模块 =="
adb -s "$DEV" shell "su -c 'rm -rf $MODDIR; echo removed'" || true

echo "== 2. 解除 bind mount（否则无法写回底层文件） =="
adb -s "$DEV" shell "su -c 'nsenter -t 1 -m -- umount $TARGET 2>/dev/null; nsenter -t 1 -m -- umount -l $TARGET 2>/dev/null; true'" || true

echo "== 3. 写回原厂配置 =="
CUR=$(adb -s "$DEV" shell "su -c 'sha256sum $TARGET'" | awk '{print $1}' | tr -d '\r')
if [ "$CUR" = "$FACTORY_SHA" ]; then
  echo "   已是原厂内容，跳过"
else
  adb -s "$DEV" shell "su -c 'rm -f $TMP'"
  adb -s "$DEV" push "$(winpath "$STOCK")" "$TMP" >/dev/null
  adb -s "$DEV" shell "su -c 'chmod 644 $TMP; chown root:root $TMP; chcon u:object_r:vendor_configs_file:s0 $TMP; cp -f $TMP $TARGET; rm -f $TMP'"
fi

echo "== 4. 校验 =="
AFTER=$(adb -s "$DEV" shell "su -c 'sha256sum $TARGET'" | awk '{print $1}' | tr -d '\r')
echo "   实际: $AFTER"
echo "   期望: $FACTORY_SHA"
if [ "$AFTER" = "$FACTORY_SHA" ]; then
  echo "   ✅ 与原厂一致"
else
  echo "   ⚠️ 不一致，请检查是否还有其它覆盖层（可重启后再查）"
fi

echo "== 5. 重启 audioserver =="
adb -s "$DEV" shell 'su -c "killall audioserver"' || true
sleep 5
adb -s "$DEV" shell 'pidof audioserver' | tr -d '\r' | sed 's/^/   audioserver pid: /'
echo "回滚完成。"
