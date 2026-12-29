# SOIA Open Skills Catalog

> Generated from `skills/*/SKILL.md` and optional `agents/openai.yaml`.
> Do not edit by hand. Run `python3 scripts/generate_skill_catalog.py`.
> Discoverable by `npx skills add soia-team/soia-open-pkm-vault-skills -l`: 36 skills.

## Source Fields

- `SKILL.md` is the canonical cross-agent instruction file. Capabilities, dependencies, setup, workflow steps, logs, and completion summaries must live there.
- `agents/openai.yaml` is optional UI/catalog metadata for OpenAI/Codex-style surfaces and SOIA registry display: `display_name`, `short_description`, and `default_prompt`.
- Claude Code and generic skills.sh-compatible agents must be assumed to consume `SKILL.md`; do not put required workflow steps only in `agents/openai.yaml`.
- Legacy `metadata.json` files are not used to generate this catalog.

## PKM

| Skill | Description | Default Prompt |
|---|---|---|
| [`soia-pkm-alipan-curator`](./soia-pkm-alipan-curator/) | 阿里云盘资源顾问：盘点、整理、生成 Obsidian 馆藏、增量 Excel 总索引与家庭课程导航 | Use soia-pkm-alipan-curator: 盘点或整理阿里云盘，生成 Obsidian 馆藏、分区缓存式增量 Excel 总索引或家庭课程导航，或基于本次用户提供的学情生成学习计划 |
| [`soia-pkm-alipan-drive-ops`](./soia-pkm-alipan-drive-ops/) | 阿里云盘原子操作层：安装/登录 aliyunpan、显式 driveId 双盘操作、目录浏览、移动/重命名/删除、下载上传、容量查询、全盘 JSONL 扫描。作为 curator 的底层依赖 | Use soia-pkm-alipan-drive-ops: 阿里云盘原子操作层：安装/登录 aliyunpan、显式 driveId 双盘操作、目录浏览、移动/重命名/删除、下载上传、容量查询、全盘 JSONL 扫描。作为 curator 的底层依赖 |
| [`soia-pkm-audit-personal-benefits`](./soia-pkm-audit-personal-benefits/) | 四源只读采集社保、公积金、个税与工资条，自动还原净额倒扣并按调基周期精确核算五险一金少缴差额。 | Use soia-pkm-audit-personal-benefits: 帮我建立个人薪酬与五险一金私密档案，还原个税净额倒扣并核算历年社保公积金少缴差额。 |
| [`soia-pkm-baidu-netdisk-ops`](./soia-pkm-baidu-netdisk-ops/) | 百度官方 bdpan Skill 适配：浏览、搜索、传输、管理与只读 JSONL 扫描 | Use soia-pkm-baidu-netdisk-ops: 通过百度官方 bdpan Skill 登录、浏览或安全操作百度网盘，并在需要时生成只读 JSONL 扫描。 |
| [`soia-pkm-bootstrap-vault-base`](./soia-pkm-bootstrap-vault-base/) | 先预览、再 create-only 初始化 AI-native Markdown vault | Use $soia-pkm-bootstrap-vault-base to preview a create-only AI-native vault scaffold; do not apply it until I approve. |
| [`soia-pkm-bootstrap-vault-obsidian`](./soia-pkm-bootstrap-vault-obsidian/) | 先预览再安全合并 Bases、CSS 和可选 link format | Use $soia-pkm-bootstrap-vault-obsidian to preview a safe Obsidian configuration merge; preserve all existing settings and wait for my approval before applying. |
| [`soia-pkm-clip-douyin`](./soia-pkm-clip-douyin/) | 归档单条抖音视频到 Obsidian vault：Playwright 拦截签名 API 拿元数据，MP4 存本地 Downloads，vault 只留轻量笔记。 | Use soia-pkm-clip-douyin: 归档我刚发的这条抖音视频链接到 vault |
| [`soia-pkm-clip-drive`](./soia-pkm-clip-drive/) | 把云盘/本地或受控 URL 的 PDF、Word、表格和演示文稿提取为可搜索资料；图片正文需显式 OCR | Use soia-pkm-clip-drive to archive local files or controlled HTTP(S) PDF URLs into source-preserving searchable text; verify PDF magic bytes, hashes, and extraction status, and use explicit OCR for image content. |
| [`soia-pkm-clip-github-repo`](./soia-pkm-clip-github-repo/) | 把 GitHub 开源项目仓库一键归档到 Obsidian vault 的「开源项目图书馆」——clone 上游代码（不进 vault）+ 生成/更新项目卡（分类/语言/访问链接/最近提交自动填，用途/状态/stars/我的笔记留人工）+ 起调研笔记骨架 + 双向链接；也支持批量重跑刷新全部项目卡的自动字段。当用户说「... | Use soia-pkm-clip-github-repo: 把 GitHub 开源项目仓库一键归档到 Obsidian vault 的「开源项目图书馆」——clone 上游代码（不进 vault）+ 生成/更新项目卡（分类/语言/访问链接/最近提交自动填，用途/状态/stars/我的笔记留人工）+ 起调研笔记骨架 + 双向链接；也支持批量重跑刷新全部项目卡的自动字段。当用户说「... |
| [`soia-pkm-clip-rednote`](./soia-pkm-clip-rednote/) | 归档小红书（rednote）单篇笔记到 Obsidian vault。基于 stdlib 解析 __INITIAL_STATE__，零第三方依赖；视频/图片下载到本地 Downloads，vault 内只留轻量 Markdown 笔记 | Use soia-pkm-clip-rednote: 归档小红书（rednote）单篇笔记到 Obsidian vault。基于 stdlib 解析 __INITIAL_STATE__，零第三方依赖；视频/图片下载到本地 Downloads，vault 内只留轻量 Markdown 笔记 |
| [`soia-pkm-clip-web`](./soia-pkm-clip-web/) | 归档网页、文章和公开播客，并保留 shownotes 与本地音频 | Use $soia-pkm-clip-web to archive this webpage or public podcast episode into my vault, including its shownotes and audio when requested. |
| [`soia-pkm-clip-wechat-account`](./soia-pkm-clip-wechat-account/) | 批量归档用户自己管理的微信公众号已发文章到 Obsidian vault。支持官方 API、公众号后台接口、登录态 Cookie 三条路线，并按 url 去重 | Use soia-pkm-clip-wechat-account: 批量归档用户自己管理的微信公众号已发文章到 Obsidian vault。支持官方 API、公众号后台接口、登录态 Cookie 三条路线，并按 url 去重 |
| [`soia-pkm-clip-wechat-article`](./soia-pkm-clip-wechat-article/) | 归档单篇微信公众号文章到 Obsidian vault：抓取静态 HTML，提取标题、作者、正文、发布时间和配图，按 clip 家族规范落地；需要 PDF 时优先用 Obsidian 导出 | Use soia-pkm-clip-wechat-article: 归档单篇微信公众号文章到 Obsidian vault：抓取静态 HTML，提取标题、作者、正文、发布时间和配图，按 clip 家族规范落地；需要 PDF 时优先用 Obsidian 导出 |
| [`soia-pkm-clip-wechat-channels`](./soia-pkm-clip-wechat-channels/) | 托管微信视频号本地抓取与物理网卡直连服务，同步博主专辑、按时间分类构建总览并归位下载视频。 | Use soia-pkm-clip-wechat-channels: 检查视频号下载与本地转写服务状态，并同步指定博主的直播回放 |
| [`soia-pkm-clip-x`](./soia-pkm-clip-x/) | 归档 X/Twitter 推文、thread、Article 到 Obsidian vault。基于 fxtwitter API，单条零配置；可选同步 Telegram 收藏。需要 PDF 时优先用 Obsidian 导出 | Use soia-pkm-clip-x: 归档 X/Twitter 推文、thread、Article 到 Obsidian vault。基于 fxtwitter API，单条零配置；可选同步 Telegram 收藏。需要 PDF 时优先用 Obsidian 导出 |
| [`soia-pkm-clip-x-profile`](./soia-pkm-clip-x-profile/) | 检索并研究公开 X 账号，按条件输出摘要或 image Prompt Deck | Use soia-pkm-clip-x-profile to research a bounded public X profile window, filter by time/topic/evidence conditions, and produce a summary or explicitly route selected posts to soia-media-generate-article-image. |
| [`soia-pkm-clip-youtube`](./soia-pkm-clip-youtube/) | 基于 yt-dlp 的 YouTube 频道与单条视频归档技能：支持整频道秒同步、政治类内容自动禁采禁统计门禁、字幕优先零大文件直采、无字幕纯音频降级转写，并生成 Obsidian 骨架笔记、00_专辑总览与 .base 视图 |  |
| [`soia-pkm-compliance-gate`](./soia-pkm-compliance-gate/) | 发布前多平台合规体检与境内外分流脱敏门禁：按境内平台（公众号/小红书/视频号/抖音）与海外平台（X/YouTube）不同尺度，扫描时政红线、金融保险合规、广告法极限词与隐私泄露风险，输出红黄绿分流结论与逐句境内安全改写建议 |  |
| [`soia-pkm-distill-article-opinion`](./soia-pkm-distill-article-opinion/) | 把 Obsidian vault 里收藏的文章「炼」成你自己的观点。读原文 → 苏格拉底式一次抛一个问题 → 你口述回答 → AI 把你的回答整理成「我的看法」段（内容是你的，AI 只帮落文字，绝不替你想、替你写），写完给你回执。也支持主题聚合：把一个 MOC 下多篇文章的观点提炼成一篇综述 | Use soia-pkm-distill-article-opinion: 把 Obsidian vault 里收藏的文章「炼」成你自己的观点。读原文 → 苏格拉底式一次抛一个问题 → 你口述回答 → AI 把你的回答整理成「我的看法」段（内容是你的，AI 只帮落文字，绝不替你想、替你写），写完给你回执。也支持主题聚合：把一个 MOC 下多篇文章的观点提炼成一篇综述 |
| [`soia-pkm-extract-vault-knowledge`](./soia-pkm-extract-vault-knowledge/) | 安全提炼可复用知识，同时保留原始证据、来源链接和审计边界 | Use $soia-pkm-extract-vault-knowledge to extract reusable knowledge from the whole knowledge base or selected sources without moving or rewriting the evidence. |
| [`soia-pkm-interpret-article-analysis`](./soia-pkm-interpret-article-analysis/) | 为 vault 长文或论文生成独立 AI 解读，帮助判断是否值得深挖，且不改原文或代写用户观点 |  |
| [`soia-pkm-library-book-catalog`](./soia-pkm-library-book-catalog/) | 纯本地、幂等地补建待读记录并生成图书馆、阅读记录和按类型总览，不依赖微信读书。 | Use soia-pkm-library-book-catalog: 补建待读记录、重新生成图书馆总览或整理本地书库；只读取和写入 vault，不需要微信读书配置。 |
| [`soia-pkm-library-weread-sync`](./soia-pkm-library-weread-sync/) | 同步微信读书已读书目与划线，并通过微信读书 API 补单本书详情；需要 weread-skills 和 WEREAD_API_KEY。 | Use soia-pkm-library-weread-sync: 同步微信读书书架、已读书目或划线，或补一下指定书的详情；执行前检查 weread-skills + WEREAD_API_KEY。 |
| [`soia-pkm-log-agent-sessions`](./soia-pkm-log-agent-sessions/) | 安全接入最小化 AI 会话改动快照，不保存完整对话 | Use $soia-pkm-log-agent-sessions to preview a safe session-log integration for this vault; do not change my agent config until I approve. |
| [`soia-pkm-maintain-vault-health`](./soia-pkm-maintain-vault-health/) | 只读检查整个知识库或指定模块，并按授权重建地图或周报 | Use $soia-pkm-maintain-vault-health to audit the whole knowledge base or selected module without changing notes, then summarize structural risks. |
| [`soia-pkm-manage-vault-lifecycle`](./soia-pkm-manage-vault-lifecycle/) | 整理整个知识库或指定模块，先出清单再安全执行 | Use $soia-pkm-manage-vault-lifecycle to plan this knowledge-base or selected-module reorganization; do not delete, rename, or move anything until I confirm the manifest. |
| [`soia-pkm-organize-article-moc`](./soia-pkm-organize-article-moc/) | 整理 Obsidian 文章库并安全同步两级 MOC；单篇默认增量，全量重建先预检未知主题。 | Use soia-pkm-organize-article-moc: 整理文章元数据与主题；单篇归档使用 rebuild_moc.py --article 增量同步，只有明确全量任务才在 dry-run 后执行 --full-rebuild。 |
| [`soia-pkm-profile-company`](./soia-pkm-profile-company/) | 一句话调研任意中国大陆企业主体及你关心的高管：执行合规开源尽调、多层递归子公司穿透、历史高管与未合并档案排查、企业官网深度审计（信息披露与全量招采中标穿透）、强披露甲方关联交易账本核查、空壳与社保缺口体检及红黄绿灯风险评级，产出持久化《企业尽调与风险审计报告》 |  |
| [`soia-pkm-profile-creator`](./soia-pkm-profile-creator/) | 对知识库内任意人物（外部博主、公众人物或用户本人）及企业主体执行量化统计、全量精读、合法公开尽调与风险审计，产出可增量进化的《人物/主体画像与风险审计》及 2x 高清真图 |  |
| [`soia-pkm-publish-feishu-wiki`](./soia-pkm-publish-feishu-wiki/) | 将 Obsidian 笔记、深度整理稿与配图按本地目录镜像推送到飞书 Wiki 知识库，并自动清洗双链语法、原位嵌入图片及维护索引目录 |  |
| [`soia-pkm-query-vault`](./soia-pkm-query-vault/) | 只读搜索整个知识库或指定模块，并区分当前、稳定、证据与历史来源 | Use $soia-pkm-query-vault to search the whole knowledge base or selected module for this question. Distinguish filename hits from extracted/OCR content hits, cite the source path, and never change files. |
| [`soia-pkm-transcribe-media`](./soia-pkm-transcribe-media/) | 本地音视频零 token 转写 + 线上强模型终审校勘与图文并茂深度整理 + Obsidian 视频馆入库及 NAS 归档。 | Use soia-pkm-transcribe-media: 检查本地 omlx 转写服务，转写这个视频并整理成图文并茂深度稿 |
| [`soia-pkm-transform-article-notebooklm`](./soia-pkm-transform-article-notebooklm/) | 用 NotebookLM 将文章转换为学习材料 |  |
| [`soia-pkm-transform-article-visual`](./soia-pkm-transform-article-visual/) | 把文章转换为长图、信息图、海报、封面、插画等视觉产物。HTML/CSS 截图为本地默认方案，可选 Open Design 或 Codex 图生成 |  |
| [`soia-pkm-translate-article-zh`](./soia-pkm-translate-article-zh/) | 三模式翻译技能（quick 直译 / normal 先分析术语受众再译 / refined 审校润色出版级），把长文机械分块保证术语一致，产出独立译文文件，不覆盖原文。 |  |
| [`soia-pkm-write-tech-article`](./soia-pkm-write-tech-article/) | 撰写仓无关的研发工程技术文章，覆盖故障复盘、架构深潜与横评实证，强制清晰标题、7 要素与图文证据。 | 请用 $soia-pkm-write-tech-article 按清晰标题公式、7 要素与图文证据要求撰写一篇研发工程技术文章。 |

## Registry Export

Generate v7 SOIA registry manifests from the same sources when needed:

```bash
python3 scripts/generate_skill_catalog.py --registry-out <soia-repo>/runtime/registry/skills
```
