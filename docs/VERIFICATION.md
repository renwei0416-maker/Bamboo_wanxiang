# 验证记录

记录时间：2026-12-29（Asia/Shanghai）。本记录对应**当前第二版设计**：`main` 根目录直接是标准 Base 运行时，并附 `index.yaml`、九套辅助码规范源、九份拆分表与 Pro 模板；Base 与 Pro 由部署器渲染，Pro 词库在部署时现场生成。第一版 `bundle/`、`profiles.json`、11 个预渲染 profile 与 `apply` 状态机已撤销，不再属于交付或验证范围。

环境：Windows，Python 3.12.10，Git 2.55.0，本仓库版本 0.2.0，上游数据版本 18.4.3。测试只操作本仓库、系统临时目录与 `build/tmp` 下的隔离目录；没有安装或覆盖程序、没有启动或停止真实服务、没有读写真实 `%APPDATA%/BambooIME`。

## 1. 规范源与上游数据

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 上游原始哈希 | `python tools/build.py check-source` | 通过：CSV、`tools/upstream/aux_go.py`、五笔静态表 SHA-256 与 `upstream.lock.json` 一致；九版本规范源、四模板与根文档元数据存在 |
| CSV ↔ YAML 一致性 | `python tools/migrate_aux.py --check` | 通过：九套 `codes/<aux>.yaml` 条目与 CSV 派生完全一致；八份非 wubi 拆表字节等于 CSV 派生；wubi 拆表哈希等于锁文件 |
| 旧生成器拆表对照 | 一次性只读对照（未改文件） | 9/9 份 `sources/auxiliary/chaifen/chaifen_<aux>.txt` 与上一版生成器的对应拆表字节一致（wx 631567、moqi 673900、flypy 578767、zrm 693395、tiger 619853、wubi 699643、hanxin 117693、shouyou 292498、shyplus 104947 B） |
| 九版本统计 | `python tools/migrate_aux.py` 输出 | 注入表条目/拆表行数：wx 46206/46206、moqi 46068/46068、flypy 46205/46209、zrm 45915/45915、tiger 43171/43171、wubi 40493/43225、hanxin 8329/8329、shouyou 20890/20890、shyplus 8070/8070；重复码行 0 |

上游标签树、Release 资产差异（Release 的 base、wx、zrm 内嵌旧快照）与来源判定见 `docs/DATA_AND_VARIANTS.md`、`docs/UPSTREAM_DIFF.md`；本仓库一律以标签树为基准。

## 2. 构建、单元测试与清单

| 检查 | 命令/对象 | 结果 |
| --- | --- | --- |
| 规范源回归 | `python -m unittest discover -s tools/tests -v` | 通过：**Ran 11 tests in 29.171s，OK**（2026-12-29 最终代码状态复跑）。`test_source.py` 4 项（锁文件与九版规范源、main 索引布局、index/codes roundtrip、旧双引号 codes 兼容）；`test_deploy.py` 7 项（main 清单与 125 文件布局、Base/T9 渲染与词典修复、pro-zrm 的 7+1 参考哈希、辅助码注入与 passthrough、非空输出目录拒绝、未知 target/aux 拒绝、`verify` 篡改/多余文件检测） |
| 构建 main | `python tools/build.py main --out dist/main` | 通过：成品 **125 文件**（运行时 96 + metadata/规范源/拆表/模板），`manifest.json` 记录 **124** 个文件；`index.yaml` 版本 0.2.0、上游 v18.4.3、2 个 target、9 个辅助码、Base 源文件 95 |
| 清单与完整渲染验收 | `python tools/build.py verify --main dist/main --full` | 通过：124 个清单文件存在且 SHA-256 一致，index 布局校验通过；`wanxiang-base` 渲染 **96** 文件；`wanxiang-pro` 九个辅助码各渲染 **84** 文件；63 个生成的 Pro 词库与 9 份拆分表逐个命中 `upstream.lock.json` 的 `generated_reference` SHA-256；各 target 输出未混入 `codes/`、`chaifen/`、`variants/`、`index.yaml` 或错误类型的词库 |
| 渲染/核验命令 | `python tools/deploy.py verify --main dist/main --target wanxiang-base --dir <渲染目录>`；对 `wanxiang-pro --aux zrm` 同样执行 | 通过（对隔离渲染目录返回 0）；`deploy.py list --main dist/main` 正常列出 `wanxiang-base`、`wanxiang-pro` 与九个 `--aux` |

`verify --full` 及 CLI 渲染不写 `main`、不联网，只在系统临时目录/隔离输出目录生成文件。`main` 的最终目录不含 `bundle/`、不含预生成 `*.pro.dict.yaml`；根 `lua/data/chaifen.txt` 是 Base 的空占位。

## 3. 打包与检出

- `python tools/build.py zip --main dist/main --out dist/Bamboo_wanxiang-0.2.0.zip`：通过。最终 zip **30,497,583 B**，共 **125 条目**，全部位于 `Bamboo_wanxiang-0.2.0/` 前缀下，SHA-256 `9da89050a0a015d50c094e06305e9adbfca95454be9029dae45b617997878743`；`testzip()` 无损坏，逐条目与 `dist/main` 比较 125/125 字节一致。大小与 SHA-256 写入 `dist/Bamboo_wanxiang-0.2.0.zip.sha256`（不写进包内，避免自引用改变哈希）。
- `main` 根自带 `.gitattributes`（`* -text`，图片与二进制类型另标 `binary`）与 `.gitignore`，并由清单保护。已实测：把 `dist/main` 写入 main 根提交 `fb6c891` 后，在隔离目录以 `core.autocrlf=true` 强制重新检出（`git rm -r --cached .` 后 `git reset --hard`），工作树 clean；`README.md` 7,764 B、CRLF 0、无 BOM，并与 `dist/main` 逐字节一致；对该检出目录运行 `python tools/build.py verify --main <检出目录> --full` 通过（Base 96 文件，九个 Pro 各 84 文件）。检出与验收日志见 `build/tmp/final-probe/clone-verify.log`。
- `main` 与 `source` 是两个没有共享历史的根提交；`main` 的树就是 `dist/main` 所对应的可部署 Base 方案根，`source` 保存全部源码、规范源与测试，`dist/`、`build/` 被忽略。当前没有配置远端，未推送、未创建标签或 Release。

## 4. 实际 librime 引擎加载（最终 main 重新渲染）

探针：独立 `probe.exe`（Windows x64，源码 `tmp/n56-rime-verify/probe.cpp`；只链接官方 **librime 1.19.0** 的 `rime.dll` 与其依赖）。它不安装、不接入系统输入法，不访问真实 `%APPDATA%/BambooIME`。本轮先把最终 `dist/main` 重新渲染到 `Bamboo_wanxiang/build/tmp/final-probe/shared-*`，每个场景使用独立空用户目录、独立日志目录，由探针触发 Rime 维护、切换 schema、读取候选；全部进程退出码 0。

| 检查 | 输入 | 观察结果 |
| --- | --- | --- |
| Base（`wanxiang`） | `nihao`、`haonz` | `select_schema(wanxiang)=1`、`english=1`、`ascii_mode=0`；候选首项分别为“你好”“好难找”。 |
| T9（`wanxiang_t9`） | `64426` | 需先在隔离副本的 `default.yaml` `schema_list` 中启用 `wanxiang_t9` 并重新维护（见下）；之后 `select_schema=1`，预编辑 `ni hao〔表情：👋〕`，候选首项“你好”，无 `t9_processor` 报错。 |
| T9i（`wanxiang_t9i`） | `64426` | 同样在隔离副本启用后，`select_schema=1`，预编辑相同，候选首项“你好”（注释 `ni hao`）。Rime 日志有 `error creating processor: 't9_processor'`：上游引用的“元书 T9 处理器”不在官方 librime 1.19.0 中；未删改该上游引用。候选/词典仍能加载并出候选。 |
| 九个 Pro（`wanxiang_pro`） | `nihk`、`nihao` | 九版 `select_schema(wanxiang_pro)=1`、`english=1`；`nihk` 首项全部“你好”。`nihao` 首项：wx/moqi/flypy/zrm/shouyou/shyplus 为“泥蛤”，tiger 为“逆奥”，wubi 为“睨”，hanxin 为“泥蛤哦”——Pro 模板默认选自然码双拼，不同辅助码版本的词库编码/排序不完全相同，属上游行为。 |
| Pro zrm 的辅助码已生效（示例） | `vfj`、`vf`、`ni/re`、`hk/nz`、`nire` | `vfj` 首项“镇”而 `vf` 首项“真”（镇第二）；`ni/re` 首项“你”；`hk/nz` 首项“好”；`nire` 首项“你热”（你第二）。说明部署时注入的辅助码列被 librime 编译/排序使用。 |

**T9/T9i 启用条件（探针实际发现并已写入 README/DEPLOYMENT）**：仅对默认 Base（`schema_list` 只有 `wanxiang`）调用 `select_schema("wanxiang_t9")` 时，由于维护阶段没有编译 T9 词典，得到 `page_size=0`、无候选，日志报缺少 `build/wanxiang_t9.prism.bin` 等；文件存在并不等于已启用。把 `default.yaml` 的 `schema_list` 加入对应 `wanxiang_t9` / `wanxiang_t9i` 条目并重新维护后，两个方案均正常编译并出候选。仓库的默认 `default.yaml` 保持上游状态（仅 `wanxiang`），不默认启用 T9；本文第 4 节的结果不声称“不改配置也能选择 T9”。

九组 Pro 的 stderr 中只有可选的语法模型缺失提示（`wanxiang-lts-zh-hans.gram` 未随上游数据包发放，每组 27 条相关日志），按过滤统计 `nonGrammar=0`；日志中的 `missing build info` 是首次维护的提示性信息，不是词库编译失败。Base 亦有同样的可选语法模型缺失提示，候选正常。全部探针均未安装/替换任何程序。

## 5. 未验证范围

- 未安装新程序，未修改真实 `%APPDATA%/BambooIME`、真实 Rime 用户目录或 `C:/Program Files/BambooIME`，未启动/停止真实服务。
- 未做真实系统 TSF 输入法 UI 的端到端人工输入验收；本仓库为数据方案，平台兼容性取决于用户/宿主使用的 Rime 发行版。本轮隔离探针只验证了官方 librime 1.19.0，不代表已在真实小狼毫 0.18.0（或其他内核）中验收。
- **T9i 的上游处理器差异**：`t9_processor` 的高级行为未在官方 librime 下验证；官方内核下只确认了候选仍可加载，日志有处理器创建错误。需在带该扩展的定制内核再验证。
- Pro 的辅助码类别由用户配置的 `pro_aux` 等选项决定；`--aux` 只生成对应词库/拆分表，不会自动改 Rime 用户配置。本仓库未做真实 Weasel 设置界面的辅助码切换验收；九版的 `nihk` 候选与注入词库参考哈希已覆盖。
- 未推送 GitHub/CNB，未创建 tag 或 Release；未在 GitHub/CNB 上验证。上游 Release 资产快照差异已记录，不影响本仓库从标签树构建。
