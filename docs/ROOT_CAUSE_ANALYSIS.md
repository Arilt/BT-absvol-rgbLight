# 蓝牙播放中 RGB 灯熄灭：根因分析

## 现象

- 设备：`SERIAL01`（Mi Note 3，Android 9）
- 通过蓝牙向支持音乐律动的 RGB 音箱/灯带播放音乐时，灯带熄灭、不进入律动。
- 停止播放后，灯带恢复默认状态。
- 蓝牙音频传输本身正常，音箱律动功能正常（其他手机可正常触发）。

## 证据链

### 1. 播放状态为 PAUSED，尽管音频在路由

`dumpsys media_session` / `dumpsys bluetooth_manager` 显示：

```text
PlaybackState {state=2, ...}          // state=2 即 PAUSED
mCurrentPlayState: state=2
mIsPlaying: false
```

### 2. AVRCP 上报 PAUSED

`logcat -b all` 过滤 `Avrcp_ext`：

```text
Avrcp_ext: AudioManager isPlaying: true
Avrcp_ext: isMusicActive: false getBluetoothPlayState: 2
Avrcp_ext: updateCurrentMediaState: isPlaying = false
Avrcp_ext: newPlayStatus:2 mReportedPlayStatus:-1
```

`2` 对应 AVRCP `PLAYSTATUS_PAUSED`。音箱收到“非播放”状态后退出律动灯效。

### 3. A2DP 音频状态滞后

`dumpsys bluetooth_manager`：

```text
mA2dpState: 11        // BluetoothA2dp.STATE_NOT_PLAYING
```

预期播放中应为 `10`（`STATE_PLAYING`）。`MSG_SET_A2DP_AUDIO_STATE(10)` 回调晚到或未到达。

### 4. 驱动判定逻辑缺陷

反汇编 `/system/app/Bluetooth/oat/arm64/Bluetooth.vdex`，方法：

```text
com.android.bluetooth.avrcp.Avrcp_ext.updateCurrentMediaState(BluetoothDevice)
```

原逻辑等价于：

```java
isPlaying = (mA2dpState == STATE_PLAYING /*10*/)
         && (getBluetoothPlayState(mPlaybackState) == PLAYING
             || mAudioManager.isMusicActive());
```

即：**即使 MediaSession 已是 PLAYING，只要 A2DP 音频状态尚未切到 STATE_PLAYING，仍判定为“未在播放”**。播放开始时存在状态竞态窗口，`PAUSED` 被发给音箱，导致灯灭；停止播放后状态再次变化，灯恢复默认。

补偿分支 `processRegisterNotification()` 中的 `force set currPlayState = PLAYSTATUS_PLAYING` 同样依赖 `isMusicActive()` 且要求 A2DP 状态不在 PLAYING，无法稳定覆盖该窗口。

## 修复策略

以 MediaSession 播放状态为准：当 `getBluetoothPlayState() == PLAYING` 时直接置 `isPlaying = true`，不再被 `mA2dpState` 否决；保留原有“A2DP 正在播放 + 音乐活跃”的兜底分支用于车机场景。

二进制层面最小改动（vdex 偏移 `0x18BE1E`，8 字节）：

```text
原：e3 19 d4 00 33 a9 05 00
    iget-quick v9, v1, offset@212
    if-ne v9, v10, +5

新：12 19 28 03 00 00 00 00
    const/4 v9, #+1
    goto +3
    nop
    nop
```

效果：进入 `playState == PLAYING` 分支后直接认定播放中，跳到 `move v0, v9`。验证方式见 `VERIFICATION.md`。
