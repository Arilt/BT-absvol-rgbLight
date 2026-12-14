# BT-absvol-rgbLight

排查小米 Note 3（`SERIAL01`）通过蓝牙向 RGB 音箱/灯带播放音乐时，灯光熄灭而不进入音乐律动的问题。

> **当前结论**：根因已定位在 AVRCP 播放状态判定，并已用运行时 Hook 实证。v1.0.1 的二进制补丁**无效且有害**，会导致蓝牙无限重启，已回滚。手机蓝牙现已恢复稳定。LSPosed 管理器已安装、Frida 调试 Hook 已验证可行，原灯光问题进入“安全运行时 Hook 修正”阶段（尚未启用实际修正）。

## 问题与根因

- 现象：蓝牙音乐传输正常，但播放中灯带完全熄灭；停止播放后恢复默认灯效。其他手机连接同一音箱可正常律动。
- 根因：手机蓝牙 AVRCP 模块 `Avrcp_ext.updateCurrentMediaState()` 把“A2DP 音频状态必须为 `STATE_PLAYING`”作为播放状态的前置条件。运行时 Hook 实测确认：在这台设备上 `MSG_SET_A2DP_AUDIO_STATE(18)` 回调**从未到达**，`mA2dpState` 恒为 `11`(NOT_PLAYING)，而 MediaSession 已是 PLAYING、`isMusicActive=true`。于是手机向音箱误报 `PLAYSTATUS_PAUSED(2)`，音箱退出律动、灯光熄灭。
- 详细证据见 `docs/HOOK_VERIFICATION.md`；字节码补丁失败分析见 `docs/ROOT_CAUSE_ANALYSIS.md`。

## 目录结构

```text
.
├── README.md                     本文件
├── CHANGELOG.md                  版本变更记录
├── VERSION                       当前版本
├── docs/
│   ├── ROOT_CAUSE_ANALYSIS.md    根因与修复策略
│   ├── SOURCE_RESEARCH.md        Hook 环境评估与 Qualcomm/AOSP 源码检索结果
│   ├── HOOK_VERIFICATION.md      运行时 Hook 只读验证报告与实证证据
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
│       ├── work/                 原始 vdex 与失效补丁（BROKEN），仅作审计
│       ├── DO_NOT_USE.md         失效补丁警告
│       ├── MANIFEST.md           修复包状态与失败原因
│       └── sha256.txt            文件校验值
├── scripts/
│   ├── backup_bluetooth.sh       一键备份手机蓝牙（需 root，电脑侧运行）
│   ├── backup_bluetooth.bat      Windows 双击启动器
│   ├── apply_fix.sh              已硬禁用：失效补丁禁止应用
│   ├── rollback.sh               手机端回滚（需 root）
│   ├── verify_fix.sh             只读验证
│   └── frida/                    只读调试 Hook（LOGS 为实证日志）
│       ├── discover_avrcp.py     枚举 AVRCP 类
│       ├── introspect_avrcp.py   反射字段/方法签名
│       └── debug_hook_avrcp.py   核心只读 Hook（不修改运行时）
└── logs/
    └── avrcp_hook_debug_20261214.log   实测播放/停止抓包日志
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

- `v1.0.3`：已回滚到原始 `Bluetooth.vdex`（SHA-256 `95fdc6f9…dd2`），手机重启后蓝牙 `enabled=true / state=ON`，`Bluetooth crashed 0 times`，连续观察无重启循环。
- `v1.0.5`：LSPosed 管理器已装并激活；用 Frida 16 做了只读运行时 Hook 验证，实证 `MSG_SET_A2DP_AUDIO_STATE(18)` 回调 0 次、`mA2dpState` 恒为 11，根因得到确认。**尚未启用任何实际修正**，手机系统文件未被改动。详见 `docs/HOOK_VERIFICATION.md`。
- 已确认设备具备 LSPosed Hook 条件：Zygisk 开启、LSPosed v2.2.0 已注入、denylist 为空；管理器已安装。详见 `docs/SOURCE_RESEARCH.md`。
- `v1.0.1` 的 8 字节补丁在 JIT 编译时触发 ART `SIGSEGV`，`tombstone` 栈顶为 `art::HInstructionBuilder::LoadNullCheckedLocal`，映射文件 `/system/app/Bluetooth/oat/arm64/Bluetooth.vdex`；系统是 `Disabled due to CRASH` / `Enabled due to RESTARTED` 每 3 秒循环。
- 之前的播放状态日志（`isPlaying = true` / `newPlayStatus:1`）发生在崩溃前的解释器路径，**不能证明补丁安全或灯光问题已解决**。
- 修复前完整备份仍保留：`backup/SERIAL01/20261214-085058/`。
- 如设备仍处于失效补丁状态：执行 `scripts/rollback.sh`，或按 `docs/RESTORE_GUIDE.md` 恢复。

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

## 失效的修复尝试（禁止复用）

### Magisk 模块

`modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk-DO-NOT-USE.zip` 基于失效补丁生成，**禁止刷入**。

### 直接替换字节码

`patches/v1.0.0/avrcp_light_fix.patch` 是源码级说明补丁；本环境无完整 Bluetooth 源码与构建工具链，导出的 dex 又是 cdex，无法可靠重打包 APK。v1.0.1 采用 8 字节手动改动，虽能通过 `oatdump` 静态解析，但 JIT 运行时崩溃。

- `scripts/apply_fix.sh` 已加入硬禁用保护，执行会直接报错退出。
- `scripts/verify_fix.sh` 检测到失效哈希会输出 `state=BROKEN_PATCH_DO_NOT_USE`。
- 失效文件与原因见 `modules/v1.0.0/DO_NOT_USE.md` 和 `modules/v1.0.0/MANIFEST.md`。

### 后续可行方向

1. **优先：运行时 Hook（LSPosed 模块或 Frida），不改 vdex。** 只读调试 Hook 已验证可行，切入点与源码一致；实测确认 `mA2dpState` 恒为 11 是根因。修正需以 MediaSession `playState` / `isMusicActive()` 为准。具体写入点与步骤见 `docs/HOOK_VERIFICATION.md`。
2. 源码重编译方案：已找到 Android 9 pie 分支的 Qualcomm `Avrcp_ext.java`（aosp-caf-upstream 镜像），但本机是 MIUI 定制版，仍需完整源码与构建环境；详见 `docs/SOURCE_RESEARCH.md`。
3. 任何新方案上线前必须做**至少 10 分钟真机压力测试**（反复播放/停止、切换应用），确认无 tombstone、蓝牙不重启；并保留一键禁用 Hook 的回滚路径。

## 版本管理

- 目录按 `版本` + `设备/时间戳` 分层，避免覆盖历史备份。
- 每次修改需更新 `CHANGELOG.md` 与 `VERSION`。
- 所有备份均带 SHA-256 清单；修复脚本写回前后均校验哈希。
- `backup/` 只在本地留存且被 Git 忽略；如需版本化，只允许提交整理后的说明文档，不得提交 tar 包、settings、getprop 或 dumps 文件。
