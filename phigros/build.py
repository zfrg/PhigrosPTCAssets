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

DIST = "dist"
WORK = "work"
ASSETS = os.path.join(DIST, "assets", "phigros")
LEVEL_ORDER = ["EZ", "HD", "IN", "AT", "Legacy"]
CHART_ID_PREFIX = {"EZ": "0", "HD": "1", "IN": "2", "AT": "3"}
ILLUSTRATION_ORDER = ["illustration.png", "illustrationlowres.png", "illustrationblur.png"]
EDITION = "Phigros"


def song_id(song):
    """Public id = ``r`` + md5 of the original song id."""
    if song.endswith(".0"):
        song = song[:-2]
    return "r" + hashlib.md5(song.encode("utf-8")).hexdigest()


def load_meta():
    meta = {}
    info_path = os.path.join(WORK, "info.tsv")
    if os.path.exists(info_path):
        with open(info_path, encoding="utf8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                m = meta.setdefault(parts[0], {"name": "", "composer": "", "illustrator": "", "charter": [], "difficulty": []})
                if len(parts) > 1:
                    m["name"] = parts[1]
                if len(parts) > 2:
                    m["composer"] = parts[2]
                if len(parts) > 3:
                    m["illustrator"] = parts[3]
                m["charter"] = parts[4:]
    diff_path = os.path.join(WORK, "difficulty.tsv")
    if os.path.exists(diff_path):
        with open(diff_path, encoding="utf8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                m = meta.setdefault(parts[0], {"name": "", "composer": "", "illustrator": "", "charter": [], "difficulty": []})
                m["difficulty"] = parts[1:]
    return meta


def level_value(raw):
    if not raw or raw == "?":
        return "?"
    try:
        return float(raw)
    except ValueError:
        return raw


def run(prefix):
    prefix = (prefix or "").rstrip("/")
    meta = load_meta()
    results = []
    root = ASSETS
    if os.path.isdir(root):
        for sid in sorted(os.listdir(root)):
            folder = os.path.join(root, sid)
            if not os.path.isdir(folder):
                continue
            info = meta.get(sid, {"name": "", "composer": "", "illustrator": "", "charter": [], "difficulty": []})
            difficulty = info["difficulty"]
            charter = info["charter"]
            sid_key = song_id(sid)

            charts = []
            chart_dir = os.path.join(folder, "chart")
            if os.path.isdir(chart_dir):
                for fn in sorted(os.listdir(chart_dir)):
                    if not fn.endswith(".json"):
                        continue
                    level = fn[:-5]
                    idx = LEVEL_ORDER.index(level) if level in LEVEL_ORDER else -1
                    if 0 <= idx < len(difficulty):
                        diff = level_value(difficulty[idx])
                        owner = charter[idx] if idx < len(charter) else ""
                    else:
                        diff, owner = "?", ""
                    charts.append({
                        "id": sid_key + CHART_ID_PREFIX.get(level, "9") + level,
                        "song": sid_key,
                        "charter": owner,
                        "chart": "%s/assets/phigros/%s/chart/%s" % (prefix, sid, fn),
                        "level": level,
                        "difficulty": diff,
                        "ranked": False,
                        "notes": 0,
                    })

            song_url = ""
            illustration_url = ""
            for fn in sorted(os.listdir(folder)):
                if fn.lower().startswith("music."):
                    song_url = "%s/assets/phigros/%s/%s" % (prefix, sid, fn)
                    break
            for name in ILLUSTRATION_ORDER:
                if os.path.exists(os.path.join(folder, name)):
                    illustration_url = "%s/assets/phigros/%s/%s" % (prefix, sid, name)
                    break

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
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("phigros.json written:", out, "(%d songs)" % len(results))

    index = os.path.join(DIST, "index.html")
    with open(index, "w", encoding="utf8") as f:
        f.write("")
    print("index.html written:", index)
