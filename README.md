# PhiUpdate

> 基于 GitHub Actions 的 `Phigros` 自动解包谱面库生成项目
> 每周自动检查更新、下载 APK、解包,并把谱面库与全部资源发布到 **S3 兼容对象存储**
> 本工具仅用于学习交流，请勿用于商业用途

提取逻辑基于 [YFY0109/Phigros-Resource-Extractor](https://github.com/YFY0109/Phigros-Resource-Extractor)
(GPL-3.0,衍生自 7aGiven/Phigros_Resource)重写,已兼容 Phigros 3.x 与 4.x。

## 工作流程

- 仓库内置 `.github/workflows/update.yml`,每周一 02:00 (UTC) 自动执行(也可手动触发 `workflow_dispatch`)。
- 复用 [7aGiven/PhigrosExtract](https://github.com/7aGiven/PhigrosExtract) 的 `taptap.py` 逻辑从 TapTap 获取 Phigros 最新版本号与 APK 下载地址。
- **版本状态存放在 S3 的 `version.txt` 对象里**(源码分支不再有回写提交):TapTap 最新版与它比对,仅当落后时才下载 APK 并重新解包;手动触发时 `FORCE_UPDATE` 强制重建。
- 真实游戏版本号从 APK 内 `AndroidManifest.xml` 的 `versionName` 读取,仅用于选择对应版本的 typetree;写回 S3 的是 TapTap 的发布版本号,保证「比对值」与「写入值」同源,不会出现版本号来回跳变导致的重复构建。
- **产物不落盘**:解包得到的谱面、音乐、曲绘在生成的同时直接上传 S3;上传前先列出桶内已有对象,`md5` 一致的对象自动跳过,因此每周只传输真正变化的文件。
- 构建**全部成功后**才回写 `version.txt`;中途失败不写,下次运行自动重试。

> **首次构建**:桶是空的、S3 上没有 `version.txt` 时读到空版本号,比对结果自然是「需要更新」,会直接构建,无需手动干预。
> 只有在「`version.txt` 存在但资源被清空」这种异常情况下才需要强制重建:
> 手动触发一次 `workflow_dispatch`,或本地 `python main.py --force`。

## 目录结构

源码分支(本仓库):

```dir
.
├── .github/workflows/update.yml   # 每周自动构建
├── main.py                        # 编排:版本检查 -> 下载 -> 解包 -> 生成谱面库 -> 上传
├── config.ini                     # 本地默认提取项(CI 中以仓库变量覆盖)
├── typetree/                      # 按游戏版本存放的 Unity typetree
│   ├── default.json               #   当前游戏版本(4.x)
│   ├── 3.20.0.json                #   3.20.0 及同代版本
│   ├── index.json                 #   版本映射(结构相同的版本共用一份)
│   └── README.md                  #   游戏更新后如何重新生成
├── phigros/
│   ├── taptap.py                  # TapTap 版本号与下载地址
│   ├── apkmeta.py                 # 读取 APK versionName、识别游戏版本
│   ├── typetree.py                # 按版本查找 typetree
│   ├── gameinfo.py                # 解析 GameInformation -> 曲目元数据
│   ├── catalog.py                 # 解析 Addressables catalog -> 资产清单
│   ├── keys.py                    # 资产 key 归类(纯逻辑,便于测试)
│   ├── extract.py                 # 提取资源并上传 S3
│   ├── audio.py                   # 音乐容器识别与解码(FSB5 降级链)
│   ├── build.py                   # 生成 chapters/phigros.json 并上传
│   ├── s3.py                      # S3 上传封装(内容去重、Content-Type)
│   ├── native_libs.py             # fsb5 所需 libogg/libvorbis 跨平台查找
│   ├── log.py                     # 日志初始化
│   └── common.py                  # 提取开关、曲目 ID 归一化
├── requirements.txt
└── tests/                         # 单元测试(无需 APK)
```

> 版本状态(`version.txt`)不在仓库里,而是 S3 上的一个对象,见下节。

## S3 对象布局

桶内 key 布局(可用 `S3_PREFIX` 统一加前缀):

```dir
├── version.txt                    # 上次处理的发布版本号(构建成功后才回写)
├── chapters/
│   └── phigros.json               # 谱面库,格式同 https://ptc.realtvop.top/pt_songs.json
├── charts/
│   └── {曲ID}/
│       ├── EZ.json                # EZ / HD / IN / AT / Legacy / SP ...
│       └── ...
├── music/
│   └── {曲ID}.ogg                 # FSB5 容器无损重建为 Ogg Vorbis
├── illustrations/
│   └── {曲ID}.png                 # 原图(config.ini 默认关闭)
├── illustrationsLowRes/
│   └── {曲ID}.png                 # 低清曲绘(默认开启,phigros.json 默认指向它)
├── illustrationsBlur/
│   └── {曲ID}.png                 # 模糊曲绘(默认关闭)
└── avatars/
    └── {头像ID}.png               # 头像(默认关闭)
```

> 曲ID 为游戏内 `songsId` 去掉末尾 `.0`;第九章谢幕曲的四难度差分曲绘带难度后缀,
> 如 `illustrationsLowRes/{曲ID}_EZ.png`。

### 音乐说明

Phigros 新版本的音效资源把 Vorbis 数据封装在 FMOD `FSB5` 容器里,无法直接作为 `.ogg` 播放。处理顺序:

1. 若原始字节流已是 `OggS`/`RIFF`/`ftyp(MP4)`,则原样保留扩展名(`.ogg`/`.wav`/`.m4a`)。
2. 否则(FSB5 容器),通过 [`fsb5`](https://pypi.org/project/fsb5/) 库**无损重建**原始 Ogg Vorbis 流(无需重编码)。
3. 若 `fsb5` 的系统依赖(`libvorbis`/`libogg`)不可用或重建失败,自动降级为 Unity 内置 FMOD 解码 → `ffmpeg` 重编码(有损,仍生成 `.ogg`);连 `ffmpeg` 也没有时输出 `.wav`。

CI 环境已安装 `libvorbis-dev`/`libogg-dev`/`ffmpeg`,走路径 2。本地缺库时的安装方式见 `phigros/native_libs.py` 的提示。

## 配置

### 仓库变量 Variables

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `URL_PREFIX` | 谱面库 URL 前缀(协议、域名等,**结尾不加 `/`**) | 自定义端点下取 `{S3_ENDPOINT}/{S3_BUCKET}` |
| `S3_PREFIX` | 对象 key 前缀,多套产物共用一个桶时使用 | 空 |
| `EXTRACT_CHART` | 是否提取谱面 | `true` |
| `EXTRACT_ILLUSTRATION` | 是否提取原图曲绘 | `false` |
| `EXTRACT_ILLUSTRATION_BLUR` | 是否提取模糊曲绘 | `false` |
| `EXTRACT_ILLUSTRATION_LOWRES` | 是否提取低清曲绘 | `true` |
| `EXTRACT_MUSIC` | 是否提取音乐 | `true` |
| `EXTRACT_AVATAR` | 是否提取头像 | `false` |

未设置的变量会回退到仓库根目录 `config.ini` 的 `[TYPES]`。

### 仓库机密 Secrets

| 机密 | 说明 |
| --- | --- |
| `S3_ENDPOINT` | 自定义 S3 兼容端点(AWS 可留空) |
| `S3_REGION` | 区域,默认 `us-east-1` |
| `S3_BUCKET` | 桶名(**必填**) |
| `S3_ACCESS_KEY_ID` | AccessKey(**必填**) |
| `S3_SECRET_ACCESS_KEY` | SecretKey(**必填**) |

桶需允许该账号 `s3:ListBucket` 与 `s3:PutObject`。自定义端点默认走 path-style,
如需 virtual-host 可设环境变量 `S3_PATH_STYLE=false`。

## phigros.json 说明

- 曲子 ID:`r{md5(曲ID)}`,曲ID 即去掉 `.0` 的 `songsId`。
- 谱面 ID:曲ID + 难度序号 + 难度字母,如 `r3a4f…0EZ`。
- **只输出本次真正上传成功的资源**:某个难度未提取到时不会出现在 `charts` 里,
  因此不会产出 404;没有任何谱面的曲目会整条跳过。
- 信息表未登记定数的难度(SP / Legacy 等)只要提取到了也照样入库,`difficulty` 给 `"?"`、`charter` 给空串;定数原样保留(如 `16.0`)。
- `illustration` 按 *原图 → 低清 → 模糊* 的顺序取第一个可用的;同变体下整图优先于差分图。
- `song` / `illustration` 未提取时为空字符串。

## 本地使用

```bash
pip install -r requirements.txt

# 需要 S3 配置(本地调试可写到 shell 里,不要提交)
export S3_BUCKET=your-bucket
export S3_ENDPOINT=https://s3.example.com
export S3_ACCESS_KEY_ID=...
export S3_SECRET_ACCESS_KEY=...
export URL_PREFIX=https://cdn.example.com

# 使用本地 APK(跳过版本检查与下载):
python main.py path/to/app.apk
# 或直接从 TapTap 检查并下载最新版:
python main.py
# 版本未落后时也强制重建:
python main.py --force

# 单元测试(不需要 APK 也不需要 S3)
python -m pytest
```

> 版本比对读的是 S3 上的 `version.txt`,所以本地运行与 CI **共享同一份状态**:
> 本地构建成功后,CI 的定时任务会认为已是最新而跳过(反之亦然)。

## typetree 维护

游戏更新后若报 `解析 GameInformation 失败` 或 `ValueError: Can't read ... bytes`,
说明 typetree 与游戏版本不匹配,需要重新生成并放入 `typetree/`,详见
[`typetree/README.md`](typetree/README.md)。

## 许可证

[GPL-3.0](LICENSE)(提取逻辑衍生自 YFY0109/Phigros-Resource-Extractor 与
7aGiven/Phigros_Resource,二者均为 GPL-3.0)。
