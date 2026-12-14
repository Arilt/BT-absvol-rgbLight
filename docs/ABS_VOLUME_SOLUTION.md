# 方案：让 AVRCP 绝对音量真正生效（已验证，运行时生效 → v1.4.0 已持久化）

日期：2026-12-14
状态：**运行时验证通过**（用户现场确认：手机音量键可直接调音箱、律动灯正常）；**v1.4.0 已用 Magisk + LSPosed 持久化**（见 `PERSISTENCE_SOLUTION.md`）
设备：小米 Note 3（`SERIAL01`），Android 9 / MIUI，KUANGXIANG K3 音箱（`AA:BB:CC:DD:EE:FF`）

## 1. 要解决的问题

1. 手机音量调低时律动灯熄灭（PCM 幅度低于音箱检测门槛）
2. 每次播放，音箱自身音量被顶到最大（16），手动调低无效

第 1 条此前试过"改手机音量曲线"，但那只是把 PCM 抬到近满幅，导致最小音量也极响，且第 1 档仍点不亮，已撤回（见 `VOLUME_CURVE_SOLUTION.md`）。

真正的解法只有一个：**让衰减发生在音箱侧**（AVRCP 绝对音量）——PCM 保持满幅（灯常亮），手机音量键改的是音箱功放。

## 2. 排除掉的路径

| 路径 | 结论 | 依据 |
| --- | --- | --- |
| HFP `+VGS`（免提音量） | ❌ 音箱不响应 | 先把 HFP 优先级从 `PRIORITY_OFF` 打开并连上，`HeadsetNativeInterface.setVolume(dev,8/2,…)` 返回 `true`（指令已发），但音箱显示始终 16、也不回传新值 |
| Java 层强开 `isAbsoluteVolumeSupportingDevice` | ❌ native 仍拒绝 | `E/bt_btif: set_volume_sho_mcast: Abs Vol not supported: 0x3c` → `Failed set_volume, status: 6` |
| 改手机音量曲线 | ❌ 已撤回 | 见上 |

另外实测确认：播放瞬间手机**不会**向音箱下发任何音量命令（对 `BluetoothA2dp` / `A2dpService` / `Avrcp_ext` / `Headset*` 的 `*olume*` 方法挂 hook，播放全程 0 次命中）。所以"音箱变 16"是音箱在等绝对音量同步、等不到就取默认最大值。

## 3. 定位过程（native 无符号，纯按行为找）

1. **抓日志调用栈**：该分支通过 `__android_log_buf_write` 输出 `set_volume_sho_mcast: Abs Vol not supported: 0x3c`。
   hook 这个导出函数、按文本过滤，拿到调用栈：
   ```
   __android_log_print+0xa4
   LogMsg+0x12c                       (libbluetooth_qti.so)
   _ZL10set_volumehP10RawAddress+0x658
   ```
   → 目标函数在模块偏移 `0xfbc0c`。
2. **反汇编**（`Instruction.parse` 逐条走），找到判断：
   ```
   +fc1c0  madd  x8, x22, x9, x8     ; x8 = &rcb[i]（结构步长 0x1640）
   +fc1c4  ldrh  w9, [x8, #4]        ; w9 = rcb[i].peer_features
   +fc1d0  mov   w10, #0x201         ; 掩码 bit0 | bit9
   +fc1d4  bics  wzr, w10, w9        ; 若 (0x201 & ~features) != 0 …
   +fc1dc  b.ne  #错误分支            ; …就跳去打印 Abs Vol not supported
   ```
   即：**必须同时具备 bit0 与 bit9（0x201）**，否则认为对端不支持绝对音量。
   实测该设备的 `peer_features = 75 (0x4B)`，缺 bit9。

## 4. 修复

运行时（Frida，`scripts/frida/native_absvol_patch.py`）：

1. native：在 `+fc1c4` 挂 hook，进入时把 `[x8+4]` 与 `0x201`：
   ```
   peer_features 75 → 587 (0x24B)
   ```
   随后原 `ldrh` 读到新值 → `bics` 结果为 0 → 走"支持绝对音量"分支。
2. Java：`Avrcp_ext.deviceFeatures[i].mFeatures |= 0x02`、
   `isAbsoluteVolumeSupportingDevice = true`，
   并 `mAudioManager.avrcpSupportsAbsoluteVolume(addr, true)` ——
   这一步让 AudioService 停止软件衰减 PCM（灯常亮），音量键改走 AVRCP。

## 5. 验证

- `setVolumeNative(68) → true`（patch 前恒为 `false`）
- 每次下发后立刻出现 `Avrcp_ext: volumeChangeRequestFromNative`（音箱回传新音量）
- **用户现场确认**：手机 8→12 时音箱音量跟着变（约 8~9 档 → 13 档）；
  且在 patch 生效期间"手机可以正常调节音量，音乐律动也正常"
- 复位（`--revert`）后 `mAvrcpAbsVolSupported=false`，行为回到原样

## 6. 现状与局限（重要）

- **仅运行时生效**：Frida 一断（或蓝牙进程重启）即恢复原状。
- **每次连接需重新施加**：`peer_features` 在 SDP 协商时写入。
- **持久化已落地（v1.4.0）**：本节的 A、B 两条路径已分别做成 Magisk 模块 `bt_absvol_persist`（native `b.ne`→NOP）与 LSPosed 模块 `io.github.arlilt.btabsvol`（Java 侧强开 + 自愈），重启后自动生效，无需再跑 Frida 脚本。详见 `docs/PERSISTENCE_SOLUTION.md`。
- 下面第 7 节的 Frida 脚本仍保留，用于演示/排障/临时开关（持久化生效期间不要叠加运行）。

## 7. 使用方式（脚本按需开启）

脚本会自己拉起设备上的 `frida-server` 并建立端口转发，无需手动准备。

```bash
# 常驻模式：一直生效，Ctrl+C 退出即失效
python scripts/frida/native_absvol_patch.py

# 限时模式：保持 60 秒后自动收尾（收尾时会把 Java 判定一并还原）
python scripts/frida/native_absvol_patch.py --hold 60

# 手动复位（等价于重启蓝牙）
python scripts/frida/native_absvol_patch.py --revert
```

常驻期间每 1.5 秒复查一次 Java 判定：蓝牙断连重连、SDP 重新协商把 `features` 写回 1 之后
会**自动重新生效**，不必重跑脚本。

> 退出时会自动 `--revert`：否则 AudioService 以为走了 AVRCP、不再衰减 PCM，
> 而 native hook 已随断开消失，音量命令会被丢弃（表现为音量键失效、一直最大声）。

## 8. 相关脚本

| 脚本 | 用途 |
| --- | --- |
| `scripts/frida/native_absvol_patch.py` | 本方案主体：native 放行 + Java 强开 + 自动调音量验证 |
| `scripts/frida/trap_absvol_log.py` | 用日志钩子抓 `Abs Vol not supported` 的调用栈（定位起点） |
| `scripts/frida/find_absvol_check.py` | 按字符串引用扫 ADRP/ADD（本轮未命中，保留备查） |
| `scripts/frida/trace_volume_senders.py` | 播放时监视有无音量下发调用（证明手机没发） |
| `scripts/frida/hfp_volume.py` | 走 HFP `+VGS` 的实验（已验证音箱不响应） |
| `scripts/frida/find_peer_features.py` | 在模块可写段里按 MAC 找 RCB 结构（侦察） |
| `scripts/persist/build_magisk_module.py` | v1.4.0：由原厂库生成打了 `b.ne→NOP` 补丁的 Magisk 模块 zip |
| `scripts/persist/build_xposed_module.py` | v1.4.0：无 Gradle 构建 LSPosed 模块 APK（aapt2 + javac + d8 + apksigner） |
| `scripts/persist/persist_ctl.py` | v1.4.0：备份 / 安装（含写 LSPosed 配置）/ 卸载还原 / 状态检查 |
