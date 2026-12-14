# 方案：重写蓝牙音量曲线，让任意手机音量下 PCM 电平都足够点亮律动

日期：2026-12-14
设备：`SERIAL01`（Mi Note 3 / jason，Android 9 / `PKQ1.181007.001`，MIUI）
音箱：`KUANGXIANG K3`（`AA:BB:CC:DD:EE:FF`）
前提：不改音箱、不改蓝牙协议栈

## 1. 要解决什么

用户诉求：**手机媒体音量随便调，音箱律动灯都正常**。

此前结论（见 `VOLUME_ROOT_CAUSE.md`）是"媒体音量过低导致 PCM 幅度不足 → 灯灭"，
规避方式是"手机音量开到 15、用音箱侧调小"。这不算解决，因为手机音量被锁死。

## 2. 为什么"启用绝对音量"这条路走不通

理想方案是让手机把满幅 PCM 发给音箱、由 AVRCP 绝对音量控制响度（其它设备正是这样）。
实测证明本机走不通，两道闸门都关着：

**闸门一：音箱未在 SDP 申报绝对音量**

```text
btif_rc_handler: event: BTA_AV_RC_FEAT_EVT
Avrcp_ext: MSG_GET_RC_FEATURES: address=AA:BB:CC:DD:EE:FF, features=1
Avrcp_ext: update audio manager for abs vol state = false
```

`features=1` 只有 `CATEGORY_1`，不含 `BTRC_FEAT_ABSOLUTE_VOLUME(0x02)`。
运行时读取 `deviceFeatures[0]`：

```text
mFeatures=1 (0x1)  ABS_VOL(0x02)=false
isAbsoluteVolumeSupportingDevice=false
mInitialRemoteVolume=-1  mRemoteVolume=-1
```

**闸门二：native 层独立拦截**

在 Java 层把判定强行翻成 `true` 后再调音量，native 仍然拒绝下发：

```text
Avrcp_ext: MSG_SET_ABSOLUTE_VOLUME
BluetoothAvrcpServiceJni: setVolumeNative: volume: 60
bt_btif: set_volume_sho_mcast: Abs Vol not supported: 0x3c
Avrcp_ext: setVolumeNative failed
```

`set_volume_sho_mcast` 位于 `libbluetooth_qti.so`（已确认被 `com.android.bluetooth` 加载），
它检查的是 native 侧 `p_scb->peer_features`，与 Java 层字段无关。

因此这条路的代价是 patch native 内存，且**前提是音箱真的响应 0x54**——
而音箱连申报都没做。风险高、成功率未知，已放弃。

> ⚠️ 实验中途 `avrcpSupportsAbsoluteVolume(true)` 会让 AudioService 改为"音量走 AVRCP、
> 不再衰减 PCM"，但 native 又发不出去，结果音量命令被丢弃、PCM 满幅，
> 表现为"音量条失效、一直最大声"。已用 `--revert` 完整复位，未留残留。

## 3. 真正根因：音量曲线太陡

手机把"音量档位"换算成 PCM 衰减，用的是音频策略里的音量曲线。
`getStreamVolumeDb(STREAM_MUSIC, index, BT_A2DP)` 实测值，与此前真机听感完全吻合：

| 档位 | 原增益 | 观察 |
| --- | --- | --- |
| 4 | -42.0 dB | 灯灭 |
| 8（默认） | -26.5 dB | **灯灭** |
| 12 | -11.1 dB | 灯亮 |
| 15 | 0 dB | 灯亮 |

**音箱灯亮不亮，取决于送进去的 PCM 电平**；而手机第 8 档就把电平压到 -26.5 dB（4.7% 幅度），
音箱的灯效检测自然无从触发。

## 4. 关键发现：A2DP 落在 HEADSET 类别，不是 EXT_MEDIA

`/vendor/etc/audio_policy_volumes.xml` 里，蓝牙看似有专属的
`DEVICE_CATEGORY_EXT_MEDIA` 条目不假，但实测证明它不生效：

```text
getStreamVolumeDb(3, 8, 8=BT_A2DP)   = -26.49 dB
getStreamVolumeDb(3, 8, 4=HEADSET)   = -26.49 dB   ← 完全相等
getStreamVolumeDb(3, 8, 2=SPEAKER)   = -17.15 dB
```

按 `HEADSET` 曲线（`1,-7150 26,-4200 73,-1500 100,0`）插值，第 8 档正好是 -26.3 dB，与实测吻合。
这与 AOSP 的 `AudioPolicyManager::getDeviceCategory()` 行为一致——
`AUDIO_DEVICE_OUT_BLUETOOTH_A2DP` 归入 `DEVICE_CATEGORY_HEADSET`。

所以**只改 `EXT_MEDIA` 毫无效果**（已实测确认：改完 dB 一位都没变），必须改 `HEADSET`。

## 5. 采用的改法（⚠️ 已于 v1.2.2 撤回，见 CHANGELOG）

只替换 `AUDIO_STREAM_MUSIC` + `DEVICE_CATEGORY_HEADSET`（以及同值的 `EXT_MEDIA`）一条曲线：

```xml
<volume stream="AUDIO_STREAM_MUSIC" deviceCategory="DEVICE_CATEGORY_HEADSET">
    <point>1,-900</point>
    <point>100,0</point>
</volume>
```

首点取 `-900 mB` 是**实测倒推**的结果，不是随手拍的：

- 第 1 档曾用 `-2000`，实测 **-18.85 dB，灯不亮**（用户现场确认）
- 旧原厂曲线第 12 档 **-11.1 dB，灯亮**
- ⇒ 灯的门槛落在 **-19 ~ -11 dB** 之间，第 1 档必须高于它
- 取 `-900 mB` 后第 1 档实测 **-8.55 dB**，比已知能亮的 -11.1 dB 高 2.55 dB

改后实测（`getStreamVolumeDb(3, idx, 8)`）：

| 档位 | 原厂增益 | v1.2.0（-2000） | v1.2.1（-900） |
| --- | --- | --- | --- |
| 1 | -65.6 dB | -19.0 dB（灯灭） | **-8.55 dB** |
| 4 | -42.0 dB | -14.9 dB | -6.73 dB |
| 8 | -26.5 dB | -9.5 dB | -4.27 dB |
| 12 | -11.1 dB | -4.0 dB | -1.82 dB |
| 15 | 0 dB | 0 dB | 0 dB |

代价是动态范围从 20 dB 收窄到 **8.55 dB**：手机音量键 1→15 全程只差 8.5 dB，
响度主要靠音箱自己的旋钮调。这是"任意档位灯都亮"的必然取舍——
灯的门槛是固定的，要所有档位都在门槛之上，整条曲线就只能在门槛与 0 dB 之间。

配置在 `/vendor/etc/audio_policy_volumes.xml`，改完需重启 `audioserver`。
曲线由 `scripts/audio/make_bt_curve.py --atten-mb <值>` 生成，便于微调。

## 6. 副作用与边界

1. **有线耳机同样受影响**——因为 A2DP 与有线耳机共用 `DEVICE_CATEGORY_HEADSET`。
   低档位会比以前响，且可用动态范围同样收窄到 8.55 dB。扬声器、通话音量
   （`AUDIO_STREAM_BLUETOOTH_SCO` 等）不受影响，已实测 `speaker idx5 = -26.70 dB` 保持原值。
2. **最小音量明显变响**：第 1 档从 -65.6 dB 抬到 -8.55 dB，几乎等于满幅。
   响度请用音箱侧旋钮控制，手机侧只当"开关"用。
3. 若仍有个别档位点不亮（曲目本身动态小、音箱旋钮更小时可能发生），
   把首点继续抬高：`python scripts/audio/make_bt_curve.py --atten-mb -600`，
   第 1 档将变为 -5.7 dB。
4. 若希望"只影响蓝牙、不影响有线耳机"，需要做按设备类型分流的运行时 Hook，
   属于进阶方案，本次未做。

## 7. 应用与回滚

```bash
# 临时生效（bind mount，重启失效）——用于验证
bash scripts/audio/apply_volume_curve.sh SERIAL01

# 持久化（Magisk 模块，重启仍生效）
bash scripts/audio/install_module.sh SERIAL01

# 一键回滚
bash scripts/audio/rollback.sh SERIAL01
```

原始文件另存于 `assets/audio/audio_policy_volumes.stock.xml`
（sha256 `0bf36573…871b19fe`），与设备备份一致。

## 8. GitHub 现有模块调研

| 项目 | 作用 | 是否适用 |
| --- | --- | --- |
| [catemiko/NoAbsVol](https://github.com/catemiko/NoAbsVol) | Hook 蓝牙栈 `deviceConnected(…, boolean absoluteVolume)`，**关闭**绝对音量 | 方向相反，不适用 |
| [Angelysss/Volumelimiter](https://github.com/Angelysss/Volumelimiter) | LSPosed 模块，限制最大音量 | 是"限幅"，不解决低档位电平过低 |
| [briclyaz/NLSound](https://github.com/briclyaz/nlsound) | 系统级音频增强，含"取消 Absolute Volume" | 方向相反 |

**没有找到"强制开启绝对音量"的现成模块**。原因也清楚：绝对音量必须由对端（音箱）在 SDP 声明，
手机单方面强开会在 native 层被拒（本文第 2 节的证据），模块作者无法绕过这个前提。

`NoAbsVol` 的做法反过来印证了本文思路的正确性：它承认"A2DP 音量最终由音频框架按曲线衰减"，
所以改曲线是对症的。

## 9. 复现命令

```bash
# 看某档位实际送出的电平
# （经 Frida 调 AudioManager.getStreamVolumeDb(3, index, 8)）

# 直接看曲线是否已生效（AudioPolicyManager 已解析的值，最权威）
adb -s SERIAL01 shell 'dumpsys media.audio_policy | sed -n "/AUDIO_STREAM_MUSIC (03)/,/ALARM/p"'

# 不重启也能看到"当前实际施加"的每路流增益
adb -s SERIAL01 shell 'dumpsys media.audio_flinger | grep -m3 "Stream volumes in dB"'

# 重新生成一条曲线（首点 -900 mB）
python scripts/audio/make_bt_curve.py --atten-mb -900
# 期望 2（HEADSET + EXT_MEDIA 两条）
```
