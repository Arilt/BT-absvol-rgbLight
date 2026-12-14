# 根因定论：媒体音量过低导致音箱律动灯不亮

日期：2026-12-14
设备：`SERIAL01`（Mi Note 3 / jason，Android 9 / `PKQ1.181007.001`）
音箱：`KUANGXIANG K3`（`AA:BB:CC:DD:EE:FF`，A2DP + HFP）

## 结论

播放中音箱灯灭**不是蓝牙 AVRCP 播放状态上报错误**，而是**手机媒体音量过低，送到音箱的 PCM 电平被衰减到极小**，音箱的"音乐律动"灯效检测不到足够信号，因而保持熄灭；停止播放后音箱回到默认灯效。

已在真机上两次复现因果：

| 手机媒体音量索引 | 线性增益 | dB | 音箱灯光 |
| --- | --- | --- | --- |
| 4 | 0.007943 | -42.0 dB | 熄灭 |
| 8（原始状态） | 0.047373 | -26.5 dB | **熄灭** |
| 12 | 0.278257 | -11.1 dB | 律动 |
| 15 | 1.000000 | 0 dB | **律动** |

索引 8 只有 **4.7% 幅度（-26.5 dB）**，这是灯不亮的直接原因。

## 音箱连接正常时，手机侧全部正确

以下均在音箱 `A2dpStateMachine state=Connected`、`mIsPlaying=true`、声音可闻的前提下采集。

### 1. AVRCP 播放状态上报正确

`logcat`：

```text
Avrcp_ext: isMusicActive: true getBluetoothPlayState: 1
Avrcp_ext: updateCurrentMediaState: isPlaying = true
Avrcp_ext: newPlayStatus:1mReportedPlayStatus:1
```

`Avrcp_ext` 全部 `*Native` 方法捕获（47 个重载，只读）：

```text
registerNotificationRspPlayStatusNative(1, 2, …)   # PAUSED
registerNotificationRequestFromNative(…, 1, …)     # 音箱注册 EVENT_PLAY_STATUS_CHANGED
registerNotificationRspPlayStatusNative(0, 2, …)
registerNotificationRspPlayStatusNative(1, 1, …)   # PLAYING ← 正确
registerNotificationRequestFromNative(…, 1, …)     # 音箱重复注册
registerNotificationRspPlayStatusNative(0, 1, …)   # PLAYING
```

即手机明确向音箱上报 `PLAYSTATUS_PLAYING(1)`，音箱也主动反复注册该通知。**播放状态链路无缺陷。**

### 2. 音频通路与格式正常

```text
Output thread AudioOut_1D: Output device 0x80 (AUDIO_DEVICE_OUT_BLUETOOTH_A2DP)
  Standby: no
  1 Tracks of which 1 are active
  Track: SRate 44100, PCM 16bit, stereo, L dB 0, R dB 0, FrmRdy 持续增长
A2DP codec: SBC 48000Hz / 16bit / STEREO
A2DP event: EVENT_TYPE_AUDIO_STATE_CHANGED value1:STARTED（持续，无反复挂起）
```

音频确实以满幅（相对当前音量）写入 A2DP 输出，编解码与路由正常，SCO 未启用（`mAudioState=10`、`isBluetoothScoOn=false`）。

## 为什么"调大音量灯就正常"

关键在手机**没有对该音箱启用 AVRCP 绝对音量**，因此音量只能由手机在软件侧衰减 PCM：

```text
Avrcp_ext: getVolume: Couldn't find volume preference for device: AA:BB:CC:DD:EE:FF
A2dpService: volume = -1
Avrcp_ext: returning invalid index
Avrcp_ext: Invalid device index for setAbsVolumeFlag
Avrcp_ext: setAbsVolumeFlag = false
```

`setAbsVolumeFlag = false` 表示绝对音量未启用。此时：

- 手机音量滑块直接缩放 PCM 幅度（索引 8 → 4.7% 幅度）；
- 音箱自身音量独立（HFP `EVENT_TYPE_VOLUME_CHANGED valInt2=15`，即音箱在最大音量）；
- 于是"听起来够响"（音箱功放补足），但**送给音箱的 PCM 幅度很小**，律动灯检测不到。

若绝对音量生效，手机应发送满幅 PCM 并改用 AVRCP 控制音箱音量，此时任意手机音量下 PCM 都是满幅，灯效正常——这也解释了"同一音箱在别的手机上正常"。

已排除的干扰项：

- 音箱未被 AVRCP 绝对音量黑名单命中（`AbsExactNameBlacklisting` 为空；`AbsAddressPrefixBlacklisting` 无 `AA:BB:CC`）；
- 未被 `INTEROP_ADV_AVRCP_VER_1_3` 降级（该表仅 `A0:56:B2` 与 `MB Bluetooth`）；
- 无幻影通话（`telecom` 无活动通话，`mCallState=0`），非"通话中关灯"。

## 处置建议

### 立即生效（已执行）

1. 将手机媒体音量拉到接近满档（索引 12–15）。当前已设为 `15`（`bt_a2dp: 15`，0 dB），灯效正常。
2. 若觉得太响，**用音箱自身的音量键调小**。因为绝对音量未启用，音箱音量与手机 PCM 幅度相互独立，降低音箱音量不会把 PCM 压小，灯效不受影响。

   > 实测确认（2026-12-14 10:40）：手机媒体音量保持 15 时，把音箱侧音量降到 6，灯效仍正常律动，响度也合适。这条组合即为推荐配置。

### 若要彻底修复（可选，未执行）

让手机把满幅 PCM 发给音箱、由 AVRCP 绝对音量控制响度。前提是音箱支持 `EVENT_ABSOLUTE_VOLUME`，而当前 `setAbsVolumeFlag=false` 且伴随 `Invalid device index` 报错，属于手机侧未成功启用的嫌疑点。验证方式：只读 Hook `isAbsoluteVolumeSupported()` 的返回值，确认是"音箱不支持"还是"手机启用失败"。若属后者，需要 LSPosed 模块级修改，风险高于本次的音量调整，需单独评估。

## 与前几轮结论的关系

- `docs/ROOT_CAUSE_ANALYSIS.md` 的"vdex 字节码补丁"方案：**已作废且有害**（导致蓝牙崩溃），勿再使用。
- `docs/HOOK_VERIFICATION.md` 中"`what=18` 回调 0 次、`mA2dpState` 恒为 11"的观测：**在音箱断连状态下采集，已作废**。
- 本文为当前唯一有效定论。

## 复现与取证命令

```bash
# 1. 确认连接与播放状态
adb -s SERIAL01 shell 'dumpsys bluetooth_manager | grep -E "A2dpStateMachine state=|mIsPlaying"'
adb -s SERIAL01 shell 'dumpsys media_session | grep "state=PlaybackState"'

# 2. 查看手机音量与线性增益
adb -s SERIAL01 shell 'dumpsys audio | grep -m1 "Current: 2 (speaker)"'
adb -s SERIAL01 shell 'logcat -d | grep "setStreamVolume: stream 3" | tail -3'

# 3. 对照灯光：切换索引 8 与 15
adb -s SERIAL01 shell 'media volume --stream 3 --set 8'
adb -s SERIAL01 shell 'media volume --stream 3 --set 15'
```

## 实测记录

- `logs/avrcp_retest_with_speaker_20261214.log`：连接状态下 90 秒只读 Hook（`what=18 arg1=10`、`isPlaying=true`、`newPlayStatus:1`）
- `logs/avrcp_native_trace_20261214.log`：AVRCP 原生层全部交互
- 灯光对照：索引 8 → 灭；索引 15 → 律动（连续两轮复现，用户现场确认）

## 待查：播放瞬间音箱自身音量被顶到最大（HFP 音量同步嫌疑）

**现象（用户现场描述）**：手机侧音量未变，但音箱自身的音量值从 `1` 被改成 `16`（该音箱共 16 级，
即最大）。在音箱上手动按到 `1`，只要在手机端点一次播放，立刻变回 `16`。

**已排除**：不是改音量曲线造成的。曲线只影响手机送出的 PCM 幅度（听感），
不会改变音箱显示的音量档位；撤回曲线后该行为依旧。

**最可能的成因：HFP `+VGS`（AG → HF 设置免提音量）**

| 证据 | 含义 |
| --- | --- |
| `HeadsetService: mSpeakerVolume: 15`、`mMicVolume: 15` | 手机侧记住的免提音量是满档 15 |
| `EVENT_TYPE_VOLUME_CHANGED[6] arg1=0 arg2=15`（连接瞬间两次） | 音箱上报自身音量为 15 |
| 播放状态变化（`Received BluetoothA2dp Play State changed`）紧邻音频路由重建 | 每次播放都会重建路由，触发 HFP 重新同步音量 |
| 无任何 `SetAbsoluteVolume` / `setVolumeNative` 日志；`mAvrcpAbsVolSupported=false` | AVRCP 绝对音量通道被关着，不可能是它 |

免提音量 15 映射到该音箱的 16 级显示（VGS 0..15 ↔ 显示 1..16），与"变成 16"完全吻合。

**验证方法（未执行，需用户同意）**：开启 `persist.bluetooth.btsnooplogmode=full` 抓 HCI，
确认播放瞬间是否发出 `AT+VGS=15` / `+VGS=15`。

**可行的收敛思路（均未实施）**：
1. 把手机侧 HFP 免提音量调低后再播放，让同步出去的值本身不是满档；
2. 在蓝牙栈侧拦截 AG 的 `+VGS` 下发（需 Hook，风险中等）；
3. 让 AVRCP 绝对音量真正生效，由手机接管音箱音量（已被证伪：音箱 SDP 未申报 + native 拦截）。

> 注：第 3 条与"灯常亮 + 能小声"的诉求是同一个解——衰减发生在音箱侧而非手机 PCM。
> 这也是为什么改手机音量曲线注定解决不了原始问题。
