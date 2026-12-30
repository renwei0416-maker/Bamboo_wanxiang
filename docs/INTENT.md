# 项目意图与设计原则

BambooIME 需要一个**自己掌控、可重建、可在应用里直接消费**的万象拼音数据仓库。上游 `amzxyz/rime-wanxiang` 的方案、词库和辅助码生成逻辑是高质量来源，但上游的目录形态和 Release 资产不适合 BambooIME 直接按版本部署；因此这里把“上游数据整理”和“Pro 辅助码生成”拆开：

- **`main` 是一份普通、完整、开箱即用的万象拼音 Base 方案。** 把它看作 Rime 方案目录，而不是程序包：根目录就是 schema/dict/lua/opencc，配套文件和上游方案一样排列；仓库自有的索引/辅助码/拆分表/Pro 模板收在 `bamboo/`，不占用 Rime 根命名空间。用户可以只下载 main（或 zip），把运行时作为 Rime 用户目录或并入已有目录来使用。
- **Pro 不预存，部署时生成。** 辅助码版本由应用在安装/更新时选择；生成只需要对应版本的辅助码规范源、拆分表、四个 Pro 模板和 main 中已交付的 Base 词库。这样 main 只有一份约 82 MB 的完整数据，不需要同时装十套词典，也没有“预注入 vs 运行时注入”两条互相漂移的数据路径。
- **应用直接消费仓库/Release。** 当前交付把 main 放在仓库 `main` 分支（未来也可作为 Release 资产/归档下载）；`bamboo/index.yaml` 是给应用和部署器的稳定入口，说明部署目标、文件清单、辅助码版本与生成规则。参考部署器 `tools/deploy.py` 留在 `source` 分支，用来说明并验证最小实现，不要求应用依赖 Python，也不放进 main 污染方案目录。

## 用户确认的需求（本轮重构）

1. 清理掉此前基于旧设计的全部生成产物（`bundle/`、profiles、旧 `dist` 等），按新设计重新产出完整万象方案。
2. `main` 采用**上游方案的目录形态**：根目录直接放方案，不套 `bundle/`，不使用覆盖包/差异包。Base 和 Pro 通过选择与部署时生成实现。
3. 一份 main 同时携带 Base 与 Pro 所需数据：Base 运行时、`index.yaml`、九套辅助码规范源（`codes/`）、九份拆分表（`chaifen/`）、四个 Pro 模板（`variants/wanxiang-pro/`）。
4. 部署目标做成“向导里的选择”：**Base 与 Pro 二选一，Pro 再选九种辅助码之一**；不再把九种辅助码和 T9 拆成十一个并列的部署配置。
5. T9/T9i 保留在 Base 运行时中，不单列部署目标；默认只启用 `wanxiang`。
6. 目标是可直接使用的**标准方案**：保留上游的 `wanxiang.schema.yaml`、`wanxiang.dict.yaml`、`default.yaml`、lua/opencc 与目录名，不把方案改成只有自己程序能读的专有格式。

## 设计决策

| 决策 | 理由 |
| --- | --- |
| `source` 手改、`main` 生成 | 源文件、上游原件、生成器与参考哈希可审计；`main` 可以按任意版本重新产出并逐字节校验 |
| `main` 根目录就是 Base | 满足“标准方案”的直接使用方式；`bamboo/` 只收纳本仓库元数据，不挡在 Rime 方案目录结构前 |
| Pro 输出目录只含方案文件 | Pro 目标 = 72 个公共文件 + 4 个模板 + 8 个部署时生成词典；不含 Base 独有的主 schema/主词库/Base 词库/opencc 文本源/`custom_phrase.txt` 等 |
| T9/T9i 归 Base 运行时 | 上游把 T9/T9i 当作 Base 的一部分；应用可自由显示按键方案，但数据里它们不是另一份词典 |
| 不设 bundle、不分发预注入文件 | 旧设计产生大量重复、且容易出现“预生成包与部署时生成不一致”；规范源 + 确定性生成器可以逐字节对照上游 |
| Pro 模板保留上游默认 | 四模板九版本共用；`custom/wanxiang_pro.custom.yaml` 默认“自然码”是上游行为。所选辅助码决定注入的码；应用/用户需要在方案设置里把辅助码切到实际选择（或由应用改用户配置） |
| 上游数据基准用标签树，不用不一致的 Release 整包 | v18.4.3 Release 的 Base、wx、zrm 资产是旧快照；标签树与另七个 Pro 整包一致；锁文件记录两份证据 |
| 不修改上游数据语义 | 只做必要的增量词库挂接与 T9 字典名修正；不调整词条、词频、辅助码值、schema id、算法 |
| 参考部署器不进 main | main 保持纯方案；部署 API 属于应用和 source 工具链 |
| 交付前校验哈希而不是“看起来能跑” | 上游 `generated_reference` 记录 72 个 Pro 词库（9 套 × 8 份，含本仓库的 `BambooUpdate` 派生）与 9 份拆表的 SHA-256，`verify --full` 逐字节核对；`BambooPopular` 不进静态索引，其 `.pro` 由客户端启用/下载时现场生成；未获授权的真实安装/服务操作一律不做 |
| 词典数据持续日更、方案升级人工发布 | 11 份内置词典与 7 份额外分类从 `rime-wanxiang-data@wanxiang` 白名单日更；方案版本与辅助码/模板改动仍人工验证发布，避免把数据滚动当成方案升级 |
| 一份工作流更新三分支并镜像 GitHub→CNB | `source` 为源、`main`/`extra-dicts` 为生成数据；三分支内容确定，CNB 项目端不做独立改动，让两平台同源保持一致 |

## 非目标

- 不是 amzxyz 的官方发行版，不修改、不发布上游仓库；不声称官方背书。
- 不承担线上账号、CDN 或终端自动更新服务；本仓库定义数据格式、生成、对照、参考部署，并用 GitHub Actions 做上游词典同步及 GitHub→CNB 镜像。自动同步不 bump 版本、不发 tag/Release，也不改真实用户目录。
- 不在本仓库里实现输入法 UI、安装器、升级服务或真实用户配置迁移。
- 不打包/改写 librime 内核；T9i 的 `t9_processor` 是上游对特定内核扩展的引用，见 `VERIFICATION.md` 的已知边界。

## 已撤销的旧设计

第一版把 main 做成了 `bundle/` + `profiles.json` + 十一个 pre-render profile（`pro-<aux>`、`t9` 等），并有 `apply`、`verify` 等部署状态管理逻辑；辅助码生成器把 `codes/*.json` 编译进覆盖包，Pro 输出目录是另一个静态包。用户审阅后指出这既不是“直接可用的完整方案”，也把部署时才做的 Pro 生成提前固化，且占空间的重复数据过多。第二版（当前设计）整体撤销这些内容：

- 不再有 `bundle/`、`profiles.json`、`profiles/`、`deploy_targets` 的十几个静态条目、`apply` 状态机、预生成覆盖包。
- `tools/deploy.py` 仅剩列出目标、渲染到指定目录、核验渲染结果的参考能力；不再读写真实用户目录、不跟踪安装状态。
- 旧的 `dist/main`、`dist/variants`、旧 zip 均视为旧设计产物删除；新的 `dist/main` 由当前 `source` 重新生成。

## 约束

- 产品/输入法源码（`src/weasel` 等）不在本仓库；本仓库只有数据、生成器、参考部署器与文档。
- GitHub 是源与工作流的运行地；CNB 只作三支镜像，不单独编辑或直接同步，避免两处产生分叉。镜像令牌只通过 GitHub Secret 提供。
- 严禁未经用户明确授权安装/覆盖 `C:/Program Files/BambooIME`、启停真实服务或读写真实 `%APPDATA%/BambooIME`。验证用临时目录或 `build/tmp` 下隔离数据根。
- 文档 UTF-8 无 BOM、LF；含中文的 Windows PowerShell 脚本用 UTF-8 带 BOM；构建日志按 CP936 读取。
- 新增或变更依据都要有可复核的文件/哈希；报告区分“已验证”“未验证”。
