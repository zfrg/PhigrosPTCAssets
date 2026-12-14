"""从 Phigros APK 读取 GameInformation,产出谱面库所需的曲目元数据。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/gameInformation.py(GPL-3.0),
相比上游做了三处收敛:

1. 只依赖 ``GameInformation`` 一个 MonoBehaviour(不再要求 GetCollectionControl /
   TipsProvider),减少因 typetree 不匹配导致的整体失败;
2. 直接返回内存中的字典,不落盘 CSV——本项目的产物全部写入存储后端;
3. 同时兼容 3.x 的 ``globalgamemanagers.assets + level0`` 与 4.x 的
   ``data.unity3d`` 两种 APK 布局。

难度槽位固定为 EZ/HD/IN/AT/Legacy;``0.0`` 表示该槽位无官方谱面。游戏内的
``levels`` 字段存在且完整时优先使用,否则回退到固定槽位。
"""
import zipfile
from io import BytesIO

from UnityPy import Environment

from .common import strip_dot0
from .typetree import load as load_typetree

# 固定难度槽位顺序(与上游 difficulty.csv 的列顺序一致)
SLOT_ORDER = ("EZ", "HD", "IN", "AT", "Legacy")


def _load_environment(apk_path):
    """加载 APK 内的 Unity 数据文件,兼容 4.x 与旧版两种布局。"""
    env = Environment()
    with zipfile.ZipFile(apk_path) as apk:
        names = apk.NameToInfo
        if "assets/bin/Data/data.unity3d" in names:
            with apk.open("assets/bin/Data/data.unity3d") as f:
                env.load_file(BytesIO(f.read()), name="assets/bin/Data/data.unity3d")
        else:
            with apk.open("assets/bin/Data/globalgamemanagers.assets") as f:
                env.load_file(
                    BytesIO(f.read()), name="assets/bin/Data/globalgamemanagers.assets"
                )
            with apk.open("assets/bin/Data/level0") as f:
                env.load_file(BytesIO(f.read()))
    return env


def _read_typetree(obj, typetree, script_name, read_monobehaviour=False):
    """解析 MonoBehaviour typetree;失败时给出与游戏版本相关的明确错误。"""
    try:
        return obj.read_typetree(typetree, read_monobehaviour)
    except Exception as exc:
        raise RuntimeError(
            "解析 %s 失败,typetree 可能与游戏版本不匹配:%s" % (script_name, exc)
        )


def find_game_info(env, typetree, logger=None):
    """在已加载的 Unity 环境中定位并解析 GameInformation。"""
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        try:
            script = data.m_Script.get_obj()
            if script is None:
                continue
            script_name = script.read().name
        except Exception:
            continue  # 无法读取脚本的 MonoBehaviour 直接跳过
        if script_name == "GameInformation":
            return _read_typetree(obj, typetree["GameInformation"], script_name)
    raise RuntimeError(
        "APK 中找不到 GameInformation MonoBehaviour,typetree 可能与游戏版本不匹配"
    )


def _levels(song, count):
    """取该曲的难度名列表;缺失或不完整时按固定槽位补齐。"""
    levels = [str(item).strip() for item in (song.get("levels") or [])]
    if not any(levels):
        levels = []
    if len(levels) < count:
        levels += [
            SLOT_ORDER[i] if i < len(SLOT_ORDER) else "" for i in range(len(levels), count)
        ]
    return levels[:count]


def collect(game_info):
    """把 GameInformation 归一化成 ``{曲ID: 元数据}``,曲ID 已去掉末尾 ``.0``。"""
    songs = {}
    chapters = game_info.get("song") or {}
    for chapter in chapters.values():
        if not isinstance(chapter, (list, tuple)):
            continue
        for song in chapter:
            if not isinstance(song, dict):
                continue
            if "songsId" not in song or "difficulty" not in song:
                continue
            raw_id = song.get("songsId") or ""
            if not raw_id:
                continue

            difficulty = list(song["difficulty"])
            charter = list(song.get("charter") or [])
            count = len(difficulty)
            if len(charter) < count:
                charter += [""] * (count - len(charter))
            levels = _levels(song, count)

            sid = strip_dot0(raw_id)
            songs[sid] = {
                "name": song.get("songsName") or "",
                "composer": song.get("composer") or "",
                "illustrator": song.get("illustrator") or "",
                # 0.0 表示官方未开放该难度,留空串以便与 levels/charter 对齐
                "difficulty": [
                    "" if float(value) == 0.0 else str(round(float(value), 1))
                    for value in difficulty
                ],
                "levels": levels,
                "charter": charter[:count],
            }
    return songs


def run(apk_path, version, logger=None):
    """读取 APK 并返回曲目元数据字典。"""
    typetree = load_typetree(version, logger)
    env = _load_environment(apk_path)
    game_info = find_game_info(env, typetree, logger)
    songs = collect(game_info)
    if logger:
        logger.info("解析到 %d 首曲目", len(songs))
    return songs
