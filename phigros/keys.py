"""Addressables 资产 key 的归类规则(纯逻辑,不依赖 UnityPy)。

谱面按 ``/Chart_<难度>.json`` 通用匹配,不限于两字母难度名,Legacy/SP 同样会
提取;曲绘按 ``Illustration`` / ``IllustrationLowRes`` / ``IllustrationBlur``
及其 ``_难度`` 差分后缀归类;音乐按文件名 ``music.*`` 归类。
"""
import os
import re

# 曲绘变体 -> 输出目录(与 phigros.build 的取用顺序对应)
ILLUSTRATION_DIRS = {
    "base": "illustrations",
    "lowres": "illustrationsLowRes",
    "blur": "illustrationsBlur",
}

# 变体在 config.ini / 环境变量中的开关名
ILLUSTRATION_FLAGS = {
    "base": "illustration",
    "lowres": "illustrationLowRes",
    "blur": "illustrationBlur",
}


def _parse_illustration_key(key):
    """从 Addressables key 里检测曲绘资产,并解析变体与难度等级。

    使用``后缀匹配``而非解析 stem 结构,更兼容 4.x APK catalog key 格式的变化。

    返回 ``(变体, 难度, 曲目ID)``, 如不匹配返回 ``(None, None, None)``。

    支持的 key 格式(均为 ``<sid>.0/Illustration<variant>[<diff>].png``):
        IllustrationLowRes.png              -> ("lowres", None, <sid>)
        IllustrationLowRes_EZ.png           -> ("lowres", "EZ", <sid>)
        IllustrationLowRes_HD.png           -> ("lowres", "HD", <sid>)
        IllustrationLowRes_IN.png           -> ("lowres", "IN", <sid>)
        IllustrationLowRes_AT.png           -> ("lowres", "AT", <sid>)
        Illustration.png                    -> ("base", None, <sid>)
        IllustrationBlur.png                -> ("blur", None, <sid>)
    """
    # IllustrationLowRes 变体(优先检查,因为默认仅上传低清)
    m = re.match(r'^(.+?)\.0/IllustrationLowRes(_EZ|_HD|_IN|_AT)?\.png$', key)
    if m:
        sid = m.group(1)
        diff = m.group(2)  # _EZ|_HD|_IN|_AT 或 None
        variant = "lowres"
        level = diff[1:] if diff else None  # 去掉前导下划线
        return variant, level, sid

    # base Illustration
    m = re.match(r'^(.+?)\.0/Illustration(_EZ|_HD|_IN|_AT)?\.png$', key)
    if m:
        sid = m.group(1)
        diff = m.group(2) or None
        variant = "base"
        level = diff[1:] if diff else None
        return variant, level, sid

    # IllustrationBlur
    m = re.match(r'^(.+?)\.0/IllustrationBlur\.png$', key)
    if m:
        sid = m.group(1)
        return "blur", None, sid

    return None, None, None


def illustration_variant(stem):
    """把 ``Illustration*`` 文件名解析为 ``(变体, 难度后缀)``。

    使用后缀匹配而非结构解析,兼容 4.x APK key 格式变化。

    无法识别时返回 ``(None, None)``。例如::

        Illustration            -> ("base", None)
        IllustrationBlur        -> ("blur", None)
        IllustrationLowRes      -> ("lowres", None)
        IllustrationLowRes_EZ   -> ("lowres", "EZ")
        Illustration_AT         -> ("base", "AT")
    """
    # 先重构成完整 key 形式再使用 _parse_illustration_key
    # stem 如 "IllustrationLowRes" -> key 如 "something.0/IllustrationLowRes.png"
    # 但我们没有完整 key,只能对 stem 直接用后缀规则
    if stem == "Illustration":
        return "base", None
    if stem == "IllustrationBlur":
        return "blur", None
    if stem == "IllustrationLowRes":
        return "lowres", None
    if stem.startswith("IllustrationLowRes_"):
        diff = stem[len("IllustrationLowRes_"):]
        return "lowres", diff
    if stem.startswith("Illustration_"):
        diff = stem[len("Illustration_"):]
        return "base", diff
    if stem.endswith("IllustrationLowRes"):
        return "lowres", None
    if stem.endswith("Illustration"):
        return "base", None
    return None, None


def classify(key):
    """把包内资产 key 归类为 ``(类型, 所属 key, 附加信息)``;不识别返回 None。

    类型取值:``avatar`` / ``chart`` / ``music`` / ``illustration``。
    ``所属 key`` 对曲目类资产是带 ``.0`` 的 Addressables 曲目 key,
    调用方需再经 ``common.strip_dot0`` 归一化。
    """
    if key.startswith("avatar."):
        name = key[len("avatar."):]
        if name.endswith(".png"):
            name = name[:-4]
        return "avatar", name, None
    if "/" not in key:
        return None
    parent, filename = key.rsplit("/", 1)
    if not parent:
        return None
    stem, ext = os.path.splitext(filename)
    ext = ext.lower()

    if ext == ".json" and stem.startswith("Chart_"):
        level = stem[len("Chart_"):]
        return ("chart", parent, level) if level else None
    if stem == "music":
        return "music", parent, None
    if ext == ".png" and stem.startswith("Illustration"):
        # 使用后缀匹配代替 illustration_variant()
        variant, level, sid = _parse_illustration_key(key)
        if variant is None:
            return None
        # 返回 (variant, level) 与旧接口兼容: (variant, level)
        # 但 classify 里 extra 位置期望是 (variant, level), 所以这里直接返回
        return "illustration", parent, (variant, level)
    return None
