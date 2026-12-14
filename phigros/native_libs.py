"""fsb5 音乐提取所需本地动态库(ogg/vorbis)的跨平台解析。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/native_libs.py(GPL-3.0)。

fsb5 导入 vorbis 模块时用 ``ctypes.util.find_library`` 查找系统库,找不到时
只在**当前工作目录**查找 Windows 命名的 ``lib<name>.dll``,在 Linux 上不够用。
本模块在导入 fsb5 之前接管 ``find_library``,按以下顺序解析:

1. 系统库(原始 find_library,覆盖 Linux 的 .so 与 Windows 的 .dll);
2. 当前工作目录下的 ``lib<name>.so*`` / ``.dylib`` / ``.dll``;
3. 仓库根目录下的同名库文件。

找不到时给出可直接照做的安装提示。
"""
import ctypes.util
import glob
import os
import sys

# fsb5 需要的库:libvorbis / libvorbisenc(编码控制) / libogg
LIB_NAMES = ("vorbis", "vorbisenc", "ogg")

_ORIGINAL_FIND_LIBRARY = ctypes.util.find_library
_PATCHED = False


def _candidate_patterns(name):
    """各平台下本地库文件的候选文件名(按优先级排列)。"""
    if sys.platform == "win32":
        return ["lib%s.dll" % name, "%s.dll" % name]
    if sys.platform == "darwin":
        return ["lib%s.dylib" % name, "lib%s.*.dylib" % name]
    return ["lib%s.so" % name, "lib%s.so.*" % name]


def _search_dirs():
    """本地库搜索目录:当前工作目录 + 仓库根目录。"""
    dirs = [os.getcwd()]
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo_root not in dirs:
        dirs.append(repo_root)
    return dirs


def find_library(name):
    """查找本地库:先系统库,再当前目录/仓库根目录;找不到返回 None。"""
    found = _ORIGINAL_FIND_LIBRARY(name)
    if found or name not in LIB_NAMES:
        return found
    for directory in _search_dirs():
        for pattern in _candidate_patterns(name):
            matches = sorted(glob.glob(os.path.join(directory, pattern)))
            if matches:
                return matches[-1]
    return None


def ensure_patched():
    """把上述查找逻辑接入 fsb5 依赖的 ctypes.util.find_library(幂等)。"""
    global _PATCHED
    if not _PATCHED:
        ctypes.util.find_library = find_library
        _PATCHED = True


def _has_encode_symbol(lib_path):
    """vorbis 库是否带编码符号(Windows 官方 libvorbis.dll 一并包含 vorbisenc)。"""
    try:
        ctypes.CDLL(lib_path).vorbis_encode_setup_vbr
        return True
    except (OSError, AttributeError):
        return False


def missing_libraries():
    """返回当前环境找不到的库名列表。

    与 fsb5 的加载方式保持一致:``vorbis``/``ogg`` 必需;``vorbisenc`` 缺失时
    会回退到 ``vorbis``,因此单独缺 vorbisenc 不算缺失,仅当 vorbis 也不带
    编码符号时才算缺失。
    """
    missing = []
    vorbis = find_library("vorbis")
    if vorbis is None:
        missing.append("vorbis")
    if find_library("vorbisenc") is None and not (vorbis and _has_encode_symbol(vorbis)):
        missing.append("vorbisenc")
    if find_library("ogg") is None:
        missing.append("ogg")
    return missing


def install_hint():
    """按平台返回安装/放置本地库的建议。"""
    if sys.platform == "win32":
        return (
            "请把 libogg.dll、libvorbis.dll 放到仓库根目录,"
            "并安装 MSVCR120.dll(VC++ 2013 运行库)"
        )
    if sys.platform == "darwin":
        return "请安装 libogg 与 libvorbis(如:brew install libogg libvorbis)"
    return (
        "请安装系统库 libogg 与 libvorbis(需包含 libvorbisenc);"
        "Debian/Ubuntu: sudo apt install libogg0 libvorbis0a libvorbisenc2;"
        "Fedora: sudo dnf install libogg libvorbis;"
        "Arch: sudo pacman -S libogg libvorbis"
    )


def check_available():
    """音乐提取前检查本地库;缺失时抛出带安装建议的错误。"""
    missing = missing_libraries()
    if not missing:
        return
    raise RuntimeError(
        "缺少音乐提取所需的本地库 %s。%s" % ("、".join(missing), install_hint())
    )
