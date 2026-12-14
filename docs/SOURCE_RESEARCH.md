# Hook 环境评估与源码检索（2026-12-14）

## 1. 设备 Hook 可行性：具备条件

只读检查 `SERIAL01` 的结果：

| 项目 | 结果 |
| --- | --- |
| Root | `su -c id` 返回 `uid=0` |
| Magisk | `30.6:MAGISK:R`，Zygisk `zygisk=1` |
| LSPosed 模块 | `/data/adb/modules/zygisk_lsposed`，`v2.2.0 (7854)`，无 `disable` 文件，已启用 |
| LSPosed 守护 | `lspd`（pid 1363）、`zygiskd64`、`zygiskd32` 均在跑 |
| LSPosed 日志 | `LSPosedService version 2.2.0 (7854)`、`system server context dispatched`、`binder received` |
| Denylist | 空，未把 `com.android.bluetooth` 列入隐藏列表 |
| SELinux | `Enforcing`（LSPosed 的 sepolicy.rule 已随模块加载） |
| 架构 | `arm64-v8a` |
| 调试属性 | `ro.debuggable=0`、`ro.build.type=user`（不影响 Zygisk-LSPosed） |
| 网络 | 设备可 ping 通公网，后续可下载 Frida server |
| Frida | **未安装**，无 frida-server 进程或文件；可后期推送 arm64 server |
| LSPosed 管理器 | **未安装为 App**，但模块目录自带 `manager.apk`（约 7 MB），可用 root `pm install` 安装后配置作用域 |

结论：这台手机**可以走 LSPosed 运行时 Hook**。LSPosed 已注入 `system_server`，只需安装模块自带管理器并把 `com.android.bluetooth` 加入作用域。Frida 也可行，但需要额外下载并运行 frida-server，且目前未验证。

### Hook 目标进程

崩溃 tombstone 显示目标进程是 `com.android.bluetooth`，对应：

```text
/system/app/Bluetooth/Bluetooth.apk        (com.android.bluetooth, versionName=9)
/system/app/MiuiBluetooth/MiuiBluetooth.apk (com.xiaomi.bluetooth，另一个包)
```

应 Hook `com.android.bluetooth`，即包含 `Avrcp_ext` 的 APK。

### 最小 Hook 思路

源码显示 `mA2dpState` 只在这里被赋值：

```java
case MSG_SET_A2DP_AUDIO_STATE: {          // MSG_SET_A2DP_AUDIO_STATE = 18
    mA2dpState = msg.arg1;
    ...
    updateCurrentMediaState((BluetoothDevice) msg.obj);
}
```

而缺陷判断是：

```java
if (getBluetoothPlayState(mCurrentPlayerState) == PLAYSTATUS_PLAYING
        && mA2dpState == BluetoothA2dp.STATE_PLAYING) {
    isPlaying = true;
} else {
    isPlaying = (mA2dpState == BluetoothA2dp.STATE_PLAYING) && mAudioManager.isMusicActive();
}
```

建议的**最小改动 Hook**：

1. Hook `com.android.bluetooth.avrcp.Avrcp_ext$AvrcpMessageHandler.handleMessage(Message)`；
2. 当 `msg.what == 18`（`MSG_SET_A2DP_AUDIO_STATE`）且当前媒体会话状态为 `PlaybackState.STATE_PLAYING` 时，在调用原方法前把 `msg.arg1` 改为 `BluetoothA2dp.STATE_PLAYING`（10）；
3. 其余情况原样调用，保持真实 A2DP 状态；
4. 或者 Hook `Avrcp_ext.updateCurrentMediaState(BluetoothDevice)`，在调用原方法前仅当会话处于 PLAYING 时把私有字段 `mA2dpState` 反射置为 10。

设备 vdex 中确认存在字符串 `mA2dpState`、`mCurrentPlayerState`、`mPlaybackState`、`mAudioManagerIsPlaying`、`mMediaController`、`MSG_SET_A2DP_AUDIO_STATE`，字段名与开源实现基本一致。真正使用哪个播放状态字段需在安装管理器后用一个只读调试 Hook 确认。

这个方案不改 vdex、不触发 JIT 编译，风险显著低于 v1.0.1 的二进制补丁。

## 2. 源码检索结果

### 2.1 高通 AVRCP 扩展源码（与设备代码高度一致）

最关键的源码路径来自 Qualcomm 开源蓝牙扩展：

```text
vendor/qcom/opensource/commonsys/bluetooth_ext/
  packages_apps_bluetooth_ext/src/avrcp/Avrcp_ext.java
```

可用镜像：

1. **Android 9 / pie（最贴近本机）**
   - Repo: `aosp-caf-upstream/platform_vendor_qcom-opensource_bluetooth_ext`
   - Branch: `pie`
   - Path: `packages_apps_bluetooth_ext/src/avrcp/Avrcp_ext.java`
   - SHA: `fe99402a9a14b4b60e26456b56f59d69e6470094`
   - Size: 264701 bytes
   - Raw: https://raw.githubusercontent.com/aosp-caf-upstream/platform_vendor_qcom-opensource_bluetooth_ext/pie/packages_apps_bluetooth_ext/src/avrcp/Avrcp_ext.java
   - Web: https://github.com/aosp-caf-upstream/platform_vendor_qcom-opensource_bluetooth_ext/blob/pie/packages_apps_bluetooth_ext/src/avrcp/Avrcp_ext.java

2. **Android 11 / eleven**
   - Repo: `SuperiorOS-Violet/android_vendor_qcom_opensource_commonsys_bluetooth_ext`
   - Branch: `eleven`
   - Path: `packages_apps_bluetooth_ext/src/avrcp/Avrcp_ext.java`
   - SHA: `416765ec745f2c6ab60bd2bc402cf366acef9212`
   - Size: 296319 bytes
   - Raw: https://raw.githubusercontent.com/SuperiorOS-Violet/android_vendor_qcom_opensource_commonsys_bluetooth_ext/eleven/packages_apps_bluetooth_ext/src/avrcp/Avrcp_ext.java

3. 另一个镜像：`Project-LegionOS-old/vendor_qcom_opensource_commonsys_bluetooth_ext`

`pie` 分支源码中的日志字符串与本机 logcat 完全一致，包括：

```text
Avrcp_ext: isMusicActive: false getBluetoothPlayState: 2
Avrcp_ext: updateCurrentMediaState: isPlaying = false
Avrcp_ext: newPlayStatus:2
```

因此它可作为本机 `Avrcp_ext` 的高可信参考实现。源码中的缺陷判断与本机反汇编一致：

```java
if (getBluetoothPlayState(mCurrentPlayerState) == PLAYSTATUS_PLAYING
        && (mA2dpState == BluetoothA2dp.STATE_PLAYING)) {
    isPlaying = true;
} else {
    isPlaying = (mA2dpState == BluetoothA2dp.STATE_PLAYING) && mAudioManager.isMusicActive();
}
```

### 2.2 AOSP / LineageOS 蓝牙应用

- AOSP 蓝牙应用主目录：`packages/apps/Bluetooth/src/com/android/bluetooth/`
- LineageOS 当前镜像：https://github.com/LineageOS/android_packages_modules_Bluetooth
- 这些仓库包含 AOSP 的 `Avrcp.java`、`AvrcpStateMachine.java` 等，但**不包含**厂商扩展类 `Avrcp_ext`；`Avrcp_ext` 来自上面的 Qualcomm `bluetooth_ext` 仓库。

### 2.3 蓝牙 SIG 规范

- AVRCP 1.6.3（当前 adopted）：https://www.bluetooth.com/specifications/specs/a-v-remote-control-profile1-6-3
- AVRCP 1.6.3 PDF：https://files.bluetooth.com/wp-content/uploads/dlm_uploads/2024/10/AVRCP_v1.6.3.pdf
- AVRCP 1.6.2：https://bluetooth.com/specifications/specs/a-v-remote-control-profile-1-6-2/
- AVRCP 1.6（withdrawn）：https://www.bluetooth.com/specifications/specs/a-v-remote-control-profile-1-6/

源码中的映射与 AVRCP Playback Status 约定一致：

```text
PLAYSTATUS_PLAYING = 1
PLAYSTATUS_PAUSED  = 2
PLAYSTATUS_STOPPED = 0
```

本机 `newPlayStatus:2` 对应 PAUSED，正是音箱退出律动的直接原因。

### 2.4 未找到的内容

- 未找到与 `PKQ1.181007.001` 完全对应的小米公开完整源码仓库；GitHub 仓库搜索无结果。
- 未找到 MIUI  fork 的 `Avrcp_ext.java` 公开仓库；本机实现应视为“Qualcomm pie 源码 + 小米定制”。
- 因此**不能保证**开源 `pie` 源码与本机逐行一致；最终仍需以本机 logcat/反射调试为准。

## 3. 建议下一步

1. 用 root 安装模块自带的 `manager.apk`（设备路径 `/data/adb/modules/zygisk_lsposed/manager.apk`）：
   ```bash
   adb -s SERIAL01 shell 'su -c "cp /data/adb/modules/zygisk_lsposed/manager.apk /data/local/tmp/lsposed-manager.apk"'
   adb -s SERIAL01 shell 'su -c "pm install -r /data/local/tmp/lsposed-manager.apk"'
   ```
2. 在 LSPosed 管理器中启用目标作用域：`com.android.bluetooth`。
3. 编写一个只记录日志的调试 Hook，确认：
   - `handleMessage` 中 `MSG_SET_A2DP_AUDIO_STATE` 的 `msg.what` 是否仍为 18；
   - `updateCurrentMediaState` 使用的播放状态字段是 `mCurrentPlayerState` 还是 `mPlaybackState`；
   - 播放时 `msg.arg1` 是否确实为 11（`STATE_NOT_PLAYING`）。
4. 确认后再启用“播放时把 A2DP 状态修正为 10”的最小 Hook，做至少 10 分钟 JIT/状态压力测试。
5. 通过后再连接物理音箱验证灯光律动与停止恢复。

在此之前，手机保持 v1.0.3 的回滚稳定状态，不再刷入任何 vdex 补丁。
