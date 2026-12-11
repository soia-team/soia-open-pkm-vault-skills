#!/usr/bin/env python3
"""Pre-publish multi-platform compliance & CN/Global routing gate.

Scans a Markdown draft across 4 rule layers:
1. cn_redline: domestic sensitive political/regulatory/satirical phrasing (blocks direct CN publish)
2. finance_insurance: financial & insurance regulatory redlines (guaranteed return, bank collapse, etc.)
3. ad_law_limit: Chinese Advertising Law superlatives & traffic-throttling triggers
4. privacy_leak: raw phone numbers or personal contact leaks

Outputs a structured JSON verdict:
- GREEN_ALL: safe for both CN (WeChat MP / Xiaohongshu / Channels) and Global (X / YouTube)
- YELLOW_REWRITE_FOR_CN: rewrite highlighted phrases before CN publish; original usable for notes/global
- RED_BLOCK_CN: do NOT publish directly to CN platforms; requires angle reframing or keep private/global
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

# (regex, severity, category, suggestion)
CN_REDLINE_RULES: List[Tuple[str, str, str, str]] = [
    (r"以中国政府的尿性|政府尿性|官僚体制|极权|独裁|专制|政权|党争|清洗|落马", "red", "cn_redline", "删除情绪化或涉政表述，改为客观制度/机制描述"),
    (r"强推|国家到底图什么|到底图个啥|脱裤子放屁", "red", "cn_redline", "标题与正文改为中性科普口径，如「数字人民币 2.0 升级背后的金融逻辑」"),
    (r"封城|上海封城|动态清零", "red", "cn_redline", "删除敏感历史事件举例，改为日常消费/应急场景类比"),
    (r"掌握这本账.{0,6}掌握了权力|货币是\s*power|割韭菜|收割老百姓|隐形抢劫|国家机器|思想钢印", "red", "cn_redline", "改用中性经济学表述（如「货币清算体系」「通胀对购买力的稀释效应」）"),
    (r"习近平|特朗普|川普|拜登|普京|中南海|政治局|中共|共产党|台独|港独", "red", "cn_redline", "严禁出现在境内科普稿中，直接剔除或按政策合规重述"),
]

FINANCE_INSURANCE_RULES: List[Tuple[str, str, str, str]] = [
    (r"保本保收益|稳赚不赔|零风险|绝对保本|躺赚|暴富|翻倍收益", "red", "finance_insurance", "金融/保险严禁承诺收益，改为「历史演示口径，具体以合同条款为准」"),
    (r"银行爆雷|银行破产|银行倒闭|财政崩溃|发不出工资|存款清零", "yellow", "finance_insurance", "避免唱衰金融机构，改为「中小银行合并重组 / 关注 50 万存款保险红线」"),
    (r"百分百避坑|必买|闭眼入|无脑买|全网最划算|吊打一切产品", "yellow", "finance_insurance", "改为「不同家庭适配条件分析，建议结合现金流与健康告知独立评估」"),
    (r"癌症的初期症状|包治百病|特效偏方", "red", "finance_insurance", "严禁非专业医疗定性，改为「请以三甲医院临床诊断为准」"),
]

AD_LAW_LIMIT_RULES: List[Tuple[str, str, str, str]] = [
    (r"全网第一|第一名|唯一|史上最|100%|百分百|绝对安全|绝对不会|顶级|国家级|最高级", "yellow", "ad_law_limit", "替换广告法极限词，改为「代表性案例」「较高概率」「主流方案之一」"),
    (r"赶紧加微|加我微信|私信领|评论区扣|限时名额|马上涨价", "yellow", "ad_law_limit", "小红书/视频号易限流，改为温和互动引导或放评论区置顶"),
]

PRIVACY_RULES: List[Tuple[str, str, str, str]] = [
    (r"(?<!\d)1[3-9]\d{9}(?!\d)", "yellow", "privacy_leak", "疑似明文手机号，发布前必须脱敏删除"),
]


def check_text(text: str, industry: str = "general") -> dict:
    rules = list(CN_REDLINE_RULES) + list(AD_LAW_LIMIT_RULES) + list(PRIVACY_RULES)
    if industry == "insurance-finance":
        rules.extend(FINANCE_INSURANCE_RULES)

    findings: List[dict] = []
    red_count = 0
    yellow_count = 0
    by_category: Dict[str, int] = {}

    in_frontmatter = False
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if line_no == 1 and line == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if line == "---":
                in_frontmatter = False
            continue
        if not line:
            continue
        # Strip internal Obsidian wikilink paths & image file paths so only visible published copy is checked
        visible = re.sub(r"!\[\[[^\]]+\]\]", "", line)
        visible = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", visible)
        visible = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", visible)
        visible = re.sub(r"\[\[[^\]]+\]\]", "", visible)
        for pat, sev, cat, sug in rules:
            for m in re.finditer(pat, visible):
                matched = m.group(0)
                if cat == "ad_law_limit" and matched == "100%" and re.search(r"100%\s*(?:准备金|保证金|集中存管|缴纳)", visible[max(0, m.start() - 4) : m.end() + 10]):
                    continue
                if cat == "privacy_leak":
                    matched = matched[:3] + "****" + matched[-4:]
                    ctx = "[已脱敏行]"
                else:
                    start = max(0, m.start() - 18)
                    end = min(len(visible), m.end() + 18)
                    ctx = visible[start:end]
                findings.append(
                    {
                        "line": line_no,
                        "severity": sev,
                        "category": cat,
                        "matched": matched,
                        "context": ctx,
                        "suggestion": sug,
                    }
                )
                by_category[cat] = by_category.get(cat, 0) + 1
                if sev == "red":
                    red_count += 1
                else:
                    yellow_count += 1

    cn_redline_hits = by_category.get("cn_redline", 0)
    fin_red_hits = sum(1 for f in findings if f["category"] == "finance_insurance" and f["severity"] == "red")

    if cn_redline_hits >= 3 or (cn_redline_hits >= 1 and fin_red_hits >= 1):
        verdict = "RED_BLOCK_CN"
        platform_matrix = {
            "公众号": "block_direct_require_reframe",
            "小红书": "block_direct_require_reframe",
            "视频号/抖音": "block_direct_require_reframe",
            "海外_X_YouTube": "allow_with_review",
        }
    elif red_count > 0 or yellow_count > 0:
        verdict = "YELLOW_REWRITE_FOR_CN"
        platform_matrix = {
            "公众号": "rewrite_flagged_phrases",
            "小红书": "rewrite_flagged_phrases",
            "视频号/抖音": "rewrite_flagged_phrases",
            "海外_X_YouTube": "allow",
        }
    else:
        verdict = "GREEN_ALL"
        platform_matrix = {
            "公众号": "allow",
            "小红书": "allow",
            "视频号/抖音": "allow",
            "海外_X_YouTube": "allow",
        }

    return {
        "ok": True,
        "industry": industry,
        "verdict": verdict,
        "red_count": red_count,
        "yellow_count": yellow_count,
        "by_category": by_category,
        "platform_matrix": platform_matrix,
        "findings_count": len(findings),
        "findings": findings[:50],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-publish CN/Global compliance & routing gate.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_chk = sub.add_parser("check", help="Scan a Markdown draft and output platform routing verdict.")
    p_chk.add_argument("--file", required=True, help="Path to Markdown draft")
    p_chk.add_argument("--industry", choices=("general", "insurance-finance"), default="insurance-finance")
    p_chk.add_argument("--json", action="store_true")

    args = parser.parse_args()
    if args.command == "check":
        path = Path(args.file).expanduser().resolve()
        if not path.is_file():
            print(json.dumps({"ok": False, "error": f"file_not_found: {path}"}))
            return 1
        report = check_text(path.read_text(encoding="utf-8", errors="ignore"), industry=args.industry)
        report["file"] = str(path)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
