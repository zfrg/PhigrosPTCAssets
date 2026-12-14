"""main.py:URL 前缀推导、版本比对与命令行参数。"""
import pytest

import main as app
from tests.test_s3 import FakeClient
from phigros.s3 import S3Store


def test_is_newer():
    assert app.is_newer("4.0.1", "3.20.0") is True
    assert app.is_newer("3.20.0", "3.20.0") is False
    assert app.is_newer("3.9.0", "3.20.0") is False
    assert app.is_newer("3.20.1", "3.20.0") is True
    assert app.is_newer("4.0.0", "") is True


def test_resolve_prefix_prefers_env(monkeypatch):
    monkeypatch.setenv("URL_PREFIX", "https://cdn.example.com/")
    assert app.resolve_prefix("bucket", "https://s3.example.com") == \
        "https://cdn.example.com"


def test_resolve_prefix_falls_back_to_endpoint(monkeypatch):
    monkeypatch.delenv("URL_PREFIX", raising=False)
    assert app.resolve_prefix("my-bucket", "https://s3.example.com") == \
        "https://s3.example.com/my-bucket"


def test_resolve_prefix_requires_url_on_aws(monkeypatch):
    monkeypatch.delenv("URL_PREFIX", raising=False)
    with pytest.raises(SystemExit) as exc:
        app.resolve_prefix("my-bucket", None)
    assert "URL_PREFIX" in str(exc.value)


def test_parse_args_defaults():
    args = app.parse_args([])
    assert args.apk is None
    assert args.force is False
    assert args.version is None


def test_parse_args_positional_apk():
    args = app.parse_args(["/tmp/game.apk"])
    assert args.apk == "/tmp/game.apk"


def test_parse_args_force_and_version():
    args = app.parse_args(["/tmp/game.apk", "--force", "--version", "4.0.1"])
    assert args.force is True
    assert args.version == "4.0.1"


def test_env_flag(monkeypatch):
    monkeypatch.delenv("FORCE_UPDATE", raising=False)
    assert app.env_flag("FORCE_UPDATE") is False
    monkeypatch.setenv("FORCE_UPDATE", "true")
    assert app.env_flag("FORCE_UPDATE") is True


def test_version_key_is_bucket_root():
    # 版本状态随 S3_PREFIX 一起加前缀,但自身不能再挂在子目录下
    assert app.VERSION_KEY == "version.txt"
    store = S3Store(bucket="b", prefix="lib", client=FakeClient())
    assert store.key(app.VERSION_KEY) == "lib/version.txt"


def test_version_not_tracked_in_repo():
    """版本状态已迁移到 S3,源码分支不应再保留 version.txt。"""
    import os

    assert not os.path.exists(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "version.txt")
    )
