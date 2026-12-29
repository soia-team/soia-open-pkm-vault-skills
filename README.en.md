<div align="center">

<img src="assets/icon.png" width="88" alt="">

# SOIA Open PKM Vault Skills

**Stop hoarding links you never reopen — turn scattered material into usable knowledge**

Local Markdown, no platform lock-in; 30 featured skills (full list in [`skills/README.md`](skills/README.md)) spanning Capture → Transcribe → Organize → Distill → Transform → Audit

[中文](README.md) · English · [Skill Index](skills/README.md) · [Changelog](CHANGELOG.md) · [Ecosystem Portal](https://github.com/soia-team/soia-open-skills)

<p align="center">
  <img alt="plugin version" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsoia-team%2Fsoia-open-pkm-vault-skills%2Fmain%2F.claude-plugin%2Fplugin.json&query=%24.version&label=plugin&color=F5A623&prefix=v">
  <img alt="skills" src="https://img.shields.io/badge/skills-30-brightgreen">
  <img alt="hosts" src="https://img.shields.io/badge/hosts-Claude%20%C2%B7%20Codex%20%C2%B7%20WorkBuddy-8A2BE2">
  <img alt="always-on cost" src="https://img.shields.io/badge/always--on-~2.4k%20tok-lightgrey">
  <img alt="license" src="https://img.shields.io/github/license/soia-team/soia-open-pkm-vault-skills?color=blue">
</p>

</div>

---

## What it solves

The more diligently you save, the faster it gathers dust. What is missing is not another bookmark folder — it is **a local pipeline from multi-source material coming in to usable outputs coming out**.

```mermaid
flowchart LR
    A["Web · WeChat · X · Rednote<br/>Douyin · Channels · YouTube<br/>GitHub · Cloud Drives · WeRead"] --> B["Capture & Transcribe<br/>unified vault ingest<br/>local zero-token ASR"]
    B --> C["Organize & Catalog<br/>metadata · backlinks · MOC<br/>album overview · Bases"]
    C --> D["Curate & Distill<br/>illustrated deep notes · voiceover<br/>analysis · opinions · translation"]
    D --> E["Transform<br/>infographics · long images<br/>quizzes · flashcards · podcasts"]
    C -.periodic.-> F["Health audit<br/>links · numbering · vault map"]
```

## Typical end-to-end workflows

| Scenario | Recommended skill chain | Deliverables |
|---|---|---|
| **Long video / livestream to knowledge** | `clip-wechat-channels` (or YouTube / local media) → `transcribe-media` → `maintain-vault-health` | Linked 4-piece set: immutable verbatim transcript (+ errata) + `10_去水复刻` 1:1 cleaned transcript + `20_配音稿` modular voiceover + `30_深度整理` illustrated outline (mind map & infographics) + album `.base` + optional verified NAS archive |
| **Reading to original opinion** | `clip-web` / `clip-wechat-article` / `clip-x` → `organize-article-moc` → `interpret-article-analysis` → `distill-article-opinion` → `transform-article-visual` | Normalized article library + two-level MOC + standalone AI analysis + your own opinion via Socratic questioning + long image/poster |
| **Cloud drives, docs & reading library** | `alipan-curator` / `baidu-netdisk-ops` / `clip-drive` / `library-weread-sync` → `query-vault` | Catalog indexes, searchable extracted docs, WeRead highlights sync, read-only evidence-ranked vault search |
| **Zero-to-one Obsidian vault** | `bootstrap-vault-base` → `bootstrap-vault-obsidian` → `manage-vault-lifecycle` → `log-agent-sessions` | Neutral Markdown scaffold + Obsidian Bases/CSS merge + minimal AI session change snapshots |

## 30 featured skills

### 01 Build and maintain　`Requirements and conventions → local vault structure`

| Skill | Responsibility | Ready |
|---|---|:-:|
| [`soia-pkm-bootstrap-vault-base`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-bootstrap-vault-base.md) | Initializes a neutral Markdown vault skeleton and the PKM loop | ✅ |
| [`soia-pkm-bootstrap-vault-obsidian`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-bootstrap-vault-obsidian.md) | Configures an existing vault as an Obsidian consumer (Bases / CSS / link format) | ✅ |
| [`soia-pkm-maintain-vault-health`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-maintain-vault-health.md) | Read-only health checks, 20/50-zone directory numbering audits (with extensible 50-zone roots), vault maps and weekly reports | ✅ |
| [`soia-pkm-manage-vault-lifecycle`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-manage-vault-lifecycle.md) | Workbench, Inbox, evidence and archive lifecycle | ✅ |
| [`soia-pkm-log-agent-sessions`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-log-agent-sessions.md) | Minimal AI session change snapshots without storing full private chats | ✅ |
| [`soia-pkm-query-vault`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-query-vault.md) | Read-only search across Markdown, requirements, code and attachments; distinguishes filename, extracted-text and OCR hits with source ranking | ✅ |

### 02 Multi-source capture & media transcription　`Links · accounts · files · media → structured material & curated notes`

| Skill | Responsibility | Ready |
|---|---|:-:|
| [`soia-pkm-clip-web`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-web.md) | Archives a web page, blog article or public podcast (with shownotes & audio) | ✅ |
| [`soia-pkm-clip-wechat-article`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-wechat-article.md) | Archives a single WeChat Official Account article and its images | ✅ |
| [`soia-pkm-clip-wechat-account`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-wechat-account.md) | Bulk-archives published articles from accounts you manage (official API / backend / Cookie routes, multi-account config, and URL deduplication) | 🟡 |
| [`soia-pkm-clip-x`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-x.md) | Archives an X post, thread or Article (with `t.co` expansion, Article cover media extraction and optional Telegram sync) | 🟡 |
| [`soia-pkm-clip-x-profile`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-x-profile.md) | Researches a public X profile with time/topic/media filters, producing summaries or an explicitly requested image Prompt Deck | 🟡 |
| [`soia-pkm-clip-rednote`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-rednote.md) | Archives a Rednote text or video note (zero third-party dependencies) | ✅ |
| [`soia-pkm-clip-douyin`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-douyin.md) | Archives a Douyin video and keeps a local media index | ✅ |
| [`soia-pkm-clip-wechat-channels`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-wechat-channels.md) | Manages local WeChat Channels capture + physical-NIC anti-loop relay, full creator catalog sync, batched free-replay download queuing (skipping paid items), time/category overviews + `.base` views and MP4 ingestion | 🟡 |
| [`soia-pkm-transcribe-media`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-transcribe-media.md) | Universal media-to-knowledge pipeline (WeChat Channels / YouTube official subtitles / local files): local zero-token `Qwen3-ASR` chunked transcription (with repetition-loop collapsing) → online strong-model audit + monthly illustrated curated notes + 4 magazine visuals + clean voiceover script lint + verified NAS archival | 🟡 |
| [`soia-pkm-clip-github-repo`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-github-repo.md) | Archives a GitHub repo as a local upstream research clone, project card and research note scaffold | ✅ |
| [`soia-pkm-clip-drive`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-clip-drive.md) | Bulk-imports PDFs, Word, spreadsheet and presentation files; images require explicit OCR | ✅ |
| [`soia-pkm-alipan-curator`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-alipan-curator.md) | Plans and organizes Alipan resources into a catalog index, incremental Excel table and study guide | 🟡 |
| [`soia-pkm-alipan-drive-ops`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-alipan-drive-ops.md) | Alipan login, explicit dual-drive browsing and atomic file operations (backing `curator`) | 🟡 |
| [`soia-pkm-baidu-netdisk-ops`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-baidu-netdisk-ops.md) | Baidu Netdisk official CLI adapter for login, transfers, atomic ops and read-only JSONL scans | 🟡 |

### 03 Reading and organization　`Material · books · progress → an ordered vault and reading board`

| Skill | Responsibility | Ready |
|---|---|:-:|
| [`soia-pkm-organize-article-moc`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-organize-article-moc.md) | Metadata normalization, topic backlinks and incremental/full two-level MOC sync | ✅ |
| [`soia-pkm-library-book-catalog`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-library-book-catalog.md) | Maintains the book catalog, reading queue and dashboards purely locally | ✅ |
| [`soia-pkm-library-weread-sync`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-library-weread-sync.md) | Syncs WeRead shelves, finished books and highlights | 🟡 |

### 04 Understanding and distillation　`Long reads · papers · foreign text → summaries, opinions, translations`

| Skill | Responsibility | Ready |
|---|---|:-:|
| [`soia-pkm-interpret-article-analysis`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-interpret-article-analysis.md) | Produces a standalone AI interpretation so you can judge whether to read closely | ✅ |
| [`soia-pkm-distill-article-opinion`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-distill-article-opinion.md) | Socratic questioning until *you* articulate your own take into the personal view section | ✅ |
| [`soia-pkm-extract-vault-knowledge`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-extract-vault-knowledge.md) | Preserves sources and evidence boundaries while extracting stable knowledge from reports, logs and legacy material | ✅ |
| [`soia-pkm-translate-article-zh`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-translate-article-zh.md) | Three-tier translation (quick / normal / refined) with mechanical chunking; never overwrites the original | ✅ |

### 05 Transformation　`Organized knowledge → long image · infographic · study material`

| Skill | Responsibility | Ready |
|---|---|:-:|
| [`soia-pkm-transform-article-visual`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-transform-article-visual.md) | Turns an article into long images, infographics, posters and covers (local HTML/CSS screenshot by default) | ✅ |
| [`soia-pkm-transform-article-notebooklm`](https://github.com/soia-team/soia-open-skills/blob/main/docs/skills/soia-pkm-transform-article-notebooklm.md) | Turns an article into quizzes, flashcards, mind maps and podcasts via NotebookLM | 🟡 |
| [`soia-pkm-write-tech-article`](./skills/soia-pkm-write-tech-article/) | Writes repo-agnostic engineering tech articles (postmortems, architecture deep dives, benchmarks) with clear title formulas, 7 required elements, scope-sized length, and visual evidence | ✅ |

✅ Works right after install　🟡 Needs local tools, login sessions or API keys; run the built-in `doctor` check first to see what is missing

## Prerequisites quick reference (🟡 skills)

| Skills | External tools / credentials | Notes & setup references |
|---|---|---|
| `clip-wechat-channels` | `wx_video_download` (`ltaoo/wx_channels_download`, `MIT + Commons Clause v1.0`) + Desktop WeChat + user-trusted local root cert | Step-by-step install, cert trust & WeChat restart guide in [setup-onboarding.md](skills/soia-pkm-clip-wechat-channels/references/setup-onboarding.md); anti-loop topology in [service-topology.md](skills/soia-pkm-clip-wechat-channels/references/service-topology.md) |
| `transcribe-media` | `ffmpeg` / `ffprobe` + OpenAI-compatible local ASR (default SoiaDeck `omlx` + `Qwen3-ASR-1.7B-bf16`); optional Playwright / `yt-dlp` | Runtime & model wakeup in [omlx-runtime.md](skills/soia-pkm-transcribe-media/references/omlx-runtime.md); YouTube subtitle ingest in [youtube-ingest.md](skills/soia-pkm-transcribe-media/references/youtube-ingest.md) |
| `clip-wechat-account` | Official API / backend endpoint / Cookie session (pick one) | Multi-account config lives under `~/.config/soia-skills/`; secrets never enter git |
| `clip-x` / `clip-x-profile` | Single public post uses fxtwitter with zero config; profile research or Telegram sync needs credentials | Injected via environment variables per each `SKILL.md` |
| `alipan-*` / `baidu-netdisk-ops` | `aliyunpan` / `bdpan` official CLI sessions | Sessions stay in official tools; skills only execute bounded ops & read-only scans |
| `library-weread-sync` | `weread-skills` + `WEREAD_API_KEY` | Read-only shelf and highlight sync |
| `transform-article-notebooklm` | NotebookLM account session | Relies on external NotebookLM environment |

## Install

Any of three hosts. Installing the domain plugin brings every skill in this repo at once.

Publishing and local installation are separate: the default is one skill for one project and one explicit host. Global, whole-domain or all-host scope requires an explicit choice and a dry-run first; publishing never syncs to local hosts automatically.

```bash
claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia
```

```bash
codex plugin marketplace add soia-team/soia-open-skills && codex plugin add soia-pkm-vault@soia
```

WorkBuddy is a desktop app with no CLI, so a skill does the work — tell your agent "install into WorkBuddy", or run:

```bash
python3 <soia-open-skills>/skills/soia-meta-skill-release/scripts/install_workbuddy_experts.py soia-pkm-vault
```

Restart the client, then summon **Soia · 知识库管家** under Experts → My Experts.

> **Always-on cost ~2.4k tok**. `claude plugin disable soia-pkm-vault@soia` drops it to zero; enable it again on a writing day.
> Single skill, project scope: `npx skills add soia-team/soia-open-pkm-vault-skills -a <explicit-host> -s <skill-name>` (works with any skills.sh-compatible host; add `-g` only when you explicitly choose a global install). Pick this or the domain plugin, not both, so the index is not duplicated.

## Repository layout & docs

| Path | Purpose |
|---|---|
| [`skills/`](./skills/) | Source directories for all skills in this repo (see generated `skills/README.md` for the full count); `SKILL.md` is the single cross-agent source of truth |
| [`skills/README.md`](./skills/README.md) | Machine-generated catalog index from `scripts/generate_skill_catalog.py` (do not hand-edit) |
| [`SKILL_SPEC.md`](./SKILL_SPEC.md) | Authoring, frontmatter, audit and acceptance contract |
| [`DATA_STORAGE_SPEC.md`](./DATA_STORAGE_SPEC.md) | Unified config (`~/.config/soia-skills/`), state/cache/temp isolation and privacy rules |
| [`CHANGELOG.md`](./CHANGELOG.md) | Formal release history (synced with GitHub Releases) |
| [`CONTRIBUTING.md`](./CONTRIBUTING.md) | Branching, PR, audit and release workflow |
| [`SECURITY.md`](./SECURITY.md) · [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) | Security disclosure policy and third-party notices |

## What it does not do

- **Does not host your vault.** Everything stays in your own local directory; this repo only provides the skills that operate on it.
- **Does not write your opinions.** Interpretation produces material for you to judge; opinion distillation asks questions until you say it yourself, keeping the personal view section empty.
- **Does not store credentials or signed CDN links.** WeRead, WeChat, X, Alipan and Baidu Netdisk sessions stay in their official flows; short-lived signed media URLs never enter git, vault notes or logs.
- **Does not bypass paywalls or host security boundaries.** Paid content is indexed as locked stubs only; `sudo`, root certificate trust, firewall changes and global tool installs remain explicit user actions.

## Contributing & verification

Before committing a skill change:

```bash
python3 -m unittest discover -s tests -p 'test_*.py' \
  && python3 scripts/generate_skill_catalog.py --check \
  && python3 scripts/audit_skills.py --strict \
  && python3 scripts/generate_expert_manifest.py --check \
  && git diff --check
```

Full workflow in [CONTRIBUTING.md](./CONTRIBUTING.md) and the portal's [CONTRIBUTING.md](https://github.com/soia-team/soia-open-skills/blob/main/CONTRIBUTING.md).

## License

MIT — see [LICENSE](./LICENSE).
