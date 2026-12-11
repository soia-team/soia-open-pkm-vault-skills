---
name: soia-pkm-compliance-gate
description: 发布前多平台合规体检与境内外分流脱敏门禁：按境内平台（公众号/小红书/视频号/抖音）与海外平台（X/YouTube）不同尺度，扫描时政红线、金融保险合规、广告法极限词与隐私泄露风险，输出红黄绿分流结论与逐句境内安全改写建议。触发：「合规体检」「能不能发国内」「境内外分流」「公众号发前检查」「金融保险合规检查」
dependencies:
  optional:
    - soia-pkm-transcribe-media
    - soia-pkm-clip-youtube
    - soia-pkm-clip-wechat-channels
version: 1.0.0
created_at: 2026-12-11 20:11:00
updated_at: 2026-12-11 20:11:00
created_by: gemini-4-neon
updated_by: gemini-4-neon
---

# soia-pkm-compliance-gate

面向多平台内容发布的**境内外合规分流与脱敏体检门禁技能**。在推公众号草稿箱、发小红书/视频号或海外 X/YouTube 前，机械化扫描四类高危风险，直接判定「全平台直发 / 脱敏改写后发国内 / 严禁发境内」，保护主号不被限流、删文或封禁。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 判断一篇稿子能不能直接发国内公众号/小红书 | 运行 `scripts/compliance_gate.py check` 扫描 4 大风险维度，给出红/黄/绿分流判决 | 各平台（公众号/小红书/视频号/海外 X）放行矩阵与逐行命中清单 |
| 把带锋利表达的海外/宏观素材改成境内安全科普稿 | 标出每一处境内高危词、金融保险违规词与广告法极限词，并给出中性替换建议 | 逐句替换对照表，确认后生成境内安全版草稿 |
| 严防保险/财经垂直号踩监管与限流红线 | 开启 `--industry insurance-finance` 金融保险专项规则（拦截保本/稳赚/爆雷/绝对收益等禁词） | 零违规、可直接进草稿箱的合规终稿 |

### 客户如何使用

- 「帮我给这篇文章跑一遍合规体检，看看能不能发国内公众号『猿保笔记』。」
- 「按保险和金融合规标准检查这篇草稿，标出所有高危词并给境内安全替换方案。」

```bash
python3 scripts/compliance_gate.py check \
  --file "<待检查文章.md>" \
  --industry insurance-finance --json
```

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-compliance-gate`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

- **强依赖**：Python `3.10+`（纯标准库，零第三方依赖）。

### 私密信息与中间数据

- 纯本地只读扫描，不上传待检稿件至任何外部接口；不记录、不回显个人手机号/微信号等隐私明文，仅报告行号与类型。

### 日志与完成回执

每次体检返回结构化 JSON 回执，包含：总体分流结论（`GREEN_ALL` / `YELLOW_REWRITE_FOR_CN` / `RED_BLOCK_CN`）、各平台建议矩阵、四类风险命中计数与逐行替换建议。

## 验证

- **离线单测**：`python3 -m unittest tests/test_pkm_compliance_gate.py` 校验绿/黄/红三档判决、金融保险专项规则与极限词检测。
