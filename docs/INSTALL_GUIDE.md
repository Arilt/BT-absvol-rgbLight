# 安装说明：从备份包离线重建并安装（v1.4.1）

本文是「拿到备份包 → 离线重建 → 装回手机 → 验证」的完整操作手册，面向本仓库的两个持久化模块：

| 侧 | 模块 | 作用 |
| --- | --- | --- |
| native | Magisk 模块 `bt_absvol_persist` | 覆盖挂载补丁版 `/system/lib64/libbluetooth_qti.so`（`0xFC1DC` 的 `b.ne` → `NOP`），放行 AVRCP 绝对音量 |
| Java | LSPosed 模块 `io.github.arlilt.btabsvol`（v1.0.0） | 在 `com.android.bluetooth` 进程内 hook `Avrcp_ext`，强开绝对音量判定并每秒自愈 |

> 原理、验证数据与风险边界见 `docs/PERSISTENCE_SOLUTION.md`；本文只讲**怎么做**。
> 只想撤销、不重建：跳到第 8 节。

---

## 0. 前提条件

| 项目 | 要求 |
| --- | --- |
| 手机 | 小米 Note 3（`jason`），Android 9 / MIUI 12（`V12.0.1.0.PCHCNXM`，SDK 28，arm64-v8a） |
| Root | 已装 Magisk（实测 30.6），已装 Zygisk LSPosed（实测 v2.2.0 / 7854），且两者工作正常 |
| 电脑 | Windows（Git Bash 或 PowerShell 均可）；`adb` 在 PATH 中；Python 3.9+（脚本仅用标准库，无需装依赖） |
| 手机侧 | 已开启 USB 调试并授权本机；连接音箱（`AA:BB:CC:DD:EE:FF`）用于最后现场验证 |
| 设备系统库 | `sha256 = a45482b7996b34691475dbdd3944746f5766067a47166f55784c174026fb07cb`（不同则构建脚本会拒绝打补丁） |

下文命令默认在**仓库根目录**执行（`BT-absvol-rgbLight`）。若本机用虚拟环境，把 `python` 换成 `.venv/Scripts/python.exe` 即可。

---

## 1. 准备备份包

三种情况任选其一：

**A. 手里已有备份包**（`bt-absvol-persist-backup-v1.4.1-<时间戳>.zip` 与同名 `.zip.sha256`）

先核对整包完整性（Git Bash）：

```bash
sha256sum bt-absvol-persist-backup-v1.4.1-20261214-193808.zip
# 应等于 .zip.sha256 文件里的值：
# 226f23f8572068661ddfc9cf0075511a93043c3700a1541d82a68cd4e8d9bcc9
```

**B. 手机在手，现场打包**

```bash
python scripts/persist/backup_bundle.py
# 输出 backup/bt-absvol-persist-backup-v1.4.1-<时间戳>.zip 与 .zip.sha256
```

**C. 手机不在手，只有本地 backup/persist/ 快照**

```bash
python scripts/persist/backup_bundle.py --from-local
```

可选开关：`--no-lsposed`（不带 LSPosed 配置库快照，里面含其它模块包名）、`--no-signing-key`（不带签名密钥，装到已有旧 APK 的设备上需先卸载旧 APK）、`--no-source`（不带源码快照，仅材料）。

> 备份包里有什么、为什么带签名密钥与配置库，见 `docs/PERSISTENCE_SOLUTION.md` 第 7.1 节。包内含敏感信息，只放自己的离线介质。

---

## 2. 准备 Android 构建工具链（仅重建 APK 需要）

`rebuild_offline.py` 第一步就会校验并打 Magisk zip（纯 Python，不需要工具链）；第二步编译 APK 需要下列工具，按布局放好即可，`--toolchain` 指向根目录：

```text
<toolchain>/
├── jdk/jdk-17.0.2/bin/{java,javac,keytool}.exe     OpenJDK 17
├── bt/android-9/                                    Android build-tools 28.0.3
│   ├── aapt2.exe  zipalign.exe
│   └── lib/{d8.jar, apksigner.jar}
├── plat/android-9/android.jar                       Android platform android-9
└── dl/api-82.jar                                    Xposed API 82（编译期 API）
```

| 组件 | 下载地址（实测可用） |
| --- | --- |
| OpenJDK 17.0.2 | https://repo.huaweicloud.com/openjdk/17.0.2/openjdk-17.0.2_windows-x64_bin.zip |
| build-tools 28.0.3 | https://dl.google.com/android/repository/build-tools_r28.0.3-windows.zip |
| platform android-9 | https://dl.google.com/android/repository/platform-28_r06.zip |
| Xposed API 82 | https://maven.aliyun.com/repository/public/de/robv/android/xposed/api/82/api-82.jar |

本机已有的工具链在 `toolchain`，可直接用；换机器时把该目录整体拷走或按上表重下。

---

## 3. 离线重建（不需要手机、不需要网络）

### 方式 A：直接对备份 zip 执行

`<包>.zip` 与 `<包>.zip.sha256` 放同一目录即可：

```bash
python scripts/persist/rebuild_offline.py backup/bt-absvol-persist-backup-v1.4.1-20261214-193808.zip \
    --toolchain toolchain --out out
```

脚本会把 zip 解压到 `out/_offline_bundle/`，校验后构建。

### 方式 B：已解压目录（可完全脱离原仓库）

```bash
# 解压（Git Bash 有 unzip 时可用 unzip -q <包>.zip -d D；否则用 Python）
python -m zipfile -e backup/bt-absvol-persist-backup-v1.4.1-20261214-193808.zip D

# 用包里自带的脚本跑，不需要原仓库
python D/repo/scripts/persist/rebuild_offline.py --from-dir D \
    --toolchain toolchain --out D/out
```

### 预期输出与自动校验

任一步失败都会非零退出并打印 `错误: ...`。全部通过时最后会看到 `=========== 离线重建完成 ===========`，且包含以下关键行：

```text
[verify] 整包 sha256 通过: 226f23f8…bcc9
[verify] 包内 SHA256SUMS 通过: 23 个文件
[verify] 原厂库 sha256 通过: a45482b7996b34691475dbdd3944746f5766067a47166f55784c174026fb07cb  (3827296 bytes)
[magisk] patched sha256 = 54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16
[verify] Magisk zip 哈希与备份记录一致: b1b8fa6c43464a88ee3400b2bce66f4f3ba0e800b026ef903f912703ae1e781a
[build] 使用备份包内签名密钥: …/signing/btabsvol.p12（alias=btabsvol）
[verify] APK 结构通过，入口 = io.github.arlilt.btabsvol.AbsVolHook
```

脚本依次校验：整包 sidecar → 包内 `SHA256SUMS` → 原厂库三方一致（清单/`BACKUP_INFO`/内置常量）→ 补丁库 → Magisk zip 哈希与备份记录一致 → APK 结构（`AndroidManifest.xml`、`classes.dex`、`assets/xposed_init`、`resources.arsc`）。

产物（`<out>/` 下）：

| 文件 | 说明 |
| --- | --- |
| `bt-absvol-persist-magisk-v1.4.1.zip` | Magisk 模块，可直接 `magisk --install-module` 刷入 |
| `bt-absvol-hook-v1.0.0.apk` | LSPosed 模块，可直接 `adb install -r` 安装 |
| `libbluetooth_qti.patched.so` | 补丁后的库（sha256 `54dd6fd3…2b16`），刷机包内同一文件 |
| `MAGISK_SHA256SUMS` | 上面三者的校验和 |

> 关于 APK 哈希：APK 的 zip 条目带打包时间戳，每次重建 SHA-256 都不同，**属正常现象**；只要用的是包内同一把密钥（证书 `CN=BT AbsVol Hook, O=local, C=CN`，SHA-256 `b3d36f60…f8330`），就能覆盖安装、LSPosed 照常加载。

---

## 4. 把产物放回仓库

`persist_ctl.py` 只认仓库 `build/` 下的产物，因此重建到 `out/` 后复制过去（同时保留备份快照）：

```bash
cp out/bt-absvol-persist-magisk-v1.4.1.zip build/
cp out/bt-absvol-hook-v1.0.0.apk build/

# 若这是新机器 / 仓库里还没有快照，把包里的快照也放回去（D 为备份包解压目录）：
cp -r D/backup/persist backup/
```

`build/` 下不要留同前缀的旧版本 zip（如 `v1.4.0`），`install` 会按文件名排序取最后一个。`backup/persist/libbluetooth_qti.stock.so` 必须在位（`install` 用它核对/补齐快照）。

---

## 5. 装回手机

确认 `adb devices` 能看到已授权设备（如 `SERIAL01	device`），然后一条命令完成安装：

```bash
python scripts/persist/persist_ctl.py install --reboot
```

它会依次做：

1. `adb install -r build/bt-absvol-hook-*.apk` 安装 LSPosed 模块；
2. `magisk --install-module build/bt-absvol-persist-magisk-*.zip` 安装 Magisk 模块（落到 `modules_update/`，重启生效）；
3. 停掉 `lspd`，在设备 LSPosed 配置库 `modules_config.db` 中写入本模块 3 行：`modules`、`modules_state(enabled=1)`、`scope(app=com.android.bluetooth, user=0)`，再写回并重启由 `lspd` 加载；
4. 重启并等待开机，自动执行 `status`，末尾应为 `== 结论: 全部通过 ==`。

### 手动安装（不想用脚本时，等效步骤）

```bash
# APK
adb install -r build/bt-absvol-hook-v1.0.0.apk
# Magisk 模块
adb push build/bt-absvol-persist-magisk-v1.4.1.zip /data/local/tmp/
adb shell "su -c 'magisk --install-module /data/local/tmp/bt-absvol-persist-magisk-v1.4.1.zip'"
# 在手机 LSPosed 管理器里启用「BT AbsVol Hook」并勾选作用域 com.android.bluetooth，然后重启
adb reboot
```

---

## 6. 验证

### 6.1 机器检查（只读）

```bash
python scripts/persist/persist_ctl.py status
```

逐项应为 `[OK]`：

| 检查项 | 期望 |
| --- | --- |
| `/data/adb/modules` 含 `bt_absvol_persist` | 是 |
| 挂载后 `/system/lib64/libbluetooth_qti.so` 的 sha256 | `54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16`（属主/权限/上下文 `root:root 0644 u:object_r:system_file:s0` 与原厂一致） |
| APK 已安装 `io.github.arlilt.btabsvol` | 是（versionName 1.0.0） |
| LSPosed `modules` / `modules_state(enabled=1)` / `scope` 行 | 各 1 行且含 `com.android.bluetooth` |
| `lspd` 进程 | 存在 |
| `logcat -s BTAbsVolPersist:I` | 有注入日志（如 `mFeatures 0 -> 2` / 补成 `3`） |
| `dumpsys audio` 中 `mAvrcpAbsVolSupported` | `true` |

### 6.2 现场功能检查（需要人操作）

1. 手机连接音箱，播放音乐；
2. 按手机音量键调节：**音箱响度随之变化**（音量在 VOL 0–16 间跟随手机），且音箱律动灯在中等音量下仍正常点亮；
3. 若暂时不生效，重启蓝牙进程让模块重新注入并等音箱自动重连（约 10–30 秒）：

```bash
adb shell "su -c 'killall com.android.bluetooth'"
```

---

## 7. 常见问题

| 现象 | 原因与处理 |
| --- | --- |
| `错误: 当前脚本不在完整的源码树内` | 脚本被单独拷走了。用解压包里的 `D/repo/scripts/persist/rebuild_offline.py`，或回到仓库根目录执行 |
| `错误: 工具链缺失: jdk, build-tools…` | 按第 2 节布局放好，或 `--toolchain` 指到正确根目录 |
| `错误: 原厂库 sha256 不符` / `备份包校验失败` | 备份包损坏，或系统库不是本机版本；**不要**绕过校验强打补丁 |
| `Magisk 模块 zip 哈希与备份记录不一致` | 备份后 `VERSION` 或 `magisk/` 模板有改动（例如已升到新版本）。核对源码快照；确认是新版本才继续 |
| `adb install` 报 `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | 新 APK 签名与设备上旧 APK 不同（重建时未带包内密钥）。先 `adb uninstall io.github.arlilt.btabsvol` 再装，或用带 `signing/btabsvol.p12` 的备份包重建 |
| 装完 `mAvrcpAbsVolSupported=false` / 音量键无效 | 只装了一半（只剩 native 或只剩 Java 会落到"半开"状态）。确认 `status` 全 `[OK]`；或 `persist_ctl.py uninstall --reboot` 后重装 |
| 手机系统 OTA / 升级前 | 先 `uninstall --reboot` 还原；新系统库哈希变化时构建脚本会拒绝打补丁 |
| 已在用 Frida 脚本 `native_absvol_patch.py` | 持久化生效期间不要再跑它（其 `--revert` 会关掉 Java 侧判定） |

---

## 8. 还原 / 卸载（不依赖备份包）

```bash
python scripts/persist/persist_ctl.py uninstall --reboot
```

删除 Magisk 模块目录 → 卸载 APK → 停 `lspd` → 只删除 LSPosed 配置库中本模块的 3 行（不整体回滚，避免影响其它模块）→ 重启 → 自动 `status`。原厂系统分区从未被真正写入（Magisk 只做挂载覆盖），还原后设备上的 `libbluetooth_qti.so` 回到原厂哈希 `a45482b7…fb07cb`。

---

## 9. 速查：文件与哈希

| 文件 | SHA-256 |
| --- | --- |
| 原厂 `libbluetooth_qti.so`（3,827,296 B） | `a45482b7996b34691475dbdd3944746f5766067a47166f55784c174026fb07cb` |
| 补丁 `libbluetooth_qti.so` | `54dd6fd3b865a77d5d15e47a0d25c98888bbbdbc4c758a4c74b5874569002b16` |
| `bt-absvol-persist-magisk-v1.4.1.zip`（可复现） | `b1b8fa6c43464a88ee3400b2bce66f4f3ba0e800b026ef903f912703ae1e781a` |
| `bt-absvol-hook-v1.0.0.apk` 签名证书 | `b3d36f6087d294e5be9880f916eab735bb2966164e263c5fd94c8b4881318330`（APK 文件哈希每次构建不同） |
| 最终备份包 `bt-absvol-persist-backup-v1.4.1-20261214-193808.zip` | `226f23f8572068661ddfc9cf0075511a93043c3700a1541d82a68cd4e8d9bcc9` |

```bash
# 三条命令速记
python scripts/persist/backup_bundle.py                                                  # 1. 打包
python scripts/persist/rebuild_offline.py <备份包.zip> --toolchain <工具链目录> --out out  # 2. 重建
python scripts/persist/persist_ctl.py install --reboot                                   # 3. 装回
```
