<div align="center">

<img src="assets/icon.png" width="88" alt="">

# SOIA Open PKM Vault Skills

**别再收藏吃灰——把散落资料变成能用的知识资产**

本地 Markdown，不锁平台；30 个精选技能（全量见 [`skills/README.md`](skills/README.md)）串起「采集 → 转写 → 整理 → 提炼 → 转换 → 巡检」完整知识生命周期

[English](README.en.md) · 中文 · [技能索引表](skills/README.md) · [版本日志](CHANGELOG.md) · [全生态门户](https://github.com/soia-team/soia-open-skills)

<p align="center">
  <img alt="plugin version" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsoia-team%2Fsoia-open-pkm-vault-skills%2Fmain%2F.claude-plugin%2Fplugin.json&query=%24.version&label=plugin&color=F5A623&prefix=v">
  <img alt="skills" src="https://img.shields.io/badge/技能-30-brightgreen">
  <img alt="hosts" src="https://img.shields.io/badge/宿主-Claude%20%C2%B7%20Codex%20%C2%B7%20WorkBuddy-8A2BE2">
  <img alt="always-on cost" src="https://img.shields.io/badge/常驻-~2.4k%20tok-lightgrey">
  <img alt="license" src="https://img.shields.io/github/license/soia-team/soia-open-pkm-vault-skills?color=blue">
</p>

</div>

---

## 它解决什么

收藏得越勤，吃灰得越快。真正缺的不是另一个收藏夹，而是**一条从多源资料进入到可复用成果输出的本地化流水线**。

```mermaid
flowchart LR
    A["网页 · 公众号 · X · 小红书<br/>抖音 · 视频号 · YouTube<br/>GitHub · 云盘 · 微信读书"] --> B["采集与转写<br/>统一归档进 vault<br/>本地零 token 逐字转写"]
    B --> C["整理与编目<br/>元数据 · 双链 · MOC<br/>专辑总览 · Bases 视图"]
    C --> D["精修与提炼<br/>图文精修 · 配音稿<br/>解读 · 观点 · 翻译"]
    D --> E["内容转换<br/>信息图 · 长图<br/>试卷 · 闪卡 · 播客"]
    C -.定期.-> F["健康巡检<br/>死链 · 编号 · 全库地图"]
```

## 典型端到端场景

| 场景 | 推荐技能组合 | 最终产出 |
|---|---|---|
| **长视频 / 直播知识化** | `clip-wechat-channels`（或 YouTube / 本地音视频）→ `transcribe-media` → `maintain-vault-health` | 互链四件套：原始逐字稿（原音冻结 + 校勘表）+ `10_去水复刻` 1:1 复刻 + `20_配音稿` 方案 B 分幕口播 + `30_深度整理` 图文大纲（含脑图与信息图）+ 专辑 `.base` + 可选 NAS 归档 |
| **文章阅读到原创观点** | `clip-web` / `clip-wechat-article` / `clip-x` → `organize-article-moc` → `interpret-article-analysis` → `distill-article-opinion` → `transform-article-visual` | 标准化文章库 + 两级 MOC + 独立 AI 解读 + 经苏格拉底追问写出的本人观点 + 长图/海报 |
| **网盘、文档与书库盘点** | `alipan-curator` / `baidu-netdisk-ops` / `clip-drive` / `library-weread-sync` → `query-vault` | 馆藏目录、可搜索文档正文、微信读书划线同步、区分证据与现行状态的只读检索 |
| **零起点搭建 Obsidian 库** | `bootstrap-vault-base` → `bootstrap-vault-obsidian` → `manage-vault-lifecycle` → `log-agent-sessions` | 中立 Markdown 目录骨架 + Obsidian Bases/CSS 配置 + 最小化 AI 会话改动快照 |

## 30 个精选技能

### 01 建库与维护　`需求与规范 → 本地知识库结构与标准体系`

| 技能 | 职责 | 开箱 |
|---|---|:-:|
| [`soia-pkm-bootstrap-vault-base`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-bootstrap-vault-base.md) | 初始化中立 Markdown vault 骨架与 PKM 闭环 | ✅ |
| [`soia-pkm-bootstrap-vault-obsidian`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-bootstrap-vault-obsidian.md) | 把已有 vault 配成 Obsidian 消费端（Bases / CSS / 链接规范） | ✅ |
| [`soia-pkm-maintain-vault-health`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-maintain-vault-health.md) | 只读健康检查、20/50 区目录编号审计（支持可扩展 50 区根目录）、全库地图与周简报 | ✅ |
| [`soia-pkm-manage-vault-lifecycle`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-manage-vault-lifecycle.md) | 工作台、Inbox、证据与归档生命周期管理 | ✅ |
| [`soia-pkm-log-agent-sessions`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-log-agent-sessions.md) | 最小化 AI 会话改动快照（不保存完整隐私对话） | ✅ |
| [`soia-pkm-query-vault`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-query-vault.md) | 只读检索 Markdown、需求、代码与附件；区分当前状态、稳定知识、历史证据及文件名/提取正文命中 | ✅ |

### 02 多源采集与音视频转写　`链接 · 账号 · 文件 · 音视频 → 结构化原始素材与精修稿入库`

| 技能 | 职责 | 开箱 |
|---|---|:-:|
| [`soia-pkm-clip-web`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-web.md) | 归档网页、博客文章与公开播客（含 shownotes 与音频） | ✅ |
| [`soia-pkm-clip-wechat-article`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-wechat-article.md) | 归档单篇公众号文章与配图 | ✅ |
| [`soia-pkm-clip-wechat-account`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-wechat-account.md) | 批量归档自己管理的公众号已发文章（官方 API / 后台接口 / Cookie 三路线、多账号配置与 URL 去重） | 🟡 |
| [`soia-pkm-clip-x`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-x.md) | 归档 X 推文、thread 或 Article（支持 `t.co` 展开、Article 封面图提取与可选 Telegram 同步） | 🟡 |
| [`soia-pkm-clip-x-profile`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-x-profile.md) | 研究公开 X 账号，按时间/关键词/主题/媒体条件筛选，输出摘要或按需转换为 image Prompt Deck | 🟡 |
| [`soia-pkm-clip-rednote`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-rednote.md) | 归档小红书图文或视频笔记（零第三方依赖） | ✅ |
| [`soia-pkm-clip-douyin`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-douyin.md) | 归档抖音视频并保留本地媒体索引 | ✅ |
| [`soia-pkm-clip-wechat-channels`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-wechat-channels.md) | 托管视频号本地抓取与物理网卡防回环直连服务，全量同步博主专辑、按批排队下载免费回放（自动跳过收费项）、按年月/分类生成总览与 `.base` 并归位 MP4 | 🟡 |
| [`soia-pkm-transcribe-media`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-transcribe-media.md) | 通用音视频知识化（支持视频号 / YouTube 官方字幕 / 本地文件）：本地零 token `Qwen3-ASR` 分段转写（含重复幻觉折叠）→ 线上强模型校勘 + 按月图文深度整理 + 4 类杂志风配图 + 纯净二次配音稿门禁 + 可选 NAS 校验归档 | 🟡 |
| [`soia-pkm-clip-github-repo`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-github-repo.md) | 把 GitHub 开源仓库归档为本地上游研究副本、项目卡与调研笔记骨架 | ✅ |
| [`soia-pkm-clip-drive`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-drive.md) | 批量导入云盘或本地的 PDF / Word / 表格 / 演示文稿；图片正文需显式 OCR | ✅ |
| [`soia-pkm-alipan-curator`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-alipan-curator.md) | 规划整理阿里云盘资源，产出馆藏索引、增量 Excel 总表与课程导航 | 🟡 |
| [`soia-pkm-alipan-drive-ops`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-alipan-drive-ops.md) | 阿里云盘登录、显式双盘浏览与原子文件操作（`curator` 底层依赖） | 🟡 |
| [`soia-pkm-baidu-netdisk-ops`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-baidu-netdisk-ops.md) | 百度网盘官方 CLI 适配：登录、传输、原子操作与只读 JSONL 扫描 | 🟡 |

### 03 阅读整理　`入库素材 · 书籍 · 阅读进度 → 有序知识库与阅读看板`

| 技能 | 职责 | 开箱 |
|---|---|:-:|
| [`soia-pkm-organize-article-moc`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-organize-article-moc.md) | 元数据规范化、主题双链与两级 MOC 增量/全量同步 | ✅ |
| [`soia-pkm-library-book-catalog`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-library-book-catalog.md) | 纯本地幂等维护书库编目、待读记录与阅读看板 | ✅ |
| [`soia-pkm-library-weread-sync`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-library-weread-sync.md) | 同步微信读书书架、已读书目与划线笔记 | 🟡 |

### 04 理解提炼　`长文 · 论文 · 外文资料 → 要点总结 · 观点卡片 · 译文`

| 技能 | 职责 | 开箱 |
|---|---|:-:|
| [`soia-pkm-interpret-article-analysis`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-interpret-article-analysis.md) | 为长文或论文生成独立 AI 解读，帮你判断值不值得深挖 | ✅ |
| [`soia-pkm-distill-article-opinion`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-distill-article-opinion.md) | 苏格拉底式逐问，把你自己的观点问出来并落入「我的看法」 | ✅ |
| [`soia-pkm-extract-vault-knowledge`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-extract-vault-knowledge.md) | 保留原始来源与证据边界，从报告、日志与历史语料提炼长期知识 | ✅ |
| [`soia-pkm-translate-article-zh`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-translate-article-zh.md) | 外文文章三档翻译（直译 / 常规 / 出版级精修），机械分块且不覆盖原文 | ✅ |

### 05 内容转换　`整理后的知识 → 长图 · 信息图 · 学习材料`

| 技能 | 职责 | 开箱 |
|---|---|:-:|
| [`soia-pkm-transform-article-visual`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-transform-article-visual.md) | 转为长图、信息图、海报、封面与插画（本地 HTML/CSS 截图默认零成本） | ✅ |
| [`soia-pkm-transform-article-notebooklm`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-transform-article-notebooklm.md) | 用 NotebookLM 转为试卷、闪卡、思维导图与播客 | 🟡 |
| [`soia-pkm-write-tech-article`](./skills/soia-pkm-write-tech-article/) | 撰写仓无关的研发工程技术文章（故障复盘 / 架构深潜 / 横评实证），强制清晰标题公式、7 要素、按事定长与图文证据 | ✅ |

✅ 装完即用　🟡 需先备齐对应本地工具、登录态或 API key；执行前先跑各技能内置体检（`doctor`）可自动报告缺项

## 前置依赖速查（标 🟡 技能）

| 涉及技能 | 外部依赖 / 凭据 | 说明与配置参考 |
|---|---|---|
| `clip-wechat-channels` | `wx_video_download`（`ltaoo/wx_channels_download`，`MIT + Commons Clause v1.0`）+ 桌面端微信 + 用户自行信任的本地根证书 | 零基础安装、证书信任与微信重启分步清单见 [setup-onboarding.md](skills/soia-pkm-clip-wechat-channels/references/setup-onboarding.md)；多代理防回环拓扑见 [service-topology.md](skills/soia-pkm-clip-wechat-channels/references/service-topology.md) |
| `transcribe-media` | `ffmpeg` / `ffprobe` + OpenAI 兼容本地 ASR（默认 SoiaDeck `omlx` + `Qwen3-ASR-1.7B-bf16`）；可选 Playwright / `yt-dlp` | 端口唤醒与模型准备见 [omlx-runtime.md](skills/soia-pkm-transcribe-media/references/omlx-runtime.md)；YouTube 字幕直入见 [youtube-ingest.md](skills/soia-pkm-transcribe-media/references/youtube-ingest.md) |
| `clip-wechat-account` | 公众号官方 API / 后台接口 / 登录态 Cookie（三路线任选） | 多账号配置放 `~/.config/soia-skills/`，凭据不入仓 |
| `clip-x` / `clip-x-profile` | 单条公开推文基于 fxtwitter 零配置；账号检索或 Telegram 同步需对应凭据 | 按各自 `SKILL.md` 说明通过环境变量注入 |
| `alipan-*` / `baidu-netdisk-ops` | `aliyunpan` / `bdpan` 官方 CLI 登录态 | 登录态由官方工具持有，技能只做受控操作与只读扫描 |
| `library-weread-sync` | `weread-skills` + `WEREAD_API_KEY` | 仅读取微信读书书架与划线 |
| `transform-article-notebooklm` | NotebookLM 账号登录态 | 依赖外部 NotebookLM 环境 |

## 安装

三个主流宿主任选，装整个领域插件即全仓技能一次到位。

发布与本机安装分开：默认按项目、明确宿主、单个技能定向安装；全局、整域或全宿主范围只有用户明确选择并先看 dry-run 后执行，发布不会自动同步到本机。

```bash
claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia
```

```bash
codex plugin marketplace add soia-team/soia-open-skills && codex plugin add soia-pkm-vault@soia
```

WorkBuddy 是桌面端没有 CLI，由技能代劳——对 AI 说「装到 WorkBuddy」，或直接跑：

```bash
python3 <soia-open-skills>/skills/soia-meta-skill-release/scripts/install_workbuddy_experts.py soia-pkm-vault
```

装完重启客户端，在【专家中心 → 我的专家】召唤 **Soia · 知识库管家**。

> **常驻成本 ~2.4k tok**。不用时 `claude plugin disable soia-pkm-vault@soia` 降到零，随时开回来。
> 项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <明确宿主> -s <技能名>`（支持任意 skills.sh 兼容宿主，仅明确选择全局时加 `-g`）。与域插件二选一，避免双份索引各自漂移。

## 仓库结构与文档导航

| 路径 | 职责 |
|---|---|
| [`skills/`](./skills/) | 全仓技能源码目录（自动生成全量清单见 `skills/README.md`），每个技能以 `SKILL.md` 为跨宿主唯一规范真源 |
| [`skills/README.md`](./skills/README.md) | 由 `scripts/generate_skill_catalog.py` 自动生成的机器真源全量索引（勿手改） |
| [`SKILL_SPEC.md`](./SKILL_SPEC.md) | 技能编写、frontmatter、门禁与验收规范 |
| [`DATA_STORAGE_SPEC.md`](./DATA_STORAGE_SPEC.md) | 统一配置（`~/.config/soia-skills/`）、状态缓存、临时文件与隐私隔离规范 |
| [`CHANGELOG.md`](./CHANGELOG.md) | 正式版本演进记录（与 GitHub Releases 同源） |
| [`CONTRIBUTING.md`](./CONTRIBUTING.md) | 分支策略、PR、审计与发布流程 |
| [`SECURITY.md`](./SECURITY.md) · [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) | 安全披露策略与第三方开源声明 |

## 不负责什么

- **不托管你的知识库**。内容全在你自己的本地目录，本仓只提供操作技能。
- **不替你写观点**。解读输出的是「供你判断的材料」；观点提炼是逐问引导你说出来，`## 我的看法` 永远留空不代笔。
- **不保存任何凭据或签名直链**。微信读书、公众号、X、阿里云盘、百度网盘的登录态由各自官方流程持有，视频号短期签名直链绝不落盘进仓库、vault 正文或日志。
- **不绕过付费墙或系统安全边界**。收费专享内容仅建目录卡标记待解锁；涉及 `sudo`、系统根证书信任、防火墙或环境全局安装均由用户本人确认执行。

## 贡献与验证

改动技能后提交前执行全量门禁：

```bash
python3 -m unittest discover -s tests -p 'test_*.py' \
  && python3 scripts/generate_skill_catalog.py --check \
  && python3 scripts/audit_skills.py --strict \
  && python3 scripts/generate_expert_manifest.py --check \
  && git diff --check
```

完整流程见本仓 [CONTRIBUTING.md](./CONTRIBUTING.md) 与门户仓 [CONTRIBUTING.md](https://github.com/soia-team/soia-open-skills/blob/main/CONTRIBUTING.md)。

## License

MIT —— 见 [LICENSE](./LICENSE)。
