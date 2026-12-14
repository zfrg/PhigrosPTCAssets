"""common.py:提取开关、ID 归一化与 URL 拼接。"""
from phigros.common import (
    DEFAULT_TYPES,
    env_bool,
    load_types,
    resource_url,
    strip_dot0,
)


def test_strip_dot0():
    assert strip_dot0("foo.0") == "foo"
    assert strip_dot0("foo") == "foo"
    assert strip_dot0("") == ""
    # 只去掉一个 .0
    assert strip_dot0("foo.0.0") == "foo.0"


def test_resource_url():
    assert resource_url("https://cdn.example.com", "charts/a/EZ.json") == \
        "https://cdn.example.com/charts/a/EZ.json"
    # 前缀尾斜杠与 key 首斜杠都会被规整
    assert resource_url("https://cdn.example.com/", "/charts/a/EZ.json") == \
        "https://cdn.example.com/charts/a/EZ.json"
    assert resource_url("", "charts/a/EZ.json") == "/charts/a/EZ.json"


def test_env_bool(monkeypatch):
    monkeypatch.delenv("TEST_FLAG", raising=False)
    assert env_bool("TEST_FLAG", True) is True
    monkeypatch.setenv("TEST_FLAG", "")
    assert env_bool("TEST_FLAG", False) is False
    for truthy in ("1", "true", "TRUE", "yes", "on"):
        monkeypatch.setenv("TEST_FLAG", truthy)
        assert env_bool("TEST_FLAG", False) is True
    for falsy in ("0", "false", "no", "off"):
        monkeypatch.setenv("TEST_FLAG", falsy)
        assert env_bool("TEST_FLAG", True) is False


def test_load_types_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # 仓库根没有 config.ini 时用默认值
    types = load_types(str(tmp_path / "missing.ini"))
    assert types == DEFAULT_TYPES
    # 默认只上传低清曲绘,原图与模糊关闭
    assert types["illustrationLowRes"] is True
    assert types["illustration"] is False
    assert types["illustrationBlur"] is False


def test_load_types_from_ini(tmp_path, monkeypatch):
    config = tmp_path / "config.ini"
    config.write_text(
        "[TYPES]\nchart = false\nillustrationlowres = false\n", encoding="utf8"
    )
    monkeypatch.delenv("EXTRACT_CHART", raising=False)
    monkeypatch.delenv("EXTRACT_ILLUSTRATION_LOWRES", raising=False)
    types = load_types(str(config))
    assert types["chart"] is False
    assert types["illustrationLowRes"] is False
    assert types["music"] is True


def test_env_overrides_ini(tmp_path, monkeypatch):
    config = tmp_path / "config.ini"
    config.write_text("[TYPES]\nchart = true\n", encoding="utf8")
    monkeypatch.setenv("EXTRACT_CHART", "false")
    assert load_types(str(config))["chart"] is False
    monkeypatch.setenv("EXTRACT_CHART", "true")
    assert load_types(str(config))["chart"] is True
