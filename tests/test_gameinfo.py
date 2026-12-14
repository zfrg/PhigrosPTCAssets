"""gameinfo.collect:GameInformation 到曲目元数据的归一化。"""
from phigros.gameinfo import SLOT_ORDER, collect


def _song(sid="foo.0", difficulty=None, charter=None, levels=None, **extra):
    data = {
        "songsId": sid,
        "songsName": "Foo",
        "composer": "Composer",
        "illustrator": "Illustrator",
        "difficulty": difficulty if difficulty is not None else [12.0, 13.5, 14.9],
        "charter": charter if charter is not None else ["a", "b", "c"],
    }
    if levels is not None:
        data["levels"] = levels
    data.update(extra)
    return data


def test_collect_strips_dot0_and_normalizes():
    songs = collect({"song": {"chapter1": [_song()]}})
    assert list(songs) == ["foo"]
    info = songs["foo"]
    assert info["name"] == "Foo"
    assert info["composer"] == "Composer"
    assert info["illustrator"] == "Illustrator"
    assert info["difficulty"] == ["12.0", "13.5", "14.9"]
    assert info["charter"] == ["a", "b", "c"]


def test_collect_keeps_levels_aligned():
    songs = collect({"song": {"c": [_song(levels=["EZ", "HD", "IN"])]}})
    assert songs["foo"]["levels"] == ["EZ", "HD", "IN"]


def test_collect_pads_missing_levels_from_fixed_slots():
    songs = collect({"song": {"c": [_song(difficulty=[10.0, 11.0, 12.0, 13.0, 14.0],
                                          charter=["a", "b", "c", "d", "e"])]}})
    assert songs["foo"]["levels"] == list(SLOT_ORDER)


def test_collect_marks_unreleased_difficulty_as_empty():
    songs = collect({"song": {"c": [_song(difficulty=[12.0, 0.0, 14.9])]}})
    assert songs["foo"]["difficulty"] == ["12.0", "", "14.9"]


def test_collect_pads_short_charter():
    songs = collect({"song": {"c": [_song(difficulty=[1.0, 2.0], charter=["only"])]}})
    assert songs["foo"]["charter"] == ["only", ""]


def test_collect_skips_malformed_entries():
    info = {
        "song": {
            "chapter": [
                _song(),
                None,
                "not-a-dict",
                {"songsId": "no-difficulty"},
                {"difficulty": [1.0]},          # 缺 songsId
                {"songsId": "", "difficulty": [1.0]},  # 空 ID
            ],
            "otherSongs": {"weird": "structure"},  # 非列表章节
        }
    }
    songs = collect(info)
    assert list(songs) == ["foo"]


def test_collect_handles_multiple_chapters():
    info = {"song": {"a": [_song("one.0")], "b": [_song("two.0")]}}
    assert sorted(collect(info)) == ["one", "two"]


def test_collect_empty_input():
    assert collect({}) == {}
    assert collect({"song": {}}) == {}
