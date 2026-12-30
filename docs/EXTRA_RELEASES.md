# 万象词库滚动 Release 与客户端契约

GitHub 与 CNB 各维护一个滚动 Release，固定标签 `dicts`，名称「Bamboo 万象词库」，非 draft、非 prerelease；GitHub 侧保持 latest。每个 Release 收录 20 份词库（11 份内置 + 7 份扩展 + 2 份 BambooIME 自有：`BambooUpdate`、`BambooPopular`）、`LICENSE`、`NOTICE.md` 与统一清单 `wanxiang-dicts.json`，资产名均为固定普通文件名。旧版带内容摘要的不可变 Release（`extra-dYYYYMMDD-<digest12>`、`<id>-<sha12>.dict.yaml`、`wanxiang-extras.json`）不再生成，由发布器在双端校验通过后清理。

发布工具为 `tools/release_dicts.py`，工作流为 `.github/workflows/release-dicts.yml`。数据来源：内置 11 份取自 `main` 分支 `dicts/`，扩展 7 份取自 `extra-dicts` 分支 `dicts/` 与 `catalog.json`；BambooIME 自有的 2 份中，`BambooUpdate` 取自 `main` 的 `dicts/BambooUpdate.dict.yaml`，`BambooPopular` 取自 `extra-dicts` 的 `dicts/BambooPopular.dict.yaml`（不从 `main` 读取；`main` 若出现 `BambooPopular.dict.yaml` 会按白名单外文件被拒绝）；`source` 分支的 `tools/release_extra.py` 及其测试由本格式取代。

## 固定地址

| 平台 | 清单（latest） | 固定名资产（tag `dicts`） |
| --- | --- | --- |
| GitHub | `https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/latest/download/wanxiang-dicts.json` | `https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/download/dicts/<asset>` |
| CNB | `https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/latest/download/wanxiang-dicts.json` | `https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/download/dicts/<asset>` |

`<asset>` 为 20 个 `<id>.dict.yaml`（`abbrev.dict.yaml`、`cuoyin.dict.yaml`、`diming.dict.yaml`、`duoyin.dict.yaml`、`en.dict.yaml`、`jichu.dict.yaml`、`mingren.dict.yaml`、`mixed.dict.yaml`、`t9_abbrev.dict.yaml`、`yiren.dict.yaml`、`zi.dict.yaml`、`fangyan.dict.yaml`、`huaxue.dict.yaml`、`shici.dict.yaml`、`taifeng.dict.yaml`、`wuzhong.dict.yaml`、`yaopin.dict.yaml`、`yixue.dict.yaml`、`BambooPopular.dict.yaml`、`BambooUpdate.dict.yaml`）、`LICENSE`、`NOTICE.md`、`wanxiang-dicts.json`，共 23 个固定名资产。词库资产是上架字节（上游原件、扩展原件或 BambooIME 源加工字节），不重新压缩、不改换行、不改编码；`LICENSE` 与 `NOTICE.md` 取自 `main` 分支。清单内的 `urls` 永久为不带查询串的规范地址。

## 资产与元数据

`entries[]` 的 `name` / `purpose` 取发布器内置元数据表（与客户端 `DictsManifest` 的预期一致），非上游文件头解析结果。`kind` 为 `builtin`、`extra` 或 `bamboo`（BambooIME 自有词库）。`path` 固定为 `dicts/<id>.dict.yaml`，`asset` 固定为 `<id>.dict.yaml`，`targets.base` 恒等于 `dicts/<id>.dict.yaml`。`targets.pro` 对 `abbrev`、`en`、`mixed` 与 Base 相同；对 `t9_abbrev` 为 JSON `null`；对 `bamboo` 两份为 `dicts/<id>.pro.dict.yaml`；其余内置与 7 份扩展为 `dicts/<id>.pro.dict.yaml`。

| id | kind | name | purpose | targets.pro |
| --- | --- | --- | --- | --- |
| abbrev | builtin | 简码 | 词组简写词库 | `dicts/abbrev.dict.yaml` |
| cuoyin | builtin | 错音错字 | 错音错字对照表 | `dicts/cuoyin.pro.dict.yaml` |
| diming | builtin | 地名 | 行政区划与地名 | `dicts/diming.pro.dict.yaml` |
| duoyin | builtin | 多音 | 多音字兼容词库 | `dicts/duoyin.pro.dict.yaml` |
| en | builtin | 英文 | 英文词汇 | `dicts/en.dict.yaml` |
| jichu | builtin | 基础词库 | 基础词库 | `dicts/jichu.pro.dict.yaml` |
| mingren | builtin | 名人 | 历史人物、学者、作家等 | `dicts/mingren.pro.dict.yaml` |
| mixed | builtin | 混合 | 中英混合词汇 | `dicts/mixed.dict.yaml` |
| t9_abbrev | builtin | T9 简码 | T9 输入用简码库 | `null` |
| yiren | builtin | 艺人 | 艺人词库 | `dicts/yiren.pro.dict.yaml` |
| zi | builtin | 字词 | 基础字词 | `dicts/zi.pro.dict.yaml` |
| fangyan | extra | 方言 | 方言词汇词库 | `dicts/fangyan.pro.dict.yaml` |
| huaxue | extra | 化学 | 化学名词词库 | `dicts/huaxue.pro.dict.yaml` |
| shici | extra | 诗词 | 诗词曲赋词库 | `dicts/shici.pro.dict.yaml` |
| taifeng | extra | 台风 | 台风名称词库 | `dicts/taifeng.pro.dict.yaml` |
| wuzhong | extra | 物种 | 动植物物种词库 | `dicts/wuzhong.pro.dict.yaml` |
| yaopin | extra | 药品 | 药品名称词库 | `dicts/yaopin.pro.dict.yaml` |
| yixue | extra | 医学 | 医学术语词库 | `dicts/yixue.pro.dict.yaml` |
| BambooPopular | bamboo | 搜狗网络新词 | 来自 SogouPopularDict 的网络流行新词，已按内置全拼词库去重 | `dicts/BambooPopular.pro.dict.yaml` |
| BambooUpdate | bamboo | BambooIME 增量词库 | BambooIME 自有的增量词条（非上游万象词库） | `dicts/BambooUpdate.pro.dict.yaml` |

## 清单格式

编码为 UTF-8 无 BOM、LF 换行、两空格缩进、`ensure_ascii=False`、末尾换行（结尾一个 `\n`）。示例：

```json
{
  "format": "bamboo.wanxiang.dicts-manifest/2",
  "release": "dicts",
  "generated_at": "2026-12-30T04:17:05Z",
  "license": "CC-BY-4.0",
  "upstream": {
    "repository": "amzxyz/rime-wanxiang-data",
    "ref": "wanxiang",
    "commit": "<40 位小写十六进制>",
    "synced_at": "2026-12-29T12:39:46Z"
  },
  "source_commit": "<可选，40 位小写十六进制>",
  "entries": [
    {
      "id": "abbrev",
      "kind": "builtin",
      "name": "简码",
      "purpose": "词组简写词库",
      "path": "dicts/abbrev.dict.yaml",
      "asset": "abbrev.dict.yaml",
      "targets": {
        "base": "dicts/abbrev.dict.yaml",
        "pro": "dicts/abbrev.dict.yaml"
      },
      "size": 123456,
      "sha256": "<64 位小写十六进制>",
      "urls": {
        "github": "https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/download/dicts/abbrev.dict.yaml",
        "cnb": "https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/download/dicts/abbrev.dict.yaml"
      }
    }
  ]
}
```

字段约定：

- 顶层字段顺序为 `format`、`release`、`generated_at`、`license`、`upstream`、可选的 `source_commit`、`entries`。`format` 恒为 `bamboo.wanxiang.dicts-manifest/2`；`release` 恒为 `dicts`；`license` 恒为 `CC-BY-4.0`。
- `generated_at` 为 UTC RFC3339 秒精度：`YYYY-MM-DDTHH:MM:SSZ`。清单内容变化触发更新时取发布时刻；候选内容与已发布清单除 `generated_at`（及 `source_commit`）外完全相同时，保留已发布清单字节，不改写。
- `upstream.repository` 恒为 `amzxyz/rime-wanxiang-data`，`upstream.ref` 恒为 `wanxiang`；`commit` 与 `synced_at` 取自 `extra-dicts` 的 `catalog.json`（字段 `upstream_commit`、`synced_at`）。发布器另以 `main` 的 `README.md` 「内置词库快照」行的 commit 与日期对照，日期与 `synced_at` 的 UTC 日期部分比较，任一不一致即中止候选构造。
- `source_commit` 为可选字段，值取 `--target-commit`。发布工作流传入 `main` 导出提交；本地 `publish` 未传该参数时取 `extra-dicts` 导出目录的 `HEAD`。该字段仅作记录，不参与一致性比较。
- `entries` 恰为 20 项，顺序为内置 11 项按 id 升序、随后扩展 7 项按 id 升序、最后 BambooIME 自有 2 项按 id 升序（`BambooPopular`、`BambooUpdate`）。每项字段顺序为 `id`、`kind`、`name`、`purpose`、`path`、`asset`、`targets`（`base`、`pro`）、`size`、`sha256`、`urls`（`github`、`cnb`）。`size` 为字节数，`sha256` 为小写 64 位十六进制，两者按实际资产字节计算并逐字节核对。
- 清单不包含 `digest`、`tag` 字段。客户端校验忽略未知扩展字段；`format`、`release`、`license`、`upstream` 与 `entries` 为契约字段。

## 发布语义

候选校验先于任何远端写入。硬编码白名单：内置 `abbrev`、`cuoyin`、`diming`、`duoyin`、`en`、`jichu`、`mingren`、`mixed`、`t9_abbrev`、`yiren`、`zi`；扩展 `fangyan`、`huaxue`、`shici`、`taifeng`、`wuzhong`、`yaopin`、`yixue`；BambooIME 自有 `BambooPopular`、`BambooUpdate`。其中 `main/dicts` 的白名单仅 11 份内置 + `BambooUpdate`（`BambooPopular` 不属于 `main`，出现即按白名单外文件拒绝）；`extra-dicts/dicts` 的白名单为 7 份扩展 + `BambooPopular`。id 缺失、重复、多出或白名单外均报错；`main/dicts` 与 `extra-dicts/dicts` 不得出现各自白名单外的词库文件；`extra-dicts` 的 `catalog.json` 必须恰含 8 项（7 扩展 + `BambooPopular`）。20 份词库须非空且不超过 160 MiB（`167772160` 字节）。扩展文件大小与 SHA-256 与 `catalog.json` 的 `size`/`sha256` 逐字节核对；内置与 BambooIME 词库由实际字节计算。路径仅接受 `dicts/<id>.dict.yaml`；`main` 与 `extra-dicts` 的 `LICENSE`、`NOTICE.md` 须存在且非空，`catalog.json` 的 `format`、`ref`、`license`、`upstream_repository`、`upstream_commit`、`synced_at` 须合法。

对每个平台逐资产处理 22 个非清单文件（20 词库 + `LICENSE` + `NOTICE.md`）：

| 远端同名资产状态 | 动作 |
| --- | --- |
| 存在且 SHA-256 等于候选字节 | `skip`，不上传、不删除 |
| 存在但 SHA-256 不一致 | `replace`，先删除全部同名旧资产，再上传候选字节 |
| 不存在 | `upload` |

清单动作：远端 `dicts` Release 的发布清单与候选在忽略 `generated_at`、`source_commit` 后语义相同则 `noop`，保留远端字节；否则在全部资产就绪且逐项匿名回读通过后，删除同名旧清单资产并上传新清单（动作 `manifest`）。两端清单仅 `generated_at`（或 `source_commit`）不同而内容一致时视作一致，不互相覆盖。

滚动 Release 不存在时按需创建（标签 `dicts`、名称「Bamboo 万象词库」、非 draft、非 prerelease、GitHub `make_latest`）。全部资产在两端均为 `skip` 且清单为 `noop`、同时不存在遗留旧资源时，发布为 no-op：不建 Release、不删资产、不改清单。`--dry-run` 只读：打印每端每项的 `skip`/`replace`/`upload`/`manifest`/`noop` 计划，不执行任何写操作。

上传顺序：先全部词库与 `LICENSE`/`NOTICE.md`，再更新清单。变更资产在清单更新前执行带 `?v=<sha256 前 16 位>` 的匿名 GET 回读校验大小与 SHA-256，失败则中止清单更新。中途失败后，已删除的同名资产可能缺失至重跑补齐；旧清单可能仍指向同名但已替换的词库，客户端按清单 `size`/`sha256` 校验失败并退避重试，后续发布补齐。清单上传失败时，发布器尝试恢复旧清单字节并报错退出。重跑只修复缺失、错误或语义过期的项，不重建不变资产。

## 发布后校验与清理

正式发布后，`publish` 自动执行双端匿名校验；`check` 子命令可独立重跑。校验内容：

- latest 清单 URL 追加 `?t=<毫秒 Unix 时间戳>`，以匿名（无 `Authorization`）GET 获取，附 `Cache-Control: no-cache` 与 `Pragma: no-cache`，重试退避后解析并校验完整清单结构、20 项字段、URL 规范形式、`release == "dicts"`、上游元数据与 UTF-8/LF 规范字节。
- 按清单每个条目的 `urls.github` / `urls.cnb` 追加 `?v=<sha256 前 16 位>` 匿名 GET，逐项比对真实字节的 `size` 与 `sha256`（不信任响应头）。`LICENSE`、`NOTICE.md` 以同一 tag 的固定名 URL 回读校验。
- GitHub `releases/latest` 的标签须为 `dicts`，tag 指向的发布清单与 latest 清单语义一致。
- `check --main-dir <main> --extra-dir <extra>` 将两端清单与本地候选做语义对照（忽略 `generated_at`、`source_commit`）。`check --legacy-clean` 只断言旧资源已清理，不执行删除。

双端校验全部通过后（且非 dry-run），在 GitHub 与 CNB 分别清理：

1. 除 `dicts` 外的全部 Release（尤其旧标签 `extra-dYYYYMMDD-<digest12>`、带哈希资产名的 Release），先逐项打印清单再删除 Release 与其 git tag/ref。
2. `dicts` Release 内名称不在 20 个 `<id>.dict.yaml`、`LICENSE`、`NOTICE.md`、`wanxiang-dicts.json` 集合内的陈旧资产（含旧 `-<sha12>` 命名、旧 `wanxiang-extras.json`、旧 `wanxiang_bamboo.dict.yaml`、残留 `.sha256` 文件）。
3. 两端遗留的旧标签引用：匹配 `^extra-d\d{8}-[0-9a-f]{12}$`、旧 `dicts-rolling` 标签或 `extra-d` 前缀的孤立 tag/ref。

清理失败不影响已完成的新发布校验结论：`publish` 在新发布通过校验后报告「旧资源清理未完成」并以退出码 2 结束，重跑 `cleanup-legacy --yes` 可补齐（执行前再次确认滚动 Release 有效）。`check --legacy-clean` 退出码 1 表示仍存在旧资源。清理动作全部在两端新发布校验通过之后发生，且在 `--dry-run` 下不会执行。

## 缓存行为与防缓存约定

客户端在读取清单时对 URL 追加 `?t=<unix ticks>`，读取资产时追加 `?v=<sha256 前 16 位>`（完整哈希亦可接受），并附 `Cache-Control: no-cache`（等价 `Pragma: no-cache`）。查询参数只用于绕过中间缓存，不改变清单内保存的规范 URL。

对旧版 Release 的只读探测（HEAD/GET，仅现存旧标签与资产）结论：

- GitHub：固定 URL 返回 `302`，`cache-control: no-cache`；`Location` 指向 `release-assets.githubusercontent.com` 的带签名临时地址或 `releases/download/<tag>/...`，再 `302` 到最终资产；`?t=` / `?v=` 查询串在 `Location` 中丢失，最终签名地址不携带自定义查询参数。
- CNB：固定 URL 返回 `302`，`cache-control: no-cache`；`Location` 指向 `asset.cnb.cool/assets/t/<token>` 的临时地址；查询串同样不转发至最终地址。旧哈希资产通过 `https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/download/<tag>/<asset>` 可达，302 跳转后 200。
- 两端固定名入口的 302 均声明不缓存且每跳由平台重新签名；查询参数无法到达签名资产源，因而 URL 上的防缓存变量的实际效果限于入口跳转。可写探测（同固定名覆盖后立即匿名回读）在本地假平台上覆盖；真实平台的同名覆盖刷新行为在首次真实发布前无法只读验证。

发布器对每次上传/替换后的资产与清单更新后的全量条目执行带 `?v=` / `?t=` 的匿名 GET 回读（重试退避），在确认返回新字节前不推进清单；若平台 CDN 在重试后仍返回旧字节，发布失败退出而不把清单指向错误内容。真实发布后的 `check` 结果记录实际行为；内容寻址资产名与滚动固定名要求冲突，因此当前设计保持固定名，不自动切换为哈希资产名。

## 命令与工作流

```powershell
# 离线生成扁平资产目录 + 清单（供客户端夹具与本地 HTTP 使用）
python tools\release_dicts.py build-local --main-dir build\tmp\main --extra-dir build\tmp\extra-dicts --out build\tmp\dicts-out

# 只读计划（不写远端）
python tools\release_dicts.py publish --main-dir build\tmp\main --extra-dir build\tmp\extra-dicts --dry-run

# 正式发布（需 GITHUB_TOKEN 与 CNB_TOKEN；发布器不打印令牌）
python tools\release_dicts.py publish --main-dir build\tmp\main --extra-dir build\tmp\extra-dicts --target-commit <main commit>

# 匿名校验（--legacy-clean 额外断言旧资源清理完成）
python tools\release_dicts.py check --main-dir build\tmp\main --extra-dir build\tmp\extra-dicts --legacy-clean

# 清理失败后的显式重跑（执行前复验滚动 Release）
python tools\release_dicts.py cleanup-legacy --yes

# 测试
python -m unittest discover -s tools/tests -v
```

`publish` 在候选校验失败、清单/资产校验不一致、缺少令牌时退出码 1；新发布成功但清理未完成时退出码 2；`cleanup-legacy` 未带 `--yes` 时退出码 1。`--target-commit` 为 40 位小写十六进制，`--generated-at` 可固定清单时间戳（测试/重现用）。`check` 接受 `--target-commit` 与目录参数以兼容工作流，不执行写入。令牌来源：`GITHUB_TOKEN` 环境变量或 `gh auth token`；`CNB_TOKEN` 环境变量（对 `renwei.co/Bamboo_wanxiang` 有写权限，经 `Authorization: Bearer` 或旧代码已验证的 HTTP 头字段传递）。日志与异常不输出令牌。

工作流 `.github/workflows/release-dicts.yml` 触发条件：每日 UTC 20:17（Asia/Shanghai 04:17，位于 19:43 UTC 的 `sync-dicts` 之后）`schedule`；`workflow_dispatch`（输入 `dry_run=true|false`、`main_ref`、`extra_ref`）；`sync-dicts` 成功完成后的 `workflow_run`。步骤：检出 `source`；拉取 `origin/main` 与 `origin/extra-dicts` 并以 `git archive` 解到临时目录（不污染工作树）；运行 `python -m unittest discover -s tools/tests -v`；`publish ... --target-commit <main commit> [--dry-run]`；正式发布后执行 `check --legacy-clean --main-dir ... --extra-dir ...`。权限 `contents: write`，concurrency 组 `release-dicts`（不取消进行中的发布），令牌取 `secrets.GITHUB_TOKEN` 与 `secrets.CNB_TOKEN`。`sync-dicts` 成功后的自动触发复用同一工作流；旧 `.github/workflows/release-extra.yml` 已删除。

## API 端点

GitHub（REST，`Authorization: Bearer`/`token`，根 `https://api.github.com/repos/renwei0416-maker/Bamboo_wanxiang`）：

- `GET /releases/tags/dicts`、`GET /releases/latest`、`GET /releases?per_page=100&page=N`、`POST /releases`（创建）、`PATCH /releases/{id}`（如置 latest/状态）、`DELETE /releases/{id}`。
- 上传：`POST https://uploads.github.com/repos/renwei0416-maker/Bamboo_wanxiang/releases/{release_id}/assets?name=<asset>`，`Content-Type: application/octet-stream`；删除资产：`DELETE /releases/assets/{asset_id}`。
- tag：`GET /git/matching-refs/tags/?per_page=100&page=N`，`DELETE /git/refs/tags/{tag}`。

CNB（OpenAPI，根 `https://api.cnb.cool/renwei.co/Bamboo_wanxiang`，`Authorization: Bearer <CNB_TOKEN>`）：

- `GET /-/releases/tags/dicts`、`GET /-/releases?page=N&page_size=100`、`POST /-/releases`、`DELETE /-/releases/{id}`。
- 资产上传沿用旧 `release_extra.py` 已验证的三步：`POST /-/releases/{release_id}/asset-upload-url`（`name`、`size` 等）→ 向返回的上传地址 `PUT` 字节 → 校验/确认资产记录；删除资产 `DELETE /-/releases/{release_id}/assets/{asset_id}`。
- tag：`GET /-/git/tags?page=N&page_size=100`，`DELETE /-/git/tags/{tag}`。

发布器客户端封装位于 `tools/release_dicts.py` 的 `ReleaseClient` / `Platform`，公开清单与资产读取一律匿名（不附令牌）；环境变量缺失或令牌校验失败时报错，异常文本不含令牌值。

## 测试覆盖

`tools/tests/test_release_dicts.py` 使用内存假 GitHub/CNB 平台覆盖：20 项清单字段、分组顺序与普通资产名；每文件 `size`/`sha256`；无变化 no-op；单端/双端滞后补齐；仅变更项替换（旧同名资产先删后传、不生成哈希资产名）；`BambooPopular` 在 `main` 出现被当作白名单外文件拒绝、其变更只从 `extra-dicts` 读取并只替换该资产与清单（不写 `main`）；`bamboo` 两类条目的 `targets.pro` 为 `dicts/<id>.pro.dict.yaml`，静态 Pro 参考生成 8 份且不含 `BambooPopular.pro`；清单 `generated_at` 稳定（仅时间戳差异不改写）；缺资产与损坏资产修复；上传中途失败后重跑成功；旧 Release/tag/哈希资产清理仅在新发布双端校验后发生；dry-run 零写入；候选校验失败（id 缺失/多出/重复、size、sha、路径穿越、超限、LICENSE/NOTICE 缺失、白名单外文件）；URL 格式；匿名校验带查询参数与 `Cache-Control: no-cache`。
