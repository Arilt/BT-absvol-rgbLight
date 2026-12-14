# 恢复指南

备份目录：`backup/SERIAL01/20261214-085058/`（本地敏感数据，已被 Git 忽略）。

新备份可通过 `scripts/backup_bluetooth.sh` 一键生成，格式与目录说明见 `docs/BACKUP_GUIDE.md`。恢复时请把下文路径替换为实际备份目录。

## 1. 校验备份

在电脑侧进入备份目录执行：

```bash
sha256sum -c sha256sums.txt
```

全部显示 `OK` 后才可恢复。

## 2. 恢复原始蓝牙文件（根 shell）

将备份推回手机：

```bash
MSYS_NO_PATHCONV=1 adb -s SERIAL01 push backup/SERIAL01/20261214-085058/system_bluetooth.tar.gz /data/local/tmp/
MSYS_NO_PATHCONV=1 adb -s SERIAL01 push backup/SERIAL01/20261214-085058/vendor_bluetooth.tar.gz /data/local/tmp/
MSYS_NO_PATHCONV=1 adb -s SERIAL01 push backup/SERIAL01/20261214-085058/data_bluetooth.tar.gz /data/local/tmp/
```

在手机上执行：

```sh
su
mount -o rw,remount /system
mount -o rw,remount /vendor

# 恢复 system 与 vendor 蓝牙文件
tar xzf /data/local/tmp/system_bluetooth.tar.gz -C /
tar xzf /data/local/tmp/vendor_bluetooth.tar.gz -C /

# 恢复蓝牙配对与运行时数据（先停止蓝牙进程）
am force-stop com.android.bluetooth
tar xzf /data/local/tmp/data_bluetooth.tar.gz -C /
restorecon -R /system/app/Bluetooth /system/etc/bluetooth /data/misc/bluedroid /data/data/com.android.bluetooth

mount -o ro,remount /system
mount -o ro,remount /vendor
reboot
```

## 3. 恢复系统设置（仅在确认需要时）

设置文本为 `settings list` 输出，不是 `settings put` 脚本。仅在明确知道某项被改动时，按对应行手工恢复：

```sh
settings put global <key> <value>
settings put secure <key> <value>
settings put system <key> <value>
```

不要整批导入，以免覆盖用户后续新增的设置。

## 4. 恢复后验证

```sh
adb -s SERIAL01 shell 'dumpsys bluetooth_manager | grep -E "State:|mActiveDevice"'
```

确认蓝牙可开启、音箱可连接、音乐可播放。
