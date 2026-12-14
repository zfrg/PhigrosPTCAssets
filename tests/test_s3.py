"""s3.py:上传、内容去重与 key 拼接(使用假的 boto3 client,不需要真实桶)。"""
import hashlib

import pytest

from phigros.s3 import (
    ASSET_CACHE_CONTROL,
    INDEX_CACHE_CONTROL,
    S3ConfigError,
    S3Store,
)


class MissingKey(Exception):
    """模拟各 S3 兼容实现的 404。"""

    response = {"Error": {"Code": "NoSuchKey"}}


class FakeClient:
    """记录 put_object 调用,并按 put 的内容返回 ETag。"""

    def __init__(self, existing=None, blobs=None):
        self.objects = dict(existing or {})
        self.blobs = dict(blobs or {})
        self.puts = []

    def list_objects_v2(self, **kwargs):
        prefix = kwargs.get("Prefix", "")
        contents = [
            {"Key": key, "ETag": '"%s"' % etag}
            for key, etag in sorted(self.objects.items())
            if key.startswith(prefix)
        ]
        return {"Contents": contents, "IsTruncated": False}

    def get_object(self, **kwargs):
        key = kwargs["Key"]
        if key not in self.blobs:
            raise MissingKey(key)
        import io

        return {"Body": io.BytesIO(self.blobs[key])}

    def put_object(self, **kwargs):
        key, body = kwargs["Key"], kwargs["Body"]
        etag = hashlib.md5(body).hexdigest()
        self.objects[key] = etag
        self.blobs[key] = body
        self.puts.append(kwargs)
        return {"ETag": '"%s"' % etag}


def _store(client, prefix=""):
    return S3Store(bucket="bucket", prefix=prefix, client=client)


def test_put_uploads_and_records_md5():
    client = FakeClient()
    store = _store(client)
    assert store.put("charts/foo/EZ.json", b"{}") is True
    assert store.uploaded == 1
    assert client.puts[0]["Key"] == "charts/foo/EZ.json"
    assert client.puts[0]["ContentType"] == "application/json"


def test_put_skips_unchanged_content():
    body = b'{"count":1}'
    client = FakeClient({"chapters/phigros.json": hashlib.md5(body).hexdigest()})
    store = _store(client)
    store.load_existing()

    assert store.put("chapters/phigros.json", body) is False
    assert store.uploaded == 0
    assert store.skipped == 1
    assert client.puts == []

    # 内容变了才真正上传
    assert store.put("chapters/phigros.json", b'{"count":2}') is True
    assert store.uploaded == 1


def test_put_skips_duplicate_within_same_run():
    client = FakeClient()
    store = _store(client)
    assert store.put("a.png", b"same") is True
    assert store.put("a.png", b"same") is False
    assert store.uploaded == 1
    assert store.skipped == 1


def test_prefix_applied_to_keys_and_listing():
    client = FakeClient({"lib/charts/foo/EZ.json": "x"})
    store = _store(client, prefix="lib")
    assert store.key("charts/foo/EZ.json") == "lib/charts/foo/EZ.json"
    existing = store.load_existing()
    assert "lib/charts/foo/EZ.json" in existing


def test_content_types():
    client = FakeClient()
    store = _store(client)
    store.put("a.json", b"{}")
    store.put("a.png", b"\x89PNG")
    store.put("a.ogg", b"OggS")
    store.put("a.html", b"<html>")
    store.put("noext", b"x")
    types = {p["Key"]: p["ContentType"] for p in client.puts}
    assert types["a.json"] == "application/json"
    assert types["a.png"] == "image/png"
    assert types["a.ogg"] == "audio/ogg"
    assert types["a.html"].startswith("text/html")
    assert types["noext"] == "application/octet-stream"


def test_cache_control_differs_for_index():
    client = FakeClient()
    store = _store(client)
    store.put("chapters/phigros.json", b"{}")
    store.put("charts/foo/EZ.json", b"{}")
    store.put("version.txt", b"4.0.1")
    cache = {p["Key"]: p["CacheControl"] for p in client.puts}
    assert cache["chapters/phigros.json"] == INDEX_CACHE_CONTROL
    assert cache["charts/foo/EZ.json"] == ASSET_CACHE_CONTROL
    # 版本状态与索引一样需要及时更新
    assert cache["version.txt"] == INDEX_CACHE_CONTROL


def test_accepts_bytesio_and_str():
    from io import BytesIO

    client = FakeClient()
    store = _store(client)
    store.put("a.png", BytesIO(b"raw"))
    store.put("b.json", '{"x":1}')
    bodies = {p["Key"]: p["Body"] for p in client.puts}
    assert bodies["a.png"] == b"raw"
    assert bodies["b.json"] == b'{"x":1}'


def test_missing_bucket_raises():
    with pytest.raises(S3ConfigError):
        S3Store(bucket="", client=FakeClient())


def test_from_env_requires_bucket(monkeypatch):
    for name in ("S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(S3ConfigError):
        S3Store.from_env()


def test_from_env_reads_settings(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "my-bucket")
    monkeypatch.setenv("S3_PREFIX", " lib / ")
    monkeypatch.setenv("S3_ENDPOINT", "https://s3.example.com")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "ak")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "sk")
    store = S3Store.from_env(client=FakeClient())
    assert store.bucket == "my-bucket"
    assert store.prefix == "lib"
    assert store.endpoint == "https://s3.example.com"


def test_report_returns_summary():
    client = FakeClient()
    store = _store(client)
    store.put("a.json", b"x" * 2048)
    message = store.report()
    assert "1" in message and "跳过 0" in message


def test_get_text_reads_object():
    client = FakeClient(blobs={"version.txt": b"4.0.1\n"})
    store = _store(client)
    assert store.get_text("version.txt") == "4.0.1"


def test_get_text_returns_default_when_missing():
    store = _store(FakeClient())
    assert store.get_text("version.txt") == ""
    assert store.get_text("version.txt", "x") == "x"


def test_get_text_uses_prefix():
    client = FakeClient(blobs={"lib/version.txt": b"4.0.1"})
    store = _store(client, prefix="lib")
    assert store.get_text("version.txt") == "4.0.1"


def test_get_text_roundtrip_after_put():
    client = FakeClient()
    store = _store(client)
    assert store.get_text("version.txt") == ""
    store.put("version.txt", b"4.0.1")
    assert store.get_text("version.txt") == "4.0.1"


def test_get_text_propagates_unexpected_errors():
    class Broken:
        def get_object(self, **kwargs):
            raise RuntimeError("网络中断")

    store = S3Store(bucket="bucket", client=Broken())
    with pytest.raises(RuntimeError):
        store.get_text("version.txt")
