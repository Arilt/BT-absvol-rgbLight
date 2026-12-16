# 发布到 GitHub 指南

本仓库的**源仓库**（本地工作副本）保留了真机调试证据，里面含真实设备序列号、音箱 MAC、本机路径和个人邮箱；**发布仓库**由 `scripts/release/publish_repo.py` 从源仓库重写生成，全部替换为占位符。

> **红线：永远不要给源仓库 `git remote add` 或 `git push`。** 要推送到 GitHub 的只有发布脚本生成的目录。

## 1. 审计结果：哪些内容算敏感

| 类别 | 在源仓库的分布 | 风险 | 发布处理 | 占位值 |
| --- | --- | --- | --- | --- |
| 手机序列号（ADB serial） | 约 20 个文档与脚本（含 5 个脚本的默认参数），涉及多个历史提交 | 可定位到具体设备 | 全文替换 | `SERIAL01` |
| 音箱蓝牙 MAC（含前缀） | 9 个文件，多个历史提交 | 可定位到具体设备 | 全文替换 | `AA:BB:CC:DD:EE:FF` |
| 本机绝对路径（Windows 用户名 + 工作目录、GitHub 本地目录） | `docs/INSTALL_GUIDE.md`、`docs/PERSISTENCE_SOLUTION.md`、`README.md`、`docs/BACKUP_GUIDE.md` | 暴露用户名与目录结构 | 全文替换 | `toolchain`、`BT-absvol-rgbLight`、`./backup` |
| 提交作者/提交者邮箱 | 全部提交（作者与提交者都是个人邮箱） | 暴露联系方式 | mailmap 重写 | `Arilt <arlilt@users.noreply.github.com>` |
| 原厂二进制（MIUI `Bluetooth.vdex`、`Bluetooth.odex`、`classes.dex`、坏补丁 zip） | `modules/v1.0.0/` 共约 19 MB，3 个历史提交 | 版权不清晰、体积大、且已标记 DO NOT USE | 从历史中排除（保留说明文字） | — |
| 备份数据（配对密钥、settings、tar 包）、签名密钥、构建产物、虚拟环境 | `backup/`、`signing/`、`build/`、`work/`、`.venv/` | 高（密钥/配对信息） | 从未进入历史，`.gitignore` 保持忽略 | — |

**已确认不在仓库历史中**：`backup/`、`signing/btabsvol.p12`、`build/`、`work/`、`.venv/`、任何 token / 私钥 / 内网 IP。

**默认保留、可按需进一步匿名化的项**（属于产品/公开信息，或与发布者身份一致）：

- 机型与系统版本：小米 Note 3（`jason`）、Android 9、MIUI 12、构建号 `PKQ1.181007.001`
- 音箱型号：KUANGXIANG K3
- 发布者身份：GitHub 用户名 `arlilt`（包名 `io.github.arlilt.btabsvol`）、`author=Arilt`

若要把它们也隐去，只需把对应旧值追加到规则文件（例如把机型换成"某小米 Android 9 机型"），再重新生成发布仓库；注意包名一改，`xposed/`、`magisk/`、`scripts/persist/` 里的引用要同步改，成本较高，一般不建议。

## 2. 发布规则

规则放在**本地** `scripts/release/scrub_rules.local.txt`（已被 `.gitignore` 忽略，不随仓库分发），每行 `旧值==>新值`，按顺序逐条字面替换，同时作用于文件内容和提交信息：

```text
<本地路径>/backup==>./backup
<本地路径>==>BT-absvol-rgbLight
<用户名目录>/toolchain==>toolchain
<设备序列号>==>SERIAL01
<真实 MAC>==>AA:BB:CC:DD:EE:FF
<真实 MAC 前缀>==>AA:BB:CC
<个人邮箱>==>arlilt@users.noreply.github.com
```

- 这份文件是唯一保留真实值的地方，请只放在本机；换机器时连同 `backup/` 一起拷走。
- 除上表主要项外，还有 3 条通用片段规则（本地仓库父目录名、工作目录时间戳、邮箱域名），用于清除历史旧版本脚本里的片段命中，确保完整标识在历史中零命中。
- 格式与 `git-filter-repo --replace-text` 兼容，可单独交给它使用。
- 新增敏感项时先加规则、再重跑脚本，**不要先推送再补**（历史一旦公开，重写也难保不被镜像/缓存）。

## 3. 一键生成发布仓库

依赖：Python 3.9+、Git、`git-filter-repo`（本机在 `toolchain/pylibs313/git_filter_repo.py`，也可 `pip install git-filter-repo`）。

```bash
cd <源仓库根目录>
.venv/Scripts/python.exe scripts/release/publish_repo.py \
    --out ../BT-absvol-rgbLight \
    --filter-repo <工具链目录>/pylibs313/git_filter_repo.py
```

脚本做五件事：

1. 完整克隆源仓库到 `--out`（必须不存在、且在源仓库之外）；源仓库有未提交改动会拒绝执行；
2. 用 `git-filter-repo` 重写全部历史：应用规则替换、从历史中剔除 4 个原厂二进制路径、mailmap 重写作者/提交者；
3. 整理开发分支为 `main`，写入统一的提交身份；
4. 追加 `.github/workflows/leak-guard.yml` 并提交（发布仓库自带 CI 门禁）；
5. 校验并打印报告，同时写到 `<out>.report.txt`。

预期输出（通过时）：

```text
commits         : <重写后的全部提交数>
author emails   : arlilt@users.noreply.github.com
current tree h  : 0
history hits    : 0
blobs > 1MB     : 0

结果：通过。
```

- `current tree h`：当前工作树中命中敏感模式的文件行数，必须为 0；
- `history hits`：全部提交的文件内容 + 提交信息中命中的行数，必须为 0；
- `blobs > 1MB`：>1 MB 的 git 对象数，应为 0（如保留了大文件会列出，需人工确认）；
- 校验未通过时脚本以退出码 1 结束，输出命中列表（文件:行:文本），不会把半成品当成通过。

扫描范围：规则文件里的每个旧值字面量、MAC 地址正则、`盘符:/Users/` 与 `/home/` 路径正则；占位 MAC `AA:BB:CC:DD:EE:FF` 自动豁免。

## 4. 推送到 GitHub

1. 在 GitHub 先建 **Private** 仓库（建议名 `BT-absvol-rgbLight`，不要勾选自动生成 README/LICENSE/gitignore）。
2. 关联并推送（二选一）：

```bash
# 方式 A：命令行
git -C ../BT-absvol-rgbLight remote add origin git@github.com:arlilt/BT-absvol-rgbLight.git
git -C ../BT-absvol-rgbLight push -u origin main

# 方式 B：已登录 gh CLI
gh repo create arlilt/BT-absvol-rgbLight --private --source ../BT-absvol-rgbLight --remote origin --push
```

3. 在 GitHub 上做三件检查：
   - 打开 `Code` 视图，右上角搜索框切到 **This repository**，逐个搜真实序列号、MAC 片段、用户名目录、邮箱——结果都应为 0；
   - `Actions` 里 `leak-guard` 应为绿色（脚本的自检之外再跑一遍历史扫描）；
   - `Insights → Network / Commits` 抽查几条提交，确认作者显示为 `Arilt <arlilt@users.noreply.github.com>`。
4. `Settings → Code security`：打开 **Private vulnerability reporting**，转公开后确认 **Secret scanning** 与 **Push protection** 为开启状态。
5. 确认无误后再 `Settings → General → Change repository visibility` 改为 **Public**。
6. **不要**在 Release / Issue 里附备份包、签名密钥、LSPosed 配置库快照或设备 dump。

## 5. 仓库自带门禁

发布仓库的 `.github/workflows/leak-guard.yml` 在每次 `push` / `pull_request` 时运行：

- 对所有提交执行 `git grep`（文件内容）并对所有提交信息做匹配；
- 模式与发布脚本一致（规则字节量在 workflow 里拆成片段后再拼接，工作流文本本身不含完整字面量）；
- 命中即打印 `commit:file:line` 并以非 0 退出。

本地快速查看门禁脚本（不执行）：

```bash
sed -n '/leak guard/,$p' ../BT-absvol-rgbLight/.github/workflows/leak-guard.yml | head -30
```

## 6. 手动等效（不用脚本时）

```bash
git clone --no-local "$(pwd)" ../BT-absvol-rgbLight
cd ../BT-absvol-rgbLight
python <path>/git_filter_repo.py --force \
  --replace-text ../rules.txt --replace-message ../rules.txt --mailmap ../mailmap.txt \
  --path modules/v1.0.0/work --invert-paths \
  --path modules/v1.0.0/magisk_module_stage/system --invert-paths \
  --path modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk.zip --invert-paths \
  --path modules/v1.0.0/bluetooth-avrcp-playstate-fix-v1.0.0-magisk-DO-NOT-USE.zip --invert-paths
git branch -D main && git branch -M main
git config user.name Arilt && git config user.email arlilt@users.noreply.github.com
# 之后用脚本第 4 步的 workflow 与第 3 节的扫描命令自检
```

## 7. 许可、合规与免责

- **已采用整体 MIT**（v1.4.3）：`LICENSE` 放在仓库根，Copyright (c) 2026 Arilt，代码与文档一并覆盖；README 末尾已补充 7 条免责声明（仅供学习研究、风险自负、按原样提供不担保、禁用 v1.0.x 作废产物、OTA 前卸载等）。
- 原厂 `libbluetooth_qti.so`、`Bluetooth.vdex` 等**不在仓库中**；Magisk 模块的补丁库由使用者本机原厂库本地生成（`build_magisk_module.py` 会先校验原厂库 sha256 再打补丁），仓库只分发脚本与 4 字节补丁规则。
- 文档中出现的 AOSP / Qualcomm / MIUI 名称仅用于说明兼容性，仓库不包含其源码；`docs/SOURCE_RESEARCH.md` 的引用链接保持原样。
- 免责声明位于 `README.md` 末尾「免责声明」一节，发布前请确认其未被删改。

## 8. 发布前检查清单

- [ ] 源仓库改动已提交，`git status` 干净（`Pipfile` 等未跟踪文件不进发布仓）
- [ ] `scrub_rules.local.txt` 存在且包含全部真实标识，且**未被跟踪**
- [ ] `publish_repo.py` 输出「结果：通过」，`tree hits / history hits / >1MB blobs` 均为 0
- [ ] 发布仓库中搜不到真实序列号、MAC、Windows 用户名、邮箱
- [ ] `git log --format='%an <%ae>' | sort -u` 只有 noreply 邮箱
- [ ] `git log --oneline -- modules/v1.0.0` 中不再出现 vdex/odex/zip（只剩说明与校验文本）
- [ ] 发布仓库无 `backup/`、`signing/`、`build/`、`work/`、`.venv/`
- [x] LICENSE 已添加、README 免责声明已补充（见第 7 节）
- [ ] 先推送到 Private 仓库，三项检查通过后再转 Public
- [ ] `leak-guard` 工作流为绿色；Secret scanning / Push protection 已开启

## 9. 后续更新与常见问题

- **以后改了源仓库再发布**：重新提交源仓库 → 删掉旧发布目录（或换新目录）重跑 `publish_repo.py` → 新历史与旧发布历史不再有共同祖先，推送时用 `git push --force-with-lease origin main`。如果计划长期公开维护、且不希望反复强推，建议直接把发布仓库作为主仓库开发（发布规则文件仍只留在本地私有目录），源仓库只作归档。
- **推送后才发现漏了敏感串**：立即删除 GitHub 仓库或转为 Private，补规则重新生成；已经公开过的内容可能被 fork / 缓存，应把该标识视为已暴露（设备的 MAC 可用随机化 MAC 规避追踪，序列号只能靠不再公开关联）。
- **为什么不要给源仓库开远程**：即使 Private，也会把真实标识上传到第三方；一旦误设为 Public 或协作者权限变化，历史无法回收。
- **备份包能否公开**：不能。它含原厂库、设备快照、LSPosed 配置库和签名私钥（`signing/btabsvol.p12`，口令见 `docs/PERSISTENCE_SOLUTION.md`），只应离线保管。
- **Release 附件**：只放重建产物（Magisk zip、APK）也未尝不可，但二者不含个人信息；**不要**把 `backup/` 里的任何 zip 当 Release 附件。

## 10. 在线更新发布流程（v1.4.5 起）

两个模块各自独立检查更新，详见 `README.md`「在线更新」一节。发版时按下面做：

### 10.1 一次性准备

1. **Magisk 通道**：模块 `module.prop` 已带 `updateJson`，指向 `update.json`；仓库转 Public 后 Magisk App 即可检查，无需额外配置。
2. **LSPosed 官方仓库通道**（可选但推荐）：
   - 打开 `https://modules.lsposed.org/submission`，用 GitHub 登录，提交包名 `io.github.arlilt.btabsvol`。
   - bot 会在 `Xposed-Modules-Repo` 组织下创建同名仓库并邀请你为 collaborator，接受邀请。
   - 在该仓库 Settings → Description 填模块名（非空，作为仓库描述）。
   - 在本仓库 **Settings → Secrets and variables → Actions** 新增 Secret `XMR_TOKEN`，值为对该模块仓库有写权限的 GitHub PAT（fine-grained token，仅 `Contents: read/write` 即可）。
3. **内置通知检查**：默认开启，无需配置；需要关闭时在设备创建空文件 `/data/local/tmp/btabsvol_no_updatecheck`。

### 10.2 每次发版

1. 更新 `VERSION`（如 `1.4.5`）、`CHANGELOG.md`，提交推送到 `main`。
2. 打 tag 并推送：`git tag v1.4.5 && git push origin v1.4.5`。
3. CI（`.github/workflows/build-release.yml`）自动完成：
   - 构建带正确版本号（`versionCode=10405 / versionName=1.4.5`）的 LSPosed APK；
   - APK 挂到本仓库 `v1.4.5` Release；
   - 写回 `update.json` 与 `lsposed-update.json` 到 `main`；
   - 若配置了 `XMR_TOKEN`，在官方仓库建 tag 为 `10405-1.4.5` 的 Release 并上传 APK（XMR 要求 tag = VersionCode-VersionName）。
4. 核对：Magisk App 模块页、LSPosed 管理器模块仓库、以及真机上的内置通知检查结果一致。

### 10.3 版本一致性

版本单一来源是根目录 `VERSION`。`build_xposed_module.py` 会把 `versionCode`/`versionName` 写进临时 manifest，并向 APK 注入 `assets/module_version`（内置检查器据此比较）。Magisk 模块的 `module.prop` 版本由 `build_magisk_module.py` 从同一 `VERSION` 同步。两个 `update*.json` 的 `versionCode` 与 `VERSION` 必须一致，CI 会自动刷新，手动改动时请保持同步。
