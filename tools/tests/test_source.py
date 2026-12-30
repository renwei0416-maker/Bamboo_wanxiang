#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""source 分支的规范源、锁文件与 YAML 读写回归测试（标准库 unittest）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build
import migrate_aux
import yaml_subset


class SourceTests(unittest.TestCase):
    def test_check_source_is_clean(self):
        lock, errors = build.check_source()
        self.assertEqual(errors, [])
        self.assertEqual(lock["release"], "v18.4.3")
        ref = lock["generated_reference"]
        self.assertEqual(len(ref["pro_dicts"]), 9)
        self.assertEqual(len(ref["chaifen"]), 9)
        aux_errors = migrate_aux.check_repo()
        self.assertEqual(aux_errors, [])

    def test_index_roundtrip_and_all_aux_sources(self):
        index_path = ROOT / "sources" / "auxiliary" / "index.yaml"
        index = yaml_subset.load_index(index_path)
        self.assertEqual([item["aux"] for item in index["variants"]], list(migrate_aux.SCHEMES))
        self.assertEqual(yaml_subset.dump_index(index), index_path.read_text(encoding="utf-8"))
        for item in index["variants"]:
            codes_path = ROOT / "sources" / "auxiliary" / item["codes"]
            codes = yaml_subset.load_codes(codes_path)
            self.assertGreater(len(codes["entries"]), 1000, item["aux"])
            self.assertEqual(codes["aux"], item["aux"])
            self.assertEqual(yaml_subset.dump_codes(codes), codes_path.read_text(encoding="utf-8"))
            chaifen = ROOT / "sources" / "auxiliary" / item["chaifen"]
            self.assertTrue(chaifen.is_file() and chaifen.stat().st_size > 0, item["aux"])

    def test_build_index_matches_expected_layout(self):
        lock = build.load_json(build.LOCK_PATH)
        index = build.build_index(lock)
        self.assertEqual(index["format"], yaml_subset.SCHEME_INDEX_FORMAT)
        self.assertEqual(index["version"], build.read_version())
        self.assertEqual([t["id"] for t in index["deploy_targets"]],
                         ["wanxiang-base", "wanxiang-pro"])
        self.assertEqual(len(index["common_files"]), 72)
        self.assertEqual(len(index["base_only_files"]), 24)
        self.assertEqual(len(index["common_files"]) + len(index["base_only_files"]), 96)
        self.assertEqual(index["pro_overlay_dir"], "bamboo/variants/wanxiang-pro")
        self.assertEqual(len(index["pro_overlay_files"]), 4)
        # 7 份内置 Pro 词库 + BambooUpdate.pro（Bamboo 自有词库也按辅助码生成）。
        self.assertEqual(len(index["pro_generated_dicts"]), 8)
        self.assertIn(
            {"source": "dicts/BambooUpdate.dict.yaml", "target": "dicts/BambooUpdate.pro.dict.yaml"},
            index["pro_generated_dicts"],
        )
        self.assertNotIn(
            "dicts/BambooPopular.dict.yaml", index["common_files"] + index["base_only_files"]
        )
        self.assertEqual([a["aux"] for a in index["auxiliary"]], list(migrate_aux.SCHEMES))
        # index 里的每个路径都要能在 source 的 Base、Pro 模板或辅助码目录找到。
        for rel in index["common_files"] + index["base_only_files"]:
            if rel.startswith("dicts/Bamboo"):
                self.assertTrue((build.BAMBOO / Path(rel).name).is_file(), rel)
            else:
                self.assertTrue((build.BASE / rel).is_file(), rel)
        for rel in index["pro_overlay_files"]:
            self.assertTrue((build.PRO / rel).is_file(), rel)
        for item in index["auxiliary"]:
            for label in ("codes", "chaifen"):
                rel = item[label].removeprefix(build.RESOURCE_DIR + "/")
                self.assertEqual(rel, "codes/" + item["aux"] + ".yaml" if label == "codes"
                                 else "chaifen/chaifen_" + item["aux"] + ".txt")
                self.assertTrue((build.AUX / rel).is_file(), item[label])

    def test_codes_accept_legacy_quoted_entries(self):
        quoted = (
            "# Bamboo_wanxiang 辅助码规范源。\n"
            "format: bamboo-aux-codes/2\n"
            "aux: \"zrm\"\n"
            "name: \"自然码\"\n"
            "source_column: \"自然码\"\n"
            "entries:\n"
            "  \"阿\": [aa]\n"
            "  \"你好\": [ni, hao]\n"
        )
        import tempfile
        with tempfile.TemporaryDirectory(prefix="bamboo-codes-test-") as td:
            path = Path(td) / "zrm.yaml"
            path.write_text(quoted, encoding="utf-8")
            codes = yaml_subset.load_codes(path)
        self.assertEqual(codes["entries"], {"阿": ["aa"], "你好": ["ni", "hao"]})
        self.assertEqual(codes["aux"], "zrm")


if __name__ == "__main__":
    unittest.main()
