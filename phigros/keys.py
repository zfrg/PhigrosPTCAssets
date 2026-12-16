"""Addressables 资产 key 的归类规则(纯逻辑,不依赖 UnityPy)。

谱面按 ``/Chart_<难度>.json`` 通用匹配,不限于两字母难度名,Legacy/SP 同样会
提取;曲绘按 ``Illustration`` / ``IllustrationLowRes`` / ``IllustrationBlur``
及其 ``_难度`` 差分后缀归类;音乐按文件名 ``music.*`` 归类。

曲绘的源文件扩展名随游戏版本变过:4.x 的 APK 里是 ``.jpg``,更早是 ``.png``,
因此这里按扩展名清单放行,产物仍统一转存为 ``.png``(见 ``extract.handle``)。
"""
import os
import re

# 曲绘源文件扩展名。4.x 起 APK 内曲绘为 .jpg,不能只认 .png,
# 否则整批曲绘会被 classify() 判为不识别而静默跳过。
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")

# 供正则复用的扩展名分支,与 IMAGE_EXTS 同源,避免两处清单漂移
IMAGE_EXT_RE = r"(?:%s)" % "|".join(ext.lstrip(".") for ext in IMAGE_EXTS)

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

    支持的 key 格式(均为 ``<sid>.0/Illustration<variant>[<diff>].<图片扩展名>``,
    扩展名清单见 ``IMAGE_EXTS``,4.x 的 APK 里是 ``.jpg``)::

        IllustrationLowRes.jpg              -> ("lowres", None, <sid>)
        IllustrationLowRes_EZ.jpg           -> ("lowres", "EZ", <sid>)
        IllustrationLowRes_HD.jpg           -> ("lowres", "HD", <sid>)
        IllustrationLowRes_IN.jpg           -> ("lowres", "IN", <sid>)
        IllustrationLowRes_AT.jpg           -> ("lowres", "AT", <sid>)
        Illustration.jpg                    -> ("base", None, <sid>)
        IllustrationBlur.jpg                -> ("blur", None, <sid>)
        IllustrationBlur_AT.jpg             -> ("blur", "AT", <sid>)

    ``Illustration.jpg.c9Locked``(第九章锁定态)不匹配。
    """
    # IllustrationLowRes 变体(优先检查,因为默认仅上传低清)
    m = re.match(r'^(.+?)\.0/IllustrationLowRes(_EZ|_HD|_IN|_AT)?\.%s$'
                 % IMAGE_EXT_RE, key, re.IGNORECASE)
    if m:
        sid = m.group(1)
        diff = m.group(2)  # _EZ|_HD|_IN|_AT 或 None
        variant = "lowres"
        level = diff[1:] if diff else None  # 去掉前导下划线
        return variant, level, sid

    # base Illustration
    m = re.match(r'^(.+?)\.0/Illustration(_EZ|_HD|_IN|_AT)?\.%s$'
                 % IMAGE_EXT_RE, key, re.IGNORECASE)
    if m:
        sid = m.group(1)
        diff = m.group(2) or None
        variant = "base"
        level = diff[1:] if diff else None
        return variant, level, sid

    # IllustrationBlur(第九章谢幕曲带四难度差分)
    m = re.match(r'^(.+?)\.0/IllustrationBlur(_EZ|_HD|_IN|_AT)?\.%s$'
                 % IMAGE_EXT_RE, key, re.IGNORECASE)
    if m:
        sid = m.group(1)
        diff = m.group(2)
        return "blur", (diff[1:] if diff else None), sid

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
    if ext in IMAGE_EXTS and stem.startswith("Illustration"):
        # 扩展名只是粗筛(4.x 曲绘是 .jpg),真正的变体与难度由
        # _parse_illustration_key 按后缀解析,不匹配就当不识别
        variant, level, sid = _parse_illustration_key(key)
        if variant is None:
            return None
        # 返回 (variant, level) 与旧接口兼容: (variant, level)
        # 但 classify 里 extra 位置期望是 (variant, level), 所以这里直接返回
        return "illustration", parent, (variant, level)
    return None
