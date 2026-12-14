"""读取 APK 元数据(包名、versionName、versionCode)并识别游戏版本。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/apkmeta.py 与
src/common.py 的 detect_version(GPL-3.0)。

版本号优先取 APK 内 ``AndroidManifest.xml`` 的 ``versionName``——这是 typetree
按版本查找的依据;读取失败时才回退到文件名中的 ``x.y.z``。
"""
import os
import re
import xml.etree.ElementTree as ET

_ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class ManifestParseError(Exception):
    """APK 元数据读取失败。"""


def _extract_version_code(manifest_xml):
    try:
        root = ET.fromstring(manifest_xml)
    except ET.ParseError:
        return None
    return root.get(_ANDROID_NS + "versionCode")


def read_manifest(apk_path):
    """读取 APK 的 AndroidManifest 信息,返回 package/version_name/version_code。"""
    try:
        from apkutils import APK
    except ImportError as exc:
        raise ManifestParseError("缺少依赖 apkutils,请先 pip install apkutils: %s" % exc)
    try:
        apk = APK.from_file(apk_path)
    except Exception as exc:
        raise ManifestParseError("打开 APK 失败: %s" % exc)
    try:
        # 先 get_manifest() 触发 AXML 解析,之后 package_name/version_name 才可用
        manifest_xml = apk.get_manifest()
        package = apk.package_name
        version_name = apk.version_name
    except Exception as exc:
        raise ManifestParseError("解析 AndroidManifest 失败: %s" % exc)
    finally:
        try:
            apk.close()
        except Exception:
            pass
    if not package and not version_name:
        raise ManifestParseError("未能从 APK 读取包信息")
    return {
        "package": package,
        "version_name": version_name,
        "version_code": _extract_version_code(manifest_xml),
    }


def detect_version(apk_path, override=None):
    """识别游戏版本号:override > APK 内 versionName > 文件名中的 x.y(.z)。"""
    if override:
        return override
    try:
        version = (read_manifest(apk_path).get("version_name") or "").strip()
        if version:
            return version
    except ManifestParseError:
        pass
    match = re.search(r"\d+(?:\.\d+)+", os.path.basename(apk_path))
    if match:
        return match.group(0)
    raise SystemExit(
        "无法从 APK %r 识别版本号,请使用 --version 指定" % os.path.basename(apk_path)
    )
