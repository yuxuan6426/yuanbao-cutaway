# Cutaway Setup & Integration Checklist (For AI Agents)

[中文清单](INSTALL_PROMPT.md) · [Back to README](README.en.md) · [Upstream Jianying Suite](https://github.com/Monica-423/jianying-editing-suite)

This guide walks an AI Agent through installing **Cutaway** together with its required upstream **[Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite)** so the full workflow runs cleanly through Windows Jianying Pro `11.9` and `12.1.0.15067`.

## 1. Preflight Checks

1. Verify Python 3.11+, `ffmpeg` (`libx264` + `subtitles` filter), `ffprobe`, and `git`.
2. Check presence (never print value) of `TENCENTCLOUD_WSA_APIKEY`.
3. Verify upstream **[Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite)** (`>= v0.1.4`) at `$HOME/jianying-editing-suite` (or `JIANYING_EDITING_SUITE_HOME` / `JY_ASC_RUNTIME`). If missing, deploy it first via its `INSTALL_PROMPT.en.md` and confirm native `doctor` reports `ready`.

## 2. Install & Run Offline Self-Checks

```sh
git clone https://github.com/yuxuan6426/yuanbao-cutaway.git
cd yuanbao-cutaway
python -m pip install -r requirements.txt
python -m unittest -v
python cutaway.py example.srt out-dry --shots shots.json --dry-run
```

Confirm all 16 unit tests pass and `--dry-run` outputs valid JSON with `plan_schema_version: 2` and `coverage_percent <= 55.0`.

## 3. Mount Agent Skill & Run End-to-End

Mount `SKILL.md` into your Agent host skills directory, then execute live runs against a fresh output directory:

```sh
python cutaway.py talk.srt out-talk \
  --video talk.mp4 \
  --shots shots.json \
  --jianying-suite "$HOME/jianying-editing-suite" \
  --draft-name "My Cutaway"
```

Pass `--register` (with Jianying Pro closed) to register the validated draft onto the local Jianying Pro home screen. Report unit test status, dry-run output, API key presence, upstream suite readiness, and draft validation status separately.
