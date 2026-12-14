# BT-absvol-rgbLight

排查小米 Note 3（`SERIAL01`）通过蓝牙向 RGB 音箱/灯带播放音乐时，灯光熄灭而不进入音乐律动的问题。

> **当前结论（v1.2.0）**：音箱灯灭**不是蓝牙 AVRCP 缺陷**。运行时只读 Hook 实测证明，音箱正常连接时手机 `isPlaying = true`、`newPlayStatus:1`、并明确向音箱上报 `PLAYSTATUS_PLAYING(1)`，A2DP 也有活动音轨。真实原因是**手机媒体音量过低导致 PCM 幅度仅 4.7%（-26.5 dB）**，音箱律动灯检测不到信号。详见 `docs/VOLUME_ROOT_CAUSE.md`。
>
> **v1.2.2 已撤回曲线方案**：现场反馈"音箱已调到最低，一放音乐仍像最大声"。排查确认手机侧**没有**向音箱下发音量命令（`mAvrcpAbsVolSupported=false`、`mAbsoluteVolume=-1`，日志无 `SetAbsoluteVolume`/`+VGS`），真正原因是曲线把 PCM 压到近满幅——音箱旋钮最低也挡不住这么热的输入。设备已恢复原厂配置（`sha256 0bf3657…19fe`）。
>
> **根本矛盾**：灯的判定在音箱功放之前（看 PCM 幅度）。"手机调小 → PCM 小 → 灯灭"与"灯亮 → PCM 必须热 → 必然很响"是同一件事。要让"手机调音量 + 灯常亮 + 能小声"，衰减必须发生在**音箱侧**（AVRCP 绝对音量已被证伪，HFP `+VGS` 待评估），改手机 PCM 曲线做不到。

> **v1.3.0（方案成立，运行时验证）**：`docs/ABS_VOLUME_SOLUTION.md` —— 打通 AVRCP 绝对音量。
> native 校验要求 `peer_features` 同时含 bit0/bit9（`0x201`），本机只有 `75(0x4B)`；
> 运行时补上该位后 `setVolumeNative()` 成功、音箱音量随手机音量变化，PCM 保持满幅故律动灯常亮。
> 用户已现场确认。当前仅运行时生效（Frida），持久化待定。

> **v1.4.0（持久化完成）**：`docs/PERSISTENCE_SOLUTION.md` —— **Magisk 模块** `bt_absvol_persist`
> 覆盖挂载打了 4 字节补丁的 `libbluetooth_qti.so`（`0xFC1DC` 的 `b.ne`→`NOP`）；**LSPosed 模块**
> `io.github.arlilt.btabsvol` 在蓝牙进程里 hook `Avrcp_ext` 强开绝对音量并每秒自愈。
> 重启、蓝牙进程重启、断连重连后均自动生效，`setVolumeNative` 恒返回 `true`、音箱回传音量；
> 卸载两个模块并重启即完全还原（已实测）。日常无需再跑 Frida 脚本。
>
> **v1.4.1（离线备份包 + 离线重建）**：`scripts/persist/backup_bundle.py` 把原厂库、源码快照、签名密钥、
> 校验清单和说明打成一个自包含 zip；`scripts/persist/rebuild_offline.py` 可脱离手机与网络重建两个产物
> （校验链：整包 → 包内 → 原厂库 → 补丁库 → Magisk zip 哈希；APK 以同签名密钥为准）。详见 `docs/PERSISTENCE_SOLUTION.md` 第 7.1 节。

## 问题与根因

- 现象：蓝牙音乐传输正常，但播放中灯带完全熄灭；停止播放后恢复默认灯效。其他手机连接同一音箱可正常律动。
- 根因（**已定论**）：手机媒体音量索引 8 时线性增益仅 `0.0474`（-26.5 dB），送到音箱的 PCM 幅度过小，音箱的音频驱动式律动灯不触发。
  - 索引 8 → `0.0474`（-26.5 dB）→ 灯灭；索引 15 → `1.0000`（0 dB）→ 灯律动。
  - 深层原因：手机未对该音箱启用 AVRCP 绝对音量（`setAbsVolumeFlag = false`，伴随 `Invalid device index` 报错），音量只能在软件侧衰减 PCM；音箱自身音量为 15/15 且与手机 PCM 幅度相互独立，所以"听着够响但 PCM 很小"。
- 处置（v1.1.0，临时）：手机媒体音量保持高档，响度用音箱自身音量键调（互不影响）。
- 处置（v1.2.0，推荐）：重写媒体音量曲线，使任意档位的 PCM 电平都足以点亮律动。
  - 关键发现：这台 MIUI 把 `AUDIO_DEVICE_OUT_BLUETOOTH_A2DP` 归入 `DEVICE_CATEGORY_HEADSET`（与 AOSP 一致），所以只改 `EXT_MEDIA` 无效（已实测），必须改 `HEADSET` 那条。
  - 代价：有线耳机低档位也会变响（共用同一 device category）；扬声器与通话音量不受影响。
  - 一键应用/回滚见 `scripts/audio/`，细节见 `docs/VOLUME_CURVE_SOLUTION.md`。
- 「启用 AVRCP 绝对音量」曾被认为不可行（音箱 SDP 只申报 `features=1`，native 会二次拦截）；**v1.3.0 已推翻**：两侧都放行后完全可用，见 `docs/ABS_VOLUME_SOLUTION.md`；v1.4.0 起由 Magisk + LSPosed 持久化，见 `docs/PERSISTENCE_SOLUTION.md`。
- 已作废：`docs/ROOT_CAUSE_ANALYSIS.md` 的 vdex 字节码补丁方案（会导致蓝牙无限重启）；`docs/HOOK_VERIFICATION.md` 中断连状态下的观测。

## 目录结构

```text
.
├── README.md                     本文件
├── CHANGELOG.md                  版本变更记录
├── VERSION                       当前版本
├── docs/
│   ├── INSTALL_GUIDE.md          ★ v1.4.1 安装说明：从备份包离线重建并装回手机的完整步骤
│   ├── PERSISTENCE_SOLUTION.md   ★ v1.4.0 持久化：Magisk（native）+ LSPosed（Java）、备份/还原判断与实测
│   ├── ABS_VOLUME_SOLUTION.md    ★ v1.3.0 方案：打通 AVRCP 绝对音量的定位/修复/验证
│   ├── VOLUME_CURVE_SOLUTION.md  v1.2.0 方案：重写音量曲线（已撤回，仅存档）
│   ├── VOLUME_ROOT_CAUSE.md      ★ 根因定论：媒体音量过低导致 PCM 幅度不足
│   ├── ROOT_CAUSE_ANALYSIS.md    早期 AVRCP 假设与 vdex 补丁（已作废，仅存档）
│   ├── SOURCE_RESEARCH.md        Hook 环境评估与 Qualcomm/AOSP 源码检索结果
│   ├── HOOK_VERIFICATION.md      运行时 Hook 只读验证报告与实证证据
│   ├── BACKUP_GUIDE.md           一键备份脚本使用说明（本地敏感数据）
│   ├── RESTORE_GUIDE.md          恢复/回滚指南
│   ├── PUBLISH_GUIDE.md          v1.4.2 GitHub 发布指南（门禁、检查清单）
│   └── VERIFICATION.md           修复后验证清单
├── assets/
│   └── audio/
│       ├── audio_policy_volumes.bt-curve.xml   新曲线（已应用）
│       └── audio_policy_volumes.stock.xml      原厂曲线（回滚用）
├── magisk/
│   └── bt-absvol-persist/        v1.4.0 Magisk 模块模板（module.prop / customize.sh / post-fs-data.sh）
├── xposed/
│   └── bt-absvol-hook/           v1.4.0 LSPosed 模块源码（AndroidManifest / res / assets / AbsVolHook.java）
├── scripts/persist/
│   ├── build_magisk_module.py    由原厂库生成 b.ne→NOP 补丁并打 Magisk 模块 zip
│   ├── build_xposed_module.py    无 Gradle 构建 LSPosed APK（aapt2/javac/d8/zipalign/apksigner）
│   ├── backup_bundle.py          v1.4.1 打自包含离线备份包（原厂库 + 源码快照 + 签名密钥 + 校验清单）
│   ├── rebuild_offline.py        v1.4.1 由备份包离线重建两个产物（不需要手机/网络）
│   ├── persist_ctl.py            backup / build / install / uninstall / status
├── scripts/release/
│   └── publish_repo.py           v1.4.2 生成发布仓库（校验 + CI 门禁）
├── build/                        构建产物（已忽略，可由 scripts/persist 重建）
├── scripts/audio/
│   ├── apply_volume_curve.sh     临时应用（bind mount，重启失效）
│   ├── install_module.sh         持久化（Magisk 模块）
│   └── rollback.sh               一键回滚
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
- `v1.0.5`：LSPosed 管理器已装并激活；用 Frida 16 做了只读运行时 Hook 验证，确认 Hook 环境、真实字段/方法与调用链均与高通 pie 源码一致。**尚未启用任何实际修正**，手机系统文件未被改动。注意：首次根因采集时音箱处于断开状态，结论已作废，待在音箱开机连接后复测。详见 `docs/HOOK_VERIFICATION.md`。
- 已确认设备具备 LSPosed Hook 条件：Zygisk 开启、LSPosed v2.2.0 已注入、denylist 为空；管理器已安装。详见 `docs/SOURCE_RESEARCH.md`。
- `v1.0.1` 的 8 字节补丁在 JIT 编译时触发 ART `SIGSEGV`，`tombstone` 栈顶为 `art::HInstructionBuilder::LoadNullCheckedLocal`，映射文件 `/system/app/Bluetooth/oat/arm64/Bluetooth.vdex`；系统是 `Disabled due to CRASH` / `Enabled due to RESTARTED` 每 3 秒循环。
- 之前的播放状态日志（`isPlaying = true` / `newPlayStatus:1`）发生在崩溃前的解释器路径，**不能证明补丁安全或灯光问题已解决**。
- 修复前完整备份仍保留：`backup/SERIAL01/20261214-085058/`。
- 如设备仍处于失效补丁状态：执行 `scripts/rollback.sh`，或按 `docs/RESTORE_GUIDE.md` 恢复。

## 持久化（v1.4.0，当前生效中）

| 侧 | 模块 | 关键改动 |
| --- | --- | --- |
| native | Magisk `bt_absvol_persist` | 覆盖挂载补丁版 `/system/lib64/libbluetooth_qti.so`：文件偏移 `0xFC1DC` 的 `b.ne`（`0x54000341`）→ `NOP`（`0xD503201F`） |
| Java | LSPosed `io.github.arlilt.btabsvol` | hook `Avrcp_ext` 构造与 `setAbsVolumeFlag`：`mFeatures \|= 0x02`、`isAbsoluteVolumeSupportingDevice = true`、`mAudioManager.avrcpSupportsAbsoluteVolume(addr, true)`，每秒复查自愈 |

- 真实系统分区未被修改（Magisk 只做挂载覆盖、LSPosed 只是运行时注入），卸载即还原。
- 本轮实测：重启后自动生效（`mAvrcpAbsVolSupported=true`、`setVolumeNative(68/111/94) -> true` 且音箱回传）；杀蓝牙进程重连后自愈；`uninstall --reboot` 后库哈希回到原厂 `a45482b7…fb07cb` 且配置行清零，再 `install --reboot` 恢复。
- **备份与还原的判断**：还原脚本**必须**（已提供 `uninstall`，且不依赖备份内容）；备份脚本**需要但定位是快照**（原厂库始终在系统里，不需要靠备份写回；快照对象是唯一被真正写入的 LSPosed 配置库，外加原厂库副本和模块清单）。详见 `docs/PERSISTENCE_SOLUTION.md` 第 7 节。

```bash
python scripts/persist/persist_ctl.py status            # 只读体检
python scripts/persist/persist_ctl.py uninstall --reboot # 一键卸载还原并重启
python scripts/persist/persist_ctl.py install --reboot   # 重新安装并重启

# v1.4.1 离线备份包（单文件可带走）与离线重建
python scripts/persist/backup_bundle.py                  # 有设备：刷新快照后打包到 backup/
python scripts/persist/rebuild_offline.py <备份包.zip> --toolchain <工具链根目录> --out out
```

- **离线重建与安装的完整步骤见 `docs/INSTALL_GUIDE.md`**（备份包校验 → 工具链 → 重建 → 装回 → 验证 → 排查 → 还原）。
- 备份包 `backup/bt-absvol-persist-backup-v<版本>-<时间戳>.zip`（+`.sha256`）内含原厂库、`repo/` 源码快照、签名密钥、LSPosed 配置库快照（可用 `--no-lsposed`/`--no-signing-key`/`--no-source` 剔除）、`BACKUP_INFO.json`、`SHA256SUMS`、`README.txt`；解压后仅凭 `repo/scripts/persist/rebuild_offline.py --from-dir <目录>` 即可离线重建（校验原厂库/补丁库/Magisk zip 哈希，APK 用同签名密钥）。详见 `docs/PERSISTENCE_SOLUTION.md` 第 7.1 节。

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

1. **优先：运行时 Hook（LSPosed 模块或 Frida），不改 vdex。** 只读调试 Hook 已验证环境可用、切入点与源码一致。根因仍需在音箱连接后复测确认，修正需以 MediaSession `playState` / `isMusicActive()` 为准。具体进展见 `docs/HOOK_VERIFICATION.md`。
2. 源码重编译方案：已找到 Android 9 pie 分支的 Qualcomm `Avrcp_ext.java`（aosp-caf-upstream 镜像），但本机是 MIUI 定制版，仍需完整源码与构建环境；详见 `docs/SOURCE_RESEARCH.md`。
3. 任何新方案上线前必须做**至少 10 分钟真机压力测试**（反复播放/停止、切换应用），确认无 tombstone、蓝牙不重启；并保留一键禁用 Hook 的回滚路径。

## 版本管理

- 目录按 `版本` + `设备/时间戳` 分层，避免覆盖历史备份。
- 每次修改需更新 `CHANGELOG.md` 与 `VERSION`。
- 所有备份均带 SHA-256 清单；修复脚本写回前后均校验哈希。
- `backup/` 只在本地留存且被 Git 忽略；如需版本化，只允许提交整理后的说明文档，不得提交 tar 包、settings、getprop 或 dumps 文件。
- 发布到 GitHub 只推送 `publish_repo.py` 生成的发布仓库，**源仓库不得添加 remote**；流程与检查清单见 `docs/PUBLISH_GUIDE.md`。
