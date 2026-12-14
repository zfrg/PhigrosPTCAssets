"""Addressables 资产 key 的归类规则(纯逻辑,不依赖 UnityPy)。

谱面按 ``/Chart_<难度>.json`` 通用匹配,不限于两字母难度名,Legacy/SP 同样会
提取;曲绘按 ``Illustration`` / ``IllustrationLowRes`` / ``IllustrationBlur``
及其 ``_难度`` 差分后缀归类;音乐按文件名 ``music.*`` 归类。
"""
import os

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


def illustration_variant(stem):
    """把 ``Illustration*`` 文件名解析为 ``(变体, 难度后缀)``。

    无法识别时返回 ``(None, None)``。例如::

        Illustration            -> ("base", None)
        IllustrationBlur        -> ("blur", None)
        IllustrationLowRes      -> ("lowres", None)
        IllustrationLowRes_EZ   -> ("lowres", "EZ")
        Illustration_AT         -> ("base", "AT")
    """
    rest = stem[len("Illustration"):]
    if rest.startswith("_"):
        return "base", (rest[1:] or None)
    for prefix, variant in (("LowRes", "lowres"), ("Blur", "blur")):
        if rest.startswith(prefix):
            tail = rest[len(prefix):]
            if tail.startswith("_"):
                return variant, (tail[1:] or None)
            return variant, None
    if rest == "":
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
        variant, level = illustration_variant(stem)
        if variant is None:
            return None
        return "illustration", parent, (variant, level)
    return None
