# BT-absvol-rgbLight

让手机音量键直接控制蓝牙 RGB 律动音箱的响度——**调手机音量时音箱跟着变，音乐律动灯在任意音量下都常亮**。

小米 Note 3（`jason`，Android 9 / MIUI）连接蓝牙音箱播放音乐时，只要手机媒体音量不是最大，音箱的音频驱动式律动灯就会熄灭：手机没有对该音箱启用 AVRCP 绝对音量（Absolute Volume），音量只能在手机侧衰减 PCM，送到音箱的信号幅度不足以触发律动灯。本项目让 AVRCP 绝对音量真正生效：手机调音量 = 直接调音箱功放，PCM 保持满幅，律动灯常亮，同时响度可以正常调小。**不改音箱固件，也不影响音箱连接其他设备。**

> 当前版本 **v1.4.7** · 许可证 [MIT](LICENSE) · 使用前请先读[免责声明](#免责声明)

## 方案概览

由两个模块配合完成，安装后重启自动生效，**真实系统分区不被修改**（Magisk 只做挂载覆盖，LSPosed 只在运行时注入），卸载即还原：

| 侧 | 模块 | 关键改动 |
| --- | --- | --- |
| native | Magisk `bt_absvol_persist` | 覆盖挂载打了 4 字节补丁的 `/system/lib64/libbluetooth_qti.so`：文件偏移 `0xFC1DC` 的 `b.ne`（`0x54000341`）改为 `NOP`（`0xD503201F`），让 `peer_features & 0x201` 校验分支不再跳转到「Abs Vol not supported」 |
| Java | LSPosed `io.github.arlilt.btabsvol` | 在 `com.android.bluetooth` 进程 hook `Avrcp_ext` 构造与 `setAbsVolumeFlag`：`mFeatures \|= 0x02`、`isAbsoluteVolumeSupportingDevice = true`、`avrcpSupportsAbsoluteVolume(addr, true)`，每秒复查、重连自愈 |

效果：

- 手机音量键/滑块直接控制音箱音量（`VOL 0–16`），与手机连其他音箱/耳机的行为一致；
- 手机侧不再衰减 PCM，律动灯常亮；音箱不会因为等不到音量同步而回落到最大音量；
- 蓝牙进程重启、断连重连、手机重启后自动重新生效；
- `persist_ctl.py uninstall --reboot` 一键回到原厂状态（已实测）。

## 版本演进：结论是如何一步步修正的

这个项目走过一段弯路，「AVRCP 绝对音量不可行」的结论**一度被写进 README，后来又被自己推翻**。按时间顺序摘录如下，细节见 `docs/` 下各文档与 `CHANGELOG.md`：

| 版本 | 当时的判断与动作 | 结果 |
| --- | --- | --- |
| v1.0.0–v1.0.5 | 怀疑蓝牙 AVRCP 播放状态没上报（灯不亮），尝试直接改 `Bluetooth.vdex` 字节码 | **作废**：JIT 编译触发 `SIGSEGV`，蓝牙每 3 秒崩溃重启；只读 Hook 证明 `isPlaying=true`、`PLAYSTATUS_PLAYING(1)` 均正常 |
| v1.1.0 | 定位根因：媒体音量索引 8 时线性增益仅 `0.0474`（-26.5 dB），PCM 幅度太小，律动灯检测不到 | 临时办法：手机音量开大、用音箱旋钮调小响度 |
| v1.2.0 | 重写媒体音量曲线抬高 PCM（A2DP 在本机归入 `DEVICE_CATEGORY_HEADSET`，只改 `EXT_MEDIA` 无效） | 灯能亮，但曲线把 PCM 推到近满幅，一播放音箱就非常响 |
| v1.2.2 | 尝试在 Java 层强开绝对音量被 native `set_volume_sho_mcast` 拦截（`Abs Vol not supported`）；音箱 SDP 也只申报 `features=1`（无 `0x02`）。据此**误判「AVRCP 绝对音量已证伪」**，撤回曲线方案并恢复原厂配置 | 当时的矛盾：灯亮要求 PCM 够热，PCM 热就必然响；衰减只能发生在音箱侧，而音箱侧「不支持」 |
| v1.3.0 | **推翻 v1.2.2 的结论**。hook 蓝牙栈日志抓栈定位到 `libbluetooth_qti.so` 的 `set_volume`，反汇编发现真正的门槛是 `peer_features` 必须同时含 bit0 与 bit9（`0x201`），本机只有 `0x4B`（75）。运行时补上该位后 `setVolumeNative()` 由恒 `false` 变为 `true`，音箱立即回传音量 | 手机正常调音量、律动灯正常（用户现场确认）。此前失败只是因为只改了 Java 层，没碰到 native 掩码 |
| v1.4.0 | 持久化：Magisk 模块把 `0xFC1DC` 的 `b.ne` 打成 `NOP`（native 放行）+ LSPosed 模块补 Java 侧判定并每秒自愈 | 重启后自动生效；杀蓝牙进程重连自愈；`uninstall --reboot` 完全还原 |
| v1.4.1 | 离线备份包与离线重建：把原厂库、源码快照、签名密钥、校验清单打成自包含 zip，`rebuild_offline.py` 脱离手机与网络重建两个产物 | 校验链：整包 → 包内 → 原厂库 → 补丁库 → Magisk zip；详见 `docs/INSTALL_GUIDE.md` |
| v1.4.2–v1.4.3 | 完善发布流程与合规门禁；补齐 MIT LICENSE、对外 README 与免责声明 | — |
| v1.4.4–v1.4.6 | 修复 GitHub Actions 自动打包链（SDK 安装、内置编译期依赖、Linux 工具链路径、YAML 语法）；仓库转 Public，Magisk 侧接入 `updateJson` | — |
| v1.4.7 | LSPosed 侧接入官方模块仓库 + 内置更新检查通知；CI 打 `v*` 标签时自动构建、同步元数据与官方仓库 | 当前状态 |

一句话总结：**「AVRCP 被证伪」只在「只改 Java 层」的前提下成立**；native 栈的 `peer_features & 0x201` 才是真正的门，两侧同时放行后绝对音量完全可用。

## 快速开始

前置条件：已 root 并安装 Magisk 与 Zygisk LSPosed 的小米 Note 3（Android 9 / MIUI），电脑已装 `adb` 与 Python 3.9+。

```bash
python scripts/persist/persist_ctl.py status              # 只读体检：模块、挂载、配置行、音频状态
python scripts/persist/persist_ctl.py install --reboot     # 安装 Magisk + LSPosed 模块并重启
python scripts/persist/persist_ctl.py uninstall --reboot   # 卸载还原并重启
```

离线重建（从备份包生成 Magisk zip 与 APK，不需要手机和网络）：

```bash
python scripts/persist/backup_bundle.py                     # 有设备：刷新快照并打包到 backup/
python scripts/persist/rebuild_offline.py <备份包.zip> \
    --toolchain <工具链根目录> --out out
```

完整的「校验 → 重建 → 装回 → 验证 → 排查 → 还原」步骤见 **`docs/INSTALL_GUIDE.md`**；模块实现、实测记录与备份/还原判断见 `docs/PERSISTENCE_SOLUTION.md`。

## 在线更新

两个模块各自独立检查更新，检测到新版本后都由**你确认**才会安装，不会静默覆盖系统库或自动装 APK。

| 模块 | 通道 | 工作方式 |
| --- | --- | --- |
| Magisk `bt_absvol_persist` | Magisk App 自带检查 | 模块 `module.prop` 里的 `updateJson` 指向本仓库 `update.json`；在 Magisk App 的模块页即可看到更新提示，点按后刷入新 zip |
| LSPosed `io.github.arlilt.btabsvol` | 官方模块仓库（主） | 在 LSPosed 管理器的「模块仓库」搜索本模块包名即可安装；打 `v*` 标签时 CI 自动把 APK 同步到官方仓库，管理器内显示更新并可一键升级 |
| LSPosed `io.github.arlilt.btabsvol` | 模块内置检查（兜底） | 模块每 6 小时读一次本仓库 `lsposed-update.json`，发现新版本发系统通知，点击跳转到 Releases 页手动下载；不联网/无网时静默跳过，不影响功能 |

**维护者发布新版本时**（详见 `docs/PUBLISH_GUIDE.md`）：

1. 更新 `VERSION`、`CHANGELOG.md`，推送 `v*` 标签。
2. CI 自动构建 APK 与两个 `update*.json`：APK 挂到本仓库 Release，元数据写回 `main`，并同步到官方模块仓库。
3. 官方仓库同步需在仓库 Secrets 配置 `XMR_TOKEN`（对 `Xposed-Modules-Repo/io.github.arlilt.btabsvol` 有写权限的 PAT）；未配置时会跳过同步，内置通知检查仍可用。

**关闭内置检查**（可选）：在设备上创建空文件 `/data/local/tmp/btabsvol_no_updatecheck`，重启蓝牙进程即可。官方仓库与 Magisk 的检查不受此开关影响。

## 仓库结构

```text
.
├── LICENSE                       MIT 许可证
├── README.md                     本文件
├── CHANGELOG.md / VERSION        版本记录与当前版本
├── docs/
│   ├── INSTALL_GUIDE.md          ★ 安装说明：离线重建并装回手机的完整步骤
│   ├── PERSISTENCE_SOLUTION.md   ★ 持久化：Magisk（native）+ LSPosed（Java）、备份/还原与实测
│   ├── ABS_VOLUME_SOLUTION.md    ★ v1.3.0：打通 AVRCP 绝对音量的定位、修复与验证
│   ├── VOLUME_ROOT_CAUSE.md      根因：媒体音量过低导致 PCM 幅度不足
│   ├── VOLUME_CURVE_SOLUTION.md  v1.2.0 音量曲线方案（已撤回，仅存档）
│   ├── ROOT_CAUSE_ANALYSIS.md    早期 AVRCP 假设与 vdex 补丁（已作废，仅存档）
│   ├── SOURCE_RESEARCH.md        Hook 环境评估与源码检索
│   ├── HOOK_VERIFICATION.md      只读 Hook 验证报告
│   ├── BACKUP_GUIDE.md / RESTORE_GUIDE.md / VERIFICATION.md
│   └── PUBLISH_GUIDE.md          GitHub 发布流程
├── magisk/bt-absvol-persist/     Magisk 模块模板
├── xposed/bt-absvol-hook/        LSPosed 模块源码（Java）
├── scripts/persist/              构建模块、备份包、离线重建、安装/卸载/体检
├── scripts/frida/                运行时验证脚本（只读观察或按需开启）
├── scripts/audio/                v1.2.0 音量曲线脚本（已撤回，仅存档）
├── scripts/release/              生成发布仓库
├── assets/audio/                 原厂与实验音量曲线 XML（仅存档）
├── modules/v1.0.0/               v1.0.x 失效产物说明（禁止使用）
├── patches/v1.0.0/               早期源码级说明补丁（已作废）
└── logs/                         只读 Hook 实测日志
```

## 免责声明

1. **仅供学习与研究。** 本项目是个人设备的排查记录与实验性修复，不是官方工具，与小米、高通、Google、AOSP 或任何音箱厂商均无关联；文中提及的商标、机型与源码名称仅用于说明兼容性。
2. **操作有风险，后果自负。** 使用需要 root、Magisk 与 Zygisk LSPosed，会覆盖挂载系统蓝牙库并向蓝牙进程注入代码。即使按步骤操作，仍可能导致蓝牙异常、耗电增加、系统不稳定、无法开机或 OTA 升级失败等问题。**操作前请完整备份设备数据并确认原厂库 SHA-256 与系统版本匹配；不匹配时请勿使用。**
3. **按「原样」提供，不提供任何担保。** 本项目依据 [MIT 许可证](LICENSE) 发布，不附带任何明示或默示担保（包括适销性、特定用途适用性与不侵权）；作者不对任何直接或间接损失（数据丢失、设备损坏、保修失效、时间损失等）承担责任。
4. **不要使用已作废的产物。** `modules/v1.0.0/` 与 `patches/v1.0.0/` 中的 v1.0.x 字节码补丁会导致蓝牙反复崩溃重启，仅作审计存档；`scripts/apply_fix.sh` 已硬禁用。同理，已撤回的 `scripts/audio/` 音量曲线方案不要再用。
5. **系统升级（OTA）前请先卸载。** 先执行 `persist_ctl.py uninstall --reboot`；新系统蓝牙库哈希变化时，构建脚本会拒绝打补丁，请重新分析后再适配。持久化生效期间不要再叠加运行 `scripts/frida/native_absvol_patch.py`，二者会互相干扰。
6. **只作用于本机。** 能否生效取决于机型、系统版本与蓝牙栈实现；请勿将本项目视为适用于所有设备的通用方案。音箱侧固件未被修改，不同播放设备连接时的表现以厂商为准。
7. **合规使用。** 请自行确认所在地区的法律法规与软件许可，仅在你有权操作的设备上使用。

## 许可证

[MIT](LICENSE) © 2026 Arilt。文档中引用的第三方项目、源码与商标归各自权利人所有。
