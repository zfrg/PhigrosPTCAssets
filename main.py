"""PhiTogether 兼容谱面库的构建入口。

流程::

    1. 按 ``PUBLISH_TARGET`` 选定存储后端并自检(列出桶内对象 / 建 dist 目录);
    2. 读取上次处理的版本号,与 TapTap 最新版比对,落后才继续;
    3. 下载 APK,分别取出「发布版本号」与「游戏版本号」:
       - 发布版本号 = TapTap 返回值,写回存储,供下次比对(保证比对值与写入值同源);
       - 游戏版本号 = APK 内 AndroidManifest 的 versionName,只用于选择 typetree;
    4. 解析 GameInformation 得到曲目元数据;
    5. 全量提取谱面 / 音乐 / 曲绘并**直接写入存储后端**;
    6. 生成 ``chapters/phigros.json`` 并写入;
    7. 构建全部成功后才回写 ``version.txt``——中途失败不会写,下次运行会自动重试。

存储后端二选一(见 ``PUBLISH_TARGET``),**版本状态跟着后端走,源码分支零回写**:

========  ==========================================================
``s3``    写 S3 兼容桶(默认)。版本状态 = 桶内对象 ``version.txt``。
``dist``  写本地 ``dist/`` 目录,由 workflow 分批推到 ``dist`` 分支
          (旧方案)。版本状态 = ``dist/version.txt``,随产物一起推到
          dist 分支根目录的 ``version.txt``。
========  ==========================================================

两种后端的资源 key 布局与 ``phigros.json`` 结构完全一致,只有 ``URL_PREFIX``
的取法不同。首次构建时读到空版本号,``is_newer`` 自然返回 True,会直接构建。

所有资源 URL 由 ``URL_PREFIX`` 决定;S3 连接参数见 ``phigros.s3``。
"""
import argparse
import os
import re
import sys

from phigros import apkmeta, build, extract, gameinfo, taptap
from phigros.common import load_types
from phigros.diststore import DistStore
from phigros.log import init_console_logger
from phigros.s3 import S3Store, VERSION_KEY

APK_FILE = "app.apk"

# 可选的存储后端
TARGETS = ("s3", "dist")


def is_newer(version, old):
    def parts(value):
        return [int(x) for x in re.split(r"\D+", value) if x] or [0]

    return parts(version) > parts(old)


def env_flag(name, default=False):
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def resolve_target():
    """存储后端:``s3``(默认)或 ``dist``(推 dist 分支的旧方案)。"""
    value = os.environ.get("PUBLISH_TARGET", "").strip().lower() or "s3"
    if value not in TARGETS:
        raise SystemExit(
            "PUBLISH_TARGET 只能是 %s,当前值: %r" % (" 或 ".join(TARGETS), value)
        )
    return value


def default_prefix():
    """dist 分支的默认 URL 前缀:GitHub Pages 地址。"""
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return "https://%s.github.io/%s" % (owner, name)
    raise SystemExit(
        "缺少 URL_PREFIX:本地运行无法推导 GitHub Pages 地址,"
        "请设置 URL_PREFIX(结尾不加 /)"
    )


def resolve_prefix(target, bucket=None, endpoint=None):
    """确定 phigros.json 中的资源 URL 前缀。

    优先 ``URL_PREFIX``(CDN / 自定义域名);未设置时按后端推导:
    ``dist`` 用 GitHub Pages 地址,``s3`` 用 ``{endpoint}/{bucket}``
    (仅自定义端点可行,AWS 上必须显式配置 ``URL_PREFIX``)。
    """
    prefix = os.environ.get("URL_PREFIX", "").strip().rstrip("/")
    if prefix:
        return prefix
    if target == "dist":
        return default_prefix()
    if endpoint:
        return "%s/%s" % (endpoint.rstrip("/"), bucket)
    raise SystemExit(
        "缺少 URL_PREFIX:AWS S3 没有可推导的公网地址,"
        "请配置仓库变量 URL_PREFIX(CDN 或自定义域名,结尾不加 /)"
    )


def build_store(target):
    """按后端构造存储对象;S3 配置缺失在此处立刻报错。"""
    return S3Store.from_env() if target == "s3" else DistStore.from_env()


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

    # 首次构建时读到空版本号,is_newer 会返回 True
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
        description="下载 Phigros APK、提取资源并发布到 S3 或 dist 分支"
    )
    parser.add_argument("apk", nargs="?", help="本地 APK 路径(省略则从 TapTap 下载)")
    parser.add_argument("--version", help="覆盖识别出的游戏版本号")
    parser.add_argument("--force", action="store_true",
                        help="版本未落后时也强制重新构建")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logger = init_console_logger()

    target = resolve_target()
    store = build_store(target)
    try:
        store.ping()
    except Exception as exc:
        if target == "s3":
            raise SystemExit("S3 连接失败,请检查凭证与端点配置: %s" % exc)
        raise SystemExit("无法准备 dist 目录: %s" % exc)

    prefix = resolve_prefix(target, store.bucket, store.endpoint)
    types = load_types()
    logger.info("发布目标: %s", target)
    logger.info("URL 前缀: %s", prefix)
    logger.info("提取类型: %s", {k: v for k, v in types.items() if v})

    apk_path, release_version, game_version = resolve_apk(args, logger, store)
    if apk_path is None:
        return 0
    if args.version:
        # 只覆盖用于选 typetree 的游戏版本号;写回存储的发布版本号保持 TapTap 原值,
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
    logger.info("版本状态已写入 %s", store.describe(VERSION_KEY))
    store.report(logger)
    return 0


if __name__ == "__main__":
    sys.exit(main())
