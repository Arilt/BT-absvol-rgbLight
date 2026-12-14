#!/system/bin/sh
# 已禁用：v1.0.0 的 8 字节二进制补丁会导致 ART JIT 编译时 SIGSEGV，
# 造成 com.android.bluetooth 无限 CRASH 重启。保留脚本仅作审计，禁止执行。
echo "ERROR: v1.0.0 binary patch is INVALID (ART JIT SIGSEGV / Bluetooth crash loop)." >&2
echo "See modules/v1.0.0/DO_NOT_USE.md. Use scripts/rollback.sh if already applied." >&2
exit 1
set -e

TARGET=/system/app/Bluetooth/oat/arm64/Bluetooth.vdex
PATCHED=/data/local/tmp/Bluetooth.vdex.patched
LOCAL_BACKUP=/data/local/tmp/Bluetooth.vdex.pre_fix
ORIG_SHA=95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2
PATCH_SHA=660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7

[ "$(id -u)" = "0" ] || { echo "ERROR: root required"; exit 1; }
[ -f "$PATCHED" ] || { echo "ERROR: missing $PATCHED"; exit 1; }

patch_sha=$(sha256sum "$PATCHED" | awk '{print $1}')
[ "$patch_sha" = "$PATCH_SHA" ] || { echo "ERROR: patched vdex checksum mismatch: $patch_sha"; exit 1; }

cur=$(sha256sum "$TARGET" | awk '{print $1}')
if [ "$cur" = "$PATCH_SHA" ]; then
  echo "ALREADY_PATCHED"
  exit 0
fi
if [ "$cur" != "$ORIG_SHA" ]; then
  echo "ERROR: target vdex unexpected, refusing: $cur"
  exit 1
fi

cp -p "$TARGET" "$LOCAL_BACKUP"
mount -o rw,remount /system
cat "$PATCHED" > "$TARGET"
chmod 0644 "$TARGET"
chown root:root "$TARGET"
restorecon "$TARGET" 2>/dev/null || true
mount -o ro,remount /system

new=$(sha256sum "$TARGET" | awk '{print $1}')
if [ "$new" != "$PATCH_SHA" ]; then
  echo "ERROR: post-write checksum mismatch, rolling back"
  mount -o rw,remount /system
  cat "$LOCAL_BACKUP" > "$TARGET"
  chmod 0644 "$TARGET"
  chown root:root "$TARGET"
  restorecon "$TARGET" 2>/dev/null || true
  mount -o ro,remount /system
  exit 1
fi

echo "PATCH_APPLIED"
echo "backup kept at $LOCAL_BACKUP"
echo "reboot recommended: adb -s SERIAL01 reboot"
