---
name: soia-pkm-publish-feishu-wiki
description: 将 Obsidian 笔记、深度整理稿与配图按本地目录镜像推送到飞书 Wiki 知识库，并自动清洗双链语法、原位嵌入图片及维护索引目录。触发：「推送到飞书」「同步到飞书知识库」「发送到飞书文章」「归档到飞书 Wiki」
dependencies:
  optional:
    - soia-cwork-feishu-cli
version: 1.0.2
created_at: 2026-12-10 16:58:00
updated_at: 2026-12-23 12:30:00
created_by: claude sonnet 4.6
updated_by: gemini-4-hydrogen
---

# soia-pkm-publish-feishu-wiki

将本地 Obsidian Markdown 笔记（支持单篇笔记、视频号「去水复刻 + 深度整理」成组文稿、读书笔记等）按本地层级**单向镜像推送到飞书 Wiki 知识库**。核心解决四个痛点：目录树逐级对齐、Obsidian 专属语法清洗、本地配图原位嵌入、`00_索引目录` 导航维护。

> 与 `soia-cwork-feishu-cli` 的分工：`soia-cwork-feishu-cli` 专注**只读调研与飞书 → 本地备份**；本技能专注**本地 → 飞书 Wiki 发布与目录维护**，二者通过官方 `lark-cli` 协同工作，互不越界。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 把本地整理好的文章推到飞书 Wiki | 核验目标飞书节点权限与现有子节点，先列出拟建目录树供确认，再逐级补建缺失目录并写入正文 | 飞书 Wiki 目录树预览、各节点直达链接与创建结果 |
| 保留文章里的本地 PNG/JPG 配图 | 自动提取 Markdown 中的本地图片路径，通过 `docs +media-insert` 上传并用 `block_move_after` 移回正文原位 | 图文混排完整的飞书云文档（无占位符残留） |
| 去掉 Obsidian 专属语法杂质 | 自动剥离 YAML frontmatter、重复 H1、`==高亮==`、`[[双链]]`、末尾 `## 我的看法` / `## 关联`，并将 Callout 转为飞书可读引用块 | 排版干净、无死链的飞书阅读版 |
| 自动维护专辑/栏目索引页 | 在指定专栏节点下创建或更新 `00_索引目录`，汇总已推送期数的飞书互链表格 | 可点击跳转的总览目录页 |

### 客户如何使用

- 「把这个目录或这几篇整理稿推送到飞书 Wiki `<Wiki URL>` 下，先列目录给我确认。」
- 「把最新一期视频号的《去水复刻》和《深度整理》推送到飞书 `20_视频馆`，并更新 `00_索引目录`。」
- 「把这个 Markdown 文档（含本地配图）发布到飞书节点 `<node_token>`。」

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-publish-feishu-wiki`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

1. 已安装飞书官方 `lark-cli`（建议 `>= 1.0.69`）与 Python `3.10+`。
2. 已配置对目标飞书知识空间有读写权限的 `lark-cli` profile（如个人知识库应用 profile），且目标 Wiki 空间或节点已向该应用授权。

### 私密信息与中间数据

- 飞书应用凭证与 token 由官方 `lark-cli` 密钥链管理，绝不将 App Secret、access token、cookie、`open_id` 或本机绝对路径写入飞书正文、公共仓库或回复日志。
- 正文导入全部通过 `stdin`（`--content -`）内存直传，不产生临时 Markdown 中间文件。

### 日志与完成回执

推送完成后汇报：目标 `space_id` 与父节点、新建/复用的目录节点及飞书 Wiki 直达链接、每篇文档的 `revision_id` 与大纲校验结果、原位嵌入的图片数量及跳过/未验证项。

## 标准工作流（先核对 → 后确认 → 再写入）

### 第一步：核验飞书身份与目标节点

1. 用 `lark-cli profile list` 与 `lark-cli auth status --profile <profile> --json --verify` 核对身份就绪状态。
2. 用 `lark-cli drive +inspect --profile <profile> --as bot --url '<WIKI_URL>' --format json` 解析目标节点的 `space_id`、`node_token` 与 `title`。
3. 用 `lark-cli wiki +node-list --profile <profile> --as bot --space-id '<SPACE_ID>' --parent-node-token '<NODE_TOKEN>' --page-all --format json` 盘点目标节点下已有子节点，**绝不重复创建同名目录，也不静默覆盖已有文档**。

### 第二步：本地扫描与目录计划确认（默认门禁）

1. 检查待推送 Markdown 文件及引用的所有本地图片是否存在（`scripts/publish_to_feishu.py publish --dry-run`）。
2. 向用户展示：
   - 目标飞书空间 ID、父节点名称与 token；
   - 拟复用/新建的飞书目录层级树；
   - 待推送文稿清单及每篇内嵌的本地图片数量。
3. **等待用户明确确认后**再执行真实写入（若用户指令已明确授权直接增量推送，可直接执行）。

### 第三步：语法清洗、正文写入与图片原位嵌入

使用 `scripts/publish_to_feishu.py` 自动完成以下流程（也可按需分步调用）：

1. **Obsidian 语法清洗规则**：
   - 剥离顶部 YAML frontmatter（`--- ... ---`）；
   - 剥离与 Wiki 节点同名的首行 `# H1`（避免飞书文档标题与正文首行重复）及顶部 `> [!source]` 来源信息块；
   - 剥离末尾 Obsidian 专属区块（`## 我的看法`、`## 关联`、`## 线上模型校勘表`）及中间机器草稿区块（`## 图片文字解析（OCR）` / `## 图片文字解析`），防止未校对 OCR 乱码混入飞书阅读版；
   - 去除 `==...==` 高亮标记，保留内部加粗或文本；
   - 将 `> [!info]- ...` / `> [!tip] ...` / `> [!quote] ...` 等 Obsidian Callout 转为飞书可读引用标题（如 `> **💡 一句话总结**`）；
   - 将顶部关联导航中的 `[[...]]` 双链替换为飞书 Wiki 互链（若目标尚未推送则转为纯文本）。
2. **图片原位嵌入流程（核心技巧）**：
   - 清洗阶段将每张 Markdown 本地图片替换为唯一占位符 `@@IMG_00@@`、`@@IMG_01@@`……；
   - 通过 `stdin`（`--content -`）调用 `lark-cli docs +update --command overwrite --doc-format markdown` 写入正文（绕开 shell 转义及 cwd 限制）；
   - 切换工作目录至图片所在文件夹（满足 `lark-cli` 对 `--file` 必须为当前目录相对路径的安全校验），依次执行 `lark-cli docs +media-insert --file ./xxx.png --align center --caption "<alt>"` 获取返回的 `block_id`；
   - 调用 `lark-cli docs +fetch --scope full --detail with-ids` 查找每个 `@@IMG_XX@@` 的锚点 `block_id`；
   - 依次执行 `block_move_after` 将图片移至对应占位符之后，最后用 `block_delete` 批量清除所有占位符。

### 第四步：索引页维护与大纲复核

1. 若需要维护 `00_索引目录`，在专栏节点下复用或新建 `00_索引目录` 节点，使用 XML 富文本（`<callout>` + `<table>`）写入或追加已归档期数与飞书 Wiki 互链。
2. 对每篇新建/更新的飞书文档执行 `lark-cli docs +fetch --scope outline --doc-format markdown --format json`，核验 `revision_id > 1` 且章节大纲完整。

## 脚本用法速查

```bash
# 1. 只读预演：检查目标节点、规划目录树并校验本地文件与配图是否齐全
python3 <skill-path>/scripts/publish_to_feishu.py \
  --profile jinan \
  --space-id 7701189314599717911 \
  --root-node FT8awGHRIiyOMnkgU3UchLncnkg \
  --wiki-path "微信视频号/闫老师有温度的讲台/2026/12/30_深度整理" \
  --file "/path/to/note.md" \
  --dry-run

# 2. 真实推送（自动补建缺失目录、清洗语法、原位插图并做 outline 复核）
python3 <skill-path>/scripts/publish_to_feishu.py \
  --profile jinan \
  --space-id 7701189314599717911 \
  --root-node FT8awGHRIiyOMnkgU3UchLncnkg \
  --wiki-path "微信视频号/闫老师有温度的讲台/2026/12/30_深度整理" \
  --file "/path/to/note.md" \
  --on-exists skip
```

## 验证

- **离线 fixture 单测**：运行 `python3 -m unittest tests/test_pkm_publish_feishu_wiki.py`，基于 fixture 样本校验 YAML frontmatter 剥离、高亮/Callout/双链清洗及本地图片占位符提取。
- **线上前向测试（dry-run）**：推送前执行 `--dry-run` 校验目标节点权限、目录树规划与本地配图完整性，不写入远端。

## 注意事项

- `lark-cli docs +update` 在首次对空白 Wiki 文档执行 `overwrite` 时偶发返回 `degrade_code=1011` 提示，实际以紧随其后的 `docs +fetch --scope outline` 为准。
- `--on-exists` 默认建议为 `skip`（避免误覆盖）；仅在用户明确要求更新已有飞书文档时传入 `overwrite`。
