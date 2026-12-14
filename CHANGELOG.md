# CHANGELOG

## v1.0.1 — 2026-12-14（已应用修复）

### Changed

- 按用户确认优先采用方式 2：直接替换重编译后的 `Bluetooth.vdex`（8 字节补丁）。
- 应用前校验原始 SHA-256 一致，写回后校验 patched SHA-256 一致，手机已重启。
- 重启后验证：蓝牙服务正常；播放时 `Avrcp_ext` 上报 `isPlaying=true` / `newPlayStatus:1`，停止后回落至 `false` / `2`。
- `README.md` 与 `docs/VERIFICATION.md` 更新为已应用状态及实测结果。

## v1.0.0 — 2026-12-14（修复前基线）

### Added

- 新增 `docs/ROOT_CAUSE_ANALYSIS.md`：记录 AVRCP 播放状态判定缺陷的完整证据链与字节码补丁位置。
- 新增 `docs/VERIFICATION.md`：修复后验证清单与回滚触发条件。
- 新增 `docs/RESTORE_GUIDE.md`：蓝牙系统文件、配对数据、设置的恢复步骤。
- 新增 `patches/v1.0.0/avrcp_light_fix.patch`：源码级修复补丁。
- 新增 `modules/v1.0.0/work/`：原始与 patched `Bluetooth.vdex`、`Bluetooth.odex`，便于审计。
- 新增 `modules/v1.0.0/sha256.txt`：补丁相关文件校验值。
- 新增 `scripts/`：修复应用、回滚、只读验证脚本。
- 新增 `backup/SERIAL01/20261214-085058/`：修复前完整蓝牙备份，含 SHA-256 清单与 MANIFEST。

### Changed

- 重写 `README.md`，补齐目录结构、当前状态、应用与回滚流程。
- 补充修复前蓝牙版本信息：`com.android.bluetooth` versionCode=28 / versionName=9，Android 9（PKQ1.181007.001），及相关原生库与原始 vdex 哈希。

### 修复方式

- 方式 1（备选）：`modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk.zip`，Magisk 模块覆盖 `Bluetooth.vdex`，可禁用模块回滚。
- 方式 2（优先）：源码补丁 + 直接替换已验证的 patched `Bluetooth.vdex`。当前环境无完整源码与构建工具链，导出的 dex 为 cdex，无法重打包 APK；故采用直接替换重编译字节码的方式，写回脚本带哈希校验与自动回滚。

### Notes

- 原始 `Bluetooth.vdex` SHA-256：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`
- Patched `Bluetooth.vdex` SHA-256：`660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7`
- 二进制修改：`Bluetooth.vdex` 偏移 `0x18BE1E` 的 8 字节，使 `PLAYING` 分支不再被 A2DP 状态否决。
- **未对手机执行修复**，等待用户确认。
