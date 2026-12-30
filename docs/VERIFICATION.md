# 验证记录

> **后续说明（2026-12-31，不改写下方历史记录）**：下方为 2026-12-29 的验证记录，保留当时事实（例如 main 126 个物理文件、Pro 84 个文件、静态参考 63 个 Pro 词库）。本轮调整后（`BambooPopular` 只随 `extra-dicts`/词库 Release 提供、不进 main 与 zip；main 只新增 `BambooUpdate.dict.yaml`；静态 Pro 生成 8 份 = 7 份核心 + `BambooUpdate`）的当前计数以 [`README.md`](../README.md)、[`ARCHITECTURE.md`](ARCHITECTURE.md) 为准：main 不含 `.github/` 为 125 个文件（含 `.github/` 为 128 个），`manifest.json` 124 条，zip 125 个条目，Base 渲染 96，Pro 渲染 85，静态 Pro 参考 9 套 × 8 = 72 个（另有 9 份拆表）；`BambooPopular` 的 `.pro` 由客户端启用/下载时现场生成，不在静态索引中。

记录时间：2026-12-29（Asia/Shanghai）。本记录对应 **0.3.0**：`main` 根仍是标准万象 Base 方案，自有的索引/九套辅助码规范源/九份拆分表/Pro 模板集中到 `bamboo/`，索引格式为 `bamboo.wanxiang.index/2`；11 份上游词典由 CI 白名单日更，7 份可选分类独立放在 `extra-dicts` 孤儿分支。更早的 `bundle/`、11 个预渲染 profile 等第一版设计早已撤销，不属于当前验证范围。

环境：Windows，Python 3.12.10，Git 2.55.0，本仓库版本 0.3.0，上游**方案**版本 18.4.3，词典数据快照 `rime-wanxiang-data@wanxiang` commit `eec6c4d597d86b2eddf7df744e94e83a42921a6d`（2026-12-29）。测试只操作本仓库、系统临时目录与 `build/tmp` 下的隔离目录；没有安装/覆盖程序，没有启动或停止真实服务，没有读写真实 `%APPDATA%/BambooIME`。

## 1. 规范源与上游词库

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 规范源与锁 | `python tools/build.py check-source` | 通过：CSV、`tools/upstream/aux_go.py`、五笔静态表 SHA-256 与锁一致；九版本规范源、四份 Pro 模板、同步脚本/模板/workflow 与根文档元数据存在；11 份内置词典与 `dicts_snapshot` 的大小/SHA-256 一致。 |
| CSV ↔ YAML | `python tools/migrate_aux.py --check` | 通过：九套 YAML 与 CSV 派生一致；八份非 wubi 拆表字节等于 CSV 派生；wubi 拆表哈希等于锁内参考；重复码行 0。 |
| 上游词典抓取 | `tools/sync_dicts.py fetch`（到 `build/tmp/sync-20261229/cache`） | 通过：从 `amzxyz/rime-wanxiang-data@wanxiang` 获取 commit 固定的 11 份内置词典 + 7 份可选分类；逐份校验词库结构与 SHA-256，写入 `snapshot.json` 与 `upstream.lock.json.dicts_snapshot`。当前 5 份内置词典字节已不同于 v18.4.3 标签归档，另外 6 份未变。 |
| 同步幂等 | `python tools/sync_dicts.py apply --cache build/tmp/sync-20261229/cache --out build/tmp/sync-noop-check` | 通过：输出“词库内容与当前一致，无变更”，`result.json` 中 `changed=false,builtin_changed=false,extra_changed=false`，没有修改 source。 |
| 同步实现回归 | `python -m unittest ... test_sync` | 5 项通过：白名单校验（拒绝非法/额外文件）、extra-dicts 树/目录/README 渲染、快照与缓存往返（含显示名）、坏词库形状拒绝、workflow 同时发布三支到 GitHub 并镜像 CNB。测试只用本地临时缓存/裸仓，不联网。 |

上一版九版本统计（仍由当前 `migrate_aux.py --check` 的派生校验覆盖）：注入表条目/拆表行数 wx 46206/46206、moqi 46068/46068、flypy 46205/46209、zrm 45915/45915、tiger 43171/43171、wubi 40493/43225、hanxin 8329/8329、shouyou 20890/20890、shyplus 8070/8070。上游标签方案、Release 资产旧快照差异见 `docs/DATA_AND_VARIANTS.md`、`docs/UPSTREAM_DIFF.md`。

## 2. 单元测试、构建与完整渲染

| 检查 | 命令/对象 | 结果 |
| --- | --- | --- |
| 单元测试 | `python -m unittest discover -s tools/tests -v` | **Ran 16 tests in 29.269s，OK**。`test_source.py` 4 项（锁/九版规范源、索引布局、roundtrip、旧双引号 codes 兼容）；`test_deploy.py` 7 项（main 清单与布局、Base/T9 渲染与词典修复、pro-zrm 7+1 参考哈希、注入与 passthrough、非空输出拒绝、未知 target/aux 拒绝、篡改/多余文件检测）；`test_sync.py` 5 项见上。 |
| 构建 main | `python tools/build.py main --out build/tmp/final-0.3.0/main` | 通过。成品物理 **126 文件** = 运行时 96 + 仓库附加 30（6 根文档/配置、`bamboo/index.yaml` 1、9 YAML、9 拆表、4 模板、1 workflow）；`manifest.json` 覆盖其中 **124** 个（不含自身与只属于仓库的 workflow），zip 不收 workflow，故为 **125** 个文件。`bamboo/index.yaml` 版本 0.3.0、上游 18.4.3、2 个 target、9 个辅助码、Base 源文件 95。 |
| 清单与完整渲染 | `python tools/build.py verify --main build/tmp/final-0.3.0/main --full` | 通过：124 个清单文件存在且 SHA-256 一致；`bamboo/index.yaml` 布局校验通过；`wanxiang-base` 96 文件；九个 `wanxiang-pro --aux` 各 84 文件；63 个生成的 Pro 词库与 9 份拆分表逐个命中当前 `upstream.lock.json.generated_reference`；Base 与各 Pro 输出未混入 `bamboo/`、额外 `.pro.dict.yaml` 或错误类型词库。 |
| 参考渲染 | `python tools/deploy.py render --main build/tmp/final-0.3.0/main --target wanxiang-pro --aux zrm --out <隔离空目录>` | 通过：84 文件，直接用于下面的 librime Pro 探针。 |

`verify --full` 只生成到系统临时目录，不写 main、不联网。`main` 根是可直接使用的 Base 运行时，`bamboo/` 只放本仓库资源；不含预生成 `.pro.dict.yaml`，根 `lua/data/chaifen.txt` 是 Base 的空占位。

## 3. 打包、检出与分支

- `python tools/build.py zip --main build/tmp/final-0.3.0/main --out build/tmp/final-0.3.0/Bamboo_wanxiang-0.3.0.zip`：通过。最终 zip **30,497,419 B**，SHA-256 `d7546987e3d8e27196b5e8ac46a5cb71443f7187665b54d86662afb951514500`，共 **125 条目**，全部位于 `Bamboo_wanxiang-0.3.0/` 前缀下；`testzip()` 返回 `None`，逐条目与 main（去掉 workflow）125/125 字节一致。同名 `.sha256` 写在包外。zip 日期和排序固定，同一树重打包 byte-for-byte 同哈希。
- 行尾保护：main 根 `.gitattributes` 为 `* -text`。把上述 main 树在 `build/tmp/final-0.3.0/checkout-probe` 装入临时 Git 仓库并以 `git -c core.autocrlf=true clone` 克隆，再 `git rm -r --cached .` + `git reset --hard` 强制重检出：`git status --porcelain` 空；`README.md` 7,856 B、无 BOM、CR 0、与构建树逐字节一致；对克隆目录运行 `verify --full` 再次通过（Base 96，九个 Pro 各 84）。这是工作树检出探针，不代替正式提交对象。
- 发布布局：`source` 是唯一手工维护源；`main` 与 `extra-dicts` 是孤儿（无共享历史的根）生成数据分支。`extra-dicts` 根只放 7 份可选分类词典、`catalog.json`、README、NOTICE、LICENSE、`.gitattributes`，不进入 main 或 zip；日常词典更新由 `.github/workflows/sync-dicts.yml` 提交三支并镜像。远端发布与 CI 实测结果见文末“发布记录”。

## 4. 实际 librime 引擎加载（0.3.0 最终树复测）

探针：`tmp/n56-rime-verify/probe.exe`（Windows x64，官方 **librime 1.19.0** `rime.dll` 隔离加载；源码 `tmp/n56-rime-verify/probe.cpp`）。不安装、不接系统输入法、不访问真实用户目录。把最终 `build/tmp/final-0.3.0/main` 复制到 `build/tmp/final-0.3.0/rime-probe/shared-base`，Pro zrm 用最终 main 现场渲染到同级 `shared-pro-zrm`；各自独立空 user/log 目录，探针退出码均为 0。

| 检查 | 输入 | 观察结果 |
| --- | --- | --- |
| Base（`wanxiang`）含本次新鲜词典 | `nihao`、`haonz` | `select_schema(wanxiang)=1`，`english=1`；预编辑 `ni hao` / `hao n z`；首项分别 **你好** / **好难找**，候选数各 6，`commit_preview` 同首项。 |
| Pro zrm（部署时注入）含本次新鲜词典 | `nihk`、`vfj`、`vf` | `select_schema(wanxiang_pro)=1`，`english=1`；`nihk`→**你好**；`vfj`→**镇**（候选仅 3 个），`vf`→**真** 而 **镇** 第二，说明注入的辅助码列被编译并参与排序。 |
| 日志 | 上面两组 stderr 与 librime ERROR 日志 | Base 最新 ERROR 日志 12 行、Pro zrm 27 行，全部是 `octagram.cc`/`mapped_file.cc` 关于可选语法模型 `wanxiang-lts-zh-hans.gram` 不存在；没有词库编译失败、处理器创建失败或其它错误类别。日志及完整输入输出在 `build/tmp/final-0.3.0/rime-probe/`。 |

**T9/T9i 的启用条件与 `t9_processor` 边界**（来自较早的 0.2.0 隔离探针记录，本轮未重新运行 T9/T9i；0.3.0 未修改这些上游 schema、默认 `default.yaml` 或引擎）：

- 默认 `default.yaml` 的 `schema_list` 只启用 `wanxiang`。文件在运行时存在不等于已启用：仅调用 `select_schema("wanxiang_t9")` 不会在维护阶段编译其词典，会得到 `page_size=0` 并报缺少 `build/wanxiang_t9.prism.bin` 等。须先在隔离副本的 `default.yaml` `schema_list` 中取消注释/加入 `wanxiang_t9` 或 `wanxiang_t9i` 并重新部署维护，之后才能选择；两套在 0.2.0 探针中启用后输入 `64426` 均以 **你好** 为首项。
- `wanxiang_t9i` 引用上游的 `t9_processor`。官方 librime 1.19.0 没有这个处理器，日志有 `error creating processor: 't9_processor'`；未删改上游引用，词典与基本候选仍能加载。该处理器的完整高级行为需带扩展的定制内核再验收，不能据上述基本出候选结果宣称 T9i 全部功能已验证。
- 较早 0.2.0 的隔离探针还覆盖了九个 Pro 的 `nihk`（全部首项“你好”）与各 `aux` 的参考哈希；本轮对 0.3.0 重新验证到的是全部九套 `verify --full` 参考哈希一致，以及实际引擎的 Base、Pro zrm 两个场景。

## 5. 未验证范围与安全边界

- 未安装新程序，未修改真实 `%APPDATA%/BambooIME`、真实 Rime 用户目录或 `C:/Program Files/BambooIME`，未启动/停止真实服务。
- 未做真实系统 TSF/小狼毫 0.18.0 的端到端人工打字验收；隔离探针只代表官方 librime 1.19.0。
- T9i 的 `t9_processor` 高级行为未在官方 librime 下验证；真实 Weasel 设置界面的辅助码切换未验收。Pro 辅助码类别仍由用户配置的 `pro_aux` 等选项决定，`--aux` 只生成所选词库/拆表，不改用户配置。
- 自动同步只维护白名单词典数据，不自动发 tag/Release，不改上游方案版本号；是否升级方案版本、helper/模板/辅助码规则仍由人工提交评审。

## 6. 发布记录

记录日期：2026-12-29（Asia/Shanghai）。两个公开仓库已建立并完成首次推送，此后由 GitHub Actions 统一维护。

- 远端：GitHub `https://github.com/renwei0416-maker/Bamboo_wanxiang`（权威仓库）与 CNB `https://cnb.cool/renwei.co/Bamboo_wanxiang`（镜像）。两者都只使用 `main`（默认）、`source`、`extra-dicts` 三个分支；不推 tag、不创建 Release。
- 本次交付的 `main` = `67c087cc802684b48d8e9da1ea8ae438db606a0a`（126 文件，含唯一只属于仓库的 `.github/workflows/sync-dicts.yml`），`extra-dicts` = `0f9d8a4523a50883d8a046c074494d066b73e98a`（7 份可选分类词典、`catalog.json`、README、NOTICE、LICENSE、`.gitattributes`）。记录的 CI 运行时 `source` = `33fcd1910e85c02a757a0e287063018b9983606b`；之后仅本段发布记录文字另有提交，不改工具、数据或构建产物。
- 发布产物：`Bamboo_wanxiang-0.3.0.zip` 30,497,419 B，SHA-256 `d7546987e3d8e27196b5e8ac46a5cb71443f7187665b54d86662afb951514500`；zip 125 条目，不含 workflow 文件，与 `dist/main` 中 125 个运行时/资源条目逐字节一致。
- 自动同步：`.github/workflows/sync-dicts.yml` 已启用，`workflow_dispatch` 与每日 `43 19 * * *`（UTC，即北京时间次日 03:43）触发。它拉取 `amzxyz/rime-wanxiang-data` 的词典，按白名单更新 `source` 中 11 份内置词典与 7 份可选分类词典；有新内容时重新生成 `main`、zip 与 `extra-dicts`，运行全部单测、`verify --full`，再以同一份提交原子推送 GitHub，并镜像到 CNB。无内容变化时只验证工具链并确认远端一致，不产生空提交。方案/工具版本不由同步自动升级。
- CI 实测：run `52526117136`（`workflow_dispatch`，head `67c087c`，<https://github.com/renwei0416-maker/Bamboo_wanxiang/actions/runs/52526117136>）完成且成功；Fetch、Prepare、Run unit tests（`Ran 16 tests in 17.080s`、OK）、Commit and publish 均成功，Verify --full 因 `dictionary content changed: false` 按设计跳过。日志 `Publish source=33fcd1910e85c02a757a0e287063018b9983606b main=67c087cc802684b48d8e9da1ea8ae438db606a0a extra-dicts=0f9d8a4523a50883d8a046c074494d066b73e98a`。推送后 `git ls-remote --heads` 确认 GitHub 与 CNB 的 `main`、`source`、`extra-dicts` 三个分支均指向同一提交。更早一次 run `52525803883` 也成功，验证了无变化时对 GitHub 与 CNB 的镜像推送；CNB 令牌保存在 GitHub Actions Secret `CNB_TOKEN`，不写入仓库。
- 尚未观察到的真实情况：本次及上次 CI 都因上游词典快照无变化而走了 `changed=false` 分支；`changed=true` 时生成提交并推送的整条在线路径尚待上游下一次实际更新验证。其组成步骤（快照生成、本地应用、构建、单测、完整校验、双远端同提交镜像）已分别实测，因此不应把无变化运行表述为已验证自动提交路径。
