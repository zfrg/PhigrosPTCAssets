"""Build ``dist/chapters/phigros.json`` from the extracted dist tree.

The chart library strictly follows the schema used by
https://ptc.realtvop.top/pt_songs.json
Song resource URLs are assembled automatically from the actual layout of the
dist tree (prefix + branch-relative path), so the JSON always matches whatever
is hosted on the dist branch.
"""

import hashlib
import json
import os

from .common import DIST, load_songs, resource_url, strip_dot0

LEVEL_ORDER = ["EZ", "HD", "IN", "AT", "Legacy"]
STANDARD_LEVELS = {"EZ", "HD", "IN", "AT"}
CHART_KEY = {"EZ": 0, "HD": 1, "IN": 2, "AT": 3}
CHART_ID_PREFIX = {"EZ": "0", "HD": "1", "IN": "2", "AT": "3"}
ILLUSTRATION_ORDER = ["illustration.png", "illustrationlowres.png", "illustrationblur.png"]
EDITION = "Phigros"


def song_id(song):
    """Public id = ``r`` + md5 of the song id without a trailing ``.0``."""
    return "r" + hashlib.md5(strip_dot0(song).encode("utf-8")).hexdigest()


def level_value(raw):
    if not raw or raw == "?":
        return "?"
    try:
        return float(raw)
    except ValueError:
        return raw


def run(prefix, songs=None):
    """Build ``phigros.json``; reuse the unpacked ``songs`` when available."""
    prefix = (prefix or "").rstrip("/")
    meta = songs if songs is not None else load_songs()
    results = []
    for sid in sorted(meta):
        info = meta[sid]
        difficulty = info["difficulty"]
        charter = info["charter"]
        sid_key = song_id(sid)

        levels = info.get("levels") or LEVEL_ORDER[:len(difficulty)]
        charts = []
        for idx, raw in enumerate(difficulty):
            level = levels[idx] if idx < len(levels) else ""
            if not level:
                continue
            diff = level_value(raw)
            if diff == 0.0 and level in STANDARD_LEVELS:
                continue
            owner = charter[idx] if idx < len(charter) else ""
            charts.append({
                "id": sid_key + CHART_ID_PREFIX.get(level, "9") + level,
                "song": sid_key,
                "charter": owner,
                "chart": resource_url(prefix, sid, "chart/" + level + ".json"),
                "level": level,
                "difficulty": diff,
                "ranked": False,
                "notes": 0,
            })

        charts.sort(key=lambda c: CHART_KEY.get(c["level"], 4))

        assets = info.get("assets") or {}
        song_url = ""
        illustration_url = ""
        song_name = assets.get("song")
        if song_name:
            song_url = resource_url(prefix, sid, song_name)
        illustration = next(
            (n for n in ILLUSTRATION_ORDER if n in assets.get("images", [])), None)
        if illustration:
            illustration_url = resource_url(prefix, sid, illustration)

        results.append({
            "id": sid_key,
            "charts": charts,
            "composer": info["composer"],
            "illustrator": info["illustrator"],
            "name": info["name"],
            "song": song_url,
            "edition": EDITION,
            "illustration": illustration_url,
            "bpm": 0,
            "duration": "00:00:00",
            "preview_start": "00:00:00",
        })

    data = {"count": len(results), "next": None, "previous": None, "results": results}
    out = os.path.join(DIST, "chapters", "phigros.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("phigros.json written:", out, "(%d songs)" % len(results))

    index = os.path.join(DIST, "index.html")
    with open(index, "w", encoding="utf8") as f:
        f.write("")
    print("index.html written:", index)
