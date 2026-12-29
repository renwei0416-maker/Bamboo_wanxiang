# Bamboo_wanxiang extra-dicts（可选分类词库）

本分支**不是第二套方案，也不是独立可用的输入方案**；它只是由 BambooIME 从上游同步的 {{EXTRA_COUNT}} 份可选分类词库数据，默认不被任何方案启用。要安装完整方案，请使用 `main` 分支或它的 zip；需要额外分类词库时再按需选用这里的文件。

- 上游数据：`amzxyz/rime-wanxiang-data` 分支 `wanxiang`。
- 本次时点：commit `{{DICTS_SNAPSHOT_COMMIT}}`，同步记录时间 `{{DICTS_SNAPSHOT_DATE}}`（UTC）。
- 词库与上游 `dicts/<id>.dict.yaml` **逐字节相同**；本分支不修改词条、拼音、权重、排序方式或词头。
- 具体清单、中文名称、路径、字节数与 SHA-256 以 [`catalog.json`](catalog.json) 为准；本说明不另行复制文件清单。
- 许可与署名见 [`NOTICE.md`](NOTICE.md) 和 [`LICENSE`](LICENSE)。

## 目录

```text
catalog.json                 机器可读清单（format=bamboo.wanxiang.extra-catalog/1）
dicts/<id>.dict.yaml         上游可选分类词库（原始字节，未改）
README.md / NOTICE.md        本说明、来源与许可
LICENSE                      Creative Commons Attribution 4.0 International
.gitattributes               * -text，保证检出不改写换行
```

`catalog.json` 顶层：`format`、`branch`、`repository_url`、`ref`、`upstream_repository`、`upstream_commit`、`synced_at`、`license`、`dicts`。每个 `dicts` 条目含 `id`、`name`、`path`、`size`、`sha256`。数据会独立于主方案更新，所以单份文件内容与分支提交时间不应当作方案版本号。

## 使用与校验

1. 先确认需要哪个分类；不用的词典不必下载或安装。
2. 下载后按 `catalog.json` 的 `size` 与 `sha256` 校验原始字节。
3. 这些只是 Rime 词典数据。**本分支不提供可执行工具，也不自动改任何 Rime 配置**；如何被方案引用取决于你使用的输入方案或应用。请自行通过 Rime 词库导入机制（例如词库的 `import_tables` 或使用的方案管理工具）集成，并触发“重新部署”；仅把本分支文件复制到用户目录不会自动启用它们。
4. 新增、改名或下线可选词典由维护者先审阅上游 `extra-dicts.json` 后更新白名单；本分支不是上游的官方发布渠道。

## 许可

上游词典数据采用 **CC BY 4.0**。再分发请保留 [`NOTICE.md`](NOTICE.md)、[`LICENSE`](LICENSE) 和 `catalog.json` 中的来源信息。本项目与上游 amzxyz 无隶属或背书关系。
