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
            "## 证据分级与合规声明",
            "- 本报告仅基于官方工商公示、司法公开及持牌商业征信数据整理，已脱敏所有个人非公开隐私信息；不构成法律意见或投资建议。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score corporate due-diligence risk from JSON snapshot.")
    parser.add_argument("--input", required=True, help="Path to structured company snapshot JSON.")
    parser.add_argument("--markdown-out", help="Optional path to write Obsidian Markdown skeleton.")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = evaluate_company(data)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))

    if args.markdown_out:
        out_path = Path(args.markdown_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_markdown(data, report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
