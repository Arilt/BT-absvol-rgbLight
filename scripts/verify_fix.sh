#!/system/bin/sh
# 只读检查，可在 root 或 shell 下执行：sh /data/local/tmp/verify_fix.sh
TARGET=/system/app/Bluetooth/oat/arm64/Bluetooth.vdex
ORIG_SHA=95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2
PATCH_SHA=660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7

cur=$(sha256sum "$TARGET" 2>/dev/null | awk '{print $1}')
echo "vdex_sha256=$cur"
if [ "$cur" = "$PATCH_SHA" ]; then
  echo "state=BROKEN_PATCH_DO_NOT_USE"
  echo "WARNING: this vdex causes ART JIT SIGSEGV and Bluetooth crash loop; run scripts/rollback.sh."
elif [ "$cur" = "$ORIG_SHA" ]; then
  echo "state=ORIGINAL_SAFE"
else
  echo "state=UNKNOWN"
fi
echo "--- bluetooth service ---"
dumpsys bluetooth_manager 2>/dev/null | grep -E "enabled:|state:|Profile: A2dpService|mCurrentPlayState" | head -10
echo "--- avrcp state logs ---"
logcat -d -b all 2>/dev/null | grep -E "Avrcp_ext: updateCurrentMediaState: isPlaying|Avrcp_ext: newPlayStatus" | tail -12
