# 部署与使用

本文面向拿到 `Bamboo_wanxiang` 的 **main 分支或 zip** 的使用者，以及 BambooIME/其他宿主的集成开发者。main 根目录就是一份可加载的万象拼音 Base 方案；Pro 由宿主或参考部署器在部署时生成。

> 本仓库的脚本只写你明确给出的输出目录，不读写系统 Rime 目录，不读写 `%APPDATA%/BambooIME`，也不安装/覆盖 `C:/Program Files/BambooIME`。真正把文件放进用户数据目录、合并已有配置、备份/回滚由宿主应用在明确授权下完成。

## 1. main 里有什么（应用可直接读）

- 根运行时（96 个方案文件）：万象 Base 的 schema、dict、lua、opencc、T9/T9i 等，可直接作为 Rime 方案文件。
- `bamboo/index.yaml`（`format: bamboo.wanxiang.index/2`）：供程序读取的唯一入口。关键字段见 `ARCHITECTURE.md`。可用任意 YAML 1.1 解析器读，但这是严格子集；本仓库的 `tools/yaml_subset.py` 只读这一子集。
- `manifest.json`（`format: bamboo.wanxiang.manifest/3`）：124 个交付文件的 `path/size/sha256`，不包含清单自身，也不包含 `.github/workflows/` 下的 3 份仓库自动化元数据（`sync-dicts.yml`、`release-dicts.yml`、`rebuild-bamboo.yml`）；应用可先校验哈希再消费。
- `bamboo/codes/<aux>.yaml`（9 份，明文 YAML 规范源，**非 JSON**）、`bamboo/chaifen/chaifen_<aux>.txt`（9 份拆分表）、`bamboo/variants/wanxiang-pro/`（4 份 Pro 模板）。
- `README.md`、`NOTICE.md`、`LICENSE`、`.gitattributes`、`.gitignore`：随包文档/仓库属性，不是 Rime 方案需要的文件。
- `.github/workflows/` 下的 3 个仓库自动化元数据（`sync-dicts.yml` 每日同步/镜像、`release-dicts.yml` 词库滚动 Release、`rebuild-bamboo.yml` 重建 main/zip）：不是 Rime 运行文件，也不进发布 zip。

### Base 用户：直接使用

- 若用户想直接把 main 当作一个干净方案目录：把 main 里的根运行时文件（96 个，其余 `bamboo/`、`manifest.json`、README/NOTICE/LICENSE 和 `.github/` 是元数据/自动化，不需要加载）复制到 Rime 用户目录，或使用下面的渲染器只取方案文件。实际选择哪个 Rime 用户目录由用户/宿主决定。
- 也可以不复制，直接用部署器渲染 Base：

```powershell
# 在 source 分支根目录，或把 tools/deploy.py 与 tools/yaml_subset.py 一起提供给 Python 3.9+
python tools\deploy.py render --main .\dist\main --target wanxiang-base --out .\out-base
python tools\deploy.py verify --main .\dist\main --target wanxiang-base --dir .\out-base
```

`out-base` 得到 96 个文件，不包含 `bamboo/` 元数据、`manifest.json`、文档或 `.github/`。首次使用需要让 Rime 重新部署以编译词库；Rime 生成的构建缓存由 Rime 管理，不在本仓库输出里。

`default.yaml` 的 `schema_list` 默认只启用 `wanxiang`。要使用随 Base 交付的 T9/T9i，在部署目录的 `default.yaml` 里把 `wanxiang_t9` / `wanxiang_t9i` 对应行取消注释（或添加同格式的 `- schema: ...` 项），重新部署（触发 Rime 维护以编译该方案词库）后再切换到对应方案。不改 `schema_list` 时，即使文件存在，`select_schema("wanxiang_t9")` 也没有已编译的词典与候选。`wanxiang_t9i` 的 `t9_processor` 是官方 librime 1.19.0 不含的上游扩展，见 `VERIFICATION.md`。

## 2. Pro：选择辅助码后在部署时生成

### 参考命令

```powershell
# 先看可选项目和辅助码
python tools\deploy.py list --main .\dist\main

# 在工作目录生成所选版本的方案文件（out 必须不存在/为空）
python tools\deploy.py render --main .\dist\main --target wanxiang-pro --aux zrm --out .\out-pro-zrm

# 可核验输出（与再次内存渲染/清单逐字节比较）
python tools\deploy.py verify --main .\dist\main --target wanxiang-pro --aux zrm --dir .\out-pro-zrm
```

九种 `--aux`：`wx`、`moqi`、`flypy`、`zrm`、`tiger`、`wubi`、`hanxin`、`shouyou`、`shyplus`。不存在的辅助码、漏传 `--aux`（Pro 必需）、向非空目录渲染都会失败退出非 0。

### 输出结构与数量

Pro 输出共 **85 个文件**：

- 72 个 `common_files`（公共 Base 运行时，除 Base 专属的 `wanxiang.schema/dict`、7 份未注入词库、T9 三件套、`custom/wanxiang.custom.yaml`、`default.yaml`、`custom_phrase.txt`、`lua/data/chaifen.txt`、opencc 文本源等）；
- 4 个 `bamboo/variants/wanxiang-pro/` 模板覆盖到目标路径（`default.yaml`、`wanxiang_pro.schema.yaml`、`wanxiang_pro.dict.yaml`、`custom/wanxiang_pro.custom.yaml`）；
- 8 个部署时注入的词典：`dicts/cuoyin.pro.dict.yaml`、`dicts/diming.pro.dict.yaml`、`dicts/duoyin.pro.dict.yaml`、`dicts/jichu.pro.dict.yaml`、`dicts/mingren.pro.dict.yaml`、`dicts/yiren.pro.dict.yaml`、`dicts/zi.pro.dict.yaml`、`dicts/BambooUpdate.pro.dict.yaml`；
- 1 个拆分表：把 `bamboo/chaifen/chaifen_<aux>.txt` 放到 `lua/data/chaifen.txt`。

输入是 main 里的八份词库（七份核心 Base 词库 + `BambooUpdate` 增量词库）与 `bamboo/codes/<aux>.yaml`（**读取 main 内的规范源，不在部署时读 CSV 或 `tools/upstream/aux_go.py`**）。注入规则移植自上游 `aux_go.py`：对词典正文每一行（Tab 分隔），第二列的每个读音字母 token 后追加该汉字在所选辅助码中的码，多个字以 `;` 连接；无辅助码的字/读音保持原样。注释、表头、BOM、换行形态按原行保留；不重新排序、不改词频。例（zrm 探针）：

```text
阿爸	ā;ek bà;fb	716
```

### 首次启用 Pro 的提醒：辅助码选项

Pro 的四模板在九个版本间共用；`custom/wanxiang_pro.custom.yaml` 是上游默认配置，默认选中的辅助码类别是**自然码**。`--aux` 只决定注入到词库里的码与 `chaifen.txt` 的内容，**不会自动改用户配置的辅助码选项**。因此：

- 选择 `zrm` 的用户可直接使用默认配置；
- 选择其他辅助码（wx/moqi/...）时，宿主应在用户配置里选择对应辅助码，或明确提示用户在 Rime 方案设置中切换。上游在 `wanxiang_pro.custom.yaml` 的 `pro_aux`/设置项下有相应选项（具体以 main 中实际配置和 Rime 方案设置为准）；本仓库不改上游配置键名。

这是继承上游 Pro 整包的行为；本仓库不再生成九份预置 custom 覆盖包。

### 用户自定义文件

- 上游惯例中 `custom/*.yaml` 的示例配置（如 `custom/wanxiang.custom.yaml`、`custom/wanxiang_pro.custom.yaml`）是**样例**：通常需要复制到 Rime 用户目录根部、重命名为实际部署中生效的 `wanxiang.custom.yaml`/`wanxiang_pro.custom.yaml` 后才会被 Rime 当作 `schema@custom` 覆盖读取。上游 18.4.3 的 `custom/` 目录本身就是“样例目录”。BambooIME 现有安装器如何处理这些文件由其自身负责；本仓库/参考部署器**不会**自动把 `custom/` 里的样例搬到根部或合并用户数据。
- 如果用户已经有自己的 `wanxiang.custom.yaml`、`wanxiang_pro.custom.yaml` 或其他用户词典/配置，宿主不要直接覆盖；应备份、合并或保留用户配置。参考部署器的 `render` 只产生干净目录，不做用户数据合并。
- 不要删除用户自己创建的 `*.custom.yaml`、`userdb/`、Rime 生成的缓存来“清理”；本仓库没有针对真实用户目录的卸载逻辑。

## 3. 宿主集成（BambooIME 参考）

BambooIME 可将 main（仓库 `main` 分支或 zip 解出目录）作为本地数据源：

1. 读 `bamboo/index.yaml`（或等价的 `deploy.load_index`）得到目标与 `auxiliary`；校验 `manifest.json`。也可用最小模型：目标 `wanxiang-base`（直接复制 96 项）或 `wanxiang-pro`（72 common + 4 overlay + 8 生成 + 1 拆分表）。
2. 向导里呈现 Base / Pro；选 Pro 再呈现 `auxiliary[*].title`（九项）。
3. 将准备好的方案文件写入应用管理的 Rime 数据目录（由应用现有的目录选择/权限机制决定）；首次启用 Pro 非自然码时提示或写入辅助码选项。
4. 之后由 Rime 重新部署。升级前备份旧目录或保留上一版，升级后按 `manifest.json` 或宿主自己的清单核验；不要在运行时热替换正在被 Rime 读取的文件。

参考实现 `tools/deploy.py` 是纯标准库 Python，可独立运行，也可把注入/渲染规则移植到应用语言。Python 侧主要入口（`tools/deploy.py`）：

```python
load_index(main_dir: Path) -> dict             # 读 main/bamboo/index.yaml（严格子集）
resolve_target(index, target_id, aux=None)     # 解析/校验 target 与 aux
build_plan(main_dir, index, target_id, aux=None) -> list[dict]  # 渲染文件计划
render(main_dir, target_id, out_dir, aux=None) -> dict          # 写到空/不存在目录；返回 target/kind/aux/files/version 等
verify(main_dir, target_id, target_dir, aux=None) -> list[str]  # [] 通过；否则返回错误信息列表
inject_aux_codes(text, aux_map, sep=";", label="") -> (str, warnings)
```

也可直接命令行调用（见上）。应用不得假设部署器是 main 的一部分；它只随 source 提供。

## 4. 升级、回滚与故障处理

- **升级 Base**：重新下载/切换到新 main，比较 `bamboo/index.yaml.version`（仓库版本，如 0.3.0）与 `wanxiang_version`（18.4.3）；按同样目标重新渲染到干净输出后，由宿主替换受管文件并保留用户配置。内置词典可能每日更新而版本号不变；是否采用数据更新由宿主重新校验清单并按受管文件升级决定。
- **换 Pro 辅助码**：用新的 `--aux` 渲染到干净目录；替换旧的 8 个 `.pro.dict.yaml` 与 `lua/data/chaifen.txt` 以及可能变化的公共文件。用户配置里若已保存旧辅助码选项，需要宿主/用户改成新辅助码。
- **回滚**：恢复升级前的目录备份（最简单：保留上一版部署目录/整个 Rime 数据目录备份）；参考部署器不维护状态机、也不自动删除旧文件。
- **`verify` 报某文件 SHA 不符**：说明目标文件被修改或不是依同一 main 渲染。渲染到新的空目录重新对比；若目标里是用户自定义或 Rime 生成物，不要直接用 verify 的“必须完全一致”结论当作失败，应改为对照宿主受管文件清单处理。
- **T9i 日志的 `t9_processor` 错误**：是官方 librime 不含该处理器的已知边界，见 `VERIFICATION.md`；不影响 Base/Pro 主方案，也不代表部署器写坏。

## 5. 验证隔离

需要做 Rime 行为验证时，使用独立 librime 探针和**专用临时数据目录**（例如 `build/tmp/...` 或 `%TEMP%` 下的隔离目录），`user_data_dir`/`shared_data_dir` 都指向该探针目录，不能指向真实 `%APPDATA%/BambooIME` 或用户 Rime 目录；验证完关闭探针并删除临时目录。不得因验证启停真实服务或覆盖真实程序目录。详细记录见 `VERIFICATION.md`。
