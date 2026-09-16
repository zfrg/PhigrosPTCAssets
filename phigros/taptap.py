"""Fetch latest Phigros APK info from TapTap.

Logic ported from https://github.com/7aGiven/PhigrosExtract/blob/main/taptap.py
"""

import hashlib
import json
import os
import random
import string
import time
import urllib.parse
import urllib.request
import uuid

_PHIGROS_APPID = 165287
_CHARS = string.ascii_lowercase + string.digits


def _request(url, data=None, headers=None):
    req = urllib.request.Request(
        url, data=data, headers=headers or {"User-Agent": "okhttp/3.12.1"}
    )
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


def latest(appid=_PHIGROS_APPID):
    """Return (version_name, download_url) of the latest Phigros APK, or None."""
    uid = uuid.uuid4()
    x_ua = (
        "V=1&PN=TapTap&VN=2.40.1-rel.100000&VN_CODE=240011000&LOC=CN&LANG=zh_CN"
        "&CH=default&UID=%s&NT=1&SR=1080x2030&DEB=Xiaomi&DEM=Redmi+Note+5&OSV=9"
        % uid
    )
    try:
        r = _request(
            "https://api.taptapdada.com/app/v2/detail-by-id/%d?X-UA=%s"
            % (appid, urllib.parse.quote(x_ua))
        )
        apkid = r["data"]["download"]["apk_id"]

        nonce = "".join(random.sample(_CHARS, 5))
        t = int(time.time())
        byte = (
            "X-UA=%s&abi=arm64-v8a,armeabi-v7a,armeabi&id=%d&node=%s&nonce=%s"
            "&sandbox=1&screen_densities=xhdpi&time=%s"
            "PeCkE6Fu0B10Vm9BKfPfANwCUAn5POcs" % (x_ua, apkid, uid, nonce, t)
        )
        md5 = hashlib.md5(byte.encode()).hexdigest()
        body = (
            "node=%s&sandbox=1&sign=%s&abi=arm64-v8a%%2Carmeabi-v7a%%2Carmeabi"
            "&time=%s&id=%d&nonce=%s&screen_densities=xhdpi"
            % (uid, md5, t, apkid, nonce)
        )
        r = _request(
            "https://api.taptapdada.com/apk/v1/detail?X-UA="
            + urllib.parse.quote(x_ua),
            body.encode(),
        )
        return r["data"]["apk"]["version_name"], r["data"]["apk"]["download"]
    except Exception as exc:
        print("taptap: failed to fetch latest version:", exc)
        return None


def download(url, path):
    """Download ``url`` to ``path`` with retry."""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=300) as resp:
                with open(path, "wb") as f:
                    while True:
                        chunk = resp.read(1 << 16)
                        if not chunk:
                            break
                        f.write(chunk)
            print("downloaded %s -> %s (%d bytes)" % (url, path, os.path.getsize(path)))
            return
        except Exception as exc:
            print("download attempt %d failed: %s" % (attempt + 1, exc))
            time.sleep(5)
    raise RuntimeError("failed to download %s" % url)