"""解析 APK 内 Addressables 的 catalog,得到 (资产 key, bundle 文件名) 列表。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/resource.py 的 parse_catalog
(GPL-3.0),与旧版实现的差异在于 bundle 名会按上游约定截断到首个 ``_`` 之后,
这是 4.x 资产包命名所需。
"""
import base64
import json
from zipfile import ZipFile

APK_CATALOG = "assets/aa/catalog.json"
TRACKS_PREFIX = "Assets/Tracks/"
AVATAR_PREFIX = "avatar."
SKIP_TRACKS_PREFIX = "Assets/Tracks/#"


class ByteReader:
    """按小端 4 字节读取 catalog 桶数据的极简读取器。"""

    def __init__(self, data):
        self.data = data
        self.position = 0

    def read_int(self):
        self.position += 4
        off = self.position - 4
        return (
            self.data[off]
            | (self.data[off + 1] << 8)
            | (self.data[off + 2] << 16)
        )


def parse(apk_path, logger=None):
    """返回 ``[[key, bundle], ...]``,key 已去掉 ``Assets/Tracks/`` 前缀。

    只保留谱面/曲绘/音乐等曲目资产与头像;``Assets/Tracks/#`` 开头的占位项剔除。
    """
    with ZipFile(apk_path) as apk:
        with apk.open(APK_CATALOG) as f:
            data = json.load(f)

    key = base64.b64decode(data["m_KeyDataString"])
    bucket = base64.b64decode(data["m_BucketDataString"])
    entry = base64.b64decode(data["m_EntryDataString"])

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
            raise ValueError(
                "未知的 catalog 键类型 %s(位置 %s)" % (key_type, key_position)
            )
        entry_value = None
        for _ in range(reader.read_int()):
            entry_position = reader.read_int()
            raw = entry[4 + 28 * entry_position:4 + 28 * entry_position + 28]
            entry_value = raw[8] | (raw[9] << 8)
        table.append([key_value, entry_value])

    # 间接条目:把下标解析回它指向的 key
    for i in range(len(table)):
        if table[i][1] != 65535:
            table[i][1] = table[table[i][1]][0]

    # 只保留曲目资产与头像,并去掉 Assets/Tracks/ 前缀
    for i in range(len(table) - 1, -1, -1):
        name = table[i][0]
        if not isinstance(name, str) or name.startswith(SKIP_TRACKS_PREFIX) or (
            not name.startswith(TRACKS_PREFIX) and not name.startswith(AVATAR_PREFIX)
        ):
            del table[i]
        elif name.startswith(TRACKS_PREFIX):
            table[i][0] = name[len(TRACKS_PREFIX):]

    for i, (name, bundle) in enumerate(table):
        if isinstance(bundle, str) and "_" in bundle:
            table[i][1] = bundle.split("_", 1)[1]
        if logger:
            logger.debug("%s -> %s", name, bundle)
    return table
