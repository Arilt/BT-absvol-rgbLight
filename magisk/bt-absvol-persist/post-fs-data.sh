#!/system/bin/sh
# Magisk post-fs-data 阶段：在 magic mount 之前修正被覆盖库的属主/权限/SELinux 上下文。
# 原厂文件为 root:root 0644 u:object_r:system_file:s0（/system/lib64 在本机属 system 分区）。
MODDIR=${0%/*}
LIB="$MODDIR/system/lib64/libbluetooth_qti.so"

[ -f "$LIB" ] || exit 0

chown 0:0 "$LIB" 2>/dev/null
chmod 0644 "$LIB" 2>/dev/null
chcon u:object_r:system_file:s0 "$LIB" 2>/dev/null
