# 贡献指南

中文 | [English](CONTRIBUTING.en.md)

## 环境

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS / Linux
pip install -e ".[dev,gui]"      # 带上界面依赖，界面相关的测试才不会跳过
```

## 提交前必跑

```bash
ruff check .
ruff format --check .
pytest
```

三样都要通过。行宽上限 100，导入顺序由 ruff 的 isort 规则管。

## 测试

新增或修改行为必须带测试。乐谱模型和 IO 层是整个项目的地基，
这里的回归会一路传导到编辑器、播放和渲染，所以测试优先写在 `tests/` 下对应的模块里。

## 提交信息

用 Conventional Commits，例如：

```
feat(editor): 支持拖拽修改音符时值
fix(io): 修正 MusicXML 连音线合并后时值算错
docs: 补充硬件矩阵的内存下限
```

## 文档

面向全球社区，所以文档是中英双语。改动一处记得同步另一处：

- `README.md` ↔ `README.en.md`
- `CONTRIBUTING.md` ↔ `CONTRIBUTING.en.md`
- `docs/zh-CN/` ↔ `docs/en/`

## 许可

提交贡献即表示你同意按 [Apache-2.0](LICENSE) 授权你的贡献。

## 第三方代码

**不要把 homr 的源码复制进本仓库，也不要修改它。** 本项目以 Apache-2.0 授权，
之所以能这样做，是因为 homr 的许可例外允许「仅通过调用使用它的独立模块」按自选条款授权。
一旦内嵌或修改它的代码，这个例外就不再适用，整个项目会被迫变成 AGPL-3.0。

依赖它的方式是子进程调用：

```bash
uvx --python 3.12 --from 'homr[cpu]' homr <图片路径>
```
