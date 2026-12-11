"""Unit tests for soia-pkm-profile-company risk scorer."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "soia-pkm-profile-company"
    / "scripts"
    / "company_risk_score.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("company_risk_score", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_healthy_company_is_green():
    mod = _load_module()
    report = mod.evaluate_company(
        {
            "company_name": "稳健科技有限公司",
            "uscc": "91110108MA00000001",
            "status": "开业",
            "registered_capital_wan": 1000,
            "paid_in_capital_wan": 800,
            "annual_reports": [
                {"year": 2024, "insured_count": 45},
                {"year": 2025, "insured_count": 52},
            ],
            "ip_count": 18,
        }
    )
    assert report.overall_level == "GREEN"
    assert report.score == 0
    codes = {f.code for f in report.findings}
    assert "ACTIVE_TEAM" in codes
    assert "PAID_CAPITAL_SOLID" in codes
    assert "IP_ASSETS" in codes


def test_shell_company_with_enforcement_and_shell_swap_is_red():
    mod = _load_module()
    report = mod.evaluate_company(
        {
            "company_name": "示例空壳教育咨询有限公司",
            "uscc": "91370000MA00000002",
            "status": "开业（经营异常）",
            "registered_capital_wan": 1000,
            "paid_in_capital_wan": 0,
            "abnormal_records": [
                {"date": "2024-12-30", "reason": "通过登记的住所或者经营场所无法联系的", "removed": False}
            ],
            "annual_reports": [
                {"year": 2023, "insured_count": 0},
                {"year": 2024, "insured_count": 0},
                {"year": 2025, "insured_count": 0},
            ],
            "enforcements": [
                {"date": "2026-07-29", "case_no": "(2026)鲁1302执0001号", "amount_yuan": 80402}
            ],
            "related_companies": [
                {"name": "示例新壳教育咨询有限公司", "founded_date": "2026-07-21"}
            ],
            "scope_violations": ["无对外劳务合作经营资格却组织赴日韩劳务面试"],
        }
    )
    assert report.overall_level == "RED"
    codes = {f.code for f in report.findings}
    assert "ABNORMAL_ACTIVE" in codes
    assert "SHELL_ZERO_INSURED" in codes
    assert "ENFORCEMENT_RECORD" in codes
    assert "SHELL_SWAP_ALERT" in codes
    assert "SCOPE_VIOLATION" in codes


def test_cli_generates_markdown_report(tmp_path: Path):
    snap = tmp_path / "snap.json"
    md_out = tmp_path / "01_企业尽调与风险审计报告.md"
    snap.write_text(
        json.dumps(
            {
                "company_name": "测试劳资关注公司",
                "uscc": "91310000MA00000003",
                "status": "存续",
                "founded_date": "2020-05-01",
                "legal_representative": "张三",
                "registered_capital_wan": 500,
                "paid_in_capital_wan": 0,
                "judicial_cases": [{"date": "2025-11-10", "cause": "追索劳动报酬纠纷"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--input", str(snap), "--markdown-out", str(md_out)],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["overall_level"] == "AMBER"
    md_text = md_out.read_text(encoding="utf-8")
    assert "测试劳资关注公司：企业尽调与风险审计报告" in md_text
    assert "LABOR_DISPUTE" in md_text
