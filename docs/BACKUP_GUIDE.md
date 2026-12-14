# 蓝牙备份指南（本地敏感数据，不纳入版本控制）

`backup/` 目录包含蓝牙配对密钥、设备地址、MAC、系统设置和 dumpsys 信息，属于敏感数据。仓库已通过 `.gitignore` 忽略该目录，并已从 Git 历史中清除既有备份对象。备份只保留在本地磁盘，请勿提交、上传或分享。

## 1. 一键备份

### Windows（已安装 Git for Windows）

双击 `scripts/backup_bluetooth.bat`，或在仓库根目录执行：

```bat
scripts\backup_bluetooth.bat
```

### Git Bash / Linux / macOS

```bash
bash scripts/backup_bluetooth.sh
```

也可显式指定设备序列号和备份根目录：

```bash
bash scripts/backup_bluetooth.sh SERIAL01 ./backup
# 或使用环境变量
ADB_SERIAL=SERIAL01 BACKUP_ROOT=./backup bash scripts/backup_bluetooth.sh
```

只连接了一台设备时可省略序列号；连接多台时必须指定，脚本会列出在线设备。

### 执行前提

- 手机已通过 USB 连接，`adb devices` 可见且状态为 `device`
- 手机 shell 已获得 root 权限（Magisk/su 已授权），脚本会先检查 `su -c id` 是否返回 `uid=0`
- 本机已安装 `adb`、`tar`、`gzip`、`sha256sum`（Git Bash 自带）

### 输出目录

```text
backup/<serial>/<YYYYmmdd-HHMMSS>/
├── system_bluetooth.tar.gz        Bluetooth APK/odex/vdex、system 蓝牙 so、/system/etc/bluetooth
├── vendor_bluetooth.tar.gz        vendor 蓝牙 so 与配置（存在时）
├── data_bluetooth.tar.gz          配对与运行时数据：/data/misc/bluedroid、/data/misc/bluetooth、/data/data/com.android.bluetooth
├── device_info.txt                机型、系统版本、蓝牙版本、当前 vdex SHA-256
├── settings_global.txt            settings list global 输出
├── settings_secure.txt            settings list secure 输出
├── settings_system.txt            settings list system 输出
├── getprop.txt                    全部系统属性
├── dumpsys_bluetooth_manager.txt  蓝牙协议栈状态
├── dumpsys_audio.txt              音频路由状态
├── dumpsys_media_session.txt      媒体播放状态
├── packages.txt                   已安装包列表（含路径）
├── sha256sums.txt                 所有文件的 SHA-256 清单
└── MANIFEST.md                    备份时间、设备、文件清单与校验命令
```

备份完成后脚本会自动校验 `*.tar.gz` 的 gzip 完整性，生成 `sha256sums.txt` 和 `MANIFEST.md`，并清理手机上的临时文件。

## 2. 校验备份

```bash
cd backup/<serial>/<YYYYmmdd-HHMMSS>
sha256sum -c sha256sums.txt
```

全部显示 `OK` 才说明备份可安全用于恢复。

## 3. 恢复

按 `docs/RESTORE_GUIDE.md` 执行。恢复前务必先校验备份，并确认备份目录对应的设备序列号与当前设备一致。

## 4. 安全建议

- 备份目录已被 `.gitignore` 忽略；执行 `git status` 不应出现 `backup/` 下的文件
- 不要在备份目录内运行 `git add -f backup/`，也不要把目录打包发给他人
- 备份含 Bluetooth 配对密钥，泄露后可能导致配对设备被伪造；验证恢复完成后可在本地归档加密或删除旧备份
- 如需长期留存，建议存放到加密磁盘/加密压缩包，并限制访问权限

## 5. 常见问题

| 现象 | 处理 |
| --- | --- |
| `没有在线设备` | 检查 USB 连接与 USB 调试授权，执行 `adb devices` |
| `检测到多台设备` | 传入序列号作为第一个参数，或设置 `ADB_SERIAL` |
| `shell 未获得 root 权限` | 在手机上打开 Magisk/su 授权弹窗并允许 shell 请求，再重试 |
| `adb pull` 报路径错误 | Windows 下请用 Git Bash 运行脚本，脚本会自动转换路径 |
| `归档损坏` | 重新执行备份；确认手机存储空间充足、USB 连接稳定 |
