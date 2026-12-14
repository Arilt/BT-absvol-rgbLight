# 修复包 v1.0.0 — 已作废，禁止使用

> 状态：**BROKEN / DO NOT USE**。该补丁已在 `SERIAL01` 上导致 `com.android.bluetooth` 无限 CRASH 重启，已回滚。保留文件仅用于审计。

- 目标文件：`/system/app/Bluetooth/oat/arm64/Bluetooth.vdex`
- 原始（安全）SHA-256：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`
- 失效补丁 SHA-256：`660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7`
- ODEX 未改动，SHA-256：`661542189e349c9acd3445573f08bea1f024be853022844e1e2a039dec51963b`

## 二进制改动（失败尝试）

单处 8 字节，位于 vdex 文件偏移 `0x18BE1E`：

```text
原：e3 19 d4 00 33 a9 05 00
新：12 19 28 03 00 00 00 00
```

对应 `Avrcp_ext.updateCurrentMediaState()` 中 `playState == PLAYING` 分支：
试图不再用 `mA2dpState == STATE_PLAYING` 否决，直接认定播放中。

## 为何失效

- `oatdump` 只能静态解析字节码，不能证明 JIT 编译安全；补丁后的控制流使寄存器类型/定义不一致。
- 实际运行时 ART JIT 线程崩溃：
  `signal 11 (SIGSEGV), fault addr 0x0`，
  栈顶 `art::HInstructionBuilder::LoadNullCheckedLocal`，
  进程 `com.android.bluetooth`，映射文件为 `Bluetooth.vdex`。
- 手机日志显示 `Disabled due to CRASH` / `Enabled due to RESTARTED` 每 3 秒循环一次。
- 已用 `scripts/rollback.sh` 恢复原始 vdex，重启后 `Bluetooth crashed 0 times`，蓝牙保持 `state: ON`。

## 审计文件

- `work/Bluetooth.vdex.orig`：原始安全版本
- `work/Bluetooth.vdex.patched.BROKEN`：失效补丁版本
- `work/Bluetooth.odex`、`work/classes.dex.orig`：分析用文件
- `bluetooth-avrcp-playstate-fix-v1.0.0-magisk-DO-NOT-USE.zip`：基于失效补丁生成，禁止刷入
- `sha256.txt`：上述文件校验值

`scripts/apply_fix.sh` 已加硬禁用保护，执行会直接退出；`scripts/verify_fix.sh` 检测到失效哈希会输出 `state=BROKEN_PATCH_DO_NOT_USE`。
