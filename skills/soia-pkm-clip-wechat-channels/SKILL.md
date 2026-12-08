---
name: soia-pkm-clip-wechat-channels
description: 托管微信视频号抓取服务（wx_video_download + en0_direct_proxy + omlx 体检）、同步博主专辑与下载归位，联动转写与线上图文精修。触发：「归档视频号博主」「同步视频号直播回放」「启动视频号下载服务」「整理刚下载的视频号视频」
dependencies:
  optional:
    - soia-pkm-transcribe-media
    - soia-pkm-maintain-vault-health
version: 1.0.0
created_at: 2026-12-08 14:40:00
updated_at: 2026-12-08 14:40:00
created_by: gemini-4-hydrogen
updated_by: gemini-4-hydrogen
---

# soia-pkm-clip-wechat-channels

微信视频号博主专辑归档与本地服务托管技能：把 `wx_video_download`（端口 2022/2023）、Shadowrocket/TUN 零回环上游代理 `en0_direct_proxy.py`（端口 2024）以及本地 `omlx`（端口 21005）的健康体检与启停收进同一套跨 Agent 协议中，避免换宿主或新会话后丢失上下文；负责同步博主直播回放/视频目录、规范归位下载的 MP4，并交由 `soia-pkm-transcribe-media` 与线上强模型产出「原始逐字稿明细 + 图文并茂深度整理稿」。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 任何新 Agent 一键查明三服务状态 | `doctor` 统一探测 `en0_direct_proxy(2024)`、`wx_video_download(2022/2023)`、WeChat MCP 与 `omlx(21005)` 及下载队列 | 结构化 JSON 体检报告（含 `checked_at`、端口、PID、`.mp4`/`.part` 列表） |
| 在不开/不关 VPN 的前提下启停下载服务 | `start` / `stop` 托管启动并按 PID+命令行精准停止（绝不按进程名/端口误杀其他会话） | PID 状态文件路径、监听端口、日志文件位置 |
| 拉取某视频号博主的专辑目录与回放列表 | 调用本地 MCP 拉取公开元数据，过滤签名 CDN 直链，写入骨架笔记、专辑总览与可点击 `.base` | 专辑总览与 `.base`（已购/免费标记 `未下载`，未购付费标 `收费专享 / 待解锁`） |
| 归位微信里刚下载好的 MP4 并触发转写精修 | `ingest-downloads` 跳过正在下载的 `.part`，把完成的 `<博主>_<标题>_<spec>.mp4` 归位并输出待转写清单 | 归位后的本地 MP4 路径与衔接 `soia-pkm-transcribe-media` 的下一步命令 |

### 客户如何使用

- 「帮我体检微信视频号和本地转写服务的状态（`doctor`）」
- 「启动视频号下载代理服务（保留 VPN 不断开），同步博主 `<博主名>` 最近 10 条直播回放」
- 「我刚在微信里点下载了几个视频，帮我归位并转写成原始明细 + 图文并茂深度整理稿」
- 「下载完成了，帮我精准停掉刚才启动的后台服务（`stop`）」

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-clip-wechat-channels`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

| 依赖 | 类型 | 说明与缺失处理 |
|---|---|---|
| `wx_video_download`（`ltaoo/wx_channels_download`） | 强依赖 | 本地视频号抓取与 MCP 服务（默认 `~/.local/share/wx_channels_download/`）；缺失时停止并指引用户按官方 Release 安装 |
| 桌面端微信 + 用户自行安装的本地根证书 | 强依赖 | 仅由用户本人完成证书信任与账号登录，本技能不代执行 `sudo` 或系统安全变更 |
| Shadowrocket / TUN 分流模块 + 内置 `en0_direct_proxy.py` | 可选增强 | 在保持全局 VPN 不断开时避免代理回环；配置见 [references/services-and-vpn.md](references/services-and-vpn.md) |
| `soia-pkm-transcribe-media` | 可选增强 | 完成下载归位后接力本地 ASR + 线上强模型终审精修 + NAS 转储 |

配置优先级：`CLI 参数` > `环境变量` > `$SOIA_PKM_CLIP_WECHAT_CHANNELS_CONFIG_FILE`（兼容 `ENV_FILE`） > `~/.config/soia-skills/soia-pkm-clip-wechat-channels/config.yml`（模板见 [assets/config.example.yml](assets/config.example.yml)）。

### 私密信息与中间数据

- **严禁落盘签名直链**：含 `encfilekey`、`token`、`sign`、`auth` 的短期视频 CDN URL 严禁写入 vault 笔记、日志、stdout 或 git；vault 仅存干净公开分享链（`https://weixin.qq.com/sph/...`）。
- 进程 PID 与状态记录落盘在 `${XDG_STATE_HOME:-~/.local/state}/soia-skills/soia-pkm-clip-wechat-channels/`（Windows 为 `%LOCALAPPDATA%`），日志落用户数据目录；MP4/MP3 留在本地下载工作目录或 NAS，不进入 vault。合规与安全红线见 [references/paid-and-safety-policy.md](references/paid-and-safety-policy.md)。

### 日志与完成回执

先执行并验证再回执：汇报 `checked_at`、三服务端口与 PID 状态、本次同步/跳过/待解锁条数、已完成与下载中（`.part`）文件数、已生成的原始明细与深度整理稿路径；任务收尾时交代仍在运行的后台 PID 或已停服回执，并提醒按需关闭分流模块。

## 核心工作流

### 1. 跨 Agent 一站式服务体检与启停

任何 Agent 接手时先跑 `doctor`，一目了然掌握三服务状态与当前下载队列（架构与 VPN 共存原理见 [references/services-and-vpn.md](references/services-and-vpn.md)）：

```bash
python3 scripts/wx_channels_ctl.py doctor --json
python3 scripts/wx_channels_ctl.py start --json
# 下载完成后精准停服（仅停本技能记录的 PID）
python3 scripts/wx_channels_ctl.py stop --json
```

### 2. 同步博主专辑目录（支持分批试跑）

```bash
python3 scripts/wx_channels_ctl.py sync-catalog \
  --author "<creator-name>" \
  --username "<creator-finder-id>" \
  --kind live-replays \
  --limit 10 \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>"
```

- 通过本地 MCP（`http://127.0.0.1:2022/mcp`）拉取列表，按 `external_id` 去重（已存在笔记绝不覆盖人工编辑与已转写正文）。
- 未购买的收费粉丝专享回放仅建目录卡，标记 `access: 收费专享`、`transcribe_status: 待解锁`，**绝不绕过付费限制**。
- 自动生成/补齐 `00_专辑总览.md`、`<博主>.base`（第 1 列 `file.name` 可点击，第 2 列 `curated_note`）与总库 `视频馆.base`。

### 3. 归位微信 UI 下载的视频并衔接转写精修

用户在微信视频号客户端点击注入的「下载」按钮后，文件会先写成 `<id>_<spec>.part`，完成后重命名为 `<博主>_<标题>_<spec>.mp4`。运行：

```bash
python3 scripts/wx_channels_ctl.py ingest-downloads \
  --author "<creator-name>" \
  --vault <vault-path> \
  --videos-dir "<videos-rel-dir>" \
  [--dry-run]
```

- 自动跳过仍在写入中的 `.part` 文件；将已完成的 `.mp4` 校验 `ftyp` 头后归位至 `<download_dir>/微信视频号/<博主>/<YYYY-MM-DD>-<标题>.mp4`，并回填对应骨架笔记的 `media_local_path`。
- 随后交由 `soia-pkm-transcribe-media` 执行：**本地 `Qwen3-ASR` 逐字转写 → 线上强模型终审校勘 → 图文并茂深度整理稿与高清信息图验收 → 可选 `--archive-to` NAS 转储**。

## 验证与前向测试

修改脚本后运行以下验收门禁：

```bash
python3 -m py_compile scripts/en0_direct_proxy.py scripts/wx_channels_ctl.py
python3 -m unittest discover -s ../../tests -p 'test_clip_wechat_channels.py'
python3 ../../scripts/audit_skills.py --strict
```

端到端验收标准：在隔离临时目录运行 `sync-catalog` 与 `ingest-downloads` fixture 测试，核对签名直链被彻底剥离、`.part` 未被误动、收费条目仅标 `待解锁`、`.base` 第 1 列为 `file.name`、`stop` 仅作用于本技能记录的 PID。
