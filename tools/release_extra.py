#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bamboo_wanxiang 扩展词库不可变 Release 发布工具。

三条子命令只依赖 Python 3 标准库，不读写真实 Rime 用户目录：

  python tools/release_extra.py build   --extra-dir <目录> --out <空目录>
      校验 extra-dicts 树（catalog.json 与 7 份词库字节），产出内容寻址的
      词库原文文件、wanxiang-extras.json、许可证与 catalog 副本。

  python tools/release_extra.py check   --extra-dir <目录>
      匿名读取 GitHub 与 CNB 的 latest 清单并与本地内容摘要比较，只读。

  python tools/release_extra.py publish --extra-dir <目录> [--date YYYYMMDD] [--dry-run]
      内容摘要已是任一端 latest 时复用该清单并补齐滞后端；两端均无时以
      新标签创建 Release。未变化的词库资产沿用旧 Release 的不可变 URL。

标签：extra-dYYYYMMDD-<digest 前 12 位>。digest 是 entries 的
id/name/path/size/sha256 按 id 排序后的规范 JSON 的 SHA-256；generated_at、
upstream commit 等元数据不进入 digest，因此仅上游时点变化不触发发布。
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
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import sync_dicts

MANIFEST_NAME = "wanxiang-extras.json"
MANIFEST_FORMAT = "bamboo.wanxiang.extra-manifest/1"
CATALOG_NAME = "catalog.json"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
TAG_RE = re.compile(r"^extra-d(\d{8})-([0-9a-f]{12})$")
MAX_DICT_BYTES = 160 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
USER_AGENT = "Bamboo_wanxiang-extra-release/1.0 (+https://github.com/renwei0416-maker/Bamboo_wanxiang)"
SHANGHAI = timezone(timedelta(hours=8))


class ReleaseError(Exception):
    """可直接展示的发布工具错误。"""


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
            return f"{self.site}/releases/download/{tag}/{name}"
        return f"{self.site}/-/releases/download/{tag}/{name}"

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


# ---------- 内容校验与清单构建 ----------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _utc_stamp(value: str, label: str) -> str:
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError) as exc:
        raise ReleaseError(f"{label} 不是 UTC 时间戳（YYYY-MM-DDTHH:MM:SSZ）: {value!r}") from exc
    return value


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def shanghai_date(now: Optional[datetime] = None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(SHANGHAI).strftime("%Y%m%d")


def resolve_date(value: Optional[str], now: Optional[datetime] = None) -> str:
    if value is None or value == "":
        return shanghai_date(now)
    if not isinstance(value, str) or not re.fullmatch(r"\d{8}", value):
        raise ReleaseError(f"--date 必须是 8 位 YYYYMMDD: {value!r}")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as exc:
        raise ReleaseError(f"--date 不是有效日期: {value!r}") from exc
    return value


def resolve_generated_at(value: Optional[str]) -> str:
    if value is None or value == "":
        return now_stamp()
    return _utc_stamp(value, "--generated-at")


def _load_json_object(raw: bytes, label: str) -> dict:
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"{label} 不是有效 UTF-8 JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise ReleaseError(f"{label} 顶层必须是对象")
    return obj


@dataclass
class SourceExtra:
    entries: List[dict]
    license_id: str
    upstream: dict
    catalog_bytes: bytes
    license_bytes: bytes
    notice_bytes: bytes
    digest: str


def compute_digest(entries: List[dict]) -> str:
    core = [
        {
            "id": entry.get("id"),
            "name": entry.get("name"),
            "path": entry.get("path"),
            "size": entry.get("size"),
            "sha256": entry.get("sha256"),
        }
        for entry in sorted(entries, key=lambda item: str(item.get("id", "")))
    ]
    canonical = json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_hex(canonical.encode("utf-8"))


def make_asset_name(entry: dict) -> str:
    return f"{entry['id']}-{entry['sha256'][:12]}.dict.yaml"


def make_tag(digest: str, date: str) -> str:
    return f"extra-d{date}-{digest[:12]}"


def tag_urls(tag: str, asset: str) -> Dict[str, str]:
    return {key: PLATFORMS[key].asset_url(tag, asset) for key in PLATFORM_ORDER}


def _parse_asset_url(key: str, url: Any) -> Optional[Tuple[str, str]]:
    platform = PLATFORMS[key]
    marker = "/releases/download/" if key == "github" else "/-/releases/download/"
    prefix = platform.site + marker
    if not isinstance(url, str) or not url.startswith(prefix):
        return None
    rest = url[len(prefix):]
    parts = rest.split("/")
    if len(parts) != 2:
        return None
    tag, name = parts
    if not TAG_RE.fullmatch(tag) or not name:
        return None
    return tag, name


def load_extra(extra_dir: Path) -> SourceExtra:
    """读取并逐字节校验 extra-dicts 树；任何字段或字节不一致都中止。"""
    root = Path(extra_dir)
    if not root.is_dir():
        raise ReleaseError(f"extra-dicts 目录不存在: {root}")
    catalog_path = root / CATALOG_NAME
    if not catalog_path.is_file():
        raise ReleaseError(f"extra-dicts 目录缺少 {CATALOG_NAME}: {root}")
    catalog_bytes = catalog_path.read_bytes()
    catalog = _load_json_object(catalog_bytes, CATALOG_NAME)
    if catalog.get("format") != sync_dicts.EXTRA_CATALOG_FORMAT:
        raise ReleaseError(f"{CATALOG_NAME} 的 format 不是 {sync_dicts.EXTRA_CATALOG_FORMAT}")
    license_id = catalog.get("license")
    if not isinstance(license_id, str) or not license_id.strip():
        raise ReleaseError(f"{CATALOG_NAME} 缺少 license")
    upstream_repository = catalog.get("upstream_repository")
    upstream_ref = catalog.get("ref")
    upstream_commit = catalog.get("upstream_commit")
    synced_at = catalog.get("synced_at")
    if not isinstance(upstream_repository, str) or not upstream_repository:
        raise ReleaseError(f"{CATALOG_NAME} 缺少 upstream_repository")
    if not isinstance(upstream_ref, str) or not upstream_ref:
        raise ReleaseError(f"{CATALOG_NAME} 缺少 ref")
    if not isinstance(upstream_commit, str) or not COMMIT_RE.fullmatch(upstream_commit):
        raise ReleaseError(f"{CATALOG_NAME} 的 upstream_commit 不是 40 位小写十六进制")
    if not isinstance(synced_at, str):
        raise ReleaseError(f"{CATALOG_NAME} 缺少 synced_at")
    _utc_stamp(synced_at, f"{CATALOG_NAME} synced_at")

    raw_dicts = catalog.get("dicts")
    expected_ids = list(sync_dicts.EXTRA_DICT_IDS)
    if not isinstance(raw_dicts, list) or len(raw_dicts) != len(expected_ids):
        raise ReleaseError(f"{CATALOG_NAME} 的 dicts 必须恰好包含 {len(expected_ids)} 份白名单词库")
    by_id: Dict[str, dict] = {}
    for item in raw_dicts:
        if not isinstance(item, dict):
            raise ReleaseError(f"{CATALOG_NAME} 的 dicts 含非对象条目")
        dict_id = item.get("id")
        if not isinstance(dict_id, str) or dict_id not in expected_ids or dict_id in by_id:
            raise ReleaseError(f"{CATALOG_NAME} 的 id 非法、重复或不在白名单: {dict_id!r}")
        by_id[dict_id] = item
    missing = [dict_id for dict_id in expected_ids if dict_id not in by_id]
    if missing:
        raise ReleaseError(f"{CATALOG_NAME} 缺少白名单词库: {', '.join(missing)}")

    entries: List[dict] = []
    for dict_id in expected_ids:
        item = by_id[dict_id]
        name = item.get("name")
        path = item.get("path")
        size = item.get("size")
        sha = item.get("sha256")
        expected_path = f"dicts/{dict_id}.dict.yaml"
        if not isinstance(name, str) or not name.strip():
            raise ReleaseError(f"{CATALOG_NAME} 的 {dict_id} 缺少 name")
        if path != expected_path:
            raise ReleaseError(f"{CATALOG_NAME} 的 {dict_id} path 不是 {expected_path}: {path!r}")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0 or size > MAX_DICT_BYTES:
            raise ReleaseError(f"{CATALOG_NAME} 的 {dict_id} size 非法: {size!r}")
        if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
            raise ReleaseError(f"{CATALOG_NAME} 的 {dict_id} sha256 非法")
        data_path = root / "dicts" / f"{dict_id}.dict.yaml"
        if not data_path.is_file():
            raise ReleaseError(f"缺少词库文件: {data_path}")
        data = data_path.read_bytes()
        if len(data) != size:
            raise ReleaseError(f"词库 {dict_id} 字节数与 catalog 不一致: {len(data)} != {size}")
        if sha256_hex(data) != sha:
            raise ReleaseError(f"词库 {dict_id} SHA-256 与 catalog 不一致")
        entries.append(
            {
                "id": dict_id,
                "name": name,
                "path": path,
                "size": size,
                "sha256": sha,
                "data": data,
            }
        )

    license_path = root / "LICENSE"
    notice_path = root / "NOTICE.md"
    if not license_path.is_file():
        raise ReleaseError(f"extra-dicts 目录缺少 LICENSE: {root}")
    if not notice_path.is_file():
        raise ReleaseError(f"extra-dicts 目录缺少 NOTICE.md: {root}")
    return SourceExtra(
        entries=entries,
        license_id=license_id,
        upstream={
            "repository": upstream_repository,
            "ref": upstream_ref,
            "commit": upstream_commit,
            "synced_at": synced_at,
        },
        catalog_bytes=catalog_bytes,
        license_bytes=license_path.read_bytes(),
        notice_bytes=notice_path.read_bytes(),
        digest=compute_digest(entries),
    )


def build_manifest(
    src: SourceExtra,
    tag: str,
    generated_at: str,
    reused: Optional[Dict[str, Dict[str, str]]] = None,
) -> dict:
    """构造清单；reused 以 id -> urls 指定沿用旧 Release 的资产地址。"""
    entries: List[dict] = []
    # 清单 entries 与摘要输入采用同一顺序（id 升序），客户端按文档顺序或排序后计算摘要结果一致。
    for item in sorted(src.entries, key=lambda entry: entry["id"]):
        asset = make_asset_name(item)
        urls: Optional[Dict[str, str]] = None
        if reused and item["id"] in reused:
            candidate = reused[item["id"]]
            if (
                isinstance(candidate, dict)
                and set(candidate.keys()) == set(PLATFORM_ORDER)
                and all(
                    _parse_asset_url(key, candidate.get(key)) is not None
                    and _parse_asset_url(key, candidate.get(key))[1] == asset  # type: ignore[index]
                    for key in PLATFORM_ORDER
                )
            ):
                urls = {key: candidate[key] for key in PLATFORM_ORDER}
        if urls is None:
            urls = tag_urls(tag, asset)
        entries.append(
            {
                "id": item["id"],
                "name": item["name"],
                "path": item["path"],
                "size": item["size"],
                "sha256": item["sha256"],
                "asset": asset,
                "urls": urls,
            }
        )
    manifest = {
        "format": MANIFEST_FORMAT,
        "digest": compute_digest(entries),
        "tag": tag,
        "generated_at": generated_at,
        "license": src.license_id,
        "upstream": dict(src.upstream),
        "entries": entries,
    }
    return manifest


def manifest_to_bytes(manifest: dict) -> bytes:
    return (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def parse_manifest(raw: bytes, label: str = "manifest") -> dict:
    """严格校验清单并重算 digest；任何结构或摘要不符都报错。"""
    obj = _load_json_object(raw, label)
    if obj.get("format") != MANIFEST_FORMAT:
        raise ReleaseError(f"{label} 的 format 不是 {MANIFEST_FORMAT}")
    digest = obj.get("digest")
    if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
        raise ReleaseError(f"{label} 的 digest 非法")
    tag = obj.get("tag")
    match = TAG_RE.fullmatch(tag) if isinstance(tag, str) else None
    if match is None or match.group(2) != digest[:12]:
        raise ReleaseError(f"{label} 的 tag 与 digest 不匹配: {tag!r}")
    try:
        datetime.strptime(match.group(1), "%Y%m%d")
    except ValueError as exc:
        raise ReleaseError(f"{label} 的 tag 日期非法: {tag!r}") from exc
    generated_at = obj.get("generated_at")
    if not isinstance(generated_at, str):
        raise ReleaseError(f"{label} 缺少 generated_at")
    _utc_stamp(generated_at, f"{label} generated_at")
    if not isinstance(obj.get("license"), str) or not obj.get("license"):
        raise ReleaseError(f"{label} 缺少 license")
    upstream = obj.get("upstream")
    if not isinstance(upstream, dict):
        raise ReleaseError(f"{label} 缺少 upstream")
    for field in ("repository", "ref", "commit", "synced_at"):
        if not isinstance(upstream.get(field), str) or not upstream.get(field):
            raise ReleaseError(f"{label} 的 upstream.{field} 非法")
    if not COMMIT_RE.fullmatch(upstream["commit"]):
        raise ReleaseError(f"{label} 的 upstream.commit 非法")
    _utc_stamp(upstream["synced_at"], f"{label} upstream.synced_at")

    entries = obj.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ReleaseError(f"{label} 的 entries 不能为空")
    seen = set()
    allowed_ids = set(sync_dicts.EXTRA_DICT_IDS)
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReleaseError(f"{label} 的 entries 含非对象条目")
        dict_id = entry.get("id")
        if not isinstance(dict_id, str) or dict_id not in allowed_ids or dict_id in seen:
            raise ReleaseError(f"{label} 的条目 id 非法、重复或不在白名单: {dict_id!r}")
        seen.add(dict_id)
        if not isinstance(entry.get("name"), str) or not entry.get("name").strip():
            raise ReleaseError(f"{label} 的 {dict_id} 缺少 name")
        if entry.get("path") != f"dicts/{dict_id}.dict.yaml":
            raise ReleaseError(f"{label} 的 {dict_id} path 非法")
        size = entry.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0 or size > MAX_DICT_BYTES:
            raise ReleaseError(f"{label} 的 {dict_id} size 非法")
        sha = entry.get("sha256")
        if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
            raise ReleaseError(f"{label} 的 {dict_id} sha256 非法")
        asset = entry.get("asset")
        if asset != make_asset_name(entry):
            raise ReleaseError(f"{label} 的 {dict_id} asset 命名非法: {asset!r}")
        urls = entry.get("urls")
        if not isinstance(urls, dict) or set(urls.keys()) != set(PLATFORM_ORDER):
            raise ReleaseError(f"{label} 的 {dict_id} urls 必须同时包含 github 与 cnb")
        for key in PLATFORM_ORDER:
            parsed = _parse_asset_url(key, urls.get(key))
            if parsed is None or parsed[1] != asset:
                raise ReleaseError(f"{label} 的 {dict_id} {key} URL 非法: {urls.get(key)!r}")
    if compute_digest(entries) != digest:
        raise ReleaseError(f"{label} 的 digest 与 entries 重算结果不一致")
    return obj


def _release_files(src: SourceExtra, manifest: dict) -> List[dict]:
    files: List[dict] = []
    for entry in manifest["entries"]:
        data = next(item["data"] for item in src.entries if item["id"] == entry["id"])
        files.append({"name": entry["asset"], "data": data, "kind": "dict"})
    files.extend(
        [
            {"name": "LICENSE", "data": src.license_bytes, "kind": "license"},
            {"name": "NOTICE.md", "data": src.notice_bytes, "kind": "notice"},
            {"name": CATALOG_NAME, "data": src.catalog_bytes, "kind": "catalog"},
            {"name": MANIFEST_NAME, "data": manifest_to_bytes(manifest), "kind": "manifest"},
        ]
    )
    names = [item["name"] for item in files]
    if len(set(names)) != len(names):
        raise ReleaseError("Release 文件重名")
    return files


def _prepare_empty_dir(path: Path) -> None:
    path = path.resolve()
    if path.exists():
        if not path.is_dir():
            raise ReleaseError(f"输出路径不是目录: {path}")
        if any(path.iterdir()):
            raise ReleaseError(f"输出目录非空，拒绝写入: {path}")
    else:
        path.mkdir(parents=True)


def build_extra(
    extra_dir: Path,
    out_dir: Path,
    *,
    date: Optional[str] = None,
    generated_at: Optional[str] = None,
) -> dict:
    """本地构建：写满一个空目录，再按磁盘字节复核清单与词库。"""
    src = load_extra(extra_dir)
    day = resolve_date(date)
    stamp = resolve_generated_at(generated_at)
    tag = make_tag(src.digest, day)
    manifest = build_manifest(src, tag, stamp)
    files = _release_files(src, manifest)
    out = Path(out_dir).resolve()
    _prepare_empty_dir(out)
    for item in files:
        (out / item["name"]).write_bytes(item["data"])
    on_disk = parse_manifest((out / MANIFEST_NAME).read_bytes(), f"{out}/{MANIFEST_NAME}")
    for entry in on_disk["entries"]:
        asset_path = out / entry["asset"]
        if not asset_path.is_file():
            raise ReleaseError(f"构建产物缺少词库资产: {entry['asset']}")
        data = asset_path.read_bytes()
        if len(data) != entry["size"] or sha256_hex(data) != entry["sha256"]:
            raise ReleaseError(f"构建产物与清单不一致: {entry['asset']}")
    for item in files:
        data = (out / item["name"]).read_bytes()
        if data != item["data"]:
            raise ReleaseError(f"构建产物写出后字节不一致: {item['name']}")
    return {
        "tag": tag,
        "digest": src.digest,
        "date": day,
        "generated_at": stamp,
        "manifest": on_disk,
        "out": str(out),
        "files": [
            {"name": item["name"], "size": len(item["data"]), "sha256": sha256_hex(item["data"])}
            for item in files
        ],
    }


# ---------- HTTP 传输 ----------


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


def _absolute(url: str) -> str:
    if isinstance(url, str) and url.startswith("/"):
        return urllib.parse.urljoin("https://api.cnb.cool", url)
    if isinstance(url, str) and url.startswith("https://"):
        return url
    raise ReleaseError(f"上传地址非法: {url!r}")


def _snippet(body: bytes, limit: int = 300) -> str:
    return body[:limit].decode("utf-8", "replace")


@dataclass
class _ReleaseInfo:
    id: Any
    tag: str
    assets: List[dict]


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
        self.tokens = {"github": github_token, "cnb": cnb_token}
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
            except Exception as exc:  # 传输层异常统一转换
                last = f"{type(exc).__name__}: {exc}"
                if attempt < retries:
                    self.sleep(min(2 ** attempt, 8))
                    continue
                raise ReleaseError(f"网络请求失败 {label or method}: {last}") from exc
            if resp.status >= 500 and attempt < retries:
                self.sleep(min(2 ** attempt, 8))
                continue
            return resp
        raise ReleaseError(f"网络请求失败 {label or method}: {last}")

    def _headers(self, key: str, json_body: bool = False) -> Dict[str, str]:
        platform = PLATFORMS[key]
        headers = {"User-Agent": USER_AGENT}
        if key == "github":
            headers["Accept"] = "application/vnd.github+json"
            headers["X-GitHub-Api-Version"] = "2022-11-28"
        else:
            headers["Accept"] = "application/vnd.cnb.api+json"
        token = self.tokens.get(key) or ""
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if json_body:
            headers["Content-Type"] = "application/json"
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
    ) -> HttpResponse:
        if require_token and not (self.tokens.get(key) or ""):
            raise ReleaseError(f"缺少 {PLATFORMS[key].token_env} 环境变量，写 Release 需要该令牌")
        headers = self._headers(key)
        payload = data
        if json_body is not None:
            payload = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif content_type:
            headers["Content-Type"] = content_type
        return self._request(method, url, headers=headers, data=payload, timeout=timeout, retries=retries, label=f"{key} {method}")

    @staticmethod
    def _json(resp: HttpResponse, label: str) -> Any:
        try:
            return json.loads(resp.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ReleaseError(f"{label} 响应不是有效 JSON: {exc}") from exc

    # --- 匿名读取 ---

    def latest_manifest(self, key: str) -> Optional[dict]:
        url = PLATFORMS[key].latest_manifest_url()
        resp = self._request(
            "GET",
            url,
            headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"},
            retries=3,
            label=f"{key} latest manifest",
        )
        if resp.status == 404:
            return None
        if resp.status != 200:
            raise ReleaseError(f"读取 {key} latest 清单失败 HTTP {resp.status}: {_snippet(resp.body)}")
        if len(resp.body) > MAX_MANIFEST_BYTES:
            raise ReleaseError(f"{key} latest 清单超过 {MAX_MANIFEST_BYTES} B")
        return parse_manifest(resp.body, f"{key} latest manifest")

    def fetch_public(self, url: str, label: str, limit: int = MAX_DICT_BYTES, attempts: int = 4) -> bytes:
        last = None
        for attempt in range(attempts):
            resp = self._request("GET", url, headers={"User-Agent": USER_AGENT}, retries=0, label=label)
            last = resp.status
            if resp.status == 200:
                if len(resp.body) > limit:
                    raise ReleaseError(f"{label} 超过 {limit} B: {url}")
                return resp.body
            if resp.status in (403, 404, 502, 503) and attempt < attempts - 1:
                self.sleep(min(1.0 * (attempt + 1), 4.0))
                continue
            break
        raise ReleaseError(f"匿名下载失败 HTTP {last}: {url}")

    def fetch_public_optional(self, url: str, limit: int = MAX_MANIFEST_BYTES, attempts: int = 2) -> Optional[bytes]:
        last = None
        for attempt in range(attempts):
            resp = self._request("GET", url, headers={"User-Agent": USER_AGENT}, retries=0, label="optional fetch")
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
    def _normalize_release(key: str, obj: dict) -> _ReleaseInfo:
        if not isinstance(obj, dict) or obj.get("id") is None:
            raise ReleaseError(f"{key} Release 响应缺少 id")
        assets: List[dict] = []
        for item in obj.get("assets") or []:
            if not isinstance(item, dict):
                continue
            asset = {"name": item.get("name"), "size": item.get("size"), "state": item.get("state")}
            if key == "github":
                digest = item.get("digest")
                if isinstance(digest, str) and digest.startswith("sha256:"):
                    asset["sha256"] = digest[len("sha256:"):]
            else:
                if item.get("hash_algo") == "sha256" and isinstance(item.get("hash_value"), str):
                    asset["sha256"] = item["hash_value"]
            assets.append(asset)
        return _ReleaseInfo(id=obj["id"], tag=str(obj.get("tag_name") or ""), assets=assets)

    def _release_url(self, key: str, tag: str) -> str:
        platform = PLATFORMS[key]
        quoted = urllib.parse.quote(tag, safe="")
        if key == "github":
            return f"{platform.api_root}/releases/tags/{quoted}"
        return f"{platform.api_root}/-/releases/tags/{quoted}"

    def get_release(self, key: str, tag: str) -> Optional[_ReleaseInfo]:
        resp = self._api_call(key, "GET", self._release_url(key, tag), retries=2, require_token=(key == "cnb"))
        if resp.status == 404:
            return None
        if resp.status != 200:
            raise ReleaseError(f"{key} 读取 tag {tag} 的 Release 失败 HTTP {resp.status}: {_snippet(resp.body)}")
        info = self._normalize_release(key, self._json(resp, f"{key} get release"))
        if info.tag and info.tag != tag:
            raise ReleaseError(f"{key} tag {tag} 的 Release 返回了不同 tag: {info.tag}")
        return info

    def create_release(self, key: str, tag: str, *, name: str, body: str, target_commit: str, make_latest: bool = False) -> None:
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
            resp = self._api_call(key, "POST", url, json_body=payload)
        else:
            url = f"{platform.api_root}/-/releases"
            resp = self._api_call(key, "POST", url, json_body=payload)
        if resp.status not in (200, 201):
            raise ReleaseError(f"{key} 创建 tag {tag} 的 Release 失败 HTTP {resp.status}: {_snippet(resp.body)}")

    def set_latest(self, key: str, release_id: Any) -> None:
        platform = PLATFORMS[key]
        rid = urllib.parse.quote(str(release_id), safe="")
        if key == "github":
            url = f"{platform.api_root}/releases/{rid}"
        else:
            url = f"{platform.api_root}/-/releases/{rid}"
        resp = self._api_call(key, "PATCH", url, json_body={"make_latest": "true"})
        if resp.status != 200:
            raise ReleaseError(f"{key} 设置 Release {release_id} 为 latest 失败 HTTP {resp.status}: {_snippet(resp.body)}")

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
            raise ReleaseError(f"GitHub 上传资产 {name} 失败 HTTP {resp.status}: {_snippet(resp.body)}")
        # CNB：先获取上传地址，再 PUT 字节，最后确认（api.cnb.cool swagger）。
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
            raise ReleaseError(f"CNB 申请上传地址失败（{name}）HTTP {resp.status}: {_snippet(resp.body)}")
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
            raise ReleaseError(f"CNB 资产上传 PUT 失败 HTTP {put_resp.status}: {_snippet(put_resp.body)}")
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
            raise ReleaseError(f"CNB 资产确认失败 HTTP {ver_resp.status}: {_snippet(ver_resp.body)}")
        return "created"


# ---------- 发布流程 ----------


def _find_asset(release: _ReleaseInfo, name: str) -> Optional[dict]:
    for asset in release.assets:
        if asset.get("name") == name:
            return asset
    return None


def _check_asset_record(key: str, asset: dict, data: bytes, name: str) -> None:
    state = asset.get("state")
    if state not in (None, "uploaded"):
        raise ReleaseError(f"{key} 资产 {name} 状态为 {state!r}，上传未完成")
    if asset.get("size") != len(data):
        raise ReleaseError(
            f"{key} 已有资产 {name} 大小不一致（现有 {asset.get('size')}，目标 {len(data)}）；不覆盖已有资产"
        )
    known = asset.get("sha256")
    if isinstance(known, str) and known and known != sha256_hex(data):
        raise ReleaseError(f"{key} 已有资产 {name} SHA-256 不一致；不覆盖已有资产")


def _ensure_release(
    client: ReleaseClient,
    key: str,
    tag: str,
    target_commit: str,
    manifest: Optional[dict],
    log: Callable[[str], None],
) -> _ReleaseInfo:
    info = client.get_release(key, tag)
    if info is not None:
        return info
    if manifest is not None:
        name = f"万象扩展词库 {tag}"
        body = _release_body(manifest)
    else:
        name = f"万象扩展词库历史资产 {tag}"
        body = _legacy_body(tag)
    try:
        client.create_release(key, tag, name=name, body=body, target_commit=target_commit, make_latest=False)
    except ReleaseError:
        info = client.get_release(key, tag)
        if info is None:
            raise
        return info
    info = client.get_release(key, tag)
    if info is None:
        raise ReleaseError(f"{key} 上 tag {tag} 的 Release 创建后无法读取")
    log(f"[{key}] 创建 Release {tag}")
    return info


def _ensure_asset(
    client: ReleaseClient,
    key: str,
    release: _ReleaseInfo,
    tag: str,
    name: str,
    data: bytes,
    log: Callable[[str], None],
    limit: int = MAX_DICT_BYTES,
) -> str:
    """保证 Release 中存在该资产且字节一致；返回 created 或 present。"""
    target_sha = sha256_hex(data)
    existing = _find_asset(release, name)
    if existing is not None:
        _check_asset_record(key, existing, data, name)
        if existing.get("sha256") == target_sha:
            return "present"
        body = client.fetch_public(PLATFORMS[key].asset_url(tag, name), f"{key} 已有资产 {name}", limit=limit)
        if len(body) != len(data) or sha256_hex(body) != target_sha:
            raise ReleaseError(f"{key} 已有资产 {name} 的字节与目标不一致；不覆盖已有资产")
        return "present"
    client.upload_asset(key, release.id, name, data)
    log(f"[{key}] 上传资产 {name} → {tag}")
    refreshed = client.get_release(key, tag)
    if refreshed is None:
        raise ReleaseError(f"{key} 资产上传后无法读取 Release {tag}")
    release.assets = refreshed.assets
    record = _find_asset(release, name)
    if record is None:
        raise ReleaseError(f"{key} 资产 {name} 上传后在 Release {tag} 中不可见")
    _check_asset_record(key, record, data, name)
    if record.get("sha256") == target_sha:
        return "created"
    body = client.fetch_public(PLATFORMS[key].asset_url(tag, name), f"{key} 新资产 {name}", limit=limit)
    if len(body) != len(data) or sha256_hex(body) != target_sha:
        raise ReleaseError(f"{key} 资产 {name} 公开读回校验失败（tag {tag}）")
    return "created"


def _asset_tag(key: str, entry: dict) -> str:
    urls = entry.get("urls") or {}
    parsed = _parse_asset_url(key, urls.get(key))
    if parsed is None or parsed[1] != entry.get("asset"):
        raise ReleaseError(f"清单条目 {entry.get('id')} 的 {key} URL 非法: {urls.get(key)!r}")
    return parsed[0]


def _release_body(manifest: dict) -> str:
    upstream = manifest.get("upstream", {})
    lines = [
        f"## 万象扩展词库 {manifest['tag']}",
        "",
        f"- 内容摘要（SHA-256）：`{manifest['digest']}`",
        f"- 上游数据：`{upstream.get('repository', '')}@{upstream.get('ref', '')}`，commit `{upstream.get('commit', '')}`",
        f"- 许可：{manifest.get('license', '')}（随附 LICENSE 与 NOTICE.md）",
        f"- 客户端清单：`{MANIFEST_NAME}`",
        "",
        "本 Release 由 `.github/workflows/release-extra.yml` 在内容摘要变化时创建；同一标签下的资产不覆盖。"
        "清单条目记录各词库的字节数、SHA-256 与 GitHub、CNB 双端下载 URL。",
        "",
        "| 词库 | 文件 | 字节数 | SHA-256 前 12 位 |",
        "| --- | --- | ---: | --- |",
    ]
    for entry in manifest["entries"]:
        name = str(entry["name"]).replace("|", "\\|")
        lines.append(f"| {name} | `{entry['asset']}` | {entry['size']} | `{entry['sha256'][:12]}` |")
    return "\n".join(lines) + "\n"


def _legacy_body(tag: str) -> str:
    return (
        f"## 万象扩展词库（历史资产） {tag}\n\n"
        "本 Release 提供清单引用的历史词库资产；最新清单见 Releases 的 latest 地址。\n"
    )


def _publish_manifest_to_platform(
    client: ReleaseClient,
    key: str,
    src: SourceExtra,
    manifest: dict,
    target_commit: str,
    log: Callable[[str], None],
    other_key: Optional[str] = None,
) -> dict:
    tag = manifest["tag"]
    rel = _ensure_release(client, key, tag, target_commit, manifest=manifest, log=log)
    # 同 tag 的已有 Release 若带清单，其字节必须与本次完全一致；否则在任何上传前中止。
    existing_manifest = _find_asset(rel, MANIFEST_NAME)
    if existing_manifest is not None:
        expected = manifest_to_bytes(manifest)
        state = existing_manifest.get("state")
        if state not in (None, "uploaded"):
            raise ReleaseError(f"{key} 的 Release {tag} 已有清单状态为 {state!r}，拒绝写入")
        known = existing_manifest.get("sha256")
        if existing_manifest.get("size") != len(expected) or (
            isinstance(known, str) and known and known != sha256_hex(expected)
        ):
            raise ReleaseError(f"{key} 的 Release {tag} 已有不同内容的清单；拒绝写入或覆盖")
        if not (isinstance(known, str) and known):
            body = client.fetch_public(PLATFORMS[key].manifest_url(tag), f"{key} 已有清单 {tag}", limit=MAX_MANIFEST_BYTES)
            if body != expected:
                raise ReleaseError(f"{key} 的 Release {tag} 已有不同字节的清单；拒绝覆盖")
    local = {item["id"]: item for item in src.entries}
    releases: Dict[str, _ReleaseInfo] = {tag: rel}
    uploaded: List[str] = []
    present: List[str] = []
    old_tags: List[str] = []
    for entry in manifest["entries"]:
        item = local.get(entry.get("id"))
        if item is None or item["sha256"] != entry.get("sha256") or item["size"] != entry.get("size"):
            raise ReleaseError(f"清单条目 {entry.get('id')} 与本地词库字节不一致，无法发布")
        asset_tag = _asset_tag(key, entry)
        if asset_tag == tag:
            target = rel
        else:
            target = releases.get(asset_tag)
            if target is None:
                target = _ensure_release(client, key, asset_tag, target_commit, manifest=None, log=log)
                releases[asset_tag] = target
            if asset_tag not in old_tags:
                old_tags.append(asset_tag)
        outcome = _ensure_asset(client, key, target, asset_tag, entry["asset"], item["data"], log)
        (uploaded if outcome == "created" else present).append(entry["asset"])

    # 滞后端补齐旧标签时，顺带从健康端复制该标签的清单资产（可得时）。
    for old_tag in old_tags:
        old_rel = releases[old_tag]
        if _find_asset(old_rel, MANIFEST_NAME) is not None or other_key is None:
            continue
        try:
            old_manifest = client.fetch_public_optional(PLATFORMS[other_key].manifest_url(old_tag))
        except ReleaseError:
            old_manifest = None
        if old_manifest is None:
            continue
        parse_manifest(old_manifest, f"{other_key} {old_tag} manifest")
        if _ensure_asset(client, key, old_rel, old_tag, MANIFEST_NAME, old_manifest, log, limit=MAX_MANIFEST_BYTES) == "created":
            uploaded.append(f"{old_tag}/{MANIFEST_NAME}")

    refreshed = client.get_release(key, tag)
    if refreshed is None:
        raise ReleaseError(f"{key} 发布过程中 Release {tag} 消失")
    # 每个新 Release 同时携带许可证、署名与 catalog 副本。
    for extra_name, extra_data in (
        ("LICENSE", src.license_bytes),
        ("NOTICE.md", src.notice_bytes),
        (CATALOG_NAME, src.catalog_bytes),
    ):
        outcome = _ensure_asset(client, key, refreshed, tag, extra_name, extra_data, log, limit=MAX_DICT_BYTES)
        (uploaded if outcome == "created" else present).append(extra_name)
    refreshed = client.get_release(key, tag)
    if refreshed is None:
        raise ReleaseError(f"{key} 发布过程中 Release {tag} 消失")
    outcome = _ensure_asset(client, key, refreshed, tag, MANIFEST_NAME, manifest_to_bytes(manifest), log, limit=MAX_MANIFEST_BYTES)
    (uploaded if outcome == "created" else present).append(MANIFEST_NAME)
    client.set_latest(key, refreshed.id)
    log(f"[{key}] tag {tag} 已设为 latest（上传 {len(uploaded)} 项，已存在 {len(present)} 项）")
    return {
        "action": "publish",
        "tag": tag,
        "release_id": refreshed.id,
        "uploaded": uploaded,
        "present": present,
        "materialized_tags": old_tags,
        "latest": True,
    }


def _same_content(a: dict, b: dict) -> bool:
    return all(a.get(field) == b.get(field) for field in ("id", "name", "path", "size", "sha256"))


def _select_reused(src: SourceExtra, old_manifest: Optional[dict]) -> Dict[str, Dict[str, str]]:
    if old_manifest is None:
        return {}
    previous = {entry.get("id"): entry for entry in old_manifest["entries"]}
    reused: Dict[str, Dict[str, str]] = {}
    for item in src.entries:
        old = previous.get(item["id"])
        if old is None or not _same_content(item, old):
            continue
        urls = old.get("urls")
        asset = make_asset_name(item)
        if not isinstance(urls, dict) or set(urls.keys()) != set(PLATFORM_ORDER):
            continue
        parsed = {key: _parse_asset_url(key, urls.get(key)) for key in PLATFORM_ORDER}
        if all(parsed[key] is not None and parsed[key][1] == asset for key in PLATFORM_ORDER):
            reused[item["id"]] = {key: urls[key] for key in PLATFORM_ORDER}
    return reused


def _default_target_commit(extra_dir: Path) -> str:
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


def _verify_latest(client: ReleaseClient, key: str, digest: str, attempts: int = 4) -> dict:
    last: Optional[str] = None
    for attempt in range(attempts):
        manifest = client.latest_manifest(key)
        last = manifest["digest"] if manifest else None
        if last == digest:
            return manifest  # type: ignore[return-value]
        if attempt < attempts - 1:
            client.sleep(min(2.0 * (attempt + 1), 6.0))
    raise ReleaseError(f"发布后 {key} latest 清单摘要为 {str(last)[:12]}，不是 {digest[:12]}；需要重跑发布补齐")


def publish_extra(
    extra_dir: Path,
    *,
    date: Optional[str] = None,
    generated_at: Optional[str] = None,
    target_commit: Optional[str] = None,
    dry_run: bool = False,
    client: Optional[ReleaseClient] = None,
    log: Callable[[str], None] = print,
) -> dict:
    """按内容摘要发布：双端已一致时不写；单端滞后时补齐；均无时新建。"""
    src = load_extra(Path(extra_dir))
    day = resolve_date(date)
    stamp = resolve_generated_at(generated_at)
    tag = make_tag(src.digest, day)
    client = client or ReleaseClient()
    latest = {key: client.latest_manifest(key) for key in PLATFORM_ORDER}
    current = {key: latest[key] is not None and latest[key]["digest"] == src.digest for key in PLATFORM_ORDER}
    report: Dict[str, Any] = {
        "digest": src.digest,
        "tag": tag,
        "date": day,
        "state": "unchanged",
        "platforms": {},
        "entries": [item["id"] for item in src.entries],
    }

    if all(current.values()):
        report["tag"] = latest["github"]["tag"]
        report["manifest"] = latest["github"]
        log(f"内容摘要 {src.digest[:12]} 已是双端 latest（tag {report['tag']}），不发布")
        return report

    if target_commit is not None and not COMMIT_RE.fullmatch(target_commit):
        raise ReleaseError("--target-commit 必须是 40 位小写十六进制提交哈希")

    if any(current.values()):
        healthy_key = next(key for key in PLATFORM_ORDER if current[key])
        manifest = latest[healthy_key]
        assert manifest is not None
        target_tag = manifest["tag"]
        lagging = [key for key in PLATFORM_ORDER if not current[key]]
        if dry_run:
            report.update(
                {
                    "state": "would-repair",
                    "tag": target_tag,
                    "manifest": manifest,
                    "platforms": {key: {"action": "repair", "source": healthy_key} for key in lagging},
                }
            )
            log(f"dry-run：{','.join(lagging)} 的 latest 滞后于 {healthy_key}，将补齐 tag {target_tag} 的清单与资产")
            return report
        commit = target_commit or _default_target_commit(Path(extra_dir))
        for key in lagging:
            report["platforms"][key] = _publish_manifest_to_platform(
                client, key, src, manifest, commit, log, other_key=healthy_key
            )
        report.update({"state": "repaired", "tag": target_tag, "manifest": manifest})
        log(f"已把 {healthy_key} 的 tag {target_tag} 清单补齐到 {','.join(lagging)}")
    else:
        old: Optional[dict] = None
        if latest["github"] is not None and latest["cnb"] is not None:
            if latest["github"]["tag"] == latest["cnb"]["tag"] and latest["github"]["digest"] == latest["cnb"]["digest"]:
                old = latest["github"]
        reused = _select_reused(src, old)
        manifest = build_manifest(src, tag, stamp, reused)
        mode = "delta" if old is not None else ("full" if not any(latest.values()) else "full-resync")
        new_tag_assets = [entry["asset"] for entry in manifest["entries"] if _asset_tag("github", entry) == tag]
        if dry_run:
            report.update(
                {
                    "state": "would-publish",
                    "mode": mode,
                    "manifest": manifest,
                    "reused_ids": sorted(reused),
                    "upload_assets": new_tag_assets,
                    "platforms": {key: {"action": "create", "tag": tag} for key in PLATFORM_ORDER},
                }
            )
            log(
                f"dry-run：模式 {mode}，将创建 tag {tag}，上传新标签资产 {new_tag_assets}，"
                f"沿用旧地址 {sorted(reused)}"
            )
            return report
        commit = target_commit or _default_target_commit(Path(extra_dir))
        for key in PLATFORM_ORDER:
            other_key = "cnb" if key == "github" else "github"
            report["platforms"][key] = _publish_manifest_to_platform(
                client, key, src, manifest, commit, log, other_key=other_key
            )
        report.update(
            {
                "state": "published",
                "mode": mode,
                "tag": tag,
                "manifest": manifest,
                "reused_ids": sorted(reused),
            }
        )
        log(f"已发布 tag {tag}（模式 {mode}，沿用旧地址 {sorted(reused)}）")

    for key in PLATFORM_ORDER:
        _verify_latest(client, key, src.digest)
    log(f"发布完成：tag {report['tag']}，digest {src.digest[:12]}，双端 latest 已匿名核验")
    return report


def check_extra(extra_dir: Path, *, client: Optional[ReleaseClient] = None, log: Callable[[str], None] = print) -> dict:
    """匿名读取双端 latest 清单并与本地内容摘要比较。"""
    src = load_extra(Path(extra_dir))
    client = client or ReleaseClient()
    report: Dict[str, Any] = {"digest": src.digest, "platforms": {}}
    for key in PLATFORM_ORDER:
        manifest = client.latest_manifest(key)
        item = {
            "tag": manifest["tag"] if manifest else None,
            "digest": manifest["digest"] if manifest else None,
            "generated_at": manifest["generated_at"] if manifest else None,
            "match": bool(manifest and manifest["digest"] == src.digest),
        }
        report["platforms"][key] = item
        if manifest is None:
            log(f"[{key}] latest 清单不存在（HTTP 404）")
        else:
            log(
                f"[{key}] latest tag={manifest['tag']} digest={manifest['digest'][:12]} "
                f"generated_at={manifest['generated_at']} 与本地一致={item['match']}"
            )
    report["match"] = all(item["match"] for item in report["platforms"].values())
    log(f"本地内容摘要 {src.digest[:12]}；双端 latest 均一致={report['match']}")
    return report


# ---------- CLI ----------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Bamboo_wanxiang 扩展词库不可变 Release 工具")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="在空目录构建清单与词库资产（离线）")
    build.add_argument("--extra-dir", default="extra-dicts", help="extra-dicts 分支工作树根目录（含 catalog.json）")
    build.add_argument("--out", required=True, help="输出目录；必须为空或不存在")
    build.add_argument("--date", help="标签日期 YYYYMMDD（Asia/Shanghai）；默认当天")
    build.add_argument("--generated-at", help="manifest.generated_at（UTC 时间戳；测试与复现用）")

    check = sub.add_parser("check", help="匿名读取双端 latest 清单并与本地内容比较")
    check.add_argument("--extra-dir", default="extra-dicts", help="extra-dicts 分支工作树根目录（含 catalog.json）")

    publish = sub.add_parser("publish", help="按内容摘要发布或补齐双端 Release")
    publish.add_argument("--extra-dir", default="extra-dicts", help="extra-dicts 分支工作树根目录（含 catalog.json）")
    publish.add_argument("--date", help="标签日期 YYYYMMDD（Asia/Shanghai）；默认当天")
    publish.add_argument("--generated-at", help="manifest.generated_at（UTC 时间戳；测试与复现用）")
    publish.add_argument("--target-commit", help="Release 指向的 extra-dicts 提交哈希（40 位小写十六进制）；默认取 extra-dir 的 HEAD")
    publish.add_argument("--dry-run", action="store_true", help="只读取最新清单并打印计划，不写 Releases")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "build":
            info = build_extra(Path(args.extra_dir), Path(args.out), date=args.date, generated_at=args.generated_at)
            print(f"tag {info['tag']} | digest {info['digest']} | 输出 {info['out']}")
            for item in info["files"]:
                print(f"  {item['name']}  {item['size']} B  sha256={item['sha256']}")
            return 0
        if args.command == "check":
            report = check_extra(Path(args.extra_dir))
            return 0 if report["match"] else 1
        info = publish_extra(
            Path(args.extra_dir),
            date=args.date,
            generated_at=args.generated_at,
            target_commit=args.target_commit,
            dry_run=args.dry_run,
        )
        print(f"state={info['state']} tag={info['tag']} digest={info['digest']}")
        for key, item in info["platforms"].items():
            print(f"  {key}: {item}")
        return 0
    except ReleaseError as exc:
        print(f"发布工具失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
