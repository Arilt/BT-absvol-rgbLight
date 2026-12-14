# 修复包 v1.0.0

- 目标文件：`/system/app/Bluetooth/oat/arm64/Bluetooth.vdex`
- 原始 SHA-256：`95fdc6f918631fc28645e4a7755b07a2cb8745b3239f15d953db73354e1b0dd2`
- Patched SHA-256：`660bef72aacd8c4316466b0e4d10c25b78fef358cc845fab2dbc070a7d2169a7`
- ODEX 未改动，SHA-256：`661542189e349c9acd3445573f08bea1f024be853022844e1e2a039dec51963b`

## 二进制改动

单处 8 字节，位于 vdex 文件偏移 `0x18BE1E`：

```text
原：e3 19 d4 00 33 a9 05 00
新：12 19 28 03 00 00 00 00
```

对应 `Avrcp_ext.updateCurrentMediaState()` 中 `playState == PLAYING` 分支：
不再用 `mA2dpState == STATE_PLAYING` 否决，直接认定播放中。

## 审计与验证

- 已在设备端用 `oatdump` 验证 patched vdex 可被 ART 正确解析，新字节码显示为：
  `const/4 v9, #+1` → `goto +3` → `nop` → `nop`。
- `work/` 保留原始与 patched 文件，便于 diff 与复核。
- `sha256.txt` 为三个文件的校验值。
- 应用前会再次核对手机上目标文件的原始哈希；应用后核对 patched 哈希，不一致自动回滚。
