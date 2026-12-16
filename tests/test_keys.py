"""keys.py:Addressables 资产 key 归类。"""
from phigros.keys import classify, illustration_variant


def test_classify_chart():
    assert classify("foo.0/Chart_EZ.json") == ("chart", "foo.0", "EZ")
    # 通用匹配:不限于两字母难度名
    assert classify("foo.0/Chart_SP.json") == ("chart", "foo.0", "SP")
    assert classify("foo.0/Chart_Legacy.json") == ("chart", "foo.0", "Legacy")
    assert classify("foo.0/Chart_.json") is None
    assert classify("foo.0/NotChart_EZ.json") is None


def test_classify_music():
    assert classify("foo.0/music.wav") == ("music", "foo.0", None)
    assert classify("foo.0/music") == ("music", "foo.0", None)
    assert classify("foo.0/music_preview.wav") is None


def test_classify_illustration():
    assert classify("foo.0/Illustration.png") == \
        ("illustration", "foo.0", ("base", None))
    assert classify("foo.0/IllustrationLowRes.png") == \
        ("illustration", "foo.0", ("lowres", None))
    assert classify("foo.0/IllustrationBlur.png") == \
        ("illustration", "foo.0", ("blur", None))
    # 第九章谢幕曲的四难度差分曲绘
    assert classify("foo.0/IllustrationLowRes_EZ.png") == \
        ("illustration", "foo.0", ("lowres", "EZ"))
    assert classify("foo.0/Illustration_AT.png") == \
        ("illustration", "foo.0", ("base", "AT"))


def test_classify_illustration_jpg():
    """4.x APK 里的曲绘是 .jpg,只认 .png 会把整批曲绘静默丢掉。"""
    assert classify("foo.0/Illustration.jpg") == \
        ("illustration", "foo.0", ("base", None))
    assert classify("foo.0/IllustrationLowRes.jpg") == \
        ("illustration", "foo.0", ("lowres", None))
    assert classify("foo.0/IllustrationBlur.jpg") == \
        ("illustration", "foo.0", ("blur", None))
    assert classify("foo.0/IllustrationLowRes_HD.jpg") == \
        ("illustration", "foo.0", ("lowres", "HD"))
    assert classify("foo.0/IllustrationBlur_AT.jpg") == \
        ("illustration", "foo.0", ("blur", "AT"))


def test_classify_illustration_locked_variant_skipped():
    """第九章锁定态曲绘(.c9Locked)不是可发布的曲绘,应当跳过。"""
    assert classify("foo.0/Illustration.jpg.c9Locked") is None
    assert classify("foo.0/IllustrationLowRes.jpg.c9Locked") is None


def test_classify_avatar():
    assert classify("avatar.someone") == ("avatar", "someone", None)
    assert classify("avatar.someone.png") == ("avatar", "someone", None)


def test_classify_ignores_unrelated():
    assert classify("Assets/Tracks/something.txt") is None
    assert classify("no_slash_here") is None
    assert classify("/Chart_EZ.json") is None  # 无父目录
    assert classify("foo.0/IllustrationExtra.png") is None


def test_illustration_variant():
    assert illustration_variant("Illustration") == ("base", None)
    assert illustration_variant("IllustrationBlur") == ("blur", None)
    assert illustration_variant("IllustrationLowRes") == ("lowres", None)
    assert illustration_variant("IllustrationLowRes_AT") == ("lowres", "AT")
    assert illustration_variant("Illustration_IN") == ("base", "IN")
    assert illustration_variant("IllustrationWeird") == (None, None)
