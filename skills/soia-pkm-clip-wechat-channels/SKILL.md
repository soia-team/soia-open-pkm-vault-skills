---
name: soia-pkm-clip-wechat-channels
description: 托管微信视频号抓取服务（wx_video_download + en0_direct_proxy + omlx 体检）、单条链接（liteapp / sph）直接归档、同步博主专辑与下载归位，联动转写与线上图文精修。触发：「归档 <视频号链接>」「归档视频 <链接>」「归档视频号博主」「同步视频号直播回放」「启动视频号下载服务」「整理刚下载的视频号视频」
dependencies:
  optional:
    - soia-pkm-transcribe-media
    - soia-pkm-maintain-vault-health
version: 1.7.1
created_at: 2026-12-08 14:40:00
updated_at: 2026-12-11 11:30:00
created_by: gemini-4-hydrogen
updated_by: claude sonnet 5.5
---

# soia-pkm-clip-wechat-channels

微信视频号博主专辑归档与本地服务托管技能：把 `wx_video_download`（端口 2022/2023）、物理网卡防回环直连上游 `en0_direct_proxy.py`（端口 2024）以及本地 `omlx`（端口 21005）的健康体检与启停收进同一套跨 Agent 协议中，避免换宿主或新会话后丢失上下文；负责同步博主直播回放/视频目录、构建按时间与分类分层的专辑总览与 `.base`、规范归位下载的 MP4，并交由 `soia-pkm-transcribe-media` 与线上强模型产出「原始逐字稿明细 + 图文并茂深度整理稿」。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 任何新 Agent 一键查明三服务状态与缺失引导 | `doctor` 统一探测 `en0_direct_proxy(2024)`、`wx_video_download(2022/2023)`、WeChat MCP 与 `omlx(21005)` 及下载队列，缺失项自动给出分步安装/证书/微信重启指引 | 结构化 JSON 体检报告（含 `checked_at`、端口、PID、`onboarding_steps`、`.mp4`/`.part` 列表） |
| 在不改动系统全局网络的前提下启停下载服务 | `start` / `stop` 托管启动并按 PID+命令行精准停止（绝不按进程名/端口误杀其他会话） | PID 状态文件路径、监听端口、日志文件位置 |
| 拉取某视频号博主的专辑目录与回放列表 | 调用本地 MCP 全量分页拉取公开元数据，过滤签名 CDN 直链，写入骨架笔记，并生成极简看板式 `00_专辑总览.md` 与多视图 `.base` | 精简 `00_专辑总览.md`（状态看板 + 四件套表格 + 分类统计 + 嵌入 `.base`）与多视图 `.base` |
| 批量校验并排队下载下一批免费回放 | `download-batch` 自动识别并跳过收费/不可公开项（绝不绕过付费墙），回填干净分享链与互动快照后通过本地 MCP 排队下载 | 队列任务 ID、已跳过收费项清单与 `download-status` 实时进度（脱敏无签名直链） |
| 归位微信里刚下载好的 MP4 并触发转写精修 | `ingest-downloads` 跳过正在下载的 `.part`，把完成的 `<博主>_<标题>_<spec>.mp4` 归位并输出待转写清单 | 归位后的本地 MP4 路径与衔接 `soia-pkm-transcribe-media` 的下一步命令 |

### 客户如何使用

- 「归档 `https://liteapp.weixin.qq.com/...`」或「归档视频 `https://weixin.qq.com/sph/...`」（单条直达：`clip-url --wait` → `ingest-downloads` → `transcribe` → 四件套）
- 「帮我体检微信视频号和本地转写服务的状态（`doctor`）」
- 「启动视频号本地下载与物理网卡直连服务，全量同步博主 `<博主名>` 的直播回放目录」
- 「按时间和分类重新整理 `<博主名>` 的 `00_专辑总览.md` 和 `.base` 视图（`rebuild-overview`）」
- 「帮我按每批 5 条排队下载 `<博主名>` 尚未下载的免费回放并查看进度（`download-batch` / `download-status`）」
- 「我刚在微信里点下载了几个视频，帮我归位并转写成原始明细 + 图文并茂深度整理稿」
- 「下载完成了，帮我精准停掉刚才启动的后台服务（`stop`）」

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-clip-wechat-channels`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

| 依赖 | 类型 | 说明与缺失处理 |
|---|---|---|
| `wx_video_download`（`ltaoo/wx_channels_download`） | 强依赖 | 本地视频号抓取与 MCP 服务（默认 `~/.local/share/wx_channels_download/`，`MIT + Commons Clause v1.0`）；首次安装、证书信任与微信重启分步指南见 [references/setup-onboarding.md](references/setup-onboarding.md) |
| 桌面端微信 + 用户自行安装的本地根证书 | 强依赖 | 仅由用户本人完成证书「始终信任」与彻底退出重启微信，本技能不代执行 `sudo` 或系统安全变更；详细步骤见 [references/setup-onboarding.md](references/setup-onboarding.md) |
| 本机域名分流规则 + 内置 `en0_direct_proxy.py` | 可选增强 | 在已有网络分流环境下通过物理网卡直连上游避免代理回环；配置见 [references/service-topology.md](references/service-topology.md) |
| `soia-pkm-transcribe-media` | 可选增强 | 完成下载归位后接力本地 ASR + 线上强模型终审精修 + NAS 转储 |

配置优先级：`CLI 参数` > `环境变量` > `$SOIA_PKM_CLIP_WECHAT_CHANNELS_CONFIG_FILE`（兼容 `ENV_FILE`） > `~/.config/soia-skills/soia-pkm-clip-wechat-channels/config.yml`（模板见 [assets/config.example.yml](assets/config.example.yml)）。

### 私密信息与中间数据

- **严禁落盘签名直链**：含 `encfilekey`、`token`、`sign`、`auth` 的短期视频 CDN URL 严禁写入 vault 笔记、日志、stdout 或 git；vault 仅存干净公开分享链（`https://weixin.qq.com/sph/...`）。
- 进程 PID 与状态记录落盘在 `${XDG_STATE_HOME:-~/.local/state}/soia-skills/soia-pkm-clip-wechat-channels/`（Windows 为 `%LOCALAPPDATA%`），日志落用户数据目录；MP4/MP3 留在本地下载工作目录或 NAS，不进入 vault。合规与安全红线见 [references/paid-and-safety-policy.md](references/paid-and-safety-policy.md)。

### 日志与完成回执

先执行并验证再回执：汇报 `checked_at`、三服务端口与 PID 状态、本次同步/跳过/待解锁条数、已完成与下载中（`.part`）文件数、已生成的原始明细与深度整理稿路径；任务收尾时交代仍在运行的后台 PID 或已停服回执，并提醒按需关闭分流模块。

## 核心工作流

### 1. 跨 Agent 一站式服务体检与启停

任何 Agent 接手时先跑 `doctor`，一目了然掌握三服务状态与当前下载队列（架构与物理网卡防回环原理见 [references/service-topology.md](references/service-topology.md)）：

```bash
python3 scripts/wx_channels_ctl.py doctor --json   # 亦支持别名 status
python3 scripts/wx_channels_ctl.py start --json
# 下载完成后精准停服（仅停本技能记录的 PID）
python3 scripts/wx_channels_ctl.py stop --json
```

也可用一键脚本（手动启停或 macOS 自启，脚本只封装上面的 `wx_channels_ctl.py`）：

```bash
bash scripts/wx_channels_service.sh start|stop|status
bash scripts/wx_channels_service.sh print-plist            # 先预览，不落盘
bash scripts/wx_channels_service.sh install-launchagent    # 写入 ~/Library/LaunchAgents，登录自启并每 300s 幂等补拉
bash scripts/wx_channels_service.sh uninstall-launchagent
```

`install-launchagent` 会写用户级文件，须用户明确要求后才执行；桌面微信仍需自行保持登录并打开过任意视频号页面。

### 1.5 单条链接直接归档（`归档 <liteapp/sph 链接>`）

当用户只给一条分享或小程序链接并说「归档 <url>」或「归档视频 <url>」时，自动完成**建骨架 + 下载 + 归位 + 本地转写 + 四件套**：

```bash
python3 scripts/wx_channels_ctl.py clip-url \
  --url "<liteapp-or-sph-url>" \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>" \
  --wait
```

会自动解析博主昵称并按需新建 `<博主>/00_专辑总览.md` 与 `.base`，文件名自动剥离 `#话题` 防止 Obsidian 锚点死链；下完后接 `ingest-downloads` 与 `soia-pkm-transcribe-media` 即可。

### 2. 同步博主专辑目录与重建时间/分类总览

```bash
python3 scripts/wx_channels_ctl.py sync-catalog \
  --author "<creator-name>" \
  --username "<creator-finder-id>" \
  --kind live-replays \
  --limit 0 \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>"

# 按时间（年/月）与主题分类重建 00_专辑总览.md 与多视图 .base（适合数百条以上大专辑）
python3 scripts/wx_channels_ctl.py rebuild-overview \
  --author "<creator-name>" \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>" \
  [--categories-json <rules.json>]
```

- 通过本地 MCP（`http://127.0.0.1:2022/mcp`）自动翻页拉取（`--limit 0` 表示全量），兼容嵌套 `data.object[]` 结构，按 `external_id` 去重且同日同名自动附加短 ID 后缀防撞名。
- 未购买的收费粉丝专享回放仅建目录卡，标记 `access: 收费专享`、`transcribe_status: 待解锁`，**绝不绕过付费限制**；本账号**已购买**但桌面端仅提示「可在手机上查看」的回放标记为 `已购待录音`，由本人在手机上播放并录音后用 `transcribe --note <骨架> --media <录音.m4a>` 接力（步骤与边界见 [references/paid-and-safety-policy.md](references/paid-and-safety-policy.md)）。
- `rebuild-overview` 为每条明细回填 `published_month`（`YYYY-MM`）与 `category`（尊重已有手动分类，支持可选 `--categories-json` 或同目录 `.album_categories.json` 自定义规则），自动发现月下三分夹（`10_去水复刻/`、`20_配音稿/`、`30_深度整理/`，兼容历史 `深度整理/`），生成极简看板式 `00_专辑总览.md`（状态 KPI + 已完成四件套紧凑表格 + 分类汇总 + 嵌入 `<博主>.base` + 折叠约定入口，不再与 `.base` 重复堆叠数百条静态折叠列表），并刷新 `<博主>.base`（默认首视图「精修与待办」同步挂列 `curated_note`、`cleaned_transcript`、`voiceover_script`）。

### 3. 批量排队下载免费回放与归位转写

除了在微信视频号客户端手动点击「下载」按钮外，还可通过本地 MCP 按批自动校验并排队下载目录中尚未下载的**免费**回放（严禁绕过付费墙：遇无公开分享链或付费标记自动标为 `收费专享 / 待解锁` 并跳过）：

```bash
# 按批排队下载下一批 5 条免费回放（默认优先 compact 规格 xWT111，可加 --wait 等完后接力归位）
python3 scripts/wx_channels_ctl.py download-batch \
  --author "<creator-name>" \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>" \
  --batch-size 5 \
  [--spec xWT111] [--oldest-first] [--dry-run] [--wait]

# 查看当前下载队列实时进度（自动脱敏签名直链）
python3 scripts/wx_channels_ctl.py download-status --limit 10

# 归位所有已完成 MP4（跳过 .part 文件）并回填对应骨架笔记
python3 scripts/wx_channels_ctl.py ingest-downloads \
  --author "<creator-name>" \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>" \
  [--dry-run]
```

- `download-batch` 通过 `get_wxchannels_video_share_url` 与 `get_wxchannels_video_profile` 核验免费状态（自动过滤空档案与 `task_id: 0` 不可用项并标为 `收费专享 / 待解锁`），顺带回填干净的 `https://weixin.qq.com/sph/...` 公开分享链、时长与互动快照，再调用 `download_wxchannels_video` 原生下载解密。
- `ingest-downloads` 自动跳过仍在写入中的 `.part` 文件及 `*-深度整理.md` / `*-配音稿.md` / `*-去水复刻.md`，匹配骨架笔记时优先命中 `transcribe_status: 未下载`（避免同标题不同日期撞车）；将已完成的 `.mp4` 校验 `ftyp` 头后归位至 `<download_dir>/微信视频号/<博主>/<YYYY-MM-DD>-<标题>.mp4`，并回填对应骨架笔记的 `media_local_path`。
- 随后交由 `soia-pkm-transcribe-media` 执行：**本地 `Qwen3-ASR` 逐字转写 → 线上强模型终审校勘 → 四件套落盘（`10_去水复刻/` + `20_配音稿/` + `30_深度整理/`）与门禁验收 → 可选 `--archive-to` NAS 转储**。

## 验证与前向测试

修改脚本后运行以下验收门禁：

```bash
python3 -m py_compile scripts/en0_direct_proxy.py scripts/wx_channels_ctl.py
python3 -m unittest discover -s ../../tests -p 'test_clip_wechat_channels.py'
python3 ../../scripts/audit_skills.py --strict
```

端到端验收标准：在隔离临时目录运行 `sync-catalog` 与 `ingest-downloads` fixture 测试，核对签名直链被彻底剥离、`.part` 未被误动、收费条目仅标 `待解锁`、`.base` 第 1 列为 `file.name`、`stop` 仅作用于本技能记录的 PID。
