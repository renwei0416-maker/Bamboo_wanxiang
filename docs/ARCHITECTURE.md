# 架构与数据管线

## 两个分支

```text
source（手改）                                main（自动生成/同步，不手改）
上游原件 + 辅助码规范源 + 生成/部署/测试   ──build.py main──▶   标准万象 Base 方案根目录
tools + docs + lock + 模板                               + bamboo/{index.yaml,codes,chaifen,variants}
```

- `source` 是唯一的源分支。上游原件在 `sources/upstream/`，规范辅助码在 `sources/auxiliary/`，生成物一律不入 source。
- `main` 是一个**独立根提交**的生成分支（不与 source 共享历史），内容完全由 `source` 的 `tools/build.py main --out <dir>` 产出；把它放到 git worktree/临时仓库提交即可推送。`dist/` 与 `build/` 被 source 的 `.gitignore` 忽略。
- 选择“根目录直接是方案”而不是 `bundle/`：应用把 main 的运行时文件直接放进 Rime 数据目录，Rime 无需认识任何自定义封装格式。仓库自有的索引、辅助码、拆分表和 Pro 模板集中在 `bamboo/`，不占用 Rime 根命名空间；`bamboo/index.yaml` 是**额外的机器元数据**，不参与 Rime 加载。
- 第三个数据分支 `extra-dicts` 是独立根提交的孤儿分支，只提供 7 份可选分类词库与 `BambooPopular`（共 8 份）；默认不启用，不放进 main 的运行时。

## source 布局

```text
sources/upstream/base/         97 个 v18.4.3 运行时文件（其中 11 份词典由日更数据覆盖；含上游 README/AGENTS/旧 AGENTS，仅作来源）
sources/upstream/pro/          4 个 Pro 公共模板（原样保存）
sources/upstream/wubi/         五笔静态拆分表
sources/upstream/auxiliary/    aux_code.csv（原始输入）
sources/auxiliary/index.yaml   九版本索引（bamboo-aux-index/1）
sources/auxiliary/codes/*.yaml 九份明文辅助码（bamboo-aux-codes/2，未注入）
sources/auxiliary/chaifen/*.txt 九份拆分表（五笔为上游静态字节，其余由旧生成器产物迁移）
sources/bamboo/                version.txt（0.3.0）+ BambooUpdate.dict.yaml + BambooPopular.dict.yaml
sources/templates/             README.main.md、README.extra.md、NOTICE.extra.md
tools/build.py                 生成/校验/打包
tools/deploy.py                参考部署器（不进 main）
tools/sync_dicts.py            上游词库抓取、白名单校验、apply、extra-dicts 与镜像
tools/migrate_aux.py           CSV ↔ 规范源迁移/核验
tools/yaml_subset.py           辅助码 YAML 与两种 index 的子集解析/序列化
tools/upstream/aux_go.py       上游注入算法原件（仅对照）
tools/tests/                   unittest（含 test_sync.py）；不进 main
upstream.lock.json             上游来源、资产证据、72+9 个生成物 SHA-256（9 套 × 8 份 Pro 词库 + 9 份拆分表）、dicts_snapshot
docs/                          维护/架构/部署/验证等开发者文档；不进 main
```

## 生成管线（build.py）

```text
sources/upstream/base + sources/bamboo + sources/upstream/pro
        │  cmd_main
        ▼
main 目录：
  根运行时（96 文件）
    ├─ Base 源 95 个文件（去掉上游 README.md、AGENTS.md，保持相对路径）
    │    ├─ 根 wanxiang_t9.schema.yaml、wanxiang_t9i.schema.yaml：dictionary wanxiang_lite → wanxiang
    │    ├─ 根 wanxiang.dict.yaml：import_tables 的 ... 前加 - dicts/BambooUpdate
    │    └─ 其余 92 个运行时文件按上游字节复制（5 个 .ocd2 是编译产物，字节与上游 Pro 整包一致）
    └─ sources/bamboo/BambooUpdate.dict.yaml（BambooIME 自有的增量词库）；构建时复制到 main 的 dicts/ 下（BambooPopular 不进入 main）
  bamboo/
    codes/<aux>.yaml            9 份辅助码规范源（与 source 中字节一致，不注入）
    chaifen/chaifen_<aux>.txt   9 份拆分表
    variants/wanxiang-pro/      4 个 Pro 模板；wanxiang_pro.dict.yaml 仅加 - dicts/BambooUpdate.pro 导入（由当前辅助码生成）
    index.yaml                  bamboo.wanxiang.index/2
  manifest.json                 bamboo.wanxiang.manifest/3，124 个文件的 size/SHA-256
  README.md                     由 sources/templates/README.main.md 生成（无占位符残留）
  NOTICE.md / LICENSE / .gitattributes / .gitignore
  .github/workflows/sync-dicts.yml     每日同步/镜像自动化；不参与 Rime 运行
  .github/workflows/release-dicts.yml  词库滚动 Release 发布
  .github/workflows/rebuild-bamboo.yml 分支合并后重建 main/zip 的滚动工作流
```

main 目录（不含 `.github/`）物理上共 **125 文件**：96 个运行时 + `bamboo/` 的 23 个资源文件（index 1、codes 9、chaifen 9、variants 4）+ `manifest.json` + `README.md`/`NOTICE.md`/`LICENSE`/`.gitattributes`/`.gitignore`（5）。另有 `.github/workflows/` 下 3 个自动化文件（`sync-dicts.yml`、`release-dicts.yml`、`rebuild-bamboo.yml`），故含 `.github/` 共 128 个物理文件。`manifest.json` 记录除自身和仓库自动化文件之外的 **124** 个条目的路径、大小、SHA-256；文件条目按路径排序。`build.py main` 的 `files` 输出为 125（含清单自身，不含 workflow）；发布 zip 含 125 条目，不含 `.github/`。`.gitattributes` 为 `* -text` 等固定换行设置，保证在 Windows `core.autocrlf=true` 的 clone 中字节不变。main 不包含 `docs/`、`tools/`、`AGENTS.md`、任何 `.pro.dict.yaml`、`BambooPopular.dict.yaml`、`bundle/`、`profiles/`。

`bamboo/index.yaml` 顶层是标量（`format/name/version/wanxiang_version/upstream_ref/upstream_commit/upstream_url/pro_overlay_dir/aux_chaifen_target/aux_inject_separator`）加六个块列表（由严格的 `yaml_subset.load_scheme_index` 解析）。索引中的 `pro_overlay_dir`、`auxiliary[*].codes`、`auxiliary[*].chaifen` 均是从 main 根出发的 `bamboo/...` 路径：

| 键 | 当前值 | 用途 |
| --- | --- | --- |
| `deploy_targets` | 2 项：`wanxiang-base`（kind base，默认）、`wanxiang-pro`（kind pro） | 应用 UI 的 Base/Pro 选择 |
| `common_files` | 72 个相对路径 | Base 与 Pro 共用的运行时（含 lua/opencc 编译字典字典/en/混合词库/custom 公共项等） |
| `base_only_files` | 24 个路径 | Base 独有：主 schema/dict、default、7 个未注入 Base 词库、T9 三件套、t9_abbrev、custom/wanxiang.custom、custom_phrase、chaifen 目标占位、5 个 opencc 文本源 |
| `pro_overlay_files` | 4 个路径 | Pro 模板：`bamboo/variants/wanxiang-pro/` 下的 `custom/wanxiang_pro.custom.yaml`、`default.yaml`、`wanxiang_pro.dict.yaml`、`wanxiang_pro.schema.yaml` |
| `pro_generated_dicts` | 8 组 `{source,target}` | 注入器读取 main 中 `dicts/{cuoyin,diming,duoyin,jichu,mingren,yiren,zi,BambooUpdate}.dict.yaml`，写 `dicts/*.pro.dict.yaml` |
| `auxiliary` | 9 项（`aux/name/title/source_column/codes/chaifen`） | `codes` 指向 `bamboo/codes/<aux>.yaml`，`chaifen` 指向 `bamboo/chaifen/chaifen_<aux>.txt`；顺序 `wx,moqi,flypy,zrm,tiger,wubi,hanxin,shouyou,shyplus` |

`index.yaml` 必须和生成的目录一致，`cmd_main` 与测试都会检查：96 = 72+24，4 个 overlay 存在，8+9 个生成/辅助输入存在，没有 Base 作为“额外文件”遗漏。

### 上游基准与锁文件

`upstream.lock.json`（`bamboo.upstream.lock/2`）记录：上游 tag、commit、归档 SHA-256、原始资产证据（Release 资产与标签不一致的说明）；97 个 Base 来源逐文件哈希（或选取清单）；Pro 模板、wubi 拆分表、CSV、`aux_go.py` 的来源与哈希；`generated_reference.pro_dicts[aux][path]` 记录 9×8 个 Pro 词库期望 SHA-256（9 套辅助码 × 7 份核心词库 + `BambooUpdate`）；`generated_reference.chaifen` 记录 9 份拆分表哈希；`dicts_snapshot` 记录当前 11 份内置词典与 7 份可选词库的 `rime-wanxiang-data` commit、抓取 URL、同步时间和白名单。`BambooPopular` 不进入 main/Base，也不在静态 `generated_reference` 中；其 `dicts/BambooPopular.pro.dict.yaml` 由客户端启用/下载时现场生成。内置词典变化后 `generated_reference` 要随当前源重算，独立上游 Pro 参考对照用于验证注入算法的等价性。`check-source` 校验锁文件与 `sources/` 现状一致。

## 部署管线（tools/deploy.py）

`deploy.py` 是**参考实现**，只读 main、只写调用方给的输出目录，不联网、不修改用户 Rime 目录、不管理安装状态。

- 解析 `bamboo/index.yaml`、`manifest.json`（核验所有被清单记录的文件哈希/大小）、辅助码 YAML；不依赖第三方库。
- `render --main <main> --target wanxiang-base --out <dir>`：向空/不存在目录写入 96 个 Base 文件；不写 index/manifest/codes/chaifen/variants 等元数据。
- `render --main <main> --target wanxiang-pro --aux <aux> --out <dir>`：
  1. 写入 72 个 `common_files`；
  2. 写入 4 个 Pro 模板（`bamboo/variants/wanxiang-pro/<相对路径>` 覆盖/补入同名目标）；
  3. 顺序处理 8 个 `pro_generated_dicts`，用 `bamboo/codes/<aux>.yaml` 的汉字→辅助码列表，对每一行词条第二列的每个 pinyin 音节按上游 `aux_go.py` 规则追加 `;辅助码`；无辅助码的读音维持原样；保留表头/注释/Tab；**不**调用 main 里的 scripts，也不读取索引指明的辅助码数据以外的内容；
  4. 把 `bamboo/chaifen/chaifen_<aux>.txt` 复制为 `lua/data/chaifen.txt`；
  5. 共 85 个方案文件（72+4+8+1）。
- `verify --main ... --target ... [--aux ...] --dir <out>`：重新渲染到临时目录（或在调用方指定下）并逐字节比较全部文件与清单，拒绝缺失、额外、被改动的文件。`--dir` 模式与渲染计划对照。
- `list --main <main>`：列出两个 target 与九种 aux 的标题/标识，供集成方构造向导。
- 部署器不写 `walla`、`installation_id` 之类状态；是否合并已存在的用户配置、备份、回滚、升级由宿主应用负责。

### 为什么 Pro 是 85 个文件

Pro 使用 `wanxiang_pro.schema.yaml`/`wanxiang_pro.dict.yaml`/Pro `default.yaml`，不加载 Base 主 schema、Base 主词库、Base 未注入词库、T9/T9i、custom/wanxiang.custom、custom_phrase、opencc 文本源、占位的 `lua/data/chaifen.txt`；这些是 `base_only_files` 的 24 项。Pro 真正需要的是 72 个公共运行时 + 4 个 Pro 模板 + 8 个注入词典 + 所选拆分表（覆盖公共中不存在的 `lua/data/chaifen.txt`）= **85**。`common_files` 含 Base 的 `dicts/BambooUpdate.dict.yaml`，但 Pro 模板只导入生成的 `dicts/BambooUpdate.pro`；`common_files` 不含任何将被生成的 `.pro.dict.yaml`，也不含 Base 的七份核心词库。

## 辅助码与拆分表

- 九版：`wx`（万象）、`moqi`（墨奇）、`flypy`（野鹤）、`zrm`（自然码）、`tiger`（虎码首末）、`wubi`（五笔前2）、`hanxin`（汉心码）、`shouyou`（首右）、`shyplus`（首右Plus）。
- `sources/auxiliary/index.yaml`（`bamboo-aux-index/1`）是九版规范源索引，字段 `id/aux/name/title/codes/chaifen/source_column`。`sources/upstream/auxiliary/aux_code.csv` 仅作为迁移与核验输入（列为各版本源列，单字到 `;` 分隔码）。
- `bamboo/codes/<aux>.yaml` 是**明文** YAML（`bamboo-aux-codes/2`），每个汉字键对应一个码列表（列表元素 = 一次读法；注入时 `;` 拼接）；保持字序，不排序、不去重、不改内容。未被注入到 main 中的任何词典；部署器在渲染 Pro 时读它。JSON 不是交付格式（旧设计曾把 codes 编译成 JSON，已取消）。
- 拆分表：`bamboo/chaifen/chaifen_<aux>.txt` 原样复制。五笔是上游静态表（`write_chaifen_files` 跳过 wubi）；其余八个由上游旧生成器迁移得到，与上游整包/参考哈希一致。
- Pro 四个模板九版共用；`custom/wanxiang_pro.custom.yaml` 默认选中“自然码”。**所选辅助码只决定注入码和拆分表，不会自动改用户配置中的辅助码选项**；应用/用户需在首次选择后设置实际辅助码（或在用户配置里写对应项）。这继承上游 Pro 整包的行为。

## T9/T9i 与 BambooIME 增量词库

- T9/T9i 是 Base 的一部分，随 main 根运行时交付；默认 `default.yaml` 的 `schema_list` 只有 `wanxiang`，所以它们不会抢默认方案。要用时在部署目录的 `default.yaml` 中取消对应行注释并重新部署，让 Rime 维护编译词典后切换；仅保留文件并不会出现在方案菜单。`wanxiang_t9.schema.yaml`/`wanxiang_t9i.schema.yaml` 的词典引用必须指向 Base 中存在的 `wanxiang` 主词库；上游 Base 包里写的 `wanxiang_lite` 不存在于该子集，故有两行修正。
- `wanxiang_t9i.schema.yaml` 引用 `t9_processor`（上游的元书 T9 处理器），官方 librime 1.19.0 不含该处理器。保留上游引用，不伪造组件；在官方 librime 上可能记录创建处理器错误，但 T9i 的词典/候选仍可工作（`VERIFICATION.md` 记录隔离探针结果和日志）。部署到含该处理器的定制内核时无需改方案。
- `dicts/BambooUpdate.dict.yaml`：`name: BambooUpdate` 的增量词库（允许为空骨架，即仅表头 + `...` 无词条；也可含本仓库自有词条）。Base 的 `wanxiang.dict.yaml` 默认在 `import_tables` 中导入 `dicts/BambooUpdate`，Pro 模板的 `wanxiang_pro.dict.yaml` 默认导入部署时按所选辅助码生成的 `dicts/BambooUpdate.pro`；二者都是默认导入的核心层，不能在客户端「词库管理」中取消。`BambooPopular` 不进入 main/zip，只随 `extra-dicts` 与词库 Release 提供，不默认导入；客户端「词库管理」按需下载启用后经 `bamboo.dict.yaml` 逐层导入，其 `dicts/BambooPopular.pro.dict.yaml` 由客户端在启用/下载时现场生成，不在静态 `pro_generated_dicts` 索引中。

## 每日词库同步与镜像（tools/sync_dicts.py）

- 数据来自上游 `amzxyz/rime-wanxiang-data` 分支 `wanxiang`。白名单固定为 11 份内置词典与 `extra-dicts.json` 声明的 7 份可选词库；不收紧到本仓库个别同名词库，避免上游新增的分类被遗漏。逐文件校验声明大小/哈希、Rime 词典头尾/字段/导入关系，并拒绝非白名单文件。
- `fetch` 只把上游原始字节存到调用方给的缓存目录；`apply` 从缓存更新 `sources/upstream/base/dicts/` 的 11 份内置词典，同步锁文件的 `dicts_snapshot` 并重算当前 `generated_reference`，随后构建 main/zip 与 `extra-dicts/` 树。内置词典或数据元信息变化时 main 的词典/清单/锁定快照/README 会变化；可选词库变化只进 extra-dicts；无变化时仍返回现有快照供工作流镜像。方案版本号由人工 bump，每日数据更新不递增它。内置词典直接以更新后的字节存放在 `sources/upstream/base/dicts/`（5 份已不同于 v18.4.3 标签树，6 份字节未变），旧的标签值仍可在上游归档和 Git 历史中追溯。
- GitHub Actions `.github/workflows/sync-dicts.yml` 在 GitHub `main` 上按每日 cron 运行，也支持手动触发。它只在这一份工作流里依次检查并更新 `source`（内置词典与 extra 清单）、`main`（由 source 构建并 `--force-with-lease` 更新，保留 main 作为独立生成分支的线性历史）、`extra-dicts`（独立根提交的 7 份白名单词库 + `BambooPopular`），然后把同三个分支镜像到 CNB。三分支推送按分支独立原子执行；CNB 无变化仍会校验并同步。镜像使用仓库 Secret `CNB_TOKEN`，从不写入日志或提交。
- 自动同步不会改动 `source` 的 `tools/`、辅助码规范源、Pro 模板或运行时方案代码，也不会自动发 tag/Release。更新方案或辅助码仍需人工修改、验证、发布。

## 安全与确定性

- 生成过程只读 source/写指定 out、禁止覆盖非空 out；zip 用固定时间戳/权限或不含绝对路径，重复生成字节一致（除非版本/模板变化），并附 SHA-256。
- 所有哈希、模板占位符、索引与文件集合由 unittest 与 `verify --full` 覆盖；`verify` 不访问网络。`sync_dicts` 的单测使用本地合成缓存与裸仓库，不联网。
- 真实用户目录与服务绝不由生成器/部署器/测试触碰。需要 Rime 行为验证时使用隔离数据根和独立探针，见 `VERIFICATION.md`。
