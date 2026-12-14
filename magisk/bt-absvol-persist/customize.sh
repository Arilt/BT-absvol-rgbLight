#!/system/bin/sh
# Magisk 安装阶段执行（magisk --install-module 或管理器 App 刷入）
# 默认解压已由 Magisk 完成，这里只补权限并给出提示
LIB="$MODPATH/system/lib64/libbluetooth_qti.so"

if [ -f "$LIB" ]; then
  chown 0:0 "$LIB" 2>/dev/null
  chmod 0644 "$LIB" 2>/dev/null
  ui_print "- bt_absvol_persist: 已放入 libbluetooth_qti.so (patched)"
else
  ui_print "! bt_absvol_persist: 缺少 system/lib64/libbluetooth_qti.so，模块无效"
fi
ui_print "- 重启后生效；还需在 LSPosed 中启用 io.github.arlilt.btabsvol 并勾选 com.android.bluetooth"
