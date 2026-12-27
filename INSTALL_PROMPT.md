# 安装与接入清单

[English](INSTALL_PROMPT.en.md) · [返回 README](README.md) · [上游剪映套件](https://github.com/Monica-423/jianying-editing-suite)

按以下步骤完成 `yuanbao-cutaway` 与上游 [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) 的部署检查，使口播配画与 Windows 剪映专业版 `11.9 / 12.1.0.15067` 草稿生成完整跑通。

## 1. 环境检查

1. 确认本机已安装 Python 3.11+、带 `libx264` 和 `subtitles` 滤镜的 `ffmpeg`、`ffprobe` 与 `git`。
2. 仅检查环境变量 `TENCENTCLOUD_WSA_APIKEY` 是否已配置（不要输出或记录具体密钥）。
3. 检查 `$HOME/jianying-editing-suite`（或环境变量 `JIANYING_EDITING_SUITE_HOME` / `JY_ASC_RUNTIME`）是否已部署 [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) 并通过 `doctor` 检查。若尚未部署，先按上游仓库的 `INSTALL_PROMPT.md` 安装。

## 2. 安装依赖与离线自检

```bash
git clone https://github.com/yuxuan6426/yuanbao-cutaway.git
cd yuanbao-cutaway
python -m pip install -r requirements.txt
python -m unittest -v
python cutaway.py example.srt out-dry --shots shots.json --dry-run
```

确认 16 项单元测试全部通过，且 `--dry-run` 返回退出码 `0`、输出 `plan_schema_version: 2` 且覆盖率不超过 `55%`。

## 3. 挂载技能并实跑

将根目录 `SKILL.md` 挂载到当前 Agent 的技能目录，再对实际视频与字幕运行：

```bash
python cutaway.py talk.srt out-talk \
  --video talk.mp4 \
  --shots shots.json \
  --jianying-suite "$HOME/jianying-editing-suite" \
  --draft-name "我的口播配画"
```

- 默认产出 `preview.mp4`、`sources.json`、`search.json`、`plan.json`、`stage/` 校验草稿与 `draft-receipt.json`。
- 如需直接登记到本机剪映首页，先确认剪映已保存并退出，再追加 `--register`。
- 如仅需导出预览视频和 `plan.json`、暂不调剪映套件，可追加 `--skip-draft`。
