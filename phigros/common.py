"""Shared paths and song-metadata persistence used by both unpack and build."""

import json
import os

DIST = "dist"
WORK = "work"
ASSETS = os.path.join(DIST, "assets", "phigros")
SONGS_PATH = os.path.join(WORK, "songs.json")
INFO_PATH = os.path.join(WORK, "info.tsv")
DIFFICULTY_PATH = os.path.join(WORK, "difficulty.tsv")


def new_song():
    return {"name": "", "composer": "", "illustrator": "", "charter": [], "difficulty": []}


def strip_dot0(name):
    """Normalize a song id by dropping a trailing ``.0`` suffix."""
    return name[:-2] if name.endswith(".0") else name


def resource_url(prefix, sid, rel):
    return "%s/assets/phigros/%s/%s" % (prefix, sid, rel)


def save_songs(songs):
    """Persist song metadata as structured JSON plus legacy TSV views."""
    os.makedirs(WORK, exist_ok=True)
    with open(SONGS_PATH, "w", encoding="utf8") as f:
        json.dump(songs, f, ensure_ascii=False, indent=2)
    with open(INFO_PATH, "w", encoding="utf8") as f:
        for sid, s in songs.items():
            f.write("\t".join([sid, s["name"], s["composer"], s["illustrator"]] + s["charter"]))
            f.write("\n")
    with open(DIFFICULTY_PATH, "w", encoding="utf8") as f:
        for sid, s in songs.items():
            f.write("\t".join([sid] + s["difficulty"]))
            f.write("\n")


def load_songs():
    """Load ``{songId: info}``; prefers the structured JSON, falls back to TSV."""
    try:
        with open(SONGS_PATH, encoding="utf8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    meta = {}
    if os.path.exists(INFO_PATH):
        with open(INFO_PATH, encoding="utf8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                m = meta.setdefault(parts[0], new_song())
                if len(parts) > 1:
                    m["name"] = parts[1]
                if len(parts) > 2:
                    m["composer"] = parts[2]
                if len(parts) > 3:
                    m["illustrator"] = parts[3]
                m["charter"] = parts[4:]
    if os.path.exists(DIFFICULTY_PATH):
        with open(DIFFICULTY_PATH, encoding="utf8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                m = meta.setdefault(parts[0], new_song())
                m["difficulty"] = parts[1:]
    return meta