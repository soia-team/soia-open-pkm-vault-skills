"""Unit tests for soia-pkm-compliance-gate."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "soia-pkm-compliance-gate"
    / "scripts"
    / "compliance_gate.py"
)

SPEC = importlib.util.spec_from_file_location("compliance_gate", SCRIPT_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["compliance_gate"] = MOD
SPEC.loader.exec_module(MOD)


class TestComplianceGate(unittest.TestCase):
    def test_clean_tech_finance_article_is_green(self) -> None:
        text = "# 数字人民币 2.0 升级科普\n\n本文客观梳理央行清算架构与普通用户日常支付体验的变化，不构成投资建议。\n"
        res = MOD.check_text(text, industry="insurance-finance")
        self.assertEqual(res["verdict"], "GREEN_ALL")
        self.assertEqual(res["red_count"], 0)
        self.assertEqual(res["yellow_count"], 0)

    def test_redline_article_blocks_direct_cn_publish(self) -> None:
        text = "# 强推数字人民币，国家到底图什么\n\n当年上海封城时期大家用可乐换泡面，掌握这本账就掌握了权力，银行爆雷风险大。\n"
        res = MOD.check_text(text, industry="insurance-finance")
        self.assertEqual(res["verdict"], "RED_BLOCK_CN")
        self.assertGreaterEqual(res["red_count"], 3)
        self.assertEqual(res["platform_matrix"]["公众号"], "block_direct_require_reframe")
        self.assertEqual(res["platform_matrix"]["海外_X_YouTube"], "allow_with_review")

    def test_insurance_finance_superlatives_trigger_yellow_rewrite(self) -> None:
        text = "# 家庭保单规划指南\n\n这款储蓄产品全网第一、百分百避坑，建议结合预算配置。\n"
        res = MOD.check_text(text, industry="insurance-finance")
        self.assertEqual(res["verdict"], "YELLOW_REWRITE_FOR_CN")
        self.assertEqual(res["platform_matrix"]["小红书"], "rewrite_flagged_phrases")


if __name__ == "__main__":
    unittest.main()
