"""公共工具:提取开关读取、曲目 ID 归一化与资源 URL 拼接。

提取开关来自仓库根目录的 config.ini,可用 ``EXTRACT_*`` 环境变量覆盖
(与旧版行为一致,CI 中以仓库变量注入)。S3 连接参数见 ``phigros.s3``。
"""
import os
from configparser import ConfigParser

CONFIG_PATH = "config.ini"

# 资源类型默认开关。原图与模糊曲绘体积较大,默认只上传低清曲绘。
DEFAULT_TYPES = {
    "chart": True,
    "illustration": False,
    "illustrationBlur": False,
    "illustrationLowRes": True,
    "music": True,
    "avatar": False,
}

# config.ini 的键(小写) -> 内部键
INI_KEYS = {
    "chart": "chart",
    "illustration": "illustration",
    "illustrationblur": "illustrationBlur",
    "illustrationlowres": "illustrationLowRes",
    "music": "music",
    "avatar": "avatar",
}

# 环境变量覆盖
ENV_KEYS = {
    "chart": "EXTRACT_CHART",
    "illustration": "EXTRACT_ILLUSTRATION",
    "illustrationBlur": "EXTRACT_ILLUSTRATION_BLUR",
    "illustrationLowRes": "EXTRACT_ILLUSTRATION_LOWRES",
    "music": "EXTRACT_MUSIC",
    "avatar": "EXTRACT_AVATAR",
}


def env_bool(name, default):
    """读取布尔环境变量;未设置或为空时返回 ``default``。"""
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def load_types(path=CONFIG_PATH):
    """合并默认值、config.ini 与 ``EXTRACT_*`` 环境变量,返回资源类型开关表。"""
    types = dict(DEFAULT_TYPES)
    cp = ConfigParser()
    cp.read(path, encoding="utf8")
    if cp.has_section("TYPES"):
        for ini_key, key in INI_KEYS.items():
            if cp.has_option("TYPES", ini_key):
                types[key] = cp.getboolean("TYPES", ini_key)
    for key, env in ENV_KEYS.items():
        types[key] = env_bool(env, types[key])
    return types


def strip_dot0(name):
    """去掉曲目 ID 末尾的 ``.0`` 后缀(游戏内 songsId 与 Addressables key 均带此后缀)。"""
    return name[:-2] if name.endswith(".0") else name


def resource_url(prefix, rel):
    """拼接公开访问前缀与对象 key。"""
    return "%s/%s" % ((prefix or "").rstrip("/"), (rel or "").lstrip("/"))


def illustration_priority():
    """曲绘变体的取用优先级:原图 > 低清 > 模糊。"""
    return ("base", "lowres", "blur")
