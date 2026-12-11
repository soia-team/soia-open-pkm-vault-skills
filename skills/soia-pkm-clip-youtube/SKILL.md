---
name: soia-pkm-clip-youtube
description: 基于 yt-dlp 的 YouTube 频道与单条视频归档技能：支持整频道秒同步、政治类内容自动禁采禁统计门禁、字幕优先零大文件直采、无字幕纯音频降级转写，并生成 Obsidian 骨架笔记、00_专辑总览与 .base 视图。触发：「同步油管频道」「抓这个 YouTube 博主」「归档这个 YouTube 视频」「下载油管字幕」
dependencies:
  optional:
    - soia-pkm-transcribe-media
    - soia-pkm-profile-creator
    - soia-pkm-maintain-vault-health
version: 1.0.0
created_at: 2026-12-11 19:10:00
updated_at: 2026-12-11 19:10:00
created_by: gemini-4-neon
updated_by: gemini-4-neon
---

# soia-pkm-clip-youtube

面向本地 Obsidian 知识库的 **YouTube 频道与单视频结构化采集技能**。与 `soia-pkm-clip-wechat-channels` 保持完全一致的分工与目录契约：
- **本技能负责**：YouTube 频道目录同步（`20_视频馆/YouTube/<博主名>/` 骨架笔记、`00_专辑总览.md`、`<博主名>.base`）、**政治类内容禁采禁统计门禁**、官方/自动字幕秒扒直写 `## 原始逐字稿`、以及无字幕时的纯音频降级拉取；
- **下游分工**：本地音频高精度转写与四件套精修交给 `soia-pkm-transcribe-media`，多维量化与人物画像交给 `soia-pkm-profile-creator`。

## 内容合规红线（默认强开启）

- **严禁采集与统计任何政治相关内容**：`sync-channel`、`clip-video`、`download-batch` 默认开启 `political_filter`，命中政治敏感/政论/选举/政党/地缘政治/领导人等关键词的视频将被直接跳过——**不建骨架笔记、不计入总览与统计、不下载字幕或音频**。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 一键摸清一个 YouTube 博主发过哪些视频 | 运行 `yt_channels_ctl.py sync-channel` 秒拉频道目录，自动剔除政治类内容后落盘骨架笔记、总览与 `.base` | `20_视频馆/YouTube/<博主名>/00_专辑总览.md` 与按年月归类的可筛选骨架库 |
| 零大文件快速拿到带时间戳逐字稿 | 优先通过 `yt-dlp` 秒扒官方/自动字幕（`.vtt`），去重清洗后直接写入 `## 原始逐字稿` | 几秒内成稿、零 GB 级视频堆积 |
| 遇到无字幕视频也能补齐逐字稿 | 自动降级只拉纯音频（`m4a`/`mp3`），交给 `soia-pkm-transcribe-media` 走本地高精度 `Qwen3-ASR` 转写后即删音频 | 同样得到完整逐字稿，磁盘零残留 |

### 客户如何使用

- 「帮我同步这个 YouTube 频道的非政治类视频目录，生成总览和 `.base` 视图。」
- 「帮我归档这个 YouTube 视频，优先直接拉字幕写成逐字稿。」

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-clip-youtube`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

- **强依赖**：`yt-dlp`（macOS: `brew install yt-dlp`）、Python `3.10+`。
- **可选依赖**：`ffmpeg` / `ffprobe` 与本地 `omlx`（仅在视频无字幕、需降级纯音频本地转写时使用）。

### 私密信息与中间数据

- 严禁采集、统计或存储任何政治相关内容；临时字幕文件在系统临时目录中处理完毕即自动清理；纯音频下载目录默认位于 `~/Downloads/soia-pkm-clip-youtube/`（不进入 Obsidian vault）。

### 日志与完成回执

每次同步或单期归档后返回结构化 JSON 回执，包含：博主名、新建笔记数、跳过的政治条目数、字幕/纯音频模式、逐字稿字数及生成文件路径。

## 核心命令

```bash
# 1. 环境体检
python3 scripts/yt_channels_ctl.py doctor

# 2. 同步整频道目录（自动过滤政治相关内容，不统计、不建档）
python3 scripts/yt_channels_ctl.py sync-channel \
  --url "https://www.youtube.com/channel/<CHANNEL_ID>" \
  --vault "<OBSIDIAN_VAULT>" --videos-dir "40_图书视频馆/20_视频馆"

# 3. 单条视频归档（字幕优先，无字幕降级纯音频）
python3 scripts/yt_channels_ctl.py clip-video \
  --url "https://www.youtube.com/watch?v=<VIDEO_ID>" \
  --vault "<OBSIDIAN_VAULT>" --videos-dir "40_图书视频馆/20_视频馆"

# 4. 按批拉取未归档视频字幕/纯音频（默认 5 条/批）
python3 scripts/yt_channels_ctl.py download-batch \
  --author "<博主名>" --vault "<OBSIDIAN_VAULT>" --videos-dir "40_图书视频馆/20_视频馆" --batch-size 5
```

## 验证

- **离线单测**：`python3 -m unittest tests/test_clip_youtube.py` 校验政治内容禁采禁统计过滤、VTT 字幕清洗去重、骨架笔记与 `.base` 视图生成。
