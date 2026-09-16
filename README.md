# PhiUpdate

> 基于 GitHub Actions 的 `Phigros` 自动解包谱面库生成项目 <br> 每周自动检查更新、下载 APK、解包并发布谱面库到 `dist` 分支 <br> 本工具仅用于学习交流，请勿用于商业用途

## 工作流程

- 仓库内置 `.github/workflows/update.yml`，每周一 02:00 (UTC) 自动执行（也可手动触发 `workflow_dispatch`）。
- 复用 [7aGiven/PhigrosExtract](https://github.com/7aGiven/PhigrosExtract) 的 `taptap.py` 逻辑从 TapTap 获取 Phigros 最新版本号与 APK 下载地址。
- 与源码分支下的 `version.txt` 比较版本号；仅当落后时才下载 APK 并重新解包。
- **增量解包**：workflow 先把上一次的 `dist` 分支拉取到 `dist-cache/` 作为缓存，并利用源码分支上的 `extract.manifest.json`（每个谱面资源对应的 bundle 哈希表）判断资源是否变化——未变化的 bundle 直接复制缓存产物、跳过 Unity 解码；只有真正变化的资源才重新解包。
- 解包产物全部写入本地 `dist/` 目录，随后：
  - `dist/` 内容（`chapters/` + `assets/`）发布到 **`dist` 分支**（目录内容干净，仅含最终产物；git 按内容去重，未变化文件不会重复上传）。改动多时（>300 个文件，如首次上传、大版本更新）自动**分块提交+推送**（先 `chapters`，`assets` 按 50 首曲子一批），每次推送只传输新增对象，避免单次超大推送导致 `HTTP 500`/断连；
  - 新版本号回写 `version.txt`、新清单回写 `extract.manifest.json` 并推回源码分支，供下一次 workflow 读取。

## 目录结构

源码分支（本仓库）：

```dir
.
├── .github/workflows/update.yml   // 每周自动构建
├── phigros/
│   ├── taptap.py                  // TapTap 版本号与下载地址
│   ├── unpack.py                  // APK 解包 -> dist/assets/phigros
│   └── build.py                   // 生成 dist/chapters/phigros.json
├── main.py                        // 编排：版本检查 -> 下载 -> 解包 -> 生成谱面库
├── config.ini                     // 本地默认提取项（CI 中以仓库变量覆盖）
├── typetree.json                  // 用于解析 GameInformation 的类型树
├── version.txt                    // 上次处理的游戏版本号
├── extract.manifest.json          // 增量解包用 bundle 哈希清单（CI 生成并提交）
└── requirements.txt
```

`dist` 分支（发布内容）：

```dir
├── chapters/
│   └── phigros.json               // 谱面库，格式同 https://ptc.realtvop.top/pt_songs.json
├── index.html                     // 空占位页，便于静态托管
└── assets/
        └── phigros/
            └── {ID}/
                ├── illustration.png   // 图片等资源
                ├── music.ogg          // 音乐（FSB5 封装的原声先解码再转码为 Ogg Vorbis）
                └── chart/
                    ├── EZ.json        // EZ, HD, IN, AT, Legacy……
                    └── ...
```

> 音乐说明：Phigros 新版本（3.x）的音效资源把 Vorbis 数据封装在 FMOD `FSB5` 容器里，无法直接作为 `.ogg` 文件播放。处理方式如下：
>
> 1. 若原始字节流已经是 `OggS`/`RIFF`/`ftyp(MP4)`，则原样保留扩展名（`.ogg`/`.wav`/`.m4a`）。
> 2. 否则（FSB5 容器），通过 [`fsb5`](https://pypi.org/project/fsb5/) 库**无损重建**原始 Ogg Vorbis 流（无需重编码，0.08s 级别完成）。
> 3. 若 `fsb5` 的系统依赖（`libvorbis`/`libogg`）不可用，自动降级为 Unity 内置 FMOD 解码 → `ffmpeg` 重编码（有损，仍生成 `.ogg`）。
>
> CI 环境已安装 `libvorbis-dev`/`libogg-dev`，走路径 2。Windows 本地若希望无损提取，需将 `libogg.dll` 与 `libvorbis.dll`（可从 [`fsb5` 或 7aGiven/Phigros_Resource 仓库获取](https://github.com/7aGiven/Phigros_Resource)）放置于项目根目录；未放置则走路径 3，效果等价。

## 配置（仓库变量 Variables）

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `URL_PREFIX` | 谱面库 URL 前缀（协议、域名等，**结尾不加 `/`**），如 `https://user.github.io/PhiUpdate` | 自动取 `https://{owner}.github.io/{repo}` |
| `EXTRACT_CHART` | 是否提取谱面 | `true` |
| `EXTRACT_ILLUSTRATION` | 是否提取曲绘 | `true` |
| `EXTRACT_ILLUSTRATION_BLUR` | 是否提取模糊曲绘 | `false` |
| `EXTRACT_ILLUSTRATION_LOWRES` | 是否提取低清曲绘 | `false` |
| `EXTRACT_MUSIC` | 是否提取音乐 | `true` |

可选机密（Secrets）：

| 机密 | 说明 |
| --- | --- |
| `PUSH_TOKEN` | 若需自定义推送凭据（默认使用内置 `GITHUB_TOKEN` 即可） |

## phigros.json 说明

- 曲子 ID：`r{原曲ID的md5}`，原曲 ID 即游戏内的 `songsId`。3.x 起 `songsId` 为“歌曲名.作者.0”风格的字符串（如 `BreakThroughTheBarrier.lixound.0`），其 `r{md5(songsId)}` 生成 `r4732…`；旧版本为数字 ID。目录即 `{songsId}`，天然与谱面库 ID 对应。
- 谱面 ID：`曲ID + 难度字母`，如 `r3a4f…EZ`。
- URL 由前缀 + 分支内实际路径自动拼接：
  - `{URL_PREFIX}/assets/phigros/{ID}/chart/{难度}.json`
  - `{URL_PREFIX}/assets/phigros/{ID}/music.{ext}`
  - `{URL_PREFIX}/assets/phigros/{ID}/illustration.png`

## 本地使用

```bash
pip install -r requirements.txt
# 使用本地 APK（跳过版本检查与下载）：
py main.py path/to/app.apk
# 或直接从 TapTap 检查并下载最新版：
py main.py
```