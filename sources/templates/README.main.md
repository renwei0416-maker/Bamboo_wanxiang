# Bamboo_wanxiang {{BAMBOO_VERSION}}（main 方案包）

本目录是一套可直接使用的 **万象拼音（Rime / 小狼毫 Weasel）方案数据包**，同时附带生成九种 Pro 辅助码版本所需的资源。它不是 amzxyz 的官方仓库；上游来源、署名和许可见 [`NOTICE.md`](NOTICE.md) 与 [`LICENSE`](LICENSE)。

- 万象数据基准：上游 `amzxyz/rime-wanxiang` **{{WANXIANG_VERSION}}** 标签树（commit `{{UPSTREAM_COMMIT}}`）。
- 本包版本：**{{BAMBOO_VERSION}}**。`main` 是生成物，请勿手工编辑；生成器、测试和详细文档在 source 分支。

## 目录结构

```text
# 根目录：一套完整的万象拼音 Base 方案，同时也是 Pro 的公共文件来源
default.yaml                     Base 默认配置（只启用 wanxiang；T9/T9i 文件保留、默认不启用）
wanxiang.schema.yaml             万象标准版主方案
wanxiang.dict.yaml               Base 系统词库入口（已导入 wanxiang_bamboo）
wanxiang_bamboo.dict.yaml        BambooIME 增量词库（version: "{{BAMBOO_VERSION}}"）
wanxiang_t9.schema.yaml          T9 九键方案（dictionary 引用已修复为 wanxiang）
wanxiang_t9i.schema.yaml         T9i 九键方案（同上）
...                              其余万象方案、词库、lua、opencc 等上游 Base 文件
version.txt                      上游万象版本标识（{{WANXIANG_VERSION}}）

index.yaml                       ★ 方案索引：部署目标、Base/Pro 文件划分、辅助码路径
manifest.json                    本包文件清单（路径、字节数、SHA-256）
codes/<aux>.yaml                 九套辅助码规范源（未注入的明文 YAML）
chaifen/chaifen_<aux>.txt        九份对应拆分表
variants/wanxiang-pro/           Pro 的四个公共模板文件（见下）
README.md / NOTICE.md / LICENSE  说明、署名、许可
```

`variants/wanxiang-pro/` 下是四份 Pro 模板：

```text
default.yaml                            Pro 默认配置（启用 wanxiang_pro）
wanxiang_pro.schema.yaml                Pro 主方案
wanxiang_pro.dict.yaml                  Pro 系统词库入口（已导入 wanxiang_bamboo）
custom/wanxiang_pro.custom.yaml         Pro 自定义配置
```

## Base：直接使用

根目录的运行时文件就是完整的万象 Base 方案。把下列文件按原目录结构放进单独的 Rime 用户数据目录，然后让 Rime 重新部署（例如小狼毫的“重新部署”）即可：

- `index.yaml` 的 `common_files`（两个目标共用）；
- `index.yaml` 的 `base_only_files`（Base 独有，含 Base 的 `default.yaml` 与空的 `lua/data/chaifen.txt`）。

**不要**把 `index.yaml`、`manifest.json`、`README.md`、`NOTICE.md`、`LICENSE`、`.gitignore`、`.gitattributes`、`codes/`、`chaifen/`、`variants/` 复制到 Rime 用户目录；它们不是方案运行时文件，由部署器/应用读取。

Base 相对上游的改动只有：

- 修复 `wanxiang_t9.schema.yaml` / `wanxiang_t9i.schema.yaml` 中不存在的 `dictionary: wanxiang_lite` → `wanxiang`；
- `wanxiang.dict.yaml` 的 `import_tables` 末尾加入 `wanxiang_bamboo`；
- 加入 `wanxiang_bamboo.dict.yaml`（BambooIME 增量词库，独立文件，未改上游词条）；
- 去掉上游说明文档（`README.md`、`AGENTS.md` 换成这里的 README）。

T9/T9i 不在独立部署目标中：它们是 Base 运行时的一部分，默认配置只启用 `wanxiang`。需要时在部署目录的 `default.yaml` 中把 `schema_list` 下 `wanxiang_t9` / `wanxiang_t9i` 行取消注释（或自行加入），重新部署（触发 Rime 维护）后再切换到对应方案；不改 `schema_list` 的话它们不会出现在方案菜单里。`wanxiang_t9i` 引用的 `t9_processor` 需要带该扩展的内核，官方 librime 1.19.0 只见日志报错但候选仍可用；详见 source 分支的 `docs/VERIFICATION.md`。

## Pro：按辅助码在部署时生成

Pro 不预先提交九份词库，而是用 `index.yaml` 和 `codes/<aux>.yaml` 现场生成。对所选辅助码 `<aux>`：

1. **公共文件**：复制 `index.yaml` 的 `common_files`。
2. **Pro 模板**：把 `variants/wanxiang-pro/` 下的文件按相对路径放到目标根（即 `default.yaml`、`wanxiang_pro.schema.yaml`、`wanxiang_pro.dict.yaml`、`custom/wanxiang_pro.custom.yaml` 会覆盖/替代 Base 对应位置）。
3. **生成 7 个 Pro 词库**：按 `index.yaml` 的 `pro_generated_dicts`，读取 `dicts/<name>.dict.yaml`（Base 词库）与 `codes/<aux>.yaml`（该辅助码表），对每个词条按汉字注入辅助码，写成 `dicts/<name>.pro.dict.yaml`。七个词库是 `cuoyin`、`diming`、`duoyin`、`jichu`、`mingren`、`yiren`、`zi`。注入规则与上游 `aux_go.py` 相同：每个拼音音节后加 `;` 与该字的辅助码；多候选读法用 `,` 连接；一个词只有部分位置有码时其余位置留空。`aux_inject_separator` 在 `index.yaml` 中为 `;`。
4. **替换拆分表**：把 `chaifen/chaifen_<aux>.txt` 复制为 `lua/data/chaifen.txt`（`aux_chaifen_target`）。

**不要**复制 Base 独有文件（`base_only_files`，例如 Base 的 `wanxiang.schema.yaml`、`wanxiang.dict.yaml`、未注入的 `dicts/zi.dict.yaml` 等）到 Pro 输出；Pro 用 `wanxiang_pro.*` 与 `.pro.dict.yaml`。

可用辅助码（`<aux>`）：

| aux | 名称 |
| --- | --- |
| `zrm` | 自然码 |
| `wx` | 万象 |
| `moqi` | 墨奇 |
| `flypy` | 野鹤 |
| `tiger` | 虎码首末 |
| `wubi` | 五笔前2 |
| `hanxin` | 汉心码 |
| `shouyou` | 首右 |
| `shyplus` | 首右Plus |

> 辅助码版本决定注入词库的编码与拆分表；Pro 四模板沿用上游，`wanxiang_pro.custom.yaml` 的默认辅助码选项仍为自然码。首次部署后在 Rime 方案设置中选择实际使用的辅助码，或由部署应用按所选 `<aux>` 调整用户配置。

**`index.yaml` 关键字段**：`deploy_targets` 给出 `wanxiang-base` / `wanxiang-pro` 与各自 `kind`；`common_files`、`base_only_files` 划分根目录运行时文件；`pro_overlay_dir` 指定 Pro 模板目录；`pro_generated_dicts` 是「源词库 → 生成词库」七对映射；`auxiliary` 列出每套辅助码的 `codes` 与 `chaifen` 路径；`aux_chaifen_target` 是 Pro 拆分表落点。

## 参考部署器（在 source 分支）

本 `main` 分支不带可执行工具；source 分支的 `tools/deploy.py` 是纯 Python 标准库的参考实现，读取本包的 `index.yaml` 做渲染与校验。辅助码注入的规范实现在该工具内，应用可按同一规则独立实现。

```
python tools/deploy.py list   --main <本包目录>
python tools/deploy.py render --main <本包目录> --target wanxiang-base --out <空目录>
python tools/deploy.py render --main <本包目录> --target wanxiang-pro --aux zrm --out <空目录>
python tools/deploy.py verify --main <本包目录> --target wanxiang-pro --aux zrm --dir <已渲染目录>
```

渲染结果不包含 `index.yaml`、`codes/`、`chaifen/`、`variants/`，也不写 `.bamboo-*` 状态文件；切换版本、备份、回滚和写入真实用户目录由调用方负责。

## 许可与来源

- 万象上游 `amzxyz/rime-wanxiang` 采用 **CC BY 4.0**；原许可证见 [`LICENSE`](LICENSE)，来源、署名、修改说明与辅助码数据许可说明见 [`NOTICE.md`](NOTICE.md)。
- 上游 GitHub v18.4.3 Release 的 `rime-wanxiang-base.zip` 与 `wx`/`zrm` 两个 Pro 整包内嵌旧快照；本包以 **v18.4.3 标签树**为数据基准，核对记录保存在 source 分支（`upstream.lock.json`、`docs/UPSTREAM_DIFF.md`）。
- 九套辅助码源数据来自上游 `custom/aux_code.csv`；生成规则来自上游 `aux_go.py`。本包未修改辅助码表内容。
- 查询/帮助：<https://github.com/amzxyz/rime-wanxiang>。
