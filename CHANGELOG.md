## [1.15.23] - 2026-12-29

### Changed
- `soia-pkm-profile-company` (`v1.9.0`): 强化第 2 维「全量股东穿透与股东画像」（法人股东董监高/退出预期必穿、二股东及核心自然人股东名下企业与未合并档案必穿），并在 `company_risk_score.py` 的 `00` 执行摘要与 `01` 详细报告中新增结构化股东画像表格。

## [1.15.22] - 2026-12-29

### Changed
- `soia-pkm-profile-company` (`v1.8.0`): 固化「双报告 + 全景图」三件套交付规范（`00_尽调总览与执行摘要.md` 一页式整体审计摘要 + `01_企业尽调与风险审计报告.md` 全量证据底稿 + `_配图/00-<公司简称>全景图.png` 白底 2x 高清全景图），并在 `company_risk_score.py` 中新增 `render_summary_markdown` 与 `--summary-out` 参数一键生成双报告。

## [1.15.21] - 2026-12-29

### Changed
- `soia-pkm-profile-company` (`v1.7.0`): 新增第 15 维「商业征信四维风险扫描（自身风险 / 关联风险 / 历史风险 / 提示信息）」，在 `company_risk_score.py` 中新增 `risk_quadrants` 结构化打分（`HIGH_RELATED_RISK_EXPOSURE` / `HISTORICAL_RISK_FOOTPRINT`）与四维风险扫描表渲染；同步完善第 14 维官网招采审计中的“低参保高额中标商”核验与公开工商边界声明。

## [1.15.20] - 2026-12-29

### Added
- `soia-pkm-write-tech-article`: 迁入研发技术文章写作技能并补齐标题与架构图规范。

### Changed
- `soia-pkm-profile-company` (`v1.6.0`): 新增第 14 维「企业官网深度审计」（官方信息披露全栏目扫描、官网招投标/采购中心全库与 IT 外包框架池穿透、职场/招聘采购交叉印证、一线知情隔离标注规范），并在 `company_risk_score.py` 中新增 `official_website_audit` 结构化评分（`WEBSITE_DISCLOSURE_GAP` / `RELATED_VENDOR_ZERO_AWARDS`）与 Markdown 报告渲染。
- `soia-pkm-clip-x` / `soia-pkm-translate-article-zh` / `soia-pkm-publish-feishu-wiki`: 同步 X 归档/译文保真配图与飞书发布剥离 OCR 草稿改动。

## [1.15.19] - 2026-12-16

### Added
- `soia-pkm-clip-x` (`v1.3.0`): 新增出版级白底杂志风中文图文卡批量渲染引擎 `scripts/render_zh_cards.py`（支持 `cover` / `overview` / `card` 三种版式，内置底部「规则 / 行动提示」框与 2x HD 输出），规范外文图文卡双语归档与中文图卡生成全流程。

## [1.15.18] - 2026-12-16

### Added
- `soia-pkm-audit-personal-benefits` (`v1.0.0`): 个人薪酬与五险一金合规核算技能。

### Changed
- `soia-pkm-clip-x` (`v1.2.0`): 自动清理标题尾部 `t.co` 短链；新增 `--download-images` 图片本地化至 `_配图/` 与 `--ocr` 跨平台本地 OCR 链（macOS 原生 Apple Vision → Windows WinRT → `tesseract` → AI 视觉降级）及图卡推文自动提示。
- `soia-pkm-publish-feishu-wiki` (`v1.0.1`): 推送飞书 Wiki 时自动清洗 `> [!source]` 来源信息块，避免与头部元数据重复。

## [1.15.17] - 2026-12-13

### Changed
- `soia-pkm-profile-company` (`v1.5.0`): 支持一句话指定企业与高管穿透，新增公开关联交易账本与大单断档预警、未合并同名高管档案排查及全量软著著作权归属核验。

## [1.15.16] - 2026-12-13

### Changed
- `soia-pkm-profile-company` (`v1.4.0`): 新增历史高管/历史股东与大客户外包依赖模块、资产受益/税收洼地退出/资产转移与监管分级审批模块，以及带环路保护的多层递归子公司与分支机构穿透引擎。

## [1.15.15] - 2026-12-11

### Added
- `soia-pkm-profile-company` (`v1.0.0`): 企业合规尽调、三壳穿透、欠薪/强执核查与量化风控打分脚本。
- `soia-pkm-compliance-gate` (`v1.0.0`): 国内/海外发布四层合规门禁脚本。

### Changed
- `soia-pkm-clip-youtube` (`v1.0.1`): 补齐 `.base` 四版本列与自定义作者脱敏。
- `soia-pkm-profile-creator` (`v1.1.1`): 新增科学性、工程常识、政策原文与可证伪预测四维硬核验标准。

# Changelog

本文件由 soia-meta-skill-release 在每次正式发版时自动更新，与 GitHub Release 同源；
更早的版本演进见 git 提交历史与 GitHub Releases。

## v1.15.14 — 2026-12-11

新增 soia-pkm-clip-youtube、多维统计与并发转写

## 新增
- feat(pkm): add youtube clip skill, stats metrics, and concurrent asr

## 维护
- chore(pkm): sync skill catalog and expert manifest
- chore(release): open next train after v1.15.13 (#152)

## v1.15.13 — 2026-12-11

wx-channels 新增 reset-cache 一键重置微信视频号前端注入缓存

## 修复
- fix(pkm): wx-channels 新增 reset-cache 一键重置微信视频号前端注入缓存

## 维护
- chore(release): open next train after v1.15.12 (#149)

## v1.15.12 — 2026-12-11

新增通用分析技能

## 新增
- feat(pkm): add profile skill

## 维护
- chore(release): open next train after v1.15.11 (#146)

## v1.15.11 — 2026-12-11

wx-channels 新增 wx_channels_service.sh 手动启停与 LaunchAgent 自启

## 新增
- feat(pkm): wx-channels 新增 wx_channels_service.sh 手动启停与 LaunchAgent 自启

## 维护
- chore(release): open next train after v1.15.10 (#143)

## v1.15.10 — 2026-12-10

新增 soia-pkm-publish-feishu-wiki 飞书 Wiki 推送技能

## 新增
- feat(pkm): 新增 soia-pkm-publish-feishu-wiki 飞书 Wiki 推送技能

## 维护
- chore(release): open next train after v1.15.9 (#140)

## v1.15.9 — 2026-12-10

本地 ASR 单块请求超时放宽至 300s 并增加瞬断重试

## 修复
- fix(pkm): 放宽本地 ASR 单块请求超时至 300s 并增加瞬断重试

## 维护
- chore(release): open next train after v1.15.8 (#137)

## v1.15.8 — 2026-12-10

单条链接归档 clip-url、极简口令触发与文件名去 #话题防死链

## 新增
- feat(pkm): 新增单条链接归档 clip-url 与文件名去 #话题防死链

## 维护
- chore(release): open next train after v1.15.7 (#134)

## v1.15.7 — 2026-12-10

三稿真人感规范按实测完善：模板顺序、字数口径、互动词转述、配图枚举

## 维护
- docs(pkm): 按 11-23 实测反馈统一模板顺序、配音字数口径、互动词转述与配图枚举
- chore(release): open next train after v1.15.6 (#131)

## v1.15.6 — 2026-12-09

已购手机专享回放标记、三稿真人感规范、原声金句卡与 download-batch 误标防护

## 新增
- feat(pkm): 已购手机专享回放标记、三稿真人感规范、原声金句卡与配图 spec 文档

## 修复
- fix(pkm): 视频号未就绪或查询失败时 download-batch 停止，不再把免费回放误标为收费

## 维护
- chore(release): open next train after v1.15.5

## v1.15.5 — 2026-12-09

四件套三分夹规范、配音分幕与去水复刻门禁、零基础安装/微信重启引导及 README 补全

## 新增
- feat(pkm): 四件套三分夹规范、配音与复刻门禁、零基础引导与README补全 (#126)

## 维护
- chore(release): open next train after v1.15.4 (#125)

## v1.15.4 — 2026-12-09

视频号免费回放批量自动下载、二次配音稿口播门禁与 ASR 重复幻觉自动折叠

## 新增
- feat(pkm): 视频号批量自动下载、配音稿口播门禁与 ASR 重复幻觉折叠 (#122)

## 维护
- chore(release): open next train after v1.15.3 (#121)

## v1.15.3 — 2026-12-08

按月深度整理目录、高保真整理要求、二次配音稿与 YouTube 官方字幕采集支持

## 新增
- feat(pkm): 按月深度整理目录、二次配音稿与 YouTube 采集支持 (#119)

## 维护
- chore(release): open next train after v1.15.2 (#118)

## v1.15.2 — 2026-12-08

新增转写 --note 一键直跑、数据对比榜配图、路线卡语义色控与下载归位自动刷新总览

## 新增
- feat(pkm): 新增转写 --note 直跑、数据对比榜配图与归位自动刷新总览 (#116)

## 维护
- chore(release): open next train after v1.15.1 (#115)

## v1.15.1 — 2026-12-08

升级视频号专辑时间分类总览与转写流水线稳定性，并规范网络工程文档表述

## 新增
- feat(pkm): 升级视频号专辑时间分类总览与转写流程并规范网络术语 (#113)

## 维护
- chore(release): open next train after v1.15.0 (#112)

## v1.15.0 — 2026-12-08

新增微信视频号采集托管（soia-pkm-clip-wechat-channels）与本地音视频转写精修（soia-pkm-transcribe-media）技能

## 新增
- feat(pkm): 新增微信视频号采集托管与本地音视频转写精修技能 (#109)

## 维护
- chore(release): 提升 dev 列车版本至 1.15.0-SNAPSHOT（新增 2 个技能） (#110)
- chore(release): open next train after v1.14.2 (#108)

## v1.14.2 — 2026-11-18

瘦身 26 个 SKILL.md 并外提公众号批量路线参考

## 维护
- refactor(skills): slim 26 SKILL.md files for strong models and extract wechat routes (#106)
- chore(release): open next train after v1.14.1 (#105)

## v1.14.1 — 2026-11-17

为 clip-x 新增 X Article cover_media 提取，同步公众号多账号与健康检查 50 区说明及 README 常驻 Token

## 新增
- feat(pkm): extract X Article cover_media in clip-x and refresh README/skill docs (#103)

## 维护
- chore(release): open next train after v1.14.0 (#102)

## v1.14.0 — 2026-11-16

微信公众号抓取支持多账号配置，健康检查支持可扩展 50 区根目录与安装说明补全

## 新增
- feat(pkm): add multi-account support for clip-wechat-account and extensible 50-roots for lint_vault (#99)

## 维护
- chore(release): bump dev train to 1.14.0-SNAPSHOT (#100)
- chore(release): open next train after v1.13.1 (#98)

## v1.13.1 — 2026-11-11

一处跨仓引用改指新位置；技能功能不变

## 维护
- `soia-pkm-clip-x-profile` 0.3.2：X 导入契约的引用路径改为 `soia-open-cwork-office-skills`（`soia-media-generate-article-image` 已于 2026-11-11 原名并入该仓）

## v1.13.0 — 2026-11-11

下线 4 个没有使用痕迹的技能（31 → 27），清掉失效链接与对已下线技能的引用

## 移除
- 删除 `soia-pkm-bootstrap-vault-ima`、`soia-pkm-transform-obsidian-pdf`、`soia-pkm-transform-article-ppt`、`soia-pkm-reading-plan`；旧入口不留别名

## 维护
- 其余 27 个技能的功能、名字与 description 不变
- `soia-pkm-transform-article-visual` 的 `provider=open-design` 改为依赖用户自备的 Open Design 环境，不再把已下线的工程域技能列为可选依赖
- `soia-pkm-alipan-curator` 的排期方法说明不再指向已下线技能
- README 中英与专家人设里「环境安装」一句去掉已失效的仓库链接，改为按各工具官方文档；数量与能力描述同步到 27 个技能

## v1.12.5 — 2026-11-11

安装说明改为项目最小安装，修正失效的技能名引用；技能功能、名字与脚本不变

## 维护
- 安装说明默认项目、明确宿主、单技能；不再教 `-g -a '*' -y`
- 旧名 `soia-pkm-compose-article-draft`、`soia-pkm-publish-wechat-draft` 改指现名 `soia-media-*`；已不存在的 `soia-pkm-transform` 改指 `soia-pkm-transform-*` 家族

## v1.12.4 — 2026-09-14

交付渐进加载仓库规则：缩小常驻指令与强制读取范围，保留安全、权限、测试及正式发布门禁；技能正文与行为不变。

## v1.12.3 — 2026-09-14

缩小知识库整理范围，沿用已批准计划，保留删除、覆盖与非侵入式健康检查边界。

## 修复
- fix(skills): narrow scope and reuse approved plans (#84)

## 维护
- chore(release): open next train after v1.12.2 (#83)

## v1.12.2 — 2026-09-07

Clarify instruction autonomy and preserve explicit approval gates

## 维护
- docs: clarify scoped autonomy and preserve approval gates (#81)
- chore(release): open next train after v1.12.1 (#80)

## v1.12.1 — 2026-09-01

新增深度 PDF 入口解析与安全下载，修复 X 正文短链展开和译文去重

## 新增
- feat(pkm): add deep PDF URL archiving and expand X links (#78)

## 维护
- chore(release): open next train after v1.12.0 (#77)

## v1.12.0 — 2026-09-01

公众号归档去重归一化与显式拦截识别、知识库地图 --full 逐条列出、clip-web 工具链与译文规范

## 修复
- fix(pkm): 公众号归档去重归一化 + 显式拦截识别；feat: 地图 --full 逐条显示 (#75)
- fix(pkm): cover writing structure and assets (#74)

## 维护
- chore(release): open next train after v1.11.1 (#73)

## v1.11.1 — 2026-08-21

为 Obsidian Bases 补齐可验证的目录边界，并同步初始化、书库与馆藏技能规范。

## 修复
- fix(pkm): scope Bases to vault directories (#71)

## 维护
- chore(release): open next train after v1.11.0 (#70)

## v1.11.0 — 2026-08-21

新增可在 Obsidian 内直接播放的播客归档，并为 MOC 单篇增量与全量重建增加安全门禁。

## 新增
- feat(pkm): archive playable podcasts and guard MOC rebuilds (#67)

## 维护
- chore(release): target pkm vault 1.11.0 (#68)
- chore(release): open next train after release

## v1.10.0 — 2026-08-06

bootstrap/lifecycle 规则对齐、归档证据生命周期、config 归位 assets、安装章节三宿主覆盖

## 新增
- feat(pkm): enforce five-stage knowledge intake contract (#57)
- feat(pkm): chain single-article capture into organize (#56)

## 修复
- fix(pkm): align bootstrap and lifecycle rules (#58)
- fix(metadata): real timestamps from git history (was 00:00:00) (#54)

## 维护
- chore(release): feat 在列,版本列车提为 next-minor
- chore(skills): config.example.yml 归位到 assets/ (#64)
- chore(skills): 补上安装章节改动遗漏的版本 bump (#63)
- docs(skills): 安装章节补齐三个一等宿主 (#62)
- docs(pkm): codify archive evidence lifecycle
- docs(agents): branch off main; releases fast-forward dev onto main (#61)
- docs(pkm): harden vault organization and search contracts (#55)
- chore(release): switch dev train to patch level (#53)
- chore(release): reopen version train (missed after last release) (#52)

## v1.9.0 — 2026-08-03

lint_vault 校验加固

## 新增
- feat(pkm): land governance continuation (query search, clip-x-profile, contracts) (#43)

## 修复
- fix(maintain-vault-health): lint_vault 校验加固 (#48)

## 维护
- docs(changelog): seed with current release baseline (#47)
- chore(release): open next train after v1.8.0 (#46)
- release: finalize v1.8.0 (drop -SNAPSHOT) (#44)
- docs(agents): dev-branch integration workflow (#42)
- chore(release): open dev branch — audit on dev, version train 1.7.0-SNAPSHOT

## v1.8.0 — 2026-08-02

vault 治理收官：检索改进、生命周期契约与新技能 clip-x-profile。
