"""PhiTogether 兼容谱面库的构建入口。

流程::

    1. 校验 S3 配置并列出桶内已有对象(快速暴露凭证问题);
    2. 从 S3 读取上次处理的版本号,与 TapTap 最新版比对,落后才继续;
    3. 下载 APK,分别取出「发布版本号」与「游戏版本号」:
       - 发布版本号 = TapTap 返回值,写回 S3,供下次比对(保证比对值与写入值同源);
       - 游戏版本号 = APK 内 AndroidManifest 的 versionName,只用于选择 typetree;
    4. 解析 GameInformation 得到曲目元数据;
    5. 全量提取谱面 / 音乐 / 曲绘并**直接上传 S3**(不落盘);
    6. 生成 ``chapters/phigros.json`` 并上传;
    7. 构建全部成功后才回写 ``version.txt`` 到 S3——中途失败不会写,
       下次运行会自动重试。

版本状态只存在于 S3(对象 ``version.txt``),源码分支不再有回写提交。
桶为空(首次构建)时读到空版本号,``is_newer`` 自然返回 True,会直接构建。

所有资源 URL 由 ``URL_PREFIX`` 决定;S3 连接参数见 ``phigros.s3``。
"""
import argparse
import os
import re
import sys

from phigros import apkmeta, build, extract, gameinfo, taptap
from phigros.common import load_types
from phigros.log import init_console_logger
from phigros.s3 import S3Store, VERSION_KEY

APK_FILE = "app.apk"


def is_newer(version, old):
    def parts(value):
        return [int(x) for x in re.split(r"\D+", value) if x] or [0]

    return parts(version) > parts(old)


def env_flag(name, default=False):
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def resolve_prefix(bucket, endpoint):
    """确定 phigros.json 中的资源 URL 前缀。

    优先 ``URL_PREFIX``(CDN / 自定义域名);未设置时用 ``{endpoint}/{bucket}``,
    仅适用于自定义端点;AWS 上没有端点时必须显式配置 ``URL_PREFIX``。
    """
    prefix = os.environ.get("URL_PREFIX", "").strip().rstrip("/")
    if prefix:
        return prefix
    if endpoint:
        return "%s/%s" % (endpoint.rstrip("/"), bucket)
    raise SystemExit(
        "缺少 URL_PREFIX:AWS S3 没有可推导的公网地址,"
        "请配置仓库变量 URL_PREFIX(CDN 或自定义域名,结尾不加 /)"
    )


def resolve_apk(args, logger, store):
    """决定本次要处理的 APK。

    返回 ``(apk 路径, 发布版本号, 游戏版本号)``;无需更新时三个值均为 ``None``。
    本地 APK 与 TapTap 下载两条路径。
    """
    if args.apk:
        if not os.path.isfile(args.apk):
            raise SystemExit("找不到 APK: %s" % args.apk)
        version = apkmeta.detect_version(args.apk, args.version)
        return args.apk, version, version

    fetched = taptap.latest()
    if fetched is None:
        raise SystemExit("无法从 TapTap 获取版本信息,跳过本次更新")
    release, url = fetched
    logger.info("TapTap 最新版本: %s", release)

    # 桶内没有版本对象时(首次构建)old 为空,is_newer 会返回 True
    old = store.get_text(VERSION_KEY)
    if release and old and not is_newer(release, old) and not (
        args.force or env_flag("FORCE_UPDATE")
    ):
        logger.info("已是最新版本(%s),无需更新", release)
        return None, None, None

    logger.info("下载 APK ...")
    taptap.download(url, APK_FILE)
    # 游戏版本号取自 APK manifest,typetree 依赖它;取不到时退回发布版本号
    game_version = None
    try:
        game_version = apkmeta.detect_version(APK_FILE, None)
    except SystemExit:
        pass
    return APK_FILE, release, game_version or release


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="下载 Phigros APK、提取资源并发布到 S3"
    )
    parser.add_argument("apk", nargs="?", help="本地 APK 路径(省略则从 TapTap 下载)")
    parser.add_argument("--version", help="覆盖识别出的游戏版本号")
    parser.add_argument("--force", action="store_true",
                        help="版本未落后时也强制重新构建")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logger = init_console_logger()

    store = S3Store.from_env()
    try:
        store.ping()
    except Exception as exc:
        raise SystemExit("S3 连接失败,请检查凭证与端点配置: %s" % exc)

    prefix = resolve_prefix(store.bucket, store.endpoint)
    types = load_types()
    logger.info("URL 前缀: %s", prefix)
    logger.info("提取类型: %s", {k: v for k, v in types.items() if v})

    apk_path, release_version, game_version = resolve_apk(args, logger, store)
    if apk_path is None:
        return 0
    if args.version:
        # 只覆盖用于选 typetree 的游戏版本号;写回 S3 的发布版本号保持 TapTap 原值,
        # 否则比对值与写入值不同源,会导致每次运行都判定为"有更新"
        game_version = args.version
    logger.info("发布版本 %s / 游戏版本 %s", release_version, game_version)

    songs = gameinfo.run(apk_path, game_version, logger)
    resources = extract.run(apk_path, types, store, logger)
    build.run(prefix, songs, resources, store, logger)

    unmatched = set(resources) - set(songs)
    if unmatched:
        logger.info("%d 个已提取资源未匹配到曲目表(已忽略)", len(unmatched))

    # 全部成功后才推进版本号,失败则下次自动重试
    store.put(VERSION_KEY, release_version.encode("utf-8"))
    logger.info("版本状态已写入 s3://%s/%s",
                store.bucket, store.key(VERSION_KEY))
    store.report(logger)
    return 0


if __name__ == "__main__":
    sys.exit(main())
