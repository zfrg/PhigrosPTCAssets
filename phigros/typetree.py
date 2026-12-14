"""按游戏版本查找 Unity typetree 转储。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/gameInformation.py 顶部
(GPL-3.0)。查找顺序:

1. ``typetree/<完整版本号>.json``(版本专属);
2. ``typetree/index.json`` 的版本映射(结构相同的版本共用一份);
3. ``typetree/default.json``(当前游戏版本)。

游戏更新后若解析报 ``ValueError: Can't read ... bytes``,说明需要新的 typetree,
详见 ``typetree/README.md``。
"""
import json
import os

TYPETREE_DIR = "typetree"
TYPETREE_INDEX = os.path.join(TYPETREE_DIR, "index.json")
DEFAULT_TYPETREE = os.path.join(TYPETREE_DIR, "default.json")


def load_index():
    """读取版本映射(如 ``{"3.19.5": "3.20.0.json"}``);不可用时返回空表。"""
    try:
        with open(TYPETREE_INDEX, encoding="utf8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def find(version, logger=None):
    """按游戏版本定位 typetree 文件路径。"""
    versioned = os.path.join(TYPETREE_DIR, "%s.json" % version)
    if os.path.isfile(versioned):
        if logger:
            logger.info("使用版本专属 typetree: %s", versioned)
        return versioned
    mapped = load_index().get(version)
    if mapped:
        candidate = os.path.join(TYPETREE_DIR, mapped)
        if os.path.isfile(candidate):
            if logger:
                logger.info("使用版本映射的 typetree: %s -> %s", version, candidate)
            return candidate
    if logger:
        logger.info("未找到 %s 的专属 typetree,使用默认 %s", version, DEFAULT_TYPETREE)
    return DEFAULT_TYPETREE


def load(version, logger=None):
    """读取该版本对应的 typetree 内容。"""
    with open(find(version, logger), encoding="utf8") as f:
        return json.load(f)
