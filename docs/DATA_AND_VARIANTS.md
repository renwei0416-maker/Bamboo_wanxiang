# 数据、九版本规范源与上游来源

## 1. 上游基准：v18.4.3 标签树

| 项目 | 值 |
| --- | --- |
| 仓库 | <https://github.com/amzxyz/rime-wanxiang> |
| 标签 / 提交 | `v18.4.3` / `a163bd276ce96b569d9b3b76402460dd68f6ae26` |
| 基准归档 | `v18.4.3.zip`（codeload 标签树），30,192,571 B，SHA-256 `431a1b281eaba83d236671875ab525bedc6d583cac5bb362a80eb67bbc7802de` |
| 上游版本 | `version.txt` = `18.4.3` |
| 许可 | CC BY 4.0（`LICENSE`，SHA-256 `9e5f1b3c610b9c2da5c313bf81d577a7d1acec686bdb0384edefa6df0f90cd94`） |

**2026-12-29 核对发现 Release 资产并不全是 v18.4.3：**

| 上游资产 | 与标签树对照 | 在本仓库的用途 |
| --- | --- | --- |
| `rime-wanxiang-base.zip`（26,349,839 B） | **不一致**：内嵌旧快照（`version.txt` 仍为 18.4.2，README/algebra/lua 等旧） | 仅记录证据 |
| `rime-wanxiang-wx-fuzhu.zip`（30,619,376 B） | **不一致**：旧快照（`dicts/jichu.pro`、`duoyin.pro` 与标签生成结果不同） | 仅记录证据 |
| `rime-wanxiang-zrm-fuzhu.zip`（31,752,099 B） | **不一致**：同上 | 仅记录证据 |
| `moqi/flypy/tiger/wubi/hanxin/shouyou/shyplus` 七个 `-fuzhu.zip` | **一致**：与标签生成结果匹配 | 仅记录证据/核对拆表 |
| 标签树 `v18.4.3.zip` | 权威基准 | 所有 `sources/upstream/`、规范源与参考哈希的来源 |

因此本仓库统一以**标签树**为准，不把 Release 整包里内嵌的旧 `18.4.2` 文件带入。Release 资产名、大小、SHA-256 与差异说明保留在 `upstream.lock.json`，审计时无需重新联网下载。

## 2. `sources/upstream/base/`（97 文件）

取自标签树中随 Base 方案发布的运行时子集：

- 根：`wanxiang.schema.yaml`、`wanxiang.dict.yaml`、`wanxiang_algebra.yaml`、`wanxiang_abbrev/mixedcode/phrase/reverse` 系列、`wanxiang.symbols.yaml`、`wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml`、`wanxiang_abbrev_t9.dict/schema.yaml`、`default.yaml`、`custom_phrase.dict.yaml`、`weasel.yaml`、`version.txt` 等；`custom/` 下 7 个文件（含 `wanxiang.custom.yaml`、`wanxiang_pro.custom.yaml`、`custom_phrase` 等）。
- `dicts/`：`zi`、`jichu`、`cuoyin`、`duoyin`、`diming`、`mingren`、`yiren`、`t9_abbrev`、`abbrev`、`en`、`mixed`、`wanxiang` 等词典。
- `lua/`：`wanxiang/` 主要模块与 lua-librime 接口库；`lua/data/` 辅助数据与 `chaifen.txt` 占位。
- `opencc/wanxiang/`：JSON 定义、编译产物 `*.ocd2`（与 9 个上游 Pro 整包的对应文件字节一致）与 5 个文本源。
- 上游 `README.md`、`AGENTS.md` 保留作来源，不进入 main。

**本仓库对 Base 运行时的结构改动仍只有下面的 T9 词典引用、Base/Pro 增量词库导入：**

| 文件 | 改动 |
| --- | --- |
| `wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml` | 各一行 `dictionary: wanxiang_lite` → `dictionary: wanxiang`（上游 Base 子集不含 `wanxiang_lite`） |
| `wanxiang.dict.yaml` | `import_tables` 的 `...` 前加 `- dicts/BambooUpdate` |
| 新增 `dicts/BambooUpdate.dict.yaml` | 本仓库自有增量词库（不在上游内；允许为空骨架；Base 由 `wanxiang.dict.yaml` 默认导入，Pro 导入生成的 `.pro`）。`BambooPopular` 不进 main，只随 `extra-dicts` 与词库 Release 提供。 |

5 个 `opencc/wanxiang/*.ocd2` 是上游生成/编译产物（文本源 → ocd2），标签树里没有二进制；取九个上游 Pro 整包的相同文件核对为同一字节（SHA-256 记录在锁文件）。

另外，11 份内置词典的数据由每日同步更新，当前来源是 `amzxyz/rime-wanxiang-data` 的 `wanxiang` 分支（`dicts_snapshot.commit`）；它们更新在 `sources/upstream/base/dicts/`，其中 5 份的字节已经不同于上游方案 v18.4.3 标签树里的旧词典快照。这不改变万象方案版本 `18.4.3`、schema、lua、opencc 或 Pro 模板；`upstream.lock.json.dicts_snapshot` 记录数据时点。不要把数据日更误认为方案版本升级。

### Base 运行时统计（main 根）

- 上游源 97，剔除 `README.md`、`AGENTS.md` = 95；加 `dicts/BambooUpdate.dict.yaml` = **96 个运行时文件**。
- `dicts/BambooUpdate.dict.yaml` 为本仓库自有增量词库（允许为空骨架，仅表头 + `...`；也可含自有词条），Base 的 `wanxiang.dict.yaml` 默认导入 `dicts/BambooUpdate`，Pro 模板导入部署时生成的 `dicts/BambooUpdate.pro`，均默认生效，不能在客户端「词库管理」中取消。`dicts/BambooPopular.dict.yaml` 为 `sync_sogou.py` 生成的搜狗网络新词（仅两列词面+全拼，已按 6 份正常全拼内置词库的词面去重），不进入 main/zip，只随 `extra-dicts` 与词库 Release 提供；不默认导入，需在客户端「词库管理」中下载并启用，其 `dicts/BambooPopular.pro.dict.yaml` 由客户端启用/下载时现场生成，不在静态生成索引中。
- 上游 `default.yaml` 原样保留：`schema_list` 只启用 `wanxiang`；T9/T9i 文件在目录里，但默认不启用。不存在 `defaults/t9.yaml` 或 profile 覆盖配置。
- 运行时包含 `custom/wanxiang.custom.yaml`（上游 Base 自带，默认全拼）与 `custom/wanxiang_pro.custom.yaml`（仅 Pro 模板使用，不属 Base 运行时）。

## 3. 九种辅助码规范源（`sources/auxiliary/`）

### 版本、标题与数据量

| `aux` | 显示名 | 标题 | 辅助码条数 | 拆分表行数 | 拆分表字节 | 拆分表 SHA-256 前缀 |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `wx` | 万象 | 万象拼音PRO · 万象辅码 | 46,206 | 46,206 | 631,567 | `3044be18…` |
| `moqi` | 墨奇 | 万象拼音PRO · 墨奇辅码 | 46,068 | 46,068 | 673,900 | `70ccb744…` |
| `flypy` | 野鹤 | 万象拼音PRO · 野鹤辅码 | 46,205 | 46,209 | 578,767 | `86e636cf…` |
| `zrm` | 自然码 | 万象拼音PRO · 自然码辅码 | 45,915 | 45,915 | 693,395 | `939594c5…` |
| `tiger` | 虎码首末 | 万象拼音PRO · 虎码首末辅码 | 43,171 | 43,171 | 619,853 | `ac51a99c…` |
| `wubi` | 五笔前2 | 万象拼音PRO · 五笔前2辅码 | 40,493 | 43,225 | 699,643 | `5a6592a8…` |
| `hanxin` | 汉心码 | 万象拼音PRO · 汉心码辅码 | 8,329 | 8,329 | 117,693 | `955c245c…` |
| `shouyou` | 首右 | 万象拼音PRO · 首右辅码 | 20,890 | 20,890 | 292,498 | `3685cf78…` |
| `shyplus` | 首右Plus | 万象拼音PRO · 首右Plus辅码 | 8,070 | 8,070 | 104,947 | `cea03c79…` |

（条数 = `codes/<aux>.yaml` 的 `entries` 数；拆分表行数按 UTF-8 行数含注释/空行统计。完整 SHA-256 在 `upstream.lock.json` 的 `generated_reference`。wubi 的拆分表行数与码表条数不同，因为它是上游静态文件原样保留。）

### 规范源格式

main 的 `bamboo/codes/<aux>.yaml`（对应 source `sources/auxiliary/codes/<aux>.yaml`）是明文 `bamboo-aux-codes/2`：前两行注释、`format`、`aux`、`name`、`source_column` 为标量，之后 `entries:` 是缩进为不带双引号的纯量汉字键 + 流式列表（小写字母码，逗号+空格分隔）。列表元素是“一次读法”；注入词条时同一词条的多个字码按 token 顺序以 `;` 连接；CSV 的逗号只用于多候选读法，不参与实际注入（`CJK;code=1` 形式）。键保持原顺序，不去重排序；重复码行在迁移时记录数量，当前 `duplicate rows=0`。`load_codes` 兼容旧的带双引号键格式（format 升级前），生成器写出的总是新格式。它只作部署时的辅助码输入，不注入 main 的任何词典；JSON 不是交付格式。

main 的 `bamboo/chaifen/chaifen_<aux>.txt`（对应 source `sources/auxiliary/chaifen/`）每行 `汉字<TAB>整格原文`，内容只作首尾空白 strip，不去掉符号、大小写或内部空格。wubi 是上游静态表（上游 `write_chaifen_files()` 显式跳过 wubi）；其余八份由上游旧生成器产物迁移后作为规范输入随 `source` 锁定。

`sources/auxiliary/index.yaml`（`bamboo-aux-index/1`）是九版主索引（`variants:` 列表的 `id` 等于 `aux`，字段 `aux/name/title/codes/chaifen/source_column`；路径是相对 `sources/auxiliary/`）。`sources/upstream/auxiliary/aux_code.csv` 是上游原表（3,016,458 B），仅作 `migrate_aux.py --check` 派生核验与追溯输入，运行时部署**不读 CSV**。

### 迁移与一致性

`python tools/migrate_aux.py --check` 从 CSV 按上游规则重新派生九版码表与八份生成拆表，对照 `sources/auxiliary/codes/`、`chaifen/` 的哈希/内容，并把结果与 `upstream.lock.json` 的参考哈希核对；当前输出：`辅助码规范源核验通过：9 个版本，YAML 与 CSV 派生结果一致。` 不带参数运行会从 CSV 重写规范源与索引（developer 操作；正常情况下不需要，改 CSV 才用）。`tools/build.py check-source` 另核查 CSV 列、索引、锁和模板。

## 4. Pro 模板与生成参考

main 的 `bamboo/variants/wanxiang-pro/`（source `sources/upstream/pro/`）四项来自上游 v18.4.3 对应模板：

| 文件 | 与上游模板的关系 | SHA-256 前缀 |
| --- | --- | --- |
| `default.yaml` | 相同 | `05b5d5935988` |
| `wanxiang_pro.schema.yaml` | 相同 | `2ece3ece244e` |
| `custom/wanxiang_pro.custom.yaml` | 相同（默认选项“自然码”） | `4b0bda2e90d3` |
| `wanxiang_pro.dict.yaml` | 只在 `import_tables` 的 `...` 前插入 `- dicts/BambooUpdate.pro`（部署时按所选辅助码生成） | — |

九个 Pro 辅助码整包的这四个模板逐字节相同（已核对 zrm 与其他七版/wx）。Pro 词库入口为八份：`dicts/{zi,cuoyin,jichu,duoyin,diming,mingren,yiren,BambooUpdate}.pro.dict.yaml`。`abbrev`、`t9_abbrev`、`en`、`mixed` 不在 Pro 入口；`BambooPopular` 也不在静态入口，其 `dicts/BambooPopular.pro.dict.yaml` 由客户端启用/下载时现场生成；相关公共文件（`dicts/abbrev/en/mixed`、`lua` 等）仍由 `common_files` 提供。

`upstream.lock.json` 的 `generated_reference.pro_dicts` 保存 **9×8 = 72** 个 Pro 词库的当前期望 SHA-256（9 套辅助码 × 7 份核心词库 + `BambooUpdate`）；`generated_reference.chaifen` 保存 9 份拆分表哈希。`BambooPopular` 不在该静态索引中，其 `dicts/BambooPopular.pro.dict.yaml` 由客户端启用/下载时现场生成。当前参考由当前内置词典、规范源与 `deploy.py` 注入逻辑计算；注入逻辑本身以逐条对照上游 `aux_go.py` 为基础，v18.4.3 时代还对与标签一致的七个上游 Pro 整包（moqi/flypy/tiger/wubi/hanxin/shouyou/shyplus）核对一致，wx/zrm 的生成结果与**标签树**一致而与它们的旧 Release 整包不一致。每日同步改变了内置词典后会重算当前参考，使 `verify --full` 检查生成自洽；它不是一次新的上游 Pro 整包对照。`build.py verify --full` 会渲染 Base 与九种 Pro 并逐个核对当前参考哈希。

## 5. 本仓库版本、增量词库与每日数据同步

- 本仓库版本：`sources/bamboo/version.txt` = `0.3.0`，写入 `bamboo/index.yaml`、`manifest.json`、zip 名 `Bamboo_wanxiang-0.3.0.zip`。
- 上游方案版本（`version.txt`）保持 `18.4.3`，也在 `bamboo/index.yaml.wanxiang_version` 记录。上游数据快照另记于 `upstream.lock.json.dicts_snapshot`，不与方案版本混同。
- `dicts/BambooUpdate.dict.yaml` 允许为空骨架（仅表头与 `...`，无词条），也可含本仓库自有词条；Base 的 `wanxiang.dict.yaml` 与 Pro 模板的 `wanxiang_pro.dict.yaml`（导入生成的 `dicts/BambooUpdate.pro`）都默认导入它，属于核心层，不能在客户端「词库管理」中取消。`dicts/BambooPopular.dict.yaml` 不进入 `main`/zip，只随 `extra-dicts` 与词库 Release 提供，不默认导入；由客户端「词库管理」按需下载并显式启用后以 `bamboo.dict.yaml` 挂载，其 `.pro` 由客户端启用/下载时现场生成。后续新增词条时不得改上游词条，只追加到自有文件并保留本仓库来源说明。
- **11 份内置词典**：`build.BUILTIN_DICT_IDS` 白名单中的 `abbrev, cuoyin, diming, duoyin, en, jichu, mingren, mixed, t9_abbrev, yiren, zi`；原字节取自 `rime-wanxiang-data@wanxiang` 的 `dicts/<id>.dict.yaml`，写回 `sources/upstream/base/dicts/` 的规范副本，构建时直接从那里复制进 main。每次同步写入 main/zip，不新增 Rime 词库加载入口，也不 bump 方案版本。source 中这 11 个文件因此可能不同于 v18.4.3 标签归档；以 `upstream.lock.json.dicts_snapshot` 的哈希为准。
- **7 份可选分类词典**：从同一数据仓库的 `extra-dicts.json` 白名单取出 `shici, wuzhong, huaxue, yaopin, yixue, fangyan, taifeng`，原字节放进独立孤儿分支 `extra-dicts` 的 `dicts/`，同分支还附带 `dicts/BambooPopular.dict.yaml`（`extra-dicts` 是它唯一的分支来源，`main`/zip 不含它；`catalog.json` 共 8 项）。7 份扩展不进入 main/zip，默认不启用；`catalog.json` 记录名称、路径、字节数与 SHA-256。安装及启用由客户端「下载词库…」/「词库管理」处理，见该分支 README。
- 数据源、白名单、同步时点保存在 `upstream.lock.json.dicts_snapshot`；工作流及本地命令见 `MAINTENANCE.md`。
