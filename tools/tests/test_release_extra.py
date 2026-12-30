"""release_extra 的本地测试：FakeWorld 模拟 GitHub REST、CNB OpenAPI 与双端公开下载。"""

import copy
import json
import re
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import release_extra as rex  # noqa: E402
import build  # noqa: E402

GH_SITE = "https://github.com/renwei0416-maker/Bamboo_wanxiang"
GH_API = "https://api.github.com/repos/renwei0416-maker/Bamboo_wanxiang"
GH_UPLOAD = "https://uploads.github.com/repos/renwei0416-maker/Bamboo_wanxiang"
CNB_SITE = "https://cnb.cool/renwei.co/Bamboo_wanxiang"
CNB_API = "https://api.cnb.cool/renwei.co/Bamboo_wanxiang"
CNB_PUT_PREFIX = "https://upload.cnb.example/"
CNB_VERIFY_PREFIX = "https://api.cnb.example/verify/"

D1, D2, D3 = "20260115", "20260116", "20260117"
TS1, TS2, TS3 = "2026-01-15T00:00:00Z", "2026-01-16T00:00:00Z", "2026-01-17T00:00:00Z"
COMMIT1, COMMIT2 = "a" * 40, "b" * 40
EXTRA_NAMES = {dict_id: dict_id for dict_id in rex.sync_dicts.EXTRA_DICT_IDS}
MANIFEST_TOP_KEYS = {"format", "digest", "tag", "generated_at", "license", "upstream", "entries"}
ENTRY_KEYS = {"id", "name", "path", "size", "sha256", "asset", "urls"}
RELEASE_FILES = ["LICENSE", "NOTICE.md", "catalog.json", rex.MANIFEST_NAME]


def _json_response(status, obj):
    return rex.HttpResponse(status, {}, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


class FakeWorld:
    """内存中的双端 Release 服务；request 的签名与 UrllibTransport 一致。"""

    def __init__(self):
        self.releases = {"github": {}, "cnb": {}}
        self.latest = {"github": None, "cnb": None}
        self.next_id = {"github": 1000, "cnb": 1000}
        self.requests = []
        self.before = None
        self.pending = {}
        self.counter = 0

    def writes(self, key=None):
        return [r for r in self.requests if r["method"] != "GET" and (key is None or r["platform"] == key)]

    @staticmethod
    def _platform(url):
        if url.startswith(("https://github.com/", "https://api.github.com/", "https://uploads.github.com/")):
            return "github"
        return "cnb"

    def request(self, method, url, headers=None, data=None, timeout=60):
        headers = dict(headers or {})
        platform = self._platform(url)
        self.requests.append({"method": method, "url": url, "headers": headers, "data": data, "platform": platform})
        if self.before is not None:
            self.before(self, method, url, headers, data)
        if platform == "github":
            if url.startswith(GH_UPLOAD):
                return self._github_upload(method, url, headers, data)
            if url.startswith(GH_API):
                return self._github_api(method, url, headers, data)
            prefix = GH_SITE + "/releases/"
            self.assert_prefix(url, prefix)
            return self._public("github", url[len(prefix):])
        if url.startswith(CNB_API):
            return self._cnb_api(method, url, headers, data)
        if url.startswith(CNB_PUT_PREFIX):
            return self._cnb_put(method, url, headers, data)
        if url.startswith(CNB_VERIFY_PREFIX):
            return self._cnb_verify(method, url, headers)
        prefix = CNB_SITE + "/-/releases/"
        self.assert_prefix(url, prefix)
        return self._public("cnb", url[len(prefix):])

    @staticmethod
    def assert_prefix(url, prefix):
        if not url.startswith(prefix):
            raise AssertionError(f"unexpected public URL: {url}")

    # --- 公开下载 ---

    def _public(self, key, rest):
        if rest.startswith("latest/download/"):
            tag = self.latest[key]
            name = rest[len("latest/download/"):]
        elif rest.startswith("download/"):
            tag, name = rest[len("download/"):].split("/", 1)
        else:
            raise AssertionError(f"unexpected public URL suffix: {rest}")
        if not tag:
            return _json_response(404, {"message": "Not Found"})
        rel = self.releases[key].get(tag)
        if rel is None or name not in rel["assets"]:
            return _json_response(404, {"message": "Not Found"})
        return rex.HttpResponse(200, {}, rel["assets"][name])

    # --- 序列化 ---

    def _gh_json(self, tag, rel):
        return {
            "id": rel["id"],
            "tag_name": tag,
            "name": rel["name"],
            "body": rel["body"],
            "draft": False,
            "prerelease": False,
            "assets": [
                {"name": name, "size": len(data), "state": "uploaded", "digest": "sha256:" + rex.sha256_hex(data)}
                for name, data in rel["assets"].items()
            ],
        }

    def _cnb_json(self, tag, rel):
        return {
            "id": rel["id"],
            "tag_name": tag,
            "name": rel["name"],
            "body": rel["body"],
            "draft": False,
            "prerelease": False,
            "assets": [
                {
                    "name": name,
                    "size": len(data),
                    "state": "uploaded",
                    "hash_algo": "sha256",
                    "hash_value": rex.sha256_hex(data),
                }
                for name, data in rel["assets"].items()
            ],
        }

    # --- GitHub ---

    def _github_api(self, method, url, headers, data):
        path = url[len(GH_API):]
        if method != "GET" and headers.get("Authorization") != "Bearer test-gh":
            return _json_response(401, {"message": "Bad credentials"})
        if path == "/releases" and method == "POST":
            body = json.loads(data.decode("utf-8"))
            tag = body["tag_name"]
            if tag in self.releases["github"]:
                return _json_response(422, {"message": "already_exists"})
            rid = self.next_id["github"]
            self.next_id["github"] += 1
            rel = {"id": rid, "name": body.get("name"), "body": body.get("body"), "target": body.get("target_commitish"), "assets": {}}
            self.releases["github"][tag] = rel
            if body.get("make_latest") == "true":
                self.latest["github"] = tag
            return _json_response(201, self._gh_json(tag, rel))
        if path.startswith("/releases/tags/") and method == "GET":
            tag = urllib.parse.unquote(path[len("/releases/tags/"):])
            rel = self.releases["github"].get(tag)
            if rel is None:
                return _json_response(404, {"message": "Not Found"})
            return _json_response(200, self._gh_json(tag, rel))
        match = re.fullmatch(r"/releases/(\d+)", path)
        if match and method == "PATCH":
            rid = int(match.group(1))
            body = json.loads(data.decode("utf-8"))
            for tag, rel in self.releases["github"].items():
                if rel["id"] == rid:
                    if body.get("make_latest") == "true":
                        self.latest["github"] = tag
                    return _json_response(200, self._gh_json(tag, rel))
            return _json_response(404, {"message": "Not Found"})
        raise AssertionError(f"unexpected GitHub API call: {method} {url}")

    def _github_upload(self, method, url, headers, data):
        if headers.get("Authorization") != "Bearer test-gh":
            return _json_response(401, {"message": "Bad credentials"})
        if method != "POST":
            raise AssertionError(f"unexpected GitHub upload method: {method}")
        parts = urllib.parse.urlsplit(url)
        match = re.fullmatch(r"/repos/renwei0416-maker/Bamboo_wanxiang/releases/(\d+)/assets", parts.path)
        if match is None:
            raise AssertionError(f"unexpected GitHub upload URL: {url}")
        rid = int(match.group(1))
        name = urllib.parse.parse_qs(parts.query)["name"][0]
        target = None
        for tag, rel in self.releases["github"].items():
            if rel["id"] == rid:
                target = (tag, rel)
                break
        if target is None:
            return _json_response(404, {"message": "Not Found"})
        _, rel = target
        if name in rel["assets"]:
            return _json_response(422, {"message": "already_exists"})
        rel["assets"][name] = data
        return _json_response(
            201,
            {"name": name, "size": len(data), "state": "uploaded", "digest": "sha256:" + rex.sha256_hex(data)},
        )

    # --- CNB ---

    def _cnb_api(self, method, url, headers, data):
        if headers.get("Authorization") != "Bearer test-cnb":
            return _json_response(401, {"error": "unauthorized"})
        path = url[len(CNB_API):]
        if path == "/-/releases" and method == "POST":
            body = json.loads(data.decode("utf-8"))
            tag = body["tag_name"]
            if tag in self.releases["cnb"]:
                return _json_response(409, {"error": "tag exists"})
            rid = self.next_id["cnb"]
            self.next_id["cnb"] += 1
            rel = {"id": rid, "name": body.get("name"), "body": body.get("body"), "target": body.get("target_commitish"), "assets": {}}
            self.releases["cnb"][tag] = rel
            if body.get("make_latest") == "true":
                self.latest["cnb"] = tag
            return _json_response(201, self._cnb_json(tag, rel))
        if path.startswith("/-/releases/tags/") and method == "GET":
            tag = urllib.parse.unquote(path[len("/-/releases/tags/"):])
            rel = self.releases["cnb"].get(tag)
            if rel is None:
                return _json_response(404, {"error": "not found"})
            return _json_response(200, self._cnb_json(tag, rel))
        match = re.fullmatch(r"/-/releases/(\d+)", path)
        if match and method == "PATCH":
            rid = int(match.group(1))
            body = json.loads(data.decode("utf-8"))
            for tag, rel in self.releases["cnb"].items():
                if rel["id"] == rid:
                    if body.get("make_latest") == "true":
                        self.latest["cnb"] = tag
                    return _json_response(200, self._cnb_json(tag, rel))
            return _json_response(404, {"error": "not found"})
        match = re.fullmatch(r"/-/releases/(\d+)/asset-upload-url", path)
        if match and method == "POST":
            rid = int(match.group(1))
            body = json.loads(data.decode("utf-8"))
            rel = None
            for item in self.releases["cnb"].values():
                if item["id"] == rid:
                    rel = item
                    break
            if rel is None:
                return _json_response(404, {"error": "release not found"})
            name = body["asset_name"]
            if name in rel["assets"] and not body.get("overwrite"):
                return _json_response(409, {"error": "asset exists"})
            self.counter += 1
            token = f"tok-{self.counter}"
            self.pending[token] = {"release_id": rid, "name": name, "size": body["size"], "data": None}
            return _json_response(
                201,
                {
                    "upload_url": CNB_PUT_PREFIX + token,
                    "verify_url": CNB_VERIFY_PREFIX + token,
                    "expires_in_sec": 600,
                },
            )
        raise AssertionError(f"unexpected CNB API call: {method} {url}")

    def _cnb_put(self, method, url, headers, data):
        if method != "PUT":
            raise AssertionError(f"unexpected CNB upload method: {method}")
        if "Authorization" in headers:
            return rex.HttpResponse(400, {}, b"upload URL must not receive Authorization")
        token = url[len(CNB_PUT_PREFIX):]
        pending = self.pending.get(token)
        if pending is None:
            return rex.HttpResponse(404, {}, b"")
        if len(data) != pending["size"]:
            return rex.HttpResponse(400, {}, b"size mismatch")
        pending["data"] = data
        return rex.HttpResponse(200, {}, b"")

    def _cnb_verify(self, method, url, headers):
        if headers.get("Authorization") != "Bearer test-cnb":
            return _json_response(401, {"error": "unauthorized"})
        if method != "POST":
            raise AssertionError(f"unexpected CNB verify method: {method}")
        token = url[len(CNB_VERIFY_PREFIX):]
        pending = self.pending.get(token)
        if pending is None or pending["data"] is None:
            return _json_response(400, {"error": "not uploaded"})
        for rel in self.releases["cnb"].values():
            if rel["id"] == pending["release_id"]:
                rel["assets"][pending["name"]] = pending["data"]
                return _json_response(200, {"ok": True})
        return _json_response(404, {"error": "release not found"})


class ExtraFixture:
    """临时 extra-dicts 树，格式与 tools/sync_dicts.py 写出的目录一致。"""

    def __init__(self, root: Path):
        self.root = root
        self.versions = {dict_id: 1 for dict_id in rex.sync_dicts.EXTRA_DICT_IDS}
        self.names = dict(EXTRA_NAMES)
        self.commit = "e" * 40
        (root / "dicts").mkdir(parents=True)
        (root / "LICENSE").write_bytes("CC BY 4.0 test license text\n".encode("utf-8"))
        (root / "NOTICE.md").write_bytes("# NOTICE\n测试署名\n".encode("utf-8"))
        for dict_id in rex.sync_dicts.EXTRA_DICT_IDS:
            (root / "dicts" / f"{dict_id}.dict.yaml").write_bytes(self.data(dict_id))
        self.write_catalog(synced_at="2026-12-29T19:43:00Z")

    def data(self, dict_id):
        return f"# {dict_id} 词库\n{dict_id}\t{self.versions[dict_id]}\n".encode("utf-8") * 2

    def write_catalog(self, synced_at="2026-12-29T19:43:00Z"):
        dicts = []
        for dict_id in rex.sync_dicts.EXTRA_DICT_IDS:
            data = (self.root / "dicts" / f"{dict_id}.dict.yaml").read_bytes()
            dicts.append(
                {
                    "id": dict_id,
                    "name": self.names[dict_id],
                    "path": f"dicts/{dict_id}.dict.yaml",
                    "size": len(data),
                    "sha256": rex.sha256_hex(data),
                }
            )
        catalog = {
            "format": rex.sync_dicts.EXTRA_CATALOG_FORMAT,
            "branch": "extra-dicts",
            "repository_url": "https://github.com/amzxyz/rime-wanxiang-data",
            "ref": "wanxiang",
            "upstream_repository": "amzxyz/rime-wanxiang-data",
            "upstream_commit": self.commit,
            "synced_at": synced_at,
            "license": "CC-BY-4.0",
            "dicts": dicts,
        }
        (self.root / "catalog.json").write_bytes((json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        self.catalog = catalog

    def bump(self, dict_id, synced_at=None):
        self.versions[dict_id] += 1
        (self.root / "dicts" / f"{dict_id}.dict.yaml").write_bytes(self.data(dict_id))
        self.write_catalog(synced_at=synced_at or self.catalog["synced_at"])


class ReleaseExtraTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="release-extra-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fx = ExtraFixture(self.tmp / "extra-dicts")

    def make_world(self):
        world = FakeWorld()
        self.world = world
        self.client = rex.ReleaseClient(transport=world, github_token="test-gh", cnb_token="test-cnb", sleep=lambda seconds: None)
        self.logs = []
        self.log = self.logs.append
        return world

    def publish(self, date, stamp, **kwargs):
        kwargs.setdefault("target_commit", COMMIT1)
        return rex.publish_extra(self.fx.root, date=date, generated_at=stamp, client=self.client, log=self.log, **kwargs)

    def latest_manifest(self, key):
        tag = self.world.latest[key]
        self.assertIsNotNone(tag)
        return json.loads(self.world.releases[key][tag]["assets"][rex.MANIFEST_NAME].decode("utf-8"))

    def assert_manifest_served(self, manifest):
        for entry in manifest["entries"]:
            for key in ("github", "cnb"):
                url = entry["urls"][key]
                resp = self.client.transport.request("GET", url, headers={}, data=None, timeout=60)
                self.assertEqual(resp.status, 200, url)
                self.assertEqual(len(resp.body), entry["size"], url)
                self.assertEqual(rex.sha256_hex(resp.body), entry["sha256"], url)

    # ---------- 本地构建与校验 ----------

    def test_build_local_contract(self):
        self.make_world()
        out = self.tmp / "out"
        info = rex.build_extra(self.fx.root, out, date=D1, generated_at=TS1)
        src = rex.load_extra(self.fx.root)
        self.assertEqual(info["digest"], src.digest)
        self.assertEqual(info["tag"], f"extra-d{D1}-{src.digest[:12]}")
        self.assertEqual(info["date"], D1)
        self.assertEqual(info["generated_at"], TS1)
        raw = (out / rex.MANIFEST_NAME).read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
        self.assertEqual(raw, rex.manifest_to_bytes(manifest))
        self.assertEqual(rex.parse_manifest(raw), manifest)
        self.assertEqual(set(manifest), MANIFEST_TOP_KEYS)
        self.assertEqual(manifest["format"], "bamboo.wanxiang.extra-manifest/1")
        self.assertEqual(manifest["digest"], src.digest)
        self.assertEqual(manifest["tag"], info["tag"])
        self.assertEqual(manifest["generated_at"], TS1)
        self.assertEqual(manifest["license"], "CC-BY-4.0")
        self.assertEqual(
            manifest["upstream"],
            {
                "repository": "amzxyz/rime-wanxiang-data",
                "ref": "wanxiang",
                "commit": "e" * 40,
                "synced_at": "2026-12-29T19:43:00Z",
            },
        )
        entries = manifest["entries"]
        self.assertEqual([entry["id"] for entry in entries], sorted(rex.sync_dicts.EXTRA_DICT_IDS))
        self.assertEqual(len(entries), 7)
        sources = {item["id"]: item for item in src.entries}
        for entry in entries:
            source = sources[entry["id"]]
            self.assertEqual(set(entry), ENTRY_KEYS)
            self.assertEqual(entry["name"], EXTRA_NAMES[entry["id"]])
            self.assertEqual(entry["path"], f"dicts/{entry['id']}.dict.yaml")
            self.assertEqual(entry["size"], len(source["data"]))
            self.assertEqual(entry["sha256"], rex.sha256_hex(source["data"]))
            self.assertEqual(entry["asset"], f"{entry['id']}-{entry['sha256'][:12]}.dict.yaml")
            self.assertEqual(
                entry["urls"],
                {
                    "github": f"{GH_SITE}/releases/download/{info['tag']}/{entry['asset']}",
                    "cnb": f"{CNB_SITE}/-/releases/download/{info['tag']}/{entry['asset']}",
                },
            )
            self.assertEqual((out / entry["asset"]).read_bytes(), source["data"])
            self.assertEqual(rex.sha256_file(out / entry["asset"]), entry["sha256"])
        self.assertEqual((out / "LICENSE").read_bytes(), (self.fx.root / "LICENSE").read_bytes())
        self.assertEqual((out / "NOTICE.md").read_bytes(), (self.fx.root / "NOTICE.md").read_bytes())
        self.assertEqual((out / "catalog.json").read_bytes(), (self.fx.root / "catalog.json").read_bytes())
        expected_names = {entry["asset"] for entry in entries} | set(RELEASE_FILES)
        self.assertEqual({path.name for path in out.iterdir()}, expected_names)
        self.assertEqual(len(info["files"]), 11)
        self.assertEqual({item["name"] for item in info["files"]}, expected_names)
        self.assertEqual(self.world.requests, [])
        with self.assertRaises(rex.ReleaseError):
            rex.build_extra(self.fx.root, out, date=D1, generated_at=TS1)

    def test_build_rejects_tampered_source(self):
        out = self.tmp / "out"
        target = self.fx.root / "dicts" / "shici.dict.yaml"
        target.write_bytes(target.read_bytes() + b"x")
        with self.assertRaises(rex.ReleaseError) as ctx:
            rex.build_extra(self.fx.root, out, date=D1, generated_at=TS1)
        self.assertIn("shici", str(ctx.exception))
        self.assertFalse(out.exists())

    def test_catalog_validation(self):
        bad = copy.deepcopy(self.fx.catalog)
        bad["dicts"] = bad["dicts"][:-1]
        (self.fx.root / "catalog.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(rex.ReleaseError):
            rex.load_extra(self.fx.root)
        bad = copy.deepcopy(self.fx.catalog)
        bad["dicts"][0]["id"] = "unknown"
        (self.fx.root / "catalog.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(rex.ReleaseError):
            rex.load_extra(self.fx.root)
        bad = copy.deepcopy(self.fx.catalog)
        bad["dicts"][0]["sha256"] = "0" * 64
        (self.fx.root / "catalog.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(rex.ReleaseError):
            rex.load_extra(self.fx.root)

    def test_digest_ignores_upstream_metadata_but_not_name_or_content(self):
        original = rex.load_extra(self.fx.root).digest
        self.fx.commit = "f" * 40
        self.fx.write_catalog(synced_at="2026-12-30T00:00:00Z")
        moved = rex.load_extra(self.fx.root)
        self.assertEqual(moved.digest, original)
        self.assertEqual(moved.upstream["commit"], "f" * 40)
        self.fx.names["shici"] = "诗词二版"
        self.fx.write_catalog(synced_at="2026-12-30T00:00:00Z")
        renamed = rex.load_extra(self.fx.root)
        self.assertNotEqual(renamed.digest, original)
        self.fx.bump("shici")
        changed = rex.load_extra(self.fx.root)
        self.assertNotEqual(changed.digest, renamed.digest)
        self.assertNotEqual(changed.digest, original)

    def test_date_and_stamp_rules(self):
        moment = datetime(2026, 1, 1, 16, 30, tzinfo=timezone.utc)
        self.assertEqual(rex.shanghai_date(moment), "20260102")
        self.assertEqual(rex.resolve_date(None, now=moment), "20260102")
        self.assertEqual(rex.resolve_date("", now=moment), "20260102")
        self.assertEqual(rex.resolve_date("20260115"), "20260115")
        for bad in ("2026-01-15", "2026011", "20261301", "20260230", "abcdefgh"):
            with self.subTest(bad=bad):
                with self.assertRaises(rex.ReleaseError):
                    rex.resolve_date(bad)
        self.assertEqual(rex.resolve_generated_at("2026-01-15T00:00:00Z"), "2026-01-15T00:00:00Z")
        for bad in ("2026-01-15 00:00:00", "2026-01-15T00:00:00+08:00", "2026-13-01T00:00:00Z"):
            with self.subTest(bad=bad):
                with self.assertRaises(rex.ReleaseError):
                    rex.resolve_generated_at(bad)

    def test_tampered_manifest_rejected(self):
        out = self.tmp / "out"
        rex.build_extra(self.fx.root, out, date=D1, generated_at=TS1)
        raw = (out / rex.MANIFEST_NAME).read_bytes()
        healthy = json.loads(raw.decode("utf-8"))
        self.assertEqual(rex.parse_manifest(raw)["digest"], healthy["digest"])
        variants = []

        def push(mutate):
            item = copy.deepcopy(healthy)
            mutate(item)
            variants.append(item)

        push(lambda m: m["entries"][0].__setitem__("size", m["entries"][0]["size"] + 1))
        push(lambda m: m["entries"][0].__setitem__("name", m["entries"][0]["name"] + "!"))
        push(lambda m: m["entries"][0]["urls"].__setitem__("github", m["entries"][0]["urls"]["github"].replace("https://", "http://")))
        push(lambda m: m["entries"][0]["urls"].__setitem__("cnb", m["entries"][0]["urls"]["github"]))
        push(lambda m: m["entries"][0].__setitem__("asset", "other.dict.yaml"))
        push(lambda m: m["entries"][0]["urls"].pop("cnb"))
        push(lambda m: m.__setitem__("digest", ("0" if m["digest"][0] != "0" else "1") + m["digest"][1:]))
        push(lambda m: m.__setitem__("tag", "extra-d20260115-" + ("0" * 12 if m["digest"][:12] != "0" * 12 else "1" * 12)))
        push(lambda m: m.__setitem__("format", "bamboo.wanxiang.extra-manifest/2"))
        push(lambda m: m.__setitem__("entries", m["entries"][:-1]))
        push(lambda m: m["entries"].append(copy.deepcopy(m["entries"][0])))
        push(lambda m: m.pop("upstream"))
        for index, variant in enumerate(variants):
            with self.subTest(index=index):
                with self.assertRaises(rex.ReleaseError):
                    rex.parse_manifest((json.dumps(variant, ensure_ascii=False) + "\n").encode("utf-8"), f"variant-{index}")

    # ---------- 发布流程 ----------

    def test_first_publish_then_unchanged_noop(self):
        self.make_world()
        r1 = self.publish(D1, TS1)
        self.assertEqual(r1["state"], "published")
        self.assertEqual(r1["mode"], "full")
        self.assertEqual(r1["reused_ids"], [])
        self.assertEqual(r1["tag"], f"extra-d{D1}-{r1['digest'][:12]}")
        manifest = r1["manifest"]
        for key in ("github", "cnb"):
            self.assertEqual(list(self.world.releases[key]), [r1["tag"]])
            self.assertEqual(self.world.latest[key], r1["tag"])
            rel = self.world.releases[key][r1["tag"]]
            self.assertEqual(rel["target"], COMMIT1)
            asset_names = {entry["asset"] for entry in manifest["entries"]}
            self.assertEqual(set(rel["assets"]), asset_names | set(RELEASE_FILES))
            self.assertIn("万象扩展词库", rel["name"])
            self.assertIn(r1["digest"][:12], rel["body"])
            report = r1["platforms"][key]
            self.assertEqual(report["action"], "publish")
            self.assertTrue(report["latest"])
            self.assertEqual(report["materialized_tags"], [])
            self.assertEqual(report["present"], [])
            self.assertEqual(report["uploaded"], [entry["asset"] for entry in manifest["entries"]] + RELEASE_FILES)
            self.assertEqual(self.latest_manifest(key), manifest)
            self.assertEqual(rel["assets"][rex.MANIFEST_NAME], rex.manifest_to_bytes(manifest))
        self.assert_manifest_served(manifest)
        before = len(self.world.requests)
        releases_before = copy.deepcopy(self.world.releases)
        r2 = self.publish(D2, TS2)
        self.assertEqual(r2["state"], "unchanged")
        self.assertEqual(r2["tag"], r1["tag"])
        self.assertEqual(r2["digest"], r1["digest"])
        self.assertEqual(r2["platforms"], {})
        self.assertEqual(self.world.latest, {"github": r1["tag"], "cnb": r1["tag"]})
        self.assertEqual(self.world.releases, releases_before)
        added = self.world.requests[before:]
        self.assertEqual(len(added), 2)
        self.assertTrue(all(req["method"] == "GET" for req in added))
        self.assertTrue(all(req["url"].endswith("/download/" + rex.MANIFEST_NAME) for req in added))

    def test_delta_reuses_unchanged_assets_and_preserves_old_release(self):
        self.make_world()
        r1 = self.publish(D1, TS1)
        tag1 = r1["tag"]
        old_gh = copy.deepcopy(self.world.releases["github"][tag1])
        old_cnb = copy.deepcopy(self.world.releases["cnb"][tag1])
        self.fx.bump("shici")
        r2 = self.publish(D2, TS2)
        tag2 = r2["tag"]
        self.assertEqual(r2["state"], "published")
        self.assertEqual(r2["mode"], "delta")
        self.assertNotEqual(tag2, tag1)
        self.assertNotEqual(r2["digest"], r1["digest"])
        self.assertEqual(r2["reused_ids"], sorted(set(rex.sync_dicts.EXTRA_DICT_IDS) - {"shici"}))
        m1, m2 = r1["manifest"], r2["manifest"]
        old_entries = {entry["id"]: entry for entry in m1["entries"]}
        new_entries = {entry["id"]: entry for entry in m2["entries"]}
        old_manifest = {key: copy.deepcopy(self.world.releases[key][tag1]) for key in ("github", "cnb")}
        for key in ("github", "cnb"):
            self.assertEqual(set(self.world.releases[key]), {tag1, tag2})
            self.assertEqual(self.world.latest[key], tag2)
            new_rel = self.world.releases[key][tag2]
            self.assertEqual(new_rel["target"], COMMIT1)
            shici_asset = new_entries["shici"]["asset"]
            self.assertEqual(set(new_rel["assets"]), {shici_asset} | set(RELEASE_FILES))
            self.assertEqual(r2["platforms"][key]["uploaded"], [shici_asset] + RELEASE_FILES)
            unchanged_assets = [entry["asset"] for entry in m2["entries"] if entry["id"] != "shici"]
            self.assertEqual(r2["platforms"][key]["present"], unchanged_assets)
            self.assertEqual(self.latest_manifest(key), m2)
        self.assertEqual(self.world.releases["github"][tag1], old_gh)
        self.assertEqual(self.world.releases["github"][tag1], old_manifest["github"])
        self.assertEqual(self.world.releases["cnb"][tag1], old_cnb)
        self.assertEqual(self.world.releases["cnb"][tag1], old_manifest["cnb"])
        for dict_id, entry in new_entries.items():
            if dict_id == "shici":
                self.assertNotEqual(entry["sha256"], old_entries[dict_id]["sha256"])
                self.assertIn(f"/{tag2}/", entry["urls"]["github"])
                self.assertIn(f"/{tag2}/", entry["urls"]["cnb"])
            else:
                self.assertEqual(entry["urls"], old_entries[dict_id]["urls"])
                self.assertIn(f"/{tag1}/", entry["urls"]["github"])
                self.assertIn(f"/{tag1}/", entry["urls"]["cnb"])
            self.assertEqual(rex._parse_asset_url("github", entry["urls"]["github"])[1], entry["asset"])
            self.assertEqual(rex._parse_asset_url("cnb", entry["urls"]["cnb"])[1], entry["asset"])
        self.assertEqual(
            self.world.releases["github"][tag2]["assets"][rex.MANIFEST_NAME],
            self.world.releases["cnb"][tag2]["assets"][rex.MANIFEST_NAME],
        )
        self.assert_manifest_served(m2)
        r3 = self.publish(D2, TS2)
        self.assertEqual(r3["state"], "unchanged")
        self.assertEqual(r3["tag"], tag2)

    def test_name_only_change_publishes_new_version(self):
        self.make_world()
        r1 = self.publish(D1, TS1)
        self.fx.names["yaopin"] = "药品二版"
        self.fx.write_catalog(synced_at="2026-12-30T00:00:00Z")
        r2 = self.publish(D2, TS2)
        self.assertEqual(r2["state"], "published")
        self.assertEqual(r2["mode"], "delta")
        self.assertNotEqual(r2["digest"], r1["digest"])
        self.assertEqual(r2["reused_ids"], sorted(set(rex.sync_dicts.EXTRA_DICT_IDS) - {"yaopin"}))
        new_entry = next(entry for entry in r2["manifest"]["entries"] if entry["id"] == "yaopin")
        old_entry = next(entry for entry in r1["manifest"]["entries"] if entry["id"] == "yaopin")
        self.assertEqual(new_entry["name"], "药品二版")
        self.assertEqual(new_entry["sha256"], old_entry["sha256"])
        self.assertEqual(new_entry["asset"], old_entry["asset"])
        self.assertIn(new_entry["asset"], r2["platforms"]["github"]["uploaded"])
        self.assertIn(new_entry["asset"], r2["platforms"]["cnb"]["uploaded"])
        self.assertIn(f"/{r2['tag']}/", new_entry["urls"]["github"])
        self.assertEqual(self.latest_manifest("github"), r2["manifest"])
        self.assert_manifest_served(r2["manifest"])

    def test_partial_failure_then_same_digest_repair(self):
        self.make_world()
        r1 = self.publish(D1, TS1)
        self.fx.bump("shici")
        plan = self.publish(D2, TS2, dry_run=True)
        self.assertEqual(plan["state"], "would-publish")
        self.assertEqual(plan["mode"], "delta")
        target_tag = plan["tag"]

        def fail_cnb(world, method, url, headers, data):
            if url.startswith(CNB_API) and method != "GET":
                raise ConnectionError("cnb unavailable (test)")

        self.world.before = fail_cnb
        with self.assertRaises(rex.ReleaseError) as ctx:
            self.publish(D2, TS2)
        self.world.before = None
        self.assertIn("cnb", str(ctx.exception).lower())
        self.assertEqual(self.world.latest["github"], target_tag)
        self.assertEqual(self.world.latest["cnb"], r1["tag"])
        self.assertNotIn(target_tag, self.world.releases["cnb"])
        gh_snapshot = copy.deepcopy(self.world.releases["github"])
        mark = len(self.world.requests)
        r2 = self.publish(D2, TS2)
        self.assertEqual(r2["state"], "repaired")
        self.assertEqual(r2["tag"], target_tag)
        self.assertEqual(r2["digest"], plan["digest"])
        self.assertEqual(list(r2["platforms"]), ["cnb"])
        self.assertEqual(r2["platforms"]["cnb"]["action"], "publish")
        self.assertEqual(self.world.releases["github"], gh_snapshot)
        gh_writes = [req for req in self.world.requests[mark:] if req["platform"] == "github" and req["method"] != "GET"]
        self.assertEqual(gh_writes, [])
        self.assertEqual(self.world.latest, {"github": target_tag, "cnb": target_tag})
        self.assertEqual(self.latest_manifest("cnb"), self.latest_manifest("github"))
        self.assertEqual(self.latest_manifest("cnb"), plan["manifest"])
        self.assertEqual(
            self.world.releases["cnb"][target_tag]["assets"][rex.MANIFEST_NAME],
            self.world.releases["github"][target_tag]["assets"][rex.MANIFEST_NAME],
        )
        self.assert_manifest_served(plan["manifest"])
        mark2 = len(self.world.requests)
        r3 = self.publish(D2, TS2)
        self.assertEqual(r3["state"], "unchanged")
        self.assertEqual([req for req in self.world.requests[mark2:] if req["method"] != "GET"], [])
        self.assertEqual(r3["tag"], target_tag)

    def test_repair_materializes_missing_history_assets_on_lagging_platform(self):
        self.make_world()
        r1 = self.publish(D1, TS1)
        tag1 = r1["tag"]
        self.fx.bump("shici")
        r2 = self.publish(D2, TS2)
        tag2 = r2["tag"]
        gh_t1_manifest = self.world.releases["github"][tag1]["assets"][rex.MANIFEST_NAME]
        removed = self.world.releases["cnb"].pop(tag1)
        self.assertIsNotNone(removed)
        self.world.latest["cnb"] = None
        self.assertEqual(self.world.latest["github"], tag2)
        mark = len(self.world.requests)
        r3 = self.publish(D2, TS2)
        self.assertEqual(r3["state"], "repaired")
        self.assertEqual(r3["tag"], tag2)
        self.assertEqual(list(r3["platforms"]), ["cnb"])
        cnb_report = r3["platforms"]["cnb"]
        self.assertEqual(cnb_report["materialized_tags"], [tag1])
        self.assertEqual(set(self.world.releases["cnb"]), {tag1, tag2})
        self.assertEqual(self.world.latest, {"github": tag2, "cnb": tag2})
        restored = self.world.releases["cnb"][tag1]["assets"]
        # 只物化当前 latest 清单仍引用的历史资产；已不再引用的旧版词库字节不重传。
        r1_entries = {entry["id"]: entry for entry in r1["manifest"]["entries"]}
        expected = {
            entry["asset"]: (self.fx.root / entry["path"]).read_bytes()
            for entry in r2["manifest"]["entries"]
            if rex._parse_asset_url("github", entry["urls"]["github"])[0] == tag1
        }
        self.assertEqual(len(expected), 6)
        self.assertNotIn(r1_entries["shici"]["asset"], restored)
        for name, data in expected.items():
            self.assertEqual(restored[name], data)
            self.assertIn(name, cnb_report["uploaded"])
        self.assertEqual(restored[rex.MANIFEST_NAME], gh_t1_manifest)
        self.assertIn(f"{tag1}/{rex.MANIFEST_NAME}", cnb_report["uploaded"])
        self.assertEqual(self.latest_manifest("cnb"), r2["manifest"])
        self.assertEqual(
            self.world.releases["cnb"][tag1]["assets"][rex.MANIFEST_NAME],
            self.world.releases["github"][tag1]["assets"][rex.MANIFEST_NAME],
        )
        self.assertEqual(len(self.world.releases["github"]), 2)
        self.assertEqual([req for req in self.world.requests[mark:] if req["platform"] == "github" and req["method"] != "GET"], [])
        self.assert_manifest_served(r2["manifest"])
        mark2 = len(self.world.requests)
        r4 = self.publish(D2, TS2)
        self.assertEqual(r4["state"], "unchanged")
        self.assertEqual([req for req in self.world.requests[mark2:] if req["method"] != "GET"], [])

    def test_full_resync_when_both_platforms_differ(self):
        self.make_world()
        r1 = self.publish(D1, TS1)
        self.fx.bump("shici")
        r2 = self.publish(D2, TS2)
        tag1, tag2 = r1["tag"], r2["tag"]
        self.world.releases["cnb"].pop(tag2)
        self.world.latest["cnb"] = tag1
        self.fx.bump("wuzhong")
        r3 = self.publish(D3, TS3)
        tag3 = r3["tag"]
        self.assertEqual(r3["state"], "published")
        self.assertEqual(r3["mode"], "full-resync")
        self.assertEqual(r3["reused_ids"], [])
        self.assertNotIn(tag3, (tag1, tag2))
        for key in ("github", "cnb"):
            self.assertEqual(self.world.latest[key], tag3)
            rel = self.world.releases[key][tag3]
            expected_upload = [entry["asset"] for entry in r3["manifest"]["entries"]] + RELEASE_FILES
            self.assertEqual(r3["platforms"][key]["uploaded"], expected_upload)
            self.assertEqual(r3["platforms"][key]["present"], [])
            self.assertEqual(r3["platforms"][key]["materialized_tags"], [])
            self.assertEqual(set(rel["assets"]), {entry["asset"] for entry in r3["manifest"]["entries"]} | set(RELEASE_FILES))
        for entry in r3["manifest"]["entries"]:
            self.assertIn(f"/{tag3}/", entry["urls"]["github"])
            self.assertIn(f"/{tag3}/", entry["urls"]["cnb"])
        self.assertEqual(self.latest_manifest("github"), r3["manifest"])
        self.assertEqual(self.latest_manifest("cnb"), r3["manifest"])
        self.assert_manifest_served(r3["manifest"])

    # ---------- 幂等与不可覆盖 ----------

    def test_concurrent_existing_asset_is_verified_not_overwritten(self):
        world = self.make_world()
        self.publish(D1, TS1)
        tag = world.latest["github"]
        rel = self.client.get_release("github", tag)
        self.assertIsNotNone(rel)
        data = b"concurrent asset bytes\n"
        name = "fangyan-000000000000.dict.yaml"
        fired = {"count": 0}

        def race_ok(w, method, url, headers, payload):
            if url.startswith(GH_UPLOAD) and ("name=" + name) in url and fired["count"] == 0:
                fired["count"] += 1
                target = next(item for item in w.releases["github"].values() if item["id"] == rel.id)
                target["assets"][name] = data

        world.before = race_ok
        mark = len(world.requests)
        outcome = rex._ensure_asset(self.client, "github", rel, tag, name, data, self.log)
        world.before = None
        self.assertEqual(outcome, "created")
        self.assertEqual(fired["count"], 1)
        self.assertEqual(world.releases["github"][tag]["assets"][name], data)
        posts = [req for req in world.requests[mark:] if req["method"] == "POST" and req["url"].startswith(GH_UPLOAD)]
        self.assertEqual(len(posts), 1)
        outcome = rex._ensure_asset(self.client, "github", rel, tag, name, data, self.log)
        self.assertEqual(outcome, "present")
        self.assertEqual(len([req for req in world.requests[mark:] if req["method"] == "POST" and req["url"].startswith(GH_UPLOAD)]), 1)

        # 同名同长但字节不同的并发资产：拒绝覆盖并报错。
        rel = self.client.get_release("github", tag)
        conflict_name = "taifeng-000000000000.dict.yaml"
        conflict = b"X" * len(data)
        fired["count"] = 0

        def race_conflict(w, method, url, headers, payload):
            if url.startswith(GH_UPLOAD) and ("name=" + conflict_name) in url and fired["count"] == 0:
                fired["count"] += 1
                target = next(item for item in w.releases["github"].values() if item["id"] == rel.id)
                target["assets"][conflict_name] = conflict

        world.before = race_conflict
        with self.assertRaises(rex.ReleaseError) as ctx:
            rex._ensure_asset(self.client, "github", rel, tag, conflict_name, data, self.log)
        world.before = None
        self.assertIn(conflict_name, str(ctx.exception))
        self.assertEqual(world.releases["github"][tag]["assets"][conflict_name], conflict)
        posts = [req for req in world.requests if req["method"] == "POST" and req["url"].startswith(GH_UPLOAD) and ("name=" + conflict_name) in req["url"]]
        self.assertEqual(len(posts), 1)

    def test_existing_release_with_different_manifest_is_not_modified(self):
        world = self.make_world()
        r1 = self.publish(D1, TS1)
        first_tag = world.latest["github"]
        self.fx.bump("shici")
        src = rex.load_extra(self.fx.root)
        tag2 = rex.make_tag(src.digest, D2)
        fake_manifest = b"x" * 64
        world.releases["github"][tag2] = {"id": 9999, "name": "preexisting", "body": "", "target": COMMIT1, "assets": {rex.MANIFEST_NAME: fake_manifest}}
        gh_before = copy.deepcopy(world.releases["github"])
        mark = len(world.requests)
        with self.assertRaises(rex.ReleaseError) as ctx:
            self.publish(D2, TS2)
        self.assertIn("清单", str(ctx.exception))
        self.assertEqual(world.releases["github"], gh_before)
        self.assertEqual(world.releases["github"][tag2]["assets"], {rex.MANIFEST_NAME: fake_manifest})
        self.assertNotIn(tag2, world.releases["cnb"])
        # 失败发生在任何上传之前。
        self.assertEqual([req for req in world.requests[mark:] if req["url"].startswith(GH_UPLOAD)], [])
        self.assertEqual(world.writes()[mark:], [])
        self.assertEqual(world.latest["github"], first_tag)
        self.assertEqual(first_tag, r1["tag"])
        self.assertEqual(world.latest["cnb"], first_tag)

    def test_cnb_upload_sequence_and_auth(self):
        world = self.make_world()
        r1 = self.publish(D1, TS1)
        tag = r1["tag"]
        reqs = world.requests
        cnb_release_id = world.releases["cnb"][tag]["id"]
        upload_urls = [
            index
            for index, req in enumerate(reqs)
            if req["method"] == "POST" and req["url"] == f"{CNB_API}/-/releases/{cnb_release_id}/asset-upload-url"
        ]
        self.assertEqual(len(upload_urls), 11)
        sizes = []
        for index in upload_urls:
            body = json.loads(reqs[index]["data"].decode("utf-8"))
            self.assertEqual(set(body), {"asset_name", "size", "overwrite", "ttl"})
            self.assertFalse(body["overwrite"])
            self.assertEqual(body["ttl"], 0)
            self.assertGreater(body["size"], 0)
            sizes.append(body["size"])
            put = reqs[index + 1]
            verify = reqs[index + 2]
            self.assertEqual(put["method"], "PUT")
            self.assertTrue(put["url"].startswith(CNB_PUT_PREFIX))
            self.assertNotIn("Authorization", put["headers"])
            self.assertEqual(put["headers"].get("Content-Type"), "application/octet-stream")
            self.assertEqual(len(put["data"]), body["size"])
            self.assertEqual(verify["method"], "POST")
            self.assertTrue(verify["url"].startswith(CNB_VERIFY_PREFIX))
            self.assertEqual(verify["headers"].get("Authorization"), "Bearer test-cnb")
            self.assertEqual(verify["headers"].get("Accept"), "application/vnd.cnb.api+json")
        cnb_patches = [req for req in reqs if req["method"] == "PATCH" and req["url"].startswith(CNB_API)]
        gh_patches = [req for req in reqs if req["method"] == "PATCH" and req["url"].startswith(GH_API)]
        self.assertEqual(len(cnb_patches), 1)
        self.assertEqual(cnb_patches[0]["url"], f"{CNB_API}/-/releases/{cnb_release_id}")
        self.assertEqual(cnb_patches[0]["headers"].get("Authorization"), "Bearer test-cnb")
        self.assertEqual(json.loads(cnb_patches[0]["data"].decode("utf-8")), {"make_latest": "true"})
        gh_release_id = world.releases["github"][tag]["id"]
        self.assertEqual(len(gh_patches), 1)
        self.assertEqual(gh_patches[0]["url"], f"{GH_API}/releases/{gh_release_id}")
        self.assertEqual(gh_patches[0]["headers"].get("Authorization"), "Bearer test-gh")
        self.assertEqual(json.loads(gh_patches[0]["data"].decode("utf-8")), {"make_latest": "true"})
        gh_uploads = [req for req in reqs if req["method"] == "POST" and req["url"].startswith(GH_UPLOAD)]
        self.assertEqual(len(gh_uploads), 11)
        for req in gh_uploads:
            self.assertEqual(req["headers"].get("Authorization"), "Bearer test-gh")
            self.assertEqual(req["headers"].get("Content-Type"), "application/octet-stream")
        first_cnb_api = next(req for req in reqs if req["url"].startswith(CNB_API))
        self.assertEqual(first_cnb_api["headers"].get("Accept"), "application/vnd.cnb.api+json")
        self.assertEqual(first_cnb_api["headers"].get("Authorization"), "Bearer test-cnb")
        self.assertEqual(sizes[0], len((self.fx.root / r1["manifest"]["entries"][0]["path"]).read_bytes()))
        self.assertEqual(len([req for req in reqs if req["method"] == "POST" and req["url"] == f"{GH_API}/releases"]), 1)
        self.assertEqual(len([req for req in reqs if req["method"] == "POST" and req["url"] == f"{CNB_API}/-/releases"]), 1)
        # 无令牌：写操作在本地即拒绝，匿名读取仍可用。
        bare = rex.ReleaseClient(transport=world, github_token="", cnb_token="", sleep=lambda seconds: None)
        self.assertEqual(bare.latest_manifest("github")["digest"], r1["digest"])
        self.assertEqual(bare.latest_manifest("cnb")["digest"], r1["digest"])
        before = len(world.requests)
        with self.assertRaises(rex.ReleaseError):
            bare.create_release("cnb", "extra-d20260115-000000000000", name="x", body="y", target_commit=COMMIT1)
        with self.assertRaises(rex.ReleaseError):
            bare.set_latest("github", 1)
        self.assertEqual(len(world.requests), before)

    def test_dry_run_never_writes(self):
        world = self.make_world()
        plan = self.publish(D1, TS1, dry_run=True)
        self.assertEqual(plan["state"], "would-publish")
        self.assertEqual(plan["mode"], "full")
        self.assertEqual(plan["upload_assets"], [entry["asset"] for entry in plan["manifest"]["entries"]])
        self.assertEqual(world.writes(), [])
        self.assertEqual(world.releases, {"github": {}, "cnb": {}})
        self.assertEqual(len(world.requests), 2)
        r1 = self.publish(D1, TS1)
        self.assertEqual(r1["state"], "published")
        unchanged = self.publish(D2, TS2, dry_run=True)
        self.assertEqual(unchanged["state"], "unchanged")
        self.fx.bump("shici")
        delta = self.publish(D2, TS2, dry_run=True)
        self.assertEqual(delta["state"], "would-publish")
        self.assertEqual(delta["mode"], "delta")
        self.assertEqual(delta["reused_ids"], sorted(set(rex.sync_dicts.EXTRA_DICT_IDS) - {"shici"}))
        self.assertEqual(len(delta["upload_assets"]), 1)
        self.assertEqual(set(world.releases["github"]), {r1["tag"]})
        self.assertEqual(set(world.releases["cnb"]), {r1["tag"]})
        self.assertEqual(world.latest, {"github": r1["tag"], "cnb": r1["tag"]})
        # 单端滞后指健康端 latest 已等于本地摘要；两端都落后于本地时仍是新版本发布。
        stale_plan = self.publish(D2, TS2, dry_run=True)
        self.assertEqual(stale_plan["state"], "would-publish")
        self.assertEqual(stale_plan["tag"], delta["tag"])
        r2 = self.publish(D2, TS2)
        self.assertEqual(r2["state"], "published")
        world.latest["cnb"] = None
        mark = len(world.requests)
        repair_plan = self.publish(D2, TS2, dry_run=True)
        self.assertEqual(repair_plan["state"], "would-repair")
        self.assertEqual(repair_plan["tag"], r2["tag"])
        self.assertEqual([req for req in world.requests[mark:] if req["method"] != "GET"], [])
        self.assertIsNone(world.latest["cnb"])

    def test_publish_argument_validation(self):
        world = self.make_world()
        with self.assertRaises(rex.ReleaseError):
            self.publish(D1, TS1, target_commit="not-a-sha")
        self.assertEqual(world.writes(), [])
        with self.assertRaises(rex.ReleaseError):
            self.publish("2026-13-01", TS1)
        with self.assertRaises(rex.ReleaseError):
            self.publish("2026-02-30", TS1)
        with self.assertRaises(rex.ReleaseError):
            self.publish(D1, "2026-01-15 00:00:00")
        self.assertEqual(world.writes(), [])
        self.assertEqual(world.releases, {"github": {}, "cnb": {}})
        r1 = self.publish(D1, TS1, target_commit=COMMIT2)
        self.assertEqual(world.releases["github"][r1["tag"]]["target"], COMMIT2)
        self.assertEqual(world.releases["cnb"][r1["tag"]]["target"], COMMIT2)
        # 内容一致时即使传入非法 target_commit 也不写、不报错（不依赖提交参数）。
        self.assertEqual(self.publish(D2, TS2, target_commit="not-a-sha")["state"], "unchanged")

    # ---------- 检查命令与工作流 ----------

    def test_check_and_cli(self):
        self.make_world()
        out = self.tmp / "out"
        self.assertEqual(rex.main(["build", "--extra-dir", str(self.fx.root), "--out", str(out), "--date", D1, "--generated-at", TS1]), 0)
        self.assertTrue((out / rex.MANIFEST_NAME).is_file())
        self.assertEqual(len(list(out.iterdir())), 11)
        empty = rex.check_extra(self.fx.root, client=self.client, log=self.log)
        self.assertFalse(empty["match"])
        self.assertIsNone(empty["platforms"]["github"]["tag"])
        self.assertIsNone(empty["platforms"]["cnb"]["tag"])
        r1 = self.publish(D1, TS1)
        report = rex.check_extra(self.fx.root, client=self.client, log=self.log)
        self.assertTrue(report["match"])
        self.assertEqual(report["digest"], r1["digest"])
        for key in ("github", "cnb"):
            self.assertEqual(report["platforms"][key]["tag"], r1["tag"])
            self.assertEqual(report["platforms"][key]["digest"], r1["digest"])
            self.assertEqual(report["platforms"][key]["generated_at"], TS1)
            self.assertTrue(report["platforms"][key]["match"])
        self.fx.bump("shici")
        report = rex.check_extra(self.fx.root, client=self.client, log=self.log)
        self.assertFalse(report["match"])
        self.assertFalse(report["platforms"]["github"]["match"])
        self.assertFalse(report["platforms"]["cnb"]["match"])
        self.assertEqual(rex.main(["build", "--extra-dir", str(self.fx.root), "--out", str(out), "--date", D1, "--generated-at", TS1]), 1)
        self.assertEqual(rex.main(["build", "--extra-dir", str(self.fx.root), "--out", str(self.tmp / "fresh"), "--date", "bad-date"]), 1)

    def test_workflow_contract(self):
        path = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "release-extra.yml"
        text = path.read_text(encoding="utf-8")
        # GitHub 只运行默认分支上的定时与手动 workflow；main 是默认分支。
        # 因此它必须随 main 生成，而不是只留在 source。
        self.assertEqual(build.EXTRA_RELEASE_WORKFLOW_FILE, ".github/workflows/release-extra.yml")
        self.assertIn(build.EXTRA_RELEASE_WORKFLOW_FILE, build.REPOSITORY_FILES)
        # runner 上下文不能用于 job 级 env；GitHub 在 dispatch 时会直接拒绝该 workflow。
        self.assertIn("EXTRA_DIR: ${{ github.workspace }}/../bamboo-extra-dicts", text)
        self.assertNotIn("runner.temp", text)
        self.assertIn('cron: "17 20 * * *"', text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("contents: write", text)
        self.assertIn("group: release-extra", text)
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("secrets.GITHUB_TOKEN", text)
        self.assertIn("secrets.CNB_TOKEN", text)
        self.assertIn("git archive", text)
        self.assertIn("--target-commit \"$EXTRA_COMMIT\"", text)
        self.assertIn("--dry-run", text)
        self.assertIn("check --extra-dir", text)
        self.assertIn("python -m unittest discover -s tools/tests -v", text)
        self.assertIn("python-version: \"3.12\"", text)
        self.assertNotIn("gh release", text)
        self.assertNotIn("pull_request", text)
        self.assertNotIn("curl ", text)


if __name__ == "__main__":
    unittest.main()
