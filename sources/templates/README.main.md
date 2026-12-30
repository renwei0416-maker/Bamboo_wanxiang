# Bamboo_wanxiang {{BAMBOO_VERSION}} · main 标准方案包

这是可直接部署到 Rime/小狼毫用户目录的**万象拼音 Base 标准根**。`main` 分支根目录本身就是完整方案：`default.yaml`、`wanxiang*` 方案与九份 Pro 模板、`lua/`、`opencc/`、`dicts/`、`colors/` 等运行时文件都在这里。没有 bundle、覆盖包或 profiles 中间层。

- **方案版本**：Bamboo_wanxiang `{{BAMBOO_VERSION}}`
- **万象基准**：上游 `amzxyz/rime-wanxiang` v18.4.3（`{{WANXIANG_VERSION}}`，commit `{{UPSTREAM_COMMIT}}`）
- **内置词库快照**：`rime-wanxiang-data` `{{DICTS_SNAPSHOT_COMMIT}}`（`{{DICTS_SNAPSHOT_DATE}}` 同步）
- **许可证**：上游 CC BY 4.0，见 [NOTICE.md](NOTICE.md) 与 [LICENSE](LICENSE)

## 直接部署 Base

1. 关闭正在使用该用户目录的 Rime/小狼毫进程（或确认部署会触发其重新加载）。
2. 把本目录的**全部内容**复制到小狼毫的用户资料目录；不要另建一层 `Bamboo_wanxiang/` 外壳。通常该目录是 `%APPDATA%\Rime`，实际以“小狼毫 → 用户资料夹”为准。
3. 不要删除目录中已有的 `*.userdb/`（用户词典）或自己的自定义文件。若覆盖时提示同名文件，确认是旧版方案文件后再替换。
4. 启动小狼毫并执行“重新部署”。默认 `default.yaml` 只启用 `wanxiang`，应能直接用默认方案输入。
5. 不满意时可回退：覆盖前备份用户目录（至少保留 `default.yaml`、`installation.yaml`、`*.custom.yaml` 和 `*.userdb/`）。

本仓库不是安装器，也不由构建脚本改写你现有的小狼毫设置。

## 目录里有什么

| 路径 | 作用 |
| --- | --- |
| `default.yaml`、`wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml` | 默认选择与 T9/T9i 方案定义 |
| `wanxiang*.schema.yaml`、`wanxiang*.dict.yaml` | 主技能方案、九个 Pro 模板与词典 |
| `dicts/` | 上游 11 份内置词典 + BambooIME 自有 `BambooUpdate` 增量词库 |
| `bamboo/index.yaml`、`bamboo/codes/`、`bamboo/variants/` | 本仓库方案清单、九套辅助码与 Pro 模板元数据 |
| `bamboo/chaifen/` | 九套辅助码拆分表（生成 Pro 时使用） |
| `lua/`、`opencc/`、`colors/`、`grammar/` 等 | 万象运行时资源 |
| `bamboo/index.yaml`、`manifest.json` | 清单与交付文件 SHA-256 校验 |
| `.github/workflows/sync-dicts.yml` | GitHub 每日自动同步/镜像工作流；属于自动化元数据，不参与 Rime 运行 |

`default.yaml` 只启用 `wanxiang`。`wanxiang_t9.schema.yaml` 和 `wanxiang_t9i.schema.yaml` 文件始终随包提供，但**不是默认部署目标**：需要在 `default.yaml` 的 `schema_list` 取消对应条目的注释，保存后触发 Rime“重新部署”，才能出现并选择 T9/T9i。

T9 系列是上游原样方案，本仓库只修过通用词典引用。`wanxiang_t9i.schema.yaml` 引用的 `t9_processor` 在官方 librime 1.19.0 中会记录创建错误；隔离实测仍能出候选。若需要严格的 T9i 高级行为，请以对应版本的小狼毫实测为准，不要仅凭探针结果认定完全支持。

## BambooIME 自有词库

`dicts/` 下除 11 份上游内置词典外，还有一份 BambooIME 自有词库，随包发布与内置词典同等校验，但不属于上游万象词库：

- `dicts/BambooUpdate.dict.yaml`：BambooIME 增量词库（可保持空词条）。`wanxiang.dict.yaml` 默认在 `import_tables` 中导入 `dicts/BambooUpdate`，Pro 的 `wanxiang_pro` 模板则导入由当前辅助码生成的 `dicts/BambooUpdate.pro`，所以 Base、T9/T9i（使用 wanxiang 词库）与 Pro 都会读取；它是默认导入的核心层，不能在客户端的词库管理里取消。唯一手工维护位置是 `source` 分支的 `sources/bamboo/BambooUpdate.dict.yaml`。

该词库的 `version` 字段由本包版本号渲染，不是上游词表的版本号。

`BambooPopular` 网络新词（由 `sources/bamboo/BambooPopular.dict.yaml` 生成，数据来自 SogouPopularDict 的累计词表）**不再随 `main` 包或 zip 发布**，只随 `extra-dicts` 分支与词库 Release 提供；它不是内置词库，默认不被任何方案导入。需要时可在 BambooIME 客户端的词库管理里下载并启用，来源与许可见 `NOTICE.md`。

## 九个 Pro 变体：部署时生成，不预提交

`main` 自带 Pro 的九份模板与运行时公共文件，但**没有预生成九套或任何一套 `dicts/*.pro.dict.yaml`**。需要某个辅助码的 Pro 方案时，在自己的维护目录用本仓库源码（`source` 分支）现场渲染到一个**空输出目录**：

```powershell
python tools/deploy.py render --main <main目录> --target wanxiang-pro --aux zrm --out <空目录>
```

`--aux` 可取 `zrm`（自然码）、`wx`（小鹤）、`moqi`（魔奇）、`flypy`（飞扬）、`tiger`（虎码）、`wubi`（五笔）、`hanxin`（汉心）、`shouyou`（手悠）、`shyplus`（双形+）。该命令：

- 复制公共运行时文件，并用 `bamboo/variants/wanxiang-pro/` 下四份模板覆盖；
- 按 `bamboo/codes/<aux>.yaml` 给 `cuoyin`、`diming`、`duoyin`、`jichu`、`mingren`、`yiren`、`zi` 七份核心词库与 `BambooUpdate` 增量词库注入该辅助码的编码，生成八份 `dicts/*.pro.dict.yaml`；
- 将 `bamboo/chaifen/chaifen_<aux>.txt` 放到输出的 `lua/data/chaifen.txt`。

把这一个空目录**作为完整用户目录**部署。`wanxiang_pro` 默认辅助码选项仍是自然码；`--aux` 不会自动改你已有的用户配置，选择别的辅助码后请在方案设置里切换对应选项。不要将九个变体叠加到同一个目录。

没有预提交 Pro 词库，是因为它们体积较大且可由固定数据确定性生成；`build` 的 `verify --full` 会对九个变体的生成结果逐个校验，而不是把它们当成仓库文件交付。

## 数据、版本与每日同步

- 九套辅助码、拆分表与 Pro 模板来自万象 `v18.4.3` 固定提交，只随 Bamboo 版本发版更新，不在每日更新范围内。
- 11 份内置词典数据（`sources/upstream/base/dicts/*.dict.yaml`）来自 `amzxyz/rime-wanxiang-data` 的 `wanxiang` 分支。本仓库通过 GitHub Actions `sync-dicts` 每日 03:43（Asia/Shanghai）检查一次：校验通过才自动提交到 `source`、重建 `main` 与标准发布 zip、同步 `extra-dicts` 分支，并把三个分支原样镜像到 GitHub 与 CNB。上游未变时不会产生空提交；失败时保留上一次验证通过的版本，不发布半成品。也可在 GitHub 手动运行该 workflow。
- 同一次 `sync-dicts` 还会检查 <https://github.com/ASC8384/SogouPopularDict>（MIT）的累计词表，变化时重新生成 `sources/bamboo/BambooPopular.dict.yaml` 并随 `extra-dicts` 分支发布。该数据源抓取或校验失败时只记录 warning，保留上一次的 `BambooPopular`，不影响万象词库同步。
- 自动同步只改词典数据和 `upstream.lock.json`、重建 `main`，**不提高 Bamboo 的版本号**。方案版本只在人工发布新版本时变化。当前内置词典快照见上面的“内置词库快照”一行，精确提交与每个文件 SHA-256 见本包 `index.yaml` 和 `manifest.json`；九套 Pro 的参考哈希记录在 `source` 分支的 `upstream.lock.json`。
- 每天只保证稳定版本的词典数据保持最新，不会自动改为跟踪上游的 `main`/`latest` 方案码。`{{BAMBOO_VERSION}}` 的运行时方案、模板和脚本始终是固定快照。

## 附加分类词库：默认不启用

`extra-dicts` 分支提供七份可选、独立分类的附加词典数据及目录（`shici`、`wuzhong`、`huaxue`、`yaopin`、`yixue`、`fangyan`、`taifeng`），来自 `rime-wanxiang-data` 的 `extra-dicts.json`/`extra-dicts/`；另附由 BambooIME 同步生成的 `dicts/BambooPopular.dict.yaml`。它们不是第二套方案；七份上游分类词库与 `BambooPopular` 都不放入 `main`，默认也**不会被 Rime 加载**。

需要时取用其中某个 `.dict.yaml` 及对应目录信息，把文件放到 Rime 用户目录可加载的位置，并在**自己的**方案词典的 `import_tables` 中引用；这属于自定义集成，可能触发重新部署与重新计算词频。请自行保留原方案配置备份。也可从 GitHub 或 CNB 分支页面浏览/下载：

- GitHub：`https://github.com/renwei0416-maker/Bamboo_wanxiang/tree/extra-dicts`
- CNB：`https://cnb.cool/renwei.co/Bamboo_wanxiang/-/tree/extra-dicts`

## 校验

```powershell
python tools/build.py verify --main <main目录> --full
```

`manifest.json` 记录 124 个交付文件（运行时、资源、说明与 `bamboo/` 元数据）的 SHA-256，不包含 `manifest.json` 自身和 `.github/` 下的自动化文件；`bamboo/index.yaml` 记录版本、条目、文件数与词典快照。发布 zip 内的 125 个条目都有 `Bamboo_wanxiang-<版本>/` 前缀，解包后应与 `main` 根（除仅用于 GitHub 自动化的 `.github/`）逐字节一致。`main` 没有本仓库的 `tools/`、`sources/` 与开发文档；需要运行校验或生成 Pro 时，请使用 `source` 分支的源码检出，并在其中把 `<main目录>` 指向已检出/解压的 `main`。

## 来源与许可

万象上游为 `amzxyz/rime-wanxiang`（tag `v18.4.3`）与词库仓库 `amzxyz/rime-wanxiang-data`；原始许可证、署名与改动说明见 [NOTICE.md](NOTICE.md)、[LICENSE](LICENSE)。本仓库是独立分发的方案打包与生成工具，不代表上游官方认可。
