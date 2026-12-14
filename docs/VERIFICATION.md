# 修复验证清单

## 修复前基线

- `Avrcp_ext: updateCurrentMediaState: isPlaying = false`
- `Avrcp_ext: newPlayStatus:2`
- `mA2dpState: 11`（`STATE_NOT_PLAYING`）
- 播放中 RGB 灯熄灭，停止后恢复默认灯效。

## 修复后必须满足

1. 补丁文件已备份：
   - `backup/SERIAL01/20261214-085058/system_bluetooth.tar.gz` 校验通过。
2. 手机上原始 vdex 哈希与备份一致（修复前）：
   ```sh
   su -c 'sha256sum /system/app/Bluetooth/oat/arm64/Bluetooth.vdex'
   ```
3. 补丁已写入：
   ```sh
   su -c 'sha256sum /system/app/Bluetooth/oat/arm64/Bluetooth.vdex'
   ```
   应与 `modules/v1.0.0/sha256.txt` 中的 patched 值一致。
4. 手机重启后蓝牙服务正常：
   ```sh
   adb -s SERIAL01 shell 'dumpsys bluetooth_manager | head -20'
   ```
   应能看到 `Bluetooth Status enabled: true`、profile 列表正常，无 `Process com.android.bluetooth has died`。
5. 播放音乐（经蓝牙音箱）并抓取日志：
   ```sh
   adb -s SERIAL01 logcat -b all -v time | grep -i Avrcp_ext
   ```
   期望在播放中看到：
   ```text
   updateCurrentMediaState: isPlaying = true
   newPlayStatus:1
   ```
   停止播放后应回到 `isPlaying = false` / `newPlayStatus:2` 或 STOPPED。
6. 观察音箱灯光：播放中进入音乐律动；停止后恢复默认灯效。

## 回滚触发条件

出现以下任一情况，立即执行 `RESTORE_GUIDE.md`：

- 蓝牙进程反复崩溃或无法开启；
- 音箱无法连接/无法播放；
- 播放状态仍为 `PAUSED` 且灯仍熄灭；
- 系统出现异常重启或卡在开机动画。
