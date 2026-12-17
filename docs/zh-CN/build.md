# 构建与打包

本文讲怎么从源码打出 Windows 上的 `keyfall.exe`。日常使用见 [使用指南](usage.md)。

## 环境

需要 Python 3.12 或更高。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev,gui,packaging]"
```

三个可选依赖组：`gui` 是 PySide6，`dev` 是 pytest 和 ruff，`packaging` 是 PyInstaller。

## 取回音色库和 uv

音色库和 uv 体积大，不进仓库，打包前先取回：

```bash
python tools/fetch_soundfont.py          # 小体积版，约 9 MiB
python tools/fetch_soundfont.py --full   # 立体声 + 双力度层，约 55 MiB
python tools/fetch_uv.py                 # 识别谱图用的 uv，约 33 MiB
```

`keyfall.spec` 会挑 `assets/soundfonts/` 里体积最小的那个打进包；一个都没有时打包直接报错退出。
两个版本都在时想带完整版，打包前设 `KEYFALL_FULL_SOUNDFONT=1`。
`assets/uv/` 里缺 `uv.exe` 或 `uvx.exe` 时同样报错退出。

## 打包

```bash
python -m PyInstaller keyfall.spec
```

产物是单文件夹版：

```
dist/keyfall/keyfall.exe     入口，窗口程序，不带控制台
dist/keyfall/_internal/      Python 运行时、Qt、numpy、music21、音色库、uv、图标
```

整个 `dist/keyfall/` 目录要一起分发，不能只拷 exe。资源路径由 `keyfall/resources.py` 统一处理：
源码运行时在仓库根目录下，打包后在 `sys._MEIPASS/assets`。窗口图标取自 `assets/icon.png`，
exe 图标取自 `assets/icon.ico`。

## 体积

当前约 231 MB，主要由 Qt 和 numpy 构成：

| 组件 | 体积 | 说明 |
|---|---|---|
| PySide6 | 116 MB | Qt 运行库、插件和 FFmpeg 后端；其中 `opengl32sw.dll`（软件渲染兜底）约 20 MB |
| uv | 33 MB | `uv.exe` 加 `uvx.exe` 外壳，识别谱图时拉起 homr |
| numpy | 27 MB | 含 OpenBLAS |
| OpenSSL | 13 MB | 两份 libcrypto 运行库 |
| 音色库 | 9 MB | |
| Python 运行时 | 8 MB | `python314.dll` 和 `base_library.zip` |
| Pillow | 5 MB | |

`keyfall.spec` 的 `excludes` 去掉了三样运行时不用的东西：`tkinter`、`matplotlib`
（music21 的可选依赖，只在画图时用到）和 `PIL._avif`（我们不读不写 AVIF）。

## 运行时还需要什么

打包只解决 KeyFall 自己。exe 跑起来之后：

| 功能 | 还需要 | 说明 |
|---|---|---|
| 识别谱图 | 首次要联网 | exe 不内嵌 homr，但自带 uv，调用 `uvx --python 3.12 --from 'homr[cpu]' homr`；首次会下载 Python 3.12、onnxruntime 和约 175 MB 的模型权重 |
| 导出 MP4 | ffmpeg 在 PATH 里 | 带 libx264 与 AAC 的任意构建 |
| 模型复核 | OpenAI 兼容的模型服务 | 环境变量见 [使用指南](usage.md) |
| 播放 | 无 | 音色库在包里，合成用 numpy，不依赖外部二进制 |

uv 的缓存被清掉或版本变了之后，homr 的运行环境会重建，模型要重新下载一遍。

## 验证

双击 `dist/keyfall/keyfall.exe`，窗口标题应为 `KeyFall`，预览页显示内置演示谱。原曲音轨和视频导出均需 FFmpeg。
再依次试：打开 `examples/ode-to-joy.musicxml`、播放、导出 MP4。
识别谱图第一次跑要下载模型，等的时间会长一些。

## CI

`.github/workflows/ci.yml` 只跑 `ruff check`、`ruff format --check` 和 `pytest`
（Ubuntu / Windows / macOS × Python 3.12 / 3.14），不打包。打包在发布前本地做。
