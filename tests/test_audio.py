"""audio.py:音乐容器识别(纯逻辑部分)。"""
from phigros.audio import detect


def test_detect_ogg():
    assert detect(b"OggS" + b"\x00" * 16) == "ogg"


def test_detect_wav():
    assert detect(b"RIFF" + b"\x00" * 16) == "wav"


def test_detect_m4a():
    assert detect(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 8) == "m4a"


def test_detect_unknown_container():
    # FSB5 容器没有已知魔数,需要走 fsb5 重建
    assert detect(b"FSB5" + b"\x00" * 16) is None
    assert detect(b"") is None
