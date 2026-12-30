# Bamboo_wanxiang extra-dicts（可选分类词库）

本分支**不是第二套方案，也不是独立可用的输入方案**；它只是 BambooIME 维护的 {{EXTRA_COUNT}} 份可选词库数据：七份从上游同步的分类词库（默认不被任何方案启用），以及一份由 BambooIME 生成的搜狗网络新词 `BambooPopular`。要安装完整方案，请使用 `main` 分支或它的 zip；需要额外分类词库时再按需选用这里的文件。

- 上游数据：`amzxyz/rime-wanxiang-data` 分支 `wanxiang`。
- 本次时点：commit `{{DICTS_SNAPSHOT_COMMIT}}`，同步记录时间 `{{DICTS_SNAPSHOT_DATE}}`（UTC）。
- 七份上游分类词库与上游 `dicts/<id>.dict.yaml` **逐字节相同**；本分支不修改这些文件的词条、拼音、权重、排序方式或词头。
- `dicts/BambooPopular.dict.yaml` 不是上游原样文件：它由 `tools/sync_sogou.py` 从 `ASC8384/SogouPopularDict`（MIT）的累计词表生成，保留词条的词面、拼音与顺序不变，按本仓库内置全拼词库去重，并重写文件头。它与 `main` 分支的 `dicts/BambooPopular.dict.yaml` 字节相同；来源与许可见 [`NOTICE.md`](NOTICE.md)。
- 具体清单、中文名称、路径、字节数与 SHA-256 以 [`catalog.json`](catalog.json) 为准；本说明不另行复制文件清单。
- 许可与署名见 [`NOTICE.md`](NOTICE.md) 和 [`LICENSE`](LICENSE)。

## 目录

```text
catalog.json                 机器可读清单（format=bamboo.wanxiang.extra-catalog/1）
dicts/<id>.dict.yaml         七份上游可选分类词库（原始字节，未改）
dicts/BambooPopular.dict.yaml  搜狗网络新词（BambooIME 去重生成）
README.md / NOTICE.md        本说明、来源与许可
LICENSE                      Creative Commons Attribution 4.0 International
.gitattributes               * -text，保证检出不改写换行
```

`catalog.json` 顶层：`format`、`branch`、`repository_url`、`ref`、`upstream_repository`、`upstream_commit`、`synced_at`、`license`、`dicts`。每个 `dicts` 条目含 `id`、`name`、`path`、`size`、`sha256`。数据会独立于主方案更新，所以单份文件内容与分支提交时间不应当作方案版本号。

## 使用与校验

1. 先确认需要哪个分类；不用的词典不必下载或安装。
2. 下载后按 `catalog.json` 的 `size` 与 `sha256` 校验原始字节。
3. 这些只是 Rime 词典数据。**本分支不提供可执行工具，也不自动改任何 Rime 配置**；如何被方案引用取决于你使用的输入方案或应用。请自行通过 Rime 词库导入机制（例如词库的 `import_tables` 或使用的方案管理工具）集成，并触发“重新部署”；仅把本分支文件复制到用户目录不会自动启用它们。
4. 七份上游可选词典的增减由维护者先审阅上游 `extra-dicts.json` 后更新白名单；`BambooPopular` 随 `sync-dicts` 每日同步。本分支不是上游的官方发布渠道。

## 许可

七份上游词典数据采用 **CC BY 4.0**；`BambooPopular` 的来源数据 `SogouPopularDict` 采用 **MIT**。再分发请保留 [`NOTICE.md`](NOTICE.md)、[`LICENSE`](LICENSE) 和 `catalog.json` 中的来源信息。本项目与上游 amzxyz、SogouPopularDict 作者均无隶属或背书关系。
