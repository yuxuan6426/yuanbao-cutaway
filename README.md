# yuanbao-cutaway

[English](README.en.md) · [在线演示](https://yuxuan6426.github.io/yuanbao-cutaway/) · [技能入口](SKILL.md) · [安装清单](INSTALL_PROMPT.md) · [上游剪映套件](https://github.com/Monica-423/jianying-editing-suite)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cover-zh-dark.svg">
  <img src="docs/assets/cover-zh-light.svg" width="100%" alt="yuanbao-cutaway · 给口播视频自动找画面">
</picture>

## 给口播视频自动找画面，直接生成可编辑的剪映草稿

做科普或教学口播视频时，给关键句子找配图、查版权、裁 16:9 画面、对齐时间点以及关掉视频原声非常耗时间。`yuanbao-cutaway` 读取口播视频和 UTF-8 SRT 字幕，调用腾讯元宝 SearchPro 在 Wikimedia Commons 中找公开素材，回原站核对 Public domain 或 CC0 许可并按 SHA-256 去重，输出带声预览视频与标准 `plan.json`，再交由上游 [jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) 生成可在 Windows 剪映专业版 11.9 / 12.1.0.15067 打开的三轨草稿。

**先看在线演示与 29 秒示例**：打开 [在线展示页](https://yuxuan6426.github.io/yuanbao-cutaway/) 可观看《行星肖像》29 秒带声实片、点击时间轴核对每段 NASA 原件出处，也可直接在浏览器本地打开自己的 `.srt` 文件选镜并导出 `shots.json`。

<details><summary>展开一句话 AI Agent 接入提示词与本机命令</summary>

> 请将 `https://github.com/yuxuan6426/yuanbao-cutaway.git` 克隆到本机固定目录，阅读 `INSTALL_PROMPT.md` 和 `SKILL.md`。同时检查上游剪映剪辑套件 `https://github.com/Monica-423/jianying-editing-suite` 是否已部署就绪（支持剪映专业版 12.1.0.15067）；安装 `requirements.txt` 后运行 `python -m unittest -v` 和 `--dry-run` 预演，只检查环境变量 `TENCENTCLOUD_WSA_APIKEY` 是否存在（不要输出密钥），完成后汇报当前状态。

```bash
git clone https://github.com/yuxuan6426/yuanbao-cutaway.git
cd yuanbao-cutaway
python -m pip install -r requirements.txt
python -m unittest -v
python cutaway.py example.srt out-dry --shots shots.json --dry-run
```

</details>

## 运行机制

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-zh-dark.svg">
  <img src="docs/assets/workflow-zh-light.svg" width="100%" alt="yuanbao-cutaway 从字幕选镜到剪映草稿的四步流程">
</picture>

1. **字幕选镜与离线预演**：在网页本地编辑器或 Agent 中为需要配画的句子写下 2–6 个英文关键词，生成 `shots.json`。运行 `--dry-run` 可在不消耗搜索额度的情况下提前检查每段切镜时间窗和总覆盖比例。
2. **元宝搜索与许可核验**：调用腾讯元宝 SearchPro 时限定 `commons.wikimedia.org`，按英文关键词与文件名匹配度排序；逐条访问 Wikimedia Commons 元数据接口，只放行 `Public domain` 或 `CC0` 且不超过 `65 MB` 的文件，下载后按字节数和 SHA-256 去重。
3. **节拍排版与预览合成**：默认前 `3.0` 秒留给原口播画面，入点延后 `0.15` 秒避免抢话，单段补画长 `2–5` 秒，相邻至少间隔 `1.5` 秒，总覆盖率不超过 `55%`。所有补画统一转为静音 1280×720 30fps，同时输出带声音和字幕的 `preview.mp4`。
4. **交由剪映套件生成三轨草稿**：程序输出 `schema_version: 2` 的标准 `plan.json`，直接调用上游 [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite) 完成剪映专业版 `11.9 / 12.1.0.15067` 原生草稿构建与读回校验；在剪映退出的前提下，加 `--register` 可直接登记到本机剪映首页。

## 示例对照：《行星肖像》29 秒实片

仓库内置完整的 29 秒示例（豆包 Seed TTS 2.0 旁白，字幕与出处见 [docs/example.srt](docs/example.srt) 与 [docs/sources.json](docs/sources.json)）：

| 镜头 | 时间 | 检索词 (`shots.json`) | 命中文件 | 许可与署名 |
| --- | --- | --- | --- | --- |
| 01 火星峡谷 | `2.60s – 8.30s` | `Mars Viking` | `PlanetMars-VallesMarineris-VikingOrbiter-1980.jpg` | Public domain · NASA/USGS |
| 02 木星与双卫星 | `9.50s – 16.90s` | `Voyager 1 Jupiter Io Europa` | `Voyager 1 Jupiter Io Europa.jpg` | Public domain · NASA/JPL |
| 03 土星闪电 | `18.40s – 24.70s` | `Saturn Cassini` | `Lightning Flashing on Saturn 444362main pia12576 mov.ogv` | Public domain · NASA/JPL-Caltech/SSI |

对比初版 [neon.json](neon.json) 和修订版 [shots.json](shots.json)：旁白说到「旅行者一号镜头里的木星，身边还有两颗卫星」时，初版搜 `Voyager 1 Jupiter moons` 命中的木星视频里看不清卫星；把笼统词换成 `Voyager 1 Jupiter Io Europa` 后，一次命中木卫一与木卫二同框的原图。

## 本地运行与常用参数

需要 Python 3.11+、带 `libx264` 和 `subtitles` 滤镜的 `ffmpeg`、`ffprobe`，并提前部署 [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite)（默认路径 `$HOME/jianying-editing-suite`，也可用 `--jianying-suite` 或环境变量 `JIANYING_EDITING_SUITE_HOME` 指定）。在腾讯云开通[元宝搜索 SearchPro](https://cloud.tencent.com/document/product/1806/130615) 后，将密钥写入环境变量 `TENCENTCLOUD_WSA_APIKEY`：

```bash
python cutaway.py talk.srt out-talk \
  --video talk.mp4 \
  --shots shots.json \
  --jianying-suite "$HOME/jianying-editing-suite" \
  --draft-name "行星肖像"
```

- 追加 `--register`（需先保存并退出剪映）：将校验通过的草稿直接登记到剪映首页。
- 追加 `--skip-draft`：只输出 `preview.mp4`、`sources.json` 和 `plan.json`，暂不调用剪映套件。
- 每次输出产生 `preview.mp4`、`plan.json`、`sources.json`、`search.json`、`manifest.json` 以及上游套件返回的 `stage/` 与 `draft-receipt.json`。

## 核心文件与配套生态

- **cutaway.py / search.py / test_cutaway.py** · 主程序、检索核验与 16 项离线单元测试  
  负责 SRT 校验、节拍规划、SearchPro 查询、Commons 许可核验、FFmpeg 预览渲染、`plan.json` 输出及上游剪映套件调用。
- **SKILL.md / INSTALL_PROMPT.md** · Agent 技能定义与分步安装清单  
  指导 AI Agent 读取字幕、提炼英文检索词、执行离线检查并串联上游剪映套件。
- **docs/** · [在线演示与本地 SRT 选镜页](https://yuxuan6426.github.io/yuanbao-cutaway/)  
  单文件纯静态页，支持在浏览器本地解析 `.srt`、实时计算覆盖比例并导出 `shots.json`。
- **上游依赖仓库** · [Monica-423/jianying-editing-suite](https://github.com/Monica-423/jianying-editing-suite)（[产品说明页](https://monica-423.github.io/jianying-editing-suite/)）  
  提供 Windows 剪映专业版 `11.9 / 12.1.0.15067` 原生草稿构建、读回校验与首页登记能力。

## 许可协议

代码基于 [MIT License](LICENSE) 开源；示例中的 NASA 图像与视频均经 Wikimedia Commons 核验为 `Public domain`，详见 [docs/sources.json](docs/sources.json)。作者：[缪雨轩](https://www.yuxuan.wiki/)。
