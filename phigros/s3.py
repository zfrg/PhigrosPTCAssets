"""S3 兼容对象存储上传。

``PUBLISH_TARGET=s3``(默认)时的存储后端:所有构建产物(谱面、音乐、曲绘、
phigros.json)都直接上传到 S3,不在本地落盘;``dist`` 目标的同接口实现见
``phigros.diststore``。
连接参数全部来自环境变量,CI 中由 GitHub Secrets/Variables 注入:

======================  =========================================================
环境变量                 说明
======================  =========================================================
``S3_ENDPOINT``          自定义端点(自建 MinIO / R2 / OSS S3 兼容端点);AWS 可留空
``S3_REGION``            区域,默认 ``us-east-1``
``S3_BUCKET``            桶名(必填)
``S3_ACCESS_KEY_ID``     AccessKey(必填)
``S3_SECRET_ACCESS_KEY`` SecretKey(必填)
``S3_PREFIX``            对象 key 前缀,默认空;用于多套产物共用一个桶
``S3_PATH_STYLE``        自定义端点下默认走 path-style;AWS 默认 virtual-host
======================  =========================================================

上传前会先列出桶内已有对象建立 key → ETag 索引,内容(md5)一致的对象直接跳过,
因此每周重复运行只传输真正变化的文件。
"""
import hashlib
import os
import threading
from io import BytesIO

# 对象 key 后缀 -> Content-Type
CONTENT_TYPES = {
    ".json": "application/json",
    ".png": "image/png",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".html": "text/html; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
}

# 缓存策略:谱面库索引需要及时更新,静态资源可长缓存
INDEX_CACHE_CONTROL = "public, max-age=300"
ASSET_CACHE_CONTROL = "public, max-age=86400"

INDEX_KEY = "chapters/phigros.json"
# 版本状态对象(构建成功后才回写);与谱面库索引一样需要及时更新
VERSION_KEY = "version.txt"


class S3ConfigError(RuntimeError):
    """S3 配置缺失或不合法。"""


_MISSING_CODES = frozenset(
    ("NoSuchKey", "NoSuchObject", "NotFound", "NoSuchBucket", "404")
)


def _is_missing_key(exc):
    """判断异常是否表示对象不存在(各 S3 兼容实现的错误码不完全一致)。"""
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = str((response.get("Error") or {}).get("Code", ""))
        if code in _MISSING_CODES:
            return True
    code = str(getattr(exc, "code", "") or getattr(exc, "error_code", "") or "")
    return code in _MISSING_CODES


class S3Store:
    """线程安全的 S3 上传封装。"""

    def __init__(self, bucket, prefix="", endpoint=None, region="us-east-1",
                 access_key=None, secret_key=None, path_style=None, client=None):
        if not bucket:
            raise S3ConfigError("缺少 S3_BUCKET,请配置桶名")
        if client is None:
            if not access_key or not secret_key:
                raise S3ConfigError(
                    "缺少 S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY"
                )
            import boto3
            from botocore.config import Config

            use_path = path_style
            if use_path is None:
                use_path = bool(endpoint)
            client = boto3.client(
                "s3",
                endpoint_url=endpoint or None,
                region_name=region,
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                config=Config(s3={"addressing_style": "path" if use_path else "auto"}),
            )
        self._client = client
        self._bucket = bucket
        self.endpoint = endpoint
        raw = (prefix or "").strip()
        self._prefix = raw.strip("/").strip()
        self._lock = threading.Lock()
        self._existing = {}
        self.uploaded = 0
        self.skipped = 0
        self.uploaded_bytes = 0

    # ------------------------------------------------------------ 构造

    @classmethod
    def from_env(cls, client=None):
        """从环境变量构造;``S3_BUCKET`` 缺失时立即报错。"""
        endpoint = os.environ.get("S3_ENDPOINT", "").strip() or None
        path_style = os.environ.get("S3_PATH_STYLE", "").strip().lower()
        return cls(
            bucket=os.environ.get("S3_BUCKET", "").strip(),
            prefix=os.environ.get("S3_PREFIX", "").strip(),
            endpoint=endpoint,
            region=os.environ.get("S3_REGION", "").strip() or "us-east-1",
            access_key=os.environ.get("S3_ACCESS_KEY_ID", "").strip() or None,
            secret_key=os.environ.get("S3_SECRET_ACCESS_KEY", "").strip() or None,
            path_style=None if not path_style else path_style in ("1", "true", "yes", "on"),
            client=client,
        )

    # ------------------------------------------------------------ 属性

    @property
    def bucket(self):
        return self._bucket

    @property
    def prefix(self):
        return self._prefix

    # ------------------------------------------------------------ key

    def key(self, rel):
        rel = (rel or "").lstrip("/")
        return "%s/%s" % (self._prefix, rel) if self._prefix else rel

    def public_url(self, prefix, rel):
        return "%s/%s" % ((prefix or "").rstrip("/"), (rel or "").lstrip("/"))

    # ------------------------------------------------------------ 列举

    def load_existing(self):
        """列出桶内已有对象,建立 key -> ETag(md5) 索引,用于跳过未变化对象。"""
        kwargs = {"Bucket": self._bucket}
        if self._prefix:
            kwargs["Prefix"] = self._prefix
        existing = {}
        while True:
            resp = self._client.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []):
                existing[obj["Key"]] = obj["ETag"].strip('"')
            if not resp.get("IsTruncated"):
                break
            kwargs["ContinuationToken"] = resp["NextContinuationToken"]
        self._existing = existing
        return existing

    def ping(self):
        """做一次最小列举,用于在下载 APK 之前快速暴露凭证/网络问题。"""
        self.load_existing()

    def describe(self, rel):
        """对象的可读地址,仅用于日志。"""
        return "s3://%s/%s" % (self._bucket, self.key(rel))

    def get_text(self, rel, default=""):
        """读取一个文本对象;对象不存在时返回 ``default``。"""
        key = self.key(rel)
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
        except Exception as exc:
            if _is_missing_key(exc):
                return default
            raise
        body = resp.get("Body")
        data = body.read() if body is not None else b""
        if isinstance(data, str):
            return data.strip()
        return data.decode("utf-8", "replace").strip()

    # ------------------------------------------------------------ 上传

    @staticmethod
    def _content_type(rel):
        dot = rel.rfind(".")
        return CONTENT_TYPES.get(rel[dot:].lower(), "application/octet-stream") if dot >= 0 \
            else "application/octet-stream"

    @staticmethod
    def _cache_control(rel):
        # 索引与版本状态必须及时更新,静态资源可长缓存
        if rel in (INDEX_KEY, VERSION_KEY):
            return INDEX_CACHE_CONTROL
        return ASSET_CACHE_CONTROL

    @staticmethod
    def _bytes(data):
        if isinstance(data, BytesIO):
            return bytes(data.getbuffer())
        if isinstance(data, (bytes, bytearray, memoryview)):
            return bytes(data)
        return str(data).encode("utf-8")

    def put(self, rel, data, content_type=None, cache_control=None):
        """上传一个对象;内容与桶内现有对象一致时跳过。返回是否真正上传。"""
        body = self._bytes(data)
        key = self.key(rel)
        digest = hashlib.md5(body).hexdigest()

        with self._lock:
            if self._existing.get(key) == digest:
                self.skipped += 1
                return False

        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=body,
            ContentType=content_type or self._content_type(rel),
            CacheControl=cache_control or self._cache_control(rel),
            Metadata={"content-md5": digest},
        )

        with self._lock:
            self._existing[key] = digest
            self.uploaded += 1
            self.uploaded_bytes += len(body)
        return True

    def report(self, logger=None):
        message = "S3 上传完成: 新增 %d 个对象(%.1f MB),跳过 %d 个未变化对象" % (
            self.uploaded,
            self.uploaded_bytes / 1024 / 1024,
            self.skipped,
        )
        if logger:
            logger.info(message)
        return message
