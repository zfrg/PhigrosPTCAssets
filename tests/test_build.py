"""build.py:谱面库生成与 URL 拼接。"""
import json

from phigros.build import render, serialize, song_id, slots
from phigros.common import strip_dot0


def _info(difficulty, levels=None, charter=None):
    count = len(difficulty)
    return {
        "name": "Foo",
        "composer": "Composer",
        "illustrator": "Illustrator",
        "difficulty": difficulty,
        "levels": levels if levels is not None else ["EZ", "HD", "IN", "AT", "Legacy"][:count],
        "charter": charter if charter is not None else ["c%d" % i for i in range(count)],
    }


def _resources(charts, song=None, illustrations=None):
    return {
        "song": song,
        "charts": charts,
        "illustrations": illustrations or [],
    }


def test_song_id_strips_dot0():
    assert song_id("foo.0") == song_id("foo")
    assert song_id("foo").startswith("r")
    assert len(song_id("foo")) == 1 + 32


def test_slots_skips_unreleased_difficulty():
    info = _info(["12.0", "13.5", "14.9", "16.0", ""])
    got = slots(info)
    assert list(got) == ["EZ", "HD", "IN", "AT"]  # 末尾空槽跳过
    assert got["EZ"] == (12.0, "c0")
    assert got["AT"] == (16.0, "c3")


def test_slots_falls_back_to_fixed_order_without_levels():
    info = _info(["10.0", "11.0"])
    info["levels"] = []
    assert list(slots(info)) == ["EZ", "HD"]


def test_slots_pads_missing_levels_from_fixed_order():
    info = _info(["10.0", "11.0", "12.0", "13.0", "14.0"])
    info["levels"] = ["EZ", "HD", "IN", "AT"]  # 缺 Legacy
    assert list(slots(info)) == ["EZ", "HD", "IN", "AT", "Legacy"]


def test_render_only_emits_uploaded_charts():
    songs = {"foo": _info(["12.0", "13.5", "14.9", "16.0"])}
    # 只提取到了 EZ 与 IN,HD/AT 缺失
    resources = {"foo": _resources({"EZ": "charts/foo/EZ.json",
                                    "IN": "charts/foo/IN.json"})}
    data = render("https://cdn.example.com", songs, resources)

    assert data["count"] == 1
    assert [c["level"] for c in data["results"][0]["charts"]] == ["EZ", "IN"]
    urls = [c["chart"] for c in data["results"][0]["charts"]]
    assert urls == [
        "https://cdn.example.com/charts/foo/EZ.json",
        "https://cdn.example.com/charts/foo/IN.json",
    ]


def test_render_orders_charts_by_difficulty():
    songs = {"foo": _info(["12.0", "13.5", "14.9", "16.0"])}
    resources = {"foo": _resources({
        "AT": "charts/foo/AT.json",
        "EZ": "charts/foo/EZ.json",
        "IN": "charts/foo/IN.json",
        "HD": "charts/foo/HD.json",
    })}
    data = render("", songs, resources)
    assert [c["level"] for c in data["results"][0]["charts"]] == ["EZ", "HD", "IN", "AT"]


def test_render_skips_songs_without_charts():
    songs = {
        "foo": _info(["12.0"]),
        "bar": _info(["12.0"]),
    }
    resources = {"foo": _resources({"EZ": "charts/foo/EZ.json"})}
    data = render("", songs, resources)
    assert data["count"] == 1
    assert data["results"][0]["id"] == song_id("foo")


def test_render_includes_uploaded_chart_missing_metadata():
    """已上传但信息表里没有定数的难度(如 SP / Legacy)照样入库,定数给 ``?``。"""
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources({
        "EZ": "charts/foo/EZ.json",
        "SP": "charts/foo/SP.json",
    })}
    data = render("", songs, resources)
    charts = data["results"][0]["charts"]
    assert [c["level"] for c in charts] == ["EZ", "SP"]
    assert charts[0]["difficulty"] == 12.0
    assert charts[1]["difficulty"] == "?"
    assert charts[1]["charter"] == ""
    assert charts[1]["chart"] == "/charts/foo/SP.json"


def test_render_chart_ids():
    songs = {"foo": _info(["12.0", "13.5"])}
    resources = {"foo": _resources({"EZ": "charts/foo/EZ.json",
                                    "HD": "charts/foo/HD.json"})}
    data = render("", songs, resources)
    key = song_id("foo")
    assert [c["id"] for c in data["results"][0]["charts"]] == [key + "0EZ", key + "1HD"]


def test_render_illustration_priority_prefers_base():
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources(
        {"EZ": "charts/foo/EZ.json"},
        illustrations=[
            {"variant": "lowres", "level": None, "rel": "illustrationsLowRes/foo.png"},
            {"variant": "base", "level": None, "rel": "illustrations/foo.png"},
        ],
    )}
    data = render("", songs, resources)
    assert data["results"][0]["illustration"] == "/illustrations/foo.png"


def test_render_illustration_uses_lowres_when_only_available():
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources(
        {"EZ": "charts/foo/EZ.json"},
        illustrations=[
            {"variant": "lowres", "level": None, "rel": "illustrationsLowRes/foo.png"},
            {"variant": "lowres", "level": "EZ", "rel": "illustrationsLowRes/foo_EZ.png"},
        ],
    )}
    data = render("", songs, resources)
    # 整图优先于差分图
    assert data["results"][0]["illustration"] == "/illustrationsLowRes/foo.png"


def test_render_empty_song_and_illustration():
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources({"EZ": "charts/foo/EZ.json"})}
    data = render("", songs, resources)
    assert data["results"][0]["song"] == ""
    assert data["results"][0]["illustration"] == ""


def test_render_music_url():
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources(
        {"EZ": "charts/foo/EZ.json"}, song="music/foo.ogg"
    )}
    data = render("https://cdn.example.com", songs, resources)
    assert data["results"][0]["song"] == "https://cdn.example.com/music/foo.ogg"


# 与 https://ptc.realtvop.top/pt_songs.json 实际数据逐字段核对得到的结构
SONG_FIELDS = ["id", "charts", "composer", "illustrator", "name", "song",
               "edition", "illustration", "bpm", "duration", "preview_start"]
CHART_FIELDS = ["id", "song", "charter", "chart", "level", "difficulty",
                "ranked", "notes"]


def test_render_keeps_phi_together_schema():
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources(
        {"EZ": "charts/foo/EZ.json"}, song="music/foo.ogg",
        illustrations=[{"variant": "lowres", "level": None,
                        "rel": "illustrationsLowRes/foo.png"}],
    )}
    data = render("", songs, resources)
    assert list(data) == ["count", "next", "previous", "results"]
    assert data["count"] == 1 and data["next"] is None and data["previous"] is None

    entry = data["results"][0]
    assert list(entry) == SONG_FIELDS          # 字段名与顺序都与参考一致
    assert isinstance(entry["id"], str)
    assert isinstance(entry["charts"], list)
    for field in ("composer", "illustrator", "name", "song", "edition",
                  "illustration", "duration", "preview_start"):
        assert isinstance(entry[field], str), field
    assert isinstance(entry["bpm"], (int, float))

    chart = entry["charts"][0]
    assert list(chart) == CHART_FIELDS
    for field in ("id", "song", "charter", "chart", "level"):
        assert isinstance(chart[field], str), field
    assert isinstance(chart["difficulty"], (int, float, str))  # 数字或 "?"
    assert isinstance(chart["ranked"], bool)
    assert isinstance(chart["notes"], int)
    assert entry["edition"] == "Phigros"


def test_render_output_is_valid_json():
    """序列化后必须能被 json.loads 原样解析回来。"""
    songs = {"foo": _info(["12.5", "13.5"])}
    resources = {"foo": _resources(
        {"EZ": "charts/foo/EZ.json", "HD": "charts/foo/HD.json"},
        song="music/foo.ogg",
        illustrations=[{"variant": "lowres", "level": None,
                        "rel": "illustrationsLowRes/foo.png"}],
    )}
    data = render("https://cdn.example.com", songs, resources)
    text = serialize(data)
    assert json.loads(text) == data
    assert '"difficulty":12.5' in text and '"difficulty":13.5' in text  # 小数保持数字


def test_render_matches_resource_keys_after_strip():
    """extract 与 gameinfo 都用 strip_dot0 归一化,两侧 key 必须一致。"""
    raw = "BreakThroughTheBarrier.lixound.0"
    sid = strip_dot0(raw)
    songs = {sid: _info(["12.0"])}
    resources = {sid: _resources({"EZ": "charts/%s/EZ.json" % sid})}
    data = render("", songs, resources)
    assert data["count"] == 1


def test_serialize_is_compact():
    songs = {"foo": _info(["12.0"])}
    resources = {"foo": _resources({"EZ": "charts/foo/EZ.json"})}
    payload = serialize(render("", songs, resources))
    assert ", " not in payload
    assert json.loads(payload)["count"] == 1
