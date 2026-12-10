# 配图 JSON spec 字段说明（`scripts/render_curated_visuals.py`）

一份 spec 对应一组配图，各区块都可选，存在几个就按下面顺序输出几张（编号按实际张数从 `00` 连续递增）：全篇思维导图 → 原声金句卡 → 核心逻辑全景图 → 核心数据对比榜 → 行动路线与决策框架。按内容挑选，不必每期四张齐全。

```bash
python3 scripts/render_curated_visuals.py --spec <spec.json> --out-dir <album-dir>/_配图/<slug>
# 只看排版不出图：加 --html-only
```

列表超过上限会直接报错并指出字段，不会再悄悄丢掉多出的项；超了就合并或删减后重跑。出图后仍需逐张目检：截断、重叠、越界、孤字。

## meta（所有图共用）

| 字段 | 说明 |
|---|---|
| `speaker` | 主讲人 |
| `date` | 日期 |
| `title` | 思维导图缺省标题 |
| `footer_note` | 页脚提示，口述推算类内容建议写「数据与判断为主讲人口述推算，重要决策请独立核验。」，避免和默认「以官方统计为准」矛盾 |

## mindmap（必有分支）

| 字段 | 说明 |
|---|---|
| `title` / `subtitle` | 图标题与副标题 |
| `root_tag` / `root_title` / `root_subtitle` | 中心节点 |
| `branches[]` | 非空；每项 `{title, subtitle, items[{key, value}]}`，条数不设上限，图高随之增长 |

## quote_card（原声金句卡）

| 字段 | 上限 | 说明 |
|---|---:|---|
| `title` / `subtitle` | — | 缺省标题「这一期最想让你记住的话」 |
| `quotes[]` | 4 | `{text, context?}`；第 1 句做大字主视觉，其余并排；`text` 必须是原话（只去口癖错字），每句建议 ≤ 24 字以免换行太多；`context` 用一句话交代说这句话的场景 |

## overview（全景图）

| 字段 | 上限 | 每项结构 |
|---|---:|---|
| `title` / `subtitle` | — | 文本 |
| `kpis[]` | 4 | `{number, label, sub}` |
| `stages[]` | 4 | `{step?, title, bullets[]}` |
| `frameworks[]` | 4 | `{title, desc}` |
| `reading_notes[]` | 4 | `{label, text}` |

## data_board（数据对比榜）

| 字段 | 上限 | 每项结构 |
|---|---:|---|
| `title` / `subtitle` | — | 文本 |
| `groups[]` | 2 | `{title, badge, unit?="%", max_value?=100, rows[{label, value, display?, note?, tone?}]}`（`tone` 取 `danger` / `warn` / `info` / `success` / `neutral`，缺省 `info`）；条宽 = `value / max_value`，绝对人数等非百分比数据务必设 `max_value` |
| `takeaways[]` | 4 | `{label, text}` |

## roadmap（行动路线）

| 字段 | 上限 | 每项结构 |
|---|---:|---|
| `title` / `subtitle` | — | 文本 |
| `top_title` / `top_badge` | — | 上半区标题与徽标 |
| `top_steps[]` | 4 | `{tag?, title, desc}` |
| `tiers_title` / `tiers_badge` | — | 下半区标题与徽标 |
| `tiers[]` | 3 | `{title, badge, hint, bullets[], footer, tone?, bullet_style?}`；`tone` 取 `danger` / `warn` / `info` / `success`（缺省按顺序 danger、info、success）；`bullet_style` 取 `check`（✓）或 `cross`（✗），缺省随 tone：`danger` 显示 ✗，其余显示 ✓，所以「上策」这类正面卡片若用了 `danger` 色，要显式写 `bullet_style: "check"` |
| `avoid_pills[]` / `focus_pills[]` | — | 短语字符串 |
