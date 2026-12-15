"""把 Phigros APK 的资源直接写入存储后端(S3 或 dist,不经过中间产物目录)。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/resource.py(GPL-3.0),相对上游
的差异:

1. 产物不写中间目录,而是经存储后端(``s3.S3Store`` / ``diststore.DistStore``)
   直接写出,去重由后端的 md5/ETag 比对完成,不再需要跨版本硬链接;
2. 对象 key 布局为 ``charts/{曲ID}/{难度}.json``、``music/{曲ID}.ogg``、
   ``illustrations*[/{曲ID}[_难度]].png``,与 phigros.json 中的 URL 一一对应;
3. 保留旧版的三级音乐降级链(原样保留 → fsb5 无损重建 → ffmpeg 重编码),
   见 ``phigros.audio``。

谱面按 ``/Chart_<难度>.json`` 通用匹配,不限于两字母难度名,Legacy/SP 同样会
提取;第九章谢幕曲的四难度差分曲绘按 ``Illustration*_难度`` 识别。
"""
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, wait
from io import BytesIO

from tqdm import tqdm
from UnityPy import Environment
from UnityPy.enums import ClassIDType

from . import audio
from .catalog import parse as parse_catalog
from .common import strip_dot0
from .keys import ILLUSTRATION_DIRS, ILLUSTRATION_FLAGS, classify, _parse_illustration_key
from .native_libs import check_available as check_music_libs

# 需要读取的 Unity 资产类型
CLASSES = (ClassIDType.TextAsset, ClassIDType.Sprite, ClassIDType.AudioClip)

# 解码/上传线程数
WORKERS = 6

APK_BUNDLE_TEMPLATE = "assets/aa/Android/%s"


# ------------------------------------------------------------------ 后台任务

def _text_bytes(text_asset):
    text = text_asset.text
    return text if isinstance(text, bytes) else text.encode("utf-8")


def _image_bytes(image):
    buf = BytesIO()
    image.save(buf, "png")
    return buf


def _put_text(store, rel, level, text_asset, bucket):
    """上传谱面;成功后才登记,确保 phigros.json 不引用未上传的对象。"""
    store.put(rel, _text_bytes(text_asset))
    bucket["charts"][level] = rel


def _put_image(store, rel, image):
    """PNG 编码放在工作线程里,避免大曲绘串行阻塞主循环。"""
    return store.put(rel, _image_bytes(image))


def _put_illustration(store, rel, item, image, bucket):
    store.put(rel, _image_bytes(image))
    bucket["illustrations"].append(item)


def _put_music(store, sid, obj, bucket, key, logger):
    """解码 + 上传音乐;ffmpeg 降级路径较慢,同样放在工作线程里。"""
    decoded = audio.decode(obj)
    if decoded is None:
        if logger:
            logger.warning("音乐解码失败,已跳过: %s", key)
        return None
    sample, ext = decoded
    rel = "music/%s.%s" % (sid, ext)
    store.put(rel, sample)
    bucket["song"] = rel
    return rel


def _submit(pool, logger, func, *args):
    """提交后台任务并记录异常(未检查的 Future 会静默丢失产物)。"""
    future = pool.submit(func, *args)
    future.add_done_callback(lambda f: _log_task_error(f, logger))
    return future


def _log_task_error(future, logger):
    if future.cancelled():
        return
    error = future.exception()
    if error is not None and logger:
        logger.error("后台任务失败: %s", error, exc_info=error)


def _decode(entry):
    try:
        return next(entry.get_filtered_objects(CLASSES)).read()
    except StopIteration:
        return None


# ------------------------------------------------------------------ 单资产处理

def handle(key, entry, types, store, pool, logger, resources, futures):
    """按资源类型匹配 catalog 条目 key,把资产上传到 S3 并记录其对象 key。

    解码在当前线程完成,耗时的编码(PNG / 音乐)与上传交给工作线程池;
    **资源 key 在上传成功之后才登记**,因此 phigros.json 永远不会引用
    未上传成功的对象。
    返回是否产出了资源。
    """
    got = classify(key)
    if got is None:
        return False
    kind, owner, extra = got

    if kind == "avatar":
        if not types.get("avatar"):
            return False
        obj = _decode(entry)
        if obj is None:
            return False
        futures.append(
            _submit(pool, logger, _put_image, store, "avatars/%s.png" % owner, obj.image)
        )
        return True

    sid = strip_dot0(owner)
    if not sid:
        return False

    def bucket():
        # 有可解码的对象时才登记,避免类型被禁用或解码失败留下空桶
        return resources.setdefault(
            sid, {"song": None, "charts": {}, "illustrations": []}
        )

    if kind == "chart":
        if not types.get("chart"):
            return False
        level = extra
        obj = _decode(entry)
        if obj is None:
            return False
        rel = "charts/%s/%s.json" % (sid, level)
        futures.append(
            _submit(pool, logger, _put_text, store, rel, level, obj, bucket())
        )
        return True

    if kind == "music":
        if not types.get("music"):
            return False
        obj = _decode(entry)
        if obj is None:
            return False
        futures.append(
            _submit(pool, logger, _put_music, store, sid, obj, bucket(), key, logger)
        )
        return True

    if kind == "illustration":
        # 使用后缀匹配解析(不依赖 classify() 的 illustration_variant),
        # 更兼容 4.x APK catalog key 格式
        variant, level, sid = _parse_illustration_key(key)
        if variant is None:
            return False
        if not types.get(ILLUSTRATION_FLAGS[variant]):
            return False
        obj = _decode(entry)
        if obj is None:
            return False
        name = sid if level is None else "%s_%s" % (sid, level)
        rel = "%s/%s.png" % (ILLUSTRATION_DIRS[variant], name)
        item = {"variant": variant, "level": level, "rel": rel}
        futures.append(
            _submit(pool, logger, _put_illustration, store, rel, item, obj.image, bucket())
        )
        return True

    return False


def _load_bundle(env, apk, key, entry, logger):
    """加载一个资产包;失败时记录并返回 False,不中断整体提取。"""
    try:
        env.load_file(BytesIO(apk.read(APK_BUNDLE_TEMPLATE % entry)), name=key)
        return True
    except Exception:
        if logger:
            logger.exception("资产包读取失败,已跳过: %s", key)
        return False


# ------------------------------------------------------------------ 入口

def run(apk_path, types, store, logger=None, progress_desc="提取资源"):
    """全量提取 APK 资源并上传到 S3,返回 ``{曲ID: 已上传资源}``。"""
    if types.get("music"):
        try:
            check_music_libs()
        except RuntimeError as exc:
            raise SystemExit(
                "%s。如不需要音乐提取,可在 config.ini 中把 music 设为 false" % exc
            )

    table = parse_catalog(apk_path, logger)
    resources = {}
    skipped = 0
    if logger:
        logger.info("catalog 条目: %d", len(table))

    started = time.time()
    futures = []
    with ThreadPoolExecutor(WORKERS) as pool:
        with zipfile.ZipFile(apk_path) as apk:
            for key, entry in tqdm(table, ncols=100, desc=progress_desc):
                env = Environment()
                if not _load_bundle(env, apk, key, entry, logger):
                    skipped += 1
                    continue
                produced = False
                for inner_key, inner_entry in env.files.items():
                    try:
                        if handle(inner_key, inner_entry, types, store, pool,
                                  logger, resources, futures):
                            produced = True
                    except Exception:
                        if logger:
                            logger.exception("资产保存失败,已跳过: %s", inner_key)
                if not produced:
                    skipped += 1
        wait(futures)

    if logger:
        logger.info(
            "提取完成,耗时 %.1fs(%d 个资产包无可用资源)", time.time() - started, skipped
        )
    return resources
