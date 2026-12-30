#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日词典同步的离线回归测试（不访问网络，不修改 source 或真实用户目录）。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build
import sync_dicts


COMMIT = "0123456789abcdef0123456789abcdef01234567"
SYNCED_AT = "2026-12-29T00:00:00Z"


def dictionary(dict_id: str, *, name: str = "", body: str = "词\tci\n", imports: str = "") -> bytes:
    header = (
        "# 测试词典\n---\n"
        f"name: {name or dict_id}\n"
        "version: 'test'\n"
        "sort: by_weight\n"
    )
    if imports:
        header += "import_tables:\n" + imports
    header += "...\n\n"
    return (header + body).encode("utf-8")


def valid_blobs() -> tuple[dict, dict]:
    builtin = {item: dictionary(item) for item in build.BUILTIN_DICT_IDS}
    # 真实上游 en.dict.yaml 的词头 name 与文件 id 不同，不能被误判为损坏。
    builtin["en"] = dictionary("en", name="wanxiang_english")
    extras = {item: dictionary(item) for item in sync_dicts.EXTRA_DICT_IDS}
    names = {item: f"测试-{item}" for item in sync_dicts.EXTRA_DICT_IDS}
    return {**builtin, **extras}, names


class SyncTests(unittest.TestCase):
    def test_snapshot_and_cache_roundtrip_including_display_name(self):
        blobs, names = valid_blobs()
        snapshot = sync_dicts.make_snapshot(blobs, names, COMMIT, SYNCED_AT)
        self.assertEqual(snapshot["commit"], COMMIT)
        self.assertEqual(set(snapshot["builtin"]), set(build.BUILTIN_DICT_IDS))
        self.assertEqual(len(snapshot["extras"]), 7)
        self.assertEqual(snapshot["builtin"]["en"]["name"], "wanxiang_english")
        self.assertEqual(snapshot["builtin"]["en"]["entries"], 1)
        self.assertEqual(snapshot["builtin"]["en"]["sha256"], sync_dicts._sha256(blobs["en"]))
        with tempfile.TemporaryDirectory(prefix="bamboo-sync-test-") as td:
            cache = Path(td) / "cache"
            sync_dicts.write_cache(cache, snapshot, blobs)
            self.assertEqual(sync_dicts.load_cache_snapshot(cache), snapshot)
            self.assertEqual((cache / "dicts" / "en.dict.yaml").read_bytes(), blobs["en"])
            (cache / "extras" / "shici.dict.yaml").write_bytes(dictionary("shici", body="改\tgai\n"))
            with self.assertRaisesRegex(sync_dicts.SyncError, "与缓存中的词典内容不一致"):
                sync_dicts.load_cache_snapshot(cache)

    def test_snapshot_rejects_bad_dictionary_shapes(self):
        cases = {
            "missing-header-end": dictionary("abbrev").replace(b"...\n", b"", 1),
            "no-tabular-entries": dictionary("abbrev", body="只有说明文字\n"),
            "empty-body": dictionary("abbrev", body=""),
            "self-import": dictionary("abbrev", imports="  - abbrev\n"),
            "unknown-import": dictionary("abbrev", imports="  - not_synced\n"),
            "duplicate-import": dictionary("abbrev", imports="  - jichu\n  - jichu\n"),
            "missing-name": dictionary("abbrev").replace(b"name: abbrev\n", b"", 1),
        }
        for label, bad in cases.items():
            with self.subTest(label=label):
                blobs, names = valid_blobs()
                blobs["abbrev"] = bad
                with self.assertRaises(sync_dicts.SyncError):
                    sync_dicts.make_snapshot(blobs, names, COMMIT, SYNCED_AT)

    def test_extra_manifest_is_a_reviewed_whitelist(self):
        entries = [
            {"id": item, "name": f"测试-{item}", "path": f"extra-dicts/{item}.dict.yaml"}
            for item in sync_dicts.EXTRA_DICT_IDS
        ]
        raw = json.dumps(entries, ensure_ascii=False).encode("utf-8")
        parsed = sync_dicts._parse_extra_manifest(raw)
        self.assertEqual([item[0] for item in parsed], list(sync_dicts.EXTRA_DICT_IDS))
        with self.assertRaisesRegex(sync_dicts.SyncError, "非空数组"):
            sync_dicts._parse_extra_manifest(b'{"id": "shici"}')
        for entries_bad in (entries[:-1], entries + [{"id": "newdict", "name": "新词库"}]):
            with self.subTest(count=len(entries_bad)):
                with self.assertRaisesRegex(sync_dicts.SyncError, "集合发生变化"):
                    sync_dicts._parse_extra_manifest(
                        json.dumps(entries_bad, ensure_ascii=False).encode("utf-8")
                    )

    def test_extra_tree_has_catalog_files_and_rendered_readme(self):
        blobs, names = valid_blobs()
        snapshot = sync_dicts.make_snapshot(blobs, names, COMMIT, SYNCED_AT)
        with tempfile.TemporaryDirectory(prefix="bamboo-sync-test-") as td:
            td_path = Path(td)
            cache = td_path / "cache"
            sync_dicts.write_cache(cache, snapshot, blobs)
            out = td_path / "extra"
            catalog = sync_dicts.write_extra_tree(out, snapshot, cache)
            self.assertEqual(catalog["branch"], "extra-dicts")
            self.assertEqual(catalog["upstream_commit"], COMMIT)
            self.assertEqual(
                [item["id"] for item in catalog["dicts"]],
                list(sync_dicts.EXTRA_DICT_IDS) + ["BambooPopular"],
            )
            for item in catalog["dicts"]:
                data = (out / "dicts" / f"{item['id']}.dict.yaml").read_bytes()
                if item["id"] == "BambooPopular":
                    expected = build.set_dict_version(
                        (build.BAMBOO / "BambooPopular.dict.yaml").read_text(encoding="utf-8"),
                        "BambooPopular.dict.yaml",
                    ).encode("utf-8")
                    self.assertEqual(data, expected)
                else:
                    self.assertEqual(data, blobs[item["id"]])
                self.assertEqual(sync_dicts._sha256(data), item["sha256"])
            self.assertEqual(json.loads((out / "catalog.json").read_text(encoding="utf-8")), catalog)
            readme = (out / "README.md").read_text(encoding="utf-8")
            self.assertIn(COMMIT, readme)
            self.assertNotIn("{{", readme)
            self.assertTrue((out / "NOTICE.md").is_file())
            self.assertEqual((out / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())

    def test_refresh_extra_tree_keeps_extras_and_refreshes_popular(self):
        blobs, names = valid_blobs()
        snapshot = sync_dicts.make_snapshot(blobs, names, COMMIT, SYNCED_AT)
        with tempfile.TemporaryDirectory(prefix="bamboo-sync-test-") as td:
            td_path = Path(td)
            cache = td_path / "cache"
            sync_dicts.write_cache(cache, snapshot, blobs)
            current = td_path / "current"
            original = sync_dicts.write_extra_tree(current, snapshot, cache)
            # 旧 extra-dicts 只有七份可选词典；refresh 按当前 source 补上 BambooPopular 与 catalog 第 8 项。
            old = json.loads(json.dumps(original))
            old["dicts"] = [item for item in old["dicts"] if item["id"] != "BambooPopular"]
            (current / "catalog.json").write_text(
                json.dumps(old, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (current / "dicts" / "BambooPopular.dict.yaml").unlink()
            out = td_path / "out"
            catalog = sync_dicts.refresh_extra_tree(out, current)
            self.assertEqual(
                [item["id"] for item in catalog["dicts"]],
                list(sync_dicts.EXTRA_DICT_IDS) + ["BambooPopular"],
            )
            self.assertEqual(catalog["upstream_commit"], COMMIT)
            self.assertEqual(catalog["synced_at"], SYNCED_AT)
            expected_popular = build.set_dict_version(
                (build.BAMBOO / "BambooPopular.dict.yaml").read_text(encoding="utf-8"),
                "BambooPopular.dict.yaml",
            ).encode("utf-8")
            for item in catalog["dicts"]:
                data = (out / "dicts" / f"{item['id']}.dict.yaml").read_bytes()
                self.assertEqual(sync_dicts._sha256(data), item["sha256"])
                if item["id"] == "BambooPopular":
                    self.assertEqual(data, expected_popular)
                else:
                    self.assertEqual(data, blobs[item["id"]])
            self.assertEqual(json.loads((out / "catalog.json").read_text(encoding="utf-8")), catalog)
            self.assertNotIn("{{", (out / "README.md").read_text(encoding="utf-8"))
            with self.assertRaisesRegex(sync_dicts.SyncError, "输出目录"):
                sync_dicts.refresh_extra_tree(out, current)

    def test_workflow_publishes_all_branches_to_github_and_cnb(self):
        text = (ROOT / ".github" / "workflows" / "sync-dicts.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "43 19 * * *"', text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("sync_dicts.py fetch", text)
        self.assertIn("sync_dicts.py apply", text)
        self.assertIn("CNB_REPO: renwei.co/Bamboo_wanxiang", text)
        self.assertIn("secrets.CNB_TOKEN", text)
        self.assertIn('"$SOURCE_SHA:refs/heads/source"', text)
        self.assertIn('"$MAIN_SHA:refs/heads/main"', text)
        self.assertIn('"$EXTRA_SHA:refs/heads/extra-dicts"', text)
        self.assertEqual(text.count("git push --atomic"), 2)
        self.assertEqual(build.SYNC_WORKFLOW_FILE, ".github/workflows/sync-dicts.yml")


if __name__ == "__main__":
    unittest.main()
