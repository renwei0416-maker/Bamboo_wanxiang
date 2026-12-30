# 与上游 rime-wanxiang v18.4.3 的差异

对照基准是 **v18.4.3 标签树**（`a163bd276ce96b569d9b3b76402460dd68f6ae26`）。GitHub Release 的 Base/wx/zrm 三个资产与标签不一致的发现见 `DATA_AND_VARIANTS.md`；本仓库不把那些旧快照当作基准。

## 1. `source` 中保存的上游材料

| `sources/` 路径 | 内容 | 与上游的关系 |
| --- | --- | --- |
| `upstream/base/` | 97 文件 | 标签运行时文件；92 个逐字节原样，5 个 `opencc/wanxiang/*.ocd2` 是上游生成的二进制（与九个上游 Pro 整包中同名文件字节一致）。保留上游 `README.md`、`AGENTS.md` 仅作来源。 |
| `upstream/pro/` | 4 个模板 | `default.yaml`、`wanxiang_pro.schema.yaml`、`wanxiang_pro.dict.yaml`、`custom/wanxiang_pro.custom.yaml`，取自标签 `custom/` 下的模板（上游各 Pro 整包中亦相同）。 |
| `upstream/wubi/chaifen.txt` | 1 文件 | 与标签 `custom/wubi_chaifen.txt` 相同；取自五笔 Pro 整包（上游脚本不对 wubi 生成拆表）。 |
| `upstream/auxiliary/aux_code.csv` | 1 文件 | 标签 `custom/aux_code.csv` 原样。 |
| `tools/upstream/aux_go.py` | 1 文件 | 标签 `.github/workflows/scripts/aux_go.py` 原样（仅作来源/算法对照）。 |
| `auxiliary/*` | 9 版规范源 | 非上游文件形式：从 CSV 迁移的 YAML 明文码源，以及从生成结果迁移/选取的 9 份拆表。 |
| `bamboo/*`、`templates/*`、`docs/*`、`tools/*` | 本仓库内容 | 自写/生成，不来自上游。 |

## 2. main 的 Base 运行时 vs 上游 Base

main 根方案文件 = 上游 Base 运行时子集 95 文件 + 本仓库 `dicts/BambooUpdate.dict.yaml` = 96。其中 `sources/upstream/base/dicts/` 的 11 份词典已被 `rime-wanxiang-data@wanxiang` 的上游日更数据更新（5 份字节不同于 v18.4.3 标签的旧词典快照，6 份未变），所以 main 的运行时字节不等同于标签归档；其余运行时文件仍来自标签来源。

| 差异 | 数量 | 说明 |
| --- | ---: | --- |
| 不进入 main 的上游文件 | 2 | 上游 `README.md`、`AGENTS.md` 是仓库文档，不是方案运行所需；根 `README.md` 改由本仓库模板生成。 |
| `wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml` | 2 文件各 1 行 | `dictionary: wanxiang_lite` → `dictionary: wanxiang`。上游 Base 子集不含 `wanxiang_lite`（它是上游 Lite 构建才有的词典）；不改会让 T9 方案指向不存在的词典。 |
| `wanxiang.dict.yaml` | 1 行 | `import_tables` 的 `...` 前增加 `- dicts/BambooUpdate`。 |
| `dicts/BambooUpdate.dict.yaml` | 新增 1 文件 | 本仓库自有增量词库（允许为空骨架即表头 + `...`，也可含自有词条，不在上游内），由 `wanxiang.dict.yaml` 默认导入；`BambooPopular` 不进入 main，只随 `extra-dicts` 与词库 Release 提供。 |
| 11 份上游内置词典（`abbrev cuoyin diming duoyin en jichu mingren mixed t9_abbrev yiren zi`） | 11 文件 | 来自 `rime-wanxiang-data@wanxiang` 日更数据（见 `dicts_snapshot`），可能不同于 v18.4.3 标签中的旧词典；`sources/upstream/base/dicts/` 存当前规范字节，旧标签字节可在上游归档和 Git 历史中追溯。 |
| `default.yaml`、`wanxiang.schema.yaml`、`wanxiang_algebra.yaml`、其余 lua/opencc/文件等 | — | 与该基准（标签原件或本次锁定的数据快照）逐字节一致（hash 见 `upstream.lock.json`）。Base 默认只启用 `wanxiang`。 |
| main 额外非运行时文件 | 32 | `manifest.json`、`README.md`、`NOTICE.md`、`LICENSE`、`.gitattributes`、`.gitignore`（6）、`bamboo/index.yaml`（1）、9 `bamboo/codes/*.yaml`、9 `bamboo/chaifen/*.txt`、4 `bamboo/variants/wanxiang-pro/*`、`.github/workflows/` 下 3 个 workflow（`sync-dicts.yml`、`release-dicts.yml`、`rebuild-bamboo.yml`）。不含 `.github/` 时 96 运行时 + 29 = 125 物理文件（含 `manifest.json` 自身）；含 `.github/` 共 128 物理文件。`manifest.json` 记 124 条（96 运行时 + 28 非运行时，不含自身与 workflow）；zip 排除 `.github/`，含 125 条目。**都不是**上游方案的一部分，不参与 Rime 加载。 |

main 根还有本仓库自己的 `NOTICE.md`、`LICENSE`（含取自上游的 CC BY 4.0 许可文本）、`version.txt`（上游 18.4.3，未改）。

### T9/T9i 说明

- 上游 Base 的 T9/T9i 属于 Base 的附加按键方案（默认不启用）；本仓库保持它们在根运行时，不单列部署目标。
- `wanxiang_t9i.schema.yaml` 另外引用了 **`t9_processor`**（上游元书 T9 处理器）。官方 librime 1.19.0 不含这个 processor；在官方内核探针里日志出现 `error creating processor: 't9_processor'`，但 T9i 的翻译/候选仍出现（见 `VERIFICATION.md`）。我们**没有**新增、伪造或删除该组件，这属于上游方案对特定内核的依赖边界。
- `wanxiang_t9.schema.yaml` 不引用 `t9_processor`，只依赖标准 T9 翻译；隔离探针中 `64426` → 你好。

## 3. Pro 目标 vs 上游 Pro 整包

上游九个 Pro 整包（除 wx/zrm 是旧 Release 快照外，其余七个与标签一致）包含的内容 = 公共/Base 混合目录 + Pro schema/dict + 7 个生成词典 + `lua/data/chaifen.txt` + 一些通用文件。本仓库的 Pro 渲染结果按“公共 + Base 分离”模型输出 85 个文件：

| Pro 目标内容 | 数量 | 来源 |
| --- | ---: | --- |
| `common_files` | 72 | main 中 Base 与 Pro 共用部分（lua、opencc 编译字典、公共词库、custom 公共项、weasel.yaml 等） |
| Pro 模板 | 4 | `default.yaml`、`wanxiang_pro.schema.yaml`、`wanxiang_pro.dict.yaml`、`custom/wanxiang_pro.custom.yaml` |
| 注入生成的词库 | 8 | `dicts/{cuoyin,diming,duoyin,jichu,mingren,yiren,zi,BambooUpdate}.pro.dict.yaml` |
| 拆分表 | 1 | `bamboo/chaifen/chaifen_<aux>.txt` → `lua/data/chaifen.txt` |

与上游包相比：

1. **不包含 Base 专属文件**（24 个）：Base 主 schema/dict、`default.yaml`、未注入的 7 个 Base 词库、T9/T9i 三件套、`wanxiang_abbrev_t9.dict.yaml`、`custom/wanxiang.custom.yaml`、`custom_phrase.txt`、Base 的 `lua/data/chaifen.txt` 占位、5 个 opencc 文本源。Pro 用 Pro default/schema/dict 与生成词库替代。Pro 整包里不会出现 T9 文件（与上游 Pro 整包一致，Pro 的 schema_list 只有 `wanxiang_pro`）。
2. **8 个 `.pro.dict.yaml` 不在 main 中**：main 只保存 Base 词库 + 规范源 + 模板；部署时由 `deploy.py` 生成，字节与锁文件当前 `generated_reference` 一致。其中 `BambooUpdate.pro` 是本仓库增量词库按当前辅助码生成的派生，不对应上游 Pro 整包同名文件；`BambooPopular.pro` 不在静态生成索引中，由客户端启用/下载时现场生成。历史上 v18.4.3 参考与标签一致的七个上游 Pro 整包对应文件一致；wx/zrm 的 Release 旧快照不用于对照（它们 ≠ 标签生成结果），标签生成结果 = 本仓库生成结果。当前内置词典已经由上游日更数据更新，当前参考随之重算；这不等同于重新完成一次注入算法的上游对照。
3. **模板**：`default.yaml`、`wanxiang_pro.schema.yaml`、`custom/wanxiang_pro.custom.yaml` 与上游模板字节一致；`wanxiang_pro.dict.yaml` = 上游模板 + `import_tables` 的 `...` 前加 `- dicts/BambooUpdate.pro`（部署时由当前辅助码生成）。
4. **`custom/` 位置**：模板中的 `custom/wanxiang_pro.custom.yaml` 在部署输出仍是 `custom/` 下的样例；Rime 实际读取根部的 `*.custom.yaml`/`*.schema.yaml` 覆盖。是否复制/改名由宿主负责（与上游包把用户 custom 示例放 `custom/` 的惯例一致）。
5. **本仓库元数据**：Pro 输出不带 `bamboo/`、manifest、README 或 `.github/` 等；这些留在 main 与宿主手中，渲染输出只含方案文件。
6. **版本**：上游 `version.txt` 18.4.3；本仓库 `bamboo/index.yaml`/zip 版本 0.3.0（日更词典不递增），方案根 `version.txt` 保持 18.4.3。

## 4. 辅助码与词库注入

- 上游 `aux_go.py` 从 `custom/aux_code.csv` 按列名生成每版 `.pro.dict.yaml`（把码追加到词条读音后，`;` 连接）并把 `custom/<aux>_chaifen.txt` 写到 `lua/data/chaifen.txt`；wubi 拆表不由脚本生成，取静态文件。
- 本仓库把 CSV 迁移成九份 YAML 规范源（明文，供应用直接读和部署器渲染）；部署器的注入/对齐逻辑按上游实现（含英文/非汉字/多音词的切分规则）——输出以锁文件的 72 个参考哈希核验（9 套辅助码 × 8 份 Pro 词库，含本仓库的 `BambooUpdate` 派生）。规范源保留原表顺序、码列表与重复行信息（当前无重复行）；不修改上游码值、词条、词频。
- 拆分表九份与迁移前上游生成结果（或 wubi 静态）逐字节一致；其哈希在 `generated_reference.chaifen`。
- 上游 `aux_code.csv` 与 `aux_go.py` 仍保存在 `source` 供追溯与 `migrate_aux.py --check`；main/Pro 渲染不读取 CSV 或上游脚本。

## 5. 上游许可与来源记录

- 上游仓库与数据仓库均为 CC BY 4.0；本仓库保存标签运行时文件、模板、CSV、静态拆表及其必要派生结果，并从 `rime-wanxiang-data` 同步 11 份内置词库与 7 份可选分类的原始数据。没有再分发九个上游 Pro 整包或 Release 整包资产；署名/许可见 `NOTICE.md`、`LICENSE` 与 `upstream.lock.json`。
- 所有上游来源 SHA-256、资产对照、生成物期望哈希均在 `upstream.lock.json` 中，可逐项复核。
