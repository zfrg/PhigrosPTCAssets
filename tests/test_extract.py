"""extract.handle:资产归类 -> 解码 -> 上传 -> 资源登记 的完整链路。

用假的 UnityPy entry 模拟包内资产,配合假的 S3 client,不需要真实 APK 或桶。
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from phigros import extract
from phigros.s3 import S3Store
from tests.test_s3 import FakeClient


class FakeObject:
    def __init__(self, text=None, image=None, audio=None, samples=None):
        self.text = text
        self.image = image
        self.m_AudioData = audio
        self.samples = samples or {}


class FakeEntry:
    """模拟 UnityPy 的 ObjectReader:get_filtered_objects 返回的对象需再 .read()。"""

    class _Reader:
        def __init__(self, obj):
            self._obj = obj

        def read(self):
            return self._obj

    def __init__(self, obj):
        self._obj = obj

    def get_filtered_objects(self, classes):
        return iter([FakeEntry._Reader(self._obj)])


@pytest.fixture
def env():
    client = FakeClient()
    store = S3Store(bucket="bucket", client=client)
    pool = ThreadPoolExecutor(2)
    futures = []
    resources = {}
    yield store, pool, futures, resources
    from concurrent.futures import wait

    wait(futures)
    pool.shutdown(wait=True)


def _handle(env, key, obj, types=None):
    store, pool, futures, resources = env
    merged = dict(extract_types())
    merged.update(types or {})
    produced = extract.handle(key, FakeEntry(obj), merged, store, pool,
                              None, resources, futures)
    from concurrent.futures import wait

    wait(futures)
    return produced, resources, store


def extract_types():
    return {
        "chart": True,
        "illustration": False,
        "illustrationBlur": False,
        "illustrationLowRes": True,
        "music": True,
        "avatar": False,
    }


def test_chart_uploaded_and_tracked(env):
    produced, resources, store = _handle(
        env, "foo.0/Chart_EZ.json", FakeObject(text='{"offset":0}')
    )
    assert produced is True
    # 曲ID 已去掉 .0
    assert resources["foo"]["charts"]["EZ"] == "charts/foo/EZ.json"
    assert "charts/foo/EZ.json" in store._existing


def test_chart_level_kept_verbatim(env):
    _handle(env, "foo.0/Chart_Legacy.json", FakeObject(text="{}"))
    produced, resources, _ = _handle(env, "bar.0/Chart_SP.json", FakeObject(text="{}"))
    assert produced is True
    assert "Legacy" in resources["foo"]["charts"]
    assert "SP" in resources["bar"]["charts"]


def test_music_ogg_passthrough(env):
    produced, resources, store = _handle(
        env, "foo.0/music.wav", FakeObject(audio=b"OggS" + b"\x00" * 32)
    )
    assert produced is True
    assert resources["foo"]["song"] == "music/foo.ogg"
    assert "music/foo.ogg" in store._existing


def test_illustration_lowres_only(env):
    image = Image.new("RGB", (8, 8), (255, 0, 0))
    produced, resources, store = _handle(
        env, "foo.0/IllustrationLowRes.png", FakeObject(image=image)
    )
    assert produced is True
    assert resources["foo"]["illustrations"] == [
        {"variant": "lowres", "level": None, "rel": "illustrationsLowRes/foo.png"}
    ]
    assert "illustrationsLowRes/foo.png" in store._existing


def test_illustration_from_jpg(env):
    """4.x APK 里的曲绘是 .jpg,提取产物仍统一转存为 .png。"""
    image = Image.new("RGB", (8, 8), (0, 0, 255))
    produced, resources, store = _handle(
        env, "foo.0/IllustrationLowRes.jpg", FakeObject(image=image)
    )
    assert produced is True
    assert resources["foo"]["illustrations"] == [
        {"variant": "lowres", "level": None, "rel": "illustrationsLowRes/foo.png"}
    ]
    assert "illustrationsLowRes/foo.png" in store._existing


def test_illustration_differential_level(env):
    image = Image.new("RGB", (8, 8))
    _handle(env, "foo.0/IllustrationLowRes_EZ.png", FakeObject(image=image))
    produced, resources, _ = _handle(
        env, "foo.0/IllustrationLowRes.png", FakeObject(image=image)
    )
    assert produced is True
    rels = [item["rel"] for item in resources["foo"]["illustrations"]]
    assert rels == ["illustrationsLowRes/foo_EZ.png", "illustrationsLowRes/foo.png"]


def test_disabled_types_are_skipped(env):
    image = Image.new("RGB", (8, 8))
    # 原图默认关闭
    produced, resources, store = _handle(
        env, "foo.0/Illustration.png", FakeObject(image=image)
    )
    assert produced is False
    assert resources == {}

    # 关闭谱面
    produced, _, _ = _handle(env, "foo.0/Chart_EZ.json", FakeObject(text="{}"),
                             types={"chart": False})
    assert produced is False


def test_blur_disabled_by_default(env):
    image = Image.new("RGB", (8, 8))
    produced, _, _ = _handle(env, "foo.0/IllustrationBlur.png", FakeObject(image=image))
    assert produced is False


def test_avatar_disabled_by_default(env):
    produced, _, _ = _handle(env, "avatar.someone", FakeObject(image=Image.new("RGB", (4, 4))))
    assert produced is False


def test_unrecognized_key_produces_nothing(env):
    produced, resources, store = _handle(env, "foo.0/SomeOther.txt", FakeObject(text="x"))
    assert produced is False
    assert resources == {}
    assert store.uploaded == 0


def test_missing_asset_object_is_skipped(env):
    class EmptyEntry:
        def get_filtered_objects(self, classes):
            return iter([])

    store, pool, futures, resources = env
    produced = extract.handle("foo.0/Chart_EZ.json", EmptyEntry(), extract_types(),
                              store, pool, None, resources, futures)
    from concurrent.futures import wait

    wait(futures)
    assert produced is False
    assert resources == {}


def test_failed_upload_is_not_recorded(env):
    """上传失败时不能登记资源 key,否则 phigros.json 会引用 404。"""
    from concurrent.futures import wait

    class BoomStore:
        def put(self, *args, **kwargs):
            raise RuntimeError("模拟上传失败")

    store, pool, futures, resources = env
    produced = extract.handle("foo.0/Chart_EZ.json", FakeEntry(FakeObject(text="{}")),
                              extract_types(), BoomStore(), pool, None,
                              resources, futures)
    wait(futures)
    assert produced is True
    assert resources["foo"]["charts"] == {}

    produced = extract.handle("foo.0/IllustrationLowRes.png",
                              FakeEntry(FakeObject(image=Image.new("RGB", (4, 4)))),
                              extract_types(), BoomStore(), pool, None,
                              resources, futures)
    wait(futures)
    assert produced is True
    assert resources["foo"]["illustrations"] == []

    produced = extract.handle("foo.0/music.wav",
                              FakeEntry(FakeObject(audio=b"OggS" + b"\x00" * 8)),
                              extract_types(), BoomStore(), pool, None,
                              resources, futures)
    wait(futures)
    assert produced is True
    assert resources["foo"]["song"] is None
