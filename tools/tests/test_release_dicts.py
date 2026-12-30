#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/release_dicts.py 的本地测试。

全部使用内存假平台（FakeWorld）与临时目录夹具；不访问网络、不读写真实凭据或 Release。
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock


TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import release_dicts as rd  # noqa: E402


GH_SITE = "https://github.com/renwei0416-maker/Bamboo_wanxiang"
GH_API = "https://api.github.com/repos/renwei0416-maker/Bamboo_wanxiang"
GH_UPLOADS = "https://uploads.github.com/repos/renwei0416-maker/Bamboo_wanxiang"
CNB_SITE = "https://cnb.cool/renwei.co/Bamboo_wanxiang"
CNB_API = "https://api.cnb.cool/renwei.co/Bamboo_wanxiang"
CNB_PUT_PREFIX = "https://upload.cnb.test/put/"
CNB_VERIFY_PREFIX = "https://upload.cnb.test/verify/"

LATEST_MANIFEST_URLS = {
    "github": "https://github.com/renwei0416-maker/Bamboo_wanxiang/releases/latest/download/wanxiang-dicts.json",
    "cnb": "https://cnb.cool/renwei.co/Bamboo_wanxiang/-/releases/latest/download/wanxiang-dicts.json",
}

UPSTREAM_COMMIT = "e" * 40
TARGET_COMMIT = "c" * 40
SYNCED_AT = "2026-12-29T12:39:46Z"
TS1 = "2026-12-30T20:17:00Z"
TS2 = "2026-12-31T20:17:00Z"
TS3 = "2027-01-01T20:17:00Z"
LEGACY_TAG = "extra-d20261229-0123456789ab"
LEGACY_HASH_ASSET = "zi-0123456789ab.dict.yaml"
CATALOG_ORDER = ("shici", "wuzhong", "huaxue", "yaopin", "yixue", "fangyan", "taifeng", "BambooPopular")

ALL_UPLOAD_NAMES = frozenset(
    [f"{id_}.dict.yaml" for id_ in rd.EXPECTED_IDS] + ["LICENSE", "NOTICE.md", "wanxiang-dicts.json"]
)


def _json_response(status, obj):
    return rd.HttpResponse(status, {"content-type": "application/json"}, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


class FakeWorld:
    """GitHub REST / CNB OpenAPI 的内存假实现，供 ReleaseClient(transport=FakeWorld()) 使用。"""

    def __init__(self):
        self.releases = {"github": {}, "cnb": {}}
        self.tags = {"github": set(), "cnb": set()}
        self.latest = {"github": None, "cnb": None}
        self.requests = []
        self.before = None
        self.stale_public = {}
        self.cnb_uploads = {}
        self._next_id = 1000

    # ---- 测试辅助 ----

    def _new_id(self):
        self._next_id += 1
        return self._next_id

    def reset_requests(self):
        self.requests = []

    def writes(self, key=None):
        out = []
        for request in self.requests:
            if request["method"] == "GET":
                continue
            if key is not None and self._platform_of(request["url"]) != key:
                continue
            out.append(request)
        return out

    @staticmethod
    def _platform_of(url):
        if url.startswith(("https://github.com/", "https://api.github.com/", "https://uploads.github.com/")):
            return "github"
        if url.startswith(("https://cnb.cool/", "https://api.cnb.cool/", "https://upload.cnb.test/")):
            return "cnb"
        return None

    def snapshot(self):
        return copy.deepcopy({"releases": self.releases, "tags": self.tags, "latest": self.latest})

    def _ordered_tags(self, key):
        releases = self.releases[key]
        return sorted(releases, key=lambda tag: releases[tag]["id"])

    def _find_release_by_id(self, key, release_id):
        for tag, release in self.releases[key].items():
            if release["id"] == release_id:
                return tag
        return None

    def add_release(self, key, tag, assets=None, *, name=None, set_latest=False):
        release = {
            "id": self._new_id(),
            "name": name or tag,
            "body": "seeded",
            "draft": False,
            "prerelease": False,
            "target": "seeded",
            "assets": {},
        }
        for asset_name, data in (assets or {}).items():
            release["assets"][asset_name] = {"id": self._new_id(), "data": bytes(data)}
        self.releases[key][tag] = release
        self.tags[key].add(tag)
        if set_latest or self.latest[key] is None:
            self.latest[key] = tag
        return release

    def add_asset(self, key, tag, name, data):
        asset_id = self._new_id()
        self.releases[key][tag]["assets"][name] = {"id": asset_id, "data": bytes(data)}
        return asset_id

    def remove_asset(self, key, tag, name):
        return self.releases[key][tag]["assets"].pop(name, None)

    def remove_release(self, key, tag):
        release = self.releases[key].pop(tag, None)
        if release is None:
            return None
        if self.latest[key] == tag:
            self._recompute_latest(key)
        return release

    def _recompute_latest(self, key):
        releases = self.releases[key]
        if not releases:
            self.latest[key] = None
            return
        self.latest[key] = max(releases, key=lambda tag: releases[tag]["id"])

    def seed_legacy(self, key, *, set_latest=False, extra_assets=None):
        assets = {LEGACY_HASH_ASSET: b"old hashed zip asset\n", "wanxiang-extras.json": b"{}\n"}
        if extra_assets:
            assets.update(extra_assets)
        return self.add_release(key, LEGACY_TAG, assets, set_latest=set_latest)

    # ---- 传输入口 ----

    def request(self, method, url, headers=None, data=None, timeout=60):
        headers = dict(headers or {})
        self.requests.append({"method": method, "url": url, "headers": headers, "data": data})
        if self.before is not None:
            response = self.before(self, method, url, headers, data)
            if response is not None:
                return response
        if url.startswith(GH_UPLOADS):
            return self._gh_upload(method, url, headers, data)
        if url.startswith(GH_API):
            return self._gh_api(method, url, headers, data)
        if url.startswith(GH_SITE + "/releases/"):
            return self._public("github", url, headers)
        if url.startswith(CNB_PUT_PREFIX):
            return self._cnb_put(method, url, headers, data)
        if url.startswith(CNB_VERIFY_PREFIX):
            return self._cnb_verify(method, url, headers, data)
        if url.startswith(CNB_API):
            return self._cnb_api(method, url, headers, data)
        if url.startswith(CNB_SITE + "/-/releases/"):
            return self._public("cnb", url, headers)
        raise AssertionError(f"FakeWorld 未预期的请求: {method} {url}")

    def _public(self, key, url, headers):
        assert "Authorization" not in headers, f"匿名 GET 带上了 Authorization: {url}"
        assert headers.get("Cache-Control") == "no-cache", f"匿名 GET 缺少 Cache-Control: no-cache: {url}"
        parts = urllib.parse.urlsplit(url)
        prefix = (
            "/renwei0416-maker/Bamboo_wanxiang/releases/"
            if key == "github"
            else "/renwei.co/Bamboo_wanxiang/-/releases/"
        )
        assert parts.path.startswith(prefix), f"公开下载 URL 形态异常: {url}"
        rest = urllib.parse.unquote(parts.path[len(prefix):])
        if rest.startswith("latest/download/"):
            tag = self.latest[key]
            name = rest[len("latest/download/"):]
            if tag is None:
                return _json_response(404, {"message": "no release"})
        else:
            assert rest.startswith("download/"), f"公开下载 URL 形态异常: {url}"
            tag, name = rest[len("download/"):].split("/", 1)
        release = self.releases[key].get(tag)
        asset = release["assets"].get(name) if release is not None else None
        if asset is None:
            return _json_response(404, {"message": "Not Found"})
        data = asset["data"]
        if tag == rd.RELEASE_TAG and (key, name) in self.stale_public:
            data = self.stale_public[(key, name)]
        return rd.HttpResponse(200, {"content-type": "application/octet-stream"}, data)

    # ---- GitHub ----

    def _gh_json(self, tag):
        release = self.releases["github"][tag]
        assets = [
            {
                "id": asset["id"],
                "name": name,
                "size": len(asset["data"]),
                "state": "uploaded",
                "digest": "sha256:" + rd.sha256_hex(asset["data"]),
            }
            for name, asset in release["assets"].items()
        ]
        return {
            "id": release["id"],
            "tag_name": tag,
            "name": release["name"],
            "body": release["body"],
            "draft": release["draft"],
            "prerelease": release["prerelease"],
            "target_commitish": release["target"],
            "assets": assets,
        }

    def _gh_upload(self, method, url, headers, data):
        if method != "POST" or headers.get("Authorization") != "Bearer test-gh-token-0123456789":
            return _json_response(401, {"message": "Requires authentication"})
        parts = urllib.parse.urlsplit(url)
        match = re.fullmatch(r"/repos/renwei0416-maker/Bamboo_wanxiang/releases/(\d+)/assets", parts.path)
        assert match, f"GitHub 上传路径异常: {url}"
        release_id = int(match.group(1))
        name = urllib.parse.parse_qs(parts.query)["name"][0]
        tag = self._find_release_by_id("github", release_id)
        if tag is None:
            return _json_response(404, {"message": "Not Found"})
        release = self.releases["github"][tag]
        if name in release["assets"]:
            return _json_response(422, {"message": "already_exists"})
        asset_id = self._new_id()
        body = bytes(data or b"")
        release["assets"][name] = {"id": asset_id, "data": body}
        return _json_response(
            201,
            {"id": asset_id, "name": name, "size": len(body), "digest": "sha256:" + rd.sha256_hex(body)},
        )

    def _gh_api(self, method, url, headers, data):
        if method != "GET" and headers.get("Authorization") != "Bearer test-gh-token-0123456789":
            return _json_response(401, {"message": "Requires authentication"})
        parts = urllib.parse.urlsplit(url)
        path = parts.path[len("/repos/renwei0416-maker/Bamboo_wanxiang"):]
        query = urllib.parse.parse_qs(parts.query)
        releases = self.releases["github"]
        page = int(query.get("page", ["1"])[0])

        if path == "/releases" and method == "GET":
            items = [self._gh_json(tag) for tag in self._ordered_tags("github")]
            return _json_response(200, items[(page - 1) * 100: page * 100])
        if path == "/releases" and method == "POST":
            body = json.loads((data or b"{}").decode("utf-8"))
            tag = body["tag_name"]
            if tag in releases:
                return _json_response(422, {"message": "already_exists"})
            release = {
                "id": self._new_id(),
                "name": body.get("name") or tag,
                "body": body.get("body") or "",
                "draft": bool(body.get("draft")),
                "prerelease": bool(body.get("prerelease")),
                "target": body.get("target_commitish"),
                "assets": {},
            }
            releases[tag] = release
            self.tags["github"].add(tag)
            if body.get("make_latest") == "true":
                self.latest["github"] = tag
            return _json_response(201, self._gh_json(tag))
        if path == "/releases/latest" and method == "GET":
            tag = self.latest["github"]
            if tag is None or tag not in releases:
                return _json_response(404, {"message": "Not Found"})
            return _json_response(200, self._gh_json(tag))
        if path.startswith("/releases/tags/") and method == "GET":
            tag = urllib.parse.unquote(path[len("/releases/tags/"):])
            if tag not in releases:
                return _json_response(404, {"message": "Not Found"})
            return _json_response(200, self._gh_json(tag))
        match = re.fullmatch(r"/releases/assets/(\d+)", path)
        if match and method == "DELETE":
            asset_id = int(match.group(1))
            for tag, release in releases.items():
                for name, asset in list(release["assets"].items()):
                    if asset["id"] == asset_id:
                        del release["assets"][name]
                        return rd.HttpResponse(204, {}, b"")
            return _json_response(404, {"message": "Not Found"})
        match = re.fullmatch(r"/releases/(\d+)", path)
        if match and method == "PATCH":
            release_id = int(match.group(1))
            tag = self._find_release_by_id("github", release_id)
            if tag is None:
                return _json_response(404, {"message": "Not Found"})
            body = json.loads((data or b"{}").decode("utf-8"))
            if body.get("make_latest") == "true":
                self.latest["github"] = tag
            return _json_response(200, self._gh_json(tag))
        if match and method == "DELETE":
            release_id = int(match.group(1))
            tag = self._find_release_by_id("github", release_id)
            if tag is None:
                return _json_response(404, {"message": "Not Found"})
            del releases[tag]
            if self.latest["github"] == tag:
                self._recompute_latest("github")
            return rd.HttpResponse(204, {}, b"")
        if path == "/git/matching-refs/tags/" and method == "GET":
            items = [{"ref": "refs/tags/" + tag, "object": {"sha": "0" * 40}} for tag in sorted(self.tags["github"])]
            return _json_response(200, items[(page - 1) * 100: page * 100])
        match = re.fullmatch(r"/git/refs/tags/(.+)", path)
        if match and method == "DELETE":
            tag = urllib.parse.unquote(match.group(1))
            if tag in self.tags["github"]:
                self.tags["github"].remove(tag)
                return rd.HttpResponse(204, {}, b"")
            return _json_response(422, {"message": "Reference does not exist"})
        raise AssertionError(f"FakeWorld GitHub API 未实现: {method} {url}")

    # ---- CNB ----

    def _cnb_json(self, tag):
        release = self.releases["cnb"][tag]
        assets = [
            {
                "id": asset["id"],
                "name": name,
                "size": len(asset["data"]),
                "hash_algo": "sha256",
                "hash_value": rd.sha256_hex(asset["data"]),
            }
            for name, asset in release["assets"].items()
        ]
        return {
            "id": release["id"],
            "tag_name": tag,
            "name": release["name"],
            "body": release["body"],
            "draft": release["draft"],
            "prerelease": release["prerelease"],
            "assets": assets,
        }

    def _cnb_api(self, method, url, headers, data):
        if headers.get("Authorization") != "Bearer test-cnb-token-0123456789":
            return _json_response(401, {"message": "Requires authentication"})
        parts = urllib.parse.urlsplit(url)
        path = parts.path[len("/renwei.co/Bamboo_wanxiang"):]
        query = urllib.parse.parse_qs(parts.query)
        releases = self.releases["cnb"]
        page = int(query.get("page", ["1"])[0])

        if path == "/-/releases" and method == "GET":
            items = [self._cnb_json(tag) for tag in self._ordered_tags("cnb")]
            return _json_response(200, items[(page - 1) * 100: page * 100])
        if path == "/-/releases" and method == "POST":
            body = json.loads((data or b"{}").decode("utf-8"))
            tag = body["tag_name"]
            if tag in releases:
                return _json_response(422, {"message": "already_exists"})
            release = {
                "id": self._new_id(),
                "name": body.get("name") or tag,
                "body": body.get("body") or "",
                "draft": bool(body.get("draft")),
                "prerelease": bool(body.get("prerelease")),
                "target": body.get("target_commitish"),
                "assets": {},
            }
            releases[tag] = release
            self.tags["cnb"].add(tag)
            if body.get("make_latest") == "true":
                self.latest["cnb"] = tag
            return _json_response(200, self._cnb_json(tag))
        if path.startswith("/-/releases/tags/") and method == "GET":
            tag = urllib.parse.unquote(path[len("/-/releases/tags/"):])
            if tag not in releases:
                return _json_response(404, {"message": "Not Found"})
            return _json_response(200, self._cnb_json(tag))
        match = re.fullmatch(r"/-/releases/(\d+)/asset-upload-url", path)
        if match and method == "POST":
            release_id = int(match.group(1))
            tag = self._find_release_by_id("cnb", release_id)
            if tag is None:
                return _json_response(404, {"message": "Not Found"})
            body = json.loads((data or b"{}").decode("utf-8"))
            name = body["asset_name"]
            if name in releases[tag]["assets"] and not body.get("overwrite"):
                return _json_response(409, {"message": "asset exists"})
            token = str(self._new_id())
            self.cnb_uploads[token] = {
                "release_id": release_id,
                "name": name,
                "size": body.get("size"),
                "data": None,
            }
            return _json_response(200, {"upload_url": CNB_PUT_PREFIX + token, "verify_url": CNB_VERIFY_PREFIX + token})
        match = re.fullmatch(r"/-/releases/(\d+)/assets/(\d+)", path)
        if match and method == "DELETE":
            release_id = int(match.group(1))
            asset_id = int(match.group(2))
            tag = self._find_release_by_id("cnb", release_id)
            if tag is not None:
                for name, asset in list(releases[tag]["assets"].items()):
                    if asset["id"] == asset_id:
                        del releases[tag]["assets"][name]
                        return rd.HttpResponse(204, {}, b"")
            return _json_response(404, {"message": "Not Found"})
        match = re.fullmatch(r"/-/releases/(\d+)", path)
        if match and method == "PATCH":
            release_id = int(match.group(1))
            tag = self._find_release_by_id("cnb", release_id)
            if tag is None:
                return _json_response(404, {"message": "Not Found"})
            body = json.loads((data or b"{}").decode("utf-8"))
            if body.get("make_latest") == "true":
                self.latest["cnb"] = tag
            return _json_response(200, self._cnb_json(tag))
        if match and method == "DELETE":
            release_id = int(match.group(1))
            tag = self._find_release_by_id("cnb", release_id)
            if tag is None:
                return _json_response(404, {"message": "Not Found"})
            del releases[tag]
            if self.latest["cnb"] == tag:
                self._recompute_latest("cnb")
            return rd.HttpResponse(204, {}, b"")
        if path == "/-/git/tags" and method == "GET":
            items = [{"name": tag} for tag in sorted(self.tags["cnb"])]
            return _json_response(200, items[(page - 1) * 100: page * 100])
        match = re.fullmatch(r"/-/git/tags/(.+)", path)
        if match and method == "DELETE":
            tag = urllib.parse.unquote(match.group(1))
            if tag in self.tags["cnb"]:
                self.tags["cnb"].remove(tag)
                return rd.HttpResponse(204, {}, b"")
            return _json_response(404, {"message": "Not Found"})
        raise AssertionError(f"FakeWorld CNB API 未实现: {method} {url}")

    def _cnb_put(self, method, url, headers, data):
        assert method == "PUT", f"CNB 上传 URL 只接受 PUT: {method}"
        assert "Authorization" not in headers, "CNB 预签名 PUT 不得携带 Authorization"
        token = url[len(CNB_PUT_PREFIX):]
        pending = self.cnb_uploads.get(token)
        if pending is None:
            return _json_response(404, {"message": "Not Found"})
        body = bytes(data or b"")
        if pending["size"] is not None and len(body) != pending["size"]:
            return _json_response(400, {"message": "size mismatch"})
        pending["data"] = body
        return rd.HttpResponse(200, {}, b"")

    def _cnb_verify(self, method, url, headers, data):
        assert method == "POST", f"CNB 确认 URL 只接受 POST: {method}"
        if headers.get("Authorization") != "Bearer test-cnb-token-0123456789":
            return _json_response(401, {"message": "Requires authentication"})
        token = url[len(CNB_VERIFY_PREFIX):]
        pending = self.cnb_uploads.get(token)
        if pending is None or pending.get("data") is None:
            return _json_response(404, {"message": "Not Found"})
        tag = self._find_release_by_id("cnb", pending["release_id"])
        if tag is None:
            return _json_response(404, {"message": "Not Found"})
        release = self.releases["cnb"][tag]
        if pending["name"] in release["assets"]:
            return _json_response(409, {"message": "asset exists"})
        release["assets"][pending["name"]] = {"id": self._new_id(), "data": pending["data"]}
        return _json_response(200, {"ok": True})


class DictsFixture:
    """main 导出目录 + extra-dicts 导出目录的内存/临时夹具。"""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.main = self.root / "main"
        self.extra = self.root / "extra"
        (self.main / "dicts").mkdir(parents=True)
        (self.extra / "dicts").mkdir(parents=True)
        self.commit = UPSTREAM_COMMIT
        self.synced_at = SYNCED_AT
        self.versions = {id_: 1 for id_ in rd.EXPECTED_IDS}
        self.license_bytes = b"CC BY 4.0\nAttribution required.\n"
        self.notice_bytes = "# NOTICE\n\nUpstream: amzxyz/rime-wanxiang-data (CC-BY-4.0)\n".encode("utf-8")
        self.write_all()

    # ---- 源字节 ----

    def builtin_bytes(self, id_):
        name = "wanxiang_english" if id_ == "en" else id_
        # 有意使用 CRLF，验证发布器不改换行、不改编码。
        return f"# {id_}\r\nname: {name}\r\nversion: {self.versions[id_]}\r\n".encode("utf-8")

    def extra_bytes(self, id_):
        return f"# {id_}\r\nname: {id_}\r\n{id_}\t{self.versions[id_]}\r\n".encode("utf-8")

    def bamboo_bytes(self, id_=None):
        id_ = id_ or rd.BAMBOO_IDS[0]
        return f"# {id_}\r\nname: {id_}\r\nversion: {self.versions[id_]}\r\nBamboo\t{self.versions[id_]}\r\n".encode("utf-8")

    def write_main(self):
        for id_ in rd.BUILTIN_IDS:
            (self.main / "dicts" / f"{id_}.dict.yaml").write_bytes(self.builtin_bytes(id_))
        # main 只带 BambooUpdate；BambooPopular 只在 extra-dicts（滚动发布资产仍含两者）。
        (self.main / "dicts" / f"{rd.BAMBOO_UPDATE_ID}.dict.yaml").write_bytes(
            self.bamboo_bytes(rd.BAMBOO_UPDATE_ID)
        )
        (self.main / "LICENSE").write_bytes(self.license_bytes)
        (self.main / "NOTICE.md").write_bytes(self.notice_bytes)
        readme = (
            "# Bamboo 万象词库\r\n\r\n"
            f"- 内置词库快照：`{self.commit}`（`{self.synced_at[:10]}` 同步）\r\n"
            "- 其他说明。\r\n"
        )
        (self.main / "README.md").write_bytes(readme.encode("utf-8"))

    def write_catalog(self):
        items = []
        for id_ in CATALOG_ORDER:
            data = (self.extra / "dicts" / f"{id_}.dict.yaml").read_bytes()
            items.append(
                {
                    "id": id_,
                    "name": id_,
                    "path": f"dicts/{id_}.dict.yaml",
                    "size": len(data),
                    "sha256": rd.sha256_hex(data),
                }
            )
        catalog = {
            "format": rd.CATALOG_FORMAT,
            "upstream_repository": rd.UPSTREAM_REPOSITORY,
            "ref": rd.UPSTREAM_REF,
            "upstream_commit": self.commit,
            "synced_at": self.synced_at,
            "license": "CC-BY-4.0",
            "dicts": items,
        }
        (self.extra / "catalog.json").write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    def write_extra(self):
        for id_ in rd.EXTRA_IDS:
            (self.extra / "dicts" / f"{id_}.dict.yaml").write_bytes(self.extra_bytes(id_))
        for id_ in rd.BAMBOO_IDS:
            if id_ in rd.EXTRA_TREE_IDS:
                (self.extra / "dicts" / f"{id_}.dict.yaml").write_bytes(self.bamboo_bytes(id_))
        (self.extra / "LICENSE").write_bytes(self.license_bytes)
        (self.extra / "NOTICE.md").write_bytes(self.notice_bytes)
        self.write_catalog()

    def write_all(self):
        self.write_main()
        self.write_extra()

    # ---- 变更 ----

    def bump(self, id_):
        self.versions[id_] += 1
        if id_ in rd.BUILTIN_SET:
            (self.main / "dicts" / f"{id_}.dict.yaml").write_bytes(self.builtin_bytes(id_))
        elif id_ in rd.BAMBOO_SET:
            if id_ == rd.BAMBOO_UPDATE_ID:
                (self.main / "dicts" / f"{id_}.dict.yaml").write_bytes(self.bamboo_bytes(id_))
            if id_ in rd.EXTRA_TREE_IDS:
                (self.extra / "dicts" / f"{id_}.dict.yaml").write_bytes(self.bamboo_bytes(id_))
                self.write_catalog()
        else:
            (self.extra / "dicts" / f"{id_}.dict.yaml").write_bytes(self.extra_bytes(id_))
            self.write_catalog()

    def set_extra_bytes(self, id_, data: bytes):
        (self.extra / "dicts" / f"{id_}.dict.yaml").write_bytes(data)
        self.write_catalog()

    def set_builtin_bytes(self, id_, data: bytes):
        (self.main / "dicts" / f"{id_}.dict.yaml").write_bytes(data)

    def set_bamboo_bytes(self, id_, data: bytes):
        if id_ == rd.BAMBOO_UPDATE_ID:
            (self.main / "dicts" / f"{id_}.dict.yaml").write_bytes(data)
        if id_ in rd.EXTRA_TREE_IDS:
            (self.extra / "dicts" / f"{id_}.dict.yaml").write_bytes(data)
            self.write_catalog()

    def catalog(self):
        return json.loads((self.extra / "catalog.json").read_text(encoding="utf-8"))

    def write_catalog_obj(self, obj):
        (self.extra / "catalog.json").write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    def update_catalog(self, **changes):
        obj = self.catalog()
        obj.update(changes)
        self.write_catalog_obj(obj)


class DictsTestBase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="release-dicts-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fx = DictsFixture(self.tmp / "fixture")
        self._fixture_seq = 0

    def fresh_fixture(self):
        self._fixture_seq += 1
        return DictsFixture(self.tmp / f"fixture-{self._fixture_seq}")

    def make_world(self):
        self.world = FakeWorld()
        self.client = rd.ReleaseClient(
            transport=self.world,
            github_token="test-gh-token-0123456789",
            cnb_token="test-cnb-token-0123456789",
            sleep=lambda seconds: None,
        )
        self.logs = []
        self.log = self.logs.append
        return self.world

    def publish(self, stamp=TS1, target=TARGET_COMMIT, **kwargs):
        kwargs.setdefault("dry_run", False)
        return rd.publish_dicts(
            self.client,
            self.fx.main,
            self.fx.extra,
            target_commit=target,
            generated_at=stamp,
            log=self.log,
            **kwargs,
        )

    def candidate(self, stamp=TS1, target=TARGET_COMMIT, fx=None):
        fx = fx or self.fx
        return rd.load_candidate(fx.main, fx.extra, generated_at=stamp, source_commit=target)

    def manifest_raw(self, key, tag=rd.RELEASE_TAG):
        return self.world.releases[key][tag]["assets"][rd.MANIFEST_NAME]["data"]

    def manifest(self, key, tag=rd.RELEASE_TAG):
        return json.loads(self.manifest_raw(key, tag).decode("utf-8"))

    def asset_ids(self, key, tag=rd.RELEASE_TAG):
        return {name: asset["id"] for name, asset in self.world.releases[key][tag]["assets"].items()}

    def gh_uploaded_names(self, key="github"):
        names = []
        for request in self.world.requests:
            if request["method"] == "POST" and request["url"].startswith(GH_UPLOADS):
                names.append(urllib.parse.parse_qs(urllib.parse.urlsplit(request["url"]).query)["name"][0])
        return names

    def cnb_uploaded_names(self):
        names = []
        for request in self.world.requests:
            if request["method"] == "POST" and request["url"].startswith(CNB_API + "/-/releases/") and request["url"].endswith("/asset-upload-url"):
                names.append(json.loads(request["data"].decode("utf-8"))["asset_name"])
        return names

    def uploaded_names(self, key):
        return self.gh_uploaded_names() if key == "github" else self.cnb_uploaded_names()

    def assert_no_token_leak(self, logs=None):
        text = "\n".join(logs if logs is not None else self.logs)
        self.assertNotIn(self.client.tokens["github"], text)
        self.assertNotIn(self.client.tokens["cnb"], text)
        self.assertNotIn("test-gh-token", text)
        self.assertNotIn("test-cnb-token", text)


class ManifestContractTest(DictsTestBase):
    def test_manifest_fields_order_urls_and_plain_assets(self):
        raw = rd.build_manifest(
            self.fx.main, self.fx.extra, generated_at=TS1, source_commit=TARGET_COMMIT
        )
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8")
        self.assertNotIn("\r", text)
        self.assertTrue(text.endswith("\n"))
        self.assertIn("简码", text)  # ensure_ascii=False：条目中文名称直接写入
        self.assertNotIn("\\u", text)
        obj = json.loads(text)
        self.assertEqual(
            list(obj),
            ["format", "release", "generated_at", "license", "upstream", "source_commit", "entries"],
        )
        self.assertEqual(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", text)
        self.assertEqual(obj["format"], "bamboo.wanxiang.dicts-manifest/2")
        self.assertEqual(obj["release"], "dicts")
        self.assertEqual(obj["generated_at"], TS1)
        self.assertEqual(obj["license"], "CC-BY-4.0")
        self.assertEqual(obj["source_commit"], TARGET_COMMIT)
        self.assertEqual(
            obj["upstream"],
            {
                "repository": "amzxyz/rime-wanxiang-data",
                "ref": "wanxiang",
                "commit": UPSTREAM_COMMIT,
                "synced_at": SYNCED_AT,
            },
        )
        entries = obj["entries"]
        self.assertEqual(len(entries), len(rd.EXPECTED_IDS))
        expected_ids = sorted(rd.BUILTIN_IDS) + sorted(rd.EXTRA_IDS) + sorted(rd.BAMBOO_IDS)
        self.assertEqual([entry["id"] for entry in entries], expected_ids)
        self.assertEqual(expected_ids[:11], [entry["id"] for entry in entries if entry["kind"] == "builtin"])
        self.assertEqual(expected_ids[11:18], [entry["id"] for entry in entries if entry["kind"] == "extra"])
        self.assertEqual(expected_ids[18:], [entry["id"] for entry in entries if entry["kind"] == "bamboo"])
        self.assertEqual(sum(1 for e in entries if e["kind"] == "builtin"), 11)
        self.assertEqual(sum(1 for e in entries if e["kind"] == "extra"), 7)
        self.assertEqual(sum(1 for e in entries if e["kind"] == "bamboo"), 2)

        for entry in entries:
            id_ = entry["id"]
            self.assertEqual(
                list(entry),
                ["id", "kind", "name", "purpose", "path", "asset", "targets", "size", "sha256", "urls"],
            )
            asset = f"{id_}.dict.yaml"
            self.assertEqual(entry["asset"], asset)
            self.assertRegex(entry["asset"], r"^[A-Za-z0-9_]+\.dict\.yaml$")
            self.assertIsNone(re.search(r"-[0-9a-f]{12}\.dict\.yaml$", entry["asset"]))
            if entry["kind"] == "bamboo":
                self.assertEqual(entry["path"], f"dicts/{asset}")
                self.assertEqual(
                    entry["targets"],
                    {"base": f"dicts/{asset}", "pro": f"dicts/{id_}.pro.dict.yaml"},
                )
            else:
                self.assertEqual(entry["path"], f"dicts/{asset}")
                self.assertEqual(entry["targets"]["base"], f"dicts/{asset}")
            self.assertEqual(entry["name"], rd.METADATA[id_][0])
            self.assertEqual(entry["purpose"], rd.METADATA[id_][1])
            expected_pro = (
                f"dicts/{id_}.pro.dict.yaml"
                if entry["kind"] == "bamboo"
                else {
                    "abbrev": f"dicts/{asset}",
                    "en": f"dicts/{asset}",
                    "mixed": f"dicts/{asset}",
                    "t9_abbrev": None,
                }.get(id_, f"dicts/{id_}.pro.dict.yaml")
            )
            self.assertEqual(entry["targets"]["pro"], expected_pro)
            if entry["kind"] == "builtin":
                source = (self.fx.main / "dicts" / asset).read_bytes()
            elif entry["kind"] == "bamboo":
                base_dir = self.fx.main if id_ == rd.BAMBOO_UPDATE_ID else self.fx.extra
                source = (base_dir / "dicts" / asset).read_bytes()
            else:
                source = (self.fx.extra / "dicts" / asset).read_bytes()
            self.assertEqual(entry["size"], len(source))
            self.assertEqual(entry["sha256"], rd.sha256_hex(source))
            self.assertGreater(entry["size"], 0)
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertEqual(
                entry["urls"],
                {
                    "github": f"{GH_SITE}/releases/download/dicts/{asset}",
                    "cnb": f"{CNB_SITE}/-/releases/download/dicts/{asset}",
                },
            )
            for url in entry["urls"].values():
                self.assertNotIn("?", url)
                self.assertNotIn("extra-d", url)
            self.assertNotIn("digest", entry)
            self.assertNotIn("tag", entry)

        # 特定条目：en 的上游头部 name 是 wanxiang_english，清单 name 使用中文标题。
        self.assertIn(b"name: wanxiang_english", (self.fx.main / "dicts" / "en.dict.yaml").read_bytes())
        self.assertEqual(next(e for e in entries if e["id"] == "en")["name"], "英文")
        self.assertEqual(next(e for e in entries if e["id"] == "t9_abbrev")["targets"]["pro"], None)
        self.assertEqual(next(e for e in entries if e["id"] == "zi")["targets"]["pro"], "dicts/zi.pro.dict.yaml")
        self.assertEqual(
            LATEST_MANIFEST_URLS,
            {
                "github": rd.PLATFORMS["github"].latest_manifest_url(),
                "cnb": rd.PLATFORMS["cnb"].latest_manifest_url(),
            },
        )

        # 清单可被严格解析；与 load_candidate 的 manifest 完全一致。
        candidate = self.candidate()
        self.assertEqual(rd.parse_manifest_bytes(raw), obj)
        self.assertEqual(rd.render_manifest(candidate), raw)

        # 无 source_commit 时该字段省略，其余条目不变。
        obj2 = json.loads(
            rd.build_manifest(self.fx.main, self.fx.extra, generated_at=TS1).decode("utf-8")
        )
        self.assertNotIn("source_commit", obj2)
        self.assertEqual(obj2["entries"], obj["entries"])

    def test_asset_names_are_exactly_the_20_plain_filenames(self):
        cand = self.candidate()
        dict_assets = [name for name in cand.files if name.endswith(".dict.yaml")]
        self.assertEqual(len(dict_assets), 20)
        self.assertEqual(
            set(dict_assets),
            {f"{id_}.dict.yaml" for id_ in rd.BUILTIN_IDS}
            | {f"{id_}.dict.yaml" for id_ in rd.EXTRA_IDS}
            | {f"{id_}.dict.yaml" for id_ in rd.BAMBOO_IDS},
        )
        self.assertTrue(all("-" not in name for name in dict_assets))
        self.assertTrue(all(re.fullmatch(r"[A-Za-z0-9_]+\.dict\.yaml", name) for name in dict_assets))
        self.assertEqual(set(cand.files) - set(dict_assets), {"LICENSE", "NOTICE.md"})
        expected = {f"{id_}.dict.yaml" for id_ in rd.EXPECTED_IDS} | {"LICENSE", "NOTICE.md", "wanxiang-dicts.json"}
        self.assertEqual(expected, set(ALL_UPLOAD_NAMES))
        self.assertTrue(set(dict_assets) <= expected)

    def test_query_parameter_helpers(self):
        sha = "ab" * 32
        url = f"{GH_SITE}/releases/download/dicts/zi.dict.yaml"
        self.assertEqual(rd.asset_check_url(url, sha), url + "?v=" + sha[:16])
        self.assertEqual(rd.asset_check_url(url + "?x=1", sha), url + "?x=1&v=" + sha[:16])
        manifest = f"{GH_SITE}/releases/download/dicts/wanxiang-dicts.json"
        checked = rd.manifest_check_url(manifest)
        self.assertRegex(checked, r"^" + re.escape(manifest) + r"\?t=\d+$")
        self.assertGreater(int(checked.rsplit("=", 1)[1]), 1_000_000_000_000)

    def test_raw_bytes_are_preserved_both_builtin_and_extra(self):
        self.make_world()
        raw_extra = b"name: shici\r\n# \xff\xfe\r\n" + bytes(range(256))
        self.fx.set_extra_bytes("shici", raw_extra)
        raw_builtin = b"# zi\r\nname: zi\r\n# \xfe\r\n"
        self.fx.set_builtin_bytes("zi", raw_builtin)
        cand = self.candidate()
        self.assertEqual(cand.files["shici.dict.yaml"], raw_extra)
        self.assertEqual(cand.files["zi.dict.yaml"], raw_builtin)
        entries = {e["id"]: e for e in cand.manifest["entries"]}
        self.assertEqual(entries["shici"]["size"], len(raw_extra))
        self.assertEqual(entries["shici"]["sha256"], rd.sha256_hex(raw_extra))
        self.assertEqual(entries["zi"]["size"], len(raw_builtin))
        self.assertEqual(entries["zi"]["sha256"], rd.sha256_hex(raw_builtin))
        out = self.tmp / "local-raw"
        rd.build_local(self.fx.main, self.fx.extra, out, generated_at=TS1, log=self.log)
        self.assertEqual((out / "shici.dict.yaml").read_bytes(), raw_extra)
        self.assertEqual((out / "zi.dict.yaml").read_bytes(), raw_builtin)

    def test_catalog_name_is_not_used_for_manifest_name(self):
        obj = self.fx.catalog()
        for item in obj["dicts"]:
            if item["id"] == "shici":
                item["name"] = "任意别名"
        self.fx.write_catalog_obj(obj)
        cand = self.candidate()
        entry = next(e for e in cand.manifest["entries"] if e["id"] == "shici")
        self.assertEqual(entry["name"], "诗词")
        self.assertEqual(entry["purpose"], "诗词曲赋词库")

    def test_manifest_semantics_ignores_generated_at_and_source_commit(self):
        cand1 = self.candidate(stamp=TS1, target=TARGET_COMMIT)
        cand2 = self.candidate(stamp=TS2, target=None)
        self.assertNotEqual(cand1.manifest, cand2.manifest)
        self.assertTrue(rd.manifests_equivalent(cand1.manifest, cand2.manifest))
        changed = copy.deepcopy(cand2.manifest)
        changed["entries"][0]["size"] += 1
        self.assertFalse(rd.manifests_equivalent(cand1.manifest, changed))
        changed = copy.deepcopy(cand2.manifest)
        changed["entries"][0]["urls"]["github"] = changed["entries"][0]["urls"]["github"] + "?v=1"
        self.assertFalse(rd.manifests_equivalent(cand1.manifest, changed))

    def test_manifest_validator_rejects_tag_digest_bad_url_and_missing_entry(self):
        cand = self.candidate()
        base = copy.deepcopy(cand.manifest)
        rd.validate_manifest(base)
        for mutate in (
            lambda obj: obj.__setitem__("tag", "extra-d20261229-0123456789ab"),
            lambda obj: obj.__setitem__("digest", "x"),
            lambda obj: obj["entries"][0].__setitem__("digest", "x"),
            lambda obj: obj["entries"][0].__setitem__("tag", "dicts"),
            lambda obj: obj["entries"][0]["urls"].__setitem__("github", "https://example.test/zi.dict.yaml"),
            lambda obj: obj["entries"].pop(),
            lambda obj: obj["entries"].reverse(),
            lambda obj: obj["upstream"].__setitem__("commit", "abc"),
        ):
            bad = copy.deepcopy(base)
            mutate(bad)
            with self.assertRaises(rd.ReleaseError):
                rd.validate_manifest(bad)

    def test_manifest_bytes_require_utf8_no_bom_lf_canonical(self):
        raw = rd.build_manifest(self.fx.main, self.fx.extra, generated_at=TS1)
        self.assertEqual(rd.parse_manifest_bytes(raw)["generated_at"], TS1)
        for bad in (
            b"\xef\xbb\xbf" + raw,
            raw.replace(b"\n", b"\r\n"),
            raw.rstrip(b"\n"),
            raw.replace(b'  "format"', b'    "format"'),
            raw.replace("简码".encode("utf-8"), b"\\u7b80\\u7801"),
        ):
            with self.assertRaises(rd.ReleaseError):
                rd.parse_manifest_bytes(bad)


class CandidateValidationTest(DictsTestBase):
    def _load_error(self, fx, *, max_dict=None):
        ctx = mock.patch.object(rd, "MAX_DICT_BYTES", max_dict) if max_dict is not None else contextlib.nullcontext()
        with ctx:
            with self.assertRaises(rd.ReleaseError) as cm:
                rd.load_candidate(fx.main, fx.extra, generated_at=TS1, source_commit=TARGET_COMMIT)
        return str(cm.exception)

    def test_upstream_mismatch_between_branches_rejected(self):
        obj = self.fx.catalog()
        obj["upstream_commit"] = "f" * 40
        self.fx.write_catalog_obj(obj)
        msg = self._load_error(self.fx)
        self.assertIn("upstream", msg)

        fx2 = self.fresh_fixture()
        fx2.commit = "f" * 40
        fx2.write_main()  # 仅改 main README 快照行，extra catalog 仍为旧提交
        msg = self._load_error(fx2)
        self.assertIn("upstream", msg)

        fx3 = self.fresh_fixture()
        fx3.synced_at = "2026-12-30T00:00:00Z"
        fx3.write_catalog()  # main README 日期仍为 2026-12-29
        msg = self._load_error(fx3)
        self.assertIn("日期", msg)

        fx4 = self.fresh_fixture()
        (fx4.main / "README.md").write_text("no snapshot here\n", encoding="utf-8")
        msg = self._load_error(fx4)
        self.assertIn("内置词库快照", msg)

    def test_extra_id_missing_duplicate_unknown_and_unlisted(self):
        def missing(fx):
            obj = fx.catalog()
            obj["dicts"] = [item for item in obj["dicts"] if item["id"] != "taifeng"]
            fx.write_catalog_obj(obj)
            (fx.extra / "dicts" / "taifeng.dict.yaml").unlink()

        msg = self._load_error(self._mutated("missing-extra", missing))
        self.assertIn("不完整", msg)

        def duplicate(fx):
            obj = fx.catalog()
            obj["dicts"].append(copy.deepcopy(obj["dicts"][0]))
            fx.write_catalog_obj(obj)

        msg = self._load_error(self._mutated("duplicate-extra", duplicate))
        self.assertIn("重复", msg)

        def unknown(fx):
            data = b"evil extra dict\n"
            (fx.extra / "dicts" / "evil.dict.yaml").write_bytes(data)
            obj = fx.catalog()
            obj["dicts"].append(
                {
                    "id": "evil",
                    "name": "evil",
                    "path": "dicts/evil.dict.yaml",
                    "size": len(data),
                    "sha256": rd.sha256_hex(data),
                }
            )
            fx.write_catalog_obj(obj)

        msg = self._load_error(self._mutated("unknown-extra", unknown))
        self.assertIn("白名单外", msg)

        def unlisted_extra(fx):
            (fx.extra / "dicts" / "evil.dict.yaml").write_bytes(b"unlisted\n")

        msg = self._load_error(self._mutated("unlisted-extra", unlisted_extra))
        self.assertIn("白名单外", msg)

        def unlisted_builtin(fx):
            (fx.main / "dicts" / "evil.dict.yaml").write_bytes(b"unlisted\n")

        msg = self._load_error(self._mutated("unlisted-builtin", unlisted_builtin))
        self.assertIn("白名单外", msg)

    def _mutated(self, name, mutate):
        fx = DictsFixture(self.tmp / ("case-" + name))
        mutate(fx)
        return fx

    def test_builtin_missing_empty_and_oversized(self):
        msg = self._load_error(self._mutated("missing-zi", lambda fx: (fx.main / "dicts" / "zi.dict.yaml").unlink()))
        self.assertIn("不存在", msg)

        msg = self._load_error(self._mutated("empty-zi", lambda fx: fx.set_builtin_bytes("zi", b"")))
        self.assertIn("为空", msg)

        fx = self._mutated("big-zi", lambda fx: fx.set_builtin_bytes("zi", b"x" * 65))
        msg = self._load_error(fx, max_dict=64)
        self.assertIn("上限", msg)

    def test_extra_size_sha_path_and_oversize(self):
        def bad_size(fx):
            obj = fx.catalog()
            next(i for i in obj["dicts"] if i["id"] == "shici")["size"] += 1
            fx.write_catalog_obj(obj)

        msg = self._load_error(self._mutated("bad-size", bad_size))
        self.assertIn("大小不一致", msg)

        def bad_sha(fx):
            obj = fx.catalog()
            next(i for i in obj["dicts"] if i["id"] == "shici")["sha256"] = "0" * 64
            fx.write_catalog_obj(obj)

        msg = self._load_error(self._mutated("bad-sha", bad_sha))
        self.assertIn("SHA-256", msg)

        def traversal(fx):
            obj = fx.catalog()
            next(i for i in obj["dicts"] if i["id"] == "shici")["path"] = "../dicts/shici.dict.yaml"
            fx.write_catalog_obj(obj)

        msg = self._load_error(self._mutated("traversal", traversal))
        self.assertIn("path", msg)

        def traversal_abs(fx):
            obj = fx.catalog()
            next(i for i in obj["dicts"] if i["id"] == "shici")["path"] = "dicts/../shici.dict.yaml"
            fx.write_catalog_obj(obj)

        msg = self._load_error(self._mutated("traversal2", traversal_abs))
        self.assertIn("path", msg)

        def oversize_extra(fx):
            data = b"x" * 65
            (fx.extra / "dicts" / "shici.dict.yaml").write_bytes(data)
            obj = fx.catalog()
            item = next(i for i in obj["dicts"] if i["id"] == "shici")
            item["size"] = len(data)
            item["sha256"] = rd.sha256_hex(data)
            fx.write_catalog_obj(obj)

        fx = self._mutated("big-shici", oversize_extra)
        msg = self._load_error(fx, max_dict=64)
        self.assertIn("非法", msg)

        def empty_extra(fx):
            fx.set_extra_bytes("shici", b"")

        msg = self._load_error(self._mutated("empty-shici", empty_extra))
        self.assertTrue("为空" in msg or "size 非法" in msg, msg)

    def test_missing_id_in_extra_file_and_license_notice(self):
        def missing_extra_file(fx):
            (fx.extra / "dicts" / "yixue.dict.yaml").unlink()

        msg = self._load_error(self._mutated("missing-yixue", missing_extra_file))
        self.assertIn("不存在", msg)

        msg = self._load_error(self._mutated("missing-license", lambda fx: (fx.main / "LICENSE").unlink()))
        self.assertIn("LICENSE", msg)

        msg = self._load_error(self._mutated("missing-notice", lambda fx: (fx.extra / "NOTICE.md").unlink()))
        self.assertIn("NOTICE", msg)

        msg = self._load_error(self._mutated("missing-catalog", lambda fx: (fx.extra / "catalog.json").unlink()))
        self.assertIn("catalog.json", msg)

    def test_invalid_source_commit(self):
        with self.assertRaises(rd.ReleaseError) as cm:
            rd.load_candidate(self.fx.main, self.fx.extra, generated_at=TS1, source_commit="abc")
        self.assertIn("40 位", str(cm.exception))
        with self.assertRaises(rd.ReleaseError):
            rd.load_candidate(self.fx.main, self.fx.extra, generated_at="2026-12-30 20:17:00")

    def test_build_local_writes_exact_21_files_and_refuses_nonempty_dir(self):
        out = self.tmp / "local-out"
        self.make_world()
        rd.build_local(
            self.fx.main, self.fx.extra, out, generated_at=TS1, source_commit=TARGET_COMMIT, log=self.log
        )
        self.assertEqual({p.name for p in out.iterdir()}, set(ALL_UPLOAD_NAMES))
        cand = self.candidate()
        for name, data in cand.files.items():
            self.assertEqual((out / name).read_bytes(), data)
        self.assertEqual(json.loads((out / rd.MANIFEST_NAME).read_text(encoding="utf-8")), cand.manifest)
        with self.assertRaises(rd.ReleaseError):
            rd.build_local(
                self.fx.main, self.fx.extra, out, generated_at=TS1, source_commit=TARGET_COMMIT, log=self.log
            )
        self.assert_no_token_leak()


class PublisherNoopTest(DictsTestBase):
    def _upload_hits(self, name):
        hits = []
        for index, request in enumerate(self.world.requests):
            if request["method"] != "POST":
                continue
            if request["url"].startswith(GH_UPLOADS):
                got = urllib.parse.parse_qs(urllib.parse.urlsplit(request["url"]).query)["name"][0]
            elif request["url"].startswith(CNB_API + "/-/releases/") and request["url"].endswith("/asset-upload-url"):
                got = json.loads(request["data"].decode("utf-8"))["asset_name"]
            else:
                continue
            if got == name:
                hits.append(index)
        return hits

    def test_first_publish_creates_rolling_release_and_uploads_21_assets(self):
        self.make_world()
        result = self.publish()
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(self.world.latest, {"github": rd.RELEASE_TAG, "cnb": rd.RELEASE_TAG})
        candidate = self.candidate()
        for key in ("github", "cnb"):
            release = self.world.releases[key][rd.RELEASE_TAG]
            self.assertEqual(release["name"], rd.RELEASE_NAME)
            self.assertFalse(release["draft"])
            self.assertFalse(release["prerelease"])
            self.assertEqual(release["target"], TARGET_COMMIT)
            self.assertEqual(set(release["assets"]), ALL_UPLOAD_NAMES)
            for name, data in candidate.files.items():
                self.assertEqual(release["assets"][name]["data"], data, name)
            self.assertEqual(self.manifest(key), candidate.manifest)
            self.assertEqual(self.manifest(key)["generated_at"], TS1)
            self.assertEqual(self.manifest_raw(key), rd.render_manifest(candidate))
            names = self.uploaded_names(key)
            self.assertEqual(len(names), len(ALL_UPLOAD_NAMES))
            self.assertEqual(names[-1], rd.MANIFEST_NAME)
            self.assertEqual(set(names), ALL_UPLOAD_NAMES)
            self.assertFalse([name for name in names if re.search(r"-[0-9a-f]{12}\.dict\.yaml$", name)])
            self.assertEqual(self.world.tags[key], {rd.RELEASE_TAG})
            self.assertEqual(len(self.world.releases[key]), 1)

        manifest_hits = self._upload_hits(rd.MANIFEST_NAME)
        self.assertEqual(len(manifest_hits), 2)
        other_hits = []
        for index, request in enumerate(self.world.requests):
            if request["method"] != "POST":
                continue
            if request["url"].startswith(GH_UPLOADS):
                got = urllib.parse.parse_qs(urllib.parse.urlsplit(request["url"]).query)["name"][0]
            elif request["url"].startswith(CNB_API + "/-/releases/") and request["url"].endswith("/asset-upload-url"):
                got = json.loads(request["data"].decode("utf-8"))["asset_name"]
            else:
                continue
            if got != rd.MANIFEST_NAME:
                other_hits.append(index)
        self.assertEqual(len(other_hits), 2 * (len(ALL_UPLOAD_NAMES) - 1))
        self.assertGreater(min(manifest_hits), max(other_hits))  # 两端字典最终之后才换清单

        # 匿名公开 GET：带防缓存参数、Cache-Control: no-cache、无 Authorization。
        public_gets = 0
        for request in self.world.requests:
            url = request["url"]
            if request["method"] != "GET":
                continue
            if not (url.startswith(GH_SITE + "/releases/") or url.startswith(CNB_SITE + "/-/releases/")):
                continue
            public_gets += 1
            self.assertNotIn("Authorization", request["headers"])
            self.assertEqual(request["headers"].get("Cache-Control"), "no-cache")
            parts = urllib.parse.urlsplit(url)
            name = urllib.parse.unquote(parts.path.rsplit("/", 1)[-1])
            query = urllib.parse.parse_qs(parts.query)
            if name == rd.MANIFEST_NAME:
                self.assertTrue(query.get("t"), f"清单 GET 缺少 t=: {url}")
            else:
                sha = rd.sha256_hex(candidate.files[name])
                self.assertEqual(query.get("v"), [sha[:16]], f"资产 GET 缺少正确 v=: {url}")
        self.assertGreater(public_gets, 40)

        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)
        self.assert_no_token_leak()

    def test_second_publish_is_noop_and_keeps_manifest_bytes(self):
        self.make_world()
        self.publish()
        before = self.world.snapshot()
        manifest_before = self.manifest_raw("github")
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertFalse(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(self.world.writes(), [])
        self.assertEqual(self.world.snapshot(), before)
        self.assertEqual(self.manifest_raw("github"), manifest_before)
        self.assertEqual(self.manifest_raw("cnb"), manifest_before)
        for key in ("github", "cnb"):
            self.assertTrue(result["plan"][key]["noop"])
            self.assertEqual(result["plan"][key]["manifest_action"], "skip")
            self.assertEqual(set(result["plan"][key]["actions"].values()), {"skip"})
            self.assertEqual(self.uploaded_names(key), [])
        self.assertEqual(self.world.latest, {"github": rd.RELEASE_TAG, "cnb": rd.RELEASE_TAG})
        self.assert_no_token_leak()

    def test_manifest_differing_only_in_generated_at_is_treated_as_unchanged(self):
        self.make_world()
        self.publish()
        other = rd.render_manifest(self.candidate(stamp=TS2, target=TARGET_COMMIT))
        for key in ("github", "cnb"):
            self.world.releases[key][rd.RELEASE_TAG]["assets"][rd.MANIFEST_NAME]["data"] = other
        before = self.world.snapshot()
        self.world.reset_requests()
        result = self.publish(stamp=TS3)
        self.assertFalse(result["wrote"])
        self.assertEqual(self.world.writes(), [])
        self.assertEqual(self.world.snapshot(), before)
        self.assertEqual(self.manifest_raw("github"), other)
        self.assertEqual(self.manifest_raw("cnb"), other)
        self.assertEqual(self.manifest("github")["generated_at"], TS2)
        self.assert_no_token_leak()

    def test_dry_run_on_empty_platforms_writes_nothing(self):
        self.make_world()
        before = self.world.snapshot()
        result = self.publish(stamp=TS1, dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["wrote"])
        self.assertEqual(self.world.writes(), [])
        self.assertEqual(self.world.snapshot(), before)
        self.assertEqual(self.world.tags, {"github": set(), "cnb": set()})
        for key in ("github", "cnb"):
            info = result["plan"][key]
            self.assertIsNone(info["release"])
            self.assertEqual(info["manifest_action"], "manifest")
            self.assertEqual(set(info["actions"]), set(self.candidate().files))
            self.assertEqual(set(info["actions"].values()), {"upload"})
        self.assertTrue(any("dry-run" in line for line in self.logs))
        self.assert_no_token_leak()

    def test_plan_reports_skip_replace_upload_manifest_and_dry_run_is_readonly(self):
        self.make_world()
        self.publish()
        self.fx.bump("yaopin")
        self.world.remove_asset("cnb", rd.RELEASE_TAG, "wuzhong.dict.yaml")
        self.world.add_asset("cnb", rd.RELEASE_TAG, "shici.dict.yaml", b"corrupted on cnb\n")
        before = self.world.snapshot()
        self.world.reset_requests()
        self.logs.clear()
        dry = self.publish(stamp=TS2, dry_run=True)
        self.assertEqual(self.world.writes(), [])
        self.assertEqual(self.world.snapshot(), before)
        self.assertFalse(dry["wrote"])
        gh_plan = dry["plan"]["github"]
        cnb_plan = dry["plan"]["cnb"]
        self.assertEqual(gh_plan["actions"]["yaopin.dict.yaml"], "replace")
        self.assertEqual(gh_plan["actions"]["zi.dict.yaml"], "skip")
        self.assertEqual(cnb_plan["actions"]["yaopin.dict.yaml"], "replace")
        self.assertEqual(cnb_plan["actions"]["shici.dict.yaml"], "replace")
        self.assertEqual(cnb_plan["actions"]["wuzhong.dict.yaml"], "upload")
        self.assertEqual(cnb_plan["actions"]["zi.dict.yaml"], "skip")
        self.assertEqual(gh_plan["manifest_action"], "manifest")
        self.assertEqual(cnb_plan["manifest_action"], "manifest")
        text = "\n".join(self.logs)
        self.assertIn("skip", text)
        self.assertIn("replace", text)
        self.assertIn("upload", text)
        self.assertIn("manifest", text)
        self.assertIn("dry-run", text)

        self.logs.clear()
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        # 未变化的资产不重建（资产 id 稳定），只有变更项产生上传。
        self.assertEqual(self.uploaded_names("github"), ["yaopin.dict.yaml", rd.MANIFEST_NAME])
        self.assertEqual(
            self.uploaded_names("cnb"),
            ["shici.dict.yaml", "wuzhong.dict.yaml", "yaopin.dict.yaml", rd.MANIFEST_NAME],
        )
        for key in ("github", "cnb"):
            self.assertEqual(self.manifest(key)["generated_at"], TS2)
            self.assertEqual(self.world.releases[key][rd.RELEASE_TAG]["assets"]["zi.dict.yaml"]["data"], self.candidate(stamp=TS2).files["zi.dict.yaml"])
        self.assertEqual(self.world.releases["cnb"][rd.RELEASE_TAG]["assets"]["shici.dict.yaml"]["data"], self.candidate(stamp=TS2).files["shici.dict.yaml"])
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)


class PublisherChangeTest(DictsTestBase):
    def test_only_changed_item_replaced_after_deleting_same_name_asset(self):
        self.make_world()
        self.publish()
        self.fx.bump("abbrev")
        old_ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        old_abbrev_ids = {key: old_ids[key]["abbrev.dict.yaml"] for key in ("github", "cnb")}
        old_manifest = self.manifest_raw("github")
        self.world.reset_requests()
        self.logs.clear()
        result = self.publish(stamp=TS2)
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        candidate = self.candidate(stamp=TS2)
        for key in ("github", "cnb"):
            self.assertEqual(self.uploaded_names(key), ["abbrev.dict.yaml", rd.MANIFEST_NAME])
            release = self.world.releases[key][rd.RELEASE_TAG]
            assets = release["assets"]
            self.assertEqual(set(assets), ALL_UPLOAD_NAMES)
            self.assertEqual(assets["abbrev.dict.yaml"]["data"], candidate.files["abbrev.dict.yaml"])
            self.assertNotEqual(assets["abbrev.dict.yaml"]["id"], old_ids[key]["abbrev.dict.yaml"])
            self.assertNotEqual(assets[rd.MANIFEST_NAME]["id"], old_ids[key][rd.MANIFEST_NAME])
            # 17 份未变化词库 + LICENSE + NOTICE 不重建（id 稳定、字节稳定）。
            for name in candidate.files:
                if name == "abbrev.dict.yaml":
                    continue
                self.assertEqual(assets[name]["id"], old_ids[key][name], f"{key} {name} 不应重建")
                self.assertEqual(assets[name]["data"], candidate.files[name], name)
            self.assertEqual(self.manifest(key)["generated_at"], TS2)
            self.assertNotEqual(self.manifest_raw(key), old_manifest)
            self.assertEqual(self.manifest_raw(key), rd.render_manifest(candidate))
            # 旧哈希名资产不存在，普通名资产无任何哈希后缀。
            self.assertNotIn(LEGACY_HASH_ASSET, assets)
            self.assertFalse([name for name in assets if re.search(r"-[0-9a-f]{12}\.dict\.yaml$", name)])
            self.assertEqual(len(assets), len(ALL_UPLOAD_NAMES))

            release_id = release["id"]
            delete_index = next(
                index
                for index, request in enumerate(self.world.requests)
                if request["method"] == "DELETE"
                and request["url"].rstrip("/").endswith(f"/{old_abbrev_ids[key]}")
            )
            if key == "github":
                upload_index = next(
                    index
                    for index, request in enumerate(self.world.requests)
                    if request["method"] == "POST"
                    and request["url"].startswith(GH_UPLOADS)
                    and urllib.parse.parse_qs(urllib.parse.urlsplit(request["url"]).query)["name"][0] == "abbrev.dict.yaml"
                )
            else:
                upload_index = next(
                    index
                    for index, request in enumerate(self.world.requests)
                    if request["method"] == "POST"
                    and request["url"] == f"{CNB_API}/-/releases/{release_id}/asset-upload-url"
                    and json.loads(request["data"].decode("utf-8"))["asset_name"] == "abbrev.dict.yaml"
                )
            self.assertGreater(upload_index, delete_index, f"{key} 同名旧资产必须先删除再上传")
            # 仅 abbrev 与 manifest 各删除一次。
        delete_urls = [r["url"] for r in self.world.requests if r["method"] == "DELETE"]
        self.assertEqual(len(delete_urls), 4)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_builtin_and_extra_changes_in_same_run(self):
        self.make_world()
        self.publish()
        self.fx.bump("en")
        self.fx.bump("taifeng")
        old_ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        for key in ("github", "cnb"):
            self.assertEqual(self.uploaded_names(key), ["en.dict.yaml", "taifeng.dict.yaml", rd.MANIFEST_NAME])
            assets = self.world.releases[key][rd.RELEASE_TAG]["assets"]
            for name in ("abbrev.dict.yaml", "zi.dict.yaml", "shici.dict.yaml"):
                self.assertEqual(assets[name]["id"], old_ids[key][name], name)
            self.assertEqual(assets["en.dict.yaml"]["data"], self.fx.builtin_bytes("en"))
            self.assertEqual(assets["taifeng.dict.yaml"]["data"], self.fx.extra_bytes("taifeng"))
            self.assertEqual(self.manifest(key)["generated_at"], TS2)
            self.assertEqual(len(assets), len(ALL_UPLOAD_NAMES))
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_license_or_notice_change_rewrites_them_and_manifest_only(self):
        self.make_world()
        self.publish()
        old_ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        old_manifest_ids = {key: old_ids[key][rd.MANIFEST_NAME] for key in ("github", "cnb")}
        self.fx.license_bytes = b"CC BY 4.0\nUpdated attribution.\n"
        self.fx.notice_bytes = b"# NOTICE\n\nUpdated notice.\n"
        (self.fx.main / "LICENSE").write_bytes(self.fx.license_bytes)
        (self.fx.main / "NOTICE.md").write_bytes(self.fx.notice_bytes)
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        for key in ("github", "cnb"):
            # 清单条目不哈希 LICENSE/NOTICE，二者变化不重写清单。
            self.assertEqual(self.uploaded_names(key), ["LICENSE", "NOTICE.md"])
            assets = self.world.releases[key][rd.RELEASE_TAG]["assets"]
            self.assertEqual(assets["LICENSE"]["data"], self.fx.license_bytes)
            self.assertEqual(assets["NOTICE.md"]["data"], self.fx.notice_bytes)
            self.assertEqual(assets[rd.MANIFEST_NAME]["id"], old_manifest_ids[key])
            for name, asset_id in old_ids[key].items():
                if name in ("LICENSE", "NOTICE.md", rd.MANIFEST_NAME):
                    continue
                self.assertEqual(assets[name]["id"], asset_id, name)
            self.assertEqual(self.manifest(key)["generated_at"], TS1)
        # manifest 版本的 LICENSE/NOTICE 字节来自 main，不重新编码。
        self.assert_no_token_leak()
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)

    def test_manifest_only_generated_at_is_stable_when_no_content_change(self):
        self.make_world()
        self.publish(stamp=TS1)
        raw1 = self.manifest_raw("github")
        for stamp in (TS2, TS3):
            self.world.reset_requests()
            result = self.publish(stamp=stamp)
            self.assertFalse(result["wrote"])
            self.assertEqual(self.world.writes(), [])
            self.assertEqual(self.manifest_raw("github"), raw1)
            self.assertEqual(self.manifest_raw("cnb"), raw1)
            self.assertEqual(self.manifest("github")["generated_at"], TS1)
        # 内容确实变化时才使用本次发布时刻。
        self.fx.bump("wuzhong")
        self.world.reset_requests()
        self.publish(stamp=TS3)
        self.assertEqual(self.manifest("github")["generated_at"], TS3)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS3)


class PublisherRepairTest(DictsTestBase):
    def test_asset_missing_on_one_end_is_uploaded_without_manifest_rewrite(self):
        self.make_world()
        self.publish()
        before_manifest = {"github": self.manifest_raw("github"), "cnb": self.manifest_raw("cnb")}
        ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        self.world.remove_asset("github", rd.RELEASE_TAG, "wuzhong.dict.yaml")
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(result["plan"]["github"]["actions"]["wuzhong.dict.yaml"], "upload")
        self.assertEqual(result["plan"]["cnb"]["noop"], True)
        self.assertEqual(self.uploaded_names("github"), ["wuzhong.dict.yaml"])
        self.assertEqual(self.uploaded_names("cnb"), [])
        self.assertEqual(self.manifest_raw("github"), before_manifest["github"])
        self.assertEqual(self.manifest_raw("cnb"), before_manifest["cnb"])
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS1)
        assets = self.world.releases["github"][rd.RELEASE_TAG]["assets"]
        self.assertEqual(assets["wuzhong.dict.yaml"]["data"], self.candidate().files["wuzhong.dict.yaml"])
        for name, asset_id in ids["cnb"].items():
            self.assertEqual(self.world.releases["cnb"][rd.RELEASE_TAG]["assets"][name]["id"], asset_id)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)

    def test_asset_missing_on_both_ends_is_repaired_without_rebuilding_others(self):
        self.make_world()
        self.publish()
        ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        for key in ("github", "cnb"):
            self.world.remove_asset(key, rd.RELEASE_TAG, "shici.dict.yaml")
            self.world.remove_asset(key, rd.RELEASE_TAG, "LICENSE")
        before = {"github": self.manifest_raw("github"), "cnb": self.manifest_raw("cnb")}
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        for key in ("github", "cnb"):
            self.assertEqual(self.uploaded_names(key), ["shici.dict.yaml", "LICENSE"])
            self.assertEqual(self.manifest_raw(key), before[key])
            assets = self.world.releases[key][rd.RELEASE_TAG]["assets"]
            self.assertEqual(assets["shici.dict.yaml"]["data"], self.candidate().files["shici.dict.yaml"])
            self.assertEqual(assets["LICENSE"]["data"], self.fx.license_bytes)
            for name, asset_id in ids[key].items():
                if name in ("shici.dict.yaml", "LICENSE"):
                    continue
                self.assertEqual(assets[name]["id"], asset_id, f"{key} {name} 不应重建")
            self.assertEqual(len(assets), len(ALL_UPLOAD_NAMES))
        # 清单在所有两端补传之后仍是旧字节（generated_at 稳定）。
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_corrupted_asset_on_both_ends_is_replaced_without_manifest_rewrite(self):
        self.make_world()
        self.publish()
        ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        for key in ("github", "cnb"):
            self.world.add_asset(key, rd.RELEASE_TAG, "shici.dict.yaml", b"corrupted same name on " + key.encode() + b"\n")
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        candidate = self.candidate(stamp=TS2)
        for key in ("github", "cnb"):
            # 清单记录的 sha 来自候选源，资产损坏不影响清单语义。
            self.assertEqual(self.uploaded_names(key), ["shici.dict.yaml"])
            assets = self.world.releases[key][rd.RELEASE_TAG]["assets"]
            self.assertEqual(assets["shici.dict.yaml"]["data"], candidate.files["shici.dict.yaml"])
            self.assertNotEqual(assets["shici.dict.yaml"]["id"], ids[key]["shici.dict.yaml"])
            for name, asset_id in ids[key].items():
                if name in ("shici.dict.yaml", rd.MANIFEST_NAME):
                    continue
                self.assertEqual(assets[name]["id"], asset_id, name)
            self.assertEqual(self.manifest(key)["generated_at"], TS1)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_corrupted_same_size_asset_is_detected_and_repaired(self):
        self.make_world()
        self.publish()
        original = self.fx.extra_bytes("yaopin")
        corrupted = b"X" * len(original)
        self.assertNotEqual(original, corrupted)
        self.world.add_asset("cnb", rd.RELEASE_TAG, "yaopin.dict.yaml", corrupted)
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(result["plan"]["cnb"]["actions"]["yaopin.dict.yaml"], "replace")
        self.assertEqual(result["plan"]["github"]["actions"]["yaopin.dict.yaml"], "skip")
        self.assertEqual(self.uploaded_names("github"), [])
        self.assertEqual(self.uploaded_names("cnb"), ["yaopin.dict.yaml"])
        self.assertEqual(self.world.releases["cnb"][rd.RELEASE_TAG]["assets"]["yaopin.dict.yaml"]["data"], original)
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS1)
        # 两端清单仅 generated_at 不同但内容一致：后续发布不再相互覆盖。
        self.assert_no_token_leak()

    def test_missing_manifest_only_is_restored_on_that_end(self):
        self.make_world()
        self.publish()
        self.world.remove_asset("cnb", rd.RELEASE_TAG, rd.MANIFEST_NAME)
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(self.uploaded_names("github"), [])
        self.assertEqual(self.uploaded_names("cnb"), [rd.MANIFEST_NAME])
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS2)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)


class FailureRecoveryTest(DictsTestBase):
    def _fail_next_upload(self, key, name):
        state = {"fired": 0}

        def hook(world, method, url, headers, data):
            if method != "POST":
                return None
            if key == "github" and url.startswith(GH_UPLOADS):
                hit = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["name"][0] == name
            elif key == "cnb" and url.startswith(CNB_API) and url.endswith("/asset-upload-url"):
                hit = json.loads((data or b"{}").decode("utf-8")).get("asset_name") == name
            else:
                hit = False
            if hit:
                if state["fired"] == 0:
                    state["fired"] += 1
                    return rd.HttpResponse(503, {}, b'{"message":"injected upload failure"}')
            return None

        self.world.before = hook
        return state

    def test_failure_before_manifest_keeps_old_manifests_and_rerun_converges(self):
        self.make_world()
        self.publish(stamp=TS1)
        before_manifest = {"github": self.manifest_raw("github"), "cnb": self.manifest_raw("cnb")}
        old_zi = self.candidate(stamp=TS1).files["zi.dict.yaml"]
        old_shici = self.candidate(stamp=TS1).files["shici.dict.yaml"]
        self.fx.bump("zi")  # 内置，先上传
        self.fx.bump("shici")  # 扩展，后上传
        state = self._fail_next_upload("github", "shici.dict.yaml")
        self.world.reset_requests()
        with self.assertRaises(rd.ReleaseError) as cm:
            self.publish(stamp=TS2)
        self.assertIn("shici.dict.yaml", str(cm.exception))
        self.assertEqual(state["fired"], 1)
        # GitHub 已替换 zi 但清单仍为 TS1 旧字节；CNB 完全未开始。
        self.assertEqual(self.manifest_raw("github"), before_manifest["github"])
        self.assertEqual(self.manifest_raw("cnb"), before_manifest["cnb"])
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        gh_assets = self.world.releases["github"][rd.RELEASE_TAG]["assets"]
        cnb_assets = self.world.releases["cnb"][rd.RELEASE_TAG]["assets"]
        self.assertEqual(gh_assets["zi.dict.yaml"]["data"], self.fx.builtin_bytes("zi"))
        # 同名旧资产先删后传；上传失败时 GitHub 的 shici 处于缺失状态，等待重跑补齐。
        self.assertNotIn("shici.dict.yaml", gh_assets)
        self.assertEqual(cnb_assets["zi.dict.yaml"]["data"], old_zi)
        self.assertEqual(cnb_assets["shici.dict.yaml"]["data"], old_shici)
        # 失败后没有执行旧资源清理，未上传清单。
        self.assertEqual(self.uploaded_names("github"), ["zi.dict.yaml", "shici.dict.yaml"])
        self.assertNotIn(rd.MANIFEST_NAME, self.uploaded_names("github"))
        self.assertEqual(self.uploaded_names("cnb"), [])

        self.world.before = None
        self.world.reset_requests()
        self.logs.clear()
        result = self.publish(stamp=TS2)
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(self.uploaded_names("github"), ["shici.dict.yaml", rd.MANIFEST_NAME])
        self.assertEqual(self.uploaded_names("cnb"), ["zi.dict.yaml", "shici.dict.yaml", rd.MANIFEST_NAME])
        for key in ("github", "cnb"):
            self.assertEqual(self.manifest(key)["generated_at"], TS2)
            self.assertEqual(self.manifest(key), self.candidate(stamp=TS2).manifest)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)

    def test_cnb_manifest_upload_failure_leaves_cnb_old_manifest_then_rerun(self):
        self.make_world()
        self.publish(stamp=TS1)
        old_manifest = self.manifest_raw("cnb")
        self.fx.bump("fangyan")
        state = self._fail_next_upload("cnb", rd.MANIFEST_NAME)
        with self.assertRaises(rd.ReleaseError):
            self.publish(stamp=TS2)
        self.assertEqual(state["fired"], 1)
        # GitHub 完整更新到 TS2；CNB 词库已更新，新清单上传失败后回滚到 TS1 旧字节。
        self.assertEqual(self.manifest("github")["generated_at"], TS2)
        self.assertEqual(self.manifest_raw("cnb"), old_manifest)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS1)
        self.assertEqual(
            self.world.releases["cnb"][rd.RELEASE_TAG]["assets"]["fangyan.dict.yaml"]["data"],
            self.fx.extra_bytes("fangyan"),
        )
        self.assertNotEqual(self.manifest("cnb")["entries"], self.candidate(stamp=TS2).manifest["entries"])

        self.world.before = None
        self.world.reset_requests()
        result = self.publish(stamp=TS3)
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        # GitHub 清单内容（除 generated_at）已一致，保留 TS2 字节不互相覆盖。
        self.assertEqual(self.uploaded_names("github"), [])
        # 请求计数已重置：重跑只记录本次对 CNB 清单的一次补传。
        self.assertEqual(self.uploaded_names("cnb"), [rd.MANIFEST_NAME])
        self.assertEqual(self.manifest("github")["generated_at"], TS2)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS3)
        self.assertTrue(rd.manifests_equivalent(self.manifest("github"), self.manifest("cnb")))
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_failed_public_readback_blocks_manifest_update_and_rerun_after_cache_clear(self):
        self.make_world()
        self.publish(stamp=TS1)
        old_manifest = self.manifest_raw("github")
        old_shici = self.candidate(stamp=TS1).files["shici.dict.yaml"]
        self.fx.bump("shici")
        # 模拟 CDN/公开端点固定名缓存未刷新：上传后的匿名回读一直返回旧字节。
        self.world.stale_public[("github", "shici.dict.yaml")] = old_shici
        self.world.reset_requests()
        with self.assertRaises(rd.ReleaseError):
            self.publish(stamp=TS2)
        # 清单更新在回读失败后没有发生。
        self.assertEqual(self.manifest_raw("github"), old_manifest)
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        # 清除陈旧缓存后重跑成功。
        self.world.stale_public.clear()
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(self.manifest("github")["generated_at"], TS2)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS2)
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_missing_tokens_rejects_real_publish_before_writing(self):
        self.make_world()
        self.client = rd.ReleaseClient(transport=self.world, github_token="", cnb_token="", sleep=lambda s: None)
        with self.assertRaises(rd.ReleaseError) as cm:
            self.publish(stamp=TS1)
        self.assertIn("GITHUB_TOKEN", str(cm.exception))
        self.assertEqual(self.world.writes(), [])
        self.assertEqual(self.world.releases, {"github": {}, "cnb": {}})
        # dry-run 只读，不需要写令牌；空令牌读取 CNB 远端状态会被拒绝，未产生任何写入。
        with self.assertRaises(rd.ReleaseError) as cm:
            self.publish(stamp=TS1, dry_run=True)
        self.assertIn("CNB_TOKEN", str(cm.exception))
        self.assertEqual(self.world.writes(), [])


class LegacyCleanupTest(DictsTestBase):
    """旧 Release/tag/哈希资产清理：只读计划、双端校验后才删除、失败可重跑、CLI 退出码。"""

    ORPHAN_TAG = "extra-d20261228-aaaaaaaaaaaa"

    @staticmethod
    def _fail_release_delete(world, method, url, headers, data):
        path = urllib.parse.urlsplit(url).path
        if method == "DELETE" and re.search(r"/releases/\d+$", path):
            return _json_response(500, {"message": "injected release delete failure"})
        return None

    def test_publish_removes_legacy_releases_hash_assets_and_orphan_tags(self):
        self.make_world()
        for key in ("github", "cnb"):
            self.world.seed_legacy(key, set_latest=True)
            self.world.tags[key].add(self.ORPHAN_TAG)
        self.world.reset_requests()

        result = self.publish(stamp=TS1)

        self.assertEqual(result["cleanup_errors"], [])
        self.assertTrue(result["wrote"])
        for key in ("github", "cnb"):
            self.assertEqual(set(self.world.releases[key]), {rd.RELEASE_TAG})
            self.assertEqual(self.world.tags[key], {rd.RELEASE_TAG})
            self.assertEqual(self.world.latest[key], rd.RELEASE_TAG)
            assets = self.world.releases[key][rd.RELEASE_TAG]["assets"]
            self.assertEqual(set(assets), set(ALL_UPLOAD_NAMES))
            self.assertNotIn(LEGACY_HASH_ASSET, assets)
            self.assertNotIn("wanxiang-extras.json", assets)
            self.assertNotIn(LEGACY_TAG, self.world.tags[key])
            self.assertNotIn(self.ORPHAN_TAG, self.world.tags[key])
        self.assert_no_token_leak()
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)
        self.assert_no_token_leak()

    def test_cleanup_waits_for_both_ends_verification_then_rerun_cleans(self):
        self.make_world()
        self.publish(stamp=TS1)
        old_cnb_manifest = self.manifest_raw("cnb")
        for key in ("github", "cnb"):
            self.world.seed_legacy(key)
            self.world.add_asset(key, rd.RELEASE_TAG, LEGACY_HASH_ASSET, b"stale-hash-asset")
        self.fx.bump("shici")
        # CNB 公开端在更新清单后仍返回旧清单：双端校验失败，旧资源必须原样保留。
        self.world.stale_public[("cnb", rd.MANIFEST_NAME)] = old_cnb_manifest
        self.world.reset_requests()

        with self.assertRaises(rd.ReleaseError):
            self.publish(stamp=TS2)

        for key in ("github", "cnb"):
            self.assertIn(LEGACY_TAG, self.world.releases[key])
            self.assertIn(LEGACY_TAG, self.world.tags[key])
            self.assertIn(LEGACY_HASH_ASSET, self.world.releases[key][rd.RELEASE_TAG]["assets"])
        self.assert_no_token_leak()

        # 缓存恢复后重跑：不再上传任何资产或清单，仅清理旧资源。
        self.world.stale_public.clear()
        self.world.reset_requests()
        result = self.publish(stamp=TS2)

        self.assertEqual(result["cleanup_errors"], [])
        self.assertTrue(result["wrote"])
        for key in ("github", "cnb"):
            self.assertEqual(set(self.world.releases[key]), {rd.RELEASE_TAG})
            self.assertEqual(self.world.tags[key], {rd.RELEASE_TAG})
            self.assertEqual(self.world.latest[key], rd.RELEASE_TAG)
            self.assertNotIn(LEGACY_HASH_ASSET, self.world.releases[key][rd.RELEASE_TAG]["assets"])
            self.assertEqual(self.manifest(key)["generated_at"], TS2)
        self.assertEqual(self.uploaded_names("github"), [])
        self.assertEqual(self.uploaded_names("cnb"), [])
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)
        self.assert_no_token_leak()

    def test_cleanup_failure_is_reported_and_manual_cleanup_rerun_succeeds(self):
        self.make_world()
        for key in ("github", "cnb"):
            self.world.seed_legacy(key)
        self.world.before = self._fail_release_delete
        self.world.reset_requests()

        result = self.publish(stamp=TS1)

        # 新滚动 Release 已验证并保留；清理失败以非空列表报告，不抹掉发布结果。
        self.assertTrue(result["wrote"])
        self.assertTrue(result["cleanup_errors"])
        for key in ("github", "cnb"):
            self.assertIn(LEGACY_TAG, self.world.releases[key])
            self.assertIn(LEGACY_TAG, self.world.tags[key])
            self.assertIn(rd.RELEASE_TAG, self.world.releases[key])
        self.assertEqual(self.manifest("github")["generated_at"], TS1)
        self.assertEqual(self.manifest("cnb")["generated_at"], TS1)
        self.assert_no_token_leak()
        # check 未带 --legacy-clean 时仍可通过；带开关时指出旧资源残留。
        rd.check_dicts(self.client, log=self.log)
        with self.assertRaises(rd.ReleaseError) as cm:
            rd.check_dicts(self.client, legacy_clean=True, log=self.log)
        self.assertIn("旧资源未清理", str(cm.exception))

        self.world.before = None
        self.world.reset_requests()
        errors = rd.cleanup_legacy_command(self.client, log=self.log)

        self.assertEqual(errors, [])
        for key in ("github", "cnb"):
            self.assertEqual(set(self.world.releases[key]), {rd.RELEASE_TAG})
            self.assertEqual(self.world.tags[key], {rd.RELEASE_TAG})
            self.assertEqual(self.world.latest[key], rd.RELEASE_TAG)
        self.assertEqual(self.uploaded_names("github"), [])
        self.assertEqual(self.uploaded_names("cnb"), [])
        rd.check_dicts(self.client, legacy_clean=True, log=self.log)
        self.assert_no_token_leak()

    def test_cli_publish_returns_2_with_rerun_hint_when_cleanup_incomplete(self):
        self.make_world()
        for key in ("github", "cnb"):
            self.world.seed_legacy(key)
        self.world.before = self._fail_release_delete
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch.object(rd, "ReleaseClient", lambda: self.client), mock.patch.object(
            sys, "stdout", out
        ), mock.patch.object(sys, "stderr", err):
            rc = rd.main(
                [
                    "publish",
                    "--main-dir",
                    str(self.fx.main),
                    "--extra-dir",
                    str(self.fx.extra),
                    "--target-commit",
                    TARGET_COMMIT,
                    "--generated-at",
                    TS1,
                ]
            )
        self.assertEqual(rc, 2)
        self.assertIn("cleanup-legacy --yes", err.getvalue())
        text = out.getvalue() + err.getvalue()
        self.assertNotIn("test-gh-token", text)
        self.assertNotIn("test-cnb-token", text)

    def test_cli_publish_and_check_return_0_after_cleanup(self):
        self.make_world()
        with mock.patch.object(rd, "ReleaseClient", lambda: self.client), mock.patch.object(
            sys, "stdout", io.StringIO()
        ), mock.patch.object(sys, "stderr", io.StringIO()):
            rc = rd.main(
                [
                    "publish",
                    "--main-dir",
                    str(self.fx.main),
                    "--extra-dir",
                    str(self.fx.extra),
                    "--target-commit",
                    TARGET_COMMIT,
                    "--generated-at",
                    TS1,
                ]
            )
            self.assertEqual(rc, 0)
            rc = rd.main(["check", "--legacy-clean", "--main-dir", str(self.fx.main), "--extra-dir", str(self.fx.extra)])
        self.assertEqual(rc, 0)
        self.assertEqual(self.world.writes(key="github")[0]["method"], "POST")


class BambooIncrementalTest(DictsTestBase):
    """BambooIME 自有词库（BambooUpdate / BambooPopular）作为第 19、20 项随滚动 Release 发布。

    源目录：BambooUpdate 只在 main；BambooPopular 只在 extra-dicts；两者都生成 Release 资产。
    """

    def test_manifest_entry_and_asset_are_root_level_raw_bamboo(self):
        self.make_world()
        result = self.publish()
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        candidate = self.candidate()
        expected = {
            "BambooUpdate": ("BambooIME 增量词库", "BambooIME 自有的增量词条（非上游万象词库）"),
            "BambooPopular": ("搜狗网络新词", "来自 SogouPopularDict 的网络流行新词，已按内置全拼词库去重"),
        }
        for key in ("github", "cnb"):
            obj = self.manifest(key)
            self.assertEqual(obj["entries"][-2:][0]["id"], "BambooPopular")
            self.assertEqual(obj["entries"][-1]["id"], "BambooUpdate")
            for id_ in ("BambooUpdate", "BambooPopular"):
                bamboo = self.fx.bamboo_bytes(id_)
                asset = f"{id_}.dict.yaml"
                self.assertEqual(candidate.files[asset], bamboo)
                entry = next(e for e in obj["entries"] if e["id"] == id_)
                self.assertEqual(
                    entry,
                    {
                        "id": id_,
                        "kind": "bamboo",
                        "name": expected[id_][0],
                        "purpose": expected[id_][1],
                        "path": f"dicts/{asset}",
                        "asset": asset,
                        "targets": {
                            "base": f"dicts/{asset}",
                            "pro": f"dicts/{id_}.pro.dict.yaml",
                        },
                        "size": len(bamboo),
                        "sha256": rd.sha256_hex(bamboo),
                        "urls": {
                            "github": f"{GH_SITE}/releases/download/dicts/{asset}",
                            "cnb": f"{CNB_SITE}/-/releases/download/dicts/{asset}",
                        },
                    },
                )
                releases = self.world.releases[key][rd.RELEASE_TAG]["assets"]
                self.assertEqual(releases[asset]["data"], bamboo)
            self.assertNotIn("wanxiang_bamboo.dict.yaml", self.world.releases[key][rd.RELEASE_TAG]["assets"])
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_only_bamboo_change_replaces_only_bamboo_and_manifest(self):
        self.make_world()
        self.publish()
        self.fx.bump("BambooUpdate")
        old_ids = {key: self.asset_ids(key) for key in ("github", "cnb")}
        old_manifest = self.manifest_raw("github")
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertTrue(result["wrote"])
        self.assertEqual(result["cleanup_errors"], [])
        new_bamboo = self.fx.bamboo_bytes("BambooUpdate")
        candidate = self.candidate(stamp=TS2)
        self.assertEqual(candidate.files["BambooUpdate.dict.yaml"], new_bamboo)
        for key in ("github", "cnb"):
            self.assertEqual(
                self.uploaded_names(key),
                ["BambooUpdate.dict.yaml", rd.MANIFEST_NAME],
            )
            assets = self.world.releases[key][rd.RELEASE_TAG]["assets"]
            self.assertEqual(assets["BambooUpdate.dict.yaml"]["data"], new_bamboo)
            self.assertNotEqual(
                assets["BambooUpdate.dict.yaml"]["id"],
                old_ids[key]["BambooUpdate.dict.yaml"],
            )
            for name in candidate.files:
                if name in ("BambooUpdate.dict.yaml",):
                    continue
                self.assertEqual(assets[name]["id"], old_ids[key][name], f"{key} {name} 不应重建")
            entry = next(
                e for e in self.manifest(key)["entries"] if e["id"] == "BambooUpdate"
            )
            self.assertEqual(entry["sha256"], rd.sha256_hex(new_bamboo))
            self.assertEqual(entry["size"], len(new_bamboo))
            self.assertNotEqual(self.manifest_raw(key), old_manifest)
            self.assertEqual(self.manifest_raw(key), rd.render_manifest(candidate))
        self.assert_no_token_leak()
        rd.check_dicts(self.client, log=self.log)

    def test_bamboo_popular_change_reads_extra_and_replaces_only_that_asset_and_manifest(self):
        self.make_world()
        self.publish()
        self.fx.bump("BambooPopular")
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertTrue(result["wrote"])
        new_data = self.fx.bamboo_bytes("BambooPopular")
        self.assertEqual((self.fx.extra / "dicts" / "BambooPopular.dict.yaml").read_bytes(), new_data)
        self.assertFalse((self.fx.main / "dicts" / "BambooPopular.dict.yaml").exists())
        candidate = self.candidate(stamp=TS2)
        self.assertEqual(candidate.files["BambooPopular.dict.yaml"], new_data)
        for key in ("github", "cnb"):
            self.assertEqual(self.uploaded_names(key), ["BambooPopular.dict.yaml", rd.MANIFEST_NAME])
            self.assertEqual(self.manifest(key)["entries"][-2]["id"], "BambooPopular")
        rd.check_dicts(self.client, log=self.log)

    def test_bamboo_popular_in_main_is_rejected_as_unlisted(self):
        fx = DictsFixture(self.tmp / "popular-in-main")
        (fx.main / "dicts" / "BambooPopular.dict.yaml").write_bytes(fx.bamboo_bytes("BambooPopular"))
        with self.assertRaises(rd.ReleaseError) as cm:
            rd.load_candidate(fx.main, fx.extra, generated_at=TS1, source_commit=TARGET_COMMIT)
        message = str(cm.exception)
        self.assertIn("main", message)
        self.assertIn("BambooPopular.dict.yaml", message)
        self.assertIn("白名单", message)

    def test_bamboo_noop_publish_does_not_write(self):
        self.make_world()
        self.publish()
        self.world.reset_requests()
        result = self.publish(stamp=TS2)
        self.assertFalse(result["wrote"])
        self.assertEqual(self.gh_uploaded_names(), [])
        self.assertEqual(self.cnb_uploaded_names(), [])

    def test_missing_bamboo_file_is_rejected_before_writes(self):
        self.make_world()
        (self.fx.main / "dicts" / "BambooUpdate.dict.yaml").unlink()
        with self.assertRaises(rd.ReleaseError) as cm:
            self.publish()
        self.assertIn("BambooUpdate.dict.yaml", str(cm.exception))
        self.assertEqual(self.world.requests, [])
        self.assertEqual(self.world.releases, {"github": {}, "cnb": {}})


class WorkflowContractTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[2]

    def test_release_workflow_triggers_commands_and_permissions(self):
        path = self.ROOT / ".github" / "workflows" / "release-dicts.yml"
        text = path.read_text(encoding="utf-8")
        self.assertIn("name: release-dicts", text)
        self.assertIn('cron: "17 20 * * *"', text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("workflow_run:", text)
        self.assertIn('workflows: ["sync-dicts", "rebuild-bamboo"]', text)
        self.assertIn("types: [completed]", text)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", text)
        self.assertIn("permissions:\n  contents: write", text)
        self.assertIn("  group: release-dicts\n  cancel-in-progress: false", text)
        self.assertIn('git archive "$MAIN_COMMIT" | tar -x -C "$MAIN_DIR"', text)
        self.assertIn('git archive "$EXTRA_COMMIT" | tar -x -C "$EXTRA_DIR"', text)
        self.assertIn("python -m unittest discover -s tools/tests -v", text)
        self.assertIn("python tools/release_dicts.py publish", text)
        self.assertIn('--target-commit "$MAIN_COMMIT"', text)
        self.assertIn("--dry-run", text)
        self.assertIn("python tools/release_dicts.py check", text)
        self.assertIn("--legacy-clean", text)
        self.assertIn("${{ secrets.GITHUB_TOKEN }}", text)
        self.assertIn("${{ secrets.CNB_TOKEN }}", text)
        self.assertNotIn('--target-commit "$EXTRA_COMMIT"', text)

    def test_old_workflow_is_gone_and_build_tracks_the_new_one(self):
        import build

        self.assertIn(".github/workflows/release-dicts.yml", build.REPOSITORY_FILES)
        self.assertIn(".github/workflows/rebuild-bamboo.yml", build.REPOSITORY_FILES)
        self.assertNotIn(".github/workflows/release-extra.yml", build.REPOSITORY_FILES)
        self.assertFalse((self.ROOT / ".github" / "workflows" / "release-extra.yml").exists())
        self.assertFalse((self.ROOT / "tools" / "release_extra.py").exists())
        self.assertFalse((self.ROOT / "tools" / "tests" / "test_release_extra.py").exists())

    def test_rebuild_bamboo_workflow_only_reacts_to_bamboo_source_and_mirrors_main(self):
        path = self.ROOT / ".github" / "workflows" / "rebuild-bamboo.yml"
        text = path.read_text(encoding="utf-8")
        self.assertIn("name: rebuild-bamboo", text)
        self.assertIn("  push:\n    branches: [source]\n    paths:\n      - \"sources/bamboo/BambooUpdate.dict.yaml\"\n      - \"sources/bamboo/BambooPopular.dict.yaml\"", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("schedule:", text)
        self.assertIn("permissions:\n  contents: write", text)
        self.assertIn("  group: rebuild-bamboo\n  cancel-in-progress: false", text)
        self.assertIn("python tools/build.py main --out", text)
        self.assertIn("python tools/build.py verify --main", text)
        self.assertIn("--full", text)
        self.assertIn("git push --atomic origin", text)
        self.assertIn("cnb.cool/${CNB_REPO}.git", text)
        self.assertIn("${{ secrets.CNB_TOKEN }}", text)
        self.assertIn("refs/heads/main", text)
        self.assertIn("refs/heads/extra-dicts", text)
        self.assertIn("python tools/sync_dicts.py refresh-extra --current", text)
        self.assertIn("cp -a \"$EXTRA_OUT/.\" \"$EXTRA_WT/\"", text)
        # 只重建 main 与 extra-dicts 并镜像，不触发上游词典同步。
        self.assertNotIn("sync_dicts.py apply", text)
        self.assertNotIn("sync_dicts.py fetch", text)
        self.assertNotIn("sync-dicts.yml", text)
