# Contributing

[中文](CONTRIBUTING.md) | English

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS / Linux
pip install -e ".[dev,gui]"      # with the GUI dependency, so the GUI tests are not skipped
```

## Required before opening a pull request

```bash
ruff check .
ruff format --check .
pytest
```

All three must pass. Line length is capped at 100; import order is handled by ruff's isort rules.

## Tests

New or changed behaviour needs a test. The score model and the IO layer are the foundation of the
whole project — regressions there propagate all the way to the editor, playback and rendering —
so put tests in the matching module under `tests/`.

## Commit messages

Use Conventional Commits, for example:

```
feat(editor): drag to change note duration
fix(io): correct duration after merging tied notes from MusicXML
docs: add the memory floor to the hardware matrix
```

## Documentation

The project targets a global community, so documentation is bilingual. If you change one side,
change the other:

- `README.md` ↔ `README.en.md`
- `CONTRIBUTING.md` ↔ `CONTRIBUTING.en.md`
- `docs/zh-CN/` ↔ `docs/en/`

## Licence

By contributing you agree that your contribution is licensed under [Apache-2.0](LICENSE).

## Third-party code

**Do not copy homr's source into this repository, and do not modify it.** This project is
Apache-2.0, and that only works because homr's licence exception allows independent modules that
merely *call* it to be licensed under terms of our choice. The moment we vendor or modify its
code, the exception stops applying and the whole project is forced to become AGPL-3.0.

Depend on it as a subprocess:

```bash
uvx --python 3.12 --from 'homr[cpu]' homr <image>
```
