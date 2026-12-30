# 扩展词库 Release 与客户端契约

`extra-dicts` 分支的 7 份可选分类词库由 `tools/release_extra.py` 打包为不可变 Release 资产，发布到 GitHub 与 CNB 两个平台的 Releases。`.github/workflows/release-extra.yml` 每日检查一次内容摘要：双端 latest 已等于本地摘要时不创建 Release、不上传资产、不改任何引用；摘要变化时创建新标签的 Release 并更新双端 latest。本文同时是客户端的发现、校验与回退约定。

## 输入与产物

- 输入目录是 `extra-dicts` 分支的导出树（或检出目录）根：`catalog.json`（`bamboo.wanxiang.extra-catalog/1`）、`dicts/<id>.dict.yaml`（7 份）、`LICENSE`、`NOTICE.md`。
- 词库资产是 `catalog.json` 中对应文件的**原始字节**（不重新压缩、不改换行、不重新编码），文件名为 `<id>-<sha256 前 12 位>.dict.yaml`。客户端可直接用 `HttpClient` 下载后写入 Rime 用户目录的 `dicts/` 子目录。
- 既有 `sync_dicts.py` 的 `extra-dicts` 分支产物与 `catalog.json` 格式不变；发布过程只读该分支，不回写分支、不改主产品 `src/weasel`。
- 每个新标签的 Release 资产由三部分组成：本标签新增的词库资产、`LICENSE`、`NOTICE.md`、`catalog.json`、`wanxiang-extras.json`（清单）。未变化的词库资产不重复上传，其 URL 沿用旧标签。

## 客户端发现

两个平台各有一个固定 URL 的 latest 清单，匿名 GET 即可，不经过 API，因此不受 API 限流影响：

| 平台 | latest 清单 URL |
| --- | --- |
| GitHub | `https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/latest/download/wanxiang-extras.json` |
| CNB | `https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/latest/download/wanxiang-extras.json` |

读取约定：

1. 两个 URL 依次或并行 GET；任一成功即解析，两个都失败才视为网络不可用。两个都成功但摘要不同，说明一端尚未完成发布，取摘要与已安装内容不同的一份，或在下次检查时再取；不要用标签字符串大小判断新旧。
2. 解析 JSON 后校验 `format == "bamboo.wanxiang.extra-manifest/1"`、`tag` 符合 `extra-dYYYYMMDD-<digest 前 12 位>`、`digest` 与 `entries` 重算结果一致。
3. 以 `digest` 判断内容是否变化：`digest` 等于已安装清单的 `digest` 时不下载。`generated_at`、`upstream.synced_at`、`tag` 只用于展示或日志，不参与新旧判断。
4. 需要更新时逐个 `entry` 下载：`entry.urls.github` 与 `entry.urls.cnb` 指向同一资产，可任选其一或失败后切换另一平台。下载完成后校验字节数等于 `entry.size`、SHA-256 等于 `entry.sha256`，两者都通过后才替换本地文件；替换前写入临时文件，全部资产就绪后整体切换并原子替换本地清单。
5. 已安装且 `sha256` 相同的词库可跳过下载；`entry.path` 是 `extra-dicts` 树内相对路径（`dicts/<id>.dict.yaml`），客户端落盘位置由宿主决定。
6. 下载的 `LICENSE`、`NOTICE.md` 与词库一同保留；许可为 CC BY 4.0。

## 清单格式

UTF-8 无 BOM、LF 结尾、两空格缩进、`ensure_ascii=False`。顶层与条目字段固定，不新增、不改名：

```json
{
  "format": "bamboo.wanxiang.extra-manifest/1",
  "digest": "<64 位小写十六进制>",
  "tag": "extra-d20261230-<digest 前 12 位>",
  "generated_at": "2026-12-30T04:17:05Z",
  "license": "CC-BY-4.0",
  "upstream": {
    "repository": "amzxyz/rime-wanxiang-data",
    "ref": "wanxiang",
    "commit": "<catalog.upstream_commit>",
    "synced_at": "<catalog.synced_at>"
  },
  "entries": [
    {
      "id": "shici",
      "name": "<catalog 中该 id 的 name>",
      "path": "dicts/shici.dict.yaml",
      "size": 16425179,
      "sha256": "<64 位小写十六进制>",
      "asset": "shici-<sha256 前 12 位>.dict.yaml",
      "urls": {
        "github": "https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/download/<tag>/<asset>",
        "cnb": "https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/download/<tag>/<asset>"
      }
    }
  ]
}
```

字段说明：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `format` | string | 固定 `bamboo.wanxiang.extra-manifest/1` |
| `digest` | string | 64 位小写十六进制；只由 `entries` 的摘要字段决定 |
| `tag` | string | `extra-dYYYYMMDD-<digest[0:12]>`；后 12 位必须等于 `digest` 前 12 位 |
| `generated_at` | string | UTC RFC 3339，`YYYY-MM-DDTHH:MM:SSZ`；不入摘要 |
| `license` | string | 来自 catalog，当前 `CC-BY-4.0` |
| `upstream.repository` | string | 来自 catalog 的 `upstream_repository`，当前 `amzxyz/rime-wanxiang-data` |
| `upstream.ref` | string | 来自 catalog 的 `ref`，当前 `wanxiang` |
| `upstream.commit` | string | 来自 catalog 的 `upstream_commit`，不入摘要 |
| `upstream.synced_at` | string | 来自 catalog 的 `synced_at`，不入摘要 |
| `entries` | array | 恰好 7 项，按 `id` 升序（码点序）；每项字段与下同 |
| `entries[].id` | string | `shici`/`wuzhong`/`huaxue`/`yaopin`/`yixue`/`fangyan`/`taifeng` 之一，唯一 |
| `entries[].name` | string | 等于 catalog 中同 id 的 `name` |
| `entries[].path` | string | 固定 `dicts/<id>.dict.yaml` |
| `entries[].size` | number | 资产字节数 |
| `entries[].sha256` | string | 资产字节的 SHA-256，小写十六进制 |
| `entries[].asset` | string | `<id>-<sha256 前 12 位>.dict.yaml` |
| `entries[].urls.github` | string | GitHub Release 资产绝对 URL（`/releases/download/<资产标签>/<asset>`） |
| `entries[].urls.cnb` | string | CNB Release 资产绝对 URL（`/-/releases/download/<资产标签>/<asset>`） |

`entry.urls` 中的 `<资产标签>` 可以早于清单的 `tag`：未变化词库沿用首次发布它的不可变 Release。清单本身的标签与资产标签一致。`urls` 只允许 `github`、`cnb` 两个键。

### 内容摘要（digest）的精确算法

`digest` 是下列 `core` JSON 数组 UTF-8 序列化结果的 SHA-256，小写十六进制，64 字符：

```python
keys = ("id", "name", "path", "size", "sha256")
core = [
    {key: entry[key] for key in keys}
    for entry in sorted(entries, key=lambda item: item["id"])
]
canonical = json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

字节级约定：

- 数组按 `id` 码点升序；每个对象只含 `id`、`name`、`path`、`size`、`sha256` 五个键，`sort_keys=True` 后键顺序为 `id,name,path,sha256,size`。
- 紧凑分隔符 `,` 与 `:`，无空格；无 BOM；**末尾没有换行**。
- 非 ASCII 字符按 UTF-8 原字符输出，不转成 `\uXXXX`；`/` 不转义；`"`、`\` 与控制字符按 Python `json.dumps(..., ensure_ascii=False)` 规则转义（`\b \f \n \r \t`，其余 `< 0x20` 为小写 `\u00xx`）；U+2028、U+2029 原样输出。
- 实现位置：`tools/release_extra.py` 的 `compute_digest()`（`build_manifest()` 用同一算法并经 `parse_manifest()` 复核）。C# 侧可用 `Utf8JsonWriter` 手写五个字段并关闭默认的非 ASCII 转义（或按上面的规则直接拼接），对 `byte[]` 计算 SHA-256，不要先经 `JsonSerializer` 的默认编码器。
- `generated_at`、`tag`、`license`、`upstream.*`、`asset`、`urls` 均不参与摘要。仅 `name` 变化或仅词库内容变化都会改变摘要。

## 不可变与幂等规则

- 标签格式固定为 `extra-dYYYYMMDD-<digest 前 12 位>`；日期默认取发布时的 Asia/Shanghai 日期，`--date YYYYMMDD` 可覆盖；修复滞后端时沿用健康端清单的标签，不创建新标签。
- 发布决策只看两端 `latest` 清单的 `digest` 与本地摘要：

| 本地摘要 vs 双端 latest | 动作 | 写入 |
| --- | --- | --- |
| 两端都相等 | `unchanged` | 无（只有匿名/只读 GET） |
| 仅一端相等 | `repaired`（`--dry-run` 为 `would-repair`） | 只在滞后端补齐健康端标签的 Release：缺失的清单、标签元数据、被当前清单引用的历史资产；不新建标签 |
| 两端都不相等 | `published`（`--dry-run` 为 `would-publish`），模式 `delta` 或 `full-resync` | 新建本地标签的 Release；双端 latest 更新到该标签 |
| 两端都没有清单 | `published`，模式 `full`（首次发布/历史回填） | 新建首个标签的 Release，7 份词库与三份说明/目录文件全部上传 |

- `delta`：两端 latest 标签与摘要一致时，以该清单为旧版本；`id/name/path/size/sha256` 全同的条目保留旧 URL，只把新增或变化的词库上传到新标签。旧 Release 不改不删。
- `full-resync`：两端 latest 不一致但没有一端等于本地摘要时，不复用旧 URL，全部 7 份词库上传到新标签。
- 已存在同标签 Release 时：先读取该标签的 `wanxiang-extras.json`，与本次应发布清单逐字节比较；不一致直接失败，不上传任何资产。已有资产同名时只校验大小与 SHA-256，一致则视为已存在，不一致则失败；任何路径都不覆盖、不删除、不改写已发布资产的字节。
- 发布途中失败（例如 GitHub 成功、CNB 失败）后，同一内容重跑：健康端 latest 已是本地摘要，进入 `repaired`，在另一端补齐同一标签、补传缺失资产并更新 latest；不需要也不产生新标签。
- 另一端补齐历史资产时，若某资产所在的历史标签在该端不存在，则在该端创建只承载该资产的历史标签 Release（清单不写入该历史标签，仅写入本次要修复的标签），随后补齐当前标签清单。
- 发布后匿名重读双端 latest 清单并核对 `digest`（带退避重试），不一致时退出码非 0 并提示重跑补齐。
- 工作流层并发由 `concurrency: group: release-extra` + `cancel-in-progress: false` 串行化；工具层对并发产生的同名资产/清单再按上述校验规则处理，不覆盖已有内容。

## 工作流与操作

`.github/workflows/release-extra.yml`：

- `schedule`：`17 20 * * *`（UTC，即 Asia/Shanghai 04:17），晚于 03:43 的 `sync-dicts.yml`；`workflow_dispatch` 可手动触发，输入 `date`（标签日期，留空用当天）、`extra_ref`（`extra-dicts` 的引用，留空用 `origin/extra-dicts`）、`dry_run`（`true` 只打印计划）。
- 步骤：检出 `source` → 导出 `extra-dicts` 提交到临时目录并记录 `EXTRA_COMMIT` → 运行全部单元测试 → 以 `GITHUB_TOKEN`（`permissions: contents: write`）与 `secrets.CNB_TOKEN` 调用 `release_extra.py publish --target-commit <EXTRA_COMMIT>` → 非 dry-run 再运行 `check`。
- 需要的 Secret：`CNB_TOKEN`，对 `renwei.co/Bamboo_wanxiang` 有写权限（发布 Release、上传资产、设置 latest）；GitHub 侧用 Actions 内置 `GITHUB_TOKEN`。读公开清单与 Release 不需要任何令牌。
- 仓库首次启用时，工作流会自动创建两个平台的第一个 Release（`full` 模式），无需预先建标签或 Release。

本地命令（在 `source` 分支根目录，Python 3.9+ 仅标准库）：

```powershell
# 导出 extra-dicts 树到临时目录（示例）
git archive origin/extra-dicts -o build\tmp\extra-dicts.tar   # 或使用单独 worktree；目录需含 catalog.json、dicts/、LICENSE、NOTICE.md

# 离线打包校验：输出目录为空或不存在
python tools\release_extra.py build --extra-dir build\tmp\extra-dicts --out build\tmp\extra-out --date 20261230

# 只读检查两端 latest 与本地摘要；不一致时退出码 1
python tools\release_extra.py check --extra-dir build\tmp\extra-dicts

# 只读打印发布计划（不要求写令牌，不写入任何资源）
python tools\release_extra.py publish --extra-dir build\tmp\extra-dicts --dry-run

# 真实发布（需要 GITHUB_TOKEN、CNB_TOKEN）
python tools\release_extra.py publish --extra-dir build\tmp\extra-dicts --target-commit <40 位提交哈希>
```

`--generated-at` 固定 `generated_at`（测试/复现）；`--target-commit` 固定 Release 的 `target_commitish`，工作流传入导出的 `extra-dicts` 提交哈希。`build` 输出标签、摘要与每个文件的字节数、SHA-256；`publish` 输出 `state`、`tag`、`digest` 与两端动作。

## 回滚与旧版本可用性

- 工具从不删除或编辑 Release/资产。历史标签下已发布的词库与 `wanxiang-extras.json` 长期可按标签 URL 取回：`https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/download/<旧标签>/wanxiang-extras.json` 与 `https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/download/<旧标签>/wanxiang-extras.json`。客户端可保存已安装清单的 `tag`，回退时按上述 URL 取旧清单，再按旧清单的 `entry.urls` 与 `sha256` 下载，不需要任何令牌。
- `latest` 指针不做自动回滚：发布器每次都把两端 latest 收敛到 `extra-dicts` 当前内容的摘要。若新内容有误，将 `extra-dicts` 的数据恢复为上一版本（新提交）后，下一次运行看到两端 latest 都不等于恢复后的摘要，会创建当天日期的新标签（摘要前缀与旧版本相同）并重新上传恢复后的资产，latest 随之指回旧摘要；客户端按摘要比较即可回到旧内容。此路径会产生一个新的 Release 标签，属于正常发布，不改写历史标签。
- 同一天内重复发布已被旧标签占用的摘要时，由于 `generated_at` 不同导致清单字节不同，工具会拒绝并保持旧标签不变；需要新的标签日期（`date` 输入或默认的次日运行）。
- 手动将某个旧 Release 重新标记为 latest 会使该端摘要与当前数据不一致，下一次计划运行会补齐当前摘要的新标签；这种手工操作不属于支持的回滚路径。

## 本地验证边界

`python -m unittest tools.tests.test_release_extra -v` 以本地伪 Release 服务覆盖：离线构建与摘要契约、打包拒绝被篡改的源数据、首次发布与无变化不重发、部分失败后的同标签补齐与历史资产复制、变化词库的增量发布与旧 URL 复用、双端 latest 不同后的全量重同步、同名资产/清单不被覆盖、并发创建同名资源的校验路径、CNB 上传三步与鉴权头、工作流契约。真实 GitHub/CNB 的令牌权限、API 限流、Actions 调度延迟与网络可达性无法在本地验证，首次启用时以 dry-run 和一次手工 `workflow_dispatch` 的结果为准。
