#!/usr/bin/env python3
"""Deterministic corporate due-diligence risk scorer & Obsidian Markdown scaffolder."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any


def _parse_date(val: str | None) -> date | None:
    if not val or not isinstance(val, str):
        return None
    val = val.strip()[:10]
    try:
        return datetime.strptime(val, "%Y-%m-%d").date()
    except ValueError:
        return None


@dataclass
class RiskFinding:
    level: str  # RED | AMBER | GREEN
    code: str
    title: str
    detail: str


@dataclass
class RiskReport:
    company_name: str
    uscc: str
    overall_level: str
    score: int
    findings: list[RiskFinding] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "company_name": self.company_name,
            "uscc": self.uscc,
            "overall_level": self.overall_level,
            "score": self.score,
            "red_count": sum(1 for f in self.findings if f.level == "RED"),
            "amber_count": sum(1 for f in self.findings if f.level == "AMBER"),
            "green_count": sum(1 for f in self.findings if f.level == "GREEN"),
            "findings": [f.__dict__ for f in self.findings],
        }


def _walk_entity_tree(
    nodes: list[dict[str, Any]],
    kind: str,
    depth: int = 1,
    max_depth: int = 4,
    visited: set[str] | None = None,
) -> list[tuple[int, str, dict[str, Any]]]:
    """Recursively traverse subsidiaries/branches up to max_depth with cycle protection."""
    if visited is None:
        visited = set()
    flat: list[tuple[int, str, dict[str, Any]]] = []
    if depth > max_depth:
        return flat
    for node in nodes:
        if not isinstance(node, dict):
            continue
        key = str(node.get("uscc") or node.get("name") or "").strip()
        if key and key in visited:
            continue
        if key:
            visited.add(key)
        flat.append((depth, kind, node))
        children = node.get("subsidiaries") or node.get("children") or []
        if children and depth < max_depth:
            flat.extend(_walk_entity_tree(children, "下级子公司", depth + 1, max_depth, visited))
        sub_branches = node.get("branches") or []
        if sub_branches and depth < max_depth:
            flat.extend(_walk_entity_tree(sub_branches, "下级分支", depth + 1, max_depth, visited))
    return flat


def evaluate_company(data: dict[str, Any]) -> RiskReport:
    name = str(data.get("company_name") or "未命名企业")
    uscc = str(data.get("uscc") or "")
    findings: list[RiskFinding] = []
    score = 0

    # 1. Status & Abnormal Operations
    status = str(data.get("status") or "")
    if any(k in status for k in ("吊销", "注销", "停业")):
        score += 40
        findings.append(RiskFinding("RED", "STATUS_INACTIVE", "主体非正常存续", f"当前登记状态：{status}"))

    abnormal_list = data.get("abnormal_records") or []
    active_abnormal = [a for a in abnormal_list if not a.get("removed")]
    if active_abnormal:
        score += 35
        reasons = "；".join(
            f"{a.get('date', '?')} {a.get('reason', '未知原因')}" for a in active_abnormal
        )
        findings.append(RiskFinding("RED", "ABNORMAL_ACTIVE", "当前处于经营异常名录", reasons))

    # 2. Zero Insured Headcount / Shell Company Check
    annual_reports = data.get("annual_reports") or []
    insured_values = [
        r.get("insured_count")
        for r in annual_reports
        if isinstance(r.get("insured_count"), (int, float))
    ]
    if insured_values:
        zero_years = sum(1 for v in insured_values if v == 0)
        latest_insured = insured_values[-1]
        if len(insured_values) >= 2 and zero_years == len(insured_values):
            score += 25
            findings.append(
                RiskFinding(
                    "RED",
                    "SHELL_ZERO_INSURED",
                    f"连续 {zero_years} 年年报社保参保人数为 0",
                    "存在明显空壳/皮包主体特征，缺乏可核验在编团队支撑。",
                )
            )
        elif latest_insured == 0:
            score += 15
            findings.append(
                RiskFinding("AMBER", "LATEST_ZERO_INSURED", "最新年报社保参保人数为 0", "需进一步核实实际用工与代缴主体。")
            )
        elif latest_insured >= 20:
            findings.append(
                RiskFinding("GREEN", "ACTIVE_TEAM", f"最新年报社保参保 {int(latest_insured)} 人", "具备可核验实体在岗团队规模。")
            )

    # 3. Paid-in Capital Check
    reg_cap = data.get("registered_capital_wan")
    paid_cap = data.get("paid_in_capital_wan")
    if isinstance(reg_cap, (int, float)) and reg_cap >= 500:
        if paid_cap is None or paid_cap == 0:
            score += 10
            findings.append(
                RiskFinding(
                    "AMBER",
                    "UNPAID_HIGH_CAPITAL",
                    f"认缴注册资本 {reg_cap} 万但未见实缴出资",
                    "高认缴零实缴不代表实际偿付能力。",
                )
            )
        elif isinstance(paid_cap, (int, float)) and paid_cap >= reg_cap * 0.5:
            findings.append(
                RiskFinding("GREEN", "PAID_CAPITAL_SOLID", f"实缴资本 {paid_cap} 万（占比 {paid_cap / reg_cap:.0%}）", "资本金到位度较高。")
            )

    # 4. Judicial / Labor / Enforcement Risk
    enforcements = data.get("enforcements") or []
    dishonest = data.get("dishonest_records") or []
    high_consumption = data.get("consumption_restrictions") or []
    judicial_cases = data.get("judicial_cases") or []

    if dishonest or high_consumption:
        score += 50
        findings.append(
            RiskFinding(
                "RED",
                "SEVERE_CREDIT_DEFAULT",
                f"存在失信被执行({len(dishonest)})或限高({len(high_consumption)})记录",
                "极高履约与欠薪风险。",
            )
        )

    if enforcements:
        score += 30
        summary = "；".join(
            f"{e.get('date', '?')} {e.get('case_no', '')} 标的{e.get('amount_yuan', '?')}元"
            for e in enforcements[:3]
        )
        findings.append(
            RiskFinding("RED", "ENFORCEMENT_RECORD", f"存在被执行/历史被执行记录（{len(enforcements)} 条）", summary)
        )

    labor_keywords = ("劳动争议", "追索劳动报酬", "劳动合同", "经济补偿", "欠薪", "社会保险")
    labor_cases = [
        c for c in judicial_cases if any(k in str(c.get("cause") or "") for k in labor_keywords)
    ]
    if labor_cases:
        level = "RED" if len(labor_cases) >= 2 else "AMBER"
        score += 30 if level == "RED" else 15
        findings.append(
            RiskFinding(
                level,
                "LABOR_DISPUTE",
                f"命中劳动争议/欠薪类案件（{len(labor_cases)} 起）",
                "；".join(f"{c.get('date', '?')} {c.get('cause', '')}" for c in labor_cases[:3]),
            )
        )
    elif judicial_cases:
        score += 10
        findings.append(
            RiskFinding(
                "AMBER",
                "CIVIL_DISPUTE",
                f"存在一般民商事/合同纠纷（{len(judicial_cases)} 起）",
                "；".join(f"{c.get('date', '?')} {c.get('cause', '')}" for c in judicial_cases[:3]),
            )
        )

    # 5. Shell-Swap / Multi-Shell Alert (±90 days around enforcement/abnormal)
    risk_dates: list[date] = []
    for rec in enforcements + abnormal_list:
        d = _parse_date(rec.get("date"))
        if d:
            risk_dates.append(d)

    related_companies = data.get("related_companies") or []
    for rel in related_companies:
        founded = _parse_date(rel.get("founded_date"))
        if not founded or not risk_dates:
            continue
        for rd in risk_dates:
            delta = abs((founded - rd).days)
            if delta <= 90:
                score += 25
                findings.append(
                    RiskFinding(
                        "RED",
                        "SHELL_SWAP_ALERT",
                        f"疑似换壳预警：{rel.get('name', '关联公司')} 成立于出险前后 {delta} 天内",
                        f"新壳成立日 {founded.isoformat()} 与风险事件日 {rd.isoformat()} 高度重合，须警惕风险隔离或资金腾挪。",
                    )
                )
                break

    # 6. License / Scope Violation
    scope_gaps = data.get("scope_violations") or []
    if scope_gaps:
        score += 25
        findings.append(
            RiskFinding(
                "RED",
                "SCOPE_VIOLATION",
                f"疑似超范围/缺前置许可经营（{len(scope_gaps)} 项）",
                "；".join(str(x) for x in scope_gaps),
            )
        )

    # 7. Positive Operating Signals (IP / Softwares / Patents)
    ip_count = int(data.get("ip_count") or 0)
    if ip_count >= 5:
        findings.append(RiskFinding("GREEN", "IP_ASSETS", f"持有公开知识产权 {ip_count} 项", "具备一定研发或品牌沉淀。"))

    # 8. Historical Executives, Captive Client Dependency & M&A / Restructuring Phase (v1.1.0)
    hist_execs = data.get("historical_executives") or []
    spinoffs = [
        e for e in hist_execs if e.get("founded_competing_company") or e.get("new_same_sector_companies")
    ]
    if spinoffs:
        score += 10
        names = "、".join(str(e.get("name") or "未知") for e in spinoffs[:4])
        findings.append(
            RiskFinding(
                "AMBER",
                "HISTORICAL_EXEC_SPINOFF",
                f"核心历史高管退出后另设/任职同业主体（{names}）",
                "需关注核心技术团队、客户资源流失或同业竞争分流风险。",
            )
        )

    captive = data.get("captive_client")
    if captive:
        score += 10
        findings.append(
            RiskFinding(
                "AMBER",
                "CAPTIVE_OUTSOURCING_RISK",
                f"高度绑定单一集团/甲方外包生态（{captive}）",
                "业务与营收高度依赖单一甲方/集团，须同步核查该甲方存续、更名或重组进度。",
            )
        )

    ma_phase = data.get("ma_restructuring_status")
    if ma_phase:
        score += 10
        findings.append(
            RiskFinding(
                "AMBER",
                "MA_RESTRUCTURING_PHASE",
                "处于母公司重整托管或潜在并购收购过渡期",
                str(ma_phase),
            )
        )

    # 9. Asset Benefit, Transfer & Regulatory Approval Tracking (v1.2.0)
    exit_vehicles = data.get("tax_haven_exit_vehicles") or []
    if exit_vehicles:
        score += 10
        desc = "；".join(
            f"{v.get('name', '持股平台')}({v.get('exit_date', '?')}退出/{v.get('canceled_date', '存续')}注销)"
            for v in exit_vehicles[:3]
        )
        findings.append(
            RiskFinding(
                "AMBER",
                "TAX_HAVEN_EXIT_VEHICLE",
                f"发现历史税收洼地持股平台退出/注销套现路径（{len(exit_vehicles)} 个）",
                desc,
            )
        )

    transfer_signals = data.get("asset_transfer_signals") or []
    if transfer_signals:
        score += 15
        findings.append(
            RiskFinding(
                "AMBER",
                "ASSET_TRANSFER_TO_RELATED_ENTITY",
                f"历史高管体外关联主体存在资产/联系通道重叠（{len(transfer_signals)} 条）",
                "；".join(str(x) for x in transfer_signals[:3]),
            )
        )

    reg_approval = data.get("regulatory_approval_status")
    if isinstance(reg_approval, dict) and reg_approval.get("pending"):
        score += 10
        findings.append(
            RiskFinding(
                "AMBER",
                "REGULATORY_APPROVAL_PENDING",
                f"收购/重大股权投资处于监管审批中（{reg_approval.get('stage', '待批')}）",
                str(reg_approval.get("detail") or "尚未完成工商过户，存在审批周期与不确定性。"),
            )
        )

    # 10. Recursive Subsidiaries, Historical Subsidiaries, Sister Companies & Branches (v1.4.0)
    max_depth = int(data.get("max_recursion_depth") or 4)
    visited: set[str] = {uscc or name}
    flat_subs = _walk_entity_tree(data.get("subsidiaries") or [], "子公司", 1, max_depth, visited)
    flat_hist_subs = _walk_entity_tree(data.get("historical_subsidiaries") or [], "历史子公司", 1, max_depth, visited)
    flat_sisters = _walk_entity_tree(data.get("sister_companies") or [], "同胞公司", 1, max_depth, visited)
    flat_branches = _walk_entity_tree(data.get("branches") or [], "分支机构", 1, max_depth, visited)

    all_descendants = flat_subs + flat_hist_subs + flat_sisters + flat_branches
    risky_subs = [
        (d, k, s)
        for d, k, s in all_descendants
        if (s.get("enforcements") or s.get("labor_cases") or s.get("abnormal_active"))
    ]
    if risky_subs:
        score += 20
        names = "、".join(f"L{d}:{s.get('name') or '下属主体'}" for d, _, s in risky_subs[:4])
        findings.append(
            RiskFinding(
                "AMBER",
                "SUBSIDIARY_RISK_CONTAGION",
                f"递归穿透发现下属/关联主体存在强执、欠薪或经营异常（{len(risky_subs)} 家：{names}）",
                "须警惕母公司表面干净、实际用工与履约风险下沉至子/孙公司或同胞主体的隔离结构。",
            )
        )

    sub_only = [s for _, _, s in flat_subs + flat_hist_subs]
    if len(sub_only) >= 2:
        canceled_subs = [
            s for s in sub_only if any(k in str(s.get("status") or "") for k in ("注销", "吊销"))
        ]
        if len(canceled_subs) >= 2 and (len(canceled_subs) / len(sub_only)) >= 0.5:
            score += 10
            findings.append(
                RiskFinding(
                    "AMBER",
                    "SUBSIDIARY_MASS_CANCEL",
                    f"各级对外投资子公司注销比例偏高（{len(canceled_subs)}/{len(sub_only)} 家已注销）",
                    "提示历史业务收缩、牌照剥离或壳体批量清理，需结合原因核查。",
                )
            )

    hist_exec_names = {str(e.get("name")).strip() for e in hist_execs if e.get("name")}
    overlap_hits: list[str] = []
    for d, _, s in all_descendants:
        sub_execs = [s.get("legal_rep")] + list(s.get("executives") or [])
        for person in sub_execs:
            if person and str(person).strip() in hist_exec_names:
                overlap_hits.append(f"{person}→L{d}:{s.get('name', '下属主体')}")
    if overlap_hits:
        findings.append(
            RiskFinding(
                "AMBER",
                "SUBSIDIARY_EXEC_OVERLAP",
                f"母公司历史高管仍在下属/同胞主体任职（{len(overlap_hits)} 处）",
                "；".join(overlap_hits[:5]),
            )
        )

    # 11. Related-Party Disclosure Ledger & Contract Cliff Check (v1.5.0)
    disclosures = data.get("related_party_disclosures") or []
    if disclosures:
        amounts = [
            (str(d.get("period") or "?"), float(d.get("amount_wan") or 0.0))
            for d in disclosures
            if isinstance(d, dict)
        ]
        total_wan = sum(a for _, a in amounts)
        if total_wan > 0:
            findings.append(
                RiskFinding(
                    "GREEN",
                    "DISCLOSED_REVENUE_LEDGER",
                    f"已核验公开关联交易累计金额 {total_wan:,.2f} 万元（{len(amounts)} 期）",
                    "可与参保人数及薪酬基数交叉校验真实营收与毛利空间。",
                )
            )
        if len(amounts) >= 2 and amounts[-1][1] == 0 and any(a >= 500 for _, a in amounts[:-1]):
            score += 15
            findings.append(
                RiskFinding(
                    "AMBER",
                    "CONTRACT_CLIFF_ALERT",
                    f"公开关联交易大单出现断档（最新周期 {amounts[-1][0]} 为 0）",
                    "历史高额年度大单到期后未见公开续签公告，须警惕现金流收紧或甲方切单风险。",
                )
            )

    # 14. Official Website Deep Audit (v1.6.0: disclosure completeness & procurement vendor penetration)
    web_audit = data.get("official_website_audit")
    if isinstance(web_audit, dict):
        missing_cols = web_audit.get("missing_mandatory_disclosures") or []
        if missing_cols:
            score += 5
            findings.append(
                RiskFinding(
                    "AMBER",
                    "WEBSITE_DISCLOSURE_GAP",
                    "官网法定信息披露栏目尚有缺项",
                    f"未见公开挂网栏目：{'、'.join(str(x) for x in missing_cols)}",
                )
            )
        proc_summary = web_audit.get("procurement_summary") or {}
        zero_vendors = proc_summary.get("related_vendor_zero_awards") or []
        if zero_vendors:
            score += 5
            findings.append(
                RiskFinding(
                    "AMBER",
                    "RELATED_VENDOR_ZERO_AWARDS",
                    "公开招采中关键关联方零中标（存在市场化替代信号）",
                    f"全量已成交招采中未见中标的关联方：{'、'.join(str(x) for x in zero_vendors)}",
                )
            )

    # 15. Four-Quadrant Credit Risk Scan (v1.7.0: self / related / historical / notice)
    rq = data.get("risk_quadrants")
    if isinstance(rq, dict):
        rel_cnt = int(rq.get("related_risk_count") or 0)
        hist_cnt = int(rq.get("historical_risk_count") or 0)
        if rel_cnt >= 20:
            score += 5
            findings.append(
                RiskFinding(
                    "AMBER",
                    "HIGH_RELATED_RISK_EXPOSURE",
                    "征信关联风险条数偏高（需核查风险传导源）",
                    f"关联风险 {rel_cnt} 条（自身风险 {int(rq.get('self_risk_count') or 0)} 条），需区分来自股东、子公司还是财务参股被投方",
                )
            )
        if hist_cnt >= 5:
            score += 5
            findings.append(
                RiskFinding(
                    "AMBER",
                    "HISTORICAL_RISK_FOOTPRINT",
                    "存在较多历史风险记录",
                    f"历史风险 {hist_cnt} 条，需核查是否已彻底清偿或存在换壳遗留隐患",
                )
            )

    red_count = sum(1 for f in findings if f.level == "RED")
    amber_count = sum(1 for f in findings if f.level == "AMBER")
    if red_count >= 1 or score >= 45:
        overall = "RED"
    elif amber_count >= 1 or score >= 15:
        overall = "AMBER"
    else:
        overall = "GREEN"

    return RiskReport(
        company_name=name,
        uscc=uscc,
        overall_level=overall,
        score=score,
        findings=findings,
    )


def render_markdown(data: dict[str, Any], report: RiskReport) -> str:
    badge = {"RED": "🔴 高危红灯", "AMBER": "🟡 关注黄灯", "GREEN": "🟢 稳健绿灯"}[report.overall_level]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "---",
        "tags: [企业尽调, 风险审计, 工商穿透]",
        f'title: "{report.company_name} — 企业尽调与风险审计报告"',
        f"company_name: {report.company_name}",
        f"uscc: {report.uscc}",
        f"risk_level: {report.overall_level}",
        f"risk_score: {report.score}",
        f"updated_at: {now_str}",
        "---",
        "",
        f"# {report.company_name}：企业尽调与风险审计报告",
        "",
        "## 结论先行：综合风控评级",
        "",
        f"- **综合评级**：{badge}（量化风险分：`{report.score}`）",
        f"- **统一社会信用代码**：`{report.uscc or '待补充'}`",
        f"- **登记状态**：{data.get('status') or '待补充'} ｜ **成立日期**：{data.get('founded_date') or '待补充'}",
        f"- **法定代表人**：{data.get('legal_representative') or '待补充'} ｜ **注册/实缴资本**：{data.get('registered_capital_wan', '-')} 万 / {data.get('paid_in_capital_wan', '-')} 万",
        "",
        "### 核心命中项明细",
        "",
        "| 级别 | 编码 | 核查结论 | 证据摘要 |",
        "| :---: | --- | --- | --- |",
    ]
    if report.findings:
        for f in report.findings:
            icon = {"RED": "🔴", "AMBER": "🟡", "GREEN": "🟢"}[f.level]
            lines.append(f"| {icon} {f.level} | `{f.code}` | {f.title} | {f.detail} |")
    else:
        lines.append("| 🟢 GREEN | `CLEAN` | 暂未命中明显高危风险项 | 仍建议结合合同条款与实际业务核验 |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 股东结构与核心股东穿透画像",
            "",
        ]
    )
    shareholders = data.get("shareholders") or []
    if shareholders:
        lines.extend(
            [
                "| 股东名称 | 类型 | 持股比例 | 认缴 / 实缴（万元） | 角色定位与关联企业/高管穿透 |",
                "| --- | :---: | :---: | :---: | --- |",
            ]
        )
        for sh in shareholders:
            sub_w = sh.get("subscribed_wan", "-")
            paid_w = sh.get("paid_wan", "-")
            assoc = sh.get("associated_summary") or sh.get("role_note") or "-"
            lines.append(
                f"| {sh.get('name', '-')} | {sh.get('type', '自然人')} | {sh.get('share_pct', '-')} | {sub_w} / {paid_w} | {assoc} |"
            )
    else:
        lines.append("- 暂无股东明细，待从国家企业信用信息公示系统或爱企查补充全部股东及关联画像。")

    lines.extend(
        [
            "",
            "## 历史高管与历史股东演进",
            "",
        ]
    )
    hist_execs = data.get("historical_executives") or []
    if hist_execs:
        lines.extend(["| 姓名 | 曾任职务与任期 | 行业背景 / 离任后去向 |", "| --- | --- | --- |"])
        for e in hist_execs:
            lines.append(
                f"| {e.get('name', '-')} | {e.get('role', '-')}（{e.get('tenure', '待核')}） | {e.get('background', '-')} |"
            )
    else:
        lines.append("- 暂无历史高管明细，待从爱企查/天眼查历史主要人员模块补充。")

    hist_sh = data.get("historical_shareholders") or []
    if hist_sh:
        lines.extend(["", "### 历史股东更迭", ""])
        for s in hist_sh:
            lines.append(f"- **{s.get('name', '-')}**（{s.get('period', '待核')}）：{s.get('note', '-')}")

    lines.extend(
        [
            "",
            "## 业务起源、大客户依赖与并购重组动向",
            "",
            f"- **绑定甲方 / 集团生态**：{data.get('captive_client') or '暂未识别单一绑定甲方'}",
            f"- **重整 / 收购过渡期状态**：{data.get('ma_restructuring_status') or '暂未见公开重整或并购挂牌信息'}",
            "",
            "## 资产受益链、资产转移与监管审批状态",
            "",
        ]
    )
    exit_vehicles = data.get("tax_haven_exit_vehicles") or []
    if exit_vehicles:
        lines.append("### 历史持股平台与资产受益路径")
        for v in exit_vehicles:
            lines.append(
                f"- **{v.get('name', '-')}**：受益人 `{v.get('beneficiaries', '待核')}`｜退出 `{v.get('exit_date', '-')}`｜注销 `{v.get('canceled_date', '-')}`｜{v.get('note', '')}"
            )
    else:
        lines.append("- 暂未发现税收洼地有限合伙退出平台。")

    transfer_signals = data.get("asset_transfer_signals") or []
    if transfer_signals:
        lines.extend(["", "### 历史高管体外资本蓝图与资产转移核查"])
        for sig in transfer_signals:
            lines.append(f"- {sig}")

    reg_approval = data.get("regulatory_approval_status")
    if isinstance(reg_approval, dict):
        lines.extend(
            [
                "",
                "### 监管分级审批状态",
                f"- **当前阶段**：{reg_approval.get('stage', '待核验')}（公开状态：{reg_approval.get('public_status', '未公示')}）",
                f"- **说明**：{reg_approval.get('detail', '-')}",
            ]
        )

    lines.extend(["", "## 子公司、分支机构及下属高管递归穿透", ""])
    max_depth = int(data.get("max_recursion_depth") or 4)
    visited: set[str] = {report.uscc or report.company_name}
    sub_all = (
        _walk_entity_tree(data.get("subsidiaries") or [], "子公司", 1, max_depth, visited)
        + _walk_entity_tree(data.get("historical_subsidiaries") or [], "历史子公司", 1, max_depth, visited)
        + _walk_entity_tree(data.get("sister_companies") or [], "同胞公司", 1, max_depth, visited)
        + _walk_entity_tree(data.get("branches") or [], "分支机构", 1, max_depth, visited)
    )
    if sub_all:
        lines.extend(
            [
                "| 层级/类型 | 名称 | 状态 | 持股/关系 | 法代/负责人与高管 | 参保 | 风险摘要 |",
                "| :---: | --- | :---: | :---: | --- | :---: | --- |",
            ]
        )
        for depth, kind, s in sub_all:
            indent = "↳ " * (depth - 1)
            exec_str = " / ".join(
                [str(x) for x in ([s.get("legal_rep")] + list(s.get("executives") or [])) if x]
            ) or "-"
            risk_parts = []
            if s.get("enforcements"):
                risk_parts.append(f"强执{len(s['enforcements'])}")
            if s.get("labor_cases"):
                risk_parts.append(f"劳资{len(s['labor_cases'])}")
            if s.get("abnormal_active"):
                risk_parts.append("经营异常")
            risk_str = "、".join(risk_parts) if risk_parts else "无明显高危"
            lines.append(
                f"| L{depth} {kind} | {indent}{s.get('name', '-')} | {s.get('status', '-')} | {s.get('share_pct', '-')} | {exec_str} | {s.get('insured_count', '-')} | {risk_str} |"
            )
    else:
        lines.append("- 公开工商显示无对外投资子公司及分支机构。")

    disclosures = data.get("related_party_disclosures") or []
    if disclosures:
        lines.extend(["", "## 公开关联交易账本（强披露甲方核验）", ""])
        lines.extend(["| 周期 | 披露金额（万元） | 备注 |", "| --- | ---: | --- |"])
        for d in disclosures:
            lines.append(
                f"| {d.get('period', '-')} | {float(d.get('amount_wan') or 0):,.2f} | {d.get('note', '-')} |"
            )

    web_audit = data.get("official_website_audit")
    if isinstance(web_audit, dict):
        lines.extend(["", "## 官网深度审计（信息披露与招投标穿透）", ""])
        if web_audit.get("url"):
            lines.append(f"- **官网地址**：`{web_audit['url']}`")
        if web_audit.get("governance_summary"):
            lines.append(f"- **治理与组织架构**：{web_audit['governance_summary']}")
        missing_cols = web_audit.get("missing_mandatory_disclosures") or []
        if missing_cols:
            lines.append(f"- **未挂网披露栏目**：{'、'.join(str(x) for x in missing_cols)}")
        proc_summary = web_audit.get("procurement_summary") or {}
        if proc_summary:
            total_n = proc_summary.get("total_notices", "-")
            awarded_n = proc_summary.get("awarded_count", "-")
            lines.append(f"- **官网招采总量**：公告 `{total_n}` 条 / 成交中标 `{awarded_n}` 条")
            pool = proc_summary.get("it_outsourcing_pool") or []
            if pool:
                lines.append(f"- **IT 通用外包人力框架池**：{'、'.join(str(x) for x in pool)}")
            key_vendors = proc_summary.get("key_vendors") or []
            if key_vendors:
                lines.extend(
                    [
                        "",
                        "| 采购项目 | 中标/成交供应商 | 金额（万元） | 采购方式 |",
                        "| --- | --- | ---: | :---: |",
                    ]
                )
                for kv in key_vendors:
                    lines.append(
                        f"| {kv.get('project', '-')} | {kv.get('vendor', '-')} | {float(kv.get('amount_wan') or 0):,.2f} | {kv.get('method', '-')} |"
                    )
        field_notes = web_audit.get("field_intel_notes") or []
        if field_notes:
            lines.extend(["", "### 一线知情补充与公开数据交叉印证", ""])
            for item in field_notes:
                if isinstance(item, dict):
                    lines.append(f"- **{item.get('note', '-')}**（交叉印证：{item.get('cross_check', '-')}）")
                else:
                    lines.append(f"- {item}")

    rq = data.get("risk_quadrants")
    if isinstance(rq, dict):
        lines.extend(
            [
                "",
                "## 商业征信四维风险扫描（自身 / 关联 / 历史 / 提示）",
                "",
                "| 风险维度 | 计数 | 核心摘要 / 风险传导来源 |",
                "| --- | ---: | --- |",
                f"| **自身风险** | `{int(rq.get('self_risk_count') or 0)}` | {'；'.join(rq.get('self_risk_highlights') or []) or '暂无高危记录'} |",
                f"| **关联风险** | `{int(rq.get('related_risk_count') or 0)}` | {'；'.join(rq.get('related_risk_highlights') or []) or '待拆解股东/子公司/被投传导源'} |",
                f"| **历史风险** | `{int(rq.get('historical_risk_count') or 0)}` | {'；'.join(rq.get('historical_risk_highlights') or []) or '暂无历史风险记录'} |",
                f"| **提示信息** | `{int(rq.get('notice_count') or 0)}` | {'；'.join(rq.get('notice_highlights') or []) or '常规工商/变更动态'} |",
            ]
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 证据分级与合规声明",
            "- 本报告仅基于官方工商公示、司法公开及持牌商业征信数据整理，已脱敏所有个人非公开隐私信息；不构成法律意见或投资建议。",
            "",
        ]
    )
    return "\n".join(lines)


def render_summary_markdown(data: dict[str, Any], report: RiskReport) -> str:
    """Render a concise one-page executive audit summary (00_尽调总览与执行摘要.md)."""
    badge = {"RED": "🔴 高危红灯", "AMBER": "🟡 关注黄灯", "GREEN": "🟢 稳健绿灯"}[report.overall_level]
    decision_map = {
        "RED": "坚决回避预付大额款项、入职签合同或无担保赊销；高度警惕关联换壳/代持法人风险。",
        "AMBER": "谨慎推进，需围绕下方警示项补充合同保障条款（如阶段付款、履约担保或核验审批进度）。",
        "GREEN": "信用基本盘稳健，无明显司法/欠薪硬伤；结合体量与业务匹配度推进常规合作。",
    }
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    annual_reports = data.get("annual_reports") or []
    latest_insured = (
        annual_reports[-1].get("insured_count", "-") if annual_reports and isinstance(annual_reports[-1], dict) else "-"
    )
    rq = data.get("risk_quadrants") if isinstance(data.get("risk_quadrants"), dict) else {}
    diagram_rel = data.get("diagram_rel_path") or f"_配图/00-{report.company_name}全景图.png"
    lines = [
        "---",
        "tags: [企业尽调, 执行摘要, 整体审计]",
        f'title: "{report.company_name} — 尽调总览与执行摘要"',
        f"company_name: {report.company_name}",
        f"uscc: {report.uscc}",
        f"risk_level: {report.overall_level}",
        f"risk_score: {report.score}",
        f"updated_at: {now_str}",
        "---",
        "",
        f"# {report.company_name}：尽调总览与执行摘要",
        "",
        f"> 完整证据底稿详见：[[01_企业尽调与风险审计报告]]",
        "",
        f"![{report.company_name}全景图]({diagram_rel})",
        "",
        "## 一页式审计定论",
        "",
        f"- **综合评级**：{badge}（量化风险分：`{report.score}`｜红 `{sum(1 for f in report.findings if f.level == 'RED')}` / 黄 `{sum(1 for f in report.findings if f.level == 'AMBER')}` / 绿 `{sum(1 for f in report.findings if f.level == 'GREEN')}`）",
        f"- **核心决策建议**：{decision_map[report.overall_level]}",
        "",
        "## 关键指标速览",
        "",
        "| 指标 | 实测快照 |",
        "| --- | --- |",
        f"| 统一社会信用代码 / 状态 | `{report.uscc or '待补充'}` ｜ {data.get('status') or '待补充'} |",
        f"| 法定代表人 / 成立日期 | {data.get('legal_representative') or '待补充'} ｜ {data.get('founded_date') or '待补充'} |",
        f"| 注册 / 实缴资本 | `{data.get('registered_capital_wan', '-')}` 万 / `{data.get('paid_in_capital_wan', '-')}` 万 |",
        f"| 最新社保参保人数 | `{latest_insured}` 人 |",
        f"| 四维风险（自身/关联/历史/提示） | `{rq.get('self_risk_count', '-')}` / `{rq.get('related_risk_count', '-')}` / `{rq.get('historical_risk_count', '-')}` / `{rq.get('notice_count', '-')}` |",
        "",
    ]
    shareholders = data.get("shareholders") or []
    if shareholders:
        lines.extend(
            [
                "## 核心股东与关联画像",
                "",
                "| 股东名称 | 持股比例 | 认缴 / 实缴（万元） | 身份定性与关联企业摘要 |",
                "| --- | :---: | :---: | --- |",
            ]
        )
        for sh in shareholders:
            lines.append(
                f"| {sh.get('name', '-')} | {sh.get('share_pct', '-')} | {sh.get('subscribed_wan', '-')} / {sh.get('paid_wan', '-')} | {sh.get('associated_summary') or sh.get('role_note') or '-'} |"
            )
        lines.append("")

    lines.extend(
        [
            "## 核心命中信号",
            "",
        ]
    )
    if report.findings:
        for f in report.findings:
            icon = {"RED": "🔴", "AMBER": "🟡", "GREEN": "🟢"}[f.level]
            lines.append(f"- {icon} **{f.title}**（`{f.code}`）：{f.detail}")
    else:
        lines.append("- 🟢 暂未命中明显高危或警示风险项。")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score corporate due-diligence risk from JSON snapshot.")
    parser.add_argument("--input", required=True, help="Path to structured company snapshot JSON.")
    parser.add_argument("--markdown-out", help="Optional path to write full Obsidian Markdown report.")
    parser.add_argument("--summary-out", help="Optional path to write one-page executive summary Markdown.")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = evaluate_company(data)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))

    if args.markdown_out:
        out_path = Path(args.markdown_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_markdown(data, report), encoding="utf-8")
    if args.summary_out:
        sum_path = Path(args.summary_out)
        sum_path.parent.mkdir(parents=True, exist_ok=True)
        sum_path.write_text(render_summary_markdown(data, report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
