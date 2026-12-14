"""main.py:发布目标选择、URL 前缀推导、版本比对与命令行参数。"""
import os

import pytest

import main as app
from phigros.s3 import S3Store
from tests.test_s3 import FakeClient


def test_is_newer():
    assert app.is_newer("4.0.1", "3.20.0") is True
    assert app.is_newer("3.20.0", "3.20.0") is False
    assert app.is_newer("3.9.0", "3.20.0") is False
    assert app.is_newer("3.20.1", "3.20.0") is True
    assert app.is_newer("4.0.0", "") is True


def test_resolve_target_defaults_to_s3(monkeypatch):
    monkeypatch.delenv("PUBLISH_TARGET", raising=False)
    assert app.resolve_target() == "s3"


def test_resolve_target_accepts_dist(monkeypatch):
    monkeypatch.setenv("PUBLISH_TARGET", "dist")
    assert app.resolve_target() == "dist"
    monkeypatch.setenv("PUBLISH_TARGET", " S3 ")
    assert app.resolve_target() == "s3"


def test_resolve_target_rejects_unknown(monkeypatch):
    monkeypatch.setenv("PUBLISH_TARGET", "oss")
    with pytest.raises(SystemExit) as exc:
        app.resolve_target()
    assert "PUBLISH_TARGET" in str(exc.value)


def test_build_store_selects_backend(monkeypatch):
    monkeypatch.setenv("PUBLISH_TARGET", "s3")
    monkeypatch.setenv("S3_BUCKET", "b")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "k")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "s")
    assert isinstance(app.build_store("s3"), S3Store)

    from phigros.diststore import DistStore

    assert isinstance(app.build_store("dist"), DistStore)


def test_resolve_prefix_prefers_env(monkeypatch):
    monkeypatch.setenv("URL_PREFIX", "https://cdn.example.com/")
    assert app.resolve_prefix("s3", "bucket", "https://s3.example.com") == \
        "https://cdn.example.com"


def test_resolve_prefix_falls_back_to_endpoint(monkeypatch):
    monkeypatch.delenv("URL_PREFIX", raising=False)
    assert app.resolve_prefix("s3", "my-bucket", "https://s3.example.com") == \
        "https://s3.example.com/my-bucket"


def test_resolve_prefix_requires_url_on_aws(monkeypatch):
    monkeypatch.delenv("URL_PREFIX", raising=False)
    with pytest.raises(SystemExit) as exc:
        app.resolve_prefix("s3", "my-bucket", None)
    assert "URL_PREFIX" in str(exc.value)


def test_resolve_prefix_dist_uses_github_pages(monkeypatch):
    monkeypatch.delenv("URL_PREFIX", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", "zfrg/PhigrosPTCAssets")
    assert app.resolve_prefix("dist", None, None) == \
        "https://zfrg.github.io/PhigrosPTCAssets"


def test_resolve_prefix_dist_without_repo(monkeypatch):
    monkeypatch.delenv("URL_PREFIX", raising=False)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    with pytest.raises(SystemExit) as exc:
        app.resolve_prefix("dist", None, None)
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


def test_version_key_lives_in_backend():
    """版本状态跟后端走:S3 对象 / dist/version.txt,都不进源码分支。"""
    store = S3Store(bucket="b", prefix="lib", client=FakeClient())
    assert store.key(app.VERSION_KEY) == "lib/version.txt"
    assert store.describe(app.VERSION_KEY) == "s3://b/lib/version.txt"

    from phigros.diststore import DistStore

    local = DistStore(root="dist")
    assert local.key(app.VERSION_KEY) == "version.txt"
    assert local.describe(app.VERSION_KEY) == os.path.join("dist", "version.txt")


def test_version_not_tracked_in_repo():
    """两种后端都不把 version.txt 写到仓库根,源码分支不应保留它。"""
    assert not os.path.exists(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "version.txt")
    )
