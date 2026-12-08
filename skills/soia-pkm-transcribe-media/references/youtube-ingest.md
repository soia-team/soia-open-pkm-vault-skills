# YouTube 单条视频采集、官方字幕直入与本地转写指南

当需要归档 YouTube 公开视频（含 `youtu.be/<id>` 与 `youtube.com/watch?v=<id>`）时，统一复用本技能的视频馆目录规范（`<videos-dir>/YouTube/<博主>/<YYYY>/<MM>/`），优先利用创作者上传的官方字幕作为零误差文本真源，无官方字幕时无缝回落到本地 `Qwen3-ASR` 转写。

## 1. 标准采集流程（使用官方 `yt-dlp[default]`）

1. **清理跟踪参数**：落盘与元数据只保留规范链接 `https://www.youtube.com/watch?v=<video_id>`（剥离 `?si=...` 等分享追踪参数）。
2. **依赖**：通过 `uvx --from "yt-dlp[default]" yt-dlp`（内含官方 `yt-dlp-ejs` 解析组件）配合本机 `node` / `deno` 运行时（`--js-runtimes node`）与 `ffmpeg` 即可运行，无需全局安装。
3. **身份校验与授权边界**：
   - 先做只读公开元数据探测；若目标站点返回防机器人登录提示（`Sign in to confirm you're not a bot`），**必须立即停止并向用户说明**，严禁自行绕过校验或静默读取浏览器 Cookie。
   - 仅在用户明确授权使用其本机已登录浏览器会话（如 Chrome / Safari）后，方可附加 `--cookies-from-browser <browser>` 执行当次抓取；Cookie 仅限当次进程内存使用，**严禁落盘、打印或写入日志与 vault**。
   - 也可由用户在本地自行下载视频或导出凭据文件后，直接交由 `media_pipeline.py transcribe` 接管。

```bash
# 仅在获得用户明确授权时附加 --cookies-from-browser <browser>
uvx --from "yt-dlp[default]" yt-dlp \
  --cookies-from-browser chrome \
  --js-runtimes node \
  -f "bv*[ext=mp4][height<=1080]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b" \
  --merge-output-format mp4 \
  --write-subs --sub-langs "zh,zh-Hans,zh-CN" --sub-format "srt/vtt/best" \
  --no-warnings \
  -o "$HOME/Downloads/soia-pkm-transcribe-media/YouTube/<博主>/<YYYY-MM-DD>-<标题>.%(ext)s" \
  "https://www.youtube.com/watch?v=<video_id>"
```

## 2. 文本真源选择策略

- **优先官方人工字幕**：若视频自带创作者上传的简体中文字幕（`zh.srt` / `zh-Hans.vtt`，非机翻自动字幕），直接按每分钟聚合带 `[mm:ss]` 时间戳写入原始笔记的 `## 原始逐字稿`（保留零同音错词的高精度文本真源），同时仍保留本地 MP4、抽取 16kHz MP3 并记录 SHA-256。
- **无官方字幕回落本地 ASR**：自动将下载的 MP4 交给 `python3 scripts/media_pipeline.py transcribe --media <mp4> --platform YouTube --author "<博主>" ...` 走本地 `Qwen3-ASR` 分段转写。

## 3. 交付三件套

按用户需求可在 `<videos-dir>/YouTube/<博主>/<YYYY>/<MM>/` 产出完整三件套并互链：
- 原始对话稿：`<YYYY>/<MM>/<YYYY-MM-DD>-YouTube-<标题>.md`（冻结真源）
- 图文深度整理版：`<YYYY>/<MM>/深度整理/<YYYY-MM-DD>-YouTube-<标题>-深度整理.md`
- 可选二次配音定稿：`<YYYY>/<MM>/深度整理/<YYYY-MM-DD>-YouTube-<标题>-配音稿.md`（见 [voiceover-script.template.md](../assets/voiceover-script.template.md)）
