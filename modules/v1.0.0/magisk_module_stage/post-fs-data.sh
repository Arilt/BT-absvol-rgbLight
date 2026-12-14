#!/system/bin/sh
# Magisk module overlay: set permissions for overlaid vdex
f=/system/app/Bluetooth/oat/arm64/Bluetooth.vdex
[ -f "$f" ] && chmod 0644 "$f" && chown root:root "$f"
