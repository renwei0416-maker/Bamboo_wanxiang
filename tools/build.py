#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bamboo_wanxiang 构建工具：source 分支生成可部署的 main 分支内容。

只使用 Python 3 标准库。命令（在仓库根运行）：
  python tools/build.py check-source
  python tools/build.py main --out <空目录>
  python tools/build.py verify --main <main 目录> [--full]
  python tools/build.py zip --main <main 目录> --out <zip 路径>

设计：
  * source 是唯一手工维护分支；main 是生成物，不手工改。
* main 根目录就是一套完整可用的 Rime 万象 Base 方案（含 dicts/BambooUpdate
  增量词库；dicts/BambooPopular 网络新词只存在于 extra-dicts 分支与 Release 资产）；并附带 bamboo/ 资源目录：index.yaml、九套辅助码 YAML/拆分表
    和 Pro 四模板。资源路径全部按 main 根目录书写。
   * 部署时按 bamboo/index.yaml 选择 wanxiang-base 或 wanxiang-pro；Pro 用所选辅助码
    注入 Base 的八个词库（七个内置核心词库与 BambooUpdate）并替换 lua/data/chaifen.txt，不把九套词库提交进 main。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Iterable, List, Optional, Tuple

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import deploy
import migrate_aux
import yaml_subset

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "sources" / "upstream"
BASE = UPSTREAM / "base"
PRO = UPSTREAM / "pro"
AUX = ROOT / "sources" / "auxiliary"
BAMBOO = ROOT / "sources" / "bamboo"
BAMBOO_UPDATE_ID = "BambooUpdate"
BAMBOO_POPULAR_ID = "BambooPopular"
TEMPLATES = ROOT / "sources" / "templates"
LOCK_PATH = ROOT / "upstream.lock.json"

MANIFEST_FILE = "manifest.json"
FORMAT_MANIFEST = "bamboo.wanxiang.manifest/3"
EXCLUDED_FROM_MAIN = {"README.md", "AGENTS.md"}  # 上游说明文件；根 README 由模板生成
RESOURCE_DIR = "bamboo"
INDEX_FILE = f"{RESOURCE_DIR}/index.yaml"
PRO_OVERLAY_DIR = f"{RESOURCE_DIR}/variants/wanxiang-pro"
SYNC_WORKFLOW_FILE = ".github/workflows/sync-dicts.yml"
RELEASE_DICTS_WORKFLOW_FILE = ".github/workflows/release-dicts.yml"
REBUILD_BAMBOO_WORKFLOW_FILE = ".github/workflows/rebuild-bamboo.yml"
# 仓库自动化文件属于 main 分支，但不属于方案内容：不进清单、zip 与部署结果。
REPOSITORY_FILES = frozenset({SYNC_WORKFLOW_FILE, RELEASE_DICTS_WORKFLOW_FILE, REBUILD_BAMBOO_WORKFLOW_FILE})
ZIP_DATE_TIME = (2020, 1, 1, 0, 0, 0)
PRO_DICT_BASES = ("cuoyin", "diming", "duoyin", "jichu", "mingren", "yiren", "zi", BAMBOO_UPDATE_ID)

# Base 整包相对 Pro 输出缺少的路径（与上游 package_schema_pro 的排除规则一致）。
# 其中 default.yaml 与 lua/data/chaifen.txt 在 main 中仍属 Base 独有文件/资源。
BASE_ONLY_FILES = frozenset(
    {
        "custom/wanxiang.custom.yaml",
        "custom_phrase.txt",
        "default.yaml",
        "dicts/cuoyin.dict.yaml",
        "dicts/diming.dict.yaml",
        "dicts/duoyin.dict.yaml",
        "dicts/jichu.dict.yaml",
        "dicts/mingren.dict.yaml",
        "dicts/t9_abbrev.dict.yaml",
        "dicts/yiren.dict.yaml",
        "dicts/zi.dict.yaml",
        "lua/data/chaifen.txt",
        "opencc/wanxiang/HKVariants.txt",
        "opencc/wanxiang/STCharacters.txt",
        "opencc/wanxiang/STPhrases.txt",
        "opencc/wanxiang/TWVariants.txt",
        "opencc/wanxiang/emoji.txt",
        "wanxiang.dict.yaml",
        "wanxiang.schema.yaml",
        "wanxiang_abbrev_t9.dict.yaml",
        "wanxiang_abbrev_t9.schema.yaml",
        "wanxiang_phrase_t9.schema.yaml",
        "wanxiang_t9.schema.yaml",
        "wanxiang_t9i.schema.yaml",
    }
)
PRO_OVERLAY_FILES = frozenset(
    {
        "default.yaml",
        "wanxiang_pro.dict.yaml",
        "wanxiang_pro.schema.yaml",
        "custom/wanxiang_pro.custom.yaml",
    }
)
# 每日同步只允许更新这些内置词典；新增上游词典不会自动进入 main。
BUILTIN_DICT_IDS = (
    "abbrev", "cuoyin", "diming", "duoyin", "en", "jichu",
    "mingren", "mixed", "t9_abbrev", "yiren", "zi",
)
DICTS_SNAPSHOT_FORMAT = "bamboo.wanxiang.dicts-snapshot/1"


def sha256_file(path: Path) -> str:
    return deploy.sha256_file(path)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def dump_json_text(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def read_version() -> str:
    return (BAMBOO / "version.txt").read_text(encoding="utf-8").strip()


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def write_text(dst: Path, text: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(text.encode("utf-8"))


def fix_t9_dictionary(text: str, label: str) -> str:
    """上游 Base 的 T9/T9i 引用了不存在的 wanxiang_lite；Base 完整运行时使用 wanxiang。"""
    pattern = re.compile(r"(?m)^([ \t]*dictionary:[ \t]+)wanxiang_lite([ \t]*#.*)?$")
    fixed, count = pattern.subn(lambda m: m.group(1) + "wanxiang" + (m.group(2) or ""), text)
    if count != 1:
        raise RuntimeError(f"{label}: 期望恰好 1 行 dictionary: wanxiang_lite，实际 {count}")
    return fixed


def set_dict_version(text: str, label: str) -> str:
    """把增量词库头的 version 行同步为 Bamboo_wanxiang 数据版本。"""
    new_text, count = re.subn(r'(?m)^version:[^\r\n]*$', f'version: "{read_version()}"', text, count=1)
    if count != 1:
        raise RuntimeError(f"{label}: 找不到 version: 行")
    return new_text


def add_bamboo_import(text: str, label: str, pro: bool = False) -> str:
    """在 Rime 词库头的 import_tables 列表末尾、`...` 之前加入增量词库。

    Base 的 import_tables 直接读取 dicts/BambooUpdate 原始词库；Pro 顶层模板读取
    部署时由辅助码生成的 dicts/BambooUpdate.pro。
    """
    if BAMBOO_UPDATE_ID in text:
        raise RuntimeError(f"{label}: 已包含 {BAMBOO_UPDATE_ID}，不再重复插入")
    target = f"dicts/{BAMBOO_UPDATE_ID}.pro" if pro else f"dicts/{BAMBOO_UPDATE_ID}"
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    in_imports = False
    for index, line in enumerate(lines):
        if line.startswith("import_tables:"):
            in_imports = True
            continue
        if in_imports and line.strip() == "...":
            lines.insert(index, f"  - {target}      # BambooIME 增量词库（非上游万象词库）{newline}")
            return "".join(lines)
    raise RuntimeError(f"{label}: 找不到 import_tables 后的 `...`，无法加入增量词库")


def upstream_info(lock: dict) -> dict:
    return {
        "repository": lock["repository"],
        "release": lock["release"],
        "release_commit": lock["release_commit"],
        "release_url": lock["release_url"],
        "license": lock.get("license", "CC-BY-4.0"),
    }


def verify_lock_source() -> tuple[dict, List[str]]:
    errors: List[str] = []
    lock = load_json(LOCK_PATH)
    if lock.get("format") != "bamboo.upstream.lock/2":
        errors.append("upstream.lock.json format 不是 bamboo.upstream.lock/2")
    snapshot = lock.get("dicts_snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("format") != DICTS_SNAPSHOT_FORMAT:
        errors.append(f"upstream.lock.json dicts_snapshot format 不是 {DICTS_SNAPSHOT_FORMAT}")
    else:
        if snapshot.get("repository") != "amzxyz/rime-wanxiang-data" or snapshot.get("ref") != "wanxiang":
            errors.append("dicts_snapshot 的词库来源或 ref 不是约定的 amzxyz/rime-wanxiang-data@wanxiang")
        if not re.fullmatch(r"[0-9a-f]{40}", str(snapshot.get("commit", ""))):
            errors.append("dicts_snapshot.commit 不是 40 位小写十六进制")
        builtin = snapshot.get("builtin")
        if not isinstance(builtin, dict) or set(builtin) != set(BUILTIN_DICT_IDS):
            errors.append("dicts_snapshot.builtin 的词典 id 集合与内置 11 个不一致")
        else:
            for name in BUILTIN_DICT_IDS:
                entry = builtin.get(name) or {}
                rel = f"dicts/{name}.dict.yaml"
                path = BASE / "dicts" / f"{name}.dict.yaml"
                if entry.get("path") != rel:
                    errors.append(f"dicts_snapshot.builtin[{name}].path 不是 {rel}")
                if not path.is_file():
                    errors.append(f"内置词典缺失: sources/upstream/base/{rel}")
                else:
                    if path.stat().st_size != entry.get("size"):
                        errors.append(f"sources/upstream/base/{rel} 的大小与 dicts_snapshot 不一致")
                    if sha256_file(path) != entry.get("sha256"):
                        errors.append(f"sources/upstream/base/{rel} 的 SHA-256 与 dicts_snapshot 不一致")
        actual_dicts = {p.name[:-len('.dict.yaml')] for p in (BASE / "dicts").glob("*.dict.yaml")}
        if actual_dicts != set(BUILTIN_DICT_IDS):
            errors.append("sources/upstream/base/dicts 的文件集合与内置 11 个词典不一致")
        extras = snapshot.get("extras")
        if not isinstance(extras, list) or not extras:
            errors.append("dicts_snapshot.extras 不是非空列表")
        else:
            ids = [item.get("id") for item in extras if isinstance(item, dict)]
            if len(ids) != len(extras) or len(ids) != len(set(ids)) or any(i in BUILTIN_DICT_IDS for i in ids):
                errors.append("dicts_snapshot.extras 的 id 非法或重复")
            for item in extras:
                if not isinstance(item, dict) or not item.get("name"):
                    errors.append("dicts_snapshot.extras 条目缺少 name")
                    continue
                if item.get("path") != f"dicts/{item.get('id')}.dict.yaml":
                    errors.append(f"dicts_snapshot.extras[{item.get('id')}].path 非法")
                if not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", ""))) or not isinstance(item.get("size"), int):
                    errors.append(f"dicts_snapshot.extras[{item.get('id')}] 的 size/sha256 非法")
    for key in ("auxiliary_source", "auxiliary_generator"):
        entry = lock.get(key, {})
        path = ROOT / entry.get("path", "")
        if not path.is_file():
            errors.append(f"锁文件所指文件缺失: {entry.get('path')}")
        elif sha256_file(path) != entry.get("sha256"):
            errors.append(f"{entry.get('path')} 的 SHA-256 与 upstream.lock.json 不一致")
    for aux, entry in lock.get("static_aux_data", {}).items():
        path = ROOT / entry.get("path", "")
        if not path.is_file():
            errors.append(f"锁文件所指静态拆分表缺失: {entry.get('path')}")
        elif sha256_file(path) != entry.get("sha256"):
            errors.append(f"{entry.get('path')} 的 SHA-256 与 upstream.lock.json 不一致")
    ref = lock.get("generated_reference", {})
    pro_refs = ref.get("pro_dicts", {})
    for aux in migrate_aux.SCHEMES:
        if aux not in pro_refs or len(pro_refs[aux]) != len(PRO_DICT_BASES):
            errors.append(f"upstream.lock.json generated_reference.pro_dicts 缺少 {aux} 的 {len(PRO_DICT_BASES)} 个词库 SHA-256")
        cha = AUX / "chaifen" / f"chaifen_{aux}.txt"
        if cha.is_file() and ref.get("chaifen", {}).get(aux) != sha256_file(cha):
            errors.append(f"chaifen/chaifen_{aux}.txt 的 SHA-256 与 generated_reference 不一致")
    return lock, errors


def check_source() -> Tuple[dict, List[str]]:
    lock, errors = verify_lock_source()
    errors.extend(migrate_aux.check_repo())
    for rel in (
        "sources/bamboo/version.txt",
        f"sources/bamboo/{BAMBOO_UPDATE_ID}.dict.yaml",
        f"sources/bamboo/{BAMBOO_POPULAR_ID}.dict.yaml",
        "sources/templates/README.main.md",
        "LICENSE",
        "NOTICE.md",
        ".gitattributes",
        ".gitignore",
        *sorted(REPOSITORY_FILES),
        "sources/templates/README.extra.md",
        "sources/templates/NOTICE.extra.md",
    ):
        if not (ROOT / rel).is_file():
            errors.append(f"缺少 {rel}")
    for rel in sorted(PRO_OVERLAY_FILES):
        if not (PRO / rel).is_file():
            errors.append(f"缺少 Pro 模板: sources/upstream/pro/{rel}")
    if set(p.relative_to(PRO).as_posix() for p in PRO.rglob("*") if p.is_file()) != set(PRO_OVERLAY_FILES):
        errors.append("sources/upstream/pro 的文件集合不是预期的四个 Pro 模板")
    return lock, errors


def _base_rels() -> set[str]:
    return {
        p.relative_to(BASE).as_posix()
        for p in BASE.rglob("*")
        if p.is_file() and p.relative_to(BASE).as_posix() not in EXCLUDED_FROM_MAIN
    }


def build_index(lock: dict) -> dict:
    """根据 source 推导 main 的 bamboo.wanxiang.index/2。"""
    src_index = yaml_subset.load_index(AUX / "index.yaml")
    if [item["aux"] for item in src_index["variants"]] != list(migrate_aux.SCHEMES):
        raise RuntimeError("sources/auxiliary/index.yaml 的 aux 顺序/集合不是预期的 9 个")
    base_rels = _base_rels()
    missing = sorted(BASE_ONLY_FILES - base_rels)
    if missing:
        raise RuntimeError("Base 独有文件清单指出但源目录不存在的路径: " + ", ".join(missing))
    overlap = sorted((base_rels - BASE_ONLY_FILES) & BASE_ONLY_FILES)
    if overlap:  # defensive; always empty by construction
        raise RuntimeError("Base 独有文件与公共文件重叠: " + ", ".join(overlap))
    common_files = sorted(
        (base_rels - BASE_ONLY_FILES)
        | {f"dicts/{BAMBOO_UPDATE_ID}.dict.yaml"}
    )
    aux_entries = []
    for item in src_index["variants"]:
        aux = item["aux"]
        if item["codes"] != f"codes/{aux}.yaml" or item["chaifen"] != f"chaifen/chaifen_{aux}.txt":
            raise RuntimeError(f"辅助码资源路径不是约定值: {aux}")
        aux_entries.append(
            {
                "aux": aux,
                "name": item["name"],
                "title": item["title"],
                "source_column": item["source_column"],
                "codes": f"{RESOURCE_DIR}/{item['codes']}",
                "chaifen": f"{RESOURCE_DIR}/{item['chaifen']}",
            }
        )
    generated = [
        {"source": f"dicts/{name}.dict.yaml", "target": f"dicts/{name}.pro.dict.yaml"}
        for name in PRO_DICT_BASES
    ]
    return {
        "format": yaml_subset.SCHEME_INDEX_FORMAT,
        "name": "Bamboo_wanxiang",
        "version": read_version(),
        "wanxiang_version": str(lock["release"]).lstrip("v"),
        "upstream_ref": str(lock["release"]),
        "upstream_commit": str(lock["release_commit"]),
        "upstream_url": str(lock["release_url"]),
        "pro_overlay_dir": PRO_OVERLAY_DIR,
        "aux_chaifen_target": "lua/data/chaifen.txt",
        "aux_inject_separator": ";",
        "deploy_targets": [
            {
                "id": "wanxiang-base",
                "kind": "base",
                "title": "万象拼音 Base（完整方案）",
                "default": "true",
            },
            {
                "id": "wanxiang-pro",
                "kind": "pro",
                "title": "万象拼音 Pro（按辅助码生成）",
                "default": "false",
            },
        ],
        "common_files": common_files,
        "base_only_files": sorted(BASE_ONLY_FILES),
        "pro_overlay_files": sorted(PRO_OVERLAY_FILES),
        "pro_generated_dicts": generated,
        "auxiliary": aux_entries,
    }


def render_main_readme(index: dict, lock: dict) -> str:
    template = (TEMPLATES / "README.main.md").read_text(encoding="utf-8")
    snapshot = lock["dicts_snapshot"]
    replacements = {
        "{{BAMBOO_VERSION}}": index["version"],
        "{{WANXIANG_VERSION}}": index["wanxiang_version"],
        "{{UPSTREAM_COMMIT}}": index["upstream_commit"],
        "{{DICTS_SNAPSHOT_COMMIT}}": snapshot["commit"],
        "{{DICTS_SNAPSHOT_DATE}}": snapshot["synced_at"][:10],
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    if "{{" in template or "}}" in template:
        raise RuntimeError("main README 模板中仍有未替换的占位符")
    return template


def build_main(out: Path, lock: dict) -> dict:
    """在 out（空目录）下生成 main 根：标准 Base 方案 + bamboo/ 资源目录。"""
    index = build_index(lock)
    # 1) Base 运行时（去上游 README/AGENTS；根 README 生成）。
    copied_base = 0
    for src in sorted(BASE.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(BASE).as_posix()
        if rel in EXCLUDED_FROM_MAIN:
            continue
        copy_file(src, out / Path(*rel.split("/")))
        copied_base += 1
    # 2) Base 修复/T9 与 Bamboo 增量词库导入。
    for name in ("wanxiang_t9.schema.yaml", "wanxiang_t9i.schema.yaml"):
        path = out / name
        original = path.read_bytes().decode("utf-8")
        write_text(path, fix_t9_dictionary(original, name))
    wanxiang_dict = out / "wanxiang.dict.yaml"
    write_text(
        wanxiang_dict,
        add_bamboo_import(wanxiang_dict.read_bytes().decode("utf-8"), "wanxiang.dict.yaml"),
    )
    bamboo_src = (BAMBOO / f"{BAMBOO_UPDATE_ID}.dict.yaml").read_bytes().decode("utf-8")
    write_text(
        out / "dicts" / f"{BAMBOO_UPDATE_ID}.dict.yaml",
        set_dict_version(bamboo_src, f"{BAMBOO_UPDATE_ID}.dict.yaml"),
    )
    # 3) 四份 Pro 模板放到 bamboo/variants/wanxiang-pro；其中 pro 词库入口加 Bamboo 导入。
    for src in sorted(PRO.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(PRO).as_posix()
        dst = out / Path(*PRO_OVERLAY_DIR.split("/")) / Path(*rel.split("/"))
        if rel == "wanxiang_pro.dict.yaml":
            write_text(
                dst,
                add_bamboo_import(src.read_bytes().decode("utf-8"), f"{PRO_OVERLAY_DIR}/wanxiang_pro.dict.yaml", pro=True),
            )
        else:
            copy_file(src, dst)
    # 4) 九套辅助码规范源 YAML 与拆分表（Pro 词库不在这里生成）。
    for item in index["auxiliary"]:
        aux = item["aux"]
        copy_file(AUX / f"codes/{aux}.yaml", out / Path(*item["codes"].split("/")))
        copy_file(AUX / f"chaifen/chaifen_{aux}.txt", out / Path(*item["chaifen"].split("/")))
    # 5) 根文档/仓库元数据 + bamboo/index.yaml + 生成 README；同步 workflow 只属于仓库。
    for name in ("LICENSE", "NOTICE.md", ".gitattributes", ".gitignore"):
        copy_file(ROOT / name, out / name)
    for rel in sorted(REPOSITORY_FILES):
        copy_file(ROOT / rel, out / rel)
    write_text(out / INDEX_FILE, yaml_subset.dump_scheme_index(index))
    write_text(out / "README.md", render_main_readme(index, lock))
    # 6) manifest.json（清单本身与仓库自动化文件除外，二者都不进 zip）。
    files = deploy_manifest_entries(out, exclude=(MANIFEST_FILE, *sorted(REPOSITORY_FILES)))
    manifest = {
        "format": FORMAT_MANIFEST,
        "id": "bamboo-wanxiang",
        "name": "Bamboo_wanxiang",
        "version": index["version"],
        "generated": True,
        "license": "CC-BY-4.0",
        "upstream": upstream_info(lock),
        "index": INDEX_FILE,
        "targets": [
            {key: t[key] for key in ("id", "kind", "title", "default")} for t in index["deploy_targets"]
        ],
        "auxiliary": [a["aux"] for a in index["auxiliary"]],
        "files": files,
    }
    write_text(out / MANIFEST_FILE, dump_json_text(manifest))
    # 7) 用部署器自己的 index/plan 检查两个目标与 9 个辅助码都能解析。
    loaded = deploy.load_index(out)
    for target in loaded["deploy_targets"]:
        if target["kind"] == "base":
            deploy.build_plan(out, loaded, target["id"])
        else:
            for item in loaded["auxiliary"]:
                deploy.build_plan(out, loaded, target["id"], item["aux"])
    return {
        "index": index,
        "manifest": manifest,
        "copied_base": copied_base,
        "files": len(files) + 1,
    }


def deploy_manifest_entries(directory: Path, exclude: Iterable[str] = ()) -> List[dict]:
    excluded = set(exclude)
    entries = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(directory).as_posix()
        if rel in excluded:
            continue
        entries.append({"path": rel, "size": path.stat().st_size, "sha256": sha256_file(path)})
    return entries


def cmd_check_source(_args: argparse.Namespace) -> int:
    _lock, errors = check_source()
    if errors:
        print("source 检查失败：")
        for err in errors:
            print(" - " + err)
        return 1
    print("source 检查通过：锁文件、辅助码规范源（9 版本）、Pro 模板与根文档元数据完整。")
    return 0


def cmd_main(args: argparse.Namespace) -> int:
    lock, errors = check_source()
    if errors:
        print("source 检查失败：")
        for err in errors:
            print(" - " + err)
        return 1
    out = Path(args.out).resolve()
    deploy.prepare_out(out)
    info = build_main(out, lock)
    manifest = info["manifest"]
    index = info["index"]
    print(
        f"main 已生成: {out} | 文件 {info['files']} | 清单文件 {len(manifest['files'])} | "
        f"版本 {manifest['version']} | 上游 {index['upstream_ref']} | "
        f"目标 {len(index['deploy_targets'])} | 辅助码 {len(index['auxiliary'])} | Base 源文件 {info['copied_base']}"
    )
    return 0


def _verify_entries(root: Path, entries: List[dict], label: str, errors: List[str]) -> None:
    seen = set()
    for item in entries:
        rel = item.get("path", "")
        if not deploy._safe_rel(rel):
            errors.append(f"{label}: 非法相对路径 {rel!r}")
            continue
        if rel in seen:
            errors.append(f"{label}: 清单重复路径 {rel}")
        seen.add(rel)
        path = root / Path(*rel.split("/"))
        if not path.is_file():
            errors.append(f"{label}: 缺少文件 {rel}")
            continue
        if path.stat().st_size != item.get("size"):
            errors.append(f"{label}: 大小不符 {rel}")
        if sha256_file(path) != item.get("sha256"):
            errors.append(f"{label}: SHA-256 不符 {rel}")


def _verify_layout(main_dir: Path, index: dict, errors: List[str]) -> None:
    """确认 index 覆盖 main 的全部运行时文件，且声明的资源存在。"""
    all_actual = {
        p.relative_to(main_dir).as_posix()
        for p in main_dir.rglob("*")
        if p.is_file() and p.relative_to(main_dir).as_posix() != ".git" and not p.relative_to(main_dir).as_posix().startswith(".git/")
    }
    declared = set(index["common_files"]) | set(index["base_only_files"])
    resource_prefixes = (RESOURCE_DIR + "/",)
    meta_names = {MANIFEST_FILE, INDEX_FILE, "README.md", "NOTICE.md", "LICENSE", ".gitignore", ".gitattributes"}
    extra = sorted(
        rel
        for rel in all_actual
        if rel not in declared
        and rel not in meta_names
        and not any(rel.startswith(prefix) for prefix in resource_prefixes)
        and rel not in REPOSITORY_FILES
    )
    if extra:
        errors.append(f"main 含 index 未声明的运行时文件 {len(extra)} 个: {', '.join(extra[:5])}")
    # build_plan 会检查 common/base_only/overlay/generated/chaifen 是否存在；
    # 这里再检查 codes 规范源（渲染时才读取）。
    for item in index["auxiliary"]:
        rel = item["codes"]
        if not deploy._safe_rel(rel) or not (main_dir / Path(*rel.split("/"))).is_file():
            errors.append(f"缺少辅助码源: {rel}")
    # 声明为 common/base_only/pro_overlay 的文件不能互相冲突或被遗漏。
    declared_all = declared | {index["pro_overlay_dir"] + "/" + rel for rel in index["pro_overlay_files"]}
    if len(index["common_files"]) != len(set(index["common_files"])):
        errors.append("common_files 有重复路径")
    if len(index["base_only_files"]) != len(set(index["base_only_files"])):
        errors.append("base_only_files 有重复路径")
    overlap = sorted(set(index["common_files"]) & set(index["base_only_files"]))
    if overlap:
        errors.append(f"common_files 与 base_only_files 重叠: {', '.join(overlap[:5])}")
    declared_aux = {a["codes"] for a in index["auxiliary"]} | {a["chaifen"] for a in index["auxiliary"]}
    missing_aux_files = sorted(rel for rel in declared_aux if rel not in all_actual)
    if missing_aux_files:
        errors.append("index 声明的辅助码文件缺失: " + ", ".join(missing_aux_files[:5]))
    # 生成目标路径与源文件/模板任何冲突会在 build_plan 中报错；在 verify 里也先跑一遍。
    try:
        base_target = next(t for t in index["deploy_targets"] if t["kind"] == "base")
        pro_target = next(t for t in index["deploy_targets"] if t["kind"] == "pro")
        pro_file_set = {i["dest"] for i in deploy.build_plan(main_dir, index, pro_target["id"], index["auxiliary"][0]["aux"])}
        base_file_set = {i["dest"] for i in deploy.build_plan(main_dir, index, base_target["id"])}
    except (StopIteration, deploy.DeployError, IndexError) as exc:
        errors.append(f"index/plan: {exc}")
        return
    if pro_file_set & base_file_set:
        # 两个目标可以有同名文件（default.yaml、lua/data/chaifen.txt 等由各自来源生成），
        # 所以这里只确认它们都在各自目标路径内且路径安全；交集并不自动是错误。
        pass


def cmd_verify(args: argparse.Namespace) -> int:
    main_dir = Path(args.main).resolve()
    errors: List[str] = []
    manifest_path = main_dir / MANIFEST_FILE
    if not manifest_path.is_file():
        print(f"缺少 {MANIFEST_FILE}: {main_dir}")
        return 1
    manifest = load_json(manifest_path)
    if manifest.get("format") != FORMAT_MANIFEST:
        errors.append(f"manifest format 不是 {FORMAT_MANIFEST}")
    if manifest.get("version") != read_version():
        errors.append(f"manifest.version {manifest.get('version')!r} 与 source version.txt {read_version()!r} 不一致")
    entries = manifest.get("files", [])
    _verify_entries(main_dir, entries, "main", errors)
    listed = {item.get("path") for item in entries}
    actual = {
        p.relative_to(main_dir).as_posix()
        for p in main_dir.rglob("*")
        if p.is_file()
        and p.relative_to(main_dir).as_posix() not in (MANIFEST_FILE, ".git")
        and not p.relative_to(main_dir).as_posix().startswith(".git/")
        and p.relative_to(main_dir).as_posix() not in REPOSITORY_FILES
    }
    extras = sorted(actual - listed)
    if extras:
        errors.append(f"main 含清单外文件 {len(extras)} 个: {', '.join(extras[:5])}")
    try:
        index = deploy.load_index(main_dir)
    except deploy.DeployError as exc:
        errors.append(f"index: {exc}")
        index = None
    if index is not None:
        if manifest.get("index") != INDEX_FILE:
            errors.append(f"manifest.index 不是 {INDEX_FILE}")
        if manifest.get("targets") != [
            {key: t[key] for key in ("id", "kind", "title", "default")} for t in index["deploy_targets"]
        ]:
            errors.append("manifest.targets 与 index.yaml 不一致")
        if manifest.get("auxiliary") != [a["aux"] for a in index["auxiliary"]]:
            errors.append("manifest.auxiliary 与 index.yaml 不一致")
        _verify_layout(main_dir, index, errors)
    if not errors:
        print(f"main 清单校验: {len(entries)} 个文件全部存在且 SHA-256 一致；index 布局校验通过")
    if args.full and not errors:
        full = _verify_full(main_dir, manifest, index)
        errors.extend(full)
    if errors:
        print("校验失败：")
        for err in errors[:80]:
            print(" - " + err)
        return 1
    print("main 校验通过。")
    return 0


def _verify_full(main_dir: Path, manifest: dict, index: dict) -> List[str]:
    """完整自检：在临时目录渲染两个目标和九个辅助码，并对照锁文件参考哈希。"""
    errors: List[str] = []
    lock = load_json(LOCK_PATH)
    ref = lock.get("generated_reference", {})
    base_target = next(t for t in index["deploy_targets"] if t["kind"] == "base")
    pro_target = next(t for t in index["deploy_targets"] if t["kind"] == "pro")
    with tempfile.TemporaryDirectory(prefix="bamboo-verify-") as td_str:
        td = Path(td_str)
        base_out = td / "wanxiang-base"
        try:
            info = deploy.render(main_dir, base_target["id"], base_out)
        except Exception as exc:
            errors.append(f"full {base_target['id']}: render 失败: {exc}")
        else:
            print(f"  full {base_target['id']}: render 通过，文件 {info['files']}")
        for item in index["auxiliary"]:
            aux = item["aux"]
            out = td / f"wanxiang-pro-{aux}"
            try:
                info = deploy.render(main_dir, pro_target["id"], out, aux=aux)
            except Exception as exc:
                errors.append(f"full wanxiang-pro/{aux}: render 失败: {exc}")
                continue
            expected = ref.get("pro_dicts", {}).get(aux, {})
            for name in PRO_DICT_BASES:
                rel = f"dicts/{name}.pro.dict.yaml"
                actual_sha = sha256_file(out / "dicts" / f"{name}.pro.dict.yaml")
                if expected.get(rel) != actual_sha:
                    errors.append(f"full wanxiang-pro/{aux}: {rel} 与参考 SHA-256 不一致")
            cha = sha256_file(out / "lua" / "data" / "chaifen.txt")
            if ref.get("chaifen", {}).get(aux) != cha:
                errors.append(f"full wanxiang-pro/{aux}: lua/data/chaifen.txt 与参考 SHA-256 不一致")
            # 目标里不应出现任何 bamboo/ 资源。
            extras = sorted(
                p.relative_to(out).as_posix()
                for p in out.rglob("*")
                if p.is_file()
                and p.relative_to(out).as_posix().split("/")[0] == RESOURCE_DIR
            )
            if extras:
                errors.append(f"full wanxiang-pro/{aux}: 目标含不该部署的资源: {', '.join(extras[:5])}")
            print(f"  full wanxiang-pro/{aux}: render 通过，文件 {info['files']}")
        for target in index["deploy_targets"]:
            if target["id"] == base_target["id"]:
                forbidden = sorted(
                    p.relative_to(base_out).as_posix()
                    for p in base_out.rglob("*")
                    if p.is_file()
                    and (
                        p.relative_to(base_out).as_posix().startswith(RESOURCE_DIR + "/")
                        or p.name.endswith(".pro.dict.yaml")
                    )
                )
                if forbidden:
                    errors.append(f"full wanxiang-base: 含不该部署的文件: {', '.join(forbidden[:5])}")
    return errors


def write_zip(src_dir: Path, zip_path: Path, version: str) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    prefix = f"Bamboo_wanxiang-{version}/"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(src_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(src_dir).as_posix()
            if rel == ".git" or rel.startswith(".git/"):
                continue
            if rel in REPOSITORY_FILES:
                continue
            info = zipfile.ZipInfo(prefix + rel, date_time=ZIP_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 0o100644 << 16
            zf.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def cmd_zip(args: argparse.Namespace) -> int:
    main_dir = Path(args.main).resolve()
    manifest = load_json(main_dir / MANIFEST_FILE)
    if manifest.get("format") != FORMAT_MANIFEST:
        print("manifest format 错误", file=sys.stderr)
        return 1
    version = manifest["version"]
    zip_path = Path(args.out).resolve()
    write_zip(main_dir, zip_path, version)
    print(f"zip 已生成: {zip_path} | {zip_path.stat().st_size} bytes | SHA-256 {sha256_file(zip_path)}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Bamboo_wanxiang 数据构建工具")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check-source", help="校验锁文件、辅助码规范源与 source 元数据")
    p.set_defaults(func=cmd_check_source)
    p = sub.add_parser("main", help="生成 main 分支内容（标准 Base 方案 + bamboo/ 资源 + 清单）")
    p.add_argument("--out", required=True, help="输出目录；必须为空或不存在")
    p.set_defaults(func=cmd_main)
    p = sub.add_parser("verify", help="校验 main 目录；--full 还会渲染两个目标与九个辅助码")
    p.add_argument("--main", required=True)
    p.add_argument("--full", action="store_true")
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("zip", help="把 main 目录打成确定性 zip")
    p.add_argument("--main", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_zip)
    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
