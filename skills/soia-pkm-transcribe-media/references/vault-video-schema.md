# 视频馆目录结构、Bases 视图与 NAS 归档规范

## 1. 通用目录约定（不含个人私库硬编码）

目标视频库根目录通过 `--videos-dir`、`OBSIDIAN_VIDEOS` 或私有 `config.yml` 注入（未配置时安全兜底为 `<vault>/Videos`）：

```text
<videos-dir>/
├── 视频馆.base                          # 跨平台、跨博主总视图
├── _模板/
│   └── 视频笔记模板.md
└── <平台>/                              # 如 微信视频号 / YouTube / B站 / 抖音
    └── <博主>/
        ├── 00_专辑总览.md               # 博主简介、精选深度整理入口、分类与时间折叠目录及嵌入 Base
        ├── <博主>.base                  # 单博主多视图表（默认首视图「精修与待办」，第 1 列 file.name，第 2 列 curated_note）
        ├── _配图/
        │   └── <YYYY-MM-DD-slug>/       # 深度整理稿嵌入的高清信息图 PNG（相对路径统一 ../../../_配图/...）
        └── <YYYY>/<MM>/
            ├── 深度整理/                # 👈 当月图文深度整理稿与可选二次配音稿归档于此，与原始骨架清晰分离
            │   ├── <YYYY-MM-DD>-<平台简称>-<标题>-深度整理.md
            │   └── <YYYY-MM-DD>-<平台简称>-<标题>-配音稿.md  # 可选：纯净口播/TTS 二次配音定稿
            └── <YYYY-MM-DD>-<平台简称>-<标题>.md            # 原始目录与只读完整逐字稿档案
```

## 2. 媒体分离与 NAS 转储策略

- **本地工作目录（不进 vault/git）**：默认 `~/Downloads/soia-pkm-transcribe-media/<平台>/<博主>/`（可经 `SOIA_MEDIA_WORK_DIR` 或采集技能目录配置覆盖），同时保留原始 `.mp4` 与 16kHz 轻量 `.mp3`。
- **共享磁盘 / NAS 归档**：不把实时 SMB 挂载耦合进抓取与转写；在局域网挂载就绪后运行：

```bash
python3 scripts/media_pipeline.py archive \
  --note <vault-note-path> \
  --archive-to <nas-mount-dir>/<平台>/<博主>
```

脚本会：
1. 校验源文件存在且计算 SHA-256（若笔记已记录 `media_sha256` 则比对一致性）；
2. 将 `.mp4` 与同茎 `.mp3` 复制到目标目录，并在目标侧重算 SHA-256 确认写入完整；
3. 原子回填笔记 frontmatter 中的 `archive_storage_path`；
4. 默认**不删除**本地文件；仅当用户明确授权并传入 `--delete-local` 且目标校验完全通过后才清理本地副本。

## 3. Obsidian Bases 点击规范

- 表格视图第 1 列必须使用 `file.name`（而非纯文本 `title`），保证每行在 Obsidian Bases 中可直接点击打开对应笔记。
- 原始笔记 frontmatter 增加 `curated_note: "[[<深度整理文件名>]]"`，并在 `.base` 第 2 列展示 `curated_note`，让用户在同一行里既能点进「原始逐字稿明细」，也能一键点进「图文并茂深度整理稿」。
- 原始笔记 `tags: [视频摘抄]`、深度整理稿 `tags: [视频精修整理]`，避免主回放列表出现重复行。
