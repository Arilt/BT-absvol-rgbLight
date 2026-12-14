# BT-absvol-rgbLight

修复小米 Note 3（`SERIAL01`）通过蓝牙向 RGB 音箱/灯带播放音乐时，灯光熄灭而不进入音乐律动的问题。

## 问题与根因

- 现象：蓝牙音乐传输正常，但播放中灯带完全熄灭；停止播放后恢复默认灯效。其他手机连接同一音箱可正常律动。
- 根因：手机蓝牙 AVRCP 模块 `Avrcp_ext.updateCurrentMediaState()` 把“A2DP 音频状态必须为 `STATE_PLAYING`”作为播放状态的前置条件。播放开始时 MediaSession 先进入 `PLAYING`，A2DP 状态回调晚到，导致手机向音箱误报 `PLAYSTATUS_PAUSED(2)`，音箱退出律动。
- 详细证据与字节码补丁说明见 `docs/ROOT_CAUSE_ANALYSIS.md`。

## 目录结构

```text
.
├── README.md                     本文件
├── CHANGELOG.md                  版本变更记录
├── VERSION                       当前版本
├── docs/
│   ├── ROOT_CAUSE_ANALYSIS.md    根因与修复策略
│   ├── BACKUP_GUIDE.md           一键备份脚本使用说明（本地敏感数据）
│   ├── RESTORE_GUIDE.md          恢复/回滚指南
│   └── VERIFICATION.md           修复后验证清单
├── patches/
│   └── v1.0.0/
│       └── avrcp_light_fix.patch 源码级补丁（说明用）
├── backup/                       本地备份，已被 .gitignore 忽略，不纳入版本控制
│   └── SERIAL01/
│       └── 20261214-085058/      修复前完整蓝牙备份（含 sha256sums.txt / MANIFEST.md）
├── modules/
│   └── v1.0.0/
│       ├── work/                 原始/ patched vdex 与 odex，便于审计
│       └── sha256.txt            补丁文件校验值
└── scripts/
    ├── backup_bluetooth.sh       一键备份手机蓝牙（需 root，电脑侧运行）
    ├── backup_bluetooth.bat      Windows 双击启动器
    ├── apply_fix.sh              手机端应用补丁（需 root）
    ├── rollback.sh               手机端回滚（需 root）
    └── verify_fix.sh             只读验证
```

## 修复前环境

- 设备：`SERIAL01`（Mi Note 3 / jason）
- Android：9（`PKQ1.181007.001`）
- 蓝牙应用：`com.android.bluetooth`
  - `versionCode=28`
  - `versionName=9`
  - `minSdk=28`，`targetSdk=28`
- 相关原生库：`libbluetooth_jni.so`、`libbluetooth.so`、`libbluetooth_qti.so`、`libMiuiBluetooth.so`、`libbt-vendor.so` 等（完整清单见备份）
- 原始 `Bluetooth.vdex` SHA-256：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`

## 当前状态

- `v1.0.1`：修复已通过方式 2（直接替换重编译字节码）应用到 `SERIAL01`，手机已重启。
- 重启后校验：`Bluetooth.vdex` SHA-256 为 patched 值，蓝牙服务正常（enabled=true / state=ON）。
- 播放验证：MediaSession 进入 `state=3(PLAYING)` 时，`Avrcp_ext` 输出 `isPlaying = true`、`newPlayStatus:1`；停止播放后回到 `isPlaying = false`、`newPlayStatus:2`。
- 仍需用户在物理音箱上最终确认播放中灯光进入律动、停止后恢复默认。
- 修复前完整备份与校验清单：`backup/SERIAL01/20261214-085058/`。
- 回滚：执行 `scripts/rollback.sh` 或按 `docs/RESTORE_GUIDE.md` 恢复。

## 本地备份（不纳入版本控制）

`backup/` 含配对密钥、设备地址、MAC 与系统设置等敏感信息，已加入 `.gitignore`，并从 Git 历史中清除；本地文件仍保留，可随时用于恢复。

一键备份（需手机 shell 已 root、电脑已装 adb）：

```bash
# Git Bash / Linux / macOS：自动识别唯一在线设备
bash scripts/backup_bluetooth.sh

# 指定设备与输出目录
bash scripts/backup_bluetooth.sh SERIAL01 ./backup
```

Windows 用户可直接双击 `scripts/backup_bluetooth.bat`。脚本会采集蓝牙系统文件、配对数据、设置与诊断信息，校验归档完整性并生成 `sha256sums.txt` / `MANIFEST.md`。详细说明见 `docs/BACKUP_GUIDE.md`，恢复步骤见 `docs/RESTORE_GUIDE.md`。

## 两种修复方式

### 方式 1：Magisk 模块覆盖（备选）

已生成：`modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk.zip`。模块仅覆盖 `Bluetooth.vdex`，可通过 Magisk 安装，异常时禁用/删除模块即可回滚。

### 方式 2：直接替换重编译后的字节码（优先）

`patches/v1.0.0/avrcp_light_fix.patch` 为源码级补丁；当前环境缺少完整 Bluetooth 应用源码与构建工具链，且设备上导出的 dex 为 cdex，无法直接重打包成 APK。因此按方式 2 的思路，直接替换已验证可解析的 patched `Bluetooth.vdex`（最小 8 字节改动），由 `scripts/apply_fix.sh` 完成哈希校验、写回、自动回滚保护和重启提示。

执行命令：

```bash
MSYS_NO_PATHCONV=1 adb -s SERIAL01 push modules/v1.0.0/work/Bluetooth.vdex.patched /data/local/tmp/Bluetooth.vdex.patched
MSYS_NO_PATHCONV=1 adb -s SERIAL01 push scripts/apply_fix.sh /data/local/tmp/apply_fix.sh
MSYS_NO_PATHCONV=1 adb -s SERIAL01 shell 'su -c "sh /data/local/tmp/apply_fix.sh"'
MSYS_NO_PATHCONV=1 adb -s SERIAL01 reboot
```

按 `docs/VERIFICATION.md` 验证播放状态与灯光；异常时按 `docs/RESTORE_GUIDE.md` 回滚，或执行 `scripts/rollback.sh`。

## 版本管理

- 目录按 `版本` + `设备/时间戳` 分层，避免覆盖历史备份。
- 每次修改需更新 `CHANGELOG.md` 与 `VERSION`。
- 所有备份均带 SHA-256 清单；修复脚本写回前后均校验哈希。
- `backup/` 只在本地留存且被 Git 忽略；如需版本化，只允许提交整理后的说明文档，不得提交 tar 包、settings、getprop 或 dumps 文件。
