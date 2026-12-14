"""生成 PhiTogether 兼容的二级谱面库 ``chapters/phigros.json`` 并上传到 S3。

数据结构严格沿用旧版(与 https://ptc.realtvop.top/pt_songs.json 同构),只改变
资源 URL 的拼接方式——指向 S3 上的新对象布局::

    {URL_PREFIX}/charts/{曲ID}/{难度}.json
    {URL_PREFIX}/music/{曲ID}.{ogg|wav|m4a}
    {URL_PREFIX}/illustrations/{曲ID}.png        (按可用变体自动降级)

与旧版的关键差异:**只输出本次真正上传成功的资源**。旧版按元数据无条件拼 URL,
失败时会产出 404;现在 ``phigros.json`` 与桶内实际内容始终一致。
"""
import hashlib
import json
from collections import OrderedDict

from .common import illustration_priority, resource_url, strip_dot0

LEVEL_ORDER = ("EZ", "HD", "IN", "AT", "Legacy")
STANDARD_LEVELS = frozenset(("EZ", "HD", "IN", "AT"))
CHART_KEY = {"EZ": 0, "HD": 1, "IN": 2, "AT": 3}
CHART_ID_PREFIX = {"EZ": "0", "HD": "1", "IN": "2", "AT": "3"}
EDITION = "Phigros"


def song_id(song):
    """对外曲ID = ``r`` + md5(去掉末尾 ``.0`` 的曲目 ID)。"""
    return "r" + hashlib.md5(strip_dot0(song).encode("utf-8")).hexdigest()


def level_value(raw):
    """把定数字符串转成数字;空值/未知返回 ``?``。"""
    if not raw or raw == "?":
        return "?"
    try:
        return float(raw)
    except ValueError:
        return raw


def slots(info):
    """把曲目元数据展开为 ``{难度名: (定数, 谱师)}``,跳过官方未开放的难度。"""
    difficulty = info.get("difficulty") or []
    charter = info.get("charter") or []
    levels = info.get("levels") or []
    count = len(difficulty)

    if len(levels) < count or not any(str(item).strip() for item in levels[:count]):
        levels = [
            LEVEL_ORDER[i] if i < len(LEVEL_ORDER) else "" for i in range(count)
        ]

    result = OrderedDict()
    for index in range(count):
        level = str(levels[index]).strip() if index < len(levels) else ""
        if not level:
            continue
        raw = difficulty[index]
        if raw == "" or raw is None:
            continue  # 0.0:官方未开放
        owner = charter[index] if index < len(charter) else ""
        result[level] = (level_value(raw), owner)
    return result


def pick_illustration(illustrations):
    """在已上传的曲绘里按 低清优先级 选一个;优先原图 > 低清 > 模糊,再按难度。"""
    if not illustrations:
        return None
    priority = illustration_priority()
    best = None
    best_rank = None
    for item in illustrations:
        variant = item["variant"]
        if variant not in priority:
            continue
        # 同一变体下,无难度后缀的整图优先于差分图
        rank = (priority.index(variant), 1 if item["level"] else 0)
        if best_rank is None or rank < best_rank:
            best, best_rank = item, rank
    return best["rel"] if best else None


def render(prefix, songs, resources):
    """构建谱面库字典。``resources`` 为 extract.run 返回的已上传资源表。"""
    prefix = (prefix or "").rstrip("/")
    results = []

    for sid in sorted(songs):
        info = songs[sid]
        uploaded = resources.get(sid) or {}
        uploaded_charts = uploaded.get("charts") or {}
        if not uploaded_charts:
            continue  # 没有任何谱面的条目对谱面库没有意义

        sid_key = song_id(sid)
        available = slots(info)

        charts = []
        levels = list(available)
        # 信息表未登记的难度(如 SP / Legacy):已提取到就照样入库,定数给 "?"
        levels += sorted(set(uploaded_charts) - set(available))
        for level in levels:
            difficulty, owner = available.get(level, ("?", ""))
            rel = uploaded_charts.get(level)
            if rel is None:
                continue  # 该难度本次未提取到,避免产出 404
            charts.append({
                "id": sid_key + CHART_ID_PREFIX.get(level, "9") + level,
                "song": sid_key,
                "charter": owner,
                "chart": resource_url(prefix, rel),
                "level": level,
                "difficulty": difficulty,
                "ranked": False,
                "notes": 0,
            })
        if not charts:
            continue

        charts.sort(key=lambda item: CHART_KEY.get(item["level"], 4))

        song_rel = uploaded.get("song")
        illustration_rel = pick_illustration(uploaded.get("illustrations") or [])

        results.append({
            "id": sid_key,
            "charts": charts,
            "composer": info.get("composer") or "",
            "illustrator": info.get("illustrator") or "",
            "name": info.get("name") or "",
            "song": resource_url(prefix, song_rel) if song_rel else "",
            "edition": EDITION,
            "illustration": resource_url(prefix, illustration_rel) if illustration_rel else "",
            "bpm": 0,
            "duration": "00:00:00",
            "preview_start": "00:00:00",
        })

    return {
        "count": len(results),
        "next": None,
        "previous": None,
        "results": results,
    }


def serialize(data):
    """紧凑 JSON(与旧版 dist 分支上发布的 phigros.json 字节级风格一致)。"""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def run(prefix, songs, resources, store, logger=None):
    """生成 phigros.json 并上传;返回 (字典, 序列化后的字节)。"""
    data = render(prefix, songs, resources)
    payload = serialize(data)
    store.put("chapters/phigros.json", payload.encode("utf-8"))
    if logger:
        charts = sum(len(item["charts"]) for item in data["results"])
        logger.info(
            "phigros.json 已上传: %d 首曲目 / %d 个谱面",
            data["count"], charts,
        )
    return data, payload
