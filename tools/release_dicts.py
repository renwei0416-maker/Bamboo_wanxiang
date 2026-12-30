#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bamboo 万象词库滚动 Release 发布工具。

子命令：
  python tools/release_dicts.py publish --main-dir <main 导出> --extra-dir <extra-dicts 导出> [--target-commit <40hex>] [--dry-run]
  python tools/release_dicts.py check [--legacy-clean] [--main-dir ... --extra-dir ...]
  python tools/release_dicts.py cleanup-legacy --yes
  python tools/release_dicts.py build-local --main-dir ... --extra-dir ... --out <空目录>

发布目标：GitHub 与 CNB 各一个滚动 Release，固定 tag ``dicts``，固定资产名。
清单 ``wanxiang-dicts.json`` 统一描述 11 份内置词库、7 份扩展词库
与 2 份 BambooIME 自有词库（``BambooUpdate`` 增量词库位于 main 的 dicts/，
``BambooPopular`` 网络新词位于 extra-dicts 的 dicts/）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple


# ---------- 常量与平台定义 ----------


class ReleaseError(Exception):
    """可直接展示的发布工具错误。"""


class CleanupError(Exception):
    """新发布已通过校验，旧资源清理未完成。"""


RELEASE_TAG = "dicts"
RELEASE_NAME = "Bamboo 万象词库"
MANIFEST_NAME = "wanxiang-dicts.json"
MANIFEST_FORMAT = "bamboo.wanxiang.dicts-manifest/2"
LICENSE_NAME = "LICENSE"
NOTICE_NAME = "NOTICE.md"
LICENSE_ID = "CC-BY-4.0"
UPSTREAM_REPOSITORY = "amzxyz/rime-wanxiang-data"
UPSTREAM_REF = "wanxiang"
CATALOG_FORMAT = "bamboo.wanxiang.extra-catalog/1"
MAX_DICT_BYTES = 160 * 1024 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
LEGACY_TAG_RE = re.compile(r"^extra-d\d{8}-[0-9a-f]{12}$")
USER_AGENT = "Bamboo_wanxiang-release-dicts/1.0 (+https://github.com/renwei0416-maker/Bamboo_wanxiang)"

BUILTIN_IDS: Tuple[str, ...] = (
    "abbrev", "cuoyin", "diming", "duoyin", "en", "jichu",
    "mingren", "mixed", "t9_abbrev", "yiren", "zi",
)
EXTRA_IDS: Tuple[str, ...] = (
    "fangyan", "huaxue", "shici", "taifeng", "wuzhong", "yaopin", "yixue",
)
# BambooIME 自有词库（非上游万象词库），均作为 Release 资产发布。
# BambooUpdate：增量词库（默认导入，随 main 发布）；BambooPopular：搜狗网络新词（可选层，只在 extra-dicts）。
BAMBOO_IDS: Tuple[str, ...] = ("BambooPopular", "BambooUpdate")
BAMBOO_UPDATE_ID = "BambooUpdate"
BAMBOO_POPULAR_ID = "BambooPopular"
BUILTIN_SET = frozenset(BUILTIN_IDS)
EXTRA_SET = frozenset(EXTRA_IDS)
BAMBOO_SET = frozenset(BAMBOO_IDS)
# extra-dicts 分支的 catalog.json 除七份扩展词典外，还附带 BambooPopular。
EXTRA_TREE_IDS: Tuple[str, ...] = EXTRA_IDS + (BAMBOO_POPULAR_ID,)

# 每个 id 的标题与用途文案（清单 name / purpose）。
METADATA: Dict[str, Tuple[str, str]] = {
    "abbrev": ("简码", "词组简写词库"),
    "cuoyin": ("错音错字", "错音错字对照表"),
    "diming": ("地名", "行政区划与地名"),
    "duoyin": ("多音", "多音字兼容词库"),
    "en": ("英文", "英文词汇"),
    "jichu": ("基础词库", "基础词库"),
    "mingren": ("名人", "历史人物、学者、作家等"),
    "mixed": ("混合", "中英混合词汇"),
    "t9_abbrev": ("T9 简码", "T9 输入用简码库"),
    "yiren": ("艺人", "艺人词库"),
    "zi": ("字词", "基础字词"),
    "shici": ("诗词", "诗词曲赋词库"),
    "wuzhong": ("物种", "动植物物种词库"),
    "huaxue": ("化学", "化学名词词库"),
    "yaopin": ("药品", "药品名称词库"),
    "yixue": ("医学", "医学术语词库"),
    "fangyan": ("方言", "方言词汇词库"),
    "taifeng": ("台风", "台风名称词库"),
    "BambooUpdate": ("BambooIME 增量词库", "BambooIME 自有的增量词条（非上游万象词库）"),
    "BambooPopular": ("搜狗网络新词", "来自 SogouPopularDict 的网络流行新词，已按内置全拼词库去重"),
}

PRO_SAME_AS_BASE = frozenset({"abbrev", "en", "mixed"})
PRO_ABSENT = frozenset({"t9_abbrev"})

# 清单 entries 顺序：内置按 id 排序，随后扩展按 id 排序，最后是 BambooIME 自有词库。
EXPECTED_ORDER: Tuple[Tuple[str, str], ...] = tuple(
    [(id_, "builtin") for id_ in sorted(BUILTIN_IDS)]
    + [(id_, "extra") for id_ in sorted(EXTRA_IDS)]
    + [(id_, "bamboo") for id_ in sorted(BAMBOO_IDS)]
)
EXPECTED_IDS: Tuple[str, ...] = tuple(id_ for id_, _ in EXPECTED_ORDER)
EXPECTED_ASSET_NAMES = frozenset(
    [f"{id_}.dict.yaml" for id_ in EXPECTED_IDS] + [LICENSE_NAME, NOTICE_NAME, MANIFEST_NAME]
)


@dataclass(frozen=True)
class Platform:
    key: str
    site: str
    repo: str
    api_root: str
    token_env: str

    def latest_manifest_url(self) -> str:
        if self.key == "github":
            return f"{self.site}/releases/latest/download/{MANIFEST_NAME}"
        return f"{self.site}/-/releases/latest/download/{MANIFEST_NAME}"

    def asset_url(self, tag: str, name: str) -> str:
        if self.key == "github":
            return f"{self.site}/releases/download/{tag}/{urllib.parse.quote(name)}"
        return f"{self.site}/-/releases/download/{tag}/{urllib.parse.quote(name)}"

    def manifest_url(self, tag: str) -> str:
        return self.asset_url(tag, MANIFEST_NAME)

    def tag_url(self, tag: str) -> str:
        if self.key == "github":
            return f"{self.site}/releases/tag/{tag}"
        return f"{self.site}/-/releases/tag/{tag}"


PLATFORMS: Dict[str, Platform] = {
    "github": Platform(
        key="github",
        site="https://github.com/renwei0416-maker/Bamboo_wanxiang",
        repo="renwei0416-maker/Bamboo_wanxiang",
        api_root="https://api.github.com/repos/renwei0416-maker/Bamboo_wanxiang",
        token_env="GITHUB_TOKEN",
    ),
    "cnb": Platform(
        key="cnb",
        site="https://cnb.cool/renwei.co/Bamboo_wanxiang",
        repo="renwei.co/Bamboo_wanxiang",
        api_root="https://api.cnb.cool/renwei.co/Bamboo_wanxiang",
        token_env="CNB_TOKEN",
    ),
}
PLATFORM_ORDER: Tuple[str, str] = ("github", "cnb")


# ---------- 基础工具 ----------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_stamp(value: Any, label: str) -> str:
    if not isinstance(value, str) or not STAMP_RE.fullmatch(value):
        raise ReleaseError(f"{label} 不是 UTC 时间戳（YYYY-MM-DDTHH:MM:SSZ）: {value!r}")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ReleaseError(f"{label} 不是有效 UTC 时间戳: {value!r}") from exc
    return value


def _ticks() -> str:
    return str(time.time_ns() // 1_000_000)


def with_query(url: str, query: str) -> str:
    return url + ("&" if "?" in url else "?") + query


def asset_check_url(url: str, sha256: str) -> str:
    return with_query(url, "v=" + sha256[:16])


def manifest_check_url(url: str) -> str:
    return with_query(url, "t=" + _ticks())


def _load_json_object(raw: bytes, label: str) -> dict:
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"{label} 不是有效 UTF-8 JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise ReleaseError(f"{label} 顶层必须是对象")
    return obj


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# ---------- 候选源校验与清单生成 ----------


@dataclass
class Candidate:
    main_dir: Path
    extra_dir: Path
    generated_at: str
    source_commit: Optional[str]
    upstream: Dict[str, str]
    entries: List[dict]
    files: Dict[str, bytes]
    manifest: dict


def _pro_target(id_: str) -> Optional[str]:
    if id_ in PRO_ABSENT:
        return None
    if id_ in PRO_SAME_AS_BASE:
        return f"dicts/{id_}.dict.yaml"
    return f"dicts/{id_}.pro.dict.yaml"


def _entry_relpath(id_: str, kind: str) -> str:
    """词库在方案根目录下的相对路径；全部词库都位于 dicts/。"""
    return f"dicts/{id_}.dict.yaml"


def _entry_targets(id_: str, kind: str) -> dict:
    """词库在 Base/Pro 目标中的落点；BambooIME 自有词库同样由 Pro 生成 .pro.dict.yaml。"""
    asset = f"{id_}.dict.yaml"
    return {"base": f"dicts/{asset}", "pro": _pro_target(id_)}


def _entry_for(id_: str, kind: str, data: bytes) -> dict:
    title, purpose = METADATA[id_]
    asset = f"{id_}.dict.yaml"
    return {
        "id": id_,
        "kind": kind,
        "name": title,
        "purpose": purpose,
        "path": _entry_relpath(id_, kind),
        "asset": asset,
        "targets": _entry_targets(id_, kind),
        "size": len(data),
        "sha256": sha256_hex(data),
        "urls": {
            "github": PLATFORMS["github"].asset_url(RELEASE_TAG, asset),
            "cnb": PLATFORMS["cnb"].asset_url(RELEASE_TAG, asset),
        },
    }


def _read_checked_file(path: Path, *, label: str, expected_size: Optional[int], expected_sha: Optional[str], max_bytes: int) -> bytes:
    if not path.is_file():
        raise ReleaseError(f"{label} 不存在或不是普通文件: {path}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ReleaseError(f"{label} 无法读取大小: {exc}") from exc
    if size <= 0:
        raise ReleaseError(f"{label} 为空文件: {path}")
    if size > max_bytes:
        raise ReleaseError(f"{label} 超过 {max_bytes} B 上限（{size} B）: {path}")
    if expected_size is not None and size != expected_size:
        raise ReleaseError(f"{label} 大小不一致：声明 {expected_size} B，实际 {size} B: {path}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ReleaseError(f"{label} 读取失败: {exc}") from exc
    if len(data) != size:
        raise ReleaseError(f"{label} 读取长度不一致: {path}")
    actual = sha256_hex(data)
    if expected_sha is not None and actual != expected_sha:
        raise ReleaseError(f"{label} SHA-256 不一致：声明 {expected_sha}，实际 {actual}: {path}")
    return data


def _check_no_unlisted_dicts(root: Path, allowed: Iterable[str], label: str) -> None:
    dicts_dir = root / "dicts"
    if not dicts_dir.is_dir():
        raise ReleaseError(f"{label} 缺少 dicts 目录: {root}")
    allowed_names = {f"{id_}.dict.yaml" for id_ in allowed}
    actual = {p.name for p in dicts_dir.glob("*.dict.yaml") if p.is_file()}
    extra = sorted(actual - allowed_names)
    if extra:
        raise ReleaseError(f"{label} dicts 目录存在白名单外的词库: {', '.join(extra)}")


def _upstream_from_main_readme(main_dir: Path) -> Tuple[str, str]:
    readme = main_dir / "README.md"
    if not readme.is_file():
        raise ReleaseError(f"main 目录缺少 README.md，无法核对内置词库快照: {main_dir}")
    try:
        text = readme.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(f"无法读取 main README.md: {exc}") from exc
    match = re.search(r"内置词库快照[^\n]*?`([0-9a-f]{40})`[^\n]*?`(\d{4}-\d{2}-\d{2})`", text)
    if not match:
        raise ReleaseError("main README.md 缺少可解析的“内置词库快照”行，无法与 extra-dicts 的 catalog.json 核对 upstream 信息")
    return match.group(1), match.group(2)


def _load_upstream(main_dir: Path, extra_dir: Path, catalog: dict) -> Dict[str, str]:
    commit = catalog.get("upstream_commit")
    if not isinstance(commit, str) or not COMMIT_RE.fullmatch(commit):
        raise ReleaseError(f"catalog.json upstream_commit 非法: {commit!r}")
    synced_at = _utc_stamp(catalog.get("synced_at"), "catalog.json synced_at")
    repository = catalog.get("upstream_repository")
    if repository != UPSTREAM_REPOSITORY:
        raise ReleaseError(f"catalog.json upstream_repository 非法: {repository!r}")
    if catalog.get("ref") != UPSTREAM_REF:
        raise ReleaseError(f"catalog.json ref 非法: {catalog.get('ref')!r}")
    if catalog.get("format") != CATALOG_FORMAT:
        raise ReleaseError(f"catalog.json format 非法: {catalog.get('format')!r}")
    if catalog.get("license") != LICENSE_ID:
        raise ReleaseError(f"catalog.json license 非法: {catalog.get('license')!r}")
    main_commit, main_date = _upstream_from_main_readme(main_dir)
    if main_commit != commit:
        raise ReleaseError(f"两分支 upstream 信息不一致：main README 快照 {main_commit}，extra-dicts catalog {commit}")
    if main_date != synced_at[:10]:
        raise ReleaseError(f"两分支 upstream 同步日期不一致：main README 快照 {main_date}，extra-dicts catalog {synced_at}")
    return {
        "repository": UPSTREAM_REPOSITORY,
        "ref": UPSTREAM_REF,
        "commit": commit,
        "synced_at": synced_at,
    }


def _load_extras(extra_dir: Path, catalog: dict) -> Dict[str, bytes]:
    items = catalog.get("dicts")
    if not isinstance(items, list):
        raise ReleaseError("catalog.json 缺少 dicts 列表")
    seen: set = set()
    files: Dict[str, bytes] = {}
    for index, item in enumerate(items):
        label = f"catalog.json dicts[{index}]"
        if not isinstance(item, dict):
            raise ReleaseError(f"{label} 必须是对象")
        dict_id = item.get("id")
        if not isinstance(dict_id, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", dict_id):
            raise ReleaseError(f"{label} 的 id 非法: {dict_id!r}")
        if dict_id not in set(EXTRA_TREE_IDS):
            raise ReleaseError(f"extra-dicts 出现白名单外的词库 id: {dict_id!r}")
        if dict_id in seen:
            raise ReleaseError(f"extra-dicts 词库 id 重复: {dict_id}")
        seen.add(dict_id)
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ReleaseError(f"catalog.json {dict_id} 缺少合法名称")
        with_dot = item.get("path")
        expected_rel = f"dicts/{dict_id}.dict.yaml"
        if not isinstance(with_dot, str) or with_dot != expected_rel:
            raise ReleaseError(f"catalog.json {dict_id} 的 path 必须是 {expected_rel!r}，实际 {with_dot!r}")
        size = item.get("size")
        if not _is_int(size) or size <= 0 or size > MAX_DICT_BYTES:
            raise ReleaseError(f"catalog.json {dict_id} 的 size 非法: {size!r}")
        sha = item.get("sha256")
        if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
            raise ReleaseError(f"catalog.json {dict_id} 的 sha256 非法: {sha!r}")
        path = extra_dir / expected_rel
        if not path.resolve().is_relative_to((extra_dir / "dicts").resolve()):
            raise ReleaseError(f"extra-dicts {dict_id} 路径越界: {with_dot!r}")
        files[dict_id] = _read_checked_file(
            path, label=f"extra-dicts {expected_rel}", expected_size=size, expected_sha=sha, max_bytes=MAX_DICT_BYTES
        )
    missing = set(EXTRA_TREE_IDS) - seen
    if missing or len(items) != len(EXTRA_TREE_IDS):
        raise ReleaseError(f"extra-dicts 词库 id 不完整：缺少 {sorted(missing)}，实际 {len(items)} 项")
    _check_no_unlisted_dicts(extra_dir, EXTRA_TREE_IDS, "extra-dicts")
    return files


def load_candidate(
    main_dir: Path,
    extra_dir: Path,
    *,
    generated_at: Optional[str] = None,
    source_commit: Optional[str] = None,
) -> Candidate:
    """读取并校验 main 与 extra-dicts 导出目录，构造候选清单。"""
    main_dir = Path(main_dir)
    extra_dir = Path(extra_dir)
    if not main_dir.is_dir():
        raise ReleaseError(f"main 目录不存在: {main_dir}")
    if not extra_dir.is_dir():
        raise ReleaseError(f"extra-dicts 目录不存在: {extra_dir}")
    stamp = now_stamp() if generated_at is None else _utc_stamp(generated_at, "--generated-at")
    if source_commit is not None:
        if not isinstance(source_commit, str) or not COMMIT_RE.fullmatch(source_commit):
            raise ReleaseError(f"--target-commit 必须是 40 位小写提交哈希: {source_commit!r}")

    catalog_path = extra_dir / "catalog.json"
    if not catalog_path.is_file():
        raise ReleaseError(f"extra-dicts 目录缺少 catalog.json: {extra_dir}")
    try:
        catalog = _load_json_object(catalog_path.read_bytes(), "catalog.json")
    except OSError as exc:
        raise ReleaseError(f"无法读取 catalog.json: {exc}") from exc
    upstream = _load_upstream(main_dir, extra_dir, catalog)
    extra_files = _load_extras(extra_dir, catalog)

    _check_no_unlisted_dicts(main_dir, tuple(BUILTIN_IDS) + (BAMBOO_UPDATE_ID,), "main")
    entries: List[dict] = []
    files: Dict[str, bytes] = {}
    for id_, kind in EXPECTED_ORDER:
        asset = f"{id_}.dict.yaml"
        if kind == "builtin":
            data = _read_checked_file(
                main_dir / "dicts" / asset, label=f"main dicts/{asset}", expected_size=None, expected_sha=None, max_bytes=MAX_DICT_BYTES
            )
        elif kind == "bamboo":
            if id_ == BAMBOO_POPULAR_ID:
                data = extra_files[id_]
            else:
                data = _read_checked_file(
                    main_dir / "dicts" / asset, label=f"main dicts/{asset}", expected_size=None, expected_sha=None, max_bytes=MAX_DICT_BYTES
                )
        else:
            data = extra_files[id_]
        files[asset] = data
        entries.append(_entry_for(id_, kind, data))

    license_paths = [(main_dir / LICENSE_NAME, "main LICENSE"), (extra_dir / LICENSE_NAME, "extra-dicts LICENSE")]
    notice_paths = [(main_dir / NOTICE_NAME, "main NOTICE.md"), (extra_dir / NOTICE_NAME, "extra-dicts NOTICE.md")]
    for path, label in license_paths + notice_paths:
        if not path.is_file():
            raise ReleaseError(f"{label} 不存在: {path}")
        try:
            if path.stat().st_size <= 0:
                raise ReleaseError(f"{label} 为空文件: {path}")
        except OSError as exc:
            raise ReleaseError(f"{label} 无法读取: {exc}") from exc
    files[LICENSE_NAME] = (main_dir / LICENSE_NAME).read_bytes()
    files[NOTICE_NAME] = (main_dir / NOTICE_NAME).read_bytes()

    manifest: dict = {
        "format": MANIFEST_FORMAT,
        "release": RELEASE_TAG,
        "generated_at": stamp,
        "license": LICENSE_ID,
        "upstream": upstream,
    }
    if source_commit is not None:
        manifest["source_commit"] = source_commit
    manifest["entries"] = entries
    return Candidate(
        main_dir=main_dir,
        extra_dir=extra_dir,
        generated_at=stamp,
        source_commit=source_commit,
        upstream=upstream,
        entries=entries,
        files=files,
        manifest=manifest,
    )


def render_manifest(candidate: Candidate) -> bytes:
    """UTF-8 无 BOM、LF、两空格缩进、ensure_ascii=False、末尾换行。"""
    text = json.dumps(candidate.manifest, ensure_ascii=False, indent=2) + "\n"
    return text.encode("utf-8")


def build_manifest(
    main_dir: Path,
    extra_dir: Path,
    *,
    generated_at: Optional[str] = None,
    source_commit: Optional[str] = None,
) -> bytes:
    """候选校验 + 清单生成的一站式函数，返回清单字节。"""
    return render_manifest(
        load_candidate(main_dir, extra_dir, generated_at=generated_at, source_commit=source_commit)
    )


# ---------- 清单校验 ----------


def _expected_entry(id_: str, kind: str) -> dict:
    title, purpose = METADATA[id_]
    asset = f"{id_}.dict.yaml"
    return {
        "id": id_,
        "kind": kind,
        "name": title,
        "purpose": purpose,
        "path": _entry_relpath(id_, kind),
        "asset": asset,
        "targets": _entry_targets(id_, kind),
        "urls": {
            "github": PLATFORMS["github"].asset_url(RELEASE_TAG, asset),
            "cnb": PLATFORMS["cnb"].asset_url(RELEASE_TAG, asset),
        },
    }


def validate_manifest(obj: Any, label: str = "manifest") -> None:
    """校验清单结构与固定字段（允许无关键，但必需字段必须严格等于约定）。"""
    if not isinstance(obj, dict):
        raise ReleaseError(f"{label} 顶层必须是对象")
    if obj.get("format") != MANIFEST_FORMAT:
        raise ReleaseError(f"{label} format 必须是 {MANIFEST_FORMAT!r}: {obj.get('format')!r}")
    if obj.get("release") != RELEASE_TAG:
        raise ReleaseError(f"{label} release 必须是 {RELEASE_TAG!r}: {obj.get('release')!r}")
    if obj.get("license") != LICENSE_ID:
        raise ReleaseError(f"{label} license 必须是 {LICENSE_ID!r}: {obj.get('license')!r}")
    _utc_stamp(obj.get("generated_at"), f"{label} generated_at")
    upstream = obj.get("upstream")
    if not isinstance(upstream, dict):
        raise ReleaseError(f"{label} 缺少 upstream 对象")
    if upstream.get("repository") != UPSTREAM_REPOSITORY or upstream.get("ref") != UPSTREAM_REF:
        raise ReleaseError(f"{label} upstream repository/ref 非法")
    if not isinstance(upstream.get("commit"), str) or not COMMIT_RE.fullmatch(upstream["commit"]):
        raise ReleaseError(f"{label} upstream.commit 非法: {upstream.get('commit')!r}")
    _utc_stamp(upstream.get("synced_at"), f"{label} upstream.synced_at")
    if "source_commit" in obj and obj["source_commit"] is not None:
        if not isinstance(obj["source_commit"], str) or not COMMIT_RE.fullmatch(obj["source_commit"]):
            raise ReleaseError(f"{label} source_commit 非法")
    for forbidden in ("digest", "tag"):
        if forbidden in obj:
            raise ReleaseError(f"{label} 不应包含 {forbidden} 字段")
    entries = obj.get("entries")
    if not isinstance(entries, list):
        raise ReleaseError(f"{label} 缺少 entries 列表")
    if len(entries) != len(EXPECTED_ORDER):
        raise ReleaseError(f"{label} entries 必须恰为 {len(EXPECTED_ORDER)} 项，实际 {len(entries)} 项")
    for position, (entry, (id_, kind)) in enumerate(zip(entries, EXPECTED_ORDER)):
        prefix = f"{label} entries[{position}]"
        if not isinstance(entry, dict):
            raise ReleaseError(f"{prefix} 必须是对象")
        expected = _expected_entry(id_, kind)
        for key in ("id", "kind", "name", "purpose", "path", "asset"):
            if entry.get(key) != expected[key]:
                raise ReleaseError(f"{prefix}.{key} 必须是 {expected[key]!r}，实际 {entry.get(key)!r}")
        targets = entry.get("targets")
        if not isinstance(targets, dict) or set(targets) != {"base", "pro"}:
            raise ReleaseError(f"{prefix}.targets 必须只含 base/pro")
        if targets.get("base") != expected["targets"]["base"]:
            raise ReleaseError(f"{prefix}.targets.base 必须是 {expected['targets']['base']!r}")
        if targets.get("pro") != expected["targets"]["pro"]:
            raise ReleaseError(f"{prefix}.targets.pro 必须是 {expected['targets']['pro']!r}")
        size = entry.get("size")
        if not _is_int(size) or size <= 0 or size > MAX_DICT_BYTES:
            raise ReleaseError(f"{prefix}.size 非法: {size!r}")
        sha = entry.get("sha256")
        if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
            raise ReleaseError(f"{prefix}.sha256 非法: {sha!r}")
        urls = entry.get("urls")
        if not isinstance(urls, dict):
            raise ReleaseError(f"{prefix} 缺少 urls 对象")
        for key in ("github", "cnb"):
            if urls.get(key) != expected["urls"][key]:
                raise ReleaseError(f"{prefix}.urls.{key} 必须是 {expected['urls'][key]!r}，实际 {urls.get(key)!r}")
        for forbidden in ("digest", "tag"):
            if forbidden in entry:
                raise ReleaseError(f"{prefix} 不应包含 {forbidden} 字段")


def parse_manifest_bytes(raw: bytes, label: str = "manifest", *, canonical: bool = True) -> dict:
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ReleaseError(f"{label} 带 UTF-8 BOM")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReleaseError(f"{label} 不是有效 UTF-8: {exc}") from exc
    if "\r" in text:
        raise ReleaseError(f"{label} 必须只使用 LF 换行")
    if not text.endswith("\n"):
        raise ReleaseError(f"{label} 必须以换行结尾")
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReleaseError(f"{label} 不是有效 JSON: {exc}") from exc
    validate_manifest(obj, label)
    if canonical:
        expected_text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
        if text != expected_text:
            raise ReleaseError(f"{label} 不是规范序列化格式（两空格缩进、ensure_ascii=False、末尾换行）")
    return obj


def manifest_semantics(obj: dict) -> dict:
    """比较清单内容时忽略 generated_at 与 source_commit。"""
    return {key: value for key, value in obj.items() if key not in ("generated_at", "source_commit")}


def manifests_equivalent(left: dict, right: dict) -> bool:
    try:
        return manifest_semantics(left) == manifest_semantics(right)
    except Exception:
        return False


# ---------- HTTP 传输与客户端 ----------


@dataclass
class HttpResponse:
    status: int
    headers: Dict[str, str]
    body: bytes


class UrllibTransport:
    """真实 HTTP 传输；测试以相同 request 签名替换。4xx/5xx 以响应返回。"""

    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        data: Optional[bytes] = None,
        timeout: int = 60,
    ) -> HttpResponse:
        req = urllib.request.Request(url, data=data, method=method)
        for name, value in (headers or {}).items():
            req.add_header(name, value)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return HttpResponse(
                    int(resp.status),
                    {key.lower(): value for key, value in resp.headers.items()},
                    resp.read(),
                )
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except Exception:
                body = b""
            return HttpResponse(
                int(exc.code),
                {key.lower(): value for key, value in (exc.headers.items() if exc.headers else [])},
                body,
            )


def _absolute(url: Any) -> str:
    if isinstance(url, str) and url.startswith("/"):
        return urllib.parse.urljoin("https://api.cnb.cool", url)
    if isinstance(url, str) and url.startswith("https://"):
        return url
    raise ReleaseError(f"上传地址非法: {url!r}")


@dataclass
class ReleaseAsset:
    id: Any
    name: str
    size: Optional[int]
    state: Optional[str]
    sha256: Optional[str]


@dataclass
class ReleaseInfo:
    id: Any
    tag: str
    name: str
    draft: bool
    prerelease: bool
    assets: List[ReleaseAsset] = field(default_factory=list)

    def find(self, name: str) -> Optional[ReleaseAsset]:
        for asset in self.assets:
            if asset.name == name:
                return asset
        return None

    def find_all(self, name: str) -> List[ReleaseAsset]:
        return [asset for asset in self.assets if asset.name == name]


def _maybe_int(value: Any) -> Optional[int]:
    if _is_int(value):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_list(payload: Any, keys: Tuple[str, ...]) -> List[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                return value
    raise ReleaseError("分页响应不是列表且未找到列表字段")


class ReleaseClient:
    """GitHub REST 与 CNB OpenAPI 的最小封装，可注入假传输。"""

    def __init__(
        self,
        transport: Optional[Any] = None,
        github_token: Optional[str] = None,
        cnb_token: Optional[str] = None,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> None:
        self.transport = transport or UrllibTransport()
        if github_token is None:
            github_token = os.environ.get("GITHUB_TOKEN", "")
        if cnb_token is None:
            cnb_token = os.environ.get("CNB_TOKEN", "")
        self.tokens: Dict[str, str] = {"github": github_token or "", "cnb": cnb_token or ""}
        self.sleep = sleep or time.sleep

    # --- 基础调用 ---

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        data: Optional[bytes] = None,
        timeout: int = 60,
        retries: int = 0,
        label: str = "",
    ) -> HttpResponse:
        last = ""
        for attempt in range(retries + 1):
            try:
                resp = self.transport.request(method, url, headers=headers or {}, data=data, timeout=timeout)
            except Exception as exc:  # 传输层异常统一转换；不回显异常文本，避免带出令牌化 URL
                last = type(exc).__name__
                if attempt < retries:
                    self.sleep(min(2 ** attempt, 8))
                    continue
                raise ReleaseError(f"网络请求失败 {label or method}: {last}") from None
            if resp.status >= 500 and attempt < retries:
                self.sleep(min(2 ** attempt, 8))
                continue
            return resp
        raise ReleaseError(f"网络请求失败 {label or method}: {last}")

    def _snippet(self, body: bytes, limit: int = 300) -> str:
        text = body[:limit].decode("utf-8", "replace")
        for token in self.tokens.values():
            if token:
                text = text.replace(token, "***")
        return text

    def _headers(self, key: str, *, auth: bool = True) -> Dict[str, str]:
        headers = {"User-Agent": USER_AGENT}
        if key == "github":
            headers["Accept"] = "application/vnd.github+json"
            headers["X-GitHub-Api-Version"] = "2022-11-28"
        else:
            headers["Accept"] = "application/vnd.cnb.api+json"
        token = self.tokens.get(key) or ""
        if auth and token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _api_call(
        self,
        key: str,
        method: str,
        url: str,
        *,
        json_body: Optional[dict] = None,
        data: Optional[bytes] = None,
        content_type: Optional[str] = None,
        timeout: int = 60,
        retries: int = 0,
        require_token: bool = True,
        auth: bool = True,
    ) -> HttpResponse:
        if require_token and not (self.tokens.get(key) or ""):
            raise ReleaseError(f"缺少 {PLATFORMS[key].token_env} 环境变量，该操作需要令牌")
        headers = self._headers(key, auth=auth)
        payload = data
        if json_body is not None:
            payload = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif content_type:
            headers["Content-Type"] = content_type
        return self._request(
            method, url, headers=headers, data=payload, timeout=timeout, retries=retries, label=f"{key} {method}"
        )

    def _json(self, resp: HttpResponse, label: str) -> Any:
        try:
            return json.loads(resp.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ReleaseError(f"{label} 响应不是有效 JSON: {exc}") from exc

    # --- 匿名读取 ---

    def _public_headers(self) -> Dict[str, str]:
        return {"User-Agent": USER_AGENT, "Cache-Control": "no-cache", "Pragma": "no-cache"}

    def fetch_public(
        self, url: str, label: str, limit: int = MAX_DICT_BYTES, attempts: int = 4, timeout: int = 180
    ) -> bytes:
        """匿名 GET（不带 Authorization），带防缓存头。"""
        last = None
        for attempt in range(attempts):
            resp = self._request(
                "GET", url, headers=self._public_headers(), timeout=timeout, retries=0, label=label
            )
            last = resp.status
            if resp.status == 200:
                if len(resp.body) > limit:
                    raise ReleaseError(f"{label} 超过 {limit} B: {url}")
                return resp.body
            if resp.status in (403, 404, 408, 429, 500, 502, 503, 504) and attempt < attempts - 1:
                self.sleep(min(1.0 * (attempt + 1), 4.0))
                continue
            break
        raise ReleaseError(f"匿名下载失败 HTTP {last}: {url}")

    def fetch_public_optional(
        self, url: str, limit: int = MAX_MANIFEST_BYTES, attempts: int = 2
    ) -> Optional[bytes]:
        last = None
        for attempt in range(attempts):
            resp = self._request(
                "GET", url, headers=self._public_headers(), timeout=60, retries=0, label="optional fetch"
            )
            last = resp.status
            if resp.status == 404:
                return None
            if resp.status == 200:
                if len(resp.body) > limit:
                    raise ReleaseError(f"下载内容超过 {limit} B: {url}")
                return resp.body
            if resp.status in (403, 502, 503) and attempt < attempts - 1:
                self.sleep(min(1.0 * (attempt + 1), 4.0))
                continue
            break
        raise ReleaseError(f"匿名下载失败 HTTP {last}: {url}")

    # --- 带鉴权的 Release 操作 ---

    @staticmethod
    def _normalize_release(key: str, obj: dict) -> ReleaseInfo:
        if not isinstance(obj, dict) or obj.get("id") is None:
            raise ReleaseError(f"{key} Release 响应缺少 id")
        assets: List[ReleaseAsset] = []
        for item in obj.get("assets") or []:
            if not isinstance(item, dict):
                continue
            sha: Optional[str] = None
            if key == "github":
                digest = item.get("digest")
                if isinstance(digest, str) and digest.startswith("sha256:"):
                    sha = digest[len("sha256:"):]
                elif isinstance(item.get("sha256"), str):
                    sha = item["sha256"]
            else:
                if item.get("hash_algo") == "sha256" and isinstance(item.get("hash_value"), str):
                    sha = item["hash_value"]
                elif isinstance(item.get("sha256"), str):
                    sha = item["sha256"]
            assets.append(
                ReleaseAsset(
                    id=item.get("id"),
                    name=str(item.get("name") or ""),
                    size=_maybe_int(item.get("size")),
                    state=item.get("state"),
                    sha256=sha,
                )
            )
        return ReleaseInfo(
            id=obj["id"],
            tag=str(obj.get("tag_name") or ""),
            name=str(obj.get("name") or ""),
            draft=bool(obj.get("draft")),
            prerelease=bool(obj.get("prerelease")),
            assets=assets,
        )

    def get_release(self, key: str, tag: str) -> Optional[ReleaseInfo]:
        platform = PLATFORMS[key]
        quoted = urllib.parse.quote(tag, safe="")
        if key == "github":
            url = f"{platform.api_root}/releases/tags/{quoted}"
        else:
            url = f"{platform.api_root}/-/releases/tags/{quoted}"
        resp = self._api_call(key, "GET", url, retries=2, require_token=(key == "cnb"))
        if resp.status == 404:
            return None
        if resp.status != 200:
            raise ReleaseError(f"{key} 读取 tag {tag} 的 Release 失败 HTTP {resp.status}: {self._snippet(resp.body)}")
        info = self._normalize_release(key, self._json(resp, f"{key} get release"))
        if info.tag and info.tag != tag:
            raise ReleaseError(f"{key} tag {tag} 的 Release 返回了不同 tag: {info.tag}")
        return info

    def create_release(
        self, key: str, tag: str, *, name: str, body: str, target_commit: str, make_latest: bool = True
    ) -> ReleaseInfo:
        platform = PLATFORMS[key]
        payload = {
            "tag_name": tag,
            "target_commitish": target_commit,
            "name": name,
            "body": body,
            "draft": False,
            "prerelease": False,
            "make_latest": "true" if make_latest else "false",
        }
        if key == "github":
            url = f"{platform.api_root}/releases"
        else:
            url = f"{platform.api_root}/-/releases"
        resp = self._api_call(key, "POST", url, json_body=payload)
        if resp.status in (200, 201):
            obj = self._json(resp, f"{key} create release")
            if isinstance(obj, dict) and obj.get("id") is not None:
                info = self._normalize_release(key, obj)
                if info.tag and info.tag != tag:
                    raise ReleaseError(f"{key} 创建的 Release tag 异常: {info.tag}")
                return info
            existing = self.get_release(key, tag)
            if existing is not None:
                return existing
            raise ReleaseError(f"{key} 创建 tag {tag} 的 Release 后无法读取")
        if resp.status in (409, 422):
            existing = self.get_release(key, tag)
            if existing is not None:
                return existing
        raise ReleaseError(f"{key} 创建 tag {tag} 的 Release 失败 HTTP {resp.status}: {self._snippet(resp.body)}")

    def set_latest(self, key: str, release_id: Any) -> None:
        platform = PLATFORMS[key]
        rid = urllib.parse.quote(str(release_id), safe="")
        if key == "github":
            url = f"{platform.api_root}/releases/{rid}"
        else:
            url = f"{platform.api_root}/-/releases/{rid}"
        resp = self._api_call(key, "PATCH", url, json_body={"make_latest": "true"})
        if resp.status != 200:
            raise ReleaseError(f"{key} 设置 Release {release_id} 为 latest 失败 HTTP {resp.status}: {self._snippet(resp.body)}")

    def latest_release(self, key: str) -> Optional[ReleaseInfo]:
        if key != "github":
            return None
        resp = self._api_call(
            key, "GET", f"{PLATFORMS[key].api_root}/releases/latest", retries=2, require_token=False
        )
        if resp.status == 404:
            return None
        if resp.status != 200:
            raise ReleaseError(f"github 读取 latest Release 失败 HTTP {resp.status}: {self._snippet(resp.body)}")
        return self._normalize_release(key, self._json(resp, "github latest release"))

    def upload_asset(self, key: str, release_id: Any, name: str, data: bytes) -> str:
        """上传一个资产，返回 created；同名资产已存在时返回 exists 由调用方复核。"""
        platform = PLATFORMS[key]
        rid = urllib.parse.quote(str(release_id), safe="")
        if key == "github":
            url = (
                f"https://uploads.github.com/repos/{platform.repo}/releases/{rid}/assets"
                f"?name={urllib.parse.quote(name, safe='')}"
            )
            resp = self._api_call(key, "POST", url, data=data, content_type="application/octet-stream", timeout=300)
            if resp.status == 201:
                obj = self._json(resp, "github upload asset")
                if obj.get("size") != len(data):
                    raise ReleaseError(f"GitHub 上传 {name} 返回大小 {obj.get('size')}，期望 {len(data)}")
                digest = obj.get("digest")
                if isinstance(digest, str) and digest.startswith("sha256:") and digest[7:] != sha256_hex(data):
                    raise ReleaseError(f"GitHub 上传 {name} 返回 SHA-256 与源字节不一致")
                return "created"
            if resp.status in (409, 422):
                return "exists"
            raise ReleaseError(f"GitHub 上传资产 {name} 失败 HTTP {resp.status}: {self._snippet(resp.body)}")
        base = f"{platform.api_root}/-/releases/{rid}"
        resp = self._api_call(
            key,
            "POST",
            f"{base}/asset-upload-url",
            json_body={"asset_name": name, "size": len(data), "overwrite": False, "ttl": 0},
        )
        if resp.status not in (200, 201):
            if resp.status in (409, 422):
                return "exists"
            raise ReleaseError(f"CNB 申请上传地址失败（{name}）HTTP {resp.status}: {self._snippet(resp.body)}")
        conf = self._json(resp, "cnb asset-upload-url")
        if not isinstance(conf, dict):
            raise ReleaseError("CNB asset-upload-url 响应不是对象")
        upload_url = _absolute(conf.get("upload_url"))
        verify_url = _absolute(conf.get("verify_url"))
        put_resp = self._request(
            "PUT",
            upload_url,
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/octet-stream"},
            data=data,
            timeout=300,
            retries=0,
            label="cnb asset PUT",
        )
        if put_resp.status not in (200, 201, 204):
            raise ReleaseError(f"CNB 资产上传 PUT 失败 HTTP {put_resp.status}: {self._snippet(put_resp.body)}")
        ver_resp = self._request(
            "POST",
            verify_url,
            headers=self._headers(key),
            data=b"",
            timeout=180,
            retries=0,
            label="cnb asset confirm",
        )
        if ver_resp.status not in (200, 201, 204):
            raise ReleaseError(f"CNB 资产确认失败 HTTP {ver_resp.status}: {self._snippet(ver_resp.body)}")
        return "created"

    def delete_asset(self, key: str, release_id: Any, asset_id: Any) -> None:
        if asset_id is None or asset_id == "":
            raise ReleaseError(f"{key} 资产缺少 id，无法删除")
        platform = PLATFORMS[key]
        rid = urllib.parse.quote(str(release_id), safe="")
        aid = urllib.parse.quote(str(asset_id), safe="")
        if key == "github":
            url = f"{platform.api_root}/releases/assets/{aid}"
        else:
            url = f"{platform.api_root}/-/releases/{rid}/assets/{aid}"
        resp = self._api_call(key, "DELETE", url)
        if resp.status not in (200, 202, 204, 404, 410):
            raise ReleaseError(f"{key} 删除资产 {asset_id} 失败 HTTP {resp.status}: {self._snippet(resp.body)}")

    def delete_release(self, key: str, release_id: Any) -> None:
        platform = PLATFORMS[key]
        rid = urllib.parse.quote(str(release_id), safe="")
        if key == "github":
            url = f"{platform.api_root}/releases/{rid}"
        else:
            url = f"{platform.api_root}/-/releases/{rid}"
        resp = self._api_call(key, "DELETE", url)
        if resp.status not in (200, 202, 204, 404, 410):
            raise ReleaseError(f"{key} 删除 Release {release_id} 失败 HTTP {resp.status}: {self._snippet(resp.body)}")

    def delete_tag(self, key: str, tag: str) -> None:
        platform = PLATFORMS[key]
        quoted = urllib.parse.quote(tag, safe="")
        if key == "github":
            url = f"{platform.api_root}/git/refs/tags/{quoted}"
        else:
            url = f"{platform.api_root}/-/git/tags/{quoted}"
        resp = self._api_call(key, "DELETE", url)
        if resp.status not in (200, 202, 204, 404, 410, 422):
            raise ReleaseError(f"{key} 删除 tag {tag} 失败 HTTP {resp.status}: {self._snippet(resp.body)}")

    def list_releases(self, key: str, max_pages: int = 50) -> List[ReleaseInfo]:
        platform = PLATFORMS[key]
        out: List[ReleaseInfo] = []
        for page in range(1, max_pages + 1):
            if key == "github":
                url = f"{platform.api_root}/releases?per_page=100&page={page}"
            else:
                url = f"{platform.api_root}/-/releases?page={page}&page_size=100"
            resp = self._api_call(key, "GET", url, retries=2, require_token=(key == "cnb"))
            if resp.status == 404 and page == 1:
                return out
            if resp.status != 200:
                raise ReleaseError(f"{key} 列出 Release 失败 HTTP {resp.status}: {self._snippet(resp.body)}")
            payload = self._json(resp, f"{key} list releases")
            items = _extract_list(payload, ("releases", "data", "items", "list"))
            for item in items:
                if isinstance(item, dict) and item.get("id") is not None:
                    out.append(self._normalize_release(key, item))
            if len(items) < 100:
                break
        return out

    def list_tags(self, key: str, max_pages: int = 50) -> List[str]:
        platform = PLATFORMS[key]
        tags: List[str] = []
        for page in range(1, max_pages + 1):
            if key == "github":
                url = f"{platform.api_root}/git/matching-refs/tags/?per_page=100&page={page}"
            else:
                url = f"{platform.api_root}/-/git/tags?page={page}&page_size=100"
            resp = self._api_call(key, "GET", url, retries=2, require_token=(key == "cnb"))
            if resp.status == 404 and page == 1:
                return tags
            if resp.status != 200:
                raise ReleaseError(f"{key} 列出 tag 失败 HTTP {resp.status}: {self._snippet(resp.body)}")
            payload = self._json(resp, f"{key} list tags")
            items = _extract_list(payload, ("tags", "data", "items", "list"))
            for item in items:
                name: Optional[str] = None
                if isinstance(item, str):
                    name = item
                elif isinstance(item, dict):
                    if isinstance(item.get("ref"), str) and item["ref"].startswith("refs/tags/"):
                        name = item["ref"][len("refs/tags/"):]
                    elif isinstance(item.get("name"), str):
                        name = item["name"]
                    elif isinstance(item.get("tag"), str):
                        name = item["tag"]
                    elif isinstance(item.get("tag_name"), str):
                        name = item["tag_name"]
                if name and name not in tags:
                    tags.append(name)
            if len(items) < 100:
                break
        return tags


# ---------- 发布计划与校验辅助 ----------


def _manifest_texts_equivalent(left: dict, right: dict) -> bool:
    return manifests_equivalent(left, right)


def _matching_asset(asset: Optional[ReleaseAsset], data: bytes) -> bool:
    if asset is None:
        return False
    if asset.size is not None and asset.size != len(data):
        return False
    if asset.sha256:
        return asset.sha256.lower() == sha256_hex(data)
    return False


def _plan_platform(client: ReleaseClient, key: str, candidate: Candidate) -> dict:
    release = client.get_release(key, RELEASE_TAG)
    actions: Dict[str, str] = {}
    remote_manifest: Optional[dict] = None
    remote_raw: Optional[bytes] = None
    if release is not None:
        raw = client.fetch_public_optional(
            manifest_check_url(PLATFORMS[key].manifest_url(RELEASE_TAG)), limit=MAX_MANIFEST_BYTES
        )
        if raw is not None:
            remote_raw = raw
            try:
                remote_manifest = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                remote_manifest = None
            if not isinstance(remote_manifest, dict):
                remote_manifest = None
    for name in candidate.files:
        data = candidate.files[name]
        if release is None:
            actions[name] = "upload"
            continue
        asset = release.find(name)
        if asset is None:
            actions[name] = "upload"
            continue
        matched = _matching_asset(asset, data)
        if not matched and not asset.sha256:
            # 平台不提供摘要时，用公开 URL 回读字节后比较。
            try:
                body = client.fetch_public(
                    asset_check_url(PLATFORMS[key].asset_url(RELEASE_TAG, name), sha256_hex(data)),
                    label=f"{key} plan read {name}",
                    attempts=1,
                )
                matched = body == data
            except ReleaseError:
                matched = False
        actions[name] = "skip" if matched else "replace"
    manifest_action = "manifest"
    if release is not None:
        manifest_asset = release.find(MANIFEST_NAME)
        if (
            manifest_asset is not None
            and remote_manifest is not None
            and manifests_equivalent(remote_manifest, candidate.manifest)
        ):
            manifest_action = "skip"
    return {
        "key": key,
        "release": release,
        "actions": actions,
        "manifest_action": manifest_action,
        "remote_manifest": remote_manifest,
        "remote_raw": remote_raw,
        "noop": all(value == "skip" for value in actions.values()) and manifest_action == "skip",
    }


def _print_plan(plan: dict, candidate: Candidate, log: Callable[[str], None]) -> None:
    key = plan["key"]
    log(f"[{key}] {'noop' if plan['noop'] else '需要更新'}")
    for name in candidate.files:
        log(f"  [{key}] {name}: {plan['actions'][name]}")
    log(f"  [{key}] {MANIFEST_NAME}: {plan['manifest_action']}")


def make_plan(client: ReleaseClient, candidate: Candidate) -> Dict[str, dict]:
    plan: Dict[str, dict] = {}
    for key in PLATFORM_ORDER:
        plan[key] = _plan_platform(client, key, candidate)
    return plan


def _expected_sha_of(asset_name: str, candidate: Optional[Candidate], manifest_obj: dict) -> Optional[str]:
    if candidate is not None and asset_name in candidate.files:
        return sha256_hex(candidate.files[asset_name])
    for entry in manifest_obj.get("entries", []):
        if entry.get("asset") == asset_name:
            return entry.get("sha256")
    return None


def _fetch_expect(
    client: ReleaseClient,
    url: str,
    *,
    label: str,
    expected: Optional[bytes],
    limit: int,
    attempts: int,
    expected_semantics: Optional[dict] = None,
    manifest: bool = False,
) -> bytes:
    """匿名 GET 并校验；内容不符时退避重试，用于应对 CDN/重定向缓存延迟。"""
    last = ""
    for attempt in range(attempts):
        try:
            body = client.fetch_public(url, label=label, limit=limit, attempts=1)
            if expected_semantics is not None:
                try:
                    obj = parse_manifest_bytes(body, label)
                    if manifests_equivalent(obj, expected_semantics):
                        return body
                    last = "清单内容语义不一致"
                except ReleaseError as exc:
                    last = str(exc)
            elif expected is not None:
                if body == expected:
                    return body
                last = f"字节不一致（{len(body)} B，sha256 {sha256_hex(body)[:16]}）"
            else:
                return body
        except ReleaseError as exc:
            last = str(exc)
        if attempt < attempts - 1:
            client.sleep(min(2 ** attempt, 5))
    raise ReleaseError(f"{label} 匿名校验失败（{attempts} 次）: {last}; {url}")


def verify_entry_assets(
    client: ReleaseClient, key: str, manifest_obj: dict, *, log: Callable[[str], None], attempts: int = 4
) -> None:
    entries = manifest_obj["entries"]
    for entry in entries:
        url = entry["urls"][key]
        sha = entry["sha256"]
        # 直接以 size + sha 校验，避免依赖本地候选字节。
        last = ""
        verified = False
        for attempt in range(attempts):
            try:
                body = client.fetch_public(asset_check_url(url, sha), label=f"{key} {entry['asset']}", limit=MAX_DICT_BYTES, attempts=1)
                if len(body) == entry["size"] and sha256_hex(body) == sha:
                    verified = True
                    break
                last = f"size={len(body)} sha256={sha256_hex(body)[:16]}"
            except ReleaseError as exc:
                last = str(exc)
            if attempt < attempts - 1:
                client.sleep(min(2 ** attempt, 5))
        if not verified:
            raise ReleaseError(
                f"{key} 资产 {entry['asset']} 匿名校验失败（{attempts} 次）: {last}; {asset_check_url(url, sha)}"
            )


def verify_license_notice(
    client: ReleaseClient,
    key: str,
    *,
    expected: Optional[Candidate],
    manifest_obj: dict,
    log: Callable[[str], None],
    attempts: int = 4,
) -> None:
    for name in (LICENSE_NAME, NOTICE_NAME):
        url = PLATFORMS[key].asset_url(RELEASE_TAG, name)
        sha = _expected_sha_of(name, expected, manifest_obj)
        if sha:
            url = asset_check_url(url, sha)
        else:
            url = manifest_check_url(url)
        want = expected.files.get(name) if expected is not None else None
        body = _fetch_expect(
            client, url, label=f"{key} {name}", expected=want, limit=MAX_MANIFEST_BYTES, attempts=attempts
        )
        if not body:
            raise ReleaseError(f"{key} {name} 为空: {url}")


def verify_release_metadata(
    client: ReleaseClient, key: str, *, log: Callable[[str], None], require_token: bool = True
) -> ReleaseInfo:
    if key == "cnb" and not client.tokens.get("cnb"):
        if require_token:
            raise ReleaseError("缺少 CNB_TOKEN 环境变量，无法读取 CNB Release 元数据")
        log("cnb: 未设置 CNB_TOKEN，跳过 Release 元数据检查（公开清单与资产仍校验）")
        return ReleaseInfo(id="", tag=RELEASE_TAG, name="", draft=False, prerelease=False)
    info = client.get_release(key, RELEASE_TAG)
    if info is None:
        raise ReleaseError(f"{key} 缺少 tag {RELEASE_TAG} 的滚动 Release")
    if info.draft or info.prerelease:
        raise ReleaseError(f"{key} Release {RELEASE_TAG} 必须为非 draft、非 prerelease")
    names = {asset.name for asset in info.assets}
    missing = sorted(EXPECTED_ASSET_NAMES - names)
    if missing:
        raise ReleaseError(f"{key} Release {RELEASE_TAG} 缺少资产: {', '.join(missing)}")
    return info


def verify_manifest_public(
    client: ReleaseClient,
    key: str,
    manifest_url: str,
    *,
    expected: Optional[Candidate],
    log: Callable[[str], None],
    attempts: int = 5,
) -> dict:
    """匿名 GET 清单（带 ?t=），校验结构、逐项下载资产、LICENSE/NOTICE。"""
    raw = _fetch_expect(
        client,
        manifest_check_url(manifest_url),
        label=f"{key} manifest",
        expected=render_manifest(expected) if expected is not None else None,
        limit=MAX_MANIFEST_BYTES,
        attempts=attempts,
        expected_semantics=expected.manifest if expected is not None else None,
        manifest=True,
    ) if expected is not None else _fetch_expect_manifest_only(
        client, manifest_check_url(manifest_url), f"{key} manifest", attempts=attempts
    )
    obj = parse_manifest_bytes(raw, f"{key} manifest")
    if expected is not None and not manifests_equivalent(obj, expected.manifest):
        raise ReleaseError(f"{key} 清单内容与候选不一致")
    verify_entry_assets(client, key, obj, log=log)
    verify_license_notice(client, key, expected=expected, manifest_obj=obj, log=log)
    log(f"[{key}] 清单与 {len(EXPECTED_ORDER)} 项词库、LICENSE、NOTICE.md 匿名校验通过")
    return obj


def _fetch_expect_manifest_only(client: ReleaseClient, url: str, label: str, *, attempts: int) -> bytes:
    last = ""
    for attempt in range(attempts):
        try:
            body = client.fetch_public(url, label=label, limit=MAX_MANIFEST_BYTES, attempts=1)
            parse_manifest_bytes(body, label)
            return body
        except ReleaseError as exc:
            last = str(exc)
            if attempt < attempts - 1:
                client.sleep(min(2 ** attempt, 5))
    raise ReleaseError(f"{label} 匿名校验失败（{attempts} 次）: {last}; {url}")


def verify_rolling_release(
    client: ReleaseClient, *, expected: Optional[Candidate], log: Callable[[str], None], require_token: bool = True
) -> Dict[str, dict]:
    results: Dict[str, dict] = {}
    for key in PLATFORM_ORDER:
        verify_release_metadata(client, key, log=log, require_token=require_token)
        results[key] = verify_manifest_public(
            client,
            key,
            PLATFORMS[key].manifest_url(RELEASE_TAG),
            expected=expected,
            log=log,
        )
    if not manifests_equivalent(results["github"], results["cnb"]):
        raise ReleaseError("两端 tag dicts 的清单内容不一致（generated_at/source_commit 之外存在差异）")
    return results


def verify_latest(client: ReleaseClient, *, expected: Optional[Candidate], log: Callable[[str], None]) -> Dict[str, dict]:
    results: Dict[str, dict] = {}
    for key in PLATFORM_ORDER:
        results[key] = verify_manifest_public(
            client,
            key,
            PLATFORMS[key].latest_manifest_url(),
            expected=expected,
            log=log,
        )
    if not manifests_equivalent(results["github"], results["cnb"]):
        raise ReleaseError("两端 latest 清单内容不一致（generated_at/source_commit 之外存在差异）")
    return results


# ---------- 旧资源清理 ----------


def _legacy_tags_predicate(tag: str) -> bool:
    return tag != RELEASE_TAG and (bool(LEGACY_TAG_RE.fullmatch(tag)) or tag == "dicts-rolling" or tag.startswith("extra-d"))


def scan_legacy(client: ReleaseClient) -> dict:
    """只读扫描旧 Release、旧 tag 与滚动 Release 内的陈旧资产。"""
    scan: dict = {"releases": {}, "stale_assets": {}, "orphan_tags": {}, "tags_errors": {}}
    for key in PLATFORM_ORDER:
        releases = client.list_releases(key)
        scan["releases"][key] = [info for info in releases if info.tag != RELEASE_TAG]
        rolling = [info for info in releases if info.tag == RELEASE_TAG]
        stale: List[Tuple[Any, ReleaseAsset]] = []
        for info in rolling:
            for asset in info.assets:
                if asset.name not in EXPECTED_ASSET_NAMES:
                    stale.append((info.id, asset))
        scan["stale_assets"][key] = stale
        known_release_tags = {info.tag for info in releases if info.tag != RELEASE_TAG}
        try:
            tags = client.list_tags(key)
        except ReleaseError as exc:
            scan["tags_errors"][key] = str(exc)
            scan["orphan_tags"][key] = []
        else:
            scan["orphan_tags"][key] = [
                tag for tag in tags if tag in known_release_tags or _legacy_tags_predicate(tag)
            ]
        if key == "cnb" and not client.tokens.get("cnb"):
            raise ReleaseError("缺少 CNB_TOKEN 环境变量，无法扫描旧资源")
    return scan


def _cleanup_plan_text(scan: dict) -> List[str]:
    lines: List[str] = ["旧资源清理清单:"]
    any_item = False
    for key in PLATFORM_ORDER:
        released = scan["releases"].get(key, [])
        stale = scan["stale_assets"].get(key, [])
        orphan_tags = scan["orphan_tags"].get(key, [])
        if not released and not stale and not orphan_tags:
            lines.append(f"  [{key}] 无旧 Release、旧 tag 或陈旧资产")
            continue
        any_item = True
        for info in released:
            lines.append(f"  [{key}] 删除旧 Release tag={info.tag} id={info.id}（含 {len(info.assets)} 项资产）")
        for release_id, asset in stale:
            lines.append(f"  [{key}] 从 Release id={release_id} 删除陈旧资产 name={asset.name} id={asset.id}")
        for tag in orphan_tags:
            lines.append(f"  [{key}] 删除旧 tag/ref {tag}")
    if not any_item:
        lines.append("  （无）")
    return lines


def cleanup_legacy(client: ReleaseClient, *, log: Callable[[str], None]) -> List[str]:
    """删除除 dicts 外的全部 Release 及其 tag，并删除 dicts Release 内的陈旧资产；返回错误列表。"""
    errors: List[str] = []
    try:
        scan = scan_legacy(client)
    except ReleaseError as exc:
        return [f"扫描旧资源失败: {exc}"]
    for line in _cleanup_plan_text(scan):
        log(line)
    for key in PLATFORM_ORDER:
        if key in scan["tags_errors"]:
            errors.append(f"{key} 列出 tag 失败: {scan['tags_errors'][key]}")
    # 1) 删除旧 Release 及其 tag
    for key in PLATFORM_ORDER:
        for info in scan["releases"].get(key, []):
            try:
                client.delete_release(key, info.id)
            except ReleaseError as exc:
                errors.append(f"{key} 删除 Release {info.tag}（id={info.id}）失败: {exc}")
                continue
            try:
                client.delete_tag(key, info.tag)
            except ReleaseError as exc:
                errors.append(f"{key} 删除 tag {info.tag} 失败: {exc}")
    # 2) 删除 dicts Release 内不在白名单中的资产
    for key in PLATFORM_ORDER:
        for release_id, asset in scan["stale_assets"].get(key, []):
            try:
                client.delete_asset(key, release_id, asset.id)
            except ReleaseError as exc:
                errors.append(f"{key} 删除陈旧资产 {asset.name}（id={asset.id}）失败: {exc}")
    # 3) 清理没有对应 Release 的遗留 tag（例如上次删除 Release 后 tag 残留）
    for key in PLATFORM_ORDER:
        released_tags = {info.tag for info in scan["releases"].get(key, [])}
        for tag in scan["orphan_tags"].get(key, []):
            if tag in released_tags:
                continue
            try:
                client.delete_tag(key, tag)
            except ReleaseError as exc:
                errors.append(f"{key} 删除遗留 tag {tag} 失败: {exc}")
    return errors


# ---------- 发布主流程 ----------


def _release_body(candidate: Candidate) -> str:
    return (
        "Bamboo 万象词库滚动 Release。\n\n"
        f"- tag：`{RELEASE_TAG}`\n"
        f"- 资产：11 份内置词库、7 份扩展词库、2 份 BambooIME 自有词库（`BambooUpdate.dict.yaml` 增量词库、`BambooPopular.dict.yaml` 网络新词）、`{LICENSE_NAME}`、`{NOTICE_NAME}`、`{MANIFEST_NAME}`\n"
        f"- 上游：`{UPSTREAM_REPOSITORY}` `{UPSTREAM_REF}` @ `{candidate.upstream['commit']}`\n"
        f"- 同步时间：`{candidate.upstream['synced_at']}`，许可证：`{LICENSE_ID}`\n\n"
        "资产名为固定普通文件名；清单记录每份词库的 size、sha256 与两端下载地址。"
        "`BambooUpdate` 是 BambooIME 自有增量词库，`BambooPopular` 是去重后的搜狗网络新词；"
        "`BambooUpdate` 随 main 发布到 `dicts/`，`BambooPopular` 只在 `extra-dicts` 分支提供、不随 main 发布；"
        "两者的 Pro 落点都是按当前辅助码生成的 `dicts/<id>.pro.dict.yaml`。"
    )


def _ensure_github_latest(client: ReleaseClient, release_id: Any, *, log: Callable[[str], None]) -> None:
    latest = client.latest_release("github")
    if latest is not None and str(latest.id) == str(release_id) and latest.tag == RELEASE_TAG:
        return
    log("github: latest 未指向 dicts，设置 make_latest=true")
    client.set_latest("github", release_id)
    latest = client.latest_release("github")
    if latest is None or str(latest.id) != str(release_id) or latest.tag != RELEASE_TAG:
        raise ReleaseError("github: 设置 make_latest 后 latest 仍未指向 dicts")


def _default_target_commit(extra_dir: Path) -> str:
    """未显式传 --target-commit 时，从 extra-dicts 检出目录解析 HEAD；不修改工作树。"""
    try:
        result = subprocess.run(
            ["git", "-C", str(extra_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        raise ReleaseError(f"无法从 --extra-dir 解析提交哈希，需显式传 --target-commit: {exc}") from exc
    sha = result.stdout.strip()
    if result.returncode != 0 or not COMMIT_RE.fullmatch(sha):
        raise ReleaseError("无法从 --extra-dir 解析 extra-dicts 提交哈希；需显式传 --target-commit")
    return sha


def publish_dicts(
    client: ReleaseClient,
    main_dir: Path,
    extra_dir: Path,
    *,
    target_commit: Optional[str] = None,
    dry_run: bool = False,
    generated_at: Optional[str] = None,
    log: Callable[[str], None] = print,
) -> dict:
    if not dry_run and target_commit is None:
        target_commit = _default_target_commit(Path(extra_dir))
    if not dry_run:
        # 真实发布先确认两端令牌齐全，避免任何读取/写入之后才发现缺少凭据。
        for key in PLATFORM_ORDER:
            if not (client.tokens.get(key) or ""):
                raise ReleaseError(f"缺少 {PLATFORMS[key].token_env} 环境变量，真实发布需要两端令牌")
    candidate = load_candidate(main_dir, extra_dir, generated_at=generated_at, source_commit=target_commit)
    plan = make_plan(client, candidate)
    log("发布计划:")
    for key in PLATFORM_ORDER:
        _print_plan(plan[key], candidate, log)
    scan = scan_legacy(client)
    for line in _cleanup_plan_text(scan):
        log(line)
    legacy_present = any(scan["releases"][key] or scan["stale_assets"][key] or scan["orphan_tags"][key] for key in PLATFORM_ORDER)
    result: dict = {"dry_run": dry_run, "plan": plan, "cleanup_errors": [], "wrote": False, "legacy_present": legacy_present}
    if dry_run:
        log("dry-run：只读计划，不创建 Release、不上传/删除资产、不改写清单、不清理旧资源。")
        return result

    manifest_raw = render_manifest(candidate)

    # 1) 确保滚动 Release 存在
    releases: Dict[str, ReleaseInfo] = {}
    for key in PLATFORM_ORDER:
        info = plan[key]["release"]
        if info is None:
            log(f"[{key}] 创建滚动 Release tag={RELEASE_TAG} name={RELEASE_NAME}")
            info = client.create_release(
                key,
                RELEASE_TAG,
                name=RELEASE_NAME,
                body=_release_body(candidate),
                target_commit=target_commit or "",
                make_latest=True,
            )
            result["wrote"] = True
        if info is None:
            raise ReleaseError(f"{key} 无法取得 tag {RELEASE_TAG} 的 Release")
        releases[key] = info

    # 2) 两端全部词库/LICENSE/NOTICE 资产：有变化才先删后传；时间上先处理完两端资产再更新清单。
    for key in PLATFORM_ORDER:
        info = releases[key]
        for name in candidate.files:
            action = plan[key]["actions"][name]
            if action == "skip":
                continue
            data = candidate.files[name]
            if action == "replace":
                current = client.get_release(key, RELEASE_TAG) or info
                existing = current.find_all(name)
                if existing:
                    for asset in existing:
                        log(f"[{key}] 删除同名旧资产 {name}（id={asset.id}）")
                        client.delete_asset(key, current.id, asset.id)
                        result["wrote"] = True
                releases[key] = current
                info = current
            log(f"[{key}] {'上传' if action == 'upload' else '替换'} {name}（{len(data)} B）")
            outcome = client.upload_asset(key, info.id, name, data)
            result["wrote"] = True
            if outcome == "exists":
                fresh = client.get_release(key, RELEASE_TAG)
                asset = fresh.find(name) if fresh is not None else None
                if fresh is None or not _matching_asset(asset, data):
                    raise ReleaseError(f"{key} 上传 {name} 返回已存在，但现有资产大小/SHA-256 与候选不一致")
                releases[key] = fresh

    # 3) 更新清单前，先匿名回读本次上传/替换的资产，确保公开 URL 返回新字节（含 CDN 行为）；
    #    未变化的资产不重复下载，完整复验在清单更新后的 verify_rolling_release 中执行。
    changed_any = False
    for key in PLATFORM_ORDER:
        for name in candidate.files:
            if plan[key]["actions"][name] == "skip":
                continue
            changed_any = True
            data = candidate.files[name]
            url = asset_check_url(PLATFORMS[key].asset_url(RELEASE_TAG, name), sha256_hex(data))
            _fetch_expect(
                client,
                url,
                label=f"{key} {name}",
                expected=data,
                limit=MAX_DICT_BYTES,
                attempts=5,
            )
        if any(plan[key]["actions"][name] != "skip" for name in candidate.files):
            log(f"[{key}] 已上传/替换资产公开回读通过（manifest 更新前）")
    if not changed_any:
        log("无资产上传/替换；清单更新前无回读步骤")

    # 4) 清单最后更新：同名旧清单先删后传；内容仅 generated_at/source_commit 不同则保留旧字节，不重写。
    for key in PLATFORM_ORDER:
        if plan[key]["manifest_action"] == "skip":
            log(f"[{key}] 清单内容一致（忽略 generated_at/source_commit），跳过清单上传")
            continue
        current = client.get_release(key, RELEASE_TAG) or releases[key]
        existing = current.find_all(MANIFEST_NAME)
        old_manifest = plan[key].get("remote_raw") if existing else None
        for asset in existing:
            log(f"[{key}] 删除旧清单资产 {MANIFEST_NAME}（id={asset.id}）")
            client.delete_asset(key, current.id, asset.id)
            result["wrote"] = True
        log(f"[{key}] 上传清单 {MANIFEST_NAME}（{len(manifest_raw)} B）")
        try:
            outcome = client.upload_asset(key, current.id, MANIFEST_NAME, manifest_raw)
        except ReleaseError:
            # 同名清单资产需先删后传；新清单上传失败时尽力恢复上一版清单字节，
            # 避免固定下载 URL 在下次重跑前返回 404。回滚失败不覆盖原始错误。
            if old_manifest:
                try:
                    if current.find_all(MANIFEST_NAME):
                        fresh = client.get_release(key, RELEASE_TAG) or current
                        for stale in fresh.find_all(MANIFEST_NAME):
                            client.delete_asset(key, fresh.id, stale.id)
                    client.upload_asset(key, current.id, MANIFEST_NAME, old_manifest)
                    log(f"[{key}] 新清单上传失败，已回滚旧清单字节")
                except ReleaseError as rollback_exc:
                    log(f"[{key}] 新清单上传失败，旧清单回滚失败: {rollback_exc}")
            raise
        result["wrote"] = True
        if outcome == "exists":
            fresh = client.get_release(key, RELEASE_TAG)
            asset = fresh.find(MANIFEST_NAME) if fresh is not None else None
            if fresh is None or asset is None or not _matching_asset(asset, manifest_raw):
                raise ReleaseError(f"{key} 清单上传返回已存在，但现有清单大小/SHA-256 与候选不一致")
            releases[key] = fresh

    # 5) 双端滚动 Release 完整匿名校验（tag 固定 URL）。
    verify_rolling_release(client, expected=candidate, log=log)

    # 6) 双端校验通过后清理旧 Release/tag 与滚动 Release 中的陈旧资产。
    cleanup_errors = cleanup_legacy(client, log=log)
    result["cleanup_errors"] = cleanup_errors
    if legacy_present:
        # 清理旧资源同样属于远端写入；即使只清理了旧资源，也不能报告为无写入。
        result["wrote"] = True

    # 7) 清理后确认 latest 固定 URL 返回新清单与新资产；GitHub latest 指向 dicts。
    try:
        latest_results = verify_latest(client, expected=candidate, log=log)
        _ensure_github_latest(client, releases["github"].id, log=log)
        # GitHub latest 刚修正时再确认其 latest 清单仍为新内容。
        if client.latest_release("github") is None:
            raise ReleaseError("github latest Release 不存在")
    except ReleaseError as exc:
        if cleanup_errors:
            discovery = f"清理后 latest 校验未通过: {exc}"
            result["cleanup_errors"] = cleanup_errors + [discovery]
            log(discovery)
            log("新滚动 Release 已在 tag dicts 上校验通过，但旧资源清理未完成；可重跑: python tools/release_dicts.py cleanup-legacy --yes")
            return result
        raise
    if cleanup_errors:
        log("新滚动 Release 已发布并通过校验，但旧资源清理未完成；可重跑: python tools/release_dicts.py cleanup-legacy --yes")
        return result
    log("发布成功：双端 dicts 滚动 Release 与 latest 清单已通过匿名校验，旧资源已清理。")
    return result


# ---------- check / cleanup-legacy / build-local ----------


def check_dicts(
    client: ReleaseClient,
    *,
    legacy_clean: bool = False,
    main_dir: Optional[Path] = None,
    extra_dir: Optional[Path] = None,
    log: Callable[[str], None] = print,
) -> None:
    expected: Optional[Candidate] = None
    if (main_dir is None) != (extra_dir is None):
        raise ReleaseError("--main-dir 与 --extra-dir 必须同时提供或同时省略")
    if main_dir is not None and extra_dir is not None:
        expected = load_candidate(main_dir, extra_dir)
    # 1) 两端 latest 固定 URL 的清单 + 资产全量匿名校验。
    latest_manifest = verify_latest(client, expected=expected, log=log)
    # 2) Release 元数据与 GitHub latest 指针。
    for key in PLATFORM_ORDER:
        verify_release_metadata(client, key, log=log, require_token=False)
    gh_latest = client.latest_release("github")
    if gh_latest is None or gh_latest.tag != RELEASE_TAG:
        raise ReleaseError(f"github latest Release 未指向 tag {RELEASE_TAG}: {gh_latest.tag if gh_latest else None}")
    # 3) tag 固定 URL 与 latest 清单语义一致（不重复下载资产）。
    for key in PLATFORM_ORDER:
        raw = _fetch_expect_manifest_only(
            client, manifest_check_url(PLATFORMS[key].manifest_url(RELEASE_TAG)), f"{key} tag manifest", attempts=4
        )
        tagged = parse_manifest_bytes(raw, f"{key} tag manifest")
        if not manifests_equivalent(tagged, latest_manifest[key]):
            raise ReleaseError(f"{key} tag {RELEASE_TAG} 清单与 latest 清单内容不一致")
    if legacy_clean:
        scan = scan_legacy(client)
        issues: List[str] = []
        for key in PLATFORM_ORDER:
            if key in scan["tags_errors"]:
                issues.append(f"{key} 无法列出 tag: {scan['tags_errors'][key]}")
            for info in scan["releases"][key]:
                issues.append(f"{key} 仍存在旧 Release tag={info.tag} id={info.id}")
            for release_id, asset in scan["stale_assets"][key]:
                issues.append(f"{key} Release id={release_id} 仍存在陈旧资产 name={asset.name} id={asset.id}")
            for tag in scan["orphan_tags"][key]:
                issues.append(f"{key} 仍存在旧 tag {tag}")
        if issues:
            raise ReleaseError("旧资源未清理:\n  " + "\n  ".join(issues))
        log("旧资源断言通过：无旧 Release、旧 tag、哈希命名词库或陈旧资产。")
    log(f"check 通过：两端 latest 清单、{len(EXPECTED_ORDER)} 项词库、LICENSE、NOTICE.md 均已匿名校验。")


def cleanup_legacy_command(client: ReleaseClient, *, log: Callable[[str], None] = print) -> List[str]:
    for key in PLATFORM_ORDER:
        if not client.tokens.get(key):
            raise ReleaseError(f"缺少 {PLATFORMS[key].token_env} 环境变量，清理旧资源需要两端令牌")
    # 删除前确认新滚动 Release 在双端完整可用。
    verify_rolling_release(client, expected=None, log=log, require_token=True)
    errors = cleanup_legacy(client, log=log)
    if errors:
        return errors
    verify_latest(client, expected=None, log=log)
    info = client.get_release("github", RELEASE_TAG)
    if info is None:
        raise ReleaseError("github 缺少 dicts Release")
    _ensure_github_latest(client, info.id, log=log)
    log("cleanup-legacy 完成：旧 Release/tag 与陈旧资产已清理。")
    return []


def build_local(
    main_dir: Path,
    extra_dir: Path,
    out_dir: Path,
    *,
    generated_at: Optional[str] = None,
    source_commit: Optional[str] = None,
    log: Callable[[str], None] = print,
) -> Candidate:
    candidate = load_candidate(main_dir, extra_dir, generated_at=generated_at, source_commit=source_commit)
    out_dir = Path(out_dir)
    if out_dir.exists():
        if not out_dir.is_dir():
            raise ReleaseError(f"--out 不是目录: {out_dir}")
        if any(out_dir.iterdir()):
            raise ReleaseError(f"--out 必须为空目录: {out_dir}")
    else:
        out_dir.mkdir(parents=True)
    for name, data in candidate.files.items():
        (out_dir / name).write_bytes(data)
    manifest_raw = render_manifest(candidate)
    (out_dir / MANIFEST_NAME).write_bytes(manifest_raw)
    log(f"build-local 完成：{out_dir}")
    log(f"  资产：{len(EXPECTED_ORDER)} 份词库 + {LICENSE_NAME} + {NOTICE_NAME} + {MANIFEST_NAME}（共 {len(candidate.files) + 1} 项，资产名扁平存放）")
    log(f"  manifest sha256={sha256_hex(manifest_raw)}")
    return candidate


# ---------- CLI ----------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="release_dicts.py",
        description="Bamboo 万象词库滚动 Release（tag dicts）发布、检查与旧资源清理工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    publish = sub.add_parser("publish", help="校验候选并发布到 GitHub 与 CNB 的 dicts 滚动 Release")
    publish.add_argument("--main-dir", required=True, help="main 分支导出目录（含 dicts/、README.md、LICENSE、NOTICE.md）")
    publish.add_argument("--extra-dir", required=True, help="extra-dicts 分支导出目录（含 catalog.json、dicts/）")
    publish.add_argument("--target-commit", help="可选：写入清单 source_commit 与 Release target 的 40 位提交哈希")
    publish.add_argument("--dry-run", action="store_true", help="只读打印计划，不写远端任何资源")
    publish.add_argument("--generated-at", help="可选：指定清单 generated_at（YYYY-MM-DDTHH:MM:SSZ，测试/重现用）")

    check = sub.add_parser("check", help="匿名校验双端 latest 清单与全部资产")
    check.add_argument("--legacy-clean", action="store_true", help="断言旧 Release/tag 与陈旧资产已清理；不执行删除")
    check.add_argument("--main-dir", help="可选：与本地 main 候选对照")
    check.add_argument("--extra-dir", help="可选：与本地 extra-dicts 候选对照")
    check.add_argument("--target-commit", help="可选接受，不参与 check")

    cleanup = sub.add_parser("cleanup-legacy", help="显式重跑旧 Release/tag 与陈旧资产清理")
    cleanup.add_argument("--yes", action="store_true", help="确认执行删除")
    cleanup.add_argument("--main-dir", help="可选接受，不参与清理")
    cleanup.add_argument("--extra-dir", help="可选接受，不参与清理")
    cleanup.add_argument("--target-commit", help="可选接受，不参与清理")

    local = sub.add_parser("build-local", help="离线生成清单与固定名资产目录（供客户端夹具/本地 HTTP 使用）")
    local.add_argument("--main-dir", required=True)
    local.add_argument("--extra-dir", required=True)
    local.add_argument("--out", "--out-dir", dest="out", required=True, help="输出目录（必须不存在或为空）")
    local.add_argument("--generated-at", help="可选：固定清单 generated_at")
    local.add_argument("--target-commit", help="可选：写入清单 source_commit")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    log = print
    try:
        if args.command == "publish":
            client = ReleaseClient()
            result = publish_dicts(
                client,
                Path(args.main_dir),
                Path(args.extra_dir),
                target_commit=args.target_commit,
                dry_run=args.dry_run,
                generated_at=args.generated_at,
                log=log,
            )
            if result["cleanup_errors"]:
                print("错误：新滚动 Release 已发布/校验，但旧资源清理未完成：", file=sys.stderr)
                for error in result["cleanup_errors"]:
                    print(f"  - {error}", file=sys.stderr)
                print("可重跑: python tools/release_dicts.py cleanup-legacy --yes", file=sys.stderr)
                return 2
            return 0
        if args.command == "check":
            client = ReleaseClient()
            check_dicts(
                client,
                legacy_clean=args.legacy_clean,
                main_dir=Path(args.main_dir) if args.main_dir else None,
                extra_dir=Path(args.extra_dir) if args.extra_dir else None,
                log=log,
            )
            return 0
        if args.command == "cleanup-legacy":
            if not args.yes:
                print("cleanup-legacy 会删除旧 Release/tag 与陈旧资产；确认执行需加 --yes", file=sys.stderr)
                return 1
            client = ReleaseClient()
            errors = cleanup_legacy_command(client, log=log)
            if errors:
                print("错误：旧资源清理未完成：", file=sys.stderr)
                for error in errors:
                    print(f"  - {error}", file=sys.stderr)
                print("可重跑: python tools/release_dicts.py cleanup-legacy --yes", file=sys.stderr)
                return 2
            return 0
        if args.command == "build-local":
            build_local(
                Path(args.main_dir),
                Path(args.extra_dir),
                Path(args.out),
                generated_at=args.generated_at,
                source_commit=args.target_commit,
                log=log,
            )
            return 0
    except ReleaseError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
