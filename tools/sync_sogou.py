#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 ASC8384/SogouPopularDict 的累积版生成 BambooIME 网络新词词库。

子命令（只用 Python 3 标准库，不读写任何真实 Rime 用户目录）：

  python tools/sync_sogou.py fetch --out <空目录>
      联网读取上游累积版词库，校验后写入缓存。

  python tools/sync_sogou.py apply --cache <缓存目录>
      校验缓存、按词面剔除与内置全拼词库重复的词条，写出
      sources/bamboo/BambooPopular.dict.yaml；没有变化时不改文件。

加工规则：
* 只取上游累积版的 ``词<TAB>无调全拼`` 两列，保留原顺序，不新增权重列；
* 去重基准是 build.DEDUPE_DICT_IDS 列出的正常全拼内置词库（当日更后的最新版）；
* 简码/T9（abbrev、t9_abbrev）、英文（en）、中英混合（mixed）不参与去重；
* 上游格式或校验失败时中止本次 Sogou 更新，保留上一次的文件。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build

UPSTREAM_REPOSITORY = "ASC8384/SogouPopularDict"
UPSTREAM_REF = "main"
UPSTREAM_URL = f"https://github.com/{UPSTREAM_REPOSITORY}"
RAW_ROOT = f"https://raw.githubusercontent.com/{UPSTREAM_REPOSITORY}/{UPSTREAM_REF}"
SOURCE_FILE = "data/luna_pinyin.sogoupopular.dict.yaml"
SNAPSHOT_FORMAT = "bamboo.sogou-snapshot/1"
OUT_NAME = "BambooPopular"
OUT_REL = "sources/bamboo/BambooPopular.dict.yaml"
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_WORDS = 400000
VERSION_RE = re.compile(r'^version:\s*["\']?([^"\'\s]+)["\']?\s*$')
PINYIN_RE = re.compile(r"^[a-z]+( [a-z]+)*$")
# 参与词面去重的内置词库：只含正常全拼编码。abbrev/t9_abbrev/en/mixed 不参与。
DEDUPE_DICT_IDS = ("cuoyin", "diming", "duoyin", "jichu", "mingren", "yiren")
EXCLUDED_DICT_IDS = ("abbrev", "t9_abbrev", "en", "mixed")
USER_AGENT = "Bamboo_wanxiang-sync-sogou/1.0 (+https://github.com/renwei0416-maker/Bamboo_wanxiang)"


class SogouError(Exception):
    """可直接展示的同步错误。"""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_json(raw: bytes, label: str):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SogouError(f"{label} 不是有效 UTF-8 JSON: {exc}") from exc


def _http_get(url: str, limit: int = MAX_SOURCE_BYTES) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = ""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                length = response.headers.get("Content-Length")
                if length and int(length) > limit:
                    raise SogouError(f"上游文件过大（{length} B）: {url}")
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise SogouError(f"上游文件超过 {limit} B 上限: {url}")
                return data
        except SogouError:
            raise
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read(300).decode("utf-8", "replace")
            except Exception:
                detail = ""
            if exc.code >= 500 and attempt < 2:
                last_error = f"HTTP {exc.code}: {detail}"
            else:
                raise SogouError(f"下载失败 HTTP {exc.code}: {url} {detail}".rstrip()) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
        if attempt < 2:
            import time

            time.sleep(2 * (attempt + 1))
    raise SogouError(f"下载失败（已重试 3 次）: {url}: {last_error}")


def parse_source(raw: bytes) -> Tuple[dict, List[Tuple[str, str]]]:
    """解析并严格校验上游累积版词库；返回 (信息, [(词, 无调全拼), ...])。"""
    if len(raw) > MAX_SOURCE_BYTES:
        raise SogouError(f"上游词库超过 {MAX_SOURCE_BYTES} B 上限")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise SogouError("上游词库带 UTF-8 BOM")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SogouError(f"上游词库不是有效 UTF-8: {exc}") from exc
    if "\r" in text:
        raise SogouError("上游词库含 CR 换行，需人工确认格式")
    lines = text.split("\n")
    try:
        end = lines.index("...")
    except ValueError as exc:
        raise SogouError("上游词库缺少 YAML 结束行 `...`") from exc
    header = lines[:end]
    version = None
    for line in header:
        match = VERSION_RE.match(line)
        if match:
            version = match.group(1)
            break
    if not version:
        raise SogouError("上游词库头缺少 version: 行")
    if not any(line.startswith("name:") for line in header):
        raise SogouError("上游词库头缺少 name: 行")
    entries: List[Tuple[str, str]] = []
    seen = set()
    for offset, line in enumerate(lines[end + 1:]):
        if line == "":
            continue
        if line.startswith("#"):
            raise SogouError(f"上游词库正文第 {offset + 1} 行出现注释行")
        columns = line.split("\t")
        if len(columns) != 2:
            raise SogouError(f"上游词库正文第 {offset + 1} 行不是两列: {line!r}")
        word, pinyin = columns
        if not word or any(ch.isspace() for ch in word):
            raise SogouError(f"上游词库正文第 {offset + 1} 行词面非法: {word!r}")
        if not PINYIN_RE.match(pinyin):
            raise SogouError(f"上游词库正文第 {offset + 1} 行拼音非法: {pinyin!r}")
        if len(pinyin.split(" ")) != len(word):
            raise SogouError(f"上游词库正文第 {offset + 1} 行音节数与字数不一致: {line!r}")
        if word in seen:
            raise SogouError(f"上游词库正文存在重复词面: {word!r}")
        seen.add(word)
        entries.append((word, pinyin))
        if len(entries) > MAX_WORDS:
            raise SogouError(f"上游词库词条数超过 {MAX_WORDS} 上限")
    if not entries:
        raise SogouError("上游词库正文没有词条")
    info = {
        "version": version,
        "size": len(raw),
        "sha256": _sha256(raw),
        "word_count": len(entries),
    }
    return info, entries


def _prepare_empty_dir(path: Path) -> None:
    path = path.resolve()
    if path.exists():
        if not path.is_dir():
            raise SogouError(f"输出路径不是目录: {path}")
        if any(path.iterdir()):
            raise SogouError(f"输出目录非空，拒绝写入: {path}")
    else:
        path.mkdir(parents=True)


def load_cache_snapshot(cache: Path) -> dict:
    cache = cache.resolve()
    snap_path = cache / "snapshot.json"
    if not snap_path.is_file():
        raise SogouError(f"缓存缺少 snapshot.json: {cache}")
    snapshot = _load_json(snap_path.read_bytes(), "snapshot.json")
    if not isinstance(snapshot, dict) or snapshot.get("format") != SNAPSHOT_FORMAT:
        raise SogouError(f"缓存 snapshot.json 的 format 不是 {SNAPSHOT_FORMAT}")
    if snapshot.get("repository") != UPSTREAM_REPOSITORY or snapshot.get("ref") != UPSTREAM_REF:
        raise SogouError("缓存 snapshot.json 的来源/ref 不符合约定")
    if snapshot.get("source_file") != SOURCE_FILE:
        raise SogouError("缓存 snapshot.json 的 source_file 不符合约定")
    source_path = cache / "source.dict.yaml"
    if not source_path.is_file():
        raise SogouError(f"缓存缺少 source.dict.yaml: {cache}")
    raw = source_path.read_bytes()
    info, entries = parse_source(raw)
    if len(raw) != snapshot.get("source_size") or _sha256(raw) != snapshot.get("source_sha256"):
        raise SogouError("缓存 source.dict.yaml 的字节与 snapshot 不一致")
    if info["version"] != snapshot.get("version") or info["word_count"] != snapshot.get("word_count"):
        raise SogouError("缓存 source.dict.yaml 的版本/词数与 snapshot 不一致")
    snapshot["_raw"] = raw
    snapshot["_entries"] = entries
    return snapshot


def fetch(cache: Path) -> dict:
    """下载、校验后写缓存；失败不留下半成品。"""
    cache = cache.resolve()
    _prepare_empty_dir(cache)
    try:
        raw = _http_get(f"{RAW_ROOT}/{SOURCE_FILE}")
        info, _entries = parse_source(raw)
        snapshot = {
            "format": SNAPSHOT_FORMAT,
            "repository": UPSTREAM_REPOSITORY,
            "repository_url": UPSTREAM_URL,
            "ref": UPSTREAM_REF,
            "source_file": SOURCE_FILE,
            "version": info["version"],
            "source_size": info["size"],
            "source_sha256": info["sha256"],
            "word_count": info["word_count"],
            "fetched_at": _utc_now(),
        }
        (cache / "source.dict.yaml").write_bytes(raw)
        (cache / "snapshot.json").write_bytes(
            (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
        load_cache_snapshot(cache)
        return snapshot
    except Exception:
        if cache.is_dir() and not any(cache.iterdir()):
            try:
                cache.rmdir()
            except OSError:
                pass
        raise


def load_builtin_words(builtin_dir: Path) -> Dict[str, set]:
    words: Dict[str, set] = {}
    for dict_id in DEDUPE_DICT_IDS:
        path = builtin_dir / f"{dict_id}.dict.yaml"
        if not path.is_file():
            raise SogouError(f"去重基准缺少内置词库: {path}")
        if dict_id in EXCLUDED_DICT_IDS:
            raise SogouError(f"词库 {dict_id} 不应参与去重")
        text = path.read_bytes().decode("utf-8-sig")
        lines = text.splitlines()
        try:
            end = lines.index("...")
        except ValueError as exc:
            raise SogouError(f"内置词库缺少 YAML 结束行: {path}") from exc
        heads = set()
        for line in lines[end + 1:]:
            if not line or line.startswith("#"):
                continue
            heads.add(line.split("\t")[0])
        words[dict_id] = heads
    return words


def _render(kept: List[Tuple[str, str]], upstream_version: str) -> bytes:
    header = [
        "# Rime dictionary",
        "# encoding: utf-8",
        "#",
        "# BambooIME 网络新词词库（BambooPopular）",
        "#",
        "# 来源：ASC8384/SogouPopularDict（MIT License）的累积版词库",
        "#   https://github.com/ASC8384/SogouPopularDict",
        f"# 上游文件：{SOURCE_FILE}",
        f"# 上游版本：{upstream_version}",
        "# 加工：仅保留 词<TAB>无调全拼 两列并按原顺序输出；按词面删除与内置正常全拼",
        "#   词库（" + "、".join(DEDUPE_DICT_IDS) + "）重复的词条，未改保留词条的词面、拼音与顺序。",
        "#   本文件由 tools/sync_sogou.py 生成；唯一维护位置是 source 分支的 " + OUT_REL + "。",
        "#",
        "---",
        f"name: {OUT_NAME}",
        f'version: "{build.read_version()}"',
        "sort: by_weight",
        "use_preset_vocabulary: true",
        "...",
    ]
    body = [f"{word}\t{pinyin}" for word, pinyin in kept]
    return ("\n".join(header) + "\n" + "\n".join(body) + "\n").encode("utf-8")


def plan(cache: Path, builtin_dir: Optional[Path] = None) -> Tuple[dict, bytes]:
    """校验缓存并生成候选输出字节（不写文件）。"""
    snapshot = load_cache_snapshot(cache)
    builtin_dir = Path(builtin_dir) if builtin_dir is not None else build.BASE / "dicts"
    words = load_builtin_words(builtin_dir)
    dedupe = set()
    for dict_id in DEDUPE_DICT_IDS:
        dedupe |= words[dict_id]
    entries = snapshot["_entries"]
    kept = [(word, pinyin) for word, pinyin in entries if word not in dedupe]
    if not kept:
        raise SogouError("去重后没有剩余词条")
    data = _render(kept, snapshot["version"])
    result = {
        "changed": True,
        "path": OUT_REL,
        "size": len(data),
        "sha256": _sha256(data),
        "total": len(entries),
        "kept": len(kept),
        "removed": len(entries) - len(kept),
        "version": snapshot["version"],
        "source_size": snapshot["source_size"],
        "source_sha256": snapshot["source_sha256"],
        "fetched_at": snapshot.get("fetched_at", ""),
    }
    return result, data


def apply(cache: Path, builtin_dir: Optional[Path] = None, write: bool = True) -> dict:
    """生成 sources/bamboo/BambooPopular.dict.yaml；只在字节变化时写文件。"""
    result, data = plan(cache, builtin_dir)
    target = build.ROOT / OUT_REL
    if not target.parent.is_dir():
        raise SogouError(f"输出目录不存在: {target.parent}")
    old = target.read_bytes() if target.is_file() else None
    result["changed"] = old != data
    if result["changed"] and write:
        target.write_bytes(data)
    return result


def cmd_fetch(args: argparse.Namespace) -> int:
    snapshot = fetch(Path(args.out))
    print(
        f"Sogou fetch 通过：{UPSTREAM_REPOSITORY}@{UPSTREAM_REF} 版本 {snapshot['version']}；"
        f"{snapshot['word_count']} 词，{snapshot['source_size']} B；缓存 {Path(args.out).resolve()}"
    )
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    result = apply(Path(args.cache), write=True)
    state = "已更新" if result["changed"] else "无变化"
    print(
        f"Sogou apply {state}：{result['path']}；总 {result['total']} 词，保留 {result['kept']}，"
        f"去除重复 {result['removed']}；{result['size']} B，SHA-256 {result['sha256']}"
    )
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="BambooIME 网络新词（BambooPopular）同步")
    sub = parser.add_subparsers(dest="command", required=True)
    p_fetch = sub.add_parser("fetch", help="下载并校验上游累积版词库到缓存目录")
    p_fetch.add_argument("--out", required=True, help="缓存目录；必须为空或不存在")
    p_fetch.set_defaults(func=cmd_fetch)
    p_apply = sub.add_parser("apply", help="校验缓存、去重并写出 BambooPopular.dict.yaml")
    p_apply.add_argument("--cache", required=True)
    p_apply.set_defaults(func=cmd_apply)
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SogouError as exc:
        print(f"Sogou 同步失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
