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
                {"date": "2026-07-29", "case_no": "(2026)示例执0001号", "amount_yuan": 50000}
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


def test_historical_executives_captive_client_and_ma_phase(tmp_path: Path):
    mod = _load_module()
    snap = {
        "company_name": "示例险企科技外包有限公司",
        "uscc": "91000000MA00000009",
        "status": "开业",
        "registered_capital_wan": 5000,
        "paid_in_capital_wan": 2900,
        "annual_reports": [{"year": 2025, "insured_count": 67}],
        "ip_count": 46,
        "historical_executives": [
            {
                "name": "甲某",
                "role": "经理",
                "tenure": "2016-2021",
                "background": "原某险企信息官，离任后另设同业科技公司",
                "founded_competing_company": True,
            }
        ],
        "historical_shareholders": [
            {"name": "历史投资方A", "period": "2016-2019", "note": "早期财务投资人，2019 退出"}
        ],
        "captive_client": "原某问题险企（现已由国资新设险企承接）",
        "ma_restructuring_status": "母公司处于破产重整信托托管期，存在被新设险企收购剥离预期",
    }
    report = mod.evaluate_company(snap)
    assert report.overall_level == "AMBER"
    codes = {f.code for f in report.findings}
    assert "HISTORICAL_EXEC_SPINOFF" in codes
    assert "CAPTIVE_OUTSOURCING_RISK" in codes
    assert "MA_RESTRUCTURING_PHASE" in codes

    md = mod.render_markdown(snap, report)
    assert "## 历史高管与历史股东演进" in md
    assert "## 业务起源、大客户依赖与并购重组动向" in md
    assert "甲某" in md
    assert "历史投资方A" in md


def test_asset_benefit_transfer_and_regulatory_approval():
    mod = _load_module()
    snap = {
        "company_name": "示例险企科技子公司",
        "uscc": "91000000MA00000010",
        "status": "开业",
        "registered_capital_wan": 5000,
        "paid_in_capital_wan": 2900,
        "annual_reports": [{"year": 2025, "insured_count": 67}],
        "tax_haven_exit_vehicles": [
            {
                "name": "某税收洼地示例股权投资合伙企业（有限合伙）",
                "beneficiaries": "乙某 50%、丙某 30%、甲某 20%",
                "exit_date": "2019-05-15",
                "canceled_date": "2019-07-29",
                "note": "集团关联方接盘后 2 个月简易注销",
            }
        ],
        "asset_transfer_signals": [
            "历史核心合伙人丙某体外实控同业科技公司与标的共用公示电话与邮箱"
        ],
        "regulatory_approval_status": {
            "pending": True,
            "stage": "地方监管局通过 → 国家监管总局审批中",
            "public_status": "公开官网暂未公示核准批文",
            "detail": "股权仍在重整信托池，待国家金融监管总局最终核准后办理工商过户。",
        },
    }
    report = mod.evaluate_company(snap)
    assert report.overall_level == "AMBER"
    codes = {f.code for f in report.findings}
    assert "TAX_HAVEN_EXIT_VEHICLE" in codes
    assert "ASSET_TRANSFER_TO_RELATED_ENTITY" in codes
    assert "REGULATORY_APPROVAL_PENDING" in codes

    md = mod.render_markdown(snap, report)
    assert "## 资产受益链、资产转移与监管审批状态" in md
    assert "某税收洼地示例股权投资合伙企业（有限合伙）" in md
    assert "地方监管局通过 → 国家监管总局审批中" in md


def test_subsidiaries_branches_and_exec_drilldown():
    mod = _load_module()
    snap = {
        "company_name": "示例控股科技集团",
        "uscc": "91000000MA00000011",
        "status": "开业",
        "registered_capital_wan": 5000,
        "paid_in_capital_wan": 5000,
        "annual_reports": [{"year": 2025, "insured_count": 30}],
        "historical_executives": [{"name": "甲某", "role": "经理", "tenure": "2016-2021"}],
        "subsidiaries": [
            {
                "name": "示例保险经纪子公司",
                "status": "开业",
                "share_pct": "100%",
                "legal_rep": "甲某",
                "executives": ["丁某(财务)"],
                "insured_count": 6,
                "labor_cases": [{"cause": "劳动争议"}],
            },
            {"name": "示例历史子公司A", "status": "注销", "share_pct": "100%", "legal_rep": "戊某"},
            {"name": "示例历史子公司B", "status": "注销", "share_pct": "90%", "legal_rep": "戊某"},
        ],
        "branches": [
            {"name": "示例上海分公司", "status": "开业", "share_pct": "分支机构", "legal_rep": "己某", "insured_count": 15}
        ],
    }
    report = mod.evaluate_company(snap)
    assert report.overall_level == "AMBER"
    codes = {f.code for f in report.findings}
    assert "SUBSIDIARY_RISK_CONTAGION" in codes
    assert "SUBSIDIARY_MASS_CANCEL" in codes
    assert "SUBSIDIARY_EXEC_OVERLAP" in codes

    md = mod.render_markdown(snap, report)
    assert "## 子公司、分支机构及下属高管递归穿透" in md
    assert "示例保险经纪子公司" in md
    assert "示例上海分公司" in md


def test_recursive_grandchild_and_cycle_protection():
    mod = _load_module()
    snap = {
        "company_name": "顶层母公司",
        "uscc": "USCC_ROOT",
        "status": "开业",
        "historical_executives": [{"name": "甲某", "role": "经理"}],
        "subsidiaries": [
            {
                "name": "一级子公司",
                "uscc": "USCC_L1",
                "status": "开业",
                "share_pct": "100%",
                "legal_rep": "张某",
                "subsidiaries": [
                    {
                        "name": "二级孙公司",
                        "uscc": "USCC_L2",
                        "status": "开业",
                        "share_pct": "60%",
                        "legal_rep": "甲某",
                        "enforcements": [{"case_no": "(2026)执1号", "amount_yuan": 50000}],
                        "subsidiaries": [
                            {"name": "顶层母公司", "uscc": "USCC_ROOT", "status": "开业"}
                        ],
                    }
                ],
            }
        ],
    }
    report = mod.evaluate_company(snap)
    codes = {f.code for f in report.findings}
    assert "SUBSIDIARY_RISK_CONTAGION" in codes
    assert "SUBSIDIARY_EXEC_OVERLAP" in codes
    md = mod.render_markdown(snap, report)
    assert "L2 下级子公司" in md
    assert "↳ 二级孙公司" in md


def test_related_party_disclosure_ledger_and_contract_cliff():
    mod = _load_module()
    snap = {
        "company_name": "示例科技服务有限公司",
        "uscc": "91000000MA00000012",
        "status": "开业",
        "related_party_disclosures": [
            {"period": "2023", "amount_wan": 2000.0, "note": "年度系统运维服务"},
            {"period": "2024", "amount_wan": 2000.0, "note": "年度系统运维服务"},
            {"period": "2025", "amount_wan": 0.0, "note": "协议到期后未见新重大披露"},
        ],
    }
    report = mod.evaluate_company(snap)
    assert report.overall_level == "AMBER"
    codes = {f.code for f in report.findings}
    assert "DISCLOSED_REVENUE_LEDGER" in codes
    assert "CONTRACT_CLIFF_ALERT" in codes
    md = mod.render_markdown(snap, report)
    assert "## 公开关联交易账本（强披露甲方核验）" in md
    assert "2,000.00" in md


def test_official_website_audit_procurement_and_disclosure():
    mod = _load_module()
    snap = {
        "company_name": "示例国有控股寿险股份有限公司",
        "uscc": "91370000MA00000099",
        "status": "开业",
        "registered_capital_wan": 1700000,
        "paid_in_capital_wan": 1700000,
        "annual_reports": [{"year": 2025, "insured_count": 47}],
        "official_website_audit": {
            "url": "https://example-insurer.com",
            "governance_summary": "设20个一级部门（含信息科技中心），高管9人",
            "missing_mandatory_disclosures": ["偿付能力季度报告", "年度信息披露报告"],
            "procurement_summary": {
                "total_notices": 480,
                "awarded_count": 172,
                "it_outsourcing_pool": ["中科软", "东华软件", "上海新致", "高伟达", "深圳鹏开"],
                "related_vendor_zero_awards": ["关联科技外包有限公司"],
                "key_vendors": [
                    {
                        "project": "新会计准则实施项目",
                        "vendor": "某头部云科技公司",
                        "amount_wan": 1120.0,
                        "method": "公开招标",
                    }
                ],
            },
            "field_intel_notes": [
                {
                    "note": "法理济南单总部，过渡期北京总部人员挂靠北京市分公司",
                    "cross_check": "印证济南总部参保47人、分支289人及北京大额职场整租",
                }
            ],
        },
    }
    report = mod.evaluate_company(snap)
    assert report.overall_level == "AMBER"
    codes = {f.code for f in report.findings}
    assert "WEBSITE_DISCLOSURE_GAP" in codes
    assert "RELATED_VENDOR_ZERO_AWARDS" in codes
    md = mod.render_markdown(snap, report)
    assert "## 官网深度审计（信息披露与招投标穿透）" in md
    assert "新会计准则实施项目" in md
    assert "IT 通用外包人力框架池" in md
    assert "一线知情补充与公开数据交叉印证" in md


def test_risk_quadrants_four_dimensions():
    mod = _load_module()
    snap = {
        "company_name": "示例关联风险关注企业",
        "uscc": "91370000MA00000100",
        "status": "开业",
        "risk_quadrants": {
            "self_risk_count": 0,
            "related_risk_count": 47,
            "historical_risk_count": 6,
            "notice_count": 32,
            "self_risk_highlights": [],
            "related_risk_highlights": ["主要来自参股基金被投企业及历史承接主体司法/股权冻结"],
            "historical_risk_highlights": ["历史被执行及经营异常已移出"],
            "notice_highlights": ["法定代表人及注册地址变更", "新增分支机构"],
        },
    }
    report = mod.evaluate_company(snap)
    assert report.overall_level == "AMBER"
    codes = {f.code for f in report.findings}
    assert "HIGH_RELATED_RISK_EXPOSURE" in codes
    assert "HISTORICAL_RISK_FOOTPRINT" in codes
    md = mod.render_markdown(snap, report)
    assert "## 商业征信四维风险扫描（自身 / 关联 / 历史 / 提示）" in md
    assert "`47`" in md
    assert "`6`" in md
    assert "`32`" in md


def test_cli_generates_dual_summary_and_detail_reports(tmp_path: Path):
    snap = tmp_path / "snap.json"
    sum_out = tmp_path / "00_尽调总览与执行摘要.md"
    md_out = tmp_path / "01_企业尽调与风险审计报告.md"
    snap.write_text(
        json.dumps(
            {
                "company_name": "双报告测试科技有限公司",
                "uscc": "91370500MA00000101",
                "status": "开业",
                "founded_date": "2020-01-01",
                "legal_representative": "测试人",
                "registered_capital_wan": 500,
                "paid_in_capital_wan": 500,
                "annual_reports": [{"year": 2025, "insured_count": 12}],
                "risk_quadrants": {
                    "self_risk_count": 0,
                    "related_risk_count": 2,
                    "historical_risk_count": 0,
                    "notice_count": 3,
                },
                "shareholders": [
                    {
                        "name": "测试大股东",
                        "type": "自然人",
                        "share_pct": "60%",
                        "subscribed_wan": 300,
                        "paid_wan": 300,
                        "associated_summary": "实控人，另控杭州某物联网公司（80%）",
                    },
                    {
                        "name": "测试二股东",
                        "type": "自然人",
                        "share_pct": "40%",
                        "subscribed_wan": 200,
                        "paid_wan": 200,
                        "associated_summary": "无大型实业背景，倾向个人财务投资人",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--input",
            str(snap),
            "--summary-out",
            str(sum_out),
            "--markdown-out",
            str(md_out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    sum_text = sum_out.read_text(encoding="utf-8")
    detail_text = md_out.read_text(encoding="utf-8")
    assert "双报告测试科技有限公司：尽调总览与执行摘要" in sum_text
    assert "[[01_企业尽调与风险审计报告]]" in sum_text
    assert "## 核心股东与关联画像" in sum_text
    assert "测试二股东" in sum_text
    assert "双报告测试科技有限公司：企业尽调与风险审计报告" in detail_text
    assert "## 股东结构与核心股东穿透画像" in detail_text
    assert "杭州某物联网公司" in detail_text








