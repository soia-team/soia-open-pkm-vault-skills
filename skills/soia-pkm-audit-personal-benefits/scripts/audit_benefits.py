#!/usr/bin/env python3
"""Deterministic personal payroll & social benefits compliance audit engine.

Pure Python standard library implementation using Decimal (ROUND_HALF_UP to 0.01):
- Auto-detects and restores net-of-deduction tax declarations (净额倒扣申报).
- Computes monthly theoretical net pay for bank-statement reconciliation.
- Computes July-to-June adjustment cycle statutory bases against city 300% caps
  (built-in Beijing 2017-2026 presets + custom JSON overrides).
- Supports per-month employer social-security rate segments and 2020 COVID-19
  employer exemption switch (2020-02 ~ 2020-12 pension/unemployment/injury exempt).
- Separates verified evidence tiers (实测铁证段) from conservative estimates
  (早期保守估算段).
- Performs exact (0.00) month-by-month sum reconciliation against official totals.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
import re
import sys
from typing import Any

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")

# Built-in Beijing 2017-2026 official 300% monthly contribution caps (RMB).
# Cycle year Y represents the July Y to June Y+1 adjustment period.
CITY_CAPS_PRESETS: dict[str, dict[int, dict[str, Decimal]]] = {
    "beijing": {
        2017: {"ss_cap": Decimal("23118.00"), "gjj_cap": Decimal("23118.00")},
        2018: {"ss_cap": Decimal("25401.00"), "gjj_cap": Decimal("25401.00")},
        2019: {"ss_cap": Decimal("23565.00"), "gjj_cap": Decimal("27786.00")},
        2020: {"ss_cap": Decimal("26541.00"), "gjj_cap": Decimal("27786.00")},
        2021: {"ss_cap": Decimal("28221.00"), "gjj_cap": Decimal("28221.00")},
        2022: {"ss_cap": Decimal("31884.00"), "gjj_cap": Decimal("31884.00")},
        2023: {"ss_cap": Decimal("33891.00"), "gjj_cap": Decimal("33891.00")},
        2024: {"ss_cap": Decimal("35283.00"), "gjj_cap": Decimal("35283.00")},
        2025: {"ss_cap": Decimal("35811.00"), "gjj_cap": Decimal("35811.00")},
        2026: {"ss_cap": Decimal("35811.00"), "gjj_cap": Decimal("35811.00")},
    }
}

DEFAULT_EMPLOYER_SS_RATES: dict[str, dict[str, Decimal]] = {
    "beijing": {
        "pension": Decimal("0.16"),
        "unemployment": Decimal("0.005"),
        "injury": Decimal("0.002"),
        "medical": Decimal("0.098"),
    }
}

DEFAULT_EMPLOYEE_PENSION_RATE = Decimal("0.08")
DEFAULT_GJJ_RATE = Decimal("0.12")
COVID_EXEMPT_START = "2020-02"
COVID_EXEMPT_END = "2020-12"


class ReconciliationError(ValueError):
    """Raised when one or more reconciliation targets fail exact sum checks."""

    def __init__(self, message: str, report: AuditReport) -> None:
        super().__init__(message)
        self.report = report


def to_decimal(value: Any, default: Decimal | None = None) -> Decimal:
    """Convert int/str/Decimal safely to Decimal without binary float drift."""
    if value is None:
        if default is not None:
            return default
        raise ValueError("Expected numeric value, got None")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError(f"Boolean is not a valid monetary amount: {value!r}")
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal value: {value!r}") from exc


def q2(value: Decimal) -> Decimal:
    """Quantize a Decimal to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal) -> str:
    """Format Decimal as fixed 2-decimal string."""
    return f"{q2(value):.2f}"


def parse_month(month_str: str) -> tuple[int, int]:
    """Validate YYYY-MM and return (year, month)."""
    match = MONTH_RE.fullmatch(month_str.strip())
    if not match:
        raise ValueError(f"Invalid month format (expected YYYY-MM): {month_str!r}")
    return int(match.group(1)), int(match.group(2))


def iter_months(start_month: str, end_month: str) -> list[str]:
    """Return inclusive list of YYYY-MM strings from start_month to end_month."""
    sy, sm = parse_month(start_month)
    ey, em = parse_month(end_month)
    if (sy, sm) > (ey, em):
        raise ValueError(f"start_month {start_month} is after end_month {end_month}")
    months: list[str] = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        months.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months


@dataclass
class MonthlyTaxAudit:
    month: str
    declared_salary: Decimal
    declared_special_deduction: Decimal
    actual_personal_3x1j: Decimal
    declared_tax: Decimal
    annual_bonus: Decimal
    external_income: Decimal
    other_deductions: Decimal
    is_net_deduction_mode: bool
    restored_gross_salary: Decimal
    wage_income_for_base: Decimal
    theoretical_net_pay: Decimal
    actual_bank_net: Decimal | None = None
    bank_diff: Decimal | None = None


@dataclass
class AnnualIncomeSummary:
    year: int
    months_count: int
    net_deduction_months: int
    declared_salary_total: Decimal
    declared_special_deduction_total: Decimal
    actual_personal_3x1j_total: Decimal
    restored_gross_salary_total: Decimal
    annual_bonus_total: Decimal
    external_income_total: Decimal
    wage_income_for_base_total: Decimal
    declared_tax_total: Decimal
    theoretical_net_pay_total: Decimal


@dataclass
class CycleAuditResult:
    cycle_label: str
    cycle_year: int
    start_month: str
    end_month: str
    months: int
    evidence_tier: str
    prior_year: int
    prior_year_wage_total: Decimal
    prior_year_months: int
    raw_avg_monthly: Decimal
    ss_cap: Decimal
    gjj_cap: Decimal
    statutory_ss_base: Decimal
    statutory_gjj_base: Decimal
    actual_ss_base: Decimal
    actual_gjj_base: Decimal
    ss_base_diff: Decimal
    gjj_base_diff: Decimal
    gjj_company_rate: Decimal
    gjj_personal_rate: Decimal
    covid_exempt_months: int
    co_gjj_shortfall: Decimal
    emp_gjj_matching: Decimal
    co_ss_shortfall: Decimal
    emp_pension_matching: Decimal
    total_company_shortfall: Decimal
    total_employee_matching: Decimal


@dataclass
class TierTotals:
    tier: str
    cycles_count: int
    months: int
    co_gjj_shortfall: Decimal
    emp_gjj_matching: Decimal
    co_ss_shortfall: Decimal
    emp_pension_matching: Decimal
    total_company_shortfall: Decimal
    total_employee_matching: Decimal


@dataclass
class ReconciliationItem:
    label: str
    scope: str
    year: int | None
    expected: Decimal
    actual: Decimal
    diff: Decimal
    tolerance: Decimal
    passed: bool


@dataclass
class AuditReport:
    employee_label: str
    company_label: str
    city: str
    covid_2020_exemption: bool
    monthly_audits: list[MonthlyTaxAudit] = field(default_factory=list)
    annual_summaries: dict[int, AnnualIncomeSummary] = field(default_factory=dict)
    cycle_results: list[CycleAuditResult] = field(default_factory=list)
    verified_totals: TierTotals | None = None
    estimated_totals: TierTotals | None = None
    grand_totals: TierTotals | None = None
    reconciliation_items: list[ReconciliationItem] = field(default_factory=list)
    reconciliation_passed: bool = True


def _resolve_city_caps(
    city: str,
    cycle_year: int,
    custom_caps: dict[str, Any] | None,
) -> tuple[Decimal, Decimal]:
    """Resolve (ss_cap, gjj_cap) from custom JSON overrides or built-in presets."""
    year_key = str(cycle_year)
    if custom_caps:
        # Support either {"2024": {"ss_cap": ..., "gjj_cap": ...}}
        # or {"shanghai": {"2024": {"ss_cap": ..., "gjj_cap": ...}}}.
        city_block = custom_caps.get(city) if isinstance(custom_caps.get(city), dict) else custom_caps
        if isinstance(city_block, dict) and year_key in city_block:
            entry = city_block[year_key]
            ss_cap = q2(to_decimal(entry["ss_cap"]))
            gjj_cap = q2(to_decimal(entry.get("gjj_cap", entry["ss_cap"])))
            return ss_cap, gjj_cap

    preset_city = CITY_CAPS_PRESETS.get(city)
    if preset_city and cycle_year in preset_city:
        entry = preset_city[cycle_year]
        return entry["ss_cap"], entry["gjj_cap"]

    raise ValueError(
        f"No contribution cap configured for city={city!r}, cycle_year={cycle_year}. "
        "Provide custom 'city_caps' in input JSON."
    )


def _normalize_ss_rates(raw: dict[str, Any]) -> dict[str, Decimal]:
    return {
        "pension": to_decimal(raw.get("pension", ZERO)),
        "unemployment": to_decimal(raw.get("unemployment", ZERO)),
        "injury": to_decimal(raw.get("injury", ZERO)),
        "medical": to_decimal(raw.get("medical", ZERO)),
    }


def _resolve_month_employer_ss_rate(
    month: str,
    base_rates: dict[str, Decimal],
    rate_segments: list[dict[str, Any]],
    covid_2020_exemption: bool,
    covid_start: str,
    covid_end: str,
) -> tuple[Decimal, bool]:
    """Return (total_employer_ss_rate, is_covid_exempt) for a given YYYY-MM."""
    # Explicit rate_segments take highest priority.
    for seg in rate_segments:
        start = seg["start"]
        end = seg["end"]
        parse_month(start)
        parse_month(end)
        if start <= month <= end:
            rates = _normalize_ss_rates(seg)
            total = rates["pension"] + rates["unemployment"] + rates["injury"] + rates["medical"]
            is_exempt = bool(seg.get("is_covid_exempt", False))
            return total, is_exempt

    if covid_2020_exemption and covid_start <= month <= covid_end:
        # 2020 COVID-19 SME exemption: pension, unemployment, injury exempted; medical retained.
        return base_rates["medical"], True

    total = base_rates["pension"] + base_rates["unemployment"] + base_rates["injury"] + base_rates["medical"]
    return total, False


def audit_monthly_record(record: dict[str, Any]) -> MonthlyTaxAudit:
    """Audit a single monthly tax & payroll record."""
    month = record["month"].strip()
    parse_month(month)

    declared_salary = q2(to_decimal(record["declared_salary"]))
    declared_special_deduction = q2(to_decimal(record.get("declared_special_deduction", ZERO)))
    actual_personal_3x1j = q2(to_decimal(record.get("actual_personal_3x1j", ZERO)))
    declared_tax = q2(to_decimal(record.get("declared_tax", ZERO)))
    annual_bonus = q2(to_decimal(record.get("annual_bonus", ZERO)))
    external_income = q2(to_decimal(record.get("external_income", ZERO)))
    other_deductions = q2(to_decimal(record.get("other_deductions", ZERO)))

    is_net_deduction_mode = declared_special_deduction == ZERO and actual_personal_3x1j > ZERO

    if is_net_deduction_mode:
        restored_gross_salary = q2(declared_salary + actual_personal_3x1j)
        theoretical_net_pay = q2(declared_salary - declared_tax - other_deductions)
    else:
        restored_gross_salary = declared_salary
        theoretical_net_pay = q2(declared_salary - actual_personal_3x1j - declared_tax - other_deductions)

    wage_income_for_base = q2(restored_gross_salary + annual_bonus)

    actual_bank_net: Decimal | None = None
    bank_diff: Decimal | None = None
    if record.get("actual_bank_net") is not None:
        actual_bank_net = q2(to_decimal(record["actual_bank_net"]))
        bank_diff = q2(actual_bank_net - theoretical_net_pay)

    return MonthlyTaxAudit(
        month=month,
        declared_salary=declared_salary,
        declared_special_deduction=declared_special_deduction,
        actual_personal_3x1j=actual_personal_3x1j,
        declared_tax=declared_tax,
        annual_bonus=annual_bonus,
        external_income=external_income,
        other_deductions=other_deductions,
        is_net_deduction_mode=is_net_deduction_mode,
        restored_gross_salary=restored_gross_salary,
        wage_income_for_base=wage_income_for_base,
        theoretical_net_pay=theoretical_net_pay,
        actual_bank_net=actual_bank_net,
        bank_diff=bank_diff,
    )


def _summarize_tier(tier: str, cycles: list[CycleAuditResult]) -> TierTotals:
    co_gjj = q2(sum((c.co_gjj_shortfall for c in cycles), ZERO))
    emp_gjj = q2(sum((c.emp_gjj_matching for c in cycles), ZERO))
    co_ss = q2(sum((c.co_ss_shortfall for c in cycles), ZERO))
    emp_pension = q2(sum((c.emp_pension_matching for c in cycles), ZERO))
    return TierTotals(
        tier=tier,
        cycles_count=len(cycles),
        months=sum(c.months for c in cycles),
        co_gjj_shortfall=co_gjj,
        emp_gjj_matching=emp_gjj,
        co_ss_shortfall=co_ss,
        emp_pension_matching=emp_pension,
        total_company_shortfall=q2(co_gjj + co_ss),
        total_employee_matching=q2(emp_gjj + emp_pension),
    )


def _compute_reconciliation(
    targets: list[dict[str, Any]],
    monthly_audits: list[MonthlyTaxAudit],
) -> list[ReconciliationItem]:
    scope_attr_map = {
        "tax_declared_salary": "declared_salary",
        "declared_special_deduction": "declared_special_deduction",
        "actual_personal_3x1j": "actual_personal_3x1j",
        "restored_gross_salary": "restored_gross_salary",
        "annual_bonus": "annual_bonus",
        "external_income": "external_income",
        "wage_income_for_base": "wage_income_for_base",
        "declared_tax": "declared_tax",
        "theoretical_net_pay": "theoretical_net_pay",
    }
    results: list[ReconciliationItem] = []
    for target in targets:
        label = str(target["label"])
        scope = str(target.get("scope", "items"))
        year = int(target["year"]) if target.get("year") is not None else None
        expected = q2(to_decimal(target["expected"]))
        tolerance = q2(to_decimal(target.get("tolerance", ZERO)))

        if scope == "items":
            raw_values = target.get("values")
            if not isinstance(raw_values, list):
                raise ValueError(f"Reconciliation target {label!r} with scope='items' requires 'values' list")
            actual = q2(sum((q2(to_decimal(v)) for v in raw_values), ZERO))
        elif scope in scope_attr_map:
            attr = scope_attr_map[scope]
            selected = [
                m for m in monthly_audits
                if year is None or int(m.month[:4]) == year
            ]
            actual = q2(sum((getattr(m, attr) for m in selected), ZERO))
        else:
            raise ValueError(f"Unsupported reconciliation scope: {scope!r}")

        diff = q2(actual - expected)
        passed = abs(diff) <= tolerance
        results.append(
            ReconciliationItem(
                label=label,
                scope=scope,
                year=year,
                expected=expected,
                actual=actual,
                diff=diff,
                tolerance=tolerance,
                passed=passed,
            )
        )
    return results


def run_audit(data: dict[str, Any], *, strict_reconcile: bool = True) -> AuditReport:
    """Execute full deterministic payroll & benefits compliance audit."""
    employee_label = str(data.get("employee_label", "示例员工"))
    company_label = str(data.get("company_label", "示例科技有限公司"))
    city = str(data.get("city", "beijing")).strip().lower()
    covid_2020_exemption = bool(
        data.get("covid_2020_exemption", city == "beijing")
    )
    covid_start = str(data.get("covid_exemption_start", COVID_EXEMPT_START))
    covid_end = str(data.get("covid_exemption_end", COVID_EXEMPT_END))
    parse_month(covid_start)
    parse_month(covid_end)

    custom_caps = data.get("city_caps")
    if "employer_ss_rates" in data:
        base_ss_rates = _normalize_ss_rates(data["employer_ss_rates"])
    elif city in DEFAULT_EMPLOYER_SS_RATES:
        base_ss_rates = dict(DEFAULT_EMPLOYER_SS_RATES[city])
    else:
        raise ValueError(
            f"No default employer_ss_rates for city={city!r}; provide 'employer_ss_rates' in input JSON."
        )

    rate_segments = list(data.get("rate_segments", []))
    employee_pension_rate = to_decimal(data.get("employee_pension_rate", DEFAULT_EMPLOYEE_PENSION_RATE))
    default_gjj_co_rate = to_decimal(data.get("gjj_company_rate", DEFAULT_GJJ_RATE))
    default_gjj_emp_rate = to_decimal(data.get("gjj_personal_rate", default_gjj_co_rate))

    # 1. Audit monthly tax records
    monthly_audits = [audit_monthly_record(rec) for rec in data.get("monthly_tax_records", [])]
    monthly_audits.sort(key=lambda r: r.month)

    # 2. Group into annual summaries
    by_year: dict[int, list[MonthlyTaxAudit]] = {}
    for item in monthly_audits:
        yr = int(item.month[:4])
        by_year.setdefault(yr, []).append(item)

    annual_summaries: dict[int, AnnualIncomeSummary] = {}
    for yr, rows in sorted(by_year.items()):
        annual_summaries[yr] = AnnualIncomeSummary(
            year=yr,
            months_count=len(rows),
            net_deduction_months=sum(1 for r in rows if r.is_net_deduction_mode),
            declared_salary_total=q2(sum((r.declared_salary for r in rows), ZERO)),
            declared_special_deduction_total=q2(sum((r.declared_special_deduction for r in rows), ZERO)),
            actual_personal_3x1j_total=q2(sum((r.actual_personal_3x1j for r in rows), ZERO)),
            restored_gross_salary_total=q2(sum((r.restored_gross_salary for r in rows), ZERO)),
            annual_bonus_total=q2(sum((r.annual_bonus for r in rows), ZERO)),
            external_income_total=q2(sum((r.external_income for r in rows), ZERO)),
            wage_income_for_base_total=q2(sum((r.wage_income_for_base for r in rows), ZERO)),
            declared_tax_total=q2(sum((r.declared_tax for r in rows), ZERO)),
            theoretical_net_pay_total=q2(sum((r.theoretical_net_pay for r in rows), ZERO)),
        )

    prior_overrides: dict[str, Any] = data.get("prior_year_income_overrides", {})

    # 3. Compute adjustment-cycle shortfalls
    cycle_results: list[CycleAuditResult] = []
    for cyc in data.get("cycles", []):
        cycle_year = int(cyc["cycle_year"])
        start_month = str(cyc.get("start_month", f"{cycle_year:04d}-07"))
        end_month = str(cyc.get("end_month", f"{cycle_year + 1:04d}-06"))
        months_list = iter_months(start_month, end_month)
        cycle_label = str(cyc.get("cycle_label", f"{start_month}~{end_month}"))

        prior_year = int(cyc.get("prior_year", cycle_year - 1))
        prior_year_months = int(cyc.get("prior_year_months", 12))
        if prior_year_months <= 0:
            raise ValueError(f"prior_year_months must be positive: {prior_year_months}")

        inferred_tier = "estimated"
        if cyc.get("prior_year_wage_total") is not None:
            prior_year_wage_total = q2(to_decimal(cyc["prior_year_wage_total"]))
            inferred_tier = "estimated"
        elif str(prior_year) in prior_overrides:
            ov = prior_overrides[str(prior_year)]
            prior_year_wage_total = q2(to_decimal(ov["total_wage_income"]))
            inferred_tier = str(ov.get("evidence_tier", "estimated"))
            if "months" in ov and "prior_year_months" not in cyc:
                prior_year_months = int(ov["months"])
        elif prior_year in annual_summaries:
            summary = annual_summaries[prior_year]
            prior_year_wage_total = summary.wage_income_for_base_total
            inferred_tier = "verified" if summary.months_count == 12 else "estimated"
        else:
            raise ValueError(
                f"Missing prior year ({prior_year}) wage income for cycle {cycle_label}. "
                "Provide monthly_tax_records or prior_year_income_overrides."
            )

        evidence_tier = str(cyc.get("evidence_tier", inferred_tier))
        if evidence_tier not in {"verified", "estimated"}:
            raise ValueError(f"evidence_tier must be 'verified' or 'estimated', got {evidence_tier!r}")

        ss_cap, gjj_cap = _resolve_city_caps(city, cycle_year, custom_caps)
        raw_avg_monthly = q2(prior_year_wage_total / Decimal(prior_year_months))
        statutory_ss_base = min(raw_avg_monthly, ss_cap)
        statutory_gjj_base = min(raw_avg_monthly, gjj_cap)

        actual_ss_base = q2(to_decimal(cyc["actual_ss_base"]))
        actual_gjj_base = q2(to_decimal(cyc.get("actual_gjj_base", actual_ss_base)))

        ss_base_diff = max(ZERO, q2(statutory_ss_base - actual_ss_base))
        gjj_base_diff = max(ZERO, q2(statutory_gjj_base - actual_gjj_base))

        gjj_co_rate = to_decimal(cyc.get("gjj_company_rate", default_gjj_co_rate))
        gjj_emp_rate = to_decimal(cyc.get("gjj_personal_rate", cyc.get("gjj_company_rate", default_gjj_emp_rate)))

        co_gjj_total = ZERO
        emp_gjj_total = ZERO
        co_ss_total = ZERO
        emp_pension_total = ZERO
        covid_exempt_months = 0

        for m in months_list:
            co_ss_rate, is_exempt = _resolve_month_employer_ss_rate(
                m,
                base_ss_rates,
                rate_segments,
                covid_2020_exemption,
                covid_start,
                covid_end,
            )
            if is_exempt:
                covid_exempt_months += 1
            co_gjj_total += q2(gjj_base_diff * gjj_co_rate)
            emp_gjj_total += q2(gjj_base_diff * gjj_emp_rate)
            co_ss_total += q2(ss_base_diff * co_ss_rate)
            emp_pension_total += q2(ss_base_diff * employee_pension_rate)

        co_gjj_total = q2(co_gjj_total)
        emp_gjj_total = q2(emp_gjj_total)
        co_ss_total = q2(co_ss_total)
        emp_pension_total = q2(emp_pension_total)

        cycle_results.append(
            CycleAuditResult(
                cycle_label=cycle_label,
                cycle_year=cycle_year,
                start_month=start_month,
                end_month=end_month,
                months=len(months_list),
                evidence_tier=evidence_tier,
                prior_year=prior_year,
                prior_year_wage_total=prior_year_wage_total,
                prior_year_months=prior_year_months,
                raw_avg_monthly=raw_avg_monthly,
                ss_cap=ss_cap,
                gjj_cap=gjj_cap,
                statutory_ss_base=statutory_ss_base,
                statutory_gjj_base=statutory_gjj_base,
                actual_ss_base=actual_ss_base,
                actual_gjj_base=actual_gjj_base,
                ss_base_diff=ss_base_diff,
                gjj_base_diff=gjj_base_diff,
                gjj_company_rate=gjj_co_rate,
                gjj_personal_rate=gjj_emp_rate,
                covid_exempt_months=covid_exempt_months,
                co_gjj_shortfall=co_gjj_total,
                emp_gjj_matching=emp_gjj_total,
                co_ss_shortfall=co_ss_total,
                emp_pension_matching=emp_pension_total,
                total_company_shortfall=q2(co_gjj_total + co_ss_total),
                total_employee_matching=q2(emp_gjj_total + emp_pension_total),
            )
        )

    verified_cycles = [c for c in cycle_results if c.evidence_tier == "verified"]
    estimated_cycles = [c for c in cycle_results if c.evidence_tier == "estimated"]

    reconciliation_items = _compute_reconciliation(
        list(data.get("reconciliation_targets", [])),
        monthly_audits,
    )
    reconciliation_passed = all(item.passed for item in reconciliation_items)

    report = AuditReport(
        employee_label=employee_label,
        company_label=company_label,
        city=city,
        covid_2020_exemption=covid_2020_exemption,
        monthly_audits=monthly_audits,
        annual_summaries=annual_summaries,
        cycle_results=cycle_results,
        verified_totals=_summarize_tier("verified", verified_cycles),
        estimated_totals=_summarize_tier("estimated", estimated_cycles),
        grand_totals=_summarize_tier("grand_total", cycle_results),
        reconciliation_items=reconciliation_items,
        reconciliation_passed=reconciliation_passed,
    )

    if strict_reconcile and not reconciliation_passed:
        failed = [
            f"{it.label} (expected={fmt_money(it.expected)}, actual={fmt_money(it.actual)}, diff={fmt_money(it.diff)})"
            for it in reconciliation_items
            if not it.passed
        ]
        raise ReconciliationError("Reconciliation check failed: " + "; ".join(failed), report)

    return report


def _serialize_decimals(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return fmt_money(obj)
    if isinstance(obj, dict):
        return {str(k): _serialize_decimals(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize_decimals(v) for v in obj]
    return obj


def report_to_dict(report: AuditReport) -> dict[str, Any]:
    """Convert AuditReport to JSON-serializable dict with exact 2-decimal strings."""
    raw = asdict(report)
    # Keep rates with full precision in JSON rather than truncating 0.005 to 0.01
    for idx, cyc in enumerate(report.cycle_results):
        raw["cycle_results"][idx]["gjj_company_rate"] = str(cyc.gjj_company_rate)
        raw["cycle_results"][idx]["gjj_personal_rate"] = str(cyc.gjj_personal_rate)
    return _serialize_decimals(raw)


def render_markdown(report: AuditReport) -> str:
    """Render ready-to-paste Markdown summary tables for 00_在职与薪酬总览（汇总）.md."""
    lines: list[str] = [
        f"# {report.employee_label} · {report.company_label} 薪酬与五险一金合规核算总览",
        "",
        "> [!IMPORTANT] 客观财务核算边界声明",
        "> 本文档仅基于用户提供的客观凭证执行算术核算、口径还原与逐月核平，不构成法律意见或仲裁结论；且包含敏感个人财务信息，须标注 `sensitivity: private`，禁止同步至公开仓库。",
        "",
        f"- **核算城市**：`{report.city}`",
        f"- **2020 疫情单位免征三险开关**：`{'开启 (2020-02~2020-12)' if report.covid_2020_exemption else '关闭'}`",
        f"- **逐月加总核平状态**：`{'PASS' if report.reconciliation_passed else 'FAIL'}`",
        "",
    ]

    if report.annual_summaries:
        lines.extend(
            [
                "## 一、逐年真实税前收入与净额倒扣还原汇总",
                "",
                "| 年度 | 月数 | 净额倒扣月数 | 申报工资合计 | 实缴个人三险一金 | 还原真实税前工资 | 单独计税年终奖 | 调基工资性总收入 | 外部劳务（不计入调基） | 已缴个税合计 | 理论税后实发合计 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for yr, s in sorted(report.annual_summaries.items()):
            lines.append(
                f"| {yr} | {s.months_count} | {s.net_deduction_months} "
                f"| {fmt_money(s.declared_salary_total)} | {fmt_money(s.actual_personal_3x1j_total)} "
                f"| {fmt_money(s.restored_gross_salary_total)} | {fmt_money(s.annual_bonus_total)} "
                f"| {fmt_money(s.wage_income_for_base_total)} | {fmt_money(s.external_income_total)} "
                f"| {fmt_money(s.declared_tax_total)} | {fmt_money(s.theoretical_net_pay_total)} |"
            )
        lines.append("")

    if report.cycle_results:
        lines.extend(
            [
                "## 二、调基周期五险一金少缴差额核算",
                "",
                "| 调基周期 | 口径分层 | 月数 | 上年均薪 | 法定社保基数 | 实缴社保基数 | 法定公积金基数 | 实缴公积金基数 | 单位少缴公积金 | 个人配套公积金 | 单位少缴社保 | 个人养老配套(8%) | 疫情免征月数 |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        tier_zh = {"verified": "实测铁证段", "estimated": "早期保守估算段"}
        for c in report.cycle_results:
            lines.append(
                f"| {c.cycle_label} | {tier_zh.get(c.evidence_tier, c.evidence_tier)} | {c.months} "
                f"| {fmt_money(c.raw_avg_monthly)} | {fmt_money(c.statutory_ss_base)} | {fmt_money(c.actual_ss_base)} "
                f"| {fmt_money(c.statutory_gjj_base)} | {fmt_money(c.actual_gjj_base)} "
                f"| {fmt_money(c.co_gjj_shortfall)} | {fmt_money(c.emp_gjj_matching)} "
                f"| {fmt_money(c.co_ss_shortfall)} | {fmt_money(c.emp_pension_matching)} | {c.covid_exempt_months} |"
            )
        lines.extend(
            [
                "",
                "### 分层小计与全周期合计",
                "",
                "| 分层 | 周期数 | 总月数 | 单位少缴公积金 | 个人配套公积金 | 单位少缴社保 | 个人养老配套(8%) | 单位少缴合计 | 个人配套合计 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for label, tot in (
            ("实测铁证段（verified）", report.verified_totals),
            ("早期保守估算段（estimated）", report.estimated_totals),
            ("全周期合计（grand_total）", report.grand_totals),
        ):
            if tot is None:
                continue
            lines.append(
                f"| {label} | {tot.cycles_count} | {tot.months} "
                f"| {fmt_money(tot.co_gjj_shortfall)} | {fmt_money(tot.emp_gjj_matching)} "
                f"| {fmt_money(tot.co_ss_shortfall)} | {fmt_money(tot.emp_pension_matching)} "
                f"| {fmt_money(tot.total_company_shortfall)} | {fmt_money(tot.total_employee_matching)} |"
            )
        lines.append("")

    if report.reconciliation_items:
        lines.extend(
            [
                "## 三、逐月加总核平验算",
                "",
                "| 核验项 | 口径 | 年度 | 官方合计 | 逐月加总 | 差额 | 结论 |",
                "|---|---|---:|---:|---:|---:|---|",
            ]
        )
        for it in report.reconciliation_items:
            yr_str = str(it.year) if it.year is not None else "全周期"
            status = "PASS" if it.passed else "FAIL"
            lines.append(
                f"| {it.label} | `{it.scope}` | {yr_str} "
                f"| {fmt_money(it.expected)} | {fmt_money(it.actual)} | {fmt_money(it.diff)} | {status} |"
            )
        lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministic personal payroll & social benefits compliance audit engine."
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to input JSON file containing tax records, cycles, and reconciliation targets.",
    )
    parser.add_argument(
        "--format",
        choices=("json", "md"),
        default="json",
        help="Output format: 'json' or 'md' (Markdown summary tables). Default: json.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output file path. When omitted, writes to stdout without touching disk.",
    )
    parser.add_argument(
        "--allow-reconcile-diff",
        action="store_true",
        help="Do not exit non-zero when reconciliation checks fail (diagnostic mode).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    raw_text = args.input.read_text(encoding="utf-8")
    data = json.loads(raw_text)

    exit_code = 0
    try:
        report = run_audit(data, strict_reconcile=not args.allow_reconcile_diff)
    except ReconciliationError as exc:
        report = exc.report
        exit_code = 2
        print(f"ERROR: {exc}", file=sys.stderr)

    if args.format == "json":
        rendered = json.dumps(report_to_dict(report), ensure_ascii=False, indent=2) + "\n"
    else:
        rendered = render_markdown(report)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
