"""Unpack a Phigros APK into ``dist/assets/phigros/{songId}/``.

Values derived from the original ``info.py`` + ``parse.py`` of PhiUpdate:
information is read out of the game's GameInformation MonoBehaviour via the
committed typetree, and per-song assets (charts / illustrations / music) are
pulled from the addressables bundles. Everything is emitted straight into the
``dist`` tree so the dist branch only ever carries final artifacts.
"""

import base64
import hashlib
import json
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from io import BytesIO
from queue import Queue
from zipfile import ZipFile

from tqdm import tqdm
from UnityPy import Environment
from UnityPy.enums import ClassIDType

DIST = "dist"
WORK = "work"
ASSETS = os.path.join(DIST, "assets", "phigros")
CLASSES = (ClassIDType.TextAsset, ClassIDType.Sprite, ClassIDType.AudioClip)

_write_queue = Queue()


# ---------------------------------------------------------------- game info

def load_game_info(apk_path):
    """Read the GameInformation MonoBehaviour from the APK."""
    with open("typetree.json", encoding="utf8") as f:
        typetree = json.load(f)

    env = Environment()
    with ZipFile(apk_path) as apk:
        with apk.open("assets/bin/Data/globalgamemanagers.assets") as f:
            env.load_file(f.read(), name="assets/bin/Data/globalgamemanagers.assets")
        with apk.open("assets/bin/Data/level0") as f:
            env.load_file(f.read())

    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        try:
            script = data.m_Script.get_obj()
            name = script.read().name if script else None
        except Exception:
            name = None
        if name == "GameInformation":
            return obj.read_typetree(typetree["GameInformation"])
    raise RuntimeError("GameInformation not found in APK")


def collect_songs(game_info):
    """Normalize song metadata keyed by song id -> info dict."""
    songs = {}
    for _, chapter_songs in game_info["song"].items():
        for song in chapter_songs:
            difficulty = list(song["difficulty"])
            charter = list(song["charter"])
            if len(difficulty) == 5:
                difficulty.pop()
            if difficulty and difficulty[-1] == 0.0:
                difficulty.pop()
                if charter:
                    charter.pop()
            songs[song["songsId"]] = {
                "name": song["songsName"],
                "composer": song["composer"],
                "illustrator": song["illustrator"],
                "difficulty": [str(round(float(d), 1)) for d in difficulty],
                "charter": list(charter),
            }
    return songs


def write_meta(songs):
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    with open(os.path.join(WORK, "info.tsv"), "w", encoding="utf8") as f:
        for sid, s in songs.items():
            f.write("\t".join([sid, s["name"], s["composer"], s["illustrator"]] + s["charter"]))
            f.write("\n")
    with open(os.path.join(WORK, "difficulty.tsv"), "w", encoding="utf8") as f:
        for sid, s in songs.items():
            f.write("\t".join([sid] + s["difficulty"]))
            f.write("\n")


# ---------------------------------------------------------------- catalog

class ByteReader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read_int(self):
        self.pos += 4
        off = self.pos - 4
        return self.data[off] | (self.data[off + 1] << 8) | (self.data[off + 2] << 16)


def load_bundle_table(apk_path):
    """Build the list of (addressable_key, bundle_name) pairs to unpack."""
    with ZipFile(apk_path) as apk:
        with apk.open("assets/aa/catalog.json") as f:
            catalog = json.load(f)

    key = base64.b64decode(catalog["m_KeyDataString"])
    bucket = base64.b64decode(catalog["m_BucketDataString"])
    entry = base64.b64decode(catalog["m_EntryDataString"])

    table = []
    reader = ByteReader(bucket)
    for _ in range(reader.read_int()):
        key_position = reader.read_int()
        key_type = key[key_position]
        key_position += 1
        if key_type == 0:
            length = key[key_position]
            key_position += 4
            key_value = key[key_position:key_position + length].decode()
        elif key_type == 1:
            length = key[key_position]
            key_position += 4
            key_value = key[key_position:key_position + length].decode("utf16")
        elif key_type == 4:
            key_value = key[key_position]
        else:
            raise ValueError("unsupported catalog key type: %r" % key_type)
        for _ in range(reader.read_int()):
            entry_position = reader.read_int()
            bundle = entry[4 + 28 * entry_position:4 + 28 * entry_position + 28]
            bundle = bundle[8] | (bundle[9] << 8)
        table.append([key_value, bundle])

    for i in range(len(table)):
        if table[i][1] != 65535:
            table[i][1] = table[table[i][1]][0]

    tracks = []
    for row in table:
        name = row[0]
        if not isinstance(name, str):
            continue
        if not name.startswith("Assets/Tracks/") or name.startswith("Assets/Tracks/#"):
            continue
        row[0] = name[len("Assets/Tracks/"):]
        tracks.append(row)
    return tracks


# ---------------------------------------------------------------- writer

def _writer():
    while True:
        item = _write_queue.get()
        if item is None:
            break
        path, payload = item
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            if isinstance(payload, BytesIO):
                f.write(payload.getbuffer())
            elif isinstance(payload, bytes):
                f.write(payload)
            else:
                f.write(str(payload).encode("utf-8"))


def _level_of(base):
    if len(base) <= 6 or not base.startswith("Chart_"):
        return None
    return base[len("Chart_"):]


def save_chart(path, text_asset):
    content = text_asset.text if isinstance(text_asset.text, bytes) else text_asset.text.encode("utf-8")
    _write_queue.put((path, content))


def save_image(path, image):
    bio = BytesIO()
    image.save(bio, "PNG")
    _write_queue.put((path, bio))


def save_binary(path, data):
    _write_queue.put((path, data))


def audio_name(sample):
    if sample[:4] == b"OggS":
        return "music.ogg"
    if sample[:4] == b"RIFF":
        return "music.wav"
    return "music.bin"


def handle(akey, reader, config, futures, pool):
    """Extract one track asset; return its ``assets/...`` relpath or ``None``."""
    folder = akey.rsplit("/", 1)[0]
    base, _ = os.path.splitext(akey.rsplit("/", 1)[-1])
    if not folder:
        return None

    def _decode():
        try:
            return next(reader.get_filtered_objects(CLASSES)).read()
        except StopIteration:
            return None

    def _relpath(*parts):
        return "assets/phigros/" + folder + "/" + "/".join(parts)

    level = _level_of(base)
    if level:
        if not config["chart"]:
            return None
        obj = _decode()
        if obj is None:
            return None
        relpath = _relpath("chart", level + ".json")
        futures.append(pool.submit(save_chart, os.path.join(DIST, relpath), obj))
        return relpath
    if base == "music":
        if not config["music"]:
            return None
        obj = _decode()
        if obj is None:
            return None
        try:
            sample = bytes(obj.m_AudioData)
        except Exception:
            return None
        if not sample:
            return None
        relpath = _relpath(audio_name(sample))
        futures.append(pool.submit(save_binary, os.path.join(DIST, relpath), sample))
        return relpath
    if base == "Illustration" and config["illustration"]:
        obj = _decode()
        if obj is None:
            return None
        relpath = _relpath("illustration.png")
        try:
            image = obj.image
        except Exception:
            return None
        futures.append(pool.submit(save_image, os.path.join(DIST, relpath), image))
        return relpath
    if base == "IllustrationLowRes" and config["illustrationLowRes"]:
        obj = _decode()
        if obj is None:
            return None
        relpath = _relpath("illustrationlowres.png")
        try:
            image = obj.image
        except Exception:
            return None
        futures.append(pool.submit(save_image, os.path.join(DIST, relpath), image))
        return relpath
    if base == "IllustrationBlur" and config["illustrationBlur"]:
        obj = _decode()
        if obj is None:
            return None
        relpath = _relpath("illustrationblur.png")
        try:
            image = obj.image
        except Exception:
            return None
        futures.append(pool.submit(save_image, os.path.join(DIST, relpath), image))
        return relpath
    return None


# ---------------------------------------------------------------- entry point

def load_manifest(path):
    try:
        with open(path, encoding="utf8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_manifest(path, manifest):
    with open(path, "w", encoding="utf8") as f:
        json.dump(manifest, f, ensure_ascii=False, separators=(",", ":"))


def run(apk_path, config, prev_dir=None, manifest_path=None):
    shutil.rmtree(DIST, ignore_errors=True)
    os.makedirs(ASSETS, exist_ok=True)

    write_meta(collect_songs(load_game_info(apk_path)))
    table = load_bundle_table(apk_path)
    print("track entries:", len(table))

    prev_manifest = load_manifest(manifest_path) if manifest_path else {}
    new_manifest = {}
    cached = skipped = 0

    thread = threading.Thread(target=_writer, daemon=True)
    thread.start()
    start = time.time()
    with ThreadPoolExecutor(6) as pool:
        futures = []
        with ZipFile(apk_path) as apk:
            for akey, bundle in tqdm(table, ncols=100, desc="bundles"):
                data = apk.read("assets/aa/Android/%s" % bundle)
                bundle_sha = hashlib.sha256(data).hexdigest()
                prev = prev_manifest.get(akey)
                if prev_dir and prev and prev.get("sha") == bundle_sha and prev.get("out"):
                    src = os.path.join(prev_dir, prev["out"])
                    if os.path.isfile(src):
                        dst = os.path.join(DIST, prev["out"])
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copy2(src, dst)
                        new_manifest[akey] = prev
                        cached += 1
                        continue
                env = Environment()
                env.load_file(data, name=akey)
                produced = False
                for ikey, ientry in env.files.items():
                    relpath = handle(ikey, ientry, config, futures, pool)
                    if relpath:
                        new_manifest[akey] = {"sha": bundle_sha, "out": relpath}
                        produced = True
                if not produced:
                    skipped += 1
            wait(futures)
    _write_queue.put(None)
    thread.join()
    tqdm.write(
        "extracted in %.1fs (%d cached, %d empty)" % (time.time() - start, cached, skipped)
    )

    if manifest_path:
        save_manifest(manifest_path, new_manifest)