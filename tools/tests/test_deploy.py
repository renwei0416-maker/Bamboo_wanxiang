#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""main 生成器与部署器的端到端回归测试（标准库 unittest，不联网、不触碰真实 Rime 目录）。"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build
import deploy


def schema_list(default_text: str):
    return [
        line.strip()
        for line in default_text.splitlines()
        if line.strip().startswith("- schema:")
    ]


def dictionary_values(schema_text: str):
    values = []
    for line in schema_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("dictionary:"):
            value = stripped[len("dictionary:"):].split("#", 1)[0].strip()
            values.append(value)
    return values


class MainDeployTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="bamboo-wanxiang-tests-")
        cls.tmp = Path(cls._tmp.name)
        cls.main_dir = cls.tmp / "main"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = build.main(["main", "--out", str(cls.main_dir)])
        if rc != 0:
            raise RuntimeError("build.py main 失败:\n" + buf.getvalue())
        cls.manifest = build.load_json(cls.main_dir / build.MANIFEST_FILE)
        cls.index = deploy.load_index(cls.main_dir)
        cls.lock = build.load_json(build.LOCK_PATH)
        cls.version = build.read_version()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_main_manifest_and_layout(self):
        self.assertEqual(self.manifest["format"], build.FORMAT_MANIFEST)
        self.assertEqual(self.manifest["version"], self.version)
        self.assertEqual(len(self.manifest["files"]), 124)
        listed = {entry["path"] for entry in self.manifest["files"]}
        for required in (
            "README.md", "NOTICE.md", "LICENSE", ".gitattributes", ".gitignore",
            "bamboo/index.yaml", "default.yaml", "wanxiang.schema.yaml",
            "wanxiang_t9.schema.yaml", "dicts/BambooUpdate.dict.yaml",
            "bamboo/codes/zrm.yaml", "bamboo/chaifen/chaifen_zrm.txt",
            "bamboo/variants/wanxiang-pro/default.yaml",
            "bamboo/variants/wanxiang-pro/wanxiang_pro.schema.yaml",
            "bamboo/variants/wanxiang-pro/custom/wanxiang_pro.custom.yaml",
        ):
            self.assertIn(required, listed)
        for forbidden in ("AGENTS.md", "docs/ARCHITECTURE.md", "tools/deploy.py",
                          "dicts/BambooPopular.dict.yaml",
                          "bundle/bundle.json", "manifest.json"):
            self.assertNotIn(forbidden, listed)
        for entry in self.manifest["files"]:
            path = self.main_dir / Path(*entry["path"].split("/"))
            self.assertTrue(path.is_file(), entry["path"])
            self.assertEqual(path.stat().st_size, entry["size"], entry["path"])
            self.assertEqual(deploy.sha256_file(path), entry["sha256"], entry["path"])
        actual = {
            p.relative_to(self.main_dir).as_posix()
            for p in self.main_dir.rglob("*")
            if p.is_file() and p.name != "manifest.json"
            and p.relative_to(self.main_dir).as_posix() not in build.REPOSITORY_FILES
        }
        self.assertEqual(actual, listed)
        for rel in build.REPOSITORY_FILES:
            self.assertTrue((self.main_dir / rel).is_file(), rel)
            self.assertNotIn(rel, listed)
        for old in ("index.yaml", "codes", "chaifen", "variants"):
            self.assertFalse((self.main_dir / old).exists(), old)
        readme = (self.main_dir / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("{{", readme)
        self.assertNotIn("}}", readme)
        self.assertIn("Bamboo_wanxiang", readme)
        self.assertIn("bamboo/index.yaml", readme)
        # main 只携带 Base 方案、规范源与 Pro 模板，不得夹带生成后的 Pro 词库或已选拆分表。
        self.assertEqual(list((self.main_dir / "dicts").glob("*.pro.dict.yaml")), [])
        self.assertFalse((self.main_dir / "bundle").exists())
        chaifen_placeholder = self.main_dir / "lua" / "data" / "chaifen.txt"
        self.assertTrue(chaifen_placeholder.is_file())
        self.assertEqual(chaifen_placeholder.stat().st_size, 0)
        for item in self.index["auxiliary"]:
            self.assertTrue((self.main_dir / item["chaifen"]).is_file(), item["chaifen"])
            self.assertTrue((self.main_dir / item["codes"]).is_file(), item["codes"])
        self.assertEqual([t["id"] for t in self.index["deploy_targets"]],
                         ["wanxiang-base", "wanxiang-pro"])
        self.assertEqual([a["aux"] for a in self.index["auxiliary"]],
                         ["wx", "moqi", "flypy", "zrm", "tiger", "wubi", "hanxin", "shouyou", "shyplus"])
        plans = {
            "base": deploy.build_plan(self.main_dir, self.index, "wanxiang-base"),
            "pro": deploy.build_plan(self.main_dir, self.index, "wanxiang-pro", aux="zrm"),
        }
        self.assertEqual(len(plans["base"]), 96)
        self.assertEqual(len(plans["pro"]), 85)
        self.assertEqual({item["dest"] for item in plans["base"]},
                         set(self.index["common_files"]) | set(self.index["base_only_files"]))
        self.assertEqual({item["dest"] for item in plans["pro"]},
                         set(self.index["common_files"])
                         | set(self.index["pro_overlay_files"])
                         | {pair["target"] for pair in self.index["pro_generated_dicts"]}
                         | {self.index["aux_chaifen_target"]})

    def test_base_render_fixes_t9_and_adds_bamboo_dict(self):
        out = self.tmp / "render-base"
        info = deploy.render(self.main_dir, "wanxiang-base", out)
        self.assertEqual(info["kind"], "base")
        self.assertEqual(info["target"], "wanxiang-base")
        self.assertEqual(info["version"], self.version)
        self.assertEqual(info["files"], 96)
        self.assertEqual(info["warnings"], 0)
        self.assertEqual(deploy.verify(self.main_dir, "wanxiang-base", out), [])
        default_text = (out / "default.yaml").read_text(encoding="utf-8")
        self.assertEqual(schema_list(default_text), ["- schema: wanxiang"])
        for name in ("wanxiang_t9.schema.yaml", "wanxiang_t9i.schema.yaml"):
            text = (out / name).read_text(encoding="utf-8")
            values = dictionary_values(text)
            self.assertIn("wanxiang", values, name)
            self.assertNotIn("wanxiang_lite", values, name)
        base_dict = (out / "wanxiang.dict.yaml").read_text(encoding="utf-8")
        self.assertRegex(base_dict, r"(?m)^\s*-\s*dicts/BambooUpdate\b")
        self.assertNotRegex(base_dict, r"(?m)^\s*-\s*dicts/BambooPopular\b")
        bamboo = out / "dicts" / "BambooUpdate.dict.yaml"
        self.assertTrue(bamboo.is_file() and bamboo.stat().st_size > 0)
        self.assertIn(f'version: "{self.version}"', bamboo.read_text(encoding="utf-8"))
        popular = out / "dicts" / "BambooPopular.dict.yaml"
        # BambooPopular 不再随 main/Base 发布；它只作为 Release 资产由客户端按需下载。
        self.assertFalse(popular.exists())
        self.assertNotIn("BambooPopular", (out / "wanxiang.dict.yaml").read_text(encoding="utf-8"))
        self.assertTrue((out / "custom" / "wanxiang.custom.yaml").is_file())
        for metadata in ("bamboo", "index.yaml", "manifest.json", "codes", "chaifen", "variants"):
            self.assertFalse((out / metadata).exists(), metadata)

    def test_pro_zrm_render_matches_reference_hashes(self):
        out = self.tmp / "render-zrm"
        info = deploy.render(self.main_dir, "wanxiang-pro", out, aux="zrm")
        self.assertEqual(info["kind"], "pro")
        self.assertEqual(info["target"], "wanxiang-pro")
        self.assertEqual(info["aux"], "zrm")
        self.assertEqual(info["version"], self.version)
        self.assertEqual(info["files"], 85)
        self.assertEqual(info["warnings"], 0)
        self.assertEqual(deploy.verify(self.main_dir, "wanxiang-pro", out, aux="zrm"), [])
        default_text = (out / "default.yaml").read_text(encoding="utf-8")
        self.assertEqual(schema_list(default_text), ["- schema: wanxiang_pro"])
        self.assertFalse((out / "wanxiang.schema.yaml").exists())
        self.assertFalse((out / "dicts" / "jichu.dict.yaml").exists())
        self.assertTrue((out / "wanxiang_pro.schema.yaml").is_file())
        self.assertTrue((out / "custom" / "wanxiang_pro.custom.yaml").is_file())
        self.assertFalse((out / "custom" / "wanxiang.custom.yaml").exists())
        pro_dict = (out / "wanxiang_pro.dict.yaml").read_text(encoding="utf-8")
        self.assertRegex(pro_dict, r"(?m)^\s*-\s*dicts/BambooUpdate\.pro\b")
        self.assertNotRegex(pro_dict, r"(?m)^\s*-\s*dicts/BambooUpdate\s*(?:#|$)")
        self.assertNotRegex(pro_dict, r"(?m)^\s*-\s*dicts/BambooPopular\b")
        self.assertTrue((out / "dicts" / "BambooUpdate.dict.yaml").is_file())
        self.assertFalse((out / "dicts" / "BambooPopular.dict.yaml").exists())
        self.assertNotIn("BambooPopular", pro_dict)
        for name in ("cuoyin", "diming", "duoyin", "jichu", "mingren", "yiren", "zi", "BambooUpdate"):
            self.assertTrue((out / "dicts" / f"{name}.pro.dict.yaml").is_file(), name)
            if name != "BambooUpdate":
                self.assertFalse((out / "dicts" / f"{name}.dict.yaml").exists(), name)
        # Pro 顶层导入 .pro 后，生成词库包含按辅助码刷写的 BambooUpdate。
        bamboo_pro = (out / "dicts" / "BambooUpdate.pro.dict.yaml").read_text(encoding="utf-8")
        self.assertIn("Bamboo", bamboo_pro)
        ref = self.lock["generated_reference"]
        for rel, expected in ref["pro_dicts"]["zrm"].items():
            self.assertEqual(deploy.sha256_file(out / Path(*rel.split("/"))), expected, rel)
        self.assertEqual(deploy.sha256_file(out / "lua" / "data" / "chaifen.txt"),
                         ref["chaifen"]["zrm"])
        self.assertEqual((out / "lua" / "data" / "chaifen.txt").read_bytes(),
                         (self.main_dir / "bamboo" / "chaifen" / "chaifen_zrm.txt").read_bytes())
        jichu = (out / "dicts" / "jichu.pro.dict.yaml").read_text(encoding="utf-8")
        self.assertIn("\tā;", jichu)
        self.assertIn(";ek ", jichu)
        for metadata in ("bamboo", "index.yaml", "manifest.json", "codes", "chaifen", "variants"):
            self.assertFalse((out / metadata).exists(), metadata)

    def test_inject_aux_codes_and_passthrough(self):
        text = (
            "# header\n"
            "...\n"
            "你好\tni hao\t12345\n"
            "的\td\t1000\n"
            "阿爸\tā bà\t716\n"
        )
        out, warnings = deploy.inject_aux_codes(
            text, {"你": "re", "好": "nz", "阿": "a", "爸": "ba"}
        )
        self.assertEqual(warnings, [])
        self.assertIn("你好\tni;re hao;nz\t12345", out)
        self.assertIn("的\td\t1000", out)
        self.assertIn("阿爸\tā;a bà;ba\t716", out)
        bad, bad_warnings = deploy.inject_aux_codes(
            "...\n你好\tni\t1\n", {"你": "re", "好": "nz"}
        )
        self.assertEqual(len(bad_warnings), 1)
        self.assertIn("你好\tni\t1", bad)

    def test_verify_detects_tamper_and_extra_files(self):
        out = self.tmp / "render-tamper"
        deploy.render(self.main_dir, "wanxiang-base", out)
        with (out / "default.yaml").open("a", encoding="utf-8") as handle:
            handle.write("\n# tampered\n")
        errors = deploy.verify(self.main_dir, "wanxiang-base", out)
        self.assertTrue(any("default.yaml" in err for err in errors), errors)
        extra_out = self.tmp / "render-extra"
        deploy.render(self.main_dir, "wanxiang-base", extra_out)
        (extra_out / "extra.txt").write_text("extra", encoding="utf-8")
        errors = deploy.verify(self.main_dir, "wanxiang-base", extra_out)
        self.assertTrue(any("extra.txt" in err for err in errors), errors)

    def test_invalid_target_and_aux_are_rejected(self):
        cases = (
            ("no-such-target", None, "render-unknown"),
            ("wanxiang-pro", None, "render-no-aux"),
            ("wanxiang-pro", "no-such-aux", "render-bad-aux"),
            ("wanxiang-base", "zrm", "render-base-aux"),
        )
        for target, aux, name in cases:
            with self.subTest(target=target, aux=aux):
                with self.assertRaises(deploy.DeployError):
                    deploy.render(self.main_dir, target, self.tmp / name, aux=aux)

    def test_render_refuses_nonempty_out(self):
        target = self.tmp / "occupied"
        target.mkdir()
        precious = target / "precious.txt"
        precious.write_text("do not touch", encoding="utf-8")
        with self.assertRaises(deploy.DeployError):
            deploy.render(self.main_dir, "wanxiang-base", target)
        self.assertEqual(precious.read_text(encoding="utf-8"), "do not touch")
        self.assertFalse((target / "default.yaml").exists())


if __name__ == "__main__":
    unittest.main()
