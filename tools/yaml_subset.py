#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bamboo_wanxiang 自有小型 YAML 文件格式的读写器。

只处理本仓库的规范文件：
  * sources/auxiliary/index.yaml      （bamboo-aux-index/1）
  * sources/auxiliary/codes/<aux>.yaml（bamboo-aux-codes/2）
  * main 根目录 index.yaml            （bamboo.wanxiang.index/1）

这不是通用 YAML 解析器。值为标量、标量流式列表 [a, b] 或双引号字符串；
块映射只有一层。这样 source 分支可以保持纯 YAML、可读、可 diff，而读取
main 的部署器不需要在用户的机器上安装 PyYAML。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

INDEX_FORMAT = "bamboo-aux-index/1"
CODES_FORMAT = "bamboo-aux-codes/2"
SCHEME_INDEX_FORMAT = "bamboo.wanxiang.index/1"

_SCHEME_SCALAR_KEYS = (
    "format",
    "name",
    "version",
    "wanxiang_version",
    "upstream_ref",
    "upstream_commit",
    "upstream_url",
    "pro_overlay_dir",
    "aux_chaifen_target",
    "aux_inject_separator",
)
_SCHEME_LIST_KEYS = (
    "deploy_targets",
    "common_files",
    "base_only_files",
    "pro_overlay_files",
    "pro_generated_dicts",
    "auxiliary",
)
_SCHEME_MAP_LIST_KEYS = ("deploy_targets", "pro_generated_dicts", "auxiliary")
_SCHEME_LIST_FIELDS = {
    "deploy_targets": ("id", "kind", "title", "default"),
    "pro_generated_dicts": ("source", "target"),
    "auxiliary": ("aux", "name", "title", "source_column", "codes", "chaifen"),
}

# YAML plain scalar 不能以这些字符开头，或包含 ": " / " #"。生成器只写这类
# 键（实际全部是汉字），读取器拒绝其他键，避免把有歧义的 YAML 当规范源。
_PLAIN_FORBIDDEN_START = set("-?:,[]{}#&*!|>'\"%@`")


def _plain_key_ok(text: str) -> bool:
    return (
        bool(text)
        and text == text.strip()
        and text[0] not in _PLAIN_FORBIDDEN_START
        and ": " not in text
        and " #" not in text
        and "\t" not in text
        and "\n" not in text
        and "\r" not in text
    )


def _scalar(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    if text[0] == '"':
        value, end = json.JSONDecoder().raw_decode(text)
        if not isinstance(value, str) or text[end:].strip():
            raise ValueError(f"无法解析双引号标量: {text!r}")
        return value
    if text[0] == "'":
        if len(text) < 2 or text[-1] != "'":
            raise ValueError(f"无法解析单引号标量: {text!r}")
        return text[1:-1].replace("''", "'")
    return text


def _flow_list(text: str) -> list[str]:
    text = text.strip()
    if not (text.startswith("[") and text.endswith("]")):
        raise ValueError(f"期望流式列表 [..]，得到: {text!r}")
    inner = text[1:-1].strip()
    if not inner:
        return []
    return [_scalar(part) for part in inner.split(",")]


def _split_line(line: str) -> tuple[str, str]:
    if ":" not in line:
        raise ValueError(f"期望 key: value，得到: {line!r}")
    key, value = line.split(":", 1)
    return _scalar(key), value.strip()


def load_index(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    data: dict[str, Any] = {"format": None, "variants": []}
    in_variants = False
    current: dict[str, str] | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith("variants:"):
            in_variants = True
            continue
        if not in_variants:
            key, value = _split_line(raw)
            data[key] = _scalar(value)
            continue
        if raw.startswith("  - "):
            current = {}
            data["variants"].append(current)
            key, value = _split_line(raw[4:])
            current[key] = _scalar(value)
        elif raw.startswith("    ") and current is not None:
            key, value = _split_line(raw[4:])
            current[key] = _scalar(value)
        else:
            raise ValueError(f"{path}: 无法解析 index 行: {raw!r}")
    if data["format"] != INDEX_FORMAT:
        raise ValueError(f"{path}: format 不是 {INDEX_FORMAT}")
    ids = [item.get("id") for item in data["variants"]]
    if len(ids) != len(set(ids)) or any(not x for x in ids):
        raise ValueError(f"{path}: id 缺失或重复")
    for item in data["variants"]:
        for key in ("id", "aux", "name", "title", "codes", "chaifen", "source_column"):
            if not item.get(key):
                raise ValueError(f"{path}: variant 缺少 {key}: {item}")
    return data


def dump_index(data: dict[str, Any]) -> str:
    if data.get("format") != INDEX_FORMAT:
        raise ValueError("index format 错误")
    lines = ["# 由 tools/migrate_aux.py 从上游 v18.4.3 aux_code.csv 迁移；手改后请重跑 build.py check-source。"]
    for key, value in data.items():
        if key in ("format", "variants"):
            continue
        lines.append(f"{key}: {_scalar(str(value))}")
    lines.append(f"format: {INDEX_FORMAT}")
    lines.append("variants:")
    for item in data["variants"]:
        lines.append(f"  - id: {_scalar(str(item['id']))}")
        for key in ("aux", "name", "title", "codes", "chaifen", "source_column"):
            value = str(item[key])
            # 双引号标量对冒号、空格等总是安全的；中文维持原样。
            lines.append(f"    {key}: {json.dumps(value, ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def load_codes(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    data: dict[str, Any] = {"entries": {}}
    in_entries = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw == "entries:":
            in_entries = True
            continue
        if not in_entries:
            key, value = _split_line(raw)
            data[key] = _scalar(value)
            continue
        if not raw.startswith("  "):
            raise ValueError(f"{path}: entries 行缩进错误: {raw!r}")
        rest = raw[2:]
        if rest.startswith('"'):
            # 兼容旧版双引号键（format 升级前）；新生成物使用不带引号的汉字键。
            key, end = json.JSONDecoder().raw_decode(rest)
            if not isinstance(key, str) or rest[end : end + 2] != ": ":
                raise ValueError(f"{path}: entries 行格式错误: {raw!r}")
            codes = _flow_list(rest[end + 2 :])
        else:
            if ": " not in rest:
                raise ValueError(f"{path}: entries 行格式错误: {raw!r}")
            key, value = rest.split(": ", 1)
            if not _plain_key_ok(key):
                raise ValueError(f"{path}: entries 的键不是安全的 YAML 纯量: {key!r}")
            codes = _flow_list(value)
        if not codes or any(not re.fullmatch(r"[a-z]+", code) for code in codes):
            raise ValueError(f"{path}: {key!r} 的辅助码不是非空小写字母列表: {codes!r}")
        if key in data["entries"]:
            raise ValueError(f"{path}: entries 重复键 {key!r}")
        data["entries"][key] = codes
    if data.get("format") != CODES_FORMAT:
        raise ValueError(f"{path}: format 不是 {CODES_FORMAT}")
    for key in ("aux", "name", "source_column"):
        if not data.get(key):
            raise ValueError(f"{path}: 缺少 {key}")
    return data


def dump_codes(data: dict[str, Any]) -> str:
    if data.get("format") != CODES_FORMAT:
        raise ValueError("codes format 错误")
    lines = [
        "# Bamboo_wanxiang 辅助码规范源。源：上游 rime-wanxiang v18.4.3 custom/aux_code.csv。",
        "# 每项是“一个读法码”的列表；词库注入时以 ; 连接，逗号只用于表示多个候选读法。",
        f"format: {CODES_FORMAT}",
    ]
    for key in ("aux", "name", "source_column"):
        lines.append(f"{key}: {json.dumps(str(data[key]), ensure_ascii=False)}")
    lines.append("entries:")
    for han, codes in data["entries"].items():
        if not _plain_key_ok(han):
            raise ValueError(f"辅助码键无法安全写成不带引号的 YAML 纯量: {han!r}")
        lines.append(f"  {han}: [{', '.join(codes)}]")
    return "\n".join(lines) + "\n"


def load_scheme_index(path: str | Path) -> dict[str, Any]:
    """读取 main 根目录的 bamboo.wanxiang.index/1。

    顶层只有标量；固定六个块列表，其中三个是：首行映射项 + 四个空格缩进字段。
    不支持的写法直接报错，避免把无关 YAML 特性带入部署器。
    """
    path = Path(path)
    data: dict[str, Any] = {}
    section: str | None = None
    current: dict[str, str] | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            key, value = _split_line(raw)
            if key in _SCHEME_LIST_KEYS:
                if value:
                    raise ValueError(f"{path}: {key} 必须是块列表，不能写在同一行")
                data[key] = []
                section = key
                current = None
            else:
                if not value:
                    raise ValueError(f"{path}: 顶层 {key} 缺少标量值")
                data[key] = _scalar(value)
                section = None
                current = None
            continue
        if section is None:
            raise ValueError(f"{path}: 缩进行不在任何列表中: {raw!r}")
        if indent == 2 and raw.startswith("  - "):
            rest = raw[4:]
            if section in _SCHEME_MAP_LIST_KEYS:
                key, value = _split_line(rest)
                if not value:
                    raise ValueError(f"{path}: {section} 项首字段为空: {raw!r}")
                current = {key: _scalar(value)}
                data[section].append(current)
            else:
                if not rest.strip():
                    raise ValueError(f"{path}: 空列表项: {raw!r}")
                data[section].append(_scalar(rest))
                current = None
            continue
        if indent == 4 and current is not None:
            key, value = _split_line(raw[4:])
            if key in current:
                raise ValueError(f"{path}: {section} 项重复字段 {key!r}")
            if not value:
                raise ValueError(f"{path}: {section} 的 {key} 缺少值")
            current[key] = _scalar(value)
            continue
        raise ValueError(f"{path}: 无法解析 scheme index 行: {raw!r}")

    if data.get("format") != SCHEME_INDEX_FORMAT:
        raise ValueError(f"{path}: format 不是 {SCHEME_INDEX_FORMAT}")
    for key in _SCHEME_SCALAR_KEYS:
        if not data.get(key):
            raise ValueError(f"{path}: 缺少顶层标量 {key}")
    for key in _SCHEME_LIST_KEYS:
        if not isinstance(data.get(key), list):
            raise ValueError(f"{path}: 缺少列表 {key}")
    for section in _SCHEME_MAP_LIST_KEYS:
        fields = _SCHEME_LIST_FIELDS[section]
        for item in data[section]:
            for field in fields:
                if not item.get(field):
                    raise ValueError(f"{path}: {section} 项缺少字段 {field}: {item!r}")

    target_ids = [item["id"] for item in data["deploy_targets"]]
    if len(target_ids) != len(set(target_ids)):
        raise ValueError(f"{path}: deploy_targets.id 重复")
    aux_ids = [item["aux"] for item in data["auxiliary"]]
    if len(aux_ids) != len(set(aux_ids)):
        raise ValueError(f"{path}: auxiliary.aux 重复")
    for key in ("common_files", "base_only_files", "pro_overlay_files"):
        if any(not isinstance(item, str) or not item for item in data[key]):
            raise ValueError(f"{path}: {key} 只能包含非空字符串")
    return data


def dump_scheme_index(data: dict[str, Any]) -> str:
    if data.get("format") != SCHEME_INDEX_FORMAT:
        raise ValueError("scheme index format 错误")
    lines = [
        "# Bamboo_wanxiang 方案索引（main）。定义可部署目标、共用文件与辅助码资源位置。",
        "# 由 tools/build.py 生成；请勿手工修改 main 分支文件。",
    ]
    for key in _SCHEME_SCALAR_KEYS:
        if key not in data:
            raise ValueError(f"scheme index 缺少 {key}")
        lines.append(f"{key}: {json.dumps(str(data[key]), ensure_ascii=False)}")
    for key in _SCHEME_LIST_KEYS:
        if key not in data:
            raise ValueError(f"scheme index 缺少列表 {key}")
        lines.append(f"{key}:")
        for item in data[key]:
            if isinstance(item, dict):
                fields = _SCHEME_LIST_FIELDS[key]
                for field in fields:
                    if not item.get(field):
                        raise ValueError(f"{key} 项缺少字段 {field}")
                first = fields[0]
                lines.append(f"  - {first}: {json.dumps(str(item[first]), ensure_ascii=False)}")
                for field in fields[1:]:
                    lines.append(f"    {field}: {json.dumps(str(item[field]), ensure_ascii=False)}")
            else:
                if not isinstance(item, str) or not item:
                    raise ValueError(f"{key} 项必须是非空字符串")
                lines.append("  - " + json.dumps(item, ensure_ascii=False))
    return "\n".join(lines) + "\n"
