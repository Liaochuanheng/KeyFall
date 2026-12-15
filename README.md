<p align="center"><img src="assets/icon.png" alt="KeyFall 图标" width="120"></p>

# KeyFall

把琴谱图片变成 Synthesia 风格的瀑布流视频。

> **状态：早期开发（Pre-Alpha）。** 目前完成了乐谱数据模型、MIDI / MusicXML 双向导入导出、
> 钢琴卷帘编辑器、播放引擎（变速、A–B 选段循环、钢琴音合成）、播放条、
> 瀑布流渲染与 MP4 导出（画面与琴声合流）、谱图识别和原图联动，以及乐理校验和本机模型复核。
> 大模型复核已经连真实的本地模型（Ollama + qwen3.8:27b）跑通过，
> 也能用 PyInstaller 打成 Windows 单文件夹 exe。路线图见下文。

中文 | [English](README.en.md)

## 这是什么

KeyFall 导入一张五线谱钢琴谱的图片，识别成可编辑的乐谱，然后渲染成「音符从上方落下、落在底部钢琴键盘上」的
瀑布流视频。你可以在软件里实时预览（变速、选段循环），也可以导出成 MP4。

识别结果一定会出错，所以手动编辑不是补丁，而是核心功能：识别出的音符直接落在钢琴卷帘里，
拖一拖就能改音高、时值和左右手。

## 计划中的功能

- 导入五线谱钢琴谱图片（双行谱表、左右手多声部）
- 专用 OMR 引擎出初稿 + 视觉大模型复核可疑区域 + 人工编辑兜底
- 钢琴卷帘编辑器：增删改、撤销重做、批量改手
- 实时预览：变速、A-B 选段循环
- 导出横屏 1080p 瀑布流视频（MP4，画面与合成的钢琴音一起封装）
- 导入导出 MIDI 与 MusicXML

## 路线图

| 阶段 | 内容 | 状态 |
|---|---|---|
| M0 | 仓库骨架、CI、许可、文档 | 已完成 |
| M1 | 乐谱数据模型 + MIDI / MusicXML 双向导入导出 | 已完成 |
| M2 | 钢琴卷帘编辑器 | 已完成 |
| M3 | 播放引擎：变速、选段循环、实时预览、钢琴音合成 | 已完成 |
| M4 | 瀑布流渲染 + 导出 MP4（画面与琴声合流） | 已完成 |
| M5 | 接入 OMR + 原图联动高亮 | 已完成 |
| M6 | 乐理校验 + 大模型复核 | 已完成 |
| M7 | 打包 exe、双语文档、示例谱例 | 已完成 |

## 架构

```
gui/        PySide6 界面：左原图（标出识别出的音符）+ 右卷帘/瀑布流 + 底部播放条
 ├ editor/  卷帘编辑器
 ├ render/  瀑布流绘制，预览和导出共用同一份代码
 ├ playback/时间轴、变速、A-B 选段循环、音频播放
 ├ audio/   SoundFont 解析 + 采样器 + 乐谱合成，零外部二进制依赖
 ├ ai/      视觉大模型复核（OpenAI 兼容接口）
 ├ validate/乐理校验：小节时值闭合、声部冲突、音域、时值组合
 ├ omr/     识别层：可替换接口 + homr 适配器 + 原图坐标回填
 ├ io/      MusicXML / MIDI 导入导出
 └ model/   乐谱数据模型
```

内部模型刻意保持扁平：一个音符列表，加上推导小节网格所需的元数据。
MusicXML / MIDI 的嵌套结构（Part / Staff / Measure / Voice）只出现在 `io/` 层。

## 识别谱图

菜单「文件 → 打开谱图…」，选一张 JPG 或 PNG，或者把图片直接拖进窗口。识别在后台跑，可以随时取消：

1. 自带的 `uvx` 拉起 homr（从源码运行要先装 [uv](https://docs.astral.sh/uv/)）。首次运行会下载 Python 3.12、
   onnxruntime 和模型权重，体积不小，要等一会儿；
2. 识别结果落进钢琴卷帘，原图上同时标出每个音符的大致位置（右手蓝、左手绿）；
3. 在卷帘里选中音符，原图会滚到对应位置并加白圈；在原图上点标记，卷帘里对应的音符被选中；
4. 认错的音符直接在卷帘里拖拽修改，或者用「打开 MusicXML…」导入自己修过的谱子。

原图上按 Ctrl + 滚轮缩放。识别结果只写到临时目录，不往放图片的文件夹里丢文件。

## 校验与复核

每次载入或改动乐谱都会跑一遍乐理校验，结果列在底部「校验」面板里，原图上对应的音符会套一圈橙色：

| 规则 | 级别 | 说明 |
|---|---|---|
| 音域 | 错误 | 音高跑出 88 键 |
| 声部冲突 | 错误 | 同一只手、同一个音高，两个音符重叠 |
| 小节时值 | 警告 | 某只手在某个小节里有缺口 |
| 时值组合 | 警告 | 起点或时值不在十六分音符网格上，可能是三连音或识别错 |

点一条问题，卷帘会选中对应的音符，原图会滚过去。

菜单「校验 → 用本机模型复核可疑处」会把每条问题连同原图上的一块局部送给本机的视觉模型
（Ollama / vLLM 这类 OpenAI 兼容接口），模型只给判断和建议，不会自动改谱——改不改由你决定。
地址、模型名、密钥用环境变量配，密钥不写进仓库：

```bash
export KEYFALL_AI_BASE_URL=http://localhost:11434/v1   # 默认值
export KEYFALL_AI_MODEL=qwen3.8:27b                      # 默认值
export KEYFALL_AI_KEY=...                               # 本机服务一般用不上
```

复核走的是标准库 `urllib`，不引入额外依赖。请求默认带 `reasoning_effort: none`，让模型直接给结论、
不先输出一段思考：在只装得下一部分显存的 27B 模型上，单条复核从一分半降到十秒左右。
后端不认这个字段（回 400 / 422）时会自动去掉再试一次。

模型的判断只当线索：它看得见谱面，但报出来的时值数字经常不准，同一个和弦里的两个音也可能拿到相反的结论。

## 开发环境

需要 Python 3.12 或更高。

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -e ".[dev,gui]"      # 界面依赖也要装上，才能运行 KeyFall
pytest
```

钢琴音色库体积大，不进仓库，首次运行前用脚本取回（CC0 素材，约 9 MiB）：

```bash
python tools/fetch_soundfont.py          # 默认小体积版
python tools/fetch_soundfont.py --full   # 立体声 + 双力度层，约 55 MiB
```

音频合成不依赖任何外部二进制：`audio/` 自己解析 SoundFont 2 并用 numpy 重采样，
所以 exe 里不用塞 FluidSynth 的 DLL。换音色库只需要换一个 `.sf2` 文件。

导出 MP4 需要 ffmpeg（带 libx264 与 AAC 的任意构建），装好后加入 PATH 即可；
帧直接从内存写进 ffmpeg，不落盘。预览和导出共用 `render/` 里的同一份绘制代码。

OMR 引擎 [homr](https://github.com/liebharc/homr) 只支持 Python 3.11 / 3.12，
因此不在我们的依赖里，而是通过独立子进程调用（需要另行安装 [uv](https://docs.astral.sh/uv/)）。
界面里打开谱图时会自动跑下面这条命令，不用手动执行：

```bash
uvx --python 3.12 --from 'homr[cpu]' homr <图片路径>
```

## 示例谱例

仓库里带两份可以直接打开的谱子，够用来试编辑、变速和导出：

| 文件 | 内容 |
|---|---|
| `examples/demo.musicxml`、`examples/demo.mid` | 内置演示谱：右手音阶，左手分解和弦 |
| `examples/ode-to-joy.musicxml`、`examples/ode-to-joy.mid` | 《欢乐颂》主题（贝多芬，1824，公有领域）；左手是随手配的根音加五度，不是原谱 |

两份都由 `python tools/make_examples.py` 生成。

## 文档

- [使用指南](docs/zh-CN/usage.md)
- [构建与打包](docs/zh-CN/build.md)
- [硬件适配矩阵](docs/zh-CN/hardware-matrix.md)
- [贡献指南](CONTRIBUTING.md)

## 支持开发

如果 KeyFall 帮到了你，可以扫码赞赏。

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
