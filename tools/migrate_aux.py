#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把上游经典 CSV 迁移为分版本的 YAML 规范源，或核验二者等价。

CSV 是上游 rime-wanxiang v18.4.3 的原始发布数据，只作为 provenance 与
迁移/校验输入保留；main 中的部署器、生成的 Pro 词库都不再读取 CSV。

  python tools/migrate_aux.py            # 生成 sources/auxiliary/{index.yaml,codes,chaifen}
  python tools/migrate_aux.py --check    # 校验已有的规范源与 CSV/上游静态表一致
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml_subset

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "sources" / "upstream" / "auxiliary" / "aux_code.csv"
AUXDIR = ROOT / "sources" / "auxiliary"
STATIC_WUBI = ROOT / "sources" / "upstream" / "wubi" / "chaifen.txt"
LOCK_PATH = ROOT / "upstream.lock.json"

SCHEMES = ("wx", "moqi", "flypy", "zrm", "tiger", "wubi", "hanxin", "shouyou", "shyplus")
SCHEME_META = {
    "wx": ("万象", "万象拼音PRO · 万象辅码"),
    "moqi": ("墨奇", "万象拼音PRO · 墨奇辅码"),
    "flypy": ("野鹤", "万象拼音PRO · 野鹤辅码"),
    "zrm": ("自然码", "万象拼音PRO · 自然码辅码"),
    "tiger": ("虎码首末", "万象拼音PRO · 虎码首末辅码"),
    "wubi": ("五笔前2", "万象拼音PRO · 五笔前2辅码"),
    "hanxin": ("汉心码", "万象拼音PRO · 汉心码辅码"),
    "shouyou": ("首右", "万象拼音PRO · 首右辅码"),
    "shyplus": ("首右Plus", "万象拼音PRO · 首右Plus辅码"),
}
LETTERS = re.compile(r"[a-zA-Z]+")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def variant_id(aux: str) -> str:
    return "pro-" + aux


def derive_from_csv(csv_path: Path = CSV_PATH) -> tuple[dict[str, dict[str, list[str]]], dict[str, dict[str, str]], dict[str, int]]:
    """复刻上游 aux_go.parse_csv_all 的规则，但保留字母块列表（规范列表）。"""
    codes = {aux: {} for aux in SCHEMES}
    chaifen = {aux: {} for aux in SCHEMES}
    duplicate_rows = 0
    with csv_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"CSV 没有表头: {csv_path}")
        fields = list(reader.fieldnames)
        if len(fields) < 1 + len(SCHEMES):
            raise ValueError(f"CSV 列数不足: {len(fields)}")
        headers = [h.strip() for h in fields[: 1 + len(SCHEMES)]]
        for index, aux in enumerate(SCHEMES):
            expected = SCHEME_META[aux][0]
            if headers[index + 1] != expected:
                raise ValueError(
                    f"CSV 第 {index + 2} 列表头应为 {expected!r}（按位置对应 {aux}），得到 {headers[index + 1]!r}"
                )
        for row in reader:
            han = (row.get(fields[0]) or "").strip()
            if not han:
                continue
            if len(han) != 1:
                raise ValueError(f"CSV 汉字列不是单个字符: {han!r}")
            for index, aux in enumerate(SCHEMES):
                cell = row.get(fields[index + 1]) or ""
                blocks = [block.lower() for block in LETTERS.findall(cell)]
                if blocks:
                    if han in codes[aux]:
                        duplicate_rows += 1
                    codes[aux][han] = blocks
                text = cell.strip()
                if text:
                    chaifen[aux][han] = text
    stats = {
        "code_counts": {aux: len(codes[aux]) for aux in SCHEMES},
        "chaifen_counts": {aux: len(chaifen[aux]) for aux in SCHEMES},
        "duplicate_code_rows": duplicate_rows,
    }
    return codes, chaifen, stats


def expected_index() -> dict:
    variants = []
    for aux in SCHEMES:
        name, title = SCHEME_META[aux]
        variants.append(
            {
                "id": variant_id(aux),
                "aux": aux,
                "name": name,
                "title": title,
                "codes": f"codes/{aux}.yaml",
                "chaifen": f"chaifen/chaifen_{aux}.txt",
                "source_column": name,
            }
        )
    return {"format": yaml_subset.INDEX_FORMAT, "variants": variants}


def expected_codes(aux: str, codes_map: dict[str, list[str]]) -> dict:
    name = SCHEME_META[aux][0]
    return {
        "format": yaml_subset.CODES_FORMAT,
        "aux": aux,
        "name": name,
        "source_column": name,
        "entries": codes_map,
    }


def write_all() -> dict[str, int]:
    codes, chaifen, stats = derive_from_csv()
    (AUXDIR / "codes").mkdir(parents=True, exist_ok=True)
    (AUXDIR / "chaifen").mkdir(parents=True, exist_ok=True)
    (AUXDIR / "index.yaml").write_bytes(yaml_subset.dump_index(expected_index()).encode("utf-8"))
    for aux in SCHEMES:
        (AUXDIR / "codes" / f"{aux}.yaml").write_bytes(
            yaml_subset.dump_codes(expected_codes(aux, codes[aux])).encode("utf-8")
        )
        target = AUXDIR / "chaifen" / f"chaifen_{aux}.txt"
        if aux == "wubi":
            # 上游 aux_go 不生成五笔拆分表；它是上游 wubi 整包中的静态资源。
            source = STATIC_WUBI
            if not source.is_file():
                raise FileNotFoundError(f"缺少五笔静态拆分数: {source}")
            target.write_bytes(source.read_bytes())
        else:
            text = "".join(f"{han}\t{text}\n" for han, text in chaifen[aux].items())
            target.write_bytes(text.encode("utf-8"))
        # 写完立刻回读，确保规范格式可被自身解析器读取。
        parsed = yaml_subset.load_codes(AUXDIR / "codes" / f"{aux}.yaml")
        if parsed["entries"] != codes[aux]:
            raise RuntimeError(f"{aux}: 写出后回读不一致")
    yaml_subset.load_index(AUXDIR / "index.yaml")
    return stats


def check_repo() -> list[str]:
    errors: list[str] = []
    codes, chaifen, _ = derive_from_csv()
    index_path = AUXDIR / "index.yaml"
    try:
        index = yaml_subset.load_index(index_path)
    except Exception as exc:
        return [f"index.yaml: {exc}"]
    expected_by_id = {item["id"]: item for item in expected_index()["variants"]}
    actual_by_id = {item["id"]: item for item in index["variants"]}
    if set(actual_by_id) != set(expected_by_id):
        errors.append("index.yaml: variant id 集合与内置的 9 个不一致")
    for vid, exp in expected_by_id.items():
        item = actual_by_id.get(vid)
        if item != exp:
            errors.append(f"index.yaml: {vid} 应为 {exp}，得到 {item}")
    for aux in SCHEMES:
        path = AUXDIR / "codes" / f"{aux}.yaml"
        try:
            data = yaml_subset.load_codes(path)
        except Exception as exc:
            errors.append(f"codes/{aux}.yaml: {exc}")
            continue
        exp = expected_codes(aux, codes[aux])
        if data != exp:
            got = data.get("entries", {})
            diff_keys = sorted((set(got) ^ set(exp["entries"])))[:5]
            errors.append(
                f"codes/{aux}.yaml: 与 CSV 派生结果不一致（got {len(got)} entries, expected {len(codes[aux])}; 示例差异 {diff_keys}）"
            )
        cha_path = AUXDIR / "chaifen" / f"chaifen_{aux}.txt"
        if not cha_path.is_file():
            errors.append(f"chaifen/chaifen_{aux}.txt: 缺失")
            continue
        if aux == "wubi":
            lock = __import__("json").loads(LOCK_PATH.read_text(encoding="utf-8"))
            exp_sha = lock.get("static_aux_data", {}).get("wubi", {}).get("sha256")
            if sha256_file(cha_path) != exp_sha:
                errors.append("chaifen/chaifen_wubi.txt: 与 upstream.lock.json 的五笔静态表 SHA-256 不一致")
        else:
            text = "".join(f"{han}\t{value}\n" for han, value in chaifen[aux].items())
            if cha_path.read_bytes() != text.encode("utf-8"):
                errors.append(f"chaifen/chaifen_{aux}.txt: 与 CSV 派生结果不一致")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Bamboo_wanxiang 辅助码规范源迁移/核验")
    ap.add_argument("--check", action="store_true", help="只核验规范源，不写文件")
    args = ap.parse_args(argv)
    if args.check:
        errors = check_repo()
        if errors:
            for err in errors:
                print(" - " + err)
            raise SystemExit(1)
        print("辅助码规范源核验通过：9 个版本，YAML 与 CSV 派生结果一致。")
        return 0
    stats = write_all()
    print("已生成 sources/auxiliary/{index.yaml,codes/*.yaml,chaifen/chaifen_*.txt}")
    print("code counts:", stats["code_counts"])
    print("chaifen counts:", stats["chaifen_counts"])
    print("duplicate rows:", stats["duplicate_code_rows"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
