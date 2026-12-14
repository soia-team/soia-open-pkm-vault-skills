"""Unit tests for soia-pkm-audit-personal-benefits deterministic audit engine."""

from __future__ import annotations

from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "soia-pkm-audit-personal-benefits"
    / "scripts"
    / "audit_benefits.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("audit_benefits", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class AuditPersonalBenefitsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_module()

    def test_net_deduction_auto_restoration_and_theoretical_net_pay(self) -> None:
        res = self.mod.audit_monthly_record(
            {
                "month": "2023-03",
                "declared_salary": "26000.00",
                "declared_special_deduction": "0.00",
                "actual_personal_3x1j": "4000.00",
                "declared_tax": "1500.00",
                "other_deductions": "100.00",
                "actual_bank_net": "24400.00",
            }
        )
        self.assertTrue(res.is_net_deduction_mode)
        self.assertEqual(res.restored_gross_salary, Decimal("30000.00"))
        self.assertEqual(res.wage_income_for_base, Decimal("30000.00"))
        self.assertEqual(res.theoretical_net_pay, Decimal("24400.00"))
        self.assertEqual(res.bank_diff, Decimal("0.00"))

    def test_full_declaration_does_not_double_add_3x1j(self) -> None:
        res = self.mod.audit_monthly_record(
            {
                "month": "2023-04",
                "declared_salary": "30000.00",
                "declared_special_deduction": "4000.00",
                "actual_personal_3x1j": "4000.00",
                "declared_tax": "1500.00",
            }
        )
        self.assertFalse(res.is_net_deduction_mode)
        self.assertEqual(res.restored_gross_salary, Decimal("30000.00"))
        self.assertEqual(res.theoretical_net_pay, Decimal("24500.00"))

    def test_july_cycle_300pct_cap_and_external_income_excluded(self) -> None:
        monthly_records = []
        for m in range(1, 13):
            monthly_records.append(
                {
                    "month": f"2023-{m:02d}",
                    "declared_salary": "30000.00",
                    "declared_special_deduction": "0.00",
                    "actual_personal_3x1j": "4000.00",
                    "declared_tax": "2000.00",
                    "annual_bonus": "60000.00" if m == 12 else "0.00",
                    "external_income": "24000.00" if m == 6 else "0.00",
                }
            )

        payload = {
            "employee_label": "示例员工",
            "company_label": "示例科技有限公司",
            "city": "beijing",
            "gjj_company_rate": "0.12",
            "monthly_tax_records": monthly_records,
            "cycles": [
                {
                    "cycle_year": 2024,
                    "start_month": "2024-07",
                    "end_month": "2025-06",
                    "actual_ss_base": "20000.00",
                    "actual_gjj_base": "20000.00",
                }
            ],
        }
        report = self.mod.run_audit(payload)
        ann_2023 = report.annual_summaries[2023]
        self.assertEqual(ann_2023.net_deduction_months, 12)
        self.assertEqual(ann_2023.restored_gross_salary_total, Decimal("408000.00"))
        self.assertEqual(ann_2023.annual_bonus_total, Decimal("60000.00"))
        self.assertEqual(ann_2023.external_income_total, Decimal("24000.00"))
        self.assertEqual(ann_2023.wage_income_for_base_total, Decimal("468000.00"))

        cyc = report.cycle_results[0]
        self.assertEqual(cyc.evidence_tier, "verified")
        self.assertEqual(cyc.raw_avg_monthly, Decimal("39000.00"))
        # Beijing 2024 cap = 35283.00
        self.assertEqual(cyc.statutory_ss_base, Decimal("35283.00"))
        self.assertEqual(cyc.statutory_gjj_base, Decimal("35283.00"))
        self.assertEqual(cyc.ss_base_diff, Decimal("15283.00"))
        self.assertEqual(cyc.gjj_base_diff, Decimal("15283.00"))
        # Monthly: 15283 * 0.12 = 1833.96 * 12 = 22007.52
        self.assertEqual(cyc.co_gjj_shortfall, Decimal("22007.52"))
        self.assertEqual(cyc.emp_gjj_matching, Decimal("22007.52"))
        # Monthly: 15283 * 0.265 = 4049.995 -> ROUND_HALF_UP 4050.00 * 12 = 48600.00
        self.assertEqual(cyc.co_ss_shortfall, Decimal("48600.00"))
        # Monthly: 15283 * 0.08 = 1222.64 * 12 = 14671.68
        self.assertEqual(cyc.emp_pension_matching, Decimal("14671.68"))

    def test_covid_2020_exemption_switch_and_split_cap(self) -> None:
        base_payload = {
            "employee_label": "示例员工",
            "company_label": "示例科技有限公司",
            "city": "beijing",
            "prior_year_income_overrides": {
                "2018": {"total_wage_income": "360000.00", "evidence_tier": "estimated"}
            },
            "cycles": [
                {
                    "cycle_year": 2019,
                    "start_month": "2019-07",
                    "end_month": "2020-06",
                    "actual_ss_base": "13565.00",
                    "actual_gjj_base": "17786.00",
                }
            ],
        }
        # Beijing 2019 caps: ss_cap=23565, gjj_cap=27786 -> diffs both 10000.00
        # 2019-07..2020-01 = 7 normal months (rate 0.265 -> 2650/mo)
        # 2020-02..2020-06 = 5 covid-exempt months (rate 0.098 -> 980/mo)
        rep_exempt = self.mod.run_audit({**base_payload, "covid_2020_exemption": True})
        cyc_exempt = rep_exempt.cycle_results[0]
        self.assertEqual(cyc_exempt.statutory_ss_base, Decimal("23565.00"))
        self.assertEqual(cyc_exempt.statutory_gjj_base, Decimal("27786.00"))
        self.assertEqual(cyc_exempt.covid_exempt_months, 5)
        self.assertEqual(cyc_exempt.co_ss_shortfall, Decimal("23450.00"))

        rep_full = self.mod.run_audit({**base_payload, "covid_2020_exemption": False})
        cyc_full = rep_full.cycle_results[0]
        self.assertEqual(cyc_full.covid_exempt_months, 0)
        # 12 * 2650.00 = 31800.00
        self.assertEqual(cyc_full.co_ss_shortfall, Decimal("31800.00"))

    def test_custom_city_caps_and_evidence_tier_separation(self) -> None:
        payload = {
            "employee_label": "示例员工",
            "company_label": "示例科技有限公司",
            "city": "custom_city",
            "city_caps": {
                "custom_city": {
                    "2023": {"ss_cap": "30000.00", "gjj_cap": "30000.00"},
                    "2024": {"ss_cap": "32000.00", "gjj_cap": "32000.00"},
                }
            },
            "employer_ss_rates": {
                "pension": "0.16",
                "unemployment": "0.005",
                "injury": "0.005",
                "medical": "0.08",
            },
            "gjj_company_rate": "0.10",
            "prior_year_income_overrides": {
                "2022": {"total_wage_income": "300000.00", "evidence_tier": "estimated"},
                "2023": {"total_wage_income": "360000.00", "evidence_tier": "verified"},
            },
            "cycles": [
                {
                    "cycle_year": 2023,
                    "start_month": "2023-07",
                    "end_month": "2024-06",
                    "actual_ss_base": "20000.00",
                    "actual_gjj_base": "20000.00",
                },
                {
                    "cycle_year": 2024,
                    "start_month": "2024-07",
                    "end_month": "2025-06",
                    "actual_ss_base": "20000.00",
                    "actual_gjj_base": "20000.00",
                },
            ],
        }
        report = self.mod.run_audit(payload)
        # 2023 estimated: diff=5000, 12m: co_gjj=6000, co_ss=5000*0.25*12=15000
        self.assertEqual(report.estimated_totals.cycles_count, 1)
        self.assertEqual(report.estimated_totals.co_gjj_shortfall, Decimal("6000.00"))
        self.assertEqual(report.estimated_totals.co_ss_shortfall, Decimal("15000.00"))
        # 2024 verified: diff=10000, 12m: co_gjj=12000, co_ss=10000*0.25*12=30000
        self.assertEqual(report.verified_totals.cycles_count, 1)
        self.assertEqual(report.verified_totals.co_gjj_shortfall, Decimal("12000.00"))
        self.assertEqual(report.verified_totals.co_ss_shortfall, Decimal("30000.00"))
        # Grand totals
        self.assertEqual(report.grand_totals.co_gjj_shortfall, Decimal("18000.00"))
        self.assertEqual(report.grand_totals.co_ss_shortfall, Decimal("45000.00"))

    def test_reconciliation_pass_and_fail(self) -> None:
        base = {
            "city": "beijing",
            "monthly_tax_records": [
                {
                    "month": "2024-01",
                    "declared_salary": "20000.00",
                    "declared_special_deduction": "3000.00",
                    "actual_personal_3x1j": "3000.00",
                    "declared_tax": "500.00",
                },
                {
                    "month": "2024-02",
                    "declared_salary": "20000.00",
                    "declared_special_deduction": "3000.00",
                    "actual_personal_3x1j": "3000.00",
                    "declared_tax": "500.00",
                },
            ],
            "reconciliation_targets": [
                {
                    "label": "2024申报工资合计",
                    "scope": "tax_declared_salary",
                    "year": 2024,
                    "expected": "40000.00",
                },
                {
                    "label": "社保官方年度实缴核平",
                    "scope": "items",
                    "values": ["1200.50", "1200.50"],
                    "expected": "2401.00",
                },
            ],
        }
        report_ok = self.mod.run_audit(base, strict_reconcile=True)
        self.assertTrue(report_ok.reconciliation_passed)
        self.assertEqual(len(report_ok.reconciliation_items), 2)

        bad = json.loads(json.dumps(base))
        bad["reconciliation_targets"][0]["expected"] = "40000.01"
        with self.assertRaises(self.mod.ReconciliationError) as ctx:
            self.mod.run_audit(bad, strict_reconcile=True)
        self.assertFalse(ctx.exception.report.reconciliation_passed)
        self.assertEqual(ctx.exception.report.reconciliation_items[0].diff, Decimal("-0.01"))

    def test_cli_json_md_output_and_reconcile_exit_code(self) -> None:
        sample = {
            "employee_label": "示例员工",
            "company_label": "示例科技有限公司",
            "city": "beijing",
            "monthly_tax_records": [
                {
                    "month": f"2023-{m:02d}",
                    "declared_salary": "25000.00",
                    "declared_special_deduction": "0.00",
                    "actual_personal_3x1j": "3500.00",
                    "declared_tax": "1200.00",
                }
                for m in range(1, 13)
            ],
            "cycles": [
                {
                    "cycle_year": 2024,
                    "start_month": "2024-07",
                    "end_month": "2025-06",
                    "actual_ss_base": "20000.00",
                    "actual_gjj_base": "20000.00",
                }
            ],
            "reconciliation_targets": [
                {
                    "label": "2023年度申报工资",
                    "scope": "tax_declared_salary",
                    "year": 2023,
                    "expected": "300000.00",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            inp = tmp_dir / "input.json"
            md_out = tmp_dir / "summary.md"
            inp.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")

            proc_json = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--input", str(inp), "--format", "json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_json.returncode, 0, proc_json.stderr)
            parsed = json.loads(proc_json.stdout)
            self.assertTrue(parsed["reconciliation_passed"])
            self.assertEqual(parsed["grand_totals"]["co_gjj_shortfall"], "12240.00")

            proc_md = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_PATH),
                    "--input",
                    str(inp),
                    "--format",
                    "md",
                    "--output",
                    str(md_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_md.returncode, 0, proc_md.stderr)
            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("示例科技有限公司", md_text)
            self.assertIn("实测铁证段", md_text)
            self.assertIn("12240.00", md_text)
            self.assertIn("PASS", md_text)

            # Force a reconciliation mismatch -> exit code 2
            bad_inp = tmp_dir / "bad.json"
            sample["reconciliation_targets"][0]["expected"] = "300000.05"
            bad_inp.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
            proc_fail = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--input", str(bad_inp), "--format", "json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 2)
            self.assertIn("Reconciliation check failed", proc_fail.stderr)
            fail_payload = json.loads(proc_fail.stdout)
            self.assertFalse(fail_payload["reconciliation_passed"])


if __name__ == "__main__":
    unittest.main()
