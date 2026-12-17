<p align="center">
  <img src="assets/icon.png" width="88" alt="KeyFall">
</p>
<h1 align="center">KeyFall</h1>
<p align="center">把钢琴谱做成跟随原曲演奏的 88 键瀑布流视频。</p>
<p align="center">
  <a href="https://github.com/Liaochuanheng/KeyFall/releases/download/v1.0.0/KeyFall-v1.0.0-windows-x64.zip"><strong>下载 Windows x64 便携版</strong></a> ·
  <a href="https://github.com/Liaochuanheng/KeyFall/releases">版本记录</a> ·
  <a href="docs/zh-CN/usage.md">使用指南</a> ·
  <a href="https://github.com/Liaochuanheng/KeyFall/issues">反馈问题</a> ·
  <a href="README.en.md">English</a>
</p>

![KeyFall 节奏对齐界面，展示《Idol》的钢琴瀑布流、原曲音轨和分段校准设置](docs/studio.png)

KeyFall 是一款开源的 Windows 钢琴视频制作工具。你可以从几页五线谱图片开始，在钢琴卷帘里修正音符，配上自己的演奏录音，再导出 MP4。已有 MIDI 或 MusicXML 的话，可以跳过识谱，直接开始编辑。

## 第一次使用

1. 在 [Releases](https://github.com/Liaochuanheng/KeyFall/releases/latest) 下载 **`KeyFall-v1.0.0-windows-x64.zip`**。完整解压后运行 `KeyFall-v1.0.0\keyfall.exe`，保留同目录的 `_internal` 文件夹。
2. 按 **空格** 试听内置示例，按 **F11** 全屏预览。想试试编辑，可以按 **Ctrl+O** 打开 `examples` 里的《欢乐颂》。
3. 准备使用原曲或导出 MP4 时，安装包含 libx264 和 AAC 的 [FFmpeg](https://ffmpeg.org/download.html)，将 `ffmpeg.exe` 所在目录加入 PATH，再重新启动 KeyFall。

便携版内含钢琴音色库和 uv，无需单独安装 Python。首次识别图片时会联网下载 homr 运行环境和模型。仅打开 MIDI 或 MusicXML 并试听合成钢琴，无需下载识谱模型。

## 从乐谱到视频

| 页面 | 可以做什么 |
| --- | --- |
| 编辑 | 拖入多页 PNG、JPG 或 JPEG，按文件名中的数字排序。点击原图标记定位音符，拖动调整音高、起拍和时值，右键切换左右手。也支持 `.mid`、`.midi`、`.xml`、`.musicxml` 和 `.mxl`。 |
| 对齐 | 核对谱面 BPM，从音频或视频读取原曲，自动匹配钢琴起音。可切换合成钢琴、原曲或混音，逐段试听。 |
| 外观 | 分别设置左右手颜色、下落时间、触键辉光和键名。选择内置星空、纯色、图片或循环视频作为背景。 |
| 预览 | 在 88 键键盘上查看落键位置，使用 0.25× 至 2× 变速和 A–B 循环检查难点。 |
| 导出 | 输出 MIDI、MusicXML 或 H.264 / AAC 视频。MP4 支持 720p、1080p、1440p 和 4K，可选 30 或 60 fps。 |

按 **Ctrl+S** 保存 `.keyfall` 工程，之后可以继续调整音符、校准点和外观。工程通过路径引用原图、原曲和背景，换电脑时请一并复制素材并保持相对位置。分享成片只需发送 MP4。

## 怎样让落键跟上原曲

先检查「对齐」页里的四分音符 BPM。图片上没有读到速度时，程序暂按 120 BPM 计算。导入同一编曲的录音，点击「自动对齐原曲」，再切换到「原曲 + 钢琴」，听一下开头、中段和结尾的重音。

- **从头到尾都差一点**，调整「原曲起点」。正值跳过录音片头，负值在开头补静音，每格可以微调 10 毫秒。
- **前面合拍，后面逐渐错开**，暂停后选中对应音符，在「分段校准」填入它在原始录音中的秒数，写入校准点。
- **只有某个小节不对**，打开「编辑 → 校验」，对照原图检查弱起、连音、休止和反复。自动对齐能调整时间，漏识别的音符仍需手动补上。

面对不同编曲、移调或重复段落，自动匹配可能出错。建议先用 A–B 循环检查这些段落，再导出整曲。更多操作见[使用指南](docs/zh-CN/usage.md)。

## UI 设计致谢

KeyFall 的部分 UI 设计借鉴了 [YunX-Desktop](https://github.com/tidain/YunX-Desktop) 的侧栏导航和深色界面。感谢原作者的分享。由于我暂时未能联系上原作者，如果您是 YunX-Desktop 的作者，欢迎通过 [KeyFall Issues](https://github.com/Liaochuanheng/KeyFall/issues) 联系我。

## 开发与构建

使用 Python 3.12 或更高版本。在仓库根目录打开 PowerShell，执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,gui]" py7zr
.\.venv\Scripts\python.exe tools/fetch_soundfont.py
.\.venv\Scripts\python.exe -m keyfall.app
```

从源码识别图片还需要 [uv](https://docs.astral.sh/uv/)。打包 Windows 便携版、选择完整版音色库和运行测试的步骤见[构建指南](docs/zh-CN/build.md)和[贡献指南](CONTRIBUTING.md)。

<details>
<summary>可选的视觉模型复核</summary>

在左下角菜单选择「校验 → 用本机模型复核可疑处」。启用后，程序会把可疑位置附近的谱图发送给你配置的 OpenAI 兼容服务。模型只给出建议，是否修改由你决定。

| 环境变量 | 用途 |
| --- | --- |
| `KEYFALL_AI_BASE_URL` | 服务地址，默认为 `http://localhost:11434/v1` |
| `KEYFALL_AI_MODEL` | 已部署的视觉模型名称 |
| `KEYFALL_AI_KEY` | 服务需要鉴权时使用的密钥 |

</details>

## 支持开发

如果 KeyFall 帮到了你，欢迎在 [Issues](https://github.com/Liaochuanheng/KeyFall/issues) 分享建议，也可以扫码支持开发。

<img src="docs/sponsor.jpg" alt="赞赏码" width="270">

## 许可

本项目以 [Apache-2.0](LICENSE) 授权。

### 第三方组件

发布版本会通过独立进程或动态链接使用以下组件，它们各自保留自己的许可：

| 组件 | 许可 | 用途 |
|---|---|---|
| [homr](https://github.com/liebharc/homr) | AGPL-3.0（附许可例外） | 光学乐谱识别 |
| homr 模型权重 | CC BY-SA 4.0 | 光学乐谱识别 |
| [uv](https://docs.astral.sh/uv/) | MIT / Apache-2.0 | 拉起 homr 的工具，随 exe 一起分发 |
| [music21](https://github.com/cuthbertLab/music21) | BSD-3-Clause | MusicXML 读写 |
| [mido](https://github.com/mido/mido) | MIT | MIDI 读写 |
| [PySide6](https://doc.qt.io/qtforpython/) | LGPL-3.0 / GPL-3.0 | 界面 |
| [Upright Piano KW](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html) | CC0 1.0 | 默认钢琴音色库 |
| ffmpeg | LGPL / GPL（视构建而定） | 视频编码 |

本项目不修改、不内嵌 homr 的源代码，只通过调用使用它。界面「帮助 → 关于」里会显示：

> Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0
>
> homr model weights by the homr contributors, https://github.com/liebharc/homr,
> licensed under CC BY-SA 4.0
