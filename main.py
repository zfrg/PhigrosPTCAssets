"""Weekly update pipeline for the Phigros chart library.

Flow:
  1. Fetch the latest version / download URL from TapTap (``phigros.taptap``).
  2. Compare against ``version.txt``; skip when there is nothing new.
  3. Download the APK and unpack its assets into ``dist/`` (incremental:
     unchanged bundles are copied from the previous dist checkout instead of
     re-decoded; per-bundle hashes are tracked in ``extract.manifest.json``).
  4. Build ``dist/chapters/phigros.json`` from the dist tree.
  5. Write the new version back to ``version.txt`` (the workflow then commits
     it and the manifest to the source branch and publishes ``dist/`` to the
     ``dist`` branch).

Behavior is driven by repository variables / secrets exposed through the
environment: URL_PREFIX, DIST_PREV, EXTRACT_CHART, EXTRACT_ILLUSTRATION,
EXTRACT_ILLUSTRATION_BLUR, EXTRACT_ILLUSTRATION_LOWRES, EXTRACT_MUSIC.
"""

import os
import re
import shutil
import sys
from configparser import ConfigParser

from phigros import build, taptap, unpack

VERSION_FILE = "version.txt"
APK_FILE = "app.apk"
MANIFEST_FILE = "extract.manifest.json"


def env_bool(name, default):
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def load_config():
    defaults = {"chart": True, "illustration": True, "illustrationBlur": False,
                "illustrationLowRes": False, "music": True}
    cp = ConfigParser()
    cp.read("config.ini", encoding="utf8")
    if cp.has_section("TYPES"):
        for key, fallback in defaults.items():
            if cp.has_option("TYPES", key):
                defaults[key] = cp.getboolean("TYPES", key)
    return {
        "chart": env_bool("EXTRACT_CHART", defaults["chart"]),
        "illustration": env_bool("EXTRACT_ILLUSTRATION", defaults["illustration"]),
        "illustrationBlur": env_bool("EXTRACT_ILLUSTRATION_BLUR", defaults["illustrationBlur"]),
        "illustrationLowRes": env_bool("EXTRACT_ILLUSTRATION_LOWRES", defaults["illustrationLowRes"]),
        "music": env_bool("EXTRACT_MUSIC", defaults["music"]),
    }


def default_prefix():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return "https://%s.github.io/%s" % (owner, name)
    return "https://example.com"


def read_version():
    try:
        with open(VERSION_FILE, encoding="utf8") as f:
            return f.read().strip()
    except OSError:
        return ""


def write_version(version):
    with open(VERSION_FILE, "w", encoding="utf8") as f:
        f.write(version)
    print("version.txt updated ->", version)


def is_newer(version, old):
    def parts(v):
        return [int(x) for x in re.split(r"\D+", v) if x] or [0]
    return parts(version) > parts(old)


def main():
    config = load_config()
    prefix = os.environ.get("URL_PREFIX", "").strip().rstrip("/") or default_prefix()
    print("prefix:", prefix)
    print("extract:", {k: v for k, v in config.items()})

    version = None
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        apk_path = sys.argv[1]
    else:
        fetched = taptap.latest()
        if fetched is None:
            print("no version info available, skipping")
            return
        version, url = fetched
        print("latest version:", version)
        old = read_version()
        if version and old and not is_newer(version, old) and not env_bool("FORCE_UPDATE", False):
            print("already up to date (%s)" % version)
            return
        print("downloading apk...")
        taptap.download(url, APK_FILE)
        apk_path = APK_FILE

    songs = unpack.run(
        apk_path,
        config,
        prev_dir=os.environ.get("DIST_PREV") or None,
        manifest_path=MANIFEST_FILE,
    )
    build.run(prefix, songs)
    if version:
        write_version(version)


if __name__ == "__main__":
    main()