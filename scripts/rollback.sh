#!/system/bin/sh
# 在手机上以 root 执行：sh /data/local/tmp/rollback.sh
# 优先使用 apply_fix.sh 留下的 /data/local/tmp/Bluetooth.vdex.pre_fix；
# 若不存在，则从备份 tar 中提取原始 vdex。
set -e

TARGET=/system/app/Bluetooth/oat/arm64/Bluetooth.vdex
LOCAL_BACKUP=/data/local/tmp/Bluetooth.vdex.pre_fix
ORIG_SHA=95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2

[ "$(id -u)" = "0" ] || { echo "ERROR: root required"; exit 1; }

if [ ! -f "$LOCAL_BACKUP" ]; then
  echo "local backup missing, trying tar backup"
  [ -f /data/local/tmp/system_bluetooth.tar.gz ] || { echo "ERROR: no backup source"; exit 1; }
  rm -rf /data/local/tmp/bt_restore_stage
  mkdir -p /data/local/tmp/bt_restore_stage
  tar xzf /data/local/tmp/system_bluetooth.tar.gz -C /data/local/tmp/bt_restore_stage \
    system/app/Bluetooth/oat/arm64/Bluetooth.vdex
  LOCAL_BACKUP=/data/local/tmp/bt_restore_stage/system/app/Bluetooth/oat/arm64/Bluetooth.vdex
fi

backup_sha=$(sha256sum "$LOCAL_BACKUP" | awk '{print $1}')
[ "$backup_sha" = "$ORIG_SHA" ] || { echo "ERROR: backup checksum mismatch: $backup_sha"; exit 1; }

mount -o rw,remount /system
cat "$LOCAL_BACKUP" > "$TARGET"
chmod 0644 "$TARGET"
chown root:root "$TARGET"
restorecon "$TARGET" 2>/dev/null || true
mount -o ro,remount /system

new=$(sha256sum "$TARGET" | awk '{print $1}')
[ "$new" = "$ORIG_SHA" ] || { echo "ERROR: rollback failed: $new"; exit 1; }
echo "ROLLED_BACK"
echo "reboot recommended: adb -s SERIAL01 reboot"
