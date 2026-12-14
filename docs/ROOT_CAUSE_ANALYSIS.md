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

## 修复策略（理论）

以 MediaSession 播放状态为准：当 `getBluetoothPlayState() == PLAYING` 时直接置 `isPlaying = true`，不再被 `mA2dpState` 否决；保留原有“A2DP 正在播放 + 音乐活跃”的兜底分支用于车机场景。源码补丁见 `patches/v1.0.0/avrcp_light_fix.patch`。

## 二进制补丁实验失败（v1.0.1）

由于缺少完整源码与构建工具链，曾尝试在 vdex 偏移 `0x18BE1E` 做 8 字节改动：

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

`oatdump` 静态解析显示新字节码为 `const/4 v9,#1` → `goto +3` → `nop` → `nop`，看似可解析，但**该改动是错误的**：跳转目标落在原 else 分支的 `iget-quick` 上，刚写入的 `v9=1` 随即被 `mA2dpState` 覆盖，且寄存器定义/类型在 JIT 优化路径中不一致。

### 实际崩溃证据

```text
pid: ..., tid: ..., name: Jit thread pool  >>> com.android.bluetooth <<<
signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x0
Cause: null pointer dereference
#00 art::HInstructionBuilder::LoadNullCheckedLocal
#01 art::HInstructionBuilder::BuildInvoke
...
mapping: /system/app/Bluetooth/oat/arm64/Bluetooth.vdex
```

`dumpsys bluetooth_manager` 的 Enable log 显示：

```text
Disabled due to CRASH by android
Enabled  due to RESTARTED by android
```

间隔约 3 秒循环。

### 结论

- 静态 `oatdump` 通过 ≠ JIT 编译安全；必须通过真机长时间 JIT 压力测试。
- v1.0.1 的播放状态日志来自崩溃前的解释器执行，不能作为修复成功证据。
- 已回滚原始 vdex，蓝牙稳定。后续只考虑源码完整编译或运行时 Hook，不再使用手工二进制补丁。
