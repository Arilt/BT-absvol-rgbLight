# 运行时 Hook 调试验证（只读）

日期：2026-12-14
设备：`SERIAL01`（Mi Note 3 / jason，Android 9 / `PKQ1.181007.001`）
目的：在动任何修复之前，用运行时 Hook 实证 AVRCP 播放状态判定链路，确认根因与 Hook 切入点。
性质：**全程只读**。三个 Hook 均只 `send()` 日志，未修改任何参数、返回值或字段。

> ## ⚠️ 重要更正（2026-12-14 10:17）
>
> 本轮第 3、4 节的"`what=18` 回调 0 次、`mA2dpState` 恒为 11"观测，是在 **音箱 `KUANGXIANG K3` 实际处于 Disconnected** 的状态下采集的（`A2dpStateMachine state=Disconnected`，`mActiveDevice=null`）。
>
> 没有 A2DP 设备连接时，`mA2dpState` 本来就会停在 11、`MSG_SET_A2DP_AUDIO_STATE(18)` 本来就不会来。因此**该观测不能作为"缺陷根因"的证据，第 3、4 节的结论作废**，需在音箱开机并成功连接后重新采集。
>
> 已确认仍然成立的部分：
> - Hook 环境与切入点（第 2 节）有效；
> - 调用链 `updateCurrentMediaState → updatePlayStatusForDevice → updatePlayStatusToStack → registerNotificationRspPlayStatusNative` 存在；
> - 断连状态下 `updatePlayStatusToStack(1)` 返回 false（无连接设备时上报失败，符合预期）。
>
> 待音箱开启并连接后，需重新执行以下验证才能定论。
>
> ---
>
> ## ✅ 已在连接状态下重新验证并定论（2026-12-14 10:40）
>
> 音箱 `KUANGXIANG K3` 连上后重测，结论与本文件第 3、4 节完全不同：
>
> - `what=18 arg1=10` **正常到达**；`isPlaying = true`；`newPlayStatus:1`（PLAYING）
> - `registerNotificationRspPlayStatusNative(1, 1, …)` 明确向音箱上报 PLAYING，音箱还主动重复注册
> - A2DP 输出有活动音轨（44100Hz/16bit/stereo、0 dB、持续写入），SCO 未启用
>
> 因此**蓝牙 AVRCP 播放状态链路没有缺陷**。灯灭的真实原因是手机媒体音量过低导致 PCM 幅度仅 4.7%（-26.5 dB）。
> **最终定论见 `docs/VOLUME_ROOT_CAUSE.md`。**

## 1. Hook 环境

| 项目 | 结果 |
| --- | --- |
| LSPosed 管理器 | 已用 root 安装模块自带 `manager.apk`（`org.lsposed.manager`），界面显示 `Activated` / v2.2.0 (7854) / API 102 |
| LSPosed 框架 | 已注入，无需重装 |
| Frida | 客户端 `frida 16.7.19` + `frida-tools 12.4.3`（Frida 17 起 Java bridge 不再内置，故降到 16） |
| frida-server | `frida-server-16.7.19-android-arm64`，临时推送到 `/data/local/tmp/frida-server`，以 root 运行 |
| 目标进程 | `com.android.bluetooth`（pid 2416），attach 成功 |
| Java bridge | `typeof Java == object`，`Java.perform` 正常 |

> 本轮实际使用 Frida 做调试 Hook（因为本机无 JDK/Android SDK，无法快速编译 LSPosed 模块 APK）。Frida 16 与 LSPosed 共享同一套 ART Hook 能力，验证结论对后续 LSPosed 模块同样成立。

## 2. 反射确认的真实切入点

反射 `Avrcp_ext` 与内部类，确认与高通 pie 分支开源源码完全一致：

```text
com.android.bluetooth.avrcp.Avrcp_ext
  CONST MSG_SET_A2DP_AUDIO_STATE = 18
  F int    mA2dpState
  F boolean mAudioManagerIsPlaying
  F android.media.session.PlaybackState mCurrentPlayerState
  F com.android.bluetooth.avrcp.MediaController mMediaController
  M byte   getBluetoothPlayState(android.media.session.PlaybackState)
  M int    convertPlayStateToPlayStatus(android.media.session.PlaybackState)
  M void   updateCurrentMediaState(android.bluetooth.BluetoothDevice)

com.android.bluetooth.avrcp.Avrcp_ext$AvrcpMessageHandler
  M void handleMessage(android.os.Message)     // 唯一方法

com.android.bluetooth.avrcp.Avrcp_ext$AudioManagerPlaybackListener
  （音频焦点回调监听）
```

Hook 已成功挂到：

1. `AvrcpMessageHandler.handleMessage(Message)`
2. `Avrcp_ext.updateCurrentMediaState(BluetoothDevice)`（调用前 + 调用后各读一次字段）
3. `Avrcp_ext.convertPlayStateToPlayStatus(PlaybackState)`

脚本：`scripts/frida/debug_hook_avrcp.py`，原始日志：`logs/avrcp_hook_debug_20261214.log`（284 行）。

## 3. 实测证据（⚠️ 已作废——音箱未连接，见顶部更正）

触发序列：启动酷狗 → 播放 → 暂停 → 强制停止，全程抓 Hook 日志 75 秒。

### 3.1 播放中（MediaSession state=3）

```text
UCMS before: mA2dpState=11 playState=1 isMusicActive=true mAudioMgrPlaying=true
             playerState=PlaybackState {state=3, position=3, ...}
convPlay->status state=3 => playStatus=1 [1=PLAYING,2=PAUSED]
convPlay->status state=3 => playStatus=1
```

- MediaSession 已进入 `state=3`（PLAYING）
- `getBluetoothPlayState()` 已返回 `playState=1`（PLAYSTATUS_PLAYING）
- `isMusicActive=true`、`mAudioManagerIsPlaying=true`（音频确实在活跃播放）
- **但 `mA2dpState=11`（STATE_NOT_PLAYING）**

### 3.2 停止播放后（state=2）

```text
UCMS before: mA2dpState=11 playState=2 isMusicActive=false mAudioMgrPlaying=false
             playerState=PlaybackState {state=2, position=15160, ...}
convPlay->status state=2 => playStatus=2 [1=PLAYING,2=PAUSED]
```

### 3.3 统计汇总

| 观测项 | 次数 | 含义 |
| --- | --- | --- |
| `handleMessage` 收到 `what=18`(MSG_SET_A2DP_AUDIO_STATE) | **0** | A2DP 音频状态回调**整个播放期间从未到达** |
| `mA2dpState=11`(NOT_PLAYING) | 76 | 全程未变 |
| `mA2dpState=10`(PLAYING) | **0** | 从未进入 PLAYING |
| `convertPlay` 在 state=3 → playStatus=1(PLAYING) | 10 | 按 MediaSession 判定，播放状态本身是对的 |
| `convertPlay` 在 state=2 → playStatus=2(PAUSED) | 144 | 停止后正确回落 |

## 4. 根因结论（⚠️ 已作废，待音箱连接后重测）

原分析认为是“A2DP 状态回调迟到造成竞态窗口”。本轮首次实测因**音箱未连接**而无法验证，需在音箱开机连接后重新采集。以下为待验证的假设，**不作为结论**：

> 假设（待验证）：若连接音箱后播放下 `MSG_SET_A2DP_AUDIO_STATE(18)` 仍不到达、`mA2dpState` 仍恒为 11，则与开源源码的 `<mA2dpState == STATE_PLAYING>` 前置条件冲突，会导致误报 PAUSED。届时需据实修正。

对照开源源码的判定：

```java
if (getBluetoothPlayState(mCurrentPlayerState) == PLAYSTATUS_PLAYING
        && mA2dpState == BluetoothA2dp.STATE_PLAYING) {
    isPlaying = true;
} else {
    isPlaying = (mA2dpState == BluetoothA2dp.STATE_PLAYING) && mAudioManager.isMusicActive();
}
```

由于 `mA2dpState` 永远是 11，两个分支的 `mA2dpState == STATE_PLAYING` 都为 false，于是：

- `updateCurrentMediaState()` 算出的 `isPlaying` 恒为 false
- AVRCP 通过 `newPlayStatus` 向音箱上报 `PLAYSTATUS_PAUSED(2)`
- 音箱把“非播放”解释为退出音乐律动 → **播放中灯光熄灭**
- 停止播放后状态再次变化，音箱回到默认灯效 → **停止后恢复**

这也解释了为什么 `convertPlayStateToPlayStatus()`（走 MediaSession state）能返回正确的 `playStatus=1`，但灯光仍然灭：真正驱动律动灯效的是另一条依赖 `mA2dpState` 的上报路径，而那条路径在这台设备上永远得到“暂停”。

**关键启示**：修复必须以 MediaSession `playState` 和/或 `isMusicActive()` 为准，绝不能再依赖 `mA2dpState`。这与 `patches/v1.0.0/avrcp_light_fix.patch` 的源码级修改方向一致，但**不能用手工 vdex 补丁实现**（v1.0.1 已证明会导致 JIT 崩溃）。

## 5. 下一步：最小运行时修正（待用户确认后再启用）

既然 Hook 已验证可行且切入点精确，推荐的修正方案是 Hook `AvrcpMessageHandler.handleMessage`：

- 当收到 `msg.what == 18`(MSG_SET_A2DP_AUDIO_STATE) 时，不改动消息内容；
- 改为直接 Hook `updateCurrentMediaState()` 的判定输入不可行（isPlaying 是局部变量）；因此更稳妥的是 Hook `Avrcp_ext` 中负责把 `isPlaying` 写成 playStatus 的方法，或在 `handleMessage` 里当媒体会话为 PLAYING 时主动把 `mA2dpState` 字段修正为 10；
- 具体落实前需再补一轮只读验证，确认哪个字段/方法写入能真正改变上报给音箱的 `newPlayStatus`。

无论采用哪种，都必须：
1. 不修改系统文件（不改 vdex），只做运行时 Hook；
2. 上线前做 ≥10 分钟真机压力测试，确认蓝牙不重启、无 tombstone；
3. 保留一键回滚（禁用/卸载 Hook 即恢复现状）。

## 6. 产物与清理

- 调试脚本：`scripts/frida/discover_avrcp.py`、`introspect_avrcp.py`、`debug_hook_avrcp.py`（均只读）
- 原始日志：`scripts/frida/hook_debug.log`
- 本轮未修改手机系统文件；`Bluetooth.vdex` 仍为原始版本（SHA-256 `95fdc6f9…dd2`）
- frida-server 为临时调试工具，位于 `/data/local/tmp/`，重启后失效；不影响系统
