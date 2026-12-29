# NOTICE：extra-dicts 的来源、署名与许可

本分支 `extra-dicts` 由 BambooIME 项目维护，只提供可选分类词库数据与机器可读清单，**不是** amzxyz 的官方仓库。`dicts/` 下的文件逐字节取自上游，未作内容修改。

## 上游：`amzxyz/rime-wanxiang-data`

- 仓库：<https://github.com/amzxyz/rime-wanxiang-data>
- 数据分支：`wanxiang`；准确 commit 与同步时间见 [`catalog.json`](catalog.json) 的 `upstream_commit` / `synced_at`。
- 原始位置：上游根目录 `dicts/<id>.dict.yaml`；本分支中为 [`dicts/<id>.dict.yaml`](dicts/)。
- 上游选择清单：上游根目录 `extra-dicts.json`（本分支只收录其列出的白名单，不收录脚本、应用或生成器）。
- 许可：**Creative Commons Attribution 4.0 International（CC BY 4.0）**。上游的 `LICENSE` 与 `LICENSE-SCOPE.md` 请以对应 commit 为准：
  <https://github.com/amzxyz/rime-wanxiang-data/tree/wanxiang>。
  [`LICENSE`](LICENSE) 是 CC BY 4.0 的许可原文；`catalog.json` 的 `license` 亦标记为 `CC-BY-4.0`。
- 上游项目、作者与贡献者：以该仓库对应 commit 的 `README.md`、`NOTICE.md` 与提交记录为准。本项目只转发其词库数据，不暗示任何官方隶属或背书关系。

## 本分支新增内容

- `catalog.json`（格式 `bamboo.wanxiang.extra-catalog/1`）、`README.md`、本 `NOTICE.md` 由 `tools/sync_dicts.py` 和 `sources/templates/` 生成，为 BambooIME 新增说明/索引。
- 除另有说明外，这些新增材料同样按 **CC BY 4.0** 提供。

## 分发提示

- 再分发任一词库时，请同时保留本 `NOTICE.md`、`LICENSE`、`catalog.json` 及对应上游来源信息。
- 如需确认当前文件的原始字节，使用 `catalog.json` 中该 `id` 的 `size`、`sha256`；如需了解使用边界，请阅读上游 `LICENSE-SCOPE.md`。
- 本分支默认不启用任何词库，也不提供或修改 Rime 配置；使用方需自行集成并遵守相应上游许可。
