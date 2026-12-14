# 修复验证清单

## 修复前基线

- `Avrcp_ext: updateCurrentMediaState: isPlaying = false`
- `Avrcp_ext: newPlayStatus:2`
- `mA2dpState: 11`（`STATE_NOT_PLAYING`）
- 播放中 RGB 灯熄灭，停止后恢复默认灯效。

## 当前合格状态（回滚后）

1. `Bluetooth.vdex` 必须是原始安全版本：
   ```sh
   adb -s SERIAL01 shell 'su -c "sha256sum /system/app/Bluetooth/oat/arm64/Bluetooth.vdex"'
   ```
   期望：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`
2. 蓝牙服务稳定：
   ```sh
   adb -s SERIAL01 shell 'dumpsys bluetooth_manager | head -15'
   ```
   期望：`enabled: true`、`state: ON`、`Bluetooth crashed 0 times`，Enable log 不再出现 `Disabled due to CRASH`。
3. 如出现失效补丁哈希 `660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7`，立即执行 `scripts/rollback.sh`。

## 回滚实测结果（2026-12-14 09:20 GMT+8，v1.0.3）

- 回滚前失效补丁 SHA-256：`660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7`
- 回滚后 `Bluetooth.vdex` SHA-256：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`，与备份一致。
- 手机重启后：`enabled: true`、`state: ON`、`Bluetooth crashed 0 times`。
- 连续观察 44 秒：`state: ON` 未变化，Enable log 只有 `Enabled due to SYSTEM_BOOT`，无 CRASH/RESTART 循环。
- 新产生的 tombstone 属于 `com.miui.face`，与蓝牙无关。
- 结论：蓝牙已恢复稳定；灯光律动问题仍需安全方案后重新验证。

## 后续修复方案的最低验收条件

1. 不再使用 v1.0.0 的 8 字节手工补丁；`scripts/apply_fix.sh` 已硬禁用。
2. 新方案必须在真机上完成至少 10 分钟 JIT 压力测试（反复播放/停止、切换应用），确认无 tombstone。
3. 播放中日志应稳定出现 `isPlaying = true` / `newPlayStatus:1`，停止后回落 `false` / `2`。
4. 物理音箱灯光：播放中进入律动，停止后恢复默认，且蓝牙不重启。

## 回滚触发条件

出现以下任一情况，立即执行 `RESTORE_GUIDE.md`：

- 蓝牙进程反复崩溃或无法开启；
- 音箱无法连接/无法播放；
- 播放状态仍为 `PAUSED` 且灯仍熄灭；
- 系统出现异常重启或卡在开机动画。
