#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/sync_sogou.py 的本地测试：解析校验、去重、写缓存与幂等写出（不联网）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build  # noqa: E402
import sync_sogou  # noqa: E402


def sample_raw(version="2026.12.29", entries=None):
    entries = entries if entries is not None else [
        ("你好世界", "ni hao shi jie"),
        ("内卷", "nei juan"),
        ("摆烂", "bai lan"),
        ("破防", "po fang"),
    ]
    head = [
        "# Sogou popular words",
        "---",
        "name: luna_pinyin.sogoupopular",
        f'version: "{version}"',
        "sort: by_weight",
        "use_preset_vocabulary: true",
        "...",
    ]
    body = [f"{word}\t{pinyin}" for word, pinyin in entries]
    return ("\n".join(head + body) + "\n").encode("utf-8")


def builtin_text(lines):
    return ("---\nname: x\n...\n" + "\n".join(lines) + "\n").encode("utf-8")


class SyncSogouParseTest(unittest.TestCase):
    def test_parse_source_header_and_entries(self):
        raw = sample_raw()
        info, entries = sync_sogou.parse_source(raw)
        self.assertEqual(info["version"], "2026.12.29")
        self.assertEqual(info["word_count"], 4)
        self.assertEqual(info["size"], len(raw))
        self.assertEqual(entries[0], ("你好世界", "ni hao shi jie"))
        self.assertEqual(entries[-1], ("破防", "po fang"))

    def test_parse_source_rejects_bad_formats(self):
        good = sample_raw()
        bad_cases = {
            "bom": b"\xef\xbb\xbf" + good,
            "crlf": good.replace(b"\n", b"\r\n"),
            "no-end": good.replace(b"\n...\n", b"\n"),
            "no-version": good.replace(b'version: "2026.12.29"\n', b""),
            "three-cols": good.replace("破防\tpo fang".encode(), "破防\tpo fang\t100".encode()),
            "upper-pinyin": good.replace("po fang".encode(), "Po Fang".encode()),
            "tone-pinyin": good.replace("po fang".encode(), "pò fàng".encode()),
            "syllable-mismatch": good.replace("po fang".encode(), "po fang fang".encode()),
            "duplicate-word": good + "破防\tpo fang\n".encode(),
            "body-comment": good + b"# comment\n",
        }
        for name, raw in bad_cases.items():
            with self.subTest(name=name):
                with self.assertRaises(sync_sogou.SogouError):
                    sync_sogou.parse_source(raw)


class SyncSogouCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sogou-test-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))

    def test_fetch_writes_cache_and_refuses_nonempty_dir(self):
        with mock.patch.object(sync_sogou, "_http_get", return_value=sample_raw()) as http_get:
            snapshot = sync_sogou.fetch(self.tmp / "cache")
        http_get.assert_called_once()
        self.assertEqual(snapshot["format"], sync_sogou.SNAPSHOT_FORMAT)
        self.assertEqual(snapshot["word_count"], 4)
        loaded = sync_sogou.load_cache_snapshot(self.tmp / "cache")
        self.assertEqual(loaded["version"], "2026.12.29")
        self.assertEqual(loaded["_entries"][0][0], "你好世界")
        with self.assertRaises(sync_sogou.SogouError):
            sync_sogou.fetch(self.tmp / "cache")

    def test_fetch_failure_leaves_no_partial_cache(self):
        with mock.patch.object(sync_sogou, "_http_get", side_effect=sync_sogou.SogouError("boom")):
            with self.assertRaises(sync_sogou.SogouError):
                sync_sogou.fetch(self.tmp / "cache-fail")
        self.assertFalse((self.tmp / "cache-fail").exists())

    def test_cache_byte_mismatch_is_rejected(self):
        with mock.patch.object(sync_sogou, "_http_get", return_value=sample_raw()):
            sync_sogou.fetch(self.tmp / "cache")
        (self.tmp / "cache" / "source.dict.yaml").write_bytes(sample_raw(entries=[("内卷", "nei juan")]))
        with self.assertRaises(sync_sogou.SogouError):
            sync_sogou.load_cache_snapshot(self.tmp / "cache")


class SyncSogouPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sogou-plan-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.cache = self.tmp / "cache"
        with mock.patch.object(sync_sogou, "_http_get", return_value=sample_raw()):
            sync_sogou.fetch(self.cache)
        self.builtin = self.tmp / "builtins"
        self.builtin.mkdir()
        for dict_id in sync_sogou.DEDUPE_DICT_IDS:
            data = builtin_text(["内卷\tnei juan", "摆烂\tbai lan"] if dict_id == "jichu" else ["无关\twu guan"])
            (self.builtin / f"{dict_id}.dict.yaml").write_bytes(data)
        # 简码/英文等即使同词也不参与去重。
        (self.builtin / "abbrev.en.dict.yaml").write_bytes(b"x")
        (self.builtin / "en.dict.yaml").write_bytes(builtin_text(["破防\tpo fang"]))
        (self.builtin / "mixed.dict.yaml").write_bytes(builtin_text(["你好世界\tni hao shi jie"]))
        (self.builtin / "abbrev.dict.yaml").write_bytes(builtin_text(["破防\tpf"]))
        (self.builtin / "t9_abbrev.dict.yaml").write_bytes(builtin_text(["破防\t34"]))

    def test_plan_dedupes_only_normal_full_pinyin_dicts(self):
        result, data = sync_sogou.plan(self.cache, self.builtin)
        text = data.decode("utf-8")
        body = text.split("\n...\n", 1)[1]
        words = [line.split("\t")[0] for line in body.splitlines()]
        self.assertEqual(words, ["你好世界", "破防"])
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["kept"], 2)
        self.assertEqual(result["removed"], 2)
        self.assertIn("name: BambooPopular", text)
        self.assertIn(f'version: "{build.read_version()}"', text)
        self.assertEqual(result["sha256"], sync_sogou._sha256(data))

    def test_apply_writes_once_then_is_idempotent(self):
        with mock.patch.object(build, "ROOT", self.tmp / "root"):
            target = self.tmp / "root" / sync_sogou.OUT_REL
            target.parent.mkdir(parents=True)
            first = sync_sogou.apply(self.cache, self.builtin, write=True)
            self.assertTrue(first["changed"])
            written = target.read_bytes()
            second = sync_sogou.apply(self.cache, self.builtin, write=True)
            self.assertFalse(second["changed"])
            self.assertEqual(target.read_bytes(), written)
            self.assertEqual(second["sha256"], sync_sogou._sha256(written))

    def test_missing_dedupe_dict_is_rejected(self):
        (self.builtin / "zi.dict.yaml").write_bytes(b"x")
        (self.builtin / "yiren.dict.yaml").unlink()
        with self.assertRaises(sync_sogou.SogouError):
            sync_sogou.plan(self.cache, self.builtin)


if __name__ == "__main__":
    unittest.main()
