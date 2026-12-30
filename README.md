# Bamboo_wanxiang（source 分支）

BambooIME 自有的万象拼音数据仓库。**`main` 分支（或由其打出的 zip）就是一套标准、完整、可直接使用的万象拼音 Base 方案；同一份 main 还在 `bamboo/` 带索引、九套辅助码规范源、拆分表与 Pro 模板，部署 Pro 时按所选辅助码在现场注入词库并替换拆分表。** 仓库同时维护 [GitHub](https://github.com/renwei0416-maker/Bamboo_wanxiang) 与 [CNB](https://cnb.cool/renwei.co/Bamboo_wanxiang)，两个平台默认 `main`。

本分支 `source` 是**唯一手工维护的分支**：保存上游原件、规范 YAML、生成器、部署器、测试与文档。`main` 与 `extra-dicts` 是数据生成物，不要直接改。当前内置词典已用 `rime-wanxiang-data@wanxiang` 的上游日更数据刷新（当前快照 `eec6c4d5…`，2026-12-29）；方案版本从 0.2.0 升到 0.3.0 是仓库布局与同步能力的改动，不是万象方案升级。

## 这一版是什么

- `main` 根目录直接是万象 Base 方案（不套 `bundle/`、不套覆盖包）：96 个方案运行时文件，包含 `wanxiang.schema.yaml`、`wanxiang.dict.yaml`、T9/T9i、全部 lua/opencc 资源，以及由 `wanxiang.dict.yaml` 默认导入的 `dicts/BambooUpdate.dict.yaml`（BambooIME 增量词库）。`BambooPopular` 网络新词（由 `sync_sogou.py` 生成）不再随 `main`/zip 发布，只随 `extra-dicts` 分支与词库 Release 提供。
- main 在 `bamboo/` 提供 `index.yaml`、`codes/<aux>.yaml`（9 套辅助码明文规范源，**不预注入**）、`chaifen/chaifen_<aux>.txt`（9 份拆分表）与 `variants/wanxiang-pro/`（4 份 Pro 模板）；`manifest.json` 仍在根。这样不占用 Rime 根命名空间。
- 两个部署目标：`wanxiang-base`（根目录 Base，96 文件）与 `wanxiang-pro`（+`--aux <aux>`：72 个公共文件 + 4 个 Pro 模板 + 部署时生成的 8 个 `.pro.dict.yaml` + 把所选拆表放到 `lua/data/chaifen.txt`，共 85 文件）。
- 上游 11 份内置词典每日同步进 `main`；`extra-dicts` 是独立孤儿分支，只放 7 份可选分类词库与 `BambooPopular`，默认不启用。`BambooPopular` 只在 `extra-dicts` 与滚动 Release 中提供，不随 `main`/zip 发布，默认不导入。每日同步不自动改方案版本；20 份词库（11 内置 + 7 扩展 + 2 BambooIME 自有：`BambooUpdate`、`BambooPopular`）由 `release-dicts.yml` 发布到双端滚动 Release `dicts`，与方案版本无关。
- T9/T9i 是 Base 运行时的一部分，默认配置只启用 `wanxiang`，不设独立部署目标。要使用 T9/T9i，在部署目录的 `default.yaml` 中把 `schema_list` 对应的 `wanxiang_t9` / `wanxiang_t9i` 行取消注释（或自行加入该条），重新部署后再切换方案；仅打开文件不会让它们出现在方案菜单里。上游 Base 里 T9/T9i 引用的 `wanxiang_lite` 不存在，本仓库改为 `wanxiang`。
- 旧版 `bundle/`、`profiles.json`、`pro-*` 11 个部署配置、`apply` 状态机、部署器进 main、预存/生成覆盖包等设计已整体撤销并清理；旧 `dist/` 产物不再保留。

## 分支模型

| 分支 | 内容 | 是否手改 |
| --- | --- | --- |
| `source` | 上游原件、辅助码规范 YAML、生成/部署/迁移工具、测试、文档模板、锁文件 | 是，唯一手改处 |
| `main` | 标准 Base 方案运行时 + `bamboo/`（索引/辅助码/拆分表/Pro 模板）+ README/NOTICE/LICENSE/manifest + 每日同步与扩展词库发布 workflow（由 `build.py main` 生成） | 否，重新生成；每日由 CI 更新词典 |
| `extra-dicts` | 独立根提交的 7 份可选分类词库 + `BambooPopular` + catalog/README/NOTICE（由 `sync_dicts.py apply` 生成） | 否，每日由 CI 更新 |

GitHub 是工作流的运行地；CNB 只镜像这三个分支，不在 CNB 单独改动。自动同步使用 GitHub Actions 的 `CNB_TOKEN` Secret 写到 CNB。词库 Release 由同仓的 `release-dicts.yml` 直接写入 GitHub 与 CNB 两个平台的滚动 Release，约定见 [`docs/EXTRA_RELEASES.md`](docs/EXTRA_RELEASES.md)。

## 快速开始（维护者）

要求 Python 3.9+，只用标准库。在 `source` 分支根目录执行：

```powershell
python -m unittest discover -s tools/tests -v
python tools\migrate_aux.py --check
python tools\build.py check-source

# 生成 main 内容（--out 必须是空目录或不存在；重新生成前先清掉旧 dist\main）
python tools\build.py main --out dist\main
python tools\build.py verify --main dist\main --full
python tools\build.py zip --main dist\main --out dist\Bamboo_wanxiang-0.3.0.zip
```

`migrate_aux.py --check` 核验九套辅助码 YAML/拆表与上游 CSV 的派生结果一致；`check-source` 核验锁文件与上游哈希、规范源、Pro 模板、根文档元数据与当前词典快照。`verify --full` 会渲染 `wanxiang-base`（96 文件）与九个 `wanxiang-pro --aux`（各 85 文件），把 72 个生成的 Pro 词库（9 套 × 8 份）与 9 份拆分表逐个对照 `upstream.lock.json` 的 `generated_reference`（约 85 秒）。`unittest` 只在系统临时目录生成/清理测试 main；使用本地合成缓存的同步测试不联网，不触真实 Rime 目录。

同步上游词典（不修改真实用户目录）：

```powershell
python tools\sync_dicts.py fetch --cache build\tmp\sync-data
python tools\sync_dicts.py apply --cache build\tmp\sync-data --out build\tmp\sync-out
```

`apply` 仅在内置词典、锁快照或数据元信息有变化时修改 `source`，并生成新的 main/zip/extra-dicts 树与结果清单。带 `--sogou-cache <目录>`（由 `sync_sogou.py fetch --out <目录>` 生成）时还按词面剔除与 6 份正常全拼内置词库（`cuoyin`、`diming`、`duoyin`、`jichu`、`mingren`、`yiren`）重复的词条并写出 `sources/bamboo/BambooPopular.dict.yaml`；上游或缓存校验失败时保留上一次的文件。CI 版本还负责提交、推送三个分支并把 GitHub 的引用镜像到 CNB；详见 [`docs/MAINTENANCE.md`](docs/MAINTENANCE.md)。

`main` 里不带部署工具（保持目录就是标准方案）；参考部署器在 source 的 `tools/deploy.py`：

```powershell
python tools\deploy.py list --main dist\main
python tools\deploy.py render --main dist\main --target wanxiang-base --out .\out-base
python tools\deploy.py render --main dist\main --target wanxiang-pro --aux zrm --out .\out-zrm
python tools\deploy.py verify --main dist\main --target wanxiang-pro --aux zrm --dir .\out-zrm
```

## 词库滚动 Release（dicts）

`.github/workflows/release-dicts.yml` 每日（UTC 20:17，Asia/Shanghai 04:17）及 `sync-dicts` 成功后检查 `main` 的 11 份内置词库与 `BambooUpdate`、`extra-dicts` 的 7 份扩展词库与 `BambooPopular`（`BambooPopular` 只从 `extra-dicts` 读取；`main` 若出现 `BambooPopular.dict.yaml` 会因不在白名单而被拒绝），将这些字库存入 GitHub 与 CNB 共用的滚动 Release `dicts`。内容未变时不写任何资源；工具为 `tools/release_dicts.py`（`publish` / `check` / `build-local` / `cleanup-legacy`，`publish` 支持 `--dry-run`）。

- 固定 latest 清单（匿名 GET，不经过 API）：GitHub `https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/latest/download/wanxiang-dicts.json`；CNB `https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/latest/download/wanxiang-dicts.json`。
- 清单格式 `bamboo.wanxiang.dicts-manifest/2`：`format`、`release`、`generated_at`、`license`、`upstream{repository,ref,commit}`、可选 `source_commit`、`entries[]`；条目按 id 字典序排列，含 `id`、`kind`（`builtin` / `extra` / `bamboo`）、`name`、`purpose`、`path`、`asset`、`targets{base,pro}`、`size`、`sha256`、`urls{github,cnb}`。`bamboo` 类条目的 `path`/`targets.base` 为 `dicts/<id>.dict.yaml`，`targets.pro` 为 `dicts/<id>.pro.dict.yaml`。
- 固定标签 `dicts`、非 draft、非 prerelease、GitHub latest；资产名是普通固定文件名，无哈希：20 份 `<id>.dict.yaml`（内置 11 份 + 扩展 7 份 + BambooIME 自有 2 份：`BambooPopular.dict.yaml`、`BambooUpdate.dict.yaml`）与 `LICENSE`、`NOTICE.md`、`wanxiang-dicts.json`。词库资产是上架字节，下载后校验 `size` 与 `sha256`。
- 发布顺序为先补齐字典与许可文件、匿名回读通过后再替换清单；已发布清单内容除 `generated_at` 外与候选一致时保留已发布字节。双端验证通过后清理旧 Release、旧标签与旧哈希资产。
- 客户端契约、缓存探测结论、字段约束、幂等/补齐规则见 [`docs/EXTRA_RELEASES.md`](docs/EXTRA_RELEASES.md)。

## source 目录

```text
sources/
  upstream/
    base/                   上游 v18.4.3 运行时子集（97 文件）
    pro/                    四个 Pro 公共模板
    wubi/chaifen.txt        上游五笔静态拆分表（规范源直接复用其字节）
    auxiliary/aux_code.csv  上游原始 CSV（仅来源/迁移与核验输入）
  auxiliary/
    index.yaml              九版本索引：aux、名称、标题、文件路径
    codes/<aux>.yaml        九份明文辅助码规范源（bamboo-aux-codes/2）
    chaifen/chaifen_<aux>.txt  九份拆分表
  bamboo/                   version.txt（本仓库版本 0.3.0）、BambooUpdate.dict.yaml（自有增量）、BambooPopular.dict.yaml（搜狗网络新词加工）
    dicts/                  11 份上游内置词典（每日同步的当前快照）
  templates/                README.main.md、README.extra.md、NOTICE.extra.md
docs/                       意图、架构、数据、部署、差异、验证、维护
tools/
  build.py                  生成 main、校验清单/全量渲染、确定性 zip
  deploy.py                 参考部署器（留在 source；main 不包含）
  sync_dicts.py             上游词典抓取/校验、apply、生成 extra-dicts、镜像辅助
  sync_sogou.py             SogouPopularDict 累积版抓取/校验、按内置词库词面去重、生成 BambooPopular.dict.yaml
  release_dicts.py          20 份词库打包、双端滚动 Release 发布、匿名检查与旧发布清理
  migrate_aux.py            CSV -> YAML 规范源迁移/一致性核验
  yaml_subset.py            辅助码 YAML、辅助码汇总 index 与 bamboo/index.yaml 的读写
  tests/                    test_source.py、test_deploy.py、test_sync.py、test_sync_sogou.py、test_release_dicts.py（标准库 unittest）
  upstream/aux_go.py        上游 v18.4.3 注入脚本，仅作对照/来源，部署器不调用
upstream.lock.json          上游来源、资产对照、72+9 个当前参考哈希（9 套 × 8 份 Pro 词库 + 9 份拆分表）、dicts_snapshot
LICENSE / NOTICE.md         上游与项目许可、署名
.github/workflows/sync-dicts.yml  每日同步、三分支更新与 GitHub→CNB 镜像
.github/workflows/release-dicts.yml  每日及同步完成后发布双端滚动词库 Release 并执行匿名检查
.github/workflows/rebuild-bamboo.yml  BambooIME 词库源变化后重建 main/extra-dicts，并由 release-dicts 的 workflow_run 更新滚动 Release
```

## 关键事实与约束

- 上游**方案**基准是 **v18.4.3 标签树**（commit `a163bd276ce96b569d9b3b76402460dd68f6ae26`，归档 `v18.4.3.zip`，30,192,571 B，SHA-256 `431a1b28…`）。GitHub v18.4.3 Release 的 `rime-wanxiang-base.zip`、`wx`、`zrm` 三个资产内嵌旧快照，另七个 Pro 整包与标签树一致；Release 资产只记录对照，不用于生成。**词典数据**另从 `amzxyz/rime-wanxiang-data@wanxiang` 每日拉白名单文件，当前快照由 `upstream.lock.json.dicts_snapshot` 固定；见 [`docs/DATA_AND_VARIANTS.md`](docs/DATA_AND_VARIANTS.md) 与 [`docs/UPSTREAM_DIFF.md`](docs/UPSTREAM_DIFF.md)。
- Base 的 `wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml` 引用了不存在的 `wanxiang_lite`，本仓库改为 `dictionary: wanxiang`；`wanxiang_t9i` 还引用官方 librime 1.19.0 不带的 `t9_processor`（上游“元书T9处理器”）：隔离探针中候选仍可出，但官方内核日志有创建处理器错误，详见 [`docs/VERIFICATION.md`](docs/VERIFICATION.md)。
- 不修改上游辅助码数据、词条内容、词频、schema id 或方案算法。Pro 的 8 个词库（7 份核心词库 + `BambooUpdate` 增量词库）只在部署时从 main 的公共 Base 词库注入生成（规则逐条对照上游 `aux_go.py`），拆分表取所选版本的 `bamboo/chaifen/chaifen_<aux>.txt`。词典更新只取上游原字节；本仓库自有的增量词在 `sources/bamboo/BambooUpdate.dict.yaml`（允许为空骨架），Base 的 `wanxiang.dict.yaml` 默认导入 `dicts/BambooUpdate`，Pro 模板默认导入部署时生成的 `dicts/BambooUpdate.pro`，属于默认导入的核心层，不能在客户端「词库管理」中取消。网络新词由 `sources/bamboo/BambooPopular.dict.yaml` 承载，只在客户端「词库管理」中按需下载并显式启用后才经 `bamboo.dict.yaml` 导入；它的 `dicts/BambooPopular.pro.dict.yaml` 由客户端在启用/下载时现场生成，不在 main、`extra-dicts` 或静态 `pro_generated_dicts` 索引中。
- Pro 四模板（含 `custom/wanxiang_pro.custom.yaml`）九个版本共用，默认辅助码选项仍是上游的“自然码”；辅助码版本决定注入的编码和拆分表，首次部署后需在 Rime 方案设置中选择实际辅助码，或由部署应用按选择改用户配置。
- 严禁在未获明确授权时安装/覆盖真实程序目录、启动或停止真实服务、读写真实 `%APPDATA%/BambooIME`。测试与探针只操作系统临时目录或 `build/` 下隔离目录。
- 文档 UTF-8 无 BOM、LF；含中文的 `.ps1` 脚本用 UTF-8 带 BOM；构建日志 CP936。main 的 `.gitattributes` 固定 `* -text`，避免 Windows 换行转换破坏逐字节校验。

## 文档

- [项目意图与设计决策](docs/INTENT.md)
- [架构与数据管线](docs/ARCHITECTURE.md)
- [数据、九版本规范源与上游资产](docs/DATA_AND_VARIANTS.md)
- [部署使用说明](docs/DEPLOYMENT.md)
- [与上游的差异](docs/UPSTREAM_DIFF.md)
- [验证记录](docs/VERIFICATION.md)
- [维护与升级流程](docs/MAINTENANCE.md)
- [词库 Release 与客户端契约](docs/EXTRA_RELEASES.md)
- [署名与许可](NOTICE.md)

## 许可

上游万象材料与项目新增内容均按 **CC BY 4.0** 提供；再分发请保留 `NOTICE.md`、`LICENSE`。本项目不是 amzxyz 的官方仓库，不对上游作任何背书表述。
