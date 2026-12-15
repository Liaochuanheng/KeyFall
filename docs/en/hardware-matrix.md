# Hardware support matrix

This page answers one question: **what kind of machine can run KeyFall, and how does it behave
on each tier?**

> **The timing columns are empty.** Every feature exists now, but it has only been spot-checked a
> few times on the reference development machine, which is not enough to fill a table. Once
> `tools/bench.py` exists and has run on a real machine, this table gets filled in.

## Specification tiers

The "recommended settings" column is a design target that guides the degradation strategy.
It is not implemented yet.

| Tier | CPU | RAM | GPU | Export | Preview |
|---|---|---|---|---|---|
| Minimum | 4 cores | 8 GB | none | 720p30 | 960x540 |
| Entry | 4 cores / 8 threads | 16 GB | none | 1080p30 | 1280x720 |
| Recommended | 6-8 cores | 16 GB | none | 1080p60 | 1920x1080 |
| High | 8+ cores | 32 GB | optional (speeds up OMR) | 1080p60, parallel rendering | 1920x1080 |

**A GPU is not required.** Falling-note rendering runs on the CPU (QPainter, frame by frame) and
video encoding is done by ffmpeg; neither depends on a GPU. A discrete GPU only helps OMR
inference, and only optionally.

## Resource profile per feature

| Feature | Bottleneck | Notes |
|---|---|---|
| OMR recognition | CPU (GPU optional) | homr is ONNX inference and runs on CPU alone; weights are about 175 MB, peak memory still to be measured |
| Music-theory validation | CPU, milliseconds | Pure rule evaluation |
| LLM re-check | The machine hosting the model | With a local model the compute is the bottleneck, with a cloud model the network is; the client only crops and sends HTTP requests |
| Piano roll editing | CPU / RAM | Scales linearly with note count |
| Real-time preview | Single-threaded rendering + audio synthesis | Drop the preview resolution if the frame rate is too low |
| Video export | CPU core count | Rendering can be parallelised across frame ranges; encoding is multi-threaded in ffmpeg |

## To be measured

The following are unknown and will be filled in once measured:

- Peak memory for CPU / CUDA inference
- OMR time per page of sheet music (measured properly, CPU and CUDA separately)
- 1080p30 export time (per minute of audio)
- Actual preview frame rate at 1920x1080

## Reference development machine

| Item | Spec |
|---|---|
| CPU | Intel Core i7-13650HX (14 cores / 20 threads) |
| RAM | 23.7 GB |
| GPU | NVIDIA RTX 4060 Laptop |
| OS | Windows 11 |
| Tier | High |

## Spot checks on the reference development machine

These numbers were each measured once on the reference development machine. They give an order of
magnitude, not a benchmark:

| Item | Number | Conditions |
|---|---|---|
| homr model weights | about 175 MB, 6 files | downloaded by uvx on the first recognition run |
| OMR recognition of one page | about 17 s | `homr[cpu]`, CPU inference, models already downloaded |
| Re-check of one suspicious spot | 7.5–15.9 s | Ollama + qwen3.8:27b, thinking output switched off |
| Re-check of one suspicious spot (thinking on) | about 95 s | same, at the model's default thinking level |
