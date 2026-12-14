"""把产物写到本地 ``dist/`` 目录(旧方案:由 workflow 分批推到 ``dist`` 分支)。

与 ``phigros.s3.S3Store`` 提供**同一套接口**(``ping`` / ``get_text`` / ``put`` /
``key`` / ``describe`` / ``report``),``main.py`` 只按 ``PUBLISH_TARGET`` 选一个后端,
**所有产物连同 ``version.txt`` 都按同一套 key 布局**::

    dist/charts/{曲ID}/{难度}.json
    dist/music/{曲ID}.ogg
    dist/illustrationsLowRes/{曲ID}.png
    dist/chapters/phigros.json
    dist/version.txt          # 版本状态,与 S3 上的对象同名

与 S3 后端的唯一差异是去重方式:本地靠文件 md5(S3 靠 ETag),内容一致时跳过写盘。

CI 每次都是干净 checkout,``dist/`` 必为空,所以真正的去重发生在 git 层:
推送时内容相同的 blob 会被 git 自动去重。构建前 workflow 会把 dist 分支上已有的
``version.txt`` 取回到 ``dist/version.txt``,构建后再连同产物一起推回。
"""
import hashlib
import os


class DistStore:
    """把 ``put`` 的内容写进本地目录的存储后端。"""

    def __init__(self, root="dist"):
        self.root = (root or "dist").rstrip("/")
        self.bucket = None  # 供 main.resolve_prefix 判断:dist 模式无桶
        self.endpoint = None
        self._existing = {}
        self.uploaded = 0
        self.skipped = 0
        self.uploaded_bytes = 0

    # ------------------------------------------------------------ 构造

    @classmethod
    def from_env(cls):
        return cls(root=os.environ.get("DIST_DIR", "").strip() or "dist")

    # ------------------------------------------------------------ key / 路径

    def key(self, rel):
        """产物在 ``dist/`` 下的相对路径,与 S3 的对象 key 逐字一致。"""
        return (rel or "").lstrip("/")

    def _path(self, rel):
        return os.path.join(self.root, self.key(rel))

    def describe(self, rel):
        """文件的可读路径,仅用于日志。"""
        return self._path(rel)

    # ------------------------------------------------------------ 扫描

    @staticmethod
    def _digest(path):
        md5 = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                md5.update(chunk)
        return md5.hexdigest()

    def load_existing(self):
        """扫描 ``dist/``,建立 相对路径 -> md5 索引,用于跳过未变化文件。"""
        existing = {}
        if os.path.isdir(self.root):
            for base, _dirs, files in os.walk(self.root):
                for name in files:
                    path = os.path.join(base, name)
                    rel = os.path.relpath(path, self.root).replace(os.sep, "/")
                    try:
                        existing[rel] = self._digest(path)
                    except OSError:
                        continue
        self._existing = existing
        return existing

    def ping(self):
        """确保存在可写目录;用于在下载 APK 之前快速暴露权限/磁盘问题。"""
        os.makedirs(self.root, exist_ok=True)
        self.load_existing()

    # ------------------------------------------------------------ 读写

    def get_text(self, rel, default=""):
        """读取一个文本文件;不存在时返回 ``default``。"""
        path = self._path(rel)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return default
        return data.decode("utf-8", "replace").strip()

    @staticmethod
    def _bytes(data):
        from io import BytesIO

        if isinstance(data, BytesIO):
            return bytes(data.getbuffer())
        if isinstance(data, (bytes, bytearray, memoryview)):
            return bytes(data)
        return str(data).encode("utf-8")

    def put(self, rel, data, content_type=None, cache_control=None):
        """写入一个文件;内容一致时跳过。返回是否真正写盘。

        ``content_type`` / ``cache_control`` 是 S3 接口的形参,本地文件不需要,
        保留只为两个后端可以互换。
        """
        body = self._bytes(data)
        path = self._path(rel)
        digest = hashlib.md5(body).hexdigest()

        if self._existing.get(self.key(rel)) == digest and os.path.isfile(path):
            self.skipped += 1
            return False

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as f:
            f.write(body)

        self._existing[self.key(rel)] = digest
        self.uploaded += 1
        self.uploaded_bytes += len(body)
        return True

    def report(self, logger=None):
        message = "dist 写入完成: 新增 %d 个文件(%.1f MB),跳过 %d 个未变化文件" % (
            self.uploaded,
            self.uploaded_bytes / 1024 / 1024,
            self.skipped,
        )
        if logger:
            logger.info(message)
        return message
