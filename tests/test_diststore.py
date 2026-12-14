"""diststore.py:本地 dist/ 目录后端(与 S3Store 同接口)。"""
import os

import pytest

from phigros.diststore import DistStore


def _store(tmp_path, root="dist"):
    store = DistStore(root=str(tmp_path / root))
    store.ping()
    return store


def test_put_writes_file_under_root(tmp_path):
    store = _store(tmp_path)
    assert store.put("charts/foo/EZ.json", b"{}") is True
    path = tmp_path / "dist" / "charts" / "foo" / "EZ.json"
    assert path.read_bytes() == b"{}"
    assert store.uploaded == 1


def test_key_matches_s3_layout(tmp_path):
    """dist 下的相对路径必须与 S3 的对象 key 逐字一致。"""
    store = _store(tmp_path)
    for rel in ("charts/foo/EZ.json", "music/foo.ogg",
                "illustrationsLowRes/foo.png", "chapters/phigros.json",
                "version.txt"):
        assert store.key(rel) == rel
        store.put(rel, b"x")
    assert (tmp_path / "dist" / "version.txt").read_bytes() == b"x"


def test_put_skips_unchanged_content(tmp_path):
    store = _store(tmp_path)
    assert store.put("charts/foo/EZ.json", b"{}") is True
    assert store.put("charts/foo/EZ.json", b"{}") is False
    assert store.put("charts/foo/EZ.json", b"[]") is True
    assert (store.uploaded, store.skipped) == (2, 1)


def test_get_text_roundtrip_and_default(tmp_path):
    store = _store(tmp_path)
    assert store.get_text("version.txt") == ""
    store.put("version.txt", b"4.0.1\n")
    assert store.get_text("version.txt") == "4.0.1"


def test_describe_is_local_path(tmp_path):
    store = _store(tmp_path)
    assert store.describe("version.txt").endswith(os.path.join("dist", "version.txt"))


def test_ping_creates_root(tmp_path):
    store = DistStore(root=str(tmp_path / "fresh"))
    assert not (tmp_path / "fresh").exists()
    store.ping()
    assert (tmp_path / "fresh").is_dir()


def test_from_env_honours_dist_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DIST_DIR", str(tmp_path / "elsewhere"))
    store = DistStore.from_env()
    store.ping()
    store.put("version.txt", b"1.0.0")
    assert (tmp_path / "elsewhere" / "version.txt").read_bytes() == b"1.0.0"


def test_has_no_bucket_like_s3():
    """dist 后端没有桶,main.resolve_prefix 靠它区分推导方式。"""
    store = DistStore()
    assert store.bucket is None and store.endpoint is None


def test_report_mentions_counts(tmp_path):
    store = _store(tmp_path)
    store.put("charts/foo/EZ.json", b"x" * 2048)
    message = store.report()
    assert "1" in message and "跳过 0" in message


def test_put_accepts_str_and_bytesio(tmp_path):
    from io import BytesIO

    store = _store(tmp_path)
    store.put("chapters/phigros.json", "{}")
    store.put("charts/foo/EZ.json", BytesIO(b"{}"))
    assert store.get_text("chapters/phigros.json") == "{}"
    assert store.get_text("charts/foo/EZ.json") == "{}"
