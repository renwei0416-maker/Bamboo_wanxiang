# NOTICE：来源、署名与许可

本仓库 `Bamboo_wanxiang` 由 BambooIME 项目维护，提供**一套标准万象拼音 Base 数据（`main`）**以及辅助码规范源、拆分表和部署时生成 Pro 的参考工具。它**不是** amzxyz 的官方仓库，也不代表上游万象拼音项目或任何上游作者对本项目的认可。

## 上游项目与许可

### 1. `amzxyz/rime-wanxiang`

- 仓库：<https://github.com/amzxyz/rime-wanxiang>
- 采用标签：[`v18.4.3`](https://github.com/amzxyz/rime-wanxiang/releases/tag/v18.4.3)，标签对应提交 `a163bd276ce96b569d9b3b76402460dd68f6ae26`。
- 基准来源：**v18.4.3 标签树归档** `v18.4.3.zip`（30,192,571 B，SHA-256 `431a1b281eaba83d236671875ab525bedc6d583cac5bb362a80eb67bbc7802de`）。GitHub Release 的 `rime-wanxiang-base.zip`、`wx`、`zrm` 三个资产内嵌旧快照（如 `version.txt` 18.4.2），另七个 Pro 整包与标签树一致；Release 资产在本仓库只作来源记录/对照，不用于生成。详见 `upstream.lock.json` 与 `docs/DATA_AND_VARIANTS.md`。
- 许可：**Creative Commons Attribution 4.0 International（CC BY 4.0）**。许可证原文在仓库根 `LICENSE`（取自标签 `LICENSE`；SHA-256 `9e5f1b3c610b9c2da5c313bf81d577a7d1acec686bdb0384edefa6df0f90cd94`）。
- 上游材料在本仓库的存放：
  - `sources/upstream/base/`：标签运行时子集 97 个文件（其中 11 份词典由日更上游数据更新，5 个 `opencc/wanxiang/*.ocd2` 为上游工作流编译产物，其余文件与标签一致；具体以 `upstream.lock.json` 为准）。
  - `sources/upstream/pro/`：Pro 公共模板 `default.yaml`、`wanxiang_pro.schema.yaml`、`wanxiang_pro.dict.yaml`、`custom/wanxiang_pro.custom.yaml`。
  - `sources/upstream/wubi/chaifen.txt`：五笔静态拆分表；与标签树 `custom/wubi_chaifen.txt` 相同，取自上游五笔 Pro 整包。
  - `sources/upstream/auxiliary/aux_code.csv`：上游 `custom/aux_code.csv`，3,016,458 B，SHA-256 `7c53eb354fc1fc4fb7a7b87a9aea0c6204346234ed70bb36375957f80c8c7131`。
  - `sources/auxiliary/`：从 CSV 迁移、整理的辅助码规范源（YAML 明文）与拆分表。
  - `tools/upstream/aux_go.py`：上游 `.github/workflows/scripts/aux_go.py`，13,723 B，SHA-256 `5cdfc95e4023ab4cd1577fe528f23b5da589c20b70279666917dc531a5485123`；仅作来源记录与算法对照，部署器不调用它。
  - 九个上游 `rime-wanxiang-<aux>-fuzhu.zip` 只作对照与 `upstream.lock.json` 记录，不再分发。
- 上游 `README.md`、`AGENTS.md` 留在 `sources/upstream/base/` 供追溯，**不进入 main**；其中的赞助、交流群或维护习惯不构成本仓库的约定。

### 2. `amzxyz/rime-wanxiang-data`

- 仓库：<https://github.com/amzxyz/rime-wanxiang-data>（上游词库数据仓库）。本仓库从它的 `wanxiang` 分支同步 11 份内置词库（写回 `sources/upstream/base/dicts/` 并进入 `main`/zip）与 7 份可选分类词库（只进 `extra-dicts` 分支）；上游 commit、逐文件大小与 SHA-256 记录在 `upstream.lock.json.dicts_snapshot`，时间点为 `synced_at`。其许可是 CC BY 4.0，另有 `LICENSE-SCOPE` 说明代码与数据的边界；本仓库只引入上述数据文件，没有引入该仓库的脚本。`extra-dicts` 分支另附的 `dicts/BambooPopular.dict.yaml` 不来自该仓库，来源见下一节。

### 3. `ASC8384/SogouPopularDict`

- 仓库：<https://github.com/ASC8384/SogouPopularDict>（搜狗输入法网络流行新词的社区收集项目），采用分支 `main`，数据文件 `data/luna_pinyin.sogoupopular.dict.yaml`；许可证为 **MIT**（以上游 `LICENSE` 原文为准）。
- 本仓库用 `tools/sync_sogou.py` 读取该累计词表，生成 `sources/bamboo/BambooPopular.dict.yaml`；该文件只进入 `extra-dicts` 分支的 `dicts/`（`main` 与 zip 不含它），并由滚动词库 Release 提供下载。加工只做：丢弃注释与文件头、原样保留每个保留词条的词面/拼音/顺序、按本仓库内置全拼词库（`jichu`、`diming`、`mingren`、`yiren`、`duoyin`、`cuoyin`）去重，并重写文件头（`name`、`version`、注释）。未修改保留词条的词面、拼音或权重。
- 该文件不来自 `amzxyz/rime-wanxiang-data`，不适用 CC BY 4.0 的上游数据声明；其来源与许可以 SogouPopularDict 的 MIT 许可为准。上游词表版本与时点、去重数量与结果哈希记录在 `upstream.lock.json.sogou_snapshot`。

## 本仓库新增内容

- `tools/build.py`、`tools/deploy.py`、`tools/sync_dicts.py`、`tools/sync_sogou.py`、`tools/migrate_aux.py`、`tools/yaml_subset.py`、`tools/tests/`、`sources/auxiliary/{index.yaml,codes/,chaifen/}`（由 CSV 迁移出的规范源）、`sources/bamboo/`、`sources/templates/`、`.github/workflows/sync-dicts.yml`、`.github/workflows/rebuild-bamboo.yml`、`.github/workflows/release-dicts.yml`、`docs/`、`NOTICE.md`、构建根 `README.md` 及生成的清单为本仓库新增或改写部分。
- 除另有说明外，这些新增材料同样以 **CC BY 4.0** 提供（与随附 `LICENSE` 一致）。再分发请保留署名与许可声明。
- `BambooUpdate.dict.yaml`（BambooIME 增量词库）的骨架与注释为本仓库原创；以后加入词条时，作者需确认其来源与许可。`BambooPopular.dict.yaml` 是按 `ASC8384/SogouPopularDict` 的 MIT 许可生成的加工文件，来源与加工方式见上节。

## 对上游材料所做的修改（摘要）

1. **main 的 Base 运行时**：取标签运行时子集 95 个文件（去掉上游 `README.md`、`AGENTS.md`），在 `dicts/` 加入本仓库的 `BambooUpdate.dict.yaml`（`BambooPopular.dict.yaml` 只随 `extra-dicts` 与词库 Release 提供，不进 `main`）。其中 `wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml` 各改一行 `dictionary: wanxiang_lite` → `dictionary: wanxiang`（上游 Base 子集没有 `wanxiang_lite`）；`wanxiang.dict.yaml` 在 `import_tables` 的 `...` 前增加 `dicts/BambooUpdate`。上游 `default.yaml` 原样保留（方案列表只启用 `wanxiang`）。
2. **Pro 模板**：`bamboo/variants/wanxiang-pro/` 的 `default.yaml`、`wanxiang_pro.schema.yaml`、`custom/wanxiang_pro.custom.yaml` 与上游模板字节一致；`wanxiang_pro.dict.yaml` 只在 `import_tables` 的 `...` 前增加 `dicts/BambooUpdate.pro`（部署时由当前辅助码生成）。`dicts/BambooPopular` 不在 `main` 中，也不被任何随包方案默认导入。
3. **部署时生成**：main 不预存 `.pro.dict.yaml` 文件。参考部署器用上游 `aux_go.py` 的规则（`deploy.py` 的纯 Python 函数）从 main 里的七份核心 Base 词库与 `BambooUpdate` 增量词库、以及 `bamboo/codes/<aux>.yaml` 生成八个 `dicts/*.pro.dict.yaml`，并把 `bamboo/chaifen/chaifen_<aux>.txt` 复制为 `lua/data/chaifen.txt`。拼音、汉字、词频、词条、辅助码值、schema id 均未改动。内置词典原字节由上游数据同步而来，未手工改词条。
4. **版本**：本仓库版本号 `0.3.0` 位于 `sources/bamboo/version.txt` 与 `bamboo/index.yaml`/清单；上游方案 `version.txt` 保持标签的 `18.4.3`。词典数据时点由 `upstream.lock.json.dicts_snapshot` 记录，搜狗网络新词的来源时点由 `upstream.lock.json.sogou_snapshot` 记录。

逐类差异、数量、参考哈希与验证见 `docs/UPSTREAM_DIFF.md`、`docs/DATA_AND_VARIANTS.md`、`docs/VERIFICATION.md`。

## 名称使用

“万象拼音”“万象拼音PRO”“万象九键”“小狼毫/Weasel”“Rime”等名称的权利属于各自作者/项目。本仓库在描述兼容对象与数据来源时使用这些名称，不暗示官方隶属或背书关系。

## 合规提示

- 再分发 `main` 或 zip 时请保留其 `NOTICE.md`、`LICENSE` 与 `dicts/BambooUpdate.dict.yaml` 的来源说明（`NOTICE.md` 同时说明 `BambooPopular` 的来源）；它们已经包含在生成 main 与清单中。`BambooPopular.dict.yaml` 只随 `extra-dicts` 与词库 Release 提供，再分发时请同样保留其署名与许可。
- 不要把上游 Release 整包直接当作本仓库成品发布；本仓库 main 由 `tools/build.py` 生成，带 `manifest.json`、`bamboo/index.yaml` 及规范源。
- 如对许可或署名有疑问，以对应上游仓库在所用 ref 下的 `LICENSE` 与数据许可说明原文为准。
