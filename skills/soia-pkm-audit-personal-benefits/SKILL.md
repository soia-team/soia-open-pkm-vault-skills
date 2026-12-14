---
name: soia-pkm-audit-personal-benefits
description: 面向个人知识库的薪酬与五险一金合规核算技能：四源只读采集社保、公积金、个税与工资条，自动识别净额倒扣并按 7 月调基周期与封顶线精确核算少缴差额与逐月核平。触发：「算社保公积金差额」「核算五险一金少缴」「建个人薪酬档案」「个税社保对账」「审计社保基数」
version: 1.0.0
created_at: 2026-12-14 13:55:00
updated_at: 2026-12-14 13:55:00
created_by: gemini-4-neon
updated_by: gemini-4-neon
---

# soia-pkm-audit-personal-benefits

面向本地 Obsidian / Markdown 知识库的**个人薪酬档案建立与五险一金合规核算技能**。通过「四源只读采集 → 模块化私密落盘 → 净额倒扣还原 → 7 月调基周期法定少缴核算 → 逐月加总核平验算」的确定性流水线，沉淀可复核、可审计的个人薪酬与五险一金客观账目。

## 客户可读说明

### 这个技能可以做什么

| 客户想要 | 技能会做 | 客户能看到 |
|---|---|---|
| 建立一份长期可查的个人薪酬与社保公积金档案 | 引导四源只读采集，在知识库指定私密目录下按「1 总览 + 4 明细（+ 可选流水）」结构化落盘，强制标注 `sensitivity: private` | 清晰的模块化私密档案与跨源对账索引 |
| 排查单位是否按「净额倒扣」申报个税 | 运行 `scripts/audit_benefits.py`，自动识别 `declared_special_deduction == 0` 且存在实缴个人三险一金的月份，还原真实税前月薪并计算理论税后实发 | 逐月还原对照表与银行流水校验基准 |
| 精确核算历年社保与公积金少缴差额 | 按 7 月–次年 6 月调基周期，依据上年真实税前工资性总收入 ÷ 12 与当年城市 300% 封顶线取低值，用 `Decimal` 精确到分计算单位少缴与个人配套金额 | 分周期汇总表（区分「实测铁证段」与「早期保守估算段」） |
| 确保账目零误差、经得起官方对账单核验 | 支持 2020 疫情阶段性单位免征三险费率开关、自定义任意城市封顶线与费率段，并对官方年度/全周期合计行做 `0.00` 级别逐月核平验算 | 可直接贴入总览笔记的 Markdown 表格或结构化 JSON 回执 |

### 客户如何使用

- 「帮我建个人薪酬档案，核算一下近几年社保和公积金少缴了多少。」
- 「我已经导出了社保对账单、公积金明细和自然人电子税务局记录，帮我做个税社保对账并算社保公积金差额。」
- 「帮我审计社保基数，检查是否存在个税净额倒扣申报，输出汇总表。」

命令行直接运行确定性核算引擎：

```bash
python3 <skill-path>/scripts/audit_benefits.py \
  --input <audit_input.json> \
  --format md
```

### 依赖与安装

默认项目单技能：`npx skills add soia-team/soia-open-pkm-vault-skills -a <agent> -s soia-pkm-audit-personal-benefits`（`<agent>` 换成明确宿主；仅明确选择全局时加 `-g`）。整域需明确选择：`claude plugin marketplace add soia-team/soia-open-skills && claude plugin install soia-pkm-vault@soia`（Codex 用 `codex plugin add soia-pkm-vault@soia`）。**WorkBuddy** 使用[专家安装说明](https://github.com/soia-team/soia-open-skills/blob/main/docs/install/workbuddy.md)，不由 npx 代装。上述命令不构成安装或发布授权。

- **强依赖**：Python `3.10+`（纯标准库 `decimal` / `json` / `argparse` / `pathlib` / `dataclasses`，零第三方依赖）。
- **可选协作能力**：邮件检索（如已安装 `soia-cwork-imap-mail` 或用户已登录网页邮箱）用于查找 Offer、调薪通知与历史工资条；本地浏览器会话用于辅助用户只读导出官方明细。
- **私有配置（可选）**：如需固定本机默认城市或私密落盘目录，可放在 `~/.config/soia-skills/soia-pkm-audit-personal-benefits/config.yml`（环境变量覆盖：`SOIA_PKM_AUDIT_BENEFITS_CONFIG_FILE`）。

### 私密信息与中间数据

- **最高隐私红线**：所有个人姓名、身份证号、工号、公司全称、薪资金额、个税与银行流水均属于高度敏感私密数据。落盘至知识库时**必须**在 frontmatter 标注 `sensitivity: private`，并提示用户将其排除在公开 Git 仓库、云端同步或公开分享之外。
- **严禁绕过登录与风控**：访问社保、公积金、自然人电子税务局或网银时，遇到实名认证、扫码、人脸识别、短信验证码或图形验证码，**必须暂停并交由用户本人操作**，严禁尝试自动化绕过、抓取未授权接口或保存用户账号密码/Cookie。
- **脚本零落盘默认**：`scripts/audit_benefits.py` 默认仅读写用户显式指定的 `--input` 并输出至 stdout（不落盘中间临时文件）；仅当用户显式传入 `--output <path>` 时才写入目标路径。

### 日志与完成回执

每次核算完成后向用户汇报：
1. 采集覆盖范围（四源各自覆盖起止年月与缺失项）；
2. 净额倒扣检测结果（命中月份数、还原前后年薪差异）；
3. 分段核算结果（「实测铁证段」与「早期保守估算段」分别列示单位少缴公积金、单位少缴社保、个人配套金额）；
4. 逐月加总核平验算结论（`PASS` 或具体不平差额与定位项）；
5. 知识库私密档案落盘路径及 `sensitivity: private` 检查结果。

---

## 一、四源只读采集 SOP

所有采集严格遵守**只读原则**，由用户本人完成登录授权或直接提供导出的 PDF / CSV / 截图：

1. **当地社保权益平台**（如各省市人社网上服务平台、电子社保卡）：
   - 采集全历史逐月缴费基数与五险（养老、医疗/生育、失业、工伤）单位/个人实缴明细；
   - 同步获取历年《社会保险个人权益记录（年度对账单）》，用于逐月加总核平。
2. **住房公积金平台**（如各地住房公积金网厅 / 全国住房公积金小程序）：
   - 采集全历史逐月缴存基数、单位/个人缴存比例（如 12% / 5%）与月缴存额；
   - 同步获取年度对账单或全周期合计行，用于核平验算。
3. **自然人电子税务局**（个人所得税 APP / 网页端「收入纳税明细查询」）：
   - **列表 + 详情一次拿全**：不仅记录列表页的「收入额」与「已申报税额」，必须点开详情页记录**专项扣除（三险一金）**、减除费用与专项附加扣除；
   - 严格拆分四类口径：① 本单位正常工资薪金；② 单独计税全年一次性奖金（年终奖）；③ 外部单位劳务报酬/稿酬等（**不计入**本单位调基分子）；④ 历年年度综合所得汇算清缴记录。
4. **Offer / 调薪 / 工资条邮件 + 可选银行工资流水**：
   - 可联动 `soia-cwork-imap-mail`（只读检索）或由用户在已登录网页邮箱中定位入职 Offer、历次调薪邮件、奖金通知与电子工资条；
   - 如提供银行代发工资流水，填入 `actual_bank_net` 字段即可与引擎计算的 `theoretical_net_pay` 自动逐月比对。

---

## 二、模块化隐私落盘规范

在用户指定的知识库私密目录（如 `<vault-private-dir>/薪酬与五险一金/`，由用户指定路径，不在本技能硬编码）按「1 个总览汇总 + 4 个逐月明细 + 1 个可选流水」落盘：

| 文件名 | 定位 | 必备 Frontmatter |
|---|---|---|
| `00_在职与薪酬总览（汇总）.md` | 单一汇总入口：调基周期核算表、净额倒扣结论、核平状态与证据索引 | `sensitivity: private` |
| `10_Offer与调薪奖金明细.md` | 合同/Offer、历次调薪、绩效与年终奖台账 | `sensitivity: private` |
| `20_个税与收入明细.md` | 自然人电子税务局逐月列表 + 详情、年度汇算与净额倒扣标记 | `sensitivity: private` |
| `30_社保缴费明细.md` | 逐月社保基数、五险单位/个人实缴与年度对账单核平记录 | `sensitivity: private` |
| `40_公积金缴存明细.md` | 逐月公积金基数、缴存比例、单位/个人缴存额与年度核平记录 | `sensitivity: private` |
| `50_银行流水对账明细.md`（可选） | 银行代发实发金额与 `theoretical_net_pay` 逐月差额核对 | `sensitivity: private` |

所有文件头均须包含：

```yaml
---
title: <文档标题>
sensitivity: private
sync_policy: local_only_no_public_git
updated: <YYYY-MM-DD>
---
```

---

## 三、核心财务审计方法论

### 1. 识别并还原「个税净额倒扣申报」

部分用人单位在申报个税时，将个人承担的三险一金提前从「申报收入」中扣除，同时在个税详情页将「专项扣除（三险一金）」填报为 `0.00`。若直接用申报收入计算上年平均工资，会系统性低估法定缴费基数。

确定性判定与还原规则（由 `scripts/audit_benefits.py` 机械执行）：
- **命中净额倒扣**：当 `declared_special_deduction == 0` 且 `actual_personal_3x1j > 0` 时：
  - 真实税前月薪：`restored_gross_salary = declared_salary + actual_personal_3x1j`
  - 理论税后实发：`theoretical_net_pay = declared_salary - declared_tax - other_deductions`
- **正常全额申报**：当 `declared_special_deduction > 0`（或无个人三险一金）时：
  - 真实税前月薪：`restored_gross_salary = declared_salary`（绝不重复加回）
  - 理论税后实发：`theoretical_net_pay = declared_salary - actual_personal_3x1j - declared_tax - other_deductions`

### 2. 法定调基周期与封顶线核算

- **调基周期**：默认按每年 `7 月 – 次年 6 月`（`cycle_year-07` 至 `(cycle_year+1)-06`），以上一自然年度本单位真实税前工资性总收入（`restored_gross_salary + annual_bonus`，**不含外部劳务**）÷ `12`（或上年在职月数），与当年城市官方 300% 封顶线取低值作为法定基数。
- **内置与自定义规则**：脚本内置 `beijing` 2017–2026 官方社保与公积金封顶线预设及 2020-02~2020-12 疫情阶段性单位免征三险（养老/失业/工伤免征，保留医疗）规则开关；其他城市或特殊企业规模（如大型企业减半征收）可通过输入 JSON 中的 `city_caps` 与 `rate_segments` 精确覆盖。
- **逐月精确计算**：全链路采用 `Decimal` + `ROUND_HALF_UP` 精确到分（`0.01`），按月匹配费率后加总，杜绝浮点误差。

### 3. 区分「实测铁证段」与「早期保守估算段」

- **`verified`（实测铁证段）**：具备完整逐月个税详情、社保/公积金官方明细且逐月加总核平通过的周期。
- **`estimated`（早期保守估算段）**：因早期个税系统改版或历史记录缺失，需依据 Offer/调薪或保守口径估算上年度收入的周期。
- 两段在 JSON 与 Markdown 报表中**必须分开小计、绝不混淆**。

### 4. 客观财务核算边界声明

本技能及脚本仅基于用户提供的客观凭证执行**算术核算、口径还原与账目核平**，不构成法律意见、仲裁胜诉承诺或行政执法结论。实际追缴时效、地区实操口径与补缴流程请以当地人社部门、住房公积金管理中心及专业劳动法律师意见为准。

---

## 四、输入 Schema 速查与执行示例

`audit_benefits.py` 接受如下脱敏 JSON 结构（示例均为虚构数据）：

```json
{
  "employee_label": "示例员工",
  "company_label": "示例科技有限公司",
  "city": "beijing",
  "covid_2020_exemption": true,
  "gjj_company_rate": "0.12",
  "monthly_tax_records": [
    {
      "month": "2023-01",
      "declared_salary": "28000.00",
      "declared_special_deduction": "0.00",
      "actual_personal_3x1j": "4000.00",
      "declared_tax": "1800.00",
      "annual_bonus": "0.00",
      "external_income": "0.00"
    }
  ],
  "cycles": [
    {
      "cycle_year": 2024,
      "start_month": "2024-07",
      "end_month": "2025-06",
      "actual_ss_base": "20000.00",
      "actual_gjj_base": "20000.00",
      "evidence_tier": "verified"
    }
  ],
  "reconciliation_targets": [
    {
      "label": "2023年度申报工资合计",
      "scope": "tax_declared_salary",
      "year": 2023,
      "expected": "336000.00"
    }
  ]
}
```

运行命令：

```bash
python3 <skill-path>/scripts/audit_benefits.py --input audit_input.json --format json
python3 <skill-path>/scripts/audit_benefits.py --input audit_input.json --format md --output 00_在职与薪酬总览（汇总）.md
```

## 验证

- **离线 fixture 单元测试**：运行 `python3 -m unittest tests/test_audit_personal_benefits.py`，覆盖净额倒扣自动还原、全额申报不重复加回、理论税后实发计算、7 月调基周期与 300% 封顶截断、2020 疫情单位免征期费率切换、实测铁证段与保守估算段分列、逐月核平验算通过与不平报错，以及 `json` / `md` 输出格式校验。
- **前向验收检查**：使用脱敏完整年度样例运行 CLI 输出 Markdown 总览表，确认核平项全为 `PASS`、无浮点尾差、无真实个人隐私泄露。
