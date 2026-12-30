#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 amzxyz/rime-wanxiang-data@wanxiang 同步万象词典数据。

两条子命令均只用 Python 3 标准库，且不读取或写入任何真实 Rime 用户目录：

  python tools/sync_dicts.py fetch --out <空目录>
      联网下载并校验 11 个内置词典与 7 个可选分类词典，写入缓存目录。
      时点来自上游 commit，下载 URL 固定到该 commit，校验都通过才落盘缓存。

  python tools/sync_dicts.py apply --cache <缓存目录> --out <空目录>
      把缓存中的内置词典写入 source、更新 upstream.lock.json，重新生成
      Pro 参考哈希，再在工作目录外生成新的 main / zip / extra-dicts 目录。
      只有内容变化才工作；没有变化时不改 source，也不生成成品。

版本语义：数据内容变化不改变 Bamboo_wanxiang 的发布版本、index format 或
manifest format；上游词库时点单独记录在 upstream.lock.json 的 dicts_snapshot、
main 的词典文件以及 extra-dicts/catalog.json。新增上游词典不会自动进入
main；可选分类词库的 id 集合若变化则中止，等待维护者确认。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build
import deploy
import sync_sogou

UPSTREAM_REPOSITORY = "amzxyz/rime-wanxiang-data"
UPSTREAM_REF = "wanxiang"
UPSTREAM_URL = f"https://github.com/{UPSTREAM_REPOSITORY}"
API_COMMIT_URL = f"https://api.github.com/repos/{UPSTREAM_REPOSITORY}/commits/{UPSTREAM_REF}"
RAW_ROOT = f"https://raw.githubusercontent.com/{UPSTREAM_REPOSITORY}"
SNAPSHOT_FORMAT = build.DICTS_SNAPSHOT_FORMAT
EXTRA_CATALOG_FORMAT = "bamboo.wanxiang.extra-catalog/1"
EXTRA_BRANCH = "extra-dicts"

# 这里的集合是经过审核的门槛：上游新增/删除可选词典时，维护者先审阅再更新。
EXTRA_DICT_IDS = ("shici", "wuzhong", "huaxue", "yaopin", "yixue", "fangyan", "taifeng")
MAX_FILE_BYTES = 160 * 1024 * 1024
ENTRY_RE = re.compile(r"^[A-Za-z0-9_]+$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class SyncError(Exception):
    """可直接展示的同步错误。"""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_json_bytes(data: bytes, label: str) -> Any:
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SyncError(f"{label} 不是有效 UTF-8 JSON: {exc}") from exc


def _http_get(url: str, token: Optional[str], limit: int = MAX_FILE_BYTES) -> bytes:
    headers = {
        "User-Agent": "Bamboo_wanxiang-sync/1.0 (+https://github.com/renwei0416-maker/Bamboo_wanxiang)",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    last_error = ""
    for attempt in range(3):
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                length = response.headers.get("Content-Length")
                if length and int(length) > limit:
                    raise SyncError(f"上游文件过大（{length} B）: {url}")
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise SyncError(f"上游文件超过 {limit} B 上限: {url}")
                return data
        except SyncError:
            raise
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read(300).decode("utf-8", "replace")
            except Exception:
                detail = ""
            if exc.code >= 500 and attempt < 2:
                last_error = f"HTTP {exc.code}: {detail}"
            else:
                raise SyncError(f"下载失败 HTTP {exc.code}: {url} {detail}".rstrip()) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    raise SyncError(f"下载失败（已重试 3 次）: {url}: {last_error}")


def _parse_extra_manifest(raw: bytes) -> List[Tuple[str, str]]:
    data = _load_json_bytes(raw, "extra-dicts.json")
    if not isinstance(data, list) or not data:
        raise SyncError("extra-dicts.json 必须是非空数组")
    result: List[Tuple[str, str]] = []
    seen = set()
    for item in data:
        if not isinstance(item, dict):
            raise SyncError("extra-dicts.json 含非对象条目")
        dict_id = item.get("id")
        name = item.get("name")
        if not isinstance(dict_id, str) or not ENTRY_RE.fullmatch(dict_id):
            raise SyncError(f"extra-dicts.json 的 id 非法: {dict_id!r}")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise SyncError(f"extra-dicts.json 的 {dict_id} 缺少合法名称")
        if dict_id in seen or dict_id in build.BUILTIN_DICT_IDS:
            raise SyncError(f"extra-dicts.json 的 id 重复或与内置词典冲突: {dict_id}")
        seen.add(dict_id)
        result.append((dict_id, name.strip()))
    expected = set(EXTRA_DICT_IDS)
    if seen != expected:
        added = sorted(seen - expected)
        removed = sorted(expected - seen)
        raise SyncError(
            "extra-dicts.json 的可选词典集合发生变化，已中止等待维护者确认；"
            f"新增: {added or '无'}，移除: {removed or '无'}"
        )
    return result


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


def validate_dictionary(data: bytes, dict_id: str, is_extra: bool) -> dict:
    """检查一份上游词典的最小可用结构；通过后返回其观测元数据。"""
    label = f"{dict_id}.dict.yaml"
    if not data:
        raise SyncError(f"{label} 为空")
    if len(data) > MAX_FILE_BYTES:
        raise SyncError(f"{label} 超过单文件大小上限")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SyncError(f"{label} 不是有效 UTF-8: {exc}") from exc
    if "\x00" in text:
        raise SyncError(f"{label} 含有 NUL 字节")
    lines = text.splitlines()
    start: Optional[int] = None
    end: Optional[int] = None
    for index, line in enumerate(lines):
        if line.strip() == "---":
            start = index
            break
    if start is None:
        raise SyncError(f"{label} 缺少 YAML 文档起始行 ---")
    for index in range(start + 1, len(lines)):
        if lines[index].strip() == "...":
            end = index
            break
    if end is None:
        raise SyncError(f"{label} 缺少词头结束行 ...")

    header = lines[start + 1:end]
    info: Dict[str, str] = {}
    imports: List[str] = []
    current: Optional[str] = None
    for raw in header:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if raw[0].isspace():
            if current == "import_tables":
                match = re.match(r"^\s*-\s*['\"]?([A-Za-z0-9_]+)['\"]?\s*(?:#.*)?$", raw)
                if not match:
                    raise SyncError(f"{label} 的 import_tables 列表项无法识别: {stripped!r}")
                imports.append(match.group(1))
            continue
        if ":" not in raw:
            raise SyncError(f"{label} 的词头行无法识别: {stripped!r}")
        key, raw_value = raw.split(":", 1)
        key = key.strip()
        if not ENTRY_RE.fullmatch(key):
            raise SyncError(f"{label} 的词头字段名非法: {key!r}")
        value = _unquote(raw_value.split("#", 1)[0].strip())
        if key == "import_tables" and value:
            if not (value.startswith("[") and value.endswith("]")):
                raise SyncError(f"{label} 的 import_tables 不是列表")
            parts = [_unquote(part.strip()) for part in value[1:-1].split(",") if part.strip()]
            if not all(ENTRY_RE.fullmatch(part) for part in parts):
                raise SyncError(f"{label} 的 import_tables 含非法 id")
            imports.extend(parts)
            current = None
        else:
            current = key if not value else None
            if key != "import_tables":
                info[key] = value

    # 文件名 id 才是 Rime 的词典标识；词头 name 是内部标签，允许与 id 不同
    # （上游 en.dict.yaml 的词头 name 就是 wanxiang_english）。
    if not info.get("name"):
        raise SyncError(f"{label} 缺少词头 name")
    if not info.get("version"):
        raise SyncError(f"{label} 缺少 version")
    if info.get("sort") not in ("by_weight", "original"):
        raise SyncError(f"{label} 的 sort={info.get('sort')!r} 不是 by_weight/original")
    if len(imports) != len(set(imports)) or dict_id in imports:
        raise SyncError(f"{label} 的 import_tables 重复或自引用")
    allowed = set(build.BUILTIN_DICT_IDS) | (set(EXTRA_DICT_IDS) if is_extra else set())
    unknown_imports = [item for item in imports if item not in allowed]
    if unknown_imports:
        raise SyncError(f"{label} 需要未纳入同步的词典: {', '.join(unknown_imports)}")

    body = lines[end + 1:]
    content = [line for line in body if line.strip() and not line.lstrip().startswith("#")]
    if not content:
        raise SyncError(f"{label} 在 ... 之后没有词条")
    if not any("\t" in line for line in content):
        raise SyncError(f"{label} 的词条行不含制表符，无法按 Rime 词典解析")
    return {
        "name": info["name"],
        "version": info["version"],
        "sort": info["sort"],
        "entries": len(content),
        "import_tables": imports,
    }


def make_snapshot(
    blobs: Dict[str, bytes],
    extra_names: Dict[str, str],
    commit: str,
    synced_at: str,
) -> dict:
    """校验整套词典并生成可写入锁文件与缓存的快照。"""
    if not COMMIT_RE.fullmatch(commit):
        raise SyncError("上游 commit 不是 40 位小写十六进制")
    expected_builtin = set(build.BUILTIN_DICT_IDS)
    expected_extra = set(EXTRA_DICT_IDS)
    if set(blobs) != expected_builtin | expected_extra:
        raise SyncError("待写入缓存的词典集合与白名单不一致")
    if set(extra_names) != expected_extra:
        raise SyncError("可选词典的名称表与白名单不一致")

    builtin: Dict[str, dict] = {}
    for dict_id in build.BUILTIN_DICT_IDS:
        data = blobs[dict_id]
        meta = validate_dictionary(data, dict_id, is_extra=False)
        builtin[dict_id] = {
            "path": f"dicts/{dict_id}.dict.yaml",
            "size": len(data),
            "sha256": _sha256(data),
            **meta,
        }
    extras: List[dict] = []
    for dict_id in EXTRA_DICT_IDS:
        data = blobs[dict_id]
        meta = validate_dictionary(data, dict_id, is_extra=True)
        name = extra_names[dict_id].strip()
        if not name:
            raise SyncError(f"可选词典 {dict_id} 的名称为空")
        extras.append(
            {
                "id": dict_id,
                "name": name,
                "path": f"dicts/{dict_id}.dict.yaml",
                "size": len(data),
                "sha256": _sha256(data),
                **meta,
            }
        )
    return {
        "format": SNAPSHOT_FORMAT,
        "repository": UPSTREAM_REPOSITORY,
        "repository_url": UPSTREAM_URL,
        "ref": UPSTREAM_REF,
        "commit": commit,
        "synced_at": synced_at,
        "license": "CC-BY-4.0",
        "builtin": builtin,
        "extras": extras,
    }


def _prepare_empty_dir(path: Path) -> None:
    path = path.resolve()
    if path.exists():
        if not path.is_dir():
            raise SyncError(f"输出路径不是目录: {path}")
        if any(path.iterdir()):
            raise SyncError(f"输出目录非空，拒绝写入: {path}")
    else:
        path.mkdir(parents=True)


def write_cache(cache: Path, snapshot: dict, blobs: Dict[str, bytes]) -> None:
    cache = cache.resolve()
    _prepare_empty_dir(cache)
    for sub, ids in (("dicts", build.BUILTIN_DICT_IDS), ("extras", EXTRA_DICT_IDS)):
        folder = cache / sub
        folder.mkdir(parents=True, exist_ok=True)
        for dict_id in ids:
            (folder / f"{dict_id}.dict.yaml").write_bytes(blobs[dict_id])
    (cache / "snapshot.json").write_bytes(
        (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    # 写完再按磁盘字节重建校验，避免缓存自身损坏被静默信任。
    load_cache_snapshot(cache)


def load_cache_snapshot(cache: Path) -> dict:
    cache = cache.resolve()
    snap_path = cache / "snapshot.json"
    if not snap_path.is_file():
        raise SyncError(f"缓存缺少 snapshot.json: {cache}")
    snapshot = _load_json_bytes(snap_path.read_bytes(), "snapshot.json")
    if not isinstance(snapshot, dict) or snapshot.get("format") != SNAPSHOT_FORMAT:
        raise SyncError(f"缓存 snapshot.json 的 format 不是 {SNAPSHOT_FORMAT}")
    if snapshot.get("repository") != UPSTREAM_REPOSITORY or snapshot.get("ref") != UPSTREAM_REF:
        raise SyncError("缓存 snapshot.json 的来源/ref 不符合约定")
    commit = str(snapshot.get("commit", ""))
    if not COMMIT_RE.fullmatch(commit):
        raise SyncError("缓存 snapshot.json 的 commit 非法")
    synced_at = snapshot.get("synced_at")
    if not isinstance(synced_at, str):
        raise SyncError("缓存 snapshot.json 缺少 synced_at")
    try:
        datetime.strptime(synced_at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise SyncError("缓存 snapshot.json 的 synced_at 时间格式非法") from exc

    extras = snapshot.get("extras")
    if not isinstance(extras, list) or not extras:
        raise SyncError("缓存 snapshot.json 的 extras 非法")
    names: Dict[str, str] = {}
    for item in extras:
        if not isinstance(item, dict) or item.get("id") not in EXTRA_DICT_IDS or item.get("id") in names:
            raise SyncError("缓存 snapshot.json 的 extras id 非法或重复")
        names[item["id"]] = str(item.get("name", ""))
    blobs: Dict[str, bytes] = {}
    for sub, ids in (("dicts", build.BUILTIN_DICT_IDS), ("extras", EXTRA_DICT_IDS)):
        for dict_id in ids:
            path = cache / sub / f"{dict_id}.dict.yaml"
            if not path.is_file():
                raise SyncError(f"缓存缺失词典文件: {path}")
            data = path.read_bytes()
            if len(data) > MAX_FILE_BYTES:
                raise SyncError(f"缓存词典文件过大: {path}")
            blobs[dict_id] = data
    rebuilt = make_snapshot(blobs, names, commit, synced_at)
    if rebuilt != snapshot:
        raise SyncError("缓存 snapshot.json 与缓存中的词典内容不一致")
    return snapshot


def fetch_upstream(cache: Path, token: Optional[str] = None) -> dict:
    """下载、完整校验后才写出缓存；失败不留下半成品。"""
    cache = cache.resolve()
    _prepare_empty_dir(cache)
    token = token or os.environ.get("GITHUB_TOKEN") or None
    try:
        commit_payload = _load_json_bytes(_http_get(API_COMMIT_URL, token), "GitHub commit API")
        commit = commit_payload.get("sha") if isinstance(commit_payload, dict) else None
        if not isinstance(commit, str) or not COMMIT_RE.fullmatch(commit):
            raise SyncError("GitHub commit API 没有返回合法 sha")
        extras_raw = _http_get(f"{RAW_ROOT}/{commit}/extra-dicts.json", token)
        extra_list = _parse_extra_manifest(extras_raw)
        blobs: Dict[str, bytes] = {}
        for dict_id in build.BUILTIN_DICT_IDS + EXTRA_DICT_IDS:
            blobs[dict_id] = _http_get(f"{RAW_ROOT}/{commit}/dicts/{dict_id}.dict.yaml", token)
        snapshot = make_snapshot(blobs, dict(extra_list), commit, _utc_now())
        write_cache(cache, snapshot, blobs)
        return snapshot
    except Exception:
        # 空目录已创建但无缓存文件，避免后续误把半成品当缓存；不删用户已有目录。
        if cache.is_dir() and not any(cache.iterdir()):
            try:
                cache.rmdir()
            except OSError:
                pass
        raise


def _ensure_clean_source(allow_dirty: bool) -> None:
    if allow_dirty:
        return
    paths = ["sources/upstream/base/dicts", "upstream.lock.json"]
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--porcelain", "--", *paths],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except OSError:
        return
    if result.returncode == 0 and result.stdout.strip():
        raise SyncError(
            "source 的词典或锁文件已有未提交改动；请先提交/清理，或明确传入 --allow-dirty"
        )


def regenerate_references(lock: dict) -> dict:
    """用新内置词典重新渲染九个 Pro 版本，生成 63+9 个参考 SHA-256。"""
    ref = dict(lock.get("generated_reference", {}))
    with tempfile.TemporaryDirectory(prefix="bamboo-sync-ref-") as td_str:
        td = Path(td_str)
        temp_main = td / "main"
        temp_main.mkdir()
        info = build.build_main(temp_main, lock)
        index = info["index"]
        pro_target = next(t for t in index["deploy_targets"] if t["kind"] == "pro")
        pro_dicts: Dict[str, Dict[str, str]] = {}
        chaifen: Dict[str, str] = {}
        for item in index["auxiliary"]:
            aux = item["aux"]
            out = td / f"pro-{aux}"
            try:
                deploy.render(temp_main, pro_target["id"], out, aux=aux)
                pro_dicts[aux] = {
                    f"dicts/{name}.pro.dict.yaml": deploy.sha256_file(
                        out / "dicts" / f"{name}.pro.dict.yaml"
                    )
                    for name in build.PRO_DICT_BASES
                }
                chaifen[aux] = deploy.sha256_file(out / "lua" / "data" / "chaifen.txt")
            finally:
                if out.exists():
                    shutil.rmtree(out)
    ref["pro_dicts"] = pro_dicts
    ref["chaifen"] = chaifen
    return ref


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def write_extra_tree(out_dir: Path, snapshot: dict, cache: Path) -> dict:
    """生成 extra-dicts 分支根：七个可选词典 + BambooPopular + catalog + 说明/许可。"""
    out_dir = out_dir.resolve()
    cache = cache.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dict_dir = out_dir / "dicts"
    dict_dir.mkdir(parents=True, exist_ok=True)
    catalog_dicts: List[dict] = []
    for item in snapshot["extras"]:
        src = cache / "extras" / f"{item['id']}.dict.yaml"
        data = src.read_bytes()
        if len(data) != item["size"] or _sha256(data) != item["sha256"]:
            raise SyncError(f"可选词典 {item['id']} 的缓存字节与快照不一致")
        (dict_dir / f"{item['id']}.dict.yaml").write_bytes(data)
        catalog_dicts.append(
            {
                "id": item["id"],
                "name": item["name"],
                "path": item["path"],
                "size": item["size"],
                "sha256": item["sha256"],
            }
        )
    # BambooIME 自有的网络新词词库：与 main 的 dicts/BambooPopular.dict.yaml 同一份字节。
    popular_path = build.BAMBOO / "BambooPopular.dict.yaml"
    if not popular_path.is_file():
        raise SyncError("缺少 sources/bamboo/BambooPopular.dict.yaml，无法生成 extra-dicts")
    popular_data = build.set_dict_version(
        popular_path.read_bytes().decode("utf-8"), "BambooPopular.dict.yaml"
    ).encode("utf-8")
    (dict_dir / "BambooPopular.dict.yaml").write_bytes(popular_data)
    catalog_dicts.append(
        {
            "id": "BambooPopular",
            "name": "搜狗网络新词",
            "path": "dicts/BambooPopular.dict.yaml",
            "size": len(popular_data),
            "sha256": _sha256(popular_data),
        }
    )
    catalog = {
        "format": EXTRA_CATALOG_FORMAT,
        "branch": EXTRA_BRANCH,
        "repository_url": UPSTREAM_URL,
        "ref": UPSTREAM_REF,
        "upstream_repository": UPSTREAM_REPOSITORY,
        "upstream_commit": snapshot["commit"],
        "synced_at": snapshot["synced_at"],
        "license": "CC-BY-4.0",
        "dicts": catalog_dicts,
    }
    _write_json(out_dir / "catalog.json", catalog)
    templates = ROOT / "sources" / "templates"
    readme = (templates / "README.extra.md").read_text(encoding="utf-8")
    for key, value in (
        ("{{EXTRA_COUNT}}", str(len(catalog_dicts))),
        ("{{DICTS_SNAPSHOT_COMMIT}}", snapshot["commit"]),
        ("{{DICTS_SNAPSHOT_DATE}}", snapshot["synced_at"]),
    ):
        readme = readme.replace(key, value)
    if "{{" in readme or "}}" in readme:
        raise SyncError("extra README 模板仍有未替换占位符")
    (out_dir / "README.md").write_bytes(readme.encode("utf-8"))
    shutil.copyfile(templates / "NOTICE.extra.md", out_dir / "NOTICE.md")
    for name in ("LICENSE", ".gitattributes"):
        shutil.copyfile(ROOT / name, out_dir / name)
    return catalog


def refresh_extra_tree(out_dir: Path, current_dir: Path) -> dict:
    """不访问上游：保留 extra-dicts 现有的七份可选词典，只按当前 source 刷新 BambooPopular 与 catalog。"""
    out_dir = out_dir.resolve()
    current_dir = current_dir.resolve()
    catalog_path = current_dir / "catalog.json"
    if not catalog_path.is_file():
        raise SyncError("缺少 extra-dicts 的 catalog.json")
    try:
        old = json.loads(catalog_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SyncError(f"extra-dicts 的 catalog.json 不是合法 JSON: {exc}")
    if not isinstance(old, dict) or old.get("format") != EXTRA_CATALOG_FORMAT:
        raise SyncError("extra-dicts 的 catalog.json 格式不符")
    items = old.get("dicts")
    if not isinstance(items, list):
        raise SyncError("extra-dicts 的 catalog.json 缺少 dicts 列表")
    extras: List[dict] = []
    for item in items:
        if not isinstance(item, dict):
            raise SyncError("extra-dicts 的 catalog.json 含非对象条目")
        dict_id = item.get("id")
        if dict_id == "BambooPopular":
            continue
        if dict_id not in EXTRA_DICT_IDS:
            raise SyncError(f"extra-dicts 的 catalog.json 含未审核的可选词典: {dict_id!r}")
        extras.append(item)
    if sorted(item["id"] for item in extras) != sorted(EXTRA_DICT_IDS):
        raise SyncError("extra-dicts 的可选词典集合不完整")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SyncError("输出目录必须为空或不存在")
    dict_dir = out_dir / "dicts"
    dict_dir.mkdir(parents=True, exist_ok=True)
    catalog_dicts: List[dict] = []
    for item in extras:
        dict_id = item["id"]
        rel = f"dicts/{dict_id}.dict.yaml"
        if item.get("path") != rel:
            raise SyncError(f"extra-dicts catalog 的 {dict_id} 路径不符: {item.get('path')!r}")
        src = current_dir / rel
        if not src.is_file():
            raise SyncError(f"缺少 extra-dicts 词典文件: {rel}")
        data = src.read_bytes()
        if len(data) != item.get("size") or _sha256(data) != item.get("sha256"):
            raise SyncError(f"可选词典 {dict_id} 的字节与 catalog 不一致")
        (dict_dir / f"{dict_id}.dict.yaml").write_bytes(data)
        catalog_dicts.append(
            {
                "id": dict_id,
                "name": item.get("name") or dict_id,
                "path": rel,
                "size": len(data),
                "sha256": _sha256(data),
            }
        )
    popular_path = build.BAMBOO / "BambooPopular.dict.yaml"
    if not popular_path.is_file():
        raise SyncError("缺少 sources/bamboo/BambooPopular.dict.yaml，无法刷新 extra-dicts")
    popular_data = build.set_dict_version(
        popular_path.read_bytes().decode("utf-8"), "BambooPopular.dict.yaml"
    ).encode("utf-8")
    (dict_dir / "BambooPopular.dict.yaml").write_bytes(popular_data)
    catalog_dicts.append(
        {
            "id": "BambooPopular",
            "name": "搜狗网络新词",
            "path": "dicts/BambooPopular.dict.yaml",
            "size": len(popular_data),
            "sha256": _sha256(popular_data),
        }
    )
    upstream_commit = old.get("upstream_commit")
    synced_at = old.get("synced_at")
    if not isinstance(upstream_commit, str) or not upstream_commit or not isinstance(synced_at, str) or not synced_at:
        raise SyncError("extra-dicts 的 catalog.json 缺少上游提交或同步时间")
    catalog = {
        "format": EXTRA_CATALOG_FORMAT,
        "branch": EXTRA_BRANCH,
        "repository_url": UPSTREAM_URL,
        "ref": UPSTREAM_REF,
        "upstream_repository": UPSTREAM_REPOSITORY,
        "upstream_commit": upstream_commit,
        "synced_at": synced_at,
        "license": "CC-BY-4.0",
        "dicts": catalog_dicts,
    }
    _write_json(out_dir / "catalog.json", catalog)
    templates = ROOT / "sources" / "templates"
    readme = (templates / "README.extra.md").read_text(encoding="utf-8")
    for key, value in (
        ("{{EXTRA_COUNT}}", str(len(catalog_dicts))),
        ("{{DICTS_SNAPSHOT_COMMIT}}", upstream_commit),
        ("{{DICTS_SNAPSHOT_DATE}}", synced_at),
    ):
        readme = readme.replace(key, value)
    if "{{" in readme or "}}" in readme:
        raise SyncError("extra README 模板仍有未替换占位符")
    (out_dir / "README.md").write_bytes(readme.encode("utf-8"))
    shutil.copyfile(templates / "NOTICE.extra.md", out_dir / "NOTICE.md")
    for name in ("LICENSE", ".gitattributes"):
        shutil.copyfile(ROOT / name, out_dir / name)
    return catalog


def apply_cache(
    cache: Path,
    out_dir: Path,
    allow_dirty: bool = False,
    sogou_cache: Optional[Path] = None,
) -> dict:
    cache = cache.resolve()
    out = out_dir.resolve()
    snapshot = load_cache_snapshot(cache)
    lock = build.load_json(build.LOCK_PATH)
    old_snapshot = lock.get("dicts_snapshot")

    changed_builtin = False
    for dict_id in build.BUILTIN_DICT_IDS:
        entry = snapshot["builtin"][dict_id]
        path = build.BASE / "dicts" / f"{dict_id}.dict.yaml"
        data = (cache / "dicts" / f"{dict_id}.dict.yaml").read_bytes()
        if not path.is_file() or _sha256(path.read_bytes()) != entry["sha256"] or path.stat().st_size != entry["size"]:
            changed_builtin = True
        # 即使只算变更标志，也先确认缓存中的字节就是已校验快照对应的字节。
        if _sha256(data) != entry["sha256"] or len(data) != entry["size"]:
            raise SyncError(f"内置词典 {dict_id} 的缓存字节与快照不一致")
    old_extras = old_snapshot.get("extras") if isinstance(old_snapshot, dict) else None
    changed_extra = old_extras != snapshot["extras"]
    sogou = None
    if sogou_cache is not None:
        # 用本次日更后的内置词典作去重基准；只在字节变化时写 source 文件。
        sogou = sync_sogou.apply(Path(sogou_cache), builtin_dir=cache / "dicts", write=True)
    changed_sogou = bool(sogou and sogou["changed"])
    changed = changed_builtin or changed_extra or old_snapshot is None or changed_sogou
    result = {
        "changed": changed,
        "builtin_changed": changed_builtin,
        "extra_changed": changed_extra,
        "sogou_changed": changed_sogou,
        "snapshot_needed": old_snapshot is None,
        "snapshot": snapshot,
    }
    if sogou is not None:
        result["sogou"] = {
            "changed": changed_sogou,
            "path": sogou["path"],
            "size": sogou["size"],
            "sha256": sogou["sha256"],
            "version": sogou["version"],
            "total": sogou["total"],
            "kept": sogou["kept"],
            "removed": sogou["removed"],
        }
    if not changed:
        _prepare_empty_dir(out)
        _write_json(out / "result.json", result)
        print(
            f"上游 {UPSTREAM_REPOSITORY}@{UPSTREAM_REF} {snapshot['commit'][:12]} 的词库内容与当前一致，无变更。"
        )
        return result

    _ensure_clean_source(allow_dirty)
    _prepare_empty_dir(out)
    try:
        # 1) 只覆盖 11 个白名单内置词典。
        if changed_builtin:
            for dict_id in build.BUILTIN_DICT_IDS:
                data = (cache / "dicts" / f"{dict_id}.dict.yaml").read_bytes()
                (build.BASE / "dicts" / f"{dict_id}.dict.yaml").write_bytes(data)
        # 2) 锁文件记录新的数据时点；内置词典变化时重新生成 Pro 参考哈希。
        new_lock = dict(lock)
        new_lock["dicts_snapshot"] = snapshot
        if sogou is not None:
            new_lock["sogou_snapshot"] = {
                "format": sync_sogou.SNAPSHOT_FORMAT,
                "repository": sync_sogou.UPSTREAM_REPOSITORY,
                "ref": sync_sogou.UPSTREAM_REF,
                "source_file": sync_sogou.SOURCE_FILE,
                "version": sogou["version"],
                "source_size": sogou["source_size"],
                "source_sha256": sogou["source_sha256"],
                "path": sogou["path"],
                "size": sogou["size"],
                "sha256": sogou["sha256"],
                "total": sogou["total"],
                "kept": sogou["kept"],
                "removed": sogou["removed"],
                "dedupe_dicts": list(sync_sogou.DEDUPE_DICT_IDS),
            }
        if changed_builtin or "generated_reference" not in lock:
            new_lock["generated_reference"] = regenerate_references(new_lock)
        build.LOCK_PATH.write_bytes(
            (json.dumps(new_lock, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
        # 3) 校验全部规范源；失败会在提交/发布前中止（Actions 工作区是一次性的）。
        _checked_lock, errors = build.check_source()
        if errors:
            raise SyncError("同步后 source 检查失败：" + "；".join(errors[:10]))
        lock = new_lock

        # 4) 构建新的 main 与确定性 zip 到独立输出目录，不触碰当前工作树的 dist。
        main_out = out / "main"
        deploy.prepare_out(main_out)
        info = build.build_main(main_out, lock)
        zip_path = out / f"Bamboo_wanxiang-{info['index']['version']}.zip"
        build.write_zip(main_out, zip_path, info["index"]["version"])
        zip_sha = build.sha256_file(zip_path)
        (out / f"{zip_path.name}.sha256").write_bytes(f"{zip_sha}  {zip_path.name}\n".encode("utf-8"))

        # 5) 生成 extra-dicts 分支根。
        extra_out = out / EXTRA_BRANCH
        catalog = write_extra_tree(extra_out, snapshot, cache)

        result.update(
            {
                "version": info["index"]["version"],
                "main_files": info["files"],
                "manifest_files": len(info["manifest"]["files"]),
                "zip": {"name": zip_path.name, "size": zip_path.stat().st_size, "sha256": zip_sha},
                "extra_branch": EXTRA_BRANCH,
                "extra_count": len(catalog["dicts"]),
            }
        )
        _write_json(out / "result.json", result)
        print(
            f"同步完成：上游 commit {snapshot['commit']}；"
            f"内置词典变化={changed_builtin}，可选词典变化={changed_extra}；"
            f"main {info['files']} 文件；zip {zip_path.stat().st_size} B，SHA-256 {zip_sha}"
        )
        return result
    except Exception:
        # 生成失败时明确要求调用方丢弃临时输出；工作树未提交的源改动需人工恢复。
        raise


def cmd_fetch(args: argparse.Namespace) -> int:
    snapshot = fetch_upstream(Path(args.out))
    print(
        f"fetch 通过：{UPSTREAM_REPOSITORY}@{UPSTREAM_REF} commit {snapshot['commit']}；"
        f"内置 {len(snapshot['builtin'])}，可选 {len(snapshot['extras'])}；缓存 {Path(args.out).resolve()}"
    )
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    result = apply_cache(
        Path(args.cache),
        Path(args.out),
        allow_dirty=args.allow_dirty,
        sogou_cache=Path(args.sogou_cache) if args.sogou_cache else None,
    )
    if not result["changed"]:
        return 0
    return 0


def cmd_refresh_extra(args: argparse.Namespace) -> int:
    catalog = refresh_extra_tree(Path(args.out), Path(args.current))
    print(
        f"refresh-extra 通过：{len(catalog['dicts'])} 项（七份可选词典 + BambooPopular）；"
        f"输出 {Path(args.out).resolve()}"
    )
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bamboo_wanxiang 万象词典数据同步")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="下载并校验上游词典到缓存目录")
    fetch.add_argument("--out", required=True, help="缓存目录；必须为空或不存在")
    fetch.set_defaults(func=cmd_fetch)
    apply = sub.add_parser("apply", help="应用缓存、更新源与锁并生成 main/zip/extra-dicts")
    apply.add_argument("--cache", required=True)
    apply.add_argument("--out", required=True, help="成品目录；必须为空或不存在")
    apply.add_argument("--allow-dirty", action="store_true", help="跳过 source 词典/锁文件的干净检查")
    apply.add_argument("--sogou-cache", help="已校验的 SogouPopularDict 缓存目录；给出时一并更新 BambooPopular")
    apply.set_defaults(func=cmd_apply)
    refresh = sub.add_parser("refresh-extra", help="不访问上游，按当前 source 刷新 extra-dicts 的 BambooPopular 与 catalog")
    refresh.add_argument("--current", required=True, help="当前 extra-dicts 分支导出目录")
    refresh.add_argument("--out", required=True, help="输出目录；必须为空或不存在")
    refresh.set_defaults(func=cmd_refresh_extra)
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SyncError as exc:
        print(f"同步失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
