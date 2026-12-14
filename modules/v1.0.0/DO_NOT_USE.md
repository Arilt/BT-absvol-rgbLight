# DO NOT USE — v1.0.0 二进制补丁

`Bluetooth.vdex.patched.BROKEN` 与基于它生成的 Magisk 模块均不可使用。

在 `SERIAL01`（Android 9 / Mi Note 3）上应用后，`com.android.bluetooth` 的 JIT 线程触发：

```text
signal 11 (SIGSEGV), fault addr 0x0
#00 art::HInstructionBuilder::LoadNullCheckedLocal
#01 art::HInstructionBuilder::BuildInvoke
... mapping: /system/app/Bluetooth/oat/arm64/Bluetooth.vdex
```

结果是蓝牙每 3 秒 CRASH/RESTART 循环。已回滚到原始 vdex 并验证稳定。

- 不要再运行 `scripts/apply_fix.sh`（已硬禁用）。
- 不要刷入 `bluetooth-avrcp-playstate-fix-v1.0.0-magisk-DO-NOT-USE.zip`。
- 如已刷入，执行 `scripts/rollback.sh` 或按 `docs/RESTORE_GUIDE.md` 恢复。
- 详细分析见 `MANIFEST.md` 与 `docs/ROOT_CAUSE_ANALYSIS.md`。
