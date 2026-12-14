# 持久化方案：Magisk（native 放行）+ LSPosed（Java 强开）

日期：2026-12-14
状态：**已落地并实测通过**（重启、蓝牙进程重启、断连重连后自动生效；卸载还原亦已实测）
关联：`docs/ABS_VOLUME_SOLUTION.md`（运行时原理与定位过程）、`scripts/frida/native_absvol_patch.py`（运行时脚本版）

## 1. 结论

AVRCP 绝对音量需要**两侧同时放行**，缺一不可，因此持久化由两个模块组成：

| 侧 | 载体 | 做了什么 | 产物 |
| --- | --- | --- | --- |
| native | **Magisk 模块** `bt_absvol_persist` | 用打了 4 字节补丁的 `libbluetooth_qti.so` 覆盖挂载 `/system/lib64/libbluetooth_qti.so`：把 `peer_features(0x201)` 校验的 `b.ne` 打平成 `NOP` | `build/bt-absvol-persist-magisk-v1.4.0.zip` |
| Java | **LSPosed 模块** `io.github.arlilt.btabsvol` | 在 `com.android.bluetooth` 进程里 hook `Avrcp_ext`：`mFeatures |= 0x02`、`isAbsoluteVolumeSupportingDevice = true`、调用 `mAudioManager.avrcpSupportsAbsoluteVolume(addr, true)`；每秒复查自愈 | `build/bt-absvol-hook-v1.0.0.apk` |

- **真实系统分区没有被修改**：Magisk 只做挂载覆盖；LSPosed 只是运行时注入。卸载两个模块并重启即完全还原。
- 用户选择"先用脚本按需开"是 v1.3.0 时的决定；v1.4.0 按新要求完成了持久化。Frida 脚本保留作应急/实验手段，持久化生效期间**不需要**再跑它。

## 2. 为什么不能只做一半

- 只做 Magisk（native 放行）：Java 仍认为设备不支持绝对音量 → 不调用 `avrcpSupportsAbsoluteVolume(true)` → AudioService 继续在手机侧软件衰减 PCM（灯灭）、音量键不走 AVRCP。
- 只做 LSPosed（Java 强开）：`setVolumeNative()` 被 native 拒绝（`Abs Vol not supported`，返回 `false`），音量键失效且 PCM 被停衰减 → 一直最大声。
- 两侧都做，才等价于已现场验证过的 `scripts/frida/native_absvol_patch.py`。

## 3. A. Magisk 模块（native 侧）

### 3.1 补丁内容

原厂库 `/system/lib64/libbluetooth_qti.so`（本机 sha256 `a45482b7…fb07cb`，3827296 字节，strip 无符号）。
关键指令位于 `set_volume()`（文件偏移 `0xFC1DC`）：

| 文件偏移 | 原厂编码 | 含义 | 补丁后 |
| --- | --- | --- | --- |
| `0xFC1C0` | `0x9B0922C8` | `madd x8, x22, x9, x8`（`x8 = &rcb[i]`） | 不变 |
| `0xFC1C4` | `0x79400909` | `ldrh w9, [x8, #4]`（`peer_features`） | 不变 |
| `0xFC1D0` | `0x5280402A` | `mov w10, #0x201`（掩码 bit0\|bit9） | 不变 |
| `0xFC1D4` | `0x6A29015F` | `bics wzr, w10, w9` | 不变 |
| **`0xFC1DC`** | **`0x54000341`** | **`b.ne +0x68` → "Abs Vol not supported"** | **`0xD503201F`（NOP）** |

等价性：Frida 版在 `0xFC1C4` 把 `peer_features` 或上 `0x201`，使 `bics` 结果为 0 而不跳转；NOP 掉 `b.ne` 使分支永不发生，后续走的正是"支持绝对音量"的路径。`0xFC1D8` 的 `ldrb w8,[x8]` 不影响标志位。

> 偏移说明：该库首个 PT_LOAD 的 vaddr=`0x13000`/off=`0x0`，但 Frida 报告的 `module.base + 0xFC1DC` 与文件偏移同值（已用文件字节核对指令编码），因此补丁直接按**文件偏移**落盘，不需要做 vaddr→offset 换算。

补丁产物 sha256 = `54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16`（只改 4 字节，可复现）。

### 3.2 模块结构（模板 `magisk/bt-absvol-persist/`）

```text
bt_absvol_persist/
├── module.prop            id/name/version/versionCode/description（version 构建时由 VERSION 同步）
├── customize.sh           Magisk 安装阶段：设置属主/权限 + 提示
├── post-fs-data.sh        magic mount 之前：chown 0:0、chmod 0644、chcon u:object_r:system_file:s0
└── system/lib64/libbluetooth_qti.so   ← 构建时注入的补丁库
```

挂载后实测：`-rw-r--r-- 1 root root u:object_r:system_file:s0 3827296 … /system/lib64/libbluetooth_qti.so`，与原厂属主/权限/上下文一致。

### 3.3 构建（`scripts/persist/build_magisk_module.py`）

```bash
python scripts/persist/build_magisk_module.py \
    --stock backup/persist/libbluetooth_qti.stock.so --out build
```

三重校验：输入必须是已知原厂 sha256 → 补丁点前后 5 条指令编码必须匹配 → 输出 sha256 必须等于预期。任何一项不符直接拒绝（防止系统库版本变化后被误打补丁）。

## 4. B. LSPosed 模块（Java 侧）

源码 `xposed/bt-absvol-hook/`，旧版 Xposed API 82（LSPosed 2.2.0 的 `framework.dex` 含 `de.robv.android.xposed.*` / `IXposedHookLoadPackage` / `XC_MethodHook`，兼容）。

- 清单声明 `xposedmodule=true`、`xposedminversion=82`、`xposedscope=@array/xposed_scope`（`com.android.bluetooth`），`assets/xposed_init` 指向 `io.github.arlilt.btabsvol.AbsVolHook`。
- 作用域只勾选系统蓝牙 `com.android.bluetooth`；其它进程不加载。

### 4.1 切入点（对设备上的 `Avrcp_ext` 反射枚举后确定）

| 时机 | Hook | 行为 |
| --- | --- | --- |
| 连接建立/重连 | `XposedBridge.hookAllConstructors(Avrcp_ext)` | 构造后 0.6s 首次 `enforce`，随后每 1s 复查（主线程 Handler） |
| 系统刷新绝对音量标志 | `findAndHookMethod(Avrcp_ext, "setAbsVolumeFlag", BluetoothDevice)` 的 after | 立即 `enforce(forceNotify=true)` 并通知 AudioService |

`enforce` 逐槽位遍历 `deviceFeatures[i]`（`Avrcp_ext$DeviceDependentFeature`，`mCurrentDevice != null` 才处理），与 Frida 脚本的 JS_APPLY 一一对应：

1. `mFeatures |= 0x02`（`BTRC_FEAT_ABSOLUTE_VOLUME`）
2. `isAbsoluteVolumeSupportingDevice = true`
3. `mInitialRemoteVolume` / `mRemoteVolume` 为 `-1` 时补 `0x40`
4. `mAudioManager.avrcpSupportsAbsoluteVolume(addr, true)`（`@hide`，经 `XposedHelpers.callMethod` 反射调用，设备上实测未被 hidden API 拦截）

说明：从日志可见系统在连接早期会先调用 `setAbsVolumeFlag`（当时 `mFeatures` 还是 `0` 或 `1`），SDP 协商完成后 `mFeatures` 又被写回 `1`；watchdog 与 after-hook 会把它重新补成 `3` 并再次通知，这与 Frida 版 1.5s 复查的自愈行为一致。

### 4.2 构建（`scripts/persist/build_xposed_module.py`）

不依赖 Gradle：`aapt2 compile/link → javac(-source/-target 8, bootclasspath=android.jar) → d8 → zip 合并 classes.dex → zipalign → apksigner`。

工具链（放在仓库外任意目录，`--toolchain` 指向根目录自动识别；本机放在 `toolchain/`）：

| 组件 | 版本/来源 | 用途 |
| --- | --- | --- |
| OpenJDK | 17.0.2（华为云镜像 `repo.huaweicloud.com/openjdk/17.0.2/…windows-x64_bin.zip`） | javac / java / keytool |
| Android build-tools | 28.0.3（`dl.google.com/android/repository/build-tools_r28.0.3-windows.zip`） | aapt2 / zipalign / d8.jar / apksigner.jar |
| Android platform | android-9（`dl.google.com/android/repository/platform-28_r06.zip`） | `android.jar` |
| Xposed API | 82（阿里云 Maven 镜像 `de.robv.android.xposed:api:82`，sha256 `f48c635f…5e8e25`） | 编译期 API |

```bash
python scripts/persist/build_xposed_module.py --toolchain <工具链根目录> --out build
```

- 输入 jar 的 sha256 校验：`f48c635f1c7469fdec0e00ad2ea0b7a6b2f5b55065784a35b7ca3a84615e8e25`。
- 首次构建自动生成自签名密钥 `signing/btabsvol.p12`（PKCS12，alias `btabsvol`，口令 `android`，已被 `.gitignore` 忽略）。**同一把钥匙才能覆盖升级**；换钥匙/丢钥匙需先 `adb uninstall io.github.arlilt.btabsvol` 再装。
- 产物 `build/bt-absvol-hook-v1.0.0.apk`（约 12.7 KB），`apksigner verify` 通过，Android 9 `pm install` 成功。

## 5. 安装 / 启用自动化（`scripts/persist/persist_ctl.py`）

LSPosed 的启用状态存在 `/data/adb/lspd/config/modules_config.db`（SQLite，WAL 模式），本机原本无任何已注册模块。表结构：

- `modules(module_pkg_name, apk_path)` —— 安装我们的 APK 后 LSPosed 会自动登记一行；
- `modules_state(module_pkg_name, user_id, enabled, scope_request_blocked)` —— 需要 `enabled=1`；
- `scope(module_pkg_name, app_pkg_name, user_id)` —— 需要 `('io.github.arlilt.btabsvol','com.android.bluetooth',0)`。

`install` 子命令步骤：

1. `adb install -r` 安装 APK（拿到真实 `apk_path`）；
2. `adb push` Magisk 模块 zip → `su -c 'magisk --install-module …'`（解压到 `/data/adb/modules_update/bt_absvol_persist`，重启生效）；
3. `killall lspd`（避免并发写坏 SQLite）→ 拉取 `modules_config.db(+wal/shm)` 到 `build/lsposed_work/` → 本地 SQLite 增/改 3 张表的行 → `PRAGMA wal_checkpoint(TRUNCATE)` → 只把主库推回设备，删除设备上的 `-wal/-shm`，`chown root:root; chmod 600; chcon u:object_r:system_file:s0`；
4. `adb reboot` 等开机 → 自动跑 `status`。

也可以不用脚本，在 LSPosed 管理器里手动启用「蓝牙绝对音量持久化」并勾选「蓝牙」——效果相同。

## 6. 验证结果（2026-12-14 19:22–19:28）

### 6.1 重启后（`persist_ctl.py status`）

```text
[OK] /data/adb/modules 含 bt_absvol_persist
[OK] 挂载后的 /system/lib64/libbluetooth_qti.so sha256=54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16（期望 patched 同值）
     -rw-r--r-- 1 root root u:object_r:system_file:s0 3827296 2026-12-14 19:26 /system/lib64/libbluetooth_qti.so
[OK] APK 已安装 / modules 行 / modules_state 行(enabled=1) / scope 行(com.android.bluetooth)
[OK] lspd 进程数=1
[OK] logcat 有 BTAbsVolPersist 日志；AudioService: mAvrcpAbsVolSupported=true；A2DP Connected
== 结论: 全部通过 ==
```

### 6.2 蓝牙进程日志（重启后自动执行，未跑任何 Frida 补丁）

```text
I BTAbsVolPersist: loaded: package=com.android.bluetooth process=com.android.bluetooth
I BTAbsVolPersist: hook Avrcp_ext constructors: OK
I BTAbsVolPersist: hook setAbsVolumeFlag: OK
I BTAbsVolPersist: [setAbsVolumeFlag] slot 0 AA:BB:CC:DD:EE:FF mFeatures 0 -> 2
I BTAbsVolPersist: [setAbsVolumeFlag] slot 0 AA:BB:CC:DD:EE:FF isAbsoluteVolumeSupportingDevice false -> true
I BTAbsVolPersist: [setAbsVolumeFlag] avrcpSupportsAbsoluteVolume(AA:BB:CC:DD:EE:FF, true) OK
I BTAbsVolPersist: [watchdog] slot 0 AA:BB:CC:DD:EE:FF mFeatures 1 -> 3
I BTAbsVolPersist: [watchdog] slot 0 AA:BB:CC:DD:EE:FF isAbsoluteVolumeSupportingDevice false -> true
I BTAbsVolPersist: [watchdog] avrcpSupportsAbsoluteVolume(AA:BB:CC:DD:EE:FF, true) OK
```

### 6.3 运行态抽查（只读 Frida 观察，不挂任何补丁）

```text
[state] AA:BB:CC:DD:EE:FF mFeatures=3 absVol=true initVol=64 remoteVol=64
--- set media volume 8 ---   setVolumeNative(68)  -> true ; volumeChangeRequestFromNative dev=e66970919816 68 9
--- set media volume 13 ---  setVolumeNative(111) -> true ; volumeChangeRequestFromNative dev=e66970919816 111 9
--- set media volume 11 ---  setVolumeNative(94)  -> true ; volumeChangeRequestFromNative dev=e66970919816 94 9
```

`setVolumeNative` 由补丁前的恒 `false` 变为 `true`，音箱随即回传音量（`volumeChangeRequestFromNative`）——与 v1.3.0 Frida 验证时的成功信号一致。`logcat` 中 `Abs Vol not supported` 计数为 0。

### 6.4 自愈测试

`su -c 'killall com.android.bluetooth'` 杀掉蓝牙进程后系统自动拉起并重连音箱（约 35 s）：
LSPosed 重新注入、构造 hook 生效、`setAbsVolumeFlag` 与 watchdog 再次补回，`mAvrcpAbsVolSupported=true`；再次抽查 `setVolumeNative(68/111/94) -> true`。

### 6.5 仍待用户确认的一项

- 手机调音量时**音箱实际响度跟随**、**播放时律动灯正常**——需要人耳/肉眼确认（与 v1.3.0 现场确认的是同一套行为；本轮所有可机测指标一致）。

### 6.6 卸载还原实测

执行 `persist_ctl.py uninstall --reboot` 后：

```text
/data/adb/modules: acc, box4, box5, zerotier, zygisk_lsposed（bt_absvol_persist 已消失）
/system/lib64/libbluetooth_qti.so sha256=a45482b7…fb07cb（原厂），mtime 2009-01-01（系统原始文件）
APK 未安装；LSPosed 配置 modules/state/scope 行均为 0
AudioService: mAvrcpAbsVolSupported=false
```

之后重新 `install --reboot`，恢复为 6.1 的"全部通过"状态（当前设备就处于该状态）。

## 7. 关于"是否需要备份及还原脚本"的判断

| 问题 | 判断 | 理由 |
| --- | --- | --- |
| 需要备份脚本吗？ | **需要，但定位是"快照"而非"回滚依赖"** | 真实系统分区未被写，原厂库始终在 `/system`，Magisk 只覆盖挂载——所以不存在"改坏了要拿备份写回"的场景。但有三件事值得快照：① 安装前 LSPosed 配置库（唯一被真正写入的现有文件，SQLite 写坏可回滚）；② 原厂 `.so`（离线重建补丁包、核对系统库版本、将来做 32 位库 diff）；③ 当时已装模块/系统信息清单（排障对照）。 |
| 需要还原脚本吗？ | **必须，且已提供并实测** | 覆盖系统库 + 注入蓝牙进程属于系统级改动，必须有一条命令退出且不依赖备份内容（原厂库没动、LSPosed 只删本模块 3 行，不整体回滚配置库，避免误伤你后来装的其他模块）。 |
| 还原后要再装回来？ | 重新 `install --reboot` 即可 | 备份目录里的原厂库 + `signing/` 里的签名钥匙都在本地，产物可随时重建。 |

因此本次交付的脚本为：

- `persist_ctl.py backup` —— 快照到 `backup/persist/`：`libbluetooth_qti.stock.so`(+sha256)、`lsposed_db/{modules_config.db,-wal,-shm,rows.json}`、`manifest.json`（设备当前库哈希、属性、已装 Magisk 模块、系统版本）。`backup/` 全程被 `.gitignore` 忽略，不随仓库分发。
- `persist_ctl.py uninstall [--reboot]` —— 删 Magisk 模块目录（`modules` + `modules_update`）→ `adb uninstall` APK → 停 `lspd` → 删 LSPosed 配置库 3 张表里本模块的行 → 写回 → 重启 → 自动 `status`。
- `persist_ctl.py status` —— 只读体检。
- `persist_ctl.py build [--toolchain …]` —— 重建两个产物。

### 7.1 离线备份包与离线重建（v1.4.1）

`persist_ctl.py backup` 只是"快照到本地目录"；要**拿去另一台机器离线重建**，用 `scripts/persist/backup_bundle.py` 打成一个自包含 zip：

```bash
python scripts/persist/backup_bundle.py                 # 有设备：刷新快照后打包
python scripts/persist/backup_bundle.py --from-local    # 无设备：只用 backup/persist/ 现有快照打包
# 可选开关：--no-lsposed（不带其它模块名的配置库快照）/ --no-source（不带源码快照）/ --no-signing-key
```

产物：`backup/bt-absvol-persist-backup-v<版本>-<时间戳>.zip` + 同名 `.zip.sha256`（整包 SHA-256）。

| 包内路径 | 内容 | 用途 |
| --- | --- | --- |
| `backup/persist/libbluetooth_qti.stock.so` (+`.sha256`/`manifest.json`) | 原厂系统库、备份时设备属性 | 重建的唯一二进制输入 |
| `repo/` | `VERSION`、`magisk/`、`xposed/`、`scripts/persist/{build_magisk_module,build_xposed_module,rebuild_offline,persist_ctl}.py`、`docs/` | 脱离原仓库也能构建 |
| `signing/btabsvol.p12` | APK 签名密钥（alias `btabsvol`，口令 `android`） | 重建 APK 与设备已装同签名，可直接覆盖安装 |
| `backup/persist/lsposed_db/` | LSPosed 配置库快照（`modules_config.db`、`rows.json`） | 还原/对照用；重建不需要 |
| `BACKUP_INFO.json` | 版本、git commit、补丁参数、原厂/补丁/zip 哈希、设备属性、文件清单 | 机器可读的校验基准 |
| `SHA256SUMS`、`README.txt` | 包内全部文件校验和；校验/重建/装回/还原步骤 | 自解释 |

离线重建脚本 `scripts/persist/rebuild_offline.py`（不需要手机、不需要网络）：

```bash
# 方式 A：直接对备份包（解压到 <out>/_offline_bundle，校验后构建）
python scripts/persist/rebuild_offline.py backup/bt-absvol-persist-backup-*.zip \
    --toolchain <工具链根目录> --out out
# 方式 B：已解压目录（可用解压出来的 repo/ 内脚本直接跑，完全脱离原仓库）
python <解压目录>/repo/scripts/persist/rebuild_offline.py --from-dir <解压目录> \
    --toolchain <工具链根目录> --out <解压目录>/out
```

校验链（任一步失败即非零退出）：

1. 整包：同目录 `.zip.sha256`（缺失时提示后跳过）
2. 包内：`SHA256SUMS` 逐文件（含 `BACKUP_INFO.json` 自身）
3. 原厂库：`SHA256SUMS` → `BACKUP_INFO.target.stock_sha256` → 脚本内置 `a45482b7…fb07cb` 三方一致
4. 构建内建：5 处指令编码 + `patch` 偏移 + 补丁库 `54dd6fd3…2b16`
5. 产物：Magisk zip 与实际记录 `magisk_zip_sha256` 一致（zip 完全可复现，构建两次字节一致）
6. APK：zip 结构自检（`AndroidManifest.xml`/`classes.dex`/`assets/xposed_init`/`resources.arsc`）；
   因 zip 时间戳每次不同，APK 哈希不固定，以签名证书一致为准（`b3d36f60…f8330`）

实测（2026-12-14 19:36，Windows）：

- 设备模式打出 `bt-absvol-persist-backup-v1.4.1-20261214-193612.zip`（1,898,153 B，24 项），自检通过。
- 方式 A / B 均重建成功：Magisk zip `b1b8fa6c…e781a` 与 `BACKUP_INFO` 记录一致；APK 签名证书与仓库 `build/` 产物相同。
- 负面：篡改 `repo/VERSION` 一个字节 → `SHA256SUMS` 报错退出；篡改整包一个字节 → 整包校验报错退出（退出码 1）。

注意：`backup/` 被 `.gitignore` 忽略，备份包只留本地；包内含签名密钥与 LSPosed 配置库快照，勿公开分享。

## 8. 边界与风险

- **仅 64 位库**：`/system/lib64/libbluetooth_qti.so` 已打补丁；32 位的 `/system/lib/libbluetooth_qti.so` 未动。本机蓝牙进程（`com.android.bluetooth`）为 64 位、加载的是 lib64，实测加载生效；若将来 ROM 以 32 位跑蓝牙需另行处理。
- **对所有 A2DP 设备生效**：与 Frida 版一致，不按 MAC 白名单过滤。`mFeatures |= 0x02` 对本来就声明绝对音量的耳机/音箱无影响；对同样缺该位的设备也会被强制走绝对音量（行为与本已验证的方案相同）。
- **系统 OTA / 刷机**：升级系统可能更换 `libbluetooth_qti.so`，模块会继续用旧版补丁库覆盖新库。升级系统前请先 `uninstall`；新系统库哈希变化时 `build_magisk_module.py` 会因 sha256 校验不匹配而拒绝打补丁。
- **不要与 Frida 脚本同时使用**：持久化已生效时无需再跑 `scripts/frida/native_absvol_patch.py`（其 `--revert` 会把 Java 侧判定关掉，反而让 AudioService 与 native 不一致）。
- **危险操作提示**：在 Magisk 管理器里禁用/删除 `bt_absvol_persist` 或在 LSPosed 里停用本模块后需重启（或重启蓝牙进程）才回到原厂行为；只停用其中一个会落到"半开"状态（第 2 节），恢复两者或全部停用即可。
- 卸载还原能力 > 卸载干净度：Magisk 删除模块目录后重启即不挂载；LSPosed 删除配置行后重启即不注入。

## 9. 快速命令

```bash
# 仅查看状态
python scripts/persist/persist_ctl.py status

# 卸载还原并重启
python scripts/persist/persist_ctl.py uninstall --reboot

# 重新安装并重启
python scripts/persist/persist_ctl.py install --reboot

# 重建产物
python scripts/persist/persist_ctl.py build --toolchain <工具链根目录>

# 打离线备份包（单文件，可带走）并离线重建
python scripts/persist/backup_bundle.py
python scripts/persist/rebuild_offline.py backup/bt-absvol-persist-backup-*.zip --toolchain <工具链根目录> --out out
```
