"""音乐容器识别与解码。

Phigros 3.x/4.x 的音效资源把 Vorbis 数据封装在 FMOD ``FSB5`` 容器里,无法直接
当作 ``.ogg`` 播放。处理顺序:

1. 原始字节流已是 ``OggS``/``RIFF``/``ftyp(MP4)`` → 原样保留,扩展名不变;
2. 否则(FSB5 容器)→ 用 ``fsb5`` 库**无损重建**原始 Ogg Vorbis 流(不重编码);
3. ``fsb5`` 的系统依赖缺失或重建失败 → Unity 内置 FMOD 解码出 WAV,再由
   ``ffmpeg`` 重编码为 Ogg(有损,兜底)。

fsb5 的本地动态库查找由 ``phigros.native_libs`` 接管。
"""
import shutil
import subprocess

from . import native_libs

_FSB5 = None
_FSB5_LOADED = False


def _load_fsb5():
    """延迟导入 fsb5 并接管本地库查找;失败返回 None。"""
    global _FSB5, _FSB5_LOADED
    if _FSB5_LOADED:
        return _FSB5
    _FSB5_LOADED = True
    try:
        native_libs.ensure_patched()
        from fsb5 import FSB5

        _FSB5 = FSB5
    except Exception:
        _FSB5 = None
    return _FSB5


def native_ok():
    """fsb5 及其 vorbis 本地库是否可用。"""
    if _load_fsb5() is None:
        return False
    try:
        from fsb5 import vorbis  # noqa: F401  (加载 C 库)

        return True
    except Exception:
        return False


def ffmpeg_ok():
    return shutil.which("ffmpeg") is not None


def detect(sample):
    """按魔数判断已封装好的容器,返回扩展名;不是已知容器时返回 None。"""
    if sample[:4] == b"OggS":
        return "ogg"
    if sample[:4] == b"RIFF":
        return "wav"
    if sample[4:8] == b"ftyp":
        return "m4a"
    return None


def fsb5_rebuild(raw):
    """从 FSB5 容器无损重建原始 Ogg Vorbis 流;失败返回 None。"""
    cls = _load_fsb5()
    if cls is None:
        return None
    try:
        fsb = cls(raw)
        return bytes(fsb.rebuild_sample(fsb.samples[0]))
    except Exception:
        return None


def wav_to_ogg(wav):
    """用 ffmpeg 把解码出的 WAV 重编码为 Ogg Vorbis;失败返回 None。"""
    if not ffmpeg_ok():
        return None
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", "pipe:0", "-c:a", "libvorbis", "-q:a", "5",
                "-f", "ogg", "pipe:1",
            ],
            input=wav,
            capture_output=True,
            timeout=300,
        )
        return proc.stdout if proc.returncode == 0 and proc.stdout else None
    except Exception:
        return None


def decode(audio_clip):
    """把 AudioClip 解码为 ``(字节, 扩展名)``;无法解码时返回 None。"""
    try:
        raw = bytes(audio_clip.m_AudioData)
    except Exception:
        raw = b""

    ext = detect(raw)
    if ext:
        return raw, ext

    ogg = fsb5_rebuild(raw)
    if ogg:
        return ogg, "ogg"

    try:
        wav = bytes(next(iter(audio_clip.samples.values())))
    except Exception:
        wav = None
    if not wav:
        return None
    ogg = wav_to_ogg(wav)
    if ogg:
        return ogg, "ogg"
    return wav, "wav"
