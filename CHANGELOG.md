# CHANGELOG

## v1.4.5 — 2026-12-16（在线更新：Magisk + LSPosed）

### Added

- Magisk 模块 `module.prop` 增加 `updateJson`，指向本仓库 `update.json`；Magisk App 可检查更新。
- LSPosed 模块新增独立入口 `UpdateCheckHook`：每 6 小时读取 `lsposed-update.json`，发现新版本发系统通知（点击跳转 Releases，手动安装）；全部 try-catch，失败静默，不影响主 hook；可通过 `/data/local/tmp/btabsvol_no_updatecheck` 关闭。
- `build-release.yml` 新增：打 `v*` 标签时把 LSPosed APK 同步到官方模块仓库 `Xposed-Modules-Repo/io.github.arlilt.btabsvol`（tag = VersionCode-VersionName，需 Secret `XMR_TOKEN`），并写回两个 `update*.json`。
- 新增 `lsposed-update.json`（内置检查读取）、`docs/PUBLISH_GUIDE.md` 第 10 节在线更新发布流程、README「在线更新」章节。

### Changed

- `build_xposed_module.py`：版本单一来源改为根目录 `VERSION`，构建时把 `versionCode`/`versionName` 写进临时 manifest，并向 APK 注入 `assets/module_version`。
- README/CHANGELOG 版本引用更新为 v1.4.5。

## v1.4.4 — 2026-12-14（整理对外文档与版本记录）

### Changed

- 统一文档与脚本中的项目名称引用：
  README 标题、`docs/PUBLISH_GUIDE.md` 中的示例路径与仓库地址、`scripts/audio/install_module.sh` 的 `author=`、`scripts/release/publish_repo.py` 用法示例。
- 统一文档中的项目名称引用。
- 仅保留对外发布所需的目录结构。

## v1.4.3 — 2026-12-14（MIT 许可 + 对外 README 与免责声明）

### Added

- `LICENSE`：MIT 许可证（Copyright 2026 Arilt），整体覆盖代码与文档。
- `README.md` 重写为对外版本：项目简介与效果、方案概览、**按版本递进的结论修正摘要**（v1.0.x 作废 → v1.2.2 误判 AVRCP「被证伪」→ v1.3.0 推翻 → v1.4.0 持久化 → v1.4.1 离线重建）、快速开始、仓库结构、7 条免责声明。

### Changed

- `docs/PUBLISH_GUIDE.md` 第 7 节许可说明更新为「已采用 MIT」，检查清单对应项勾选为已完成。

## v1.4.2 — 2026-12-14（发布流程整理）

### Added

- `scripts/release/publish_repo.py`：从源仓库克隆并整理历史与提交身份，剔除失效的原厂二进制，
  整理为 `main` 并追加 `.github/workflows/leak-guard.yml`，最后对工作树、历史与提交信息做残留扫描，未通过以非 0 退出。
- `docs/PUBLISH_GUIDE.md`：发布流程、门禁、许可与检查清单。
- 发布仓库自带 `leak-guard` CI：每次 push/PR 扫描全部历史与提交信息中的设备标识和个人路径。

### Notes

- 发布仓库由 `publish_repo.py --out <目录>` 生成，源仓库仍保留真实调试证据、永不添加 remote。

## v1.4.1 — 2026-12-14（离线备份包与离线重建）

### Added

- `scripts/persist/backup_bundle.py`：把离线重建所需的全部材料打成自包含 zip
  （`backup/bt-absvol-persist-backup-v<版本>-<时间戳>.zip` + `.sha256`）：原厂 `libbluetooth_qti.so`、
  `repo/` 源码快照、`signing/btabsvol.p12`、LSPosed 配置库快照、`BACKUP_INFO.json`、`SHA256SUMS`、`README.txt`；
  支持有设备（自动刷新快照）/ `--from-local`（无设备）/ `--no-lsposed` / `--no-source` / `--no-signing-key`。
- `scripts/persist/rebuild_offline.py`：由备份包离线重建两个产物（不需要手机、网络），
  校验链：整包 sidecar → 包内 `SHA256SUMS` → 原厂库三方一致 → 补丁库 → Magisk zip 哈希；APK 用包内密钥同签名。
  支持 `--bundle <zip>` 与 `--from-dir <解压目录>`（后者可完全脱离原仓库）。
- `docs/PERSISTENCE_SOLUTION.md` 第 7.1 节：备份包结构、离线重建用法与实测记录。
- `docs/INSTALL_GUIDE.md`：安装说明——前提条件、备份包校验、工具链布局、两种离线重建方式、产物放回、
  `install --reboot` 与手动安装、验证清单、常见问题排查、还原与哈希速查（同时打入备份包 `repo/docs/`）。

### Changed

- 版本号 1.4.0 → 1.4.1，重建 `bt-absvol-persist-magisk-v1.4.1.zip`（sha256 `b1b8fa6c…e781a`，可复现）。

## v1.4.0 — 2026-12-14（持久化：Magisk 原生补丁 + LSPosed Java Hook，重启自动生效）

### Added

- `magisk/bt-absvol-persist/`：Magisk 模块模板（`module.prop` / `customize.sh` / `post-fs-data.sh`）。
- `xposed/bt-absvol-hook/`：LSPosed 模块源码（旧版 Xposed API 82，`AbsVolHook`），无 Gradle 构建。
- `scripts/persist/build_magisk_module.py`：由原厂库生成补丁库并打 Magisk 模块 zip（三重校验、可复现）。
- `scripts/persist/build_xposed_module.py`：`aapt2 + javac + d8 + zipalign + apksigner` 一键构建 APK。
- `scripts/persist/persist_ctl.py`：`backup / build / install / uninstall / status`；
  自动写入 LSPosed 配置库（`modules` / `modules_state.enabled=1` / `scope=com.android.bluetooth`）。
- `docs/PERSISTENCE_SOLUTION.md`：架构、补丁细节、构建工具链、验证记录、风险边界、备份/还原判断。

### Changed

- native 侧持久化：把 `libbluetooth_qti.so` 文件偏移 `0xFC1DC` 的 `b.ne`（`0x54000341`）打平成 `NOP`（`0xD503201F`），
  `0x201` 校验分支永不跳转；补丁库 sha256 `54dd6fd3…2b16`，挂载后属主/权限/SELinux 上下文与原厂一致（`root:root 0644 u:object_r:system_file:s0`）。
- Java 侧持久化：hook `Avrcp_ext` 构造（0.6s 后首次 + 每 1s 复查）与 `setAbsVolumeFlag`（after 立即补回），
  覆盖 `mFeatures |= 0x02`、`isAbsoluteVolumeSupportingDevice = true`、音量初值 `-1 → 0x40`、`avrcpSupportsAbsoluteVolume(addr, true)`。
- 快照备份：`backup/persist/` 保存原厂库 + LSPosed 配置库快照 + `manifest.json`（不入 Git）。

### Verified

- 重启后 `bt_absvol_persist` 已挂载、挂载库 sha256 = patched、LSPosed 配置三行就位、`mAvrcpAbsVolSupported=true`。
- 不跑任何 Frida 补丁：`setVolumeNative(68/111/94) -> true`，对应 `volumeChangeRequestFromNative` 回传；`Abs Vol not supported` 日志计数 0。
- `killall com.android.bluetooth` 后自动重连并自愈（重新注入 + 补回 + 通知）。
- `uninstall --reboot` 实测还原：库哈希回原厂 `a45482b7…fb07cb`、模块/APK/配置行清零、`mAvrcpAbsVolSupported=false`；随后 `install --reboot` 恢复。

### Notes

- 仅改 64 位库（蓝牙进程为 64 位）；补丁对全部 A2DP 设备生效（与 Frida 版一致，不按 MAC 过滤）。
- 真实系统分区未改，卸载两个模块并重启即还原；系统 OTA 前建议先卸载。
- 持久化生效期间无需再运行 `scripts/frida/native_absvol_patch.py`。

## v1.3.0 — 2026-12-14（打通 AVRCP 绝对音量：手机音量键直控音箱，灯常亮）

### Added

- 新增 `docs/ABS_VOLUME_SOLUTION.md`：完整定位过程（日志钩子抓栈 → 反汇编 → 掩码校验）、修复、验证、局限。
- 新增 `scripts/frida/native_absvol_patch.py`：运行时应用（native 放行 + Java 强开 + 自动调音量验证），支持 `--revert`。
- 新增 `scripts/frida/trap_absvol_log.py`、`trace_volume_senders.py`、`hfp_volume.py`、`find_peer_features.py`、`find_absvol_check.py`。

### Fixed

- **定位到 native 的拒绝点**（`libbluetooth_qti.so` 无符号，函数偏移 `0xfbc0c` `_ZL10set_volumehP10RawAddress`）：
  ```asm
  +fc1c4  ldrh  w9, [x8, #4]    ; rcb[i].peer_features
  +fc1d0  mov   w10, #0x201
  +fc1d4  bics  wzr, w10, w9
  +fc1dc  b.ne  #Abs Vol not supported
  ```
  本机 `peer_features=75(0x4B)`，缺 bit9 → 判定不支持。
- 运行时把 `[rcb+4]` 与上 `0x201`（75 → 587），`setVolumeNative()` 由恒 `false` 变为 `true`，
  随即出现 `volumeChangeRequestFromNative`（音箱回传）。
- **用户现场确认**：手机音量 8→12 时音箱音量随之变化，且律动灯正常工作。

### Notes

- 仅运行时生效（Frida 断开或蓝牙进程重启即恢复）；持久化方案见文档第 6 节。
- 证伪 HFP `+VGS` 路线：打开 HFP 优先级并连上后，`setVolume()` 返回 true 但音箱无任何反应。
- 测试期间临时改动的 HFP 优先级（`PRIORITY_OFF` → `ON`）已还原为原值。

## v1.2.2 — 2026-12-14（撤回曲线方案：用户反馈"音箱音量变最高"）

### Reverted

- **曲线方案已从设备撤除，恢复原厂配置。** 现场反馈：音箱已手动调到最低，一放音乐仍像最大声。
- 排查结论：手机侧**没有**向音箱下发任何音量命令——`mAvrcpAbsVolSupported=false`、
  `mAbsoluteVolume=-1`、日志中无 `SetAbsoluteVolume` / `setVolumeNative` / `+VGS`。
  因此"音量变最高"不是手机改写了音箱的音量。
- 真实原因是 v1.2.1 曲线本身：把衰减范围压到 `-8.55~0 dB` 后，手机在**任何**档位都以近满幅推 PCM。
  音箱旋钮放在最低，收到的仍是很热的信号，听感等同于"被开到最大"。
- **根本矛盾**：灯的判定发生在音箱功放之前（看 PCM 幅度）。
  "手机调小 → PCM 变小 → 灯灭"与"灯亮 → PCM 必须很热 → 必然很响"是同一件事的两面，
  用改曲线的办法无法两全。

### Fixed

- **发现并修复 /vendor 配置被早前实验覆盖的问题**：`/vendor/etc/audio_policy_volumes.xml`
  在 11:02 被误写成"EXT_MEDIA 改 -2000"的实验版本（底层文件被写，不只是 bind mount），
  并非原厂内容。已用 11:02:33 的备份写回，`sha256 = 0bf3657…19fe` 与原厂一致，
  AudioPolicyManager 已重新解析为原厂曲线（`HEADSET {(1,-7150)…}`、`EXT_MEDIA = DEFAULT_MEDIA`）。
- **`rollback.sh` 重写**：原来只 `umount` + 删模块，无法修复被写坏的底层文件。
  现在会显式写回原厂内容并校验 sha256，不匹配时明确告警。

### Notes

- 曲线相关资产与脚本保留在仓库中，但**默认不启用**，仅作为可选实验路径。
- 若要"手机调音量、灯常亮、又能小声听"，衰减必须发生在音箱侧（AVRCP 绝对音量／HFP `+VGS`），
  而非手机 PCM。绝对音量已被证伪（音箱 SDP 未申报 + native 拦截），HFP 通道待评估。

## v1.2.1 — 2026-12-14（修正：第 1 档点不亮，曲线整体再抬高）

### Fixed

- **第 1 档仍然点不亮灯。** 现场反馈后实测确认：`-2000` 曲线下第 1 档实际 `-18.85 dB`，
  低于灯的门槛；而旧原厂曲线第 12 档 `-11.1 dB` 能亮，故门槛落在 `-19 ~ -11 dB` 之间。
- 首点由 `1,-2000` 改为 **`1,-900`**，第 1 档实测 **-8.55 dB**，比已知能亮的 `-11.1 dB` 高 `2.55 dB`。
  - 第 8 档：`-9.5 → -4.27 dB`；第 4 档：`-14.9 → -6.73 dB`；第 15 档仍 `0 dB`。
  - 扬声器实测 `idx5 = -26.70 dB`，与出厂一致，未受影响。
- 同步更新 Magisk 模块内的配置，三处 sha256 一致（仓库资产 / 当前生效 / 模块持久化，
  均为 `be10566c…a6ca6d`），重启后不会回落到旧曲线。

### Added

- `scripts/audio/make_bt_curve.py`：按 `--atten-mb` 生成曲线并打印各档位预估 dB，
  支持 `--dry-run`，便于按实测门槛微调。

### Changed

- 动态范围由 `20 dB` 收窄至 `8.55 dB`：手机音量键 1→15 只差 8.5 dB，响度需交给音箱旋钮。
  这是"任意档位灯都亮"的必然代价——门槛固定，整条曲线只能落在门槛与 0 dB 之间。
- `scripts/audio/apply_volume_curve.sh`：先卸载旧 bind mount 再覆盖（否则 `Device or resource busy`），
  并改用曲线标记校验，不再依赖固定数值。

## v1.2.0 — 2026-12-14（可用方案：重写音量曲线，任意音量都点亮律动）

### Added

- 新增 `docs/VOLUME_CURVE_SOLUTION.md`：完整方案、证据链、副作用与回滚说明。
- 新增 `assets/audio/audio_policy_volumes.bt-curve.xml`（新曲线）与 `audio_policy_volumes.stock.xml`（原厂，回滚用，sha256 与设备备份一致）。
- 新增 `scripts/audio/apply_volume_curve.sh`（临时 bind mount）、`install_module.sh`（Magisk 持久化）、`rollback.sh`（一键回滚）。
- 新增只读探针：`scripts/frida/probe_devicefeatures.py`、`probe_absvol.py`、`force_absvol.py`（后者可 `--revert` 完整复位）。

### Changed

- **给出可满足"手机音量随便调、灯都正常"的方案**：重写 `AUDIO_STREAM_MUSIC` + `DEVICE_CATEGORY_HEADSET` 的音量曲线为 `1,-2000 / 100,0`，把衰减范围从 `-71.5~0 dB` 压缩到 `-20~0 dB`。
  - 实测第 8 档 PCM 电平：`-26.49 dB → -9.49 dB`，高于此前验证"灯亮"的第 12 档（`-11.11 dB`）。
  - 第 1 档：`-65.60 dB → -18.99 dB`；第 15 档仍为 `0 dB`。
  - 扬声器实测保持原值（第 8 档 `-17.15 dB`），通话音量曲线未动。

### Fixed

- **证伪"启用 AVRCP 绝对音量"路线**，并记录两道闸门：
  - 音箱 SDP 仅申报 `features=1`（无 `BTRC_FEAT_ABSOLUTE_VOLUME 0x02`），运行时 `isAbsoluteVolumeSupportingDevice=false`、`mInitialRemoteVolume=-1`。
  - 在 Java 层强开后再调音量，native 仍拒绝：`bt_btif: set_volume_sho_mcast: Abs Vol not supported: 0x3c` → `setVolumeNative failed`。
- **纠正 device category 误判**：`AUDIO_DEVICE_OUT_BLUETOOTH_A2DP` 在本机归入 `DEVICE_CATEGORY_HEADSET`（与 AOSP `getDeviceCategory()` 一致），因此只改 `EXT_MEDIA` 无效（改后 dB 完全未变，已实测）。判据：`bt(idx8)` 与 `headset(idx8)` 均为 `-26.49 dB`。

### Notes

- 副作用：有线耳机与蓝牙共用 `DEVICE_CATEGORY_HEADSET`，低档位会比以前响；若觉得最小音量仍偏响，用音箱侧音量补偿。
- 若最轻档仍点不亮灯，把曲线起点从 `1,-2000` 调到 `1,-1600` 后再测。
- 「只影响蓝牙、不影响有线耳机」需要按设备类型分流的运行时 Hook，本次未做。
- 实验中的 `avrcpSupportsAbsoluteVolume(true)` 会让 AudioService 停用 PCM 衰减而 native 又发不出命令（表现为音量条失效、一直最大声），已用 `force_absvol.py --revert` 完整复位，无残留。

## v1.1.0 — 2026-12-14（根因定论：媒体音量过低）

### Added

- 新增 `docs/VOLUME_ROOT_CAUSE.md`：在音箱**真实连接**状态下完成的根因定论。
- 新增只读脚本 `scripts/frida/retest_with_speaker.py`、`scripts/frida/trace_avrcp_native.py`。
- 新增日志 `logs/avrcp_retest_with_speaker_20261214.log`、`logs/avrcp_native_trace_20261214.log`。

### Changed

- **根因彻底更正**：灯灭不是 AVRCP 播放状态上报错误，而是**手机媒体音量过低导致 PCM 幅度不足**。
  - 连接状态下实测：`what=18 arg1=10` 正常到达、`isPlaying = true`、`newPlayStatus:1`、`registerNotificationRspPlayStatusNative(1, 1, …)` 明确上报 PLAYING，音箱还主动重复注册。
  - A2DP 输出线程有活动音轨（44100Hz/16bit/stereo、L/R 0 dB、持续写入），SBC 48k，SCO 未启用。
  - 音量线性增益实测：索引 4 = 0.0079(-42.0dB)、8 = 0.0474(-26.5dB)、12 = 0.2783(-11.1dB)、15 = 1.0000(0dB)。
  - 真机两轮复现：索引 8 → 灯灭；索引 15 → 灯律动。
- 深层原因记录：`setAbsVolumeFlag = false`（伴随 `getVolume: Couldn't find volume preference`、`Invalid device index` 报错），手机未对该音箱启用 AVRCP 绝对音量，只能在软件侧衰减 PCM；音箱自身音量与 PCM 幅度独立，因此“听着够响但 PCM 很小”。
- 推荐配置实测确认：手机媒体音量 15 + 音箱侧音量 6 → 灯正常律动且响度合适。
- `docs/HOOK_VERIFICATION.md` 顶部补充“连接状态下定论”更正块，指向 `docs/VOLUME_ROOT_CAUSE.md`。
- `README.md` 更新当前结论、根因与目录结构。

### Notes

- 早期 `docs/ROOT_CAUSE_ANALYSIS.md` 的 vdex 字节码补丁方案已作废且有害（导致蓝牙崩溃），勿再使用。
- 若要让灯在任意手机音量下都正常，需让 AVRCP 绝对音量生效（依赖音箱是否支持 `EVENT_ABSOLUTE_VOLUME`），属可选后续项，风险需单独评估。

## v1.0.5 — 2026-12-14（安装管理器 + 只读 Hook 实证根因）

### Added

- 以 root 安装 LSPosed 管理器（`org.lsposed.manager`），界面确认 `Activated` / v2.2.0 (7854) / API 102。
- 新增 `docs/HOOK_VERIFICATION.md`：运行时只读 Hook 的完整验证报告与实证证据。
- 新增只读调试脚本 `scripts/frida/discover_avrcp.py`、`introspect_avrcp.py`、`debug_hook_avrcp.py` 与实测日志 `hook_debug.log`。

### Changed

- Frida 客户端降到 16.7.19（配套 frida-tools 12.4.3），因 Frida 17 起 Java bridge 不再内置；推送 `frida-server-16.7.19-android-arm64` 到 `/data/local/tmp` 以 root 运行，成功 attach `com.android.bluetooth`。
- 反射确认真实切入点与高通 pie 源码一致：`MSG_SET_A2DP_AUDIO_STATE=18`、`mA2dpState`、`mCurrentPlayerState`、`getBluetoothPlayState()`、`convertPlayStateToPlayStatus()`、`updateCurrentMediaState()`、`AvrcpMessageHandler.handleMessage()`。
- 根因结论修正为更精确的形态：实测 `what=18` 回调 **0 次**、`mA2dpState` 恒为 11（从未到 10），而播放时 `state=3`、`playState=1`、`isMusicActive=true`。即 A2DP 状态回调根本不到达，比原先“竞态迟到”更严重。

### Notes

- 全程只读：三个 Hook 仅记录日志，未修改任何参数/返回值/字段。
- 手机系统文件未改动，`Bluetooth.vdex` 仍为原始版本；未启用任何实际修正。
- 下一步再补一轮只读验证，确认哪个运行时写入点能真正改变上报音箱的 `newPlayStatus`，经用户确认并压力测试后才启用修正。

### Correction（10:17）

- **作废**首次根因结论：该轮采集时音箱 `KUANGXIANG K3`（`AA:BB:CC:DD:EE:FF`）处于 `Disconnected`（`A2dpStateMachine state=Disconnected`、`mActiveDevice=null`），因此“`what=18` 0 次 / `mA2dpState` 恒 11”属无连接设备的正常表现，不能作为缺陷证据。
- 仍然成立：Hook 环境与切入点有效；调用链 `updateCurrentMediaState → updatePlayStatusForDevice → updatePlayStatusToStack → registerNotificationRspPlayStatusNative` 存在；断连时 `updatePlayStatusToStack(1)` 返回 false。
- 新增调用链追踪脚本 `scripts/frida/enum_playstatus_methods.py`、`trace_playstatus_chain.py`（均只读）。
- 待音箱开机并成功连接后重新采集，再据实修正 `docs/HOOK_VERIFICATION.md`。

## v1.0.4 — 2026-12-14（Hook 环境评估与源码检索）

### Added

- 新增 `docs/SOURCE_RESEARCH.md`：记录 `SERIAL01` 的 Hook 可行性评估、Qualcomm/AOSP/蓝牙 SIG 源码与规范检索结果、建议的最小 Hook 方案。

### Changed

- 确认设备具备 LSPosed Hook 条件：Magisk 30.6、Zygisk 开启、LSPosed v2.2.0 已注入 `system_server`、denylist 为空、SELinux Enforcing、arm64；管理器未安装但模块自带 `manager.apk`。
- 确认 Frida 未安装但设备可联网，技术上可行（未实测）。
- 找到 Android 9 pie 分支 Qualcomm `Avrcp_ext.java` 镜像，其日志字符串与本机一致，并确认 `MSG_SET_A2DP_AUDIO_STATE = 18`、`mA2dpState = msg.arg1` 是最小 Hook 切入点。
- `README.md` 更新后续修复路径，优先 LSPosed 运行时 Hook，不再使用 vdex 手工补丁。

### Notes

- 未找到 `PKQ1.181007.001` 对应的小米完整公开源码或 MIUI fork；开源实现仅作高可信参考，最终以本机运行时验证为准。

## v1.0.3 — 2026-12-14（回滚失效补丁，恢复蓝牙）

### Fixed

- 用户反馈开启蓝牙后无限重启。定位为 v1.0.1 应用的 8 字节 vdex 补丁导致 ART JIT 线程 `SIGSEGV`（栈顶 `HInstructionBuilder::LoadNullCheckedLocal`），`com.android.bluetooth` 每 3 秒 CRASH/RESTART。
- 已执行 `scripts/rollback.sh` 恢复原始 `Bluetooth.vdex`（SHA-256 `95fdc6f9…dd2`），重启后蓝牙 `enabled=true`、`state=ON`、`Bluetooth crashed 0 times`，连续观察无循环。

### Changed

- `scripts/apply_fix.sh` 加入硬禁用保护，执行即报错退出；`scripts/verify_fix.sh` 检测到失效哈希输出 `state=BROKEN_PATCH_DO_NOT_USE`。
- 失效补丁与 Magisk 模块重命名为 `*.BROKEN` / `*-DO-NOT-USE.zip`，新增 `modules/v1.0.0/DO_NOT_USE.md`。
- `README.md`、`docs/ROOT_CAUSE_ANALYSIS.md`、`docs/VERIFICATION.md`、`modules/v1.0.0/MANIFEST.md` 更新为回滚状态，并说明 `oatdump` 静态解析通过不等于 JIT 安全。
- `modules/v1.0.0/sha256.txt` 按新文件名重新生成。

### Notes

- 原灯光律动根因分析仍有效；但 v1.0.1 的播放状态日志不能作为修复成功证据。后续仅考虑源码完整编译或运行时 Hook，并要求真机 JIT 压力测试。

## v1.0.2 — 2026-12-14（备份安全与一键备份）

### Added

- 新增 `scripts/backup_bluetooth.sh`：一键备份手机蓝牙系统文件、原生库、配对数据、设置与诊断 dumps，自动校验归档并生成 `sha256sums.txt` 与 `MANIFEST.md`。
- 新增 `scripts/backup_bluetooth.bat`：Windows 下双击即可启动备份脚本。
- 新增 `docs/BACKUP_GUIDE.md`：备份方式、输出结构、校验、恢复与注意事项说明。

### Changed

- `.gitignore` 忽略 `/backup/`，避免配对密钥、MAC、设置等敏感信息进入版本控制。
- 通过 `git filter-branch` 从全部历史提交中移除备份文件与对象，并清理 reflog 与 unreachable 对象；本地备份文件保留不变。
- `README.md` 补充本地备份姿势与目录说明；`docs/RESTORE_GUIDE.md` 增加备份指南入口。
- 已在 `SERIAL01` 上实测一键备份：归档完整、SHA-256 校验全部 OK、Git 状态未出现 `backup/` 文件。

## v1.0.1 — 2026-12-14（已应用修复）

### Changed

- 按用户确认优先采用方式 2：直接替换重编译后的 `Bluetooth.vdex`（8 字节补丁）。
- 应用前校验原始 SHA-256 一致，写回后校验 patched SHA-256 一致，手机已重启。
- 重启后验证：蓝牙服务正常；播放时 `Avrcp_ext` 上报 `isPlaying=true` / `newPlayStatus:1`，停止后回落至 `false` / `2`。
- `README.md` 与 `docs/VERIFICATION.md` 更新为已应用状态及实测结果。

## v1.0.0 — 2026-12-14（修复前基线）

### Added

- 新增 `docs/ROOT_CAUSE_ANALYSIS.md`：记录 AVRCP 播放状态判定缺陷的完整证据链与字节码补丁位置。
- 新增 `docs/VERIFICATION.md`：修复后验证清单与回滚触发条件。
- 新增 `docs/RESTORE_GUIDE.md`：蓝牙系统文件、配对数据、设置的恢复步骤。
- 新增 `patches/v1.0.0/avrcp_light_fix.patch`：源码级修复补丁。
- 新增 `modules/v1.0.0/work/`：原始与 patched `Bluetooth.vdex`、`Bluetooth.odex`，便于审计。
- 新增 `modules/v1.0.0/sha256.txt`：补丁相关文件校验值。
- 新增 `scripts/`：修复应用、回滚、只读验证脚本。
- 新增 `backup/SERIAL01/20261214-085058/`：修复前完整蓝牙备份，含 SHA-256 清单与 MANIFEST（v1.0.2 起仅本地保留，不再纳入版本控制）。

### Changed

- 重写 `README.md`，补齐目录结构、当前状态、应用与回滚流程。
- 补充修复前蓝牙版本信息：`com.android.bluetooth` versionCode=28 / versionName=9，Android 9（PKQ1.181007.001），及相关原生库与原始 vdex 哈希。

### 修复方式

- 方式 1（备选）：`modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk.zip`，Magisk 模块覆盖 `Bluetooth.vdex`，可禁用模块回滚。
- 方式 2（优先）：源码补丁 + 直接替换已验证的 patched `Bluetooth.vdex`。当前环境无完整源码与构建工具链，导出的 dex 为 cdex，无法重打包 APK；故采用直接替换重编译字节码的方式，写回脚本带哈希校验与自动回滚。

### Notes

- 原始 `Bluetooth.vdex` SHA-256：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`
- Patched `Bluetooth.vdex` SHA-256：`660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7`
- 二进制修改：`Bluetooth.vdex` 偏移 `0x18BE1E` 的 8 字节，使 `PLAYING` 分支不再被 A2DP 状态否决。
- 该段为修复前初始记录；实际修复已在 `v1.0.1` 应用并验证。
