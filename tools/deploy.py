#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bamboo_wanxiang 方案渲染/校验参考工具（source 分支工具，不随 main 分发）。

main 分支根目录就是一套可直接放进 Rime 的万象 Base 方案，并附带
`bamboo/` 资源目录（其中的路径均按 main 根目录书写）：
  * bamboo/index.yaml：部署目标、共用文件、Base 独有文件、Pro 差异与九套辅助码资源；
  * bamboo/codes/<aux>.yaml：九套辅助码规范源（YAML，目标版本按需读取）；
  * bamboo/chaifen/chaifen_<aux>.txt：九份拆分表；
  * bamboo/variants/wanxiang-pro/：Pro 的四个公共模板文件。

部署结果不是静态提交在 main 里，而是读取 main 按目标渲染：
  * wanxiang-base：common_files + base_only_files，是完整可用的万象 Base；
  * wanxiang-pro：common_files + Pro 四模板 + 用所选辅助码注入 Base 的
    七个词库（dicts/*.pro.dict.yaml）+ 该辅助码的 lua/data/chaifen.txt。

本工具只依赖 Python 3 标准库（YAML 读取复用同目录 yaml_subset），不联网，
不读取真实 Rime 用户目录。app 的安装/更新/回滚/切换由 app 自行实现。

  python tools/deploy.py list   --main <main 目录>
  python tools/deploy.py render --main <main 目录> --target wanxiang-base --out <空目录>
  python tools/deploy.py render --main <main 目录> --target wanxiang-pro --aux zrm --out <空目录>
  python tools/deploy.py verify --main <main 目录> --target wanxiang-pro --aux zrm --dir <渲染目录>
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import yaml_subset

INDEX_FILE = "bamboo/index.yaml"
PRO_SCHEMA = "wanxiang_pro"
BASE_SCHEMA = "wanxiang"

# ---------- 辅助码注入（改写自上游 v18.4.3 aux_go.py，规则保持不变） ----------

CJK_PATTERN = re.compile(
    r"[〇\u2E80-\u2EFF\u2F00-\u2FDF\u3400-\u4DBF\u4E00-\u9FFF\U00020000-\U0003347F]"
)
DIGITS_PATTERN = re.compile(r"\d+")
PASSTHROUGH_SET = {"的\td\t1000", "了\tl\t999", "吗\tm\t999", "吧\tb\t999"}
NON_HAN_TO_HAN = {
    "0": "零",
    "1": "一",
    "2": "二",
    "3": "三",
    "4": "四",
    "5": "五",
    "6": "六",
    "7": "七",
    "8": "八",
    "9": "九",
}


class DeployError(Exception):
    """可向用户直接显示的部署错误。"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_rel(rel: Any) -> bool:
    if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
        return False
    posix = PurePosixPath(rel)
    return not posix.is_absolute() and ".." not in posix.parts and posix.as_posix() == rel


def prepare_out(out: Path) -> None:
    """out 必须是空目录或不存在；允许 git worktree 的 .git 指针文件。"""
    out = out.resolve()
    if out.exists():
        if not out.is_dir():
            raise DeployError(f"输出路径不是目录: {out}")
        existing = [p.name for p in out.iterdir() if p.name != ".git"]
        if existing:
            raise DeployError(f"输出目录非空，拒绝写入: {out}")
    else:
        out.mkdir(parents=True)


def load_index(main_dir: Path) -> dict:
    main_dir = Path(main_dir).resolve()
    path = main_dir / INDEX_FILE
    if not path.is_file():
        raise DeployError(f"不是 Bamboo_wanxiang main 目录（缺少 {INDEX_FILE}）: {main_dir}")
    try:
        return yaml_subset.load_scheme_index(path)
    except ValueError as exc:
        raise DeployError(str(exc)) from exc


def _source_file(main_dir: Path, rel: str, label: str) -> Path:
    if not _safe_rel(rel):
        raise DeployError(f"{label}: 非法相对路径 {rel!r}")
    path = main_dir / Path(*rel.split("/"))
    if not path.is_file():
        raise DeployError(f"{label}: 缺少文件 {rel}")
    return path


def resolve_target(index: dict, target_id: str, aux: Optional[str] = None) -> Tuple[dict, Optional[dict]]:
    target = next((t for t in index["deploy_targets"] if t.get("id") == target_id), None)
    if target is None:
        known = ", ".join(t.get("id", "?") for t in index["deploy_targets"])
        raise DeployError(f"未知部署目标: {target_id}；可选: {known}")
    kind = target.get("kind")
    if kind not in ("base", "pro"):
        raise DeployError(f"部署目标的 kind 非法: {kind!r}")
    if kind == "base":
        if aux:
            raise DeployError(f"目标 {target_id} 是 Base，不需要 --aux")
        return target, None
    if not aux:
        raise DeployError(f"目标 {target_id} 是 Pro，必须用 --aux 指定辅助码")
    item = next((a for a in index["auxiliary"] if a.get("aux") == aux), None)
    if item is None:
        known = ", ".join(a.get("aux", "?") for a in index["auxiliary"])
        raise DeployError(f"未知辅助码: {aux}；可选: {known}")
    return target, item


def _overlay_rel(index: dict, rel: str) -> str:
    prefix = str(index["pro_overlay_dir"]).rstrip("/")
    return f"{prefix}/{rel}"


def build_plan(main_dir: Path, index: dict, target_id: str, aux: Optional[str] = None) -> List[dict]:
    """按 index 计算一个目标的渲染计划，不写文件。"""
    target, aux_item = resolve_target(index, target_id, aux)
    kind = target["kind"]
    plan: List[dict] = []
    seen: set[str] = set()

    def add(dest: str, action: str, src: Path) -> None:
        if not _safe_rel(dest):
            raise DeployError(f"非法目标相对路径: {dest!r}")
        if dest in seen:
            raise DeployError(f"部署目标 {target_id} 的文件路径冲突: {dest}")
        seen.add(dest)
        plan.append({"dest": dest, "action": action, "src": src})

    for rel in index["common_files"]:
        add(rel, "copy", _source_file(main_dir, rel, "common_files"))
    if kind == "base":
        for rel in index["base_only_files"]:
            add(rel, "copy", _source_file(main_dir, rel, "base_only_files"))
        return plan

    assert aux_item is not None
    overlay_dir = index["pro_overlay_dir"]
    if not _safe_rel(overlay_dir) or not _safe_rel(index["aux_chaifen_target"]):
        raise DeployError("bamboo/index.yaml 的 pro_overlay_dir 或 aux_chaifen_target 非法")
    for rel in index["pro_overlay_files"]:
        if not _safe_rel(rel):
            raise DeployError(f"非法 Pro 模板相对路径: {rel!r}")
        add(rel, "copy", _source_file(main_dir, _overlay_rel(index, rel), "pro_overlay_files"))
    for pair in index["pro_generated_dicts"]:
        add(
            pair["target"],
            "inject",
            _source_file(main_dir, pair["source"], "pro_generated_dicts"),
        )
    add(
        index["aux_chaifen_target"],
        "copy",
        _source_file(main_dir, aux_item["chaifen"], f"auxiliary {aux_item['aux']} chaifen"),
    )
    return plan


def _load_aux_map(main_dir: Path, aux_item: dict) -> Tuple[Dict[str, str], str]:
    aux = aux_item["aux"]
    codes_path = _source_file(main_dir, aux_item["codes"], f"auxiliary {aux} codes")
    try:
        codes = yaml_subset.load_codes(codes_path)
    except ValueError as exc:
        raise DeployError(f"辅助码源无法读取（{aux_item['codes']}）: {exc}") from exc
    for key in ("aux", "name", "source_column"):
        if codes.get(key) != aux_item[key]:
            raise DeployError(f"{aux_item['codes']} 的 {key} 与 index.yaml 不一致")
    entries = codes.get("entries", {})
    if not isinstance(entries, dict) or not entries:
        raise DeployError(f"辅助码源没有 entries: {codes_path}")
    aux_map: Dict[str, str] = {}
    for han, code_list in entries.items():
        if not isinstance(code_list, list) or not code_list or not all(isinstance(c, str) and c for c in code_list):
            raise DeployError(f"辅助码条目非法: {han!r}: {code_list!r}")
        aux_map[han] = ",".join(code_list)
    return aux_map, str(aux_item.get("source_column", ""))


def render(main_dir: Path, target_id: str, out_dir: Path, aux: Optional[str] = None) -> dict:
    """把 main 的指定部署目标渲染到空目录 out_dir；不写任何状态文件。"""
    main_dir = Path(main_dir).resolve()
    out = Path(out_dir).resolve()
    index = load_index(main_dir)
    target, aux_item = resolve_target(index, target_id, aux)
    plan = build_plan(main_dir, index, target_id, aux)
    aux_map: Optional[Dict[str, str]] = None
    sep = str(index["aux_inject_separator"])
    if target["kind"] == "pro":
        assert aux_item is not None
        if not sep:
            raise DeployError("bamboo/index.yaml 的 aux_inject_separator 为空")
        aux_map, _source_column = _load_aux_map(main_dir, aux_item)
    prepare_out(out)
    warnings: List[str] = []
    for item in plan:
        dst = out / Path(*item["dest"].split("/"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        if item["action"] == "copy":
            shutil.copyfile(item["src"], dst)
        else:
            assert aux_map is not None
            text = item["src"].read_bytes().decode("utf-8-sig")
            injected, item_warnings = inject_aux_codes(text, aux_map, sep=sep, label=item["dest"])
            warnings.extend(item_warnings)
            dst.write_bytes(injected.encode("utf-8"))
    if warnings:
        raise DeployError(
            f"辅助码注入出现 {len(warnings)} 条无法对齐的词条，未生成有效部署: "
            + " | ".join(warnings[:3])
        )
    return {
        "target": target["id"],
        "kind": target["kind"],
        "aux": None if aux_item is None else aux_item["aux"],
        "version": index.get("version"),
        "files": len(plan),
        "warnings": 0,
    }


def _target_files(target_dir: Path) -> set[str]:
    found: set[str] = set()
    for path in target_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(target_dir).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        found.add(rel)
    return found


def verify(main_dir: Path, target_id: str, target_dir: Path, aux: Optional[str] = None) -> List[str]:
    """校验 target_dir 是否恰好是 render 某个目标的确定性结果。"""
    main_dir = Path(main_dir).resolve()
    target_dir = Path(target_dir).resolve()
    errors: List[str] = []
    try:
        index = load_index(main_dir)
        plan = build_plan(main_dir, index, target_id, aux)
    except DeployError as exc:
        return [str(exc)]
    if not target_dir.is_dir():
        return [f"待校验目录不存在: {target_dir}"]
    expected = {item["dest"] for item in plan}
    actual = _target_files(target_dir)
    for rel in sorted(expected - actual):
        errors.append(f"缺少文件: {rel}")
    for rel in sorted(actual - expected):
        errors.append(f"目录含目标外文件: {rel}")
    if errors:
        return errors
    with tempfile.TemporaryDirectory(prefix="bamboo-deploy-verify-") as td:
        try:
            render(main_dir, target_id, Path(td) / "out", aux=aux)
        except DeployError as exc:
            return [str(exc)]
        rendered = Path(td) / "out"
        for rel in sorted(expected):
            a = target_dir / Path(*rel.split("/"))
            b = rendered / Path(*rel.split("/"))
            if a.stat().st_size != b.stat().st_size or sha256_file(a) != sha256_file(b):
                errors.append(f"文件内容与重新渲染结果不一致: {rel}")
    return errors


# ---------- 辅助码注入实现（规则与上游 aux_go.py 一致） ----------

def _tokenize_word(word: str) -> List[Tuple[str, str]]:
    units: List[Tuple[str, str]] = []
    buf: List[str] = []
    for char in word:
        if char.isspace():
            continue
        if CJK_PATTERN.match(char):
            if buf:
                units.append(("en", "".join(buf)))
                buf = []
            units.append(("cn", char))
        else:
            buf.append(char)
    if buf:
        units.append(("en", "".join(buf)))
    return units


def _get_han_chars(word: str) -> List[str]:
    return [ch for ch in word if CJK_PATTERN.fullmatch(ch)]


def build_alignment_keys(word: str, pinyins: Sequence[str]) -> Optional[List[Optional[str]]]:
    """计算每个拼音位置对应的汉字；None 表示该位置无可查辅助码。"""
    han_chars = _get_han_chars(word)
    if len(pinyins) == len(han_chars):
        return list(han_chars)
    units = tuple(_tokenize_word(word))
    segs = tuple(pinyins)

    @lru_cache(maxsize=None)
    def solve(u_idx: int, s_idx: int) -> Optional[Tuple[Optional[str], ...]]:
        if u_idx == len(units) and s_idx == len(segs):
            return ()
        if u_idx == len(units) or s_idx == len(segs):
            return None
        unit_type, unit_text = units[u_idx]
        if unit_type == "cn":
            res = solve(u_idx + 1, s_idx + 1)
            return (unit_text,) + res if res is not None else None
        en_text = unit_text.lower()
        current_seg_text = ""
        mapped_han = NON_HAN_TO_HAN.get(unit_text)
        for k in range(s_idx, len(segs)):
            current_seg_text += segs[k].lower()
            if current_seg_text == en_text:
                res = solve(u_idx + 1, k + 1)
                if res is not None:
                    return (mapped_han,) + (None,) * (k - s_idx) + res
        remaining_cn = sum(1 for kind, _ in units[u_idx + 1 :] if kind == "cn")
        max_consume = len(segs) - s_idx - remaining_cn
        for consume_len in range(max_consume, 0, -1):
            res = solve(u_idx + 1, s_idx + consume_len)
            if res is not None:
                return (mapped_han,) + (None,) * (consume_len - 1) + res
        return None

    result = solve(0, 0)
    return list(result) if result is not None else None


def _format_output_line(
    han: str,
    pinyins: Sequence[str],
    col3: str,
    col4: str,
    alignment_keys: Sequence[Optional[str]],
    aux_map: Dict[str, str],
    sep: str,
) -> str:
    new_cols = []
    for i, py in enumerate(pinyins):
        key = alignment_keys[i] if i < len(alignment_keys) else None
        aux = aux_map.get(key, "") if key else ""
        new_cols.append(py + sep + aux)
    new_col2 = " ".join(new_cols)
    if col4:
        return f"{han}\t{new_col2}\t{col3}\t{col4}\n" if col3 else f"{han}\t{new_col2}\t\t{col4}\n"
    return f"{han}\t{new_col2}\t{col3}\n" if col3 else f"{han}\t{new_col2}\n"


def inject_aux_codes(text: str, aux_map: Dict[str, str], sep: str = ";", label: str = "") -> Tuple[str, List[str]]:
    """把辅助码注入一个 Rime 词库文本。返回 (新文本, 警告列表)。"""
    warnings: List[str] = []
    # 上游以 utf-8-sig 读入文本，通用换行把 CRLF/CR 归一成 LF。
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    out: List[str] = []
    processing = False
    for line in normalized.splitlines(keepends=True):
        if not processing:
            out.append(line)
            if "..." in line:
                processing = True
            continue
        raw = line.rstrip("\n").rstrip("\r")
        if not raw or raw.lstrip().startswith("#"):
            out.append(raw + "\n")
            continue
        parts = raw.split("\t")
        if len(parts) == 1:
            out.append(raw + "\n")
            continue
        han = parts[0]
        col2 = parts[1] if len(parts) > 1 else ""
        col3 = parts[2] if len(parts) > 2 else ""
        col4 = parts[3] if len(parts) > 3 else ""
        if DIGITS_PATTERN.fullmatch(col2 or ""):
            col3, col2 = col2, ""
        if raw.strip() in PASSTHROUGH_SET:
            out.append(raw + "\n")
            continue
        pinyins = col2.split() if col2 else []
        alignment_keys = build_alignment_keys(han, pinyins)
        if alignment_keys is None:
            warnings.append(f"{label or '<dict>'}: 无法对齐的词条: {raw}")
            out.append(raw + "\n")
            continue
        out.append(_format_output_line(han, pinyins, col3, col4, alignment_keys, aux_map, sep))
    return "".join(out), warnings


# ---------- CLI ----------

def cmd_list(args: argparse.Namespace) -> int:
    main_dir = Path(args.main).resolve()
    index = load_index(main_dir)
    print(
        f"{index['name']} {index['version']} (upstream rime-wanxiang {index['wanxiang_version']}) | main: {main_dir}"
    )
    for target in index["deploy_targets"]:
        print(f"  target {target['id']:<14} kind={target['kind']:<4} default={target['default']}  {target['title']}")
    print("  辅助码: " + ", ".join(f"{a['aux']}({a['name']})" for a in index["auxiliary"]))
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    info = render(Path(args.main), args.target, Path(args.out), aux=args.aux)
    extra = f" aux={info['aux']}" if info.get("aux") else ""
    print(f"已渲染 {info['target']} ({info['kind']}){extra} -> {Path(args.out).resolve()} | 文件 {info['files']}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    errors = verify(Path(args.main), args.target, Path(args.dir), aux=args.aux)
    if errors:
        print("校验失败：")
        for err in errors[:50]:
            print(" - " + err)
        return 1
    extra = f" aux={args.aux}" if args.aux else ""
    print(f"校验通过: {Path(args.dir).resolve()} | target={args.target}{extra}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Bamboo_wanxiang 方案渲染/校验参考工具")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--main", required=True, help="main 分支目录（含 bamboo/index.yaml）")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", parents=[common], help="列出部署目标与辅助码")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("render", parents=[common], help="按 main/bamboo/index.yaml 渲染一个目标到空目录")
    p.add_argument("--target", required=True)
    p.add_argument("--aux", help="Pro 辅助码：zrm/wx/...（Base 不需要）")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("verify", parents=[common], help="校验目录是否与重新渲染结果完全一致")
    p.add_argument("--target", required=True)
    p.add_argument("--aux", help="Pro 辅助码")
    p.add_argument("--dir", required=True)
    p.set_defaults(func=cmd_verify)

    args = ap.parse_args(argv)
    try:
        return int(args.func(args))
    except DeployError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
