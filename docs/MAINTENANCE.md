# 维护、升级与发布

## 日常修改

1. 始终在 `source` 分支改。上游原件放 `sources/upstream/`，辅助码源/拆分表放 `sources/auxiliary/`，版本放 `sources/bamboo/version.txt`，模板放 `sources/templates/`。
2. 改动后：
   ```powershell
   python -m unittest discover -s tools/tests -v
   python tools\migrate_aux.py --check
   python tools\build.py check-source
   python tools\build.py main --out build\tmp\main-check
   python tools\build.py verify --main build\tmp\main-check --full
   ```
3. 如改 README/NOTICE 模板、辅助码、Pro 模板、schema/dict/lua 等会进入 main 的内容，必须重新生成 `dist/main` 与 zip（先确认旧目录可删，再删）。`dist/`、`build/` 不入 source 版本库。
4. 不手工改 `main` 分支文件；任何生成物与 `source` 不一致时，以 `source` 重新 build 并 diff 修复源。
5. `upstream.lock.json` 的 hash/备注若随改动更新，必须重跑 `check-source`；不要只改文档声称某 hash 而实际文件未变。

## 从 main 已有内容更新 main 分支（本地）

main 是独立根提交的生成分支，不与 source 共享历史。首次已按此建立；后续发布推荐在旧 main 上追加普通提交（线性、可快进推送），例如：

```powershell
# 在 source 根目录，确认 dist\main 是刚生成并通过 verify --full 的内容
git worktree add ..\Bamboo_wanxiang-main main
# 清空 worktree 中除 .git 的内容，把 dist\main\*（含隐藏文件）复制进去
# 在该 worktree：git add -A；git commit -m "chore: 重新生成万象方案数据（v0.2.x）"
git worktree remove ..\Bamboo_wanxiang-main
```

首次/重建 main 若要保留独立根而不带旧历史，可在临时目录 `git init`、`git add -A`、`git commit`、再把其 commit fetch 进主仓并 `git update-ref refs/heads/main <new-commit>`（旧 main 仍可由 reflog/对象找回）。这种“换根”之后首次推远端 main 需要 `--force-with-lease`，要与远端核对并取得授权；`source` 分支永远不要 force。

提交信息保持中文、单行或短正文，说明是重新生成而非手改。推送 `main`、`source`、`extra-dicts` 到 GitHub/CNB 需用户明确授权与已配置凭据。仓库地址为 <https://github.com/renwei0416-maker/Bamboo_wanxiang> 与 <https://cnb.cool/renwei.co/Bamboo_wanxiang>；本地已配置 `origin` 与 `cnb` 两个远端。

## 每日词典同步（自动）

`.github/workflows/sync-dicts.yml` 在 GitHub 的 `main` 上每日运行（cron 19:43 UTC，约北京时间 03:43），也可手动 `workflow_dispatch`。它在一台 runner 中完成：

1. 用 `tools/sync_dicts.py fetch --cache <dir>` 抓取 `amzxyz/rime-wanxiang-data@wanxiang` 的 11 份内置词典与 `extra-dicts.json` 的 7 份可选白名单，并逐文件校验大小、SHA-256 与 Rime 词典结构。缓存目录不入库。
2. `apply --cache <dir> --out <out>` 生成新 main、zip 与 extra-dicts 树；比较内容决定是否更新。无变化时仍保留快照用于镜像。
3. 若 `source` 的词典或锁快照变化，提交并推送；用新 source 构建 main，force-with-lease 更新生成分支（保留 main 独立线性历史），另以独立根提交更新 `extra-dicts`。不改方案版本号，不创建 tag/Release。
4. 将三个分支引用镜像到 CNB：跳过已经相同的内容（包括无变化／仅提交元数据变化）；不同时 `-f` 更新。两端对象在同一临时仓库内复制，CNB 只作为镜像，不单独从 CNB 发起同步。

首次启用需在 GitHub 仓库 Secrets 中设 `CNB_TOKEN`（对 `renwei.co/Bamboo_wanxiang` 有写权限的 CNB 访问令牌）；不写进源码、日志或提交。CNB 仓库的默认分支为 `main`。若 GitHub Actions 被禁用或仓库不可达，CNB 上保留最后一次同步成功的三个分支。

本地人工演练同步（不推远端）：

```powershell
python tools\sync_dicts.py fetch --cache build\tmp\sync-data
python tools\sync_dicts.py apply --cache build\tmp\sync-data --out build\tmp\sync-out
```

`apply` 输出 `result.json`，包含上游 commit、两边变化标志和生成路径。网络抓取依赖系统有效 CA；若本机 Python 的根证书过期，可像本次一样通过标准 `SSL_CERT_FILE` 指向独立下载的当前 CA 包（不要关闭 TLS 验证；GitHub Actions 自带有效证书）。

## 扩展词库 Release（自动）

`.github/workflows/release-extra.yml` 在 GitHub 的 `main` 上每日运行（cron 20:17 UTC，约北京时间 04:17，位于 03:43 的同步之后），也可手动 `workflow_dispatch`。它导出 `origin/extra-dicts`（或输入 `extra_ref`）的提交到临时目录，运行全部单元测试后执行 `tools/release_extra.py publish --target-commit <导出提交>`，非 dry-run 再执行 `check`：

1. `extra-dicts` 的 `catalog.json`、7 份 `dicts/<id>.dict.yaml`、`LICENSE`、`NOTICE.md` 是唯一输入；词库资产为原字节，文件名为 `<id>-<sha256 前 12 位>.dict.yaml`，清单为 `wanxiang-extras.json`（`bamboo.wanxiang.extra-manifest/1`）。
2. 双端 latest 清单摘要都等于本地内容摘要时不创建 Release、不上传资产、不改 latest；仅修改 `generated_at`/`synced_at` 或重复运行不触发发布。
3. 摘要变化时创建 `extra-dYYYYMMDD-<digest 前 12 位>` 的新 Release 并更新双端 latest；未变化词库沿用旧标签 URL，仅上传变化词库到新标签。没有可复用旧版本（首次发布、两端不一致）时全部 7 份上传到新标签。
4. 仅一端 latest 落后（例如上次发布在另一端失败）时，重跑只在落后端补齐健康端标签的清单与缺失资产并更新 latest，不新建标签。
5. 已有同标签 Release 的清单字节不一致、或同名资产校验不一致时，发布在任何上传前失败；工具不覆盖、不修改、不删除任何已发布资产或 Release。历史标签的清单与资产长期可用于固定版本或回退，latest 不做自动回滚（详见 [`EXTRA_RELEASES.md`](EXTRA_RELEASES.md)）。

需要的凭据：`GITHUB_TOKEN` 由 Actions 内置（workflow 声明 `permissions: contents: write`）；`CNB_TOKEN` 为仓库 Secret，需对 `renwei.co/Bamboo_wanxiang` 有写权限。发布使用 GitHub REST API 与 CNB OpenAPI（Bearer 鉴权；资产经 `asset-upload-url` → 上传 → 校验三步）。日期可用 `workflow_dispatch` 输入 `date` 或本地 `--date` 指定；`dry_run=true` 只读取并打印计划。本地演练（不写远端）：

```powershell
python tools\release_extra.py build --extra-dir build\tmp\extra-dicts --out build\tmp\extra-out
python tools\release_extra.py check --extra-dir build\tmp\extra-dicts
python tools\release_extra.py publish --extra-dir build\tmp\extra-dicts --dry-run
```

## 升级上游（rime-wanxiang 新标签）

升级必须按“先证据、后源文件、再生成验证”的顺序：

1. **确认标签/commit 与标签树归档**。取 `https://api.github.com/repos/amzxyz/rime-wanxiang/git/ref/tags/<tag>`（annotated tag 需再取 tag 对象）、`https://codeload.github.com/amzxyz/rime-wanxiang/tar.gz/refs/tags/<tag>`，记录归档字节数与 SHA-256。
2. **核对 Release 资产一致性**。下载对应 `rime-wanxiang-*.zip`、解压抽查/全量比较 `version.txt`、schema、词典、lua、模板与标签树派生结果。不能假设 Release = 标签（v18.4.3 已有三个资产是旧快照）。把证据写入 `upstream.lock.json` 的 `release_asset_evidence`/`aux_asset_tag_consistency`。
3. **更新 `sources/upstream/base/`**。按当前锁文件的选取规则（运行时所需文件集合 + 上游 README/AGENTS 留档；不含上游 docs/.github/模板/Pro/Lite 专有文件）从新标签树替换。5 个 `.ocd2` 可能只有编译产物：从上游工作流或上游 Pro 整包核对同名文件字节，确认与标签文本源一致。逐文件与标签对照并写 hash。
4. **更新 `sources/upstream/pro/` 四模板、`wubi/chaifen.txt`、`auxiliary/aux_code.csv`、`.github/workflows/scripts/aux_go.py` 的副本**（`tools/upstream/aux_go.py` 只供对照，部署器不调用）。如上游列名/拆分规则变了，先读新 `aux_go.py`，再决定是否同步 `tools/deploy.py`。
5. **重新迁移辅助码**：`python tools\migrate_aux.py` 会从新 CSV 重写 `sources/auxiliary/`，如旧迁移产物与新 CSV/生成规则不一致，检查差异再更新；`python tools\migrate_aux.py --check` 必须通过。wubi 若上游仍为静态，更新 `sources/upstream/wubi/chaifen.txt` 并重新迁移。
6. **更新 `generated_reference` 与独立对照**。优先从**与标签一致**的九个上游 Pro 整包获取每个 `.pro.dict.yaml` 与拆表的 SHA-256（Release 不一致的版本必须以标签树/独立生成结果为准而不是旧资产）；确认九版本参考值齐全后填入锁文件。不要用“本仓库自己生成出来什么”直接当上游参考而跳过独立对照。注意：日常 `sync_dicts.py apply` 会在内置词典变化后按当前源重算当前参考，这不等于完成了上游注入算法对照；升级方案/辅助码时仍要单独核对注入规则。
7. **更新版本与文档**：`sources/bamboo/version.txt` 本仓库版本（例如 0.2.1）可递增；`index.yaml` 的 `upstream_ref/wanxiang_version` 来自源目录与锁。更新 `docs/DATA_AND_VARIANTS.md`、`UPSTREAM_DIFF.md`、`VERIFICATION.md`、`README.md` 与 `sources/templates/README.main.md` 中硬编码的数量/版本/哈希（模板里不要留 `{{` 未替换）。
8. **重跑** 单元测试、`check-source`、`main --out build\tmp\...`、`verify --full`（全量九版）、必要时隔离 Rime 探针；通过后重新生成 `dist/main` 与 zip，再更新 main 分支。旧的 `dist/main`/旧 zip 属于旧版本产物，先确认路径再删除，避免新旧混用。

锁定文件的结构由 `tools/build.py check_source()` 校验；如果解析器报字段缺失，按当前锁结构补齐而不是删掉校验代码。

## 版本与产物清单

- `source` 分支项目版本号：`sources/bamboo/version.txt`（当前 `0.3.0`），人工 bump；每日词库同步不改变它。
- `main` 分支内容版本：同一版本，出现在 `bamboo/index.yaml.version`、`manifest.json.version`、main 的 `README.md`。
- 上游方案版本：`sources/upstream/base/version.txt`（当前 `18.4.3`），`bamboo/index.yaml.wanxiang_version`。上游数据另由 `upstream.lock.json.dicts_snapshot` 锁定 commit。
- 成品 zip：`dist/Bamboo_wanxiang-<version>.zip`，顶点目录 `Bamboo_wanxiang-<version>/`、固定时间戳与条目顺序，内含 125 个条目；main 目录物理上有 126 文件，其中 `.github/` 自动化 workflow 不进 zip，`manifest.json` 不收 workflow 与自身。`verify --full` 只验证目录/full 内容，不会顺带验证 zip；打包后应再做一次解压与清单核对（见 VERIFICATION）。

## 编码与文件约定

- 文档（`.md`）、YAML、CSV、Python、模板：UTF-8 无 BOM、LF（生成的 main 文件按上游原字节/窗口约定，`.gitattributes` 固定 `* -text`）。
- `sources/upstream/base/` 保持上游字节；不要在 Windows 用会自动 CRLF 的编辑器“另存”。
- 含中文的 Windows PowerShell 脚本须 UTF-8 带 BOM；`pwsh` 构建/校验日志在 CP936 控制台下读取/重定向时注意设置编码（如 `$OutputEncoding`/`chcp 65001`）。源码本身是 UTF-8。
- Python 只使用标准库，最低版本 3.9（当前开发环境 3.12.10）。路径统一用 `pathlib`；仓库内部相对路径用正斜杠字符串。

## 排障

| 现象 | 处理 |
| --- | --- |
| `main --out` 报“输出目录必须为空/不存在” | 确认该目录是旧的临时/生成目录后清空再生成；不要直接覆盖非空目录 |
| 测试 `test_source` 报索引导出不一致 | 重跑 `python tools\migrate_aux.py`（会重写规范源）再检查；检查 `upstream.lock.json` 的 `canonical_auxiliary` 与 `generated_reference` |
| `verify --full` 报某 `.pro.dict.yaml` 哈希不符 | 对照 `upstream.lock.json.generated_reference` 中期望值，定位 `codes/<aux>.yaml` 或 `tools/deploy.py` 注入/对齐是否被改动；不要直接改 lock 迎合错误输出 |
| 中文在 PowerShell 输出乱码 | 只是控制台编码；文件本身按 UTF-8 检查（Python 脚本用 `PYTHONIOENCODING=utf-8`） |
| T9i 日志出现 `t9_processor` | 已知上游引用，官方 librime 不含该扩展；不是本仓库引入的异常，不要伪造成通过；见 VERIFICATION |
| Windows checkout 后哈希变化 | 确认 main 里 `.gitattributes` 含 `* -text`，且 clone 后运行 `git check-attr text -- <file>` 为 unset；不要把换行转换后的文件当原字节 |
| 本地有旧 `dist/main` 含 `bundle/`/profiles | 那是旧设计产物；新 build 会拒绝覆盖，验证后另行删除后重建，不要混入新 main |
| 辅助码 YAML 报 `期望 key: value` | 可能误用了 `yaml_subset.load_index`（它是九版规范索引专用）读 main 的索引；main 索引用 `bamboo/index.yaml`，要用 `load_scheme_index`/`deploy.load_index` |
| 同步报 SSL 证书过期 | 更新操作系统/CA 包；本地 Python 可用标准 `SSL_CERT_FILE` 指向当前 CA bundle，不能关闭验证 |
| 同步报白名单/词典结构错误 | 上游新增/改名了 extra-dicts 或词典头变化；先审阅上游 raw `extra-dicts.json` 与变更文件，再人工更新允许集合/解析器，不自动接受任意文件 |
| 扩展词库发布报某端 latest 摘要不符或单端滞后 | 同一内容重跑工作流；健康端 latest 已是本地摘要时进入补齐模式，只在落后端补传同一标签的缺失资产与清单，不创建新标签 |
| 扩展词库发布报同标签清单字节不一致 | 该标签已被另一份清单占用，工具拒绝覆盖；检查两端 latest 与 `extra-dicts` 内容，必要时用 `workflow_dispatch` 的 `date` 指定新的标签日期后重跑 |
| 扩展词库发布后 `check` 退出码 1 | 比较两端 latest 的 `digest` 与本地摘要；落后端执行一次发布补齐，或等待 Actions 调度/清单缓存刷新后重查 |

## 已知边界与非目标

- 参考部署器不做真实用户目录合并、备份、安装状态迁移或清理；宿主必须在自己的授权与 UI 流程里完成。
- T9i 需要含 `t9_processor` 的内核扩展，官方 librime 探针只验证了候选可出/词典加载，不声称该扩展组件被加载。
- 九个 Pro 模板的“自然码默认”是上游行为；非自然码的实际选项切换由宿主/用户配置负责。
- 有 CI：每日词典同步与双平台镜像；`extra-dicts` 摘要变化时自动发布独立的扩展词库 Release（不 bump 方案版本，不改 `main` 内容）。方案本身的发布仍不自动进行。每次方案发布仍以本地 `unittest` + `check-source` + `--full` + 可选的隔离 Rime 探针结果为准。
