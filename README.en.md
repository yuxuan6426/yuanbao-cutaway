# yuanbao-cutaway

[中文](README.md) · [Live Demo](https://yuxuan6426.github.io/yuanbao-cutaway/) · [Skill Entry](SKILL.md) · [Setup Checklist](INSTALL_PROMPT.en.md) · [Upstream Jianying Suite](https://github.com/Monica-423/jianying-editing-suite)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cover-en-dark.svg">
  <img src="docs/assets/cover-en-light.svg" width="100%" alt="yuanbao-cutaway · Automated B-Roll for Spoken Video">
</picture>

## Find Public-Domain Cutaways for Spoken Video and Build Editable Jianying Drafts

Sourcing B-roll for educational or science talking-head videos usually means searching frame by frame, checking licenses, cropping to 16:9, muting clips, and aligning timestamps by hand. `yuanbao-cutaway` reads a spoken video and UTF-8 SRT transcript, queries Tencent Yuanbao SearchPro on Wikimedia Commons, verifies `Public domain` or `CC0` metadata with SHA-256 deduplication, renders an audio-synced `preview.mp4` and standard `plan.json`, and hands off to [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) to create and validate editable 3-track drafts for Windows Jianying Pro `11.9 / 12.1.0.15067`.

**Try the live demo first**: open the [interactive page](https://yuxuan6426.github.io/yuanbao-cutaway/) to watch the 29-second *Planetary Portraits* demo, inspect each NASA source link, or load your own `.srt` locally in the browser to export `shots.json`.

<details><summary>Expand one-sentence AI Agent prompt and local commands</summary>

> Clone `https://github.com/yuxuan6426/yuanbao-cutaway.git` into a permanent local directory and read `INSTALL_PROMPT.en.md` and `SKILL.md`. Verify whether upstream `https://github.com/Monica-423/jianying-editing-suite` (supporting Jianying Pro 12.1.0.15067) is deployed, install `requirements.txt`, run `python -m unittest -v` and `--dry-run`, check only whether `TENCENTCLOUD_WSA_APIKEY` is set (never print it), and report status.

```bash
git clone https://github.com/yuxuan6426/yuanbao-cutaway.git
cd yuanbao-cutaway
python -m pip install -r requirements.txt
python -m unittest -v
python cutaway.py example.srt out-dry --shots shots.json --dry-run
```

</details>

## Operating Loop

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-en-dark.svg">
  <img src="docs/assets/workflow-en-light.svg" width="100%" alt="yuanbao-cutaway four-stage operating loop">
</picture>

1. **Cue selection & offline dry-run**: Map concrete subtitle cues to 2–6 English visual keywords in `shots.json` via the browser editor or `SKILL.md`. Run `--dry-run` to check timing slots and coverage without calling SearchPro.
2. **SearchPro retrieval & license check**: Restrict queries to `commons.wikimedia.org`, rank by filename/passage token overlap, verify `Public domain` / `CC0` (`<= 65 MB`) directly via Wikimedia Commons API, and deduplicate by SHA-256.
3. **Pacing rules & preview render**: Hold the first `3.0s` on the main track, delay cut-ins by `0.15s`, cap each cut to `2–5s` with `>= 1.5s` gaps and `<= 55%` total coverage, mute B-roll automatically, and render 720p `preview.mp4`.
4. **Native Jianying draft via upstream suite**: Write a `schema_version: 2` `plan.json` and call [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) to create and validate the draft for Jianying Pro `11.9 / 12.1.0.15067` (add `--register` when Jianying is closed to register on the home screen).

## Local Usage

Requires Python 3.11+, `ffmpeg` (`libx264` + `subtitles`), `ffprobe`, deployed [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite), and `TENCENTCLOUD_WSA_APIKEY`:

```bash
python cutaway.py talk.srt out-talk \
  --video talk.mp4 \
  --shots shots.json \
  --jianying-suite "$HOME/jianying-editing-suite" \
  --draft-name "Planetary Portraits"
```

Append `--register` (with Jianying closed) to add the draft to the Jianying home screen, or `--skip-draft` to output `preview.mp4`, `sources.json`, and `plan.json` only.

## Files & Ecosystem

- **cutaway.py / search.py / test_cutaway.py** · Core CLI, Wikimedia admission, and 16 offline unit tests.
- **SKILL.md / INSTALL_PROMPT.en.md** · Agent skill instructions and step-by-step setup guide.
- **docs/** · [Static demo & local browser SRT editor](https://yuxuan6426.github.io/yuanbao-cutaway/).
- **Upstream dependency** · [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) ([product page](https://monica-423.github.io/jianying-editing-suite/)).

## License

Code is released under the [MIT License](LICENSE). Demo media are verified `Public domain` NASA archives listed in [docs/sources.json](docs/sources.json). Built by [Yuxuan Miao](https://www.yuxuan.wiki/).
