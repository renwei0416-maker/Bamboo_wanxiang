# Bamboo_wanxiang（source 分支）

BambooIME 自有的万象拼音数据仓库。**`main` 分支（或由其打出的 zip）就是一套标准、完整、可直接使用的万象拼音 Base 方案；同一份 main 还带索引、九套辅助码规范源、拆分表与 Pro 模板，部署 Pro 时按所选辅助码在现场注入词库并替换拆分表。**

本分支 `source` 是**唯一手工维护的分支**：保存上游原件、规范 YAML、生成器、部署器、测试与文档。`main` 是生成物，不要直接改。计划在 GitHub 与 CNB 同名维护 `Bamboo_wanxiang`；当前是本地仓库，尚未配置远端、未推送。

## 这一版是什么

- `main` 根目录直接是万象 Base 方案（不套 `bundle/`、不套覆盖包）：96 个方案运行时文件，包含 `wanxiang.schema.yaml`、`wanxiang.dict.yaml`、T9/T9i、全部 lua/opencc 资源，以及 BambooIME 增量词库 `wanxiang_bamboo.dict.yaml`。
- main 额外提供 `index.yaml`、`codes/<aux>.yaml`（9 套辅助码明文规范源，**不预注入**）、`chaifen/chaifen_<aux>.txt`（9 份拆分表）与 `variants/wanxiang-pro/`（4 份 Pro 模板）。
- 两个部署目标：`wanxiang-base`（根目录 Base，96 文件）与 `wanxiang-pro`（+`--aux <aux>`：公共文件 + Pro 模板 + 部署时生成的 7 个 `.pro.dict.yaml` + 把所选拆表放到 `lua/data/chaifen.txt`，共 84 文件）。
- T9/T9i 是 Base 运行时的一部分，默认配置只启用 `wanxiang`，不设独立部署目标。要使用 T9/T9i，在部署目录的 `default.yaml` 中把 `schema_list` 对应的 `wanxiang_t9` / `wanxiang_t9i` 行取消注释（或自行加入该条），重新部署后再切换方案；仅打开文件不会让它们出现在方案菜单里。上游 Base 里 T9/T9i 引用的 `wanxiang_lite` 不存在，本仓库改为 `wanxiang`。
- 旧版 `bundle/`、`profiles.json`、`pro-*` 11 个部署配置、`apply` 状态机、部署器进 main、预存/生成覆盖包等设计已整体撤销并清理；旧 `dist/` 产物不再保留。

## 分支模型

| 分支 | 内容 | 是否手改 |
| --- | --- | --- |
| `source` | 上游原件、辅助码规范 YAML、生成/部署/迁移工具、测试、文档模板、锁文件 | 是，唯一手改处 |
| `main` | 标准 Base 方案运行时 + `index.yaml`、`codes/`、`chaifen/`、`variants/` + README/NOTICE/LICENSE/manifest（由 `build.py main` 生成） | 否，重新生成 |

两端最终都以 `main` 为默认/主交付分支，同时保留 `source` 供审计、重建与升级。

## 快速开始（维护者）

要求 Python 3.9+，只用标准库。在 `source` 分支根目录执行：

```powershell
python -m unittest discover -s tools/tests -v
python tools\migrate_aux.py --check
python tools\build.py check-source

# 生成 main 内容（--out 必须是空目录或不存在；重新生成前先清掉旧 dist\main）
python tools\build.py main --out dist\main
python tools\build.py verify --main dist\main --full
python tools\build.py zip --main dist\main --out dist\Bamboo_wanxiang-0.2.0.zip
```

`migrate_aux.py --check` 核验九套辅助码 YAML/拆表与上游 CSV 的派生结果一致；`check-source` 核验锁文件与上游哈希、规范源、Pro 模板和根文档元数据。`verify --full` 会渲染 `wanxiang-base`（96 文件）与九个 `wanxiang-pro --aux`（各 84 文件），把 63 个生成的 Pro 词库与 9 份拆分表逐个对照 `upstream.lock.json` 的 `generated_reference`（约 85 秒）。`unittest` 约 30 秒，只在系统临时目录生成/清理测试 main，不联网、不触真实 Rime 目录。

`main` 里不带部署工具（保持目录就是标准方案）；参考部署器在 source 的 `tools/deploy.py`：

```powershell
python tools\deploy.py list --main dist\main
python tools\deploy.py render --main dist\main --target wanxiang-base --out .\out-base
python tools\deploy.py render --main dist\main --target wanxiang-pro --aux zrm --out .\out-zrm
python tools\deploy.py verify --main dist\main --target wanxiang-pro --aux zrm --dir .\out-zrm
```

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
  bamboo/                   version.txt（本仓库版本 0.2.0）、wanxiang_bamboo.dict.yaml
  templates/README.main.md  main 根 README 模板
docs/                       意图、架构、数据、部署、差异、验证、维护
tools/
  build.py                  生成 main、校验清单/全量渲染、确定性 zip
  deploy.py                 参考部署器（留在 source；main 不包含）
  migrate_aux.py            CSV -> YAML 规范源迁移/一致性核验
  yaml_subset.py            辅助码 YAML、辅助码汇总 index 与 main index.yaml 的读写
  tests/                    test_source.py、test_deploy.py（标准库 unittest）
  upstream/aux_go.py        上游 v18.4.3 注入脚本，仅作对照/来源，部署器不调用
upstream.lock.json          上游来源、资产对照、63+9 个参考哈希
LICENSE / NOTICE.md         上游与项目许可、署名
```

## 关键事实与约束

- 上游数据基准是 **v18.4.3 标签树**（commit `a163bd276ce96b569d9b3b76402460dd68f6ae26`，归档 `v18.4.3.zip`，30,192,571 B，SHA-256 `431a1b28…`）。GitHub v18.4.3 Release 的 `rime-wanxiang-base.zip`、`wx`、`zrm` 三个资产内嵌旧快照，另七个 Pro 整包与标签树一致；Release 资产只记录对照，不用于生成。见 [`docs/DATA_AND_VARIANTS.md`](docs/DATA_AND_VARIANTS.md) 与 [`docs/UPSTREAM_DIFF.md`](docs/UPSTREAM_DIFF.md)。
- Base 的 `wanxiang_t9.schema.yaml`、`wanxiang_t9i.schema.yaml` 引用了不存在的 `wanxiang_lite`，本仓库改为 `dictionary: wanxiang`；`wanxiang_t9i` 还引用官方 librime 1.19.0 不带的 `t9_processor`（上游“元书T9处理器”）：隔离探针中候选仍可出，但官方内核日志有创建处理器错误，详见 [`docs/VERIFICATION.md`](docs/VERIFICATION.md)。
- 不修改上游辅助码数据、词条内容、词频、schema id 或方案算法。Pro 的 7 个词库只在部署时从 main 的公共 Base 词库注入生成（规则逐条对照上游 `aux_go.py`），拆分表取所选版本的 `chaifen/chaifen_<aux>.txt`。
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
- [署名与许可](NOTICE.md)

## 许可

上游万象材料与项目新增内容均按 **CC BY 4.0** 提供；再分发请保留 `NOTICE.md`、`LICENSE`。本项目不是 amzxyz 的官方仓库，不对上游作任何背书表述。
