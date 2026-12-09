---
name: soia-pkm-transcribe-media
description: 本地音视频转写、线上模型终审精修（图文并茂深度整理）并归档至 Obsidian 视频库与 NAS。触发：「转写这个视频」「音视频转文稿」「整理成图文深度稿」「转储视频到 NAS」
dependencies:
  optional:
    - soia-pkm-transform-article-visual
    - soia-pkm-transform-article-notebooklm
    - soia-pkm-maintain-vault-health
version: 1.4.0
created_at: 2026-12-08 14:40:00
updated_at: 2026-12-09 08:35:00
created_by: gemini-4-hydrogen
updated_by: gemini-4-hydrogen
---

# soia-pkm-transcribe-media

通用本地音视频知识化底座（适用于微信视频号、YouTube、B站、抖音、播客与本地录屏）：用**本地 `ffmpeg` + OpenAI 兼容 ASR（默认 SoiaDeck `omlx`）**零外部 token 成本产出带时间戳的原始逐字稿明细，再由**当前线上强模型终审校勘并精修为图文并茂的深度整理稿**，最后同步写入 Obsidian 视频馆与可选 NAS 归档。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 检查或拉起本地转写引擎（SoiaDeck `omlx`） | 检测 `ffmpeg`、`omlx` 端口与已加载 ASR/LLM 模型，空闲休眠时自动唤醒 | JSON 体检表（含 `checked_at`、模型清单与就绪状态） |
| 把长视频/音频转为原始逐字稿明细 | `ffmpeg` 抽 16kHz 单声道 MP3 + 静音感知分段 + JSONL 断点续传转写 + 本地粗纲（可选） | 带时间戳的原始逐字稿 Markdown 笔记 + 本地 MP4/MP3 索引 |
| 由线上强模型终审并整理成图文并茂深度稿 | 逐段核查 ASR 同音错词与本地粗纲偏差、去口水化成文、补扩展阅读与行动清单、渲染 2–3 张高清信息图并视觉验收 | 独立的 `-深度整理.md` 笔记（双链回原始逐字稿，原始原音一字不改） |
| 将本地大体积 MP4/MP3 转储至 NAS / 共享盘 | 计算 SHA-256 校验后复制至 `--archive-to` 目录并回填 `archive_storage_path`（默认保留本地副本） | 校验清单与已回填的笔记 frontmatter |

### 客户如何使用

- 「先帮我检查本地 `omlx` 转写服务是否就绪（`doctor` / `ensure-omlx`）」
- 「把这个本地视频转写成逐字稿并整理成图文并茂深度稿：`<video-path>`」
- 「把已转写的视频同步归档到共享盘：`--archive-to <nas-mount-path>`」

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-transcribe-media`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

| 依赖 | 类型 | 说明与缺失处理 |
|---|---|---|
| `ffmpeg` / `ffprobe` | 强依赖 | 抽音与静音分段；缺失时停止并提示用户按平台文档安装 |
| OpenAI 兼容 ASR 服务（默认 SoiaDeck `omlx`） | 强依赖 | 默认监听 `http://127.0.0.1:21005/v1`；空闲休眠时可经 `ensure-omlx` 唤醒，缺失时停止并指引查看 [references/omlx-runtime.md](references/omlx-runtime.md) |
| Playwright + 本地 Chrome/Chromium（或 `soia-pkm-transform-article-visual`） | 可选增强 | 用于渲染高清中文信息图；缺失时可降级为纯文本 + Mermaid/表格并在回执中明写 |
| `soia-pkm-maintain-vault-health` | 可选增强 | 写入 vault 后刷新全库地图与 Base 索引 |

配置优先级：`CLI 参数` > `环境变量` > `$SOIA_PKM_TRANSCRIBE_MEDIA_CONFIG_FILE`（兼容 `ENV_FILE`） > `~/.config/soia-skills/soia-pkm-transcribe-media/config.yml`（模板见 [assets/config.example.yml](assets/config.example.yml)） > 通用安全兜底（`Videos/`）。

### 私密信息与中间数据

- 本地 ASR/LLM 默认仅连 `127.0.0.1` 回环地址，不上传音视频原文件至第三方云端。若使用自定义端点凭据，仅从进程环境变量读取，绝不写入 `config.yml`、日志或 vault 笔记。
- 中间产物按仓库 `DATA_STORAGE_SPEC.md` 分类：断点续传 JSONL 放系统状态/缓存目录（可安全清理）；临时分段音频放 OS 临时目录并在结束后清理；MP4/MP3 本体留在本机媒体工作目录或 NAS，**严禁放入 git/vault 仓库**。

### 日志与完成回执

先落盘并验证再回执：明确汇报 `checked_at`、媒体 SHA-256、ASR 耗时与字数、线上模型发现的错词/偏差条数、深度整理稿与配图路径（含像素尺寸与视觉检查结果）、原始逐字稿冻结声明（`## 我的看法` 留空）、NAS 转储校验结果及尚未验证项。

## 核心工作流（四段式：本地降本 + 线上精修）

### 第 0 段：本地运行时自检与唤醒（跨 Agent 自举）

任何新会话或新宿主接入时，先跑体检与自动唤醒，不靠口头记忆猜端口或进程状态（详见 [references/omlx-runtime.md](references/omlx-runtime.md)）：

```bash
python3 scripts/media_pipeline.py doctor --json
python3 scripts/media_pipeline.py ensure-omlx --json
```

### 第 1 段：本地抽音、静音分段 ASR 与可选粗纲

```bash
# 已有骨架笔记（推荐，自动读取 media_local_path 与全部元数据并原地回填）：
python3 scripts/media_pipeline.py transcribe --note <skeleton-note.md>

# 或独立媒体文件直接入库（需线上精修时一般不加 --with-local-draft 省显存）：
python3 scripts/media_pipeline.py transcribe \
  --media <path-to-media> \
  --title "<video-title>" \
  --platform "<platform>" \
  --author "<creator>" \
  --published-at "<YYYY-MM-DD HH:MM>" \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>" \
  [--with-local-draft]
```

- 自动完成：`ffprobe` 时长探测 → 抽取 16kHz 单声道 MP3（与原视频同目录保留）→ `silencedetect` 静音感知切块（~60s/块）→ 调用 `/v1/audio/transcriptions` 逐块转写（自动折叠嘈杂音频触发的 ≥5 次解码器重复幻觉循环并记录 `asr_repetition_collapsed`）并落 JSONL 断点 → 可选调用本地 LLM 产初版粗纲 → 写入原始明细笔记（含 `> [!source]-`、`## 摘要`、`## 核心观点与时间轴`、`## 原始逐字稿`、`## 我的看法` 留空、`## 关联`）并补齐专辑 `.base`。

### 第 2 段：线上强模型终审校勘与图文并茂深度整理

**本地转写与粗纲只是初稿，正式交付必须由当前线上强模型执行精修**（完整清单与版式规范见 [references/editorial-curation.md](references/editorial-curation.md)）：

1. **逐段终审**：通读完整 `## 原始逐字稿`，核查专有名词、地名、金融/专业术语同音错词，以及本地粗纲是否存在语义反转、数据遗漏或未披露的商业引流边界。
2. **保护原音明细**：**绝不篡改原始笔记中的 `## 原始逐字稿` 正文**；仅修正粗纲中的明确语义错误，并在原始笔记中追加折叠的 `## 线上模型校勘表` 与 `curated_note` 双链。
3. **产出高保真深度整理稿与可选二次配音稿（落盘 `<YYYY>/<MM>/深度整理/`）**：写前按每 10 分钟切片做全篇议题覆盘，高保真完整保留原文主要论证、逐城/逐县细节、数据、案例与比喻（去口水不砍干货、绝不过度概括）；精修稿写入 `<博主目录>/<YYYY>/<MM>/深度整理/`（配图路径 `../../../_配图/<slug>/...`），硬底线守牢——**不露制作流程/ASR/模型名/时间戳口水话**、**扩展阅读与原话明确区分**、**`## 我的看法` 永远留空**。若用户需要二次配音/提词/TTS，同步在同目录产出纯净无符号干扰的 `-配音稿.md`（见 [assets/voiceover-script.template.md](assets/voiceover-script.template.md)）并回填 `voiceover_script` 双链；YouTube 链接采集与官方字幕直入见 [references/youtube-ingest.md](references/youtube-ingest.md)。
4. **按需配图与轻量门禁验收**：长内容推荐配 1 张全篇思维导图 + 1–3 张高价值信息图（克制画图，不每表必画）；可直接套用内置默认渲染器 `scripts/render_curated_visuals.py`（支持 `mindmap` / `overview` / `data_board` / `roadmap`，其中 `roadmap.tiers` 支持 `tone: danger|warn|info|success` 精准控制色阶与勾选/叉号图标），也可按题材自由设计版式或经用户授权调用 `soia-pkm-transform-article-notebooklm` / `soia-pkm-transform-article-visual`。落盘前跑一次 `lint-curated` 核对硬底线：

```bash
# 可选：快速套用默认视觉渲染器（不强制唯一画风）
python3 scripts/render_curated_visuals.py --spec <spec.json> --out-dir <album-dir>/_配图/<slug>
# 必跑：仅拦截过程口水话、图放错章节、代写观点等硬伤，样式建议仅作 warnings
python3 scripts/media_pipeline.py lint-curated --note <curated-note.md> --json
# 若产出二次配音稿：必跑口播纯净度检查并自动同步实测汉字数与语速时长
python3 scripts/media_pipeline.py lint-voiceover --note <voiceover-note.md> --fix-count --json
```

### 第 3 段：视频馆 5 段入库与可选 NAS 转储

- 视频馆目录、frontmatter、Bases 视图规范见 [references/vault-video-schema.md](references/vault-video-schema.md)。
- 写入后同步更新专辑 `00_专辑总览.md`、专辑 `.base`（第 1 列用可点击 `file.name`，第 2 列挂 `curated_note`）、总库 `视频馆.base`，并触发全库地图与索引核验。
- 需要将 MP4/MP3 转储到共享磁盘/NAS 时显式执行（先 `--dry-run` 预览；删除本地源文件必须额外获用户明确确认并加 `--delete-local`）：

```bash
python3 scripts/media_pipeline.py archive \
  --note <vault-note-path> \
  --archive-to <nas-target-dir> \
  [--dry-run] [--delete-local]
```

## 验证与前向测试

修改脚本或模板后，运行以下验收命令：

```bash
python3 -m py_compile scripts/media_pipeline.py scripts/render_curated_visuals.py
python3 -m unittest discover -s ../../tests -p 'test_transcribe_media.py'
python3 ../../scripts/audit_skills.py --strict
```

真实端到端验收标准：对一条本地音视频样本跑通 `doctor → transcribe → 线上终审校勘 → 深度整理稿 + 配图视觉验收 → archive --dry-run`，核对原始逐字稿完整未改、深度整理稿含校勘表与配图、`## 我的看法` 留空、`.base` 列可点击且 SHA-256 校验一致。
