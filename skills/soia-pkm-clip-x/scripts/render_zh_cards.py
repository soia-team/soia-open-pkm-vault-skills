#!/usr/bin/env python3
"""render_zh_cards.py — Render editorial light-mode 2x HD Chinese cards from a JSON spec.

Designed for translating foreign-language X infographic/carousel posts into clean,
publication-grade Chinese reading cards (white paper background, navy serif headings,
structured checklist box, and bottom rule/action tip callout).

Usage:
    python3 render_zh_cards.py --spec cards.json --out-dir ./_配图/<subdir>

JSON schema:
    {
      "series_title": "值得终身自学的 8 大复利主题",
      "source_credit": "译自 @example",
      "cards": [
        {
          "type": "cover",
          "filename": "01_zh.png",
          "tag": "专题指南",
          "title": "主标题",
          "subtitle": "副标题",
          "lead": "首段导语（自动首字下沉）",
          "tip_label": "规则",
          "tip": "底部小提示"
        },
        {
          "type": "overview",
          "filename": "02_zh.png",
          "tag": "全貌总览",
          "title": "八大主题图谱",
          "items": [["01 主题", "一句话说明"]],
          "tip_label": "规则",
          "tip": "底部小提示"
        },
        {
          "type": "card",
          "filename": "03_zh.png",
          "tag": "第 01 节",
          "title": "小节标题",
          "lead": "核心观点段落",
          "box_title": "核心要点",
          "bullets": ["要点一", "要点二"],
          "body": "补充阐释段落",
          "tip_label": "行动提示",
          "tip": "底部小提示"
        }
      ]
    }
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

CSS_BASE = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  width: 760px; height: 980px;
  background: #FFFFFF; color: #1A1E24;
  font-family: "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  overflow: hidden;
}
.serif {
  font-family: "Songti SC", "STSong", "Noto Serif CJK SC", Georgia, serif;
}
.page {
  width: 760px; height: 980px;
  padding: 46px 56px 52px 56px;
  display: flex; flex-direction: column;
}
.header {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 15px; color: #7A8594; letter-spacing: 0.5px;
  padding-bottom: 14px; border-bottom: 1px solid #E5E9F0;
  margin-bottom: 34px;
}
.section-tag {
  font-size: 16px; color: #5C6B80; letter-spacing: 1.5px;
  margin-bottom: 10px; font-weight: 500;
}
.h1 {
  font-size: 46px; font-weight: 700; color: #1A2F4E;
  line-height: 1.25; margin-bottom: 24px;
}
.lead {
  font-size: 24px; line-height: 1.68; color: #242B35;
  margin-bottom: 28px;
}
.diagram-box {
  border: 1.5px solid #D5DDE8; border-radius: 10px;
  background: #FAFBFD; padding: 24px 28px;
  margin-bottom: 28px;
}
.diagram-title {
  font-size: 15px; color: #64748B; letter-spacing: 1px;
  margin-bottom: 16px; font-weight: 600;
}
.skill-grid {
  display: grid; grid-template-columns: 1fr 1fr; gap: 14px 24px;
}
.skill-item {
  display: flex; align-items: center; gap: 10px;
  font-size: 21px; color: #1E293B; font-weight: 500;
}
.skill-num {
  width: 26px; height: 26px; border-radius: 50%;
  background: #E8EEF6; color: #1A2F4E;
  font-size: 14px; font-weight: 700;
  display: inline-flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.body-p {
  font-size: 22px; line-height: 1.72; color: #334155;
  margin-bottom: 24px;
}
.tip-box {
  margin-top: auto;
  background: #EDF1F7;
  border-left: 4px solid #1A2F4E;
  padding: 22px 26px;
  border-radius: 0 8px 8px 0;
}
.tip-label {
  font-size: 15px; font-weight: 700; color: #475569;
  letter-spacing: 1px; margin-bottom: 8px;
}
.tip-text {
  font-size: 20px; line-height: 1.6; color: #1E293B;
}
"""


def _esc(val: str) -> str:
    return html.escape(val or "").replace("\n", "<br>")


def _tip_block(card: dict) -> str:
    tip = (card.get("tip") or "").strip()
    if not tip:
        return ""
    label = _esc(card.get("tip_label") or "规则")
    return (
        f'<div class="tip-box">'
        f'<div class="tip-label">{label}</div>'
        f'<div class="tip-text">{_esc(tip)}</div>'
        f"</div>"
    )


def render_card_html(card: dict, series_title: str, page_no: int) -> str:
    """Build standalone editorial-style HTML for a single card dict."""
    ctype = (card.get("type") or "card").lower()
    if ctype == "cover":
        lead = (card.get("lead") or "").strip()
        if lead:
            first, rest = _esc(lead[0]), _esc(lead[1:])
            lead_html = f'<p class="quote-lead"><span class="serif dropcap">{first}</span>{rest}</p>'
        else:
            lead_html = ""
        sub = (card.get("subtitle") or "").strip()
        sub_html = f'<div class="cover-sub">{_esc(sub)}</div>' if sub else ""
        return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{CSS_BASE}
.top-rule {{ height: 5px; background: #1A2F4E; margin-bottom: 44px; }}
.cover-title {{ font-size: 62px; font-weight: 700; color: #1A2F4E; line-height: 1.28; margin-bottom: 32px; }}
.cover-sub {{ font-size: 26px; color: #475569; line-height: 1.6; margin-bottom: 42px; }}
.divider {{ height: 1px; background: #DDE3EC; margin-bottom: 36px; }}
.quote-lead {{ font-size: 24px; line-height: 1.75; color: #242B35; margin-bottom: 28px; }}
.dropcap {{ float: left; font-size: 64px; line-height: 0.92; padding-right: 12px; color: #1A2F4E; font-weight: 700; }}
</style></head><body>
<div class="page">
  <div class="top-rule"></div>
  <div class="section-tag">{_esc(card.get("tag") or series_title)}</div>
  <div class="serif cover-title">{_esc(card.get("title") or series_title)}</div>
  {sub_html}
  <div class="divider"></div>
  {lead_html}
  {_tip_block(card)}
</div>
</body></html>"""

    if ctype == "overview":
        rows = "\n".join(
            f'<div class="ov-row">'
            f'<div class="ov-badge serif">{_esc(str(item[0]))}</div>'
            f'<div class="ov-line"></div>'
            f'<div class="ov-desc">{_esc(str(item[1]))}</div>'
            f"</div>"
            for item in (card.get("items") or [])
            if isinstance(item, (list, tuple)) and len(item) >= 2
        )
        return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{CSS_BASE}
.ov-list {{ display: flex; flex-direction: column; gap: 16px; margin-top: 8px; margin-bottom: 24px; }}
.ov-row {{ display: flex; align-items: center; gap: 14px; }}
.ov-badge {{
  width: 170px; padding: 11px 16px;
  border: 1.5px solid #1A2F4E; border-radius: 8px;
  background: #F4F7FB; color: #1A2F4E;
  font-size: 21px; font-weight: 700; text-align: center; flex-shrink: 0;
}}
.ov-line {{ width: 28px; height: 2px; background: #94A3B8; flex-shrink: 0; }}
.ov-desc {{ font-size: 20px; color: #334155; }}
</style></head><body>
<div class="page">
  <div class="header"><span>{_esc(series_title)}</span><span>{page_no}</span></div>
  <div class="section-tag">{_esc(card.get("tag") or "全貌总览")}</div>
  <div class="serif h1">{_esc(card.get("title") or "")}</div>
  <div class="ov-list">{rows}</div>
  {_tip_block(card)}
</div>
</body></html>"""

    bullets = card.get("bullets") or []
    box_html = ""
    if bullets:
        items_html = "\n".join(
            f'<div class="skill-item"><span class="skill-num">{i}</span><span>{_esc(str(b))}</span></div>'
            for i, b in enumerate(bullets, 1)
        )
        box_title = _esc(card.get("box_title") or "核心要点")
        box_html = (
            f'<div class="diagram-box">'
            f'<div class="diagram-title">{box_title}</div>'
            f'<div class="skill-grid">{items_html}</div>'
            f"</div>"
        )
    lead_html = f'<p class="lead">{_esc(card.get("lead") or "")}</p>' if card.get("lead") else ""
    body_html = f'<p class="body-p">{_esc(card.get("body") or "")}</p>' if card.get("body") else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{CSS_BASE}
</style></head><body>
<div class="page">
  <div class="header"><span>{_esc(series_title)}</span><span>{page_no}</span></div>
  <div class="section-tag">{_esc(card.get("tag") or f"第 {page_no:02d} 节")}</div>
  <div class="serif h1">{_esc(card.get("title") or "")}</div>
  {lead_html}
  {box_html}
  {body_html}
  {_tip_block(card)}
</div>
</body></html>"""


def render_cards_from_spec(spec: dict, out_dir: Path, scale: int = 2) -> list[Path]:
    """Render all cards in ``spec`` to 2x PNG files inside ``out_dir`` via Playwright."""
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    series_title = str(spec.get("series_title") or "")
    cards = spec.get("cards") or []
    written: list[Path] = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except Exception:
            browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 760, "height": 980}, device_scale_factor=scale)
        for idx, card in enumerate(cards, 1):
            fname = str(card.get("filename") or f"{idx:02d}_zh.png")
            dest = out_dir / fname
            page.set_content(render_card_html(card, series_title, idx), wait_until="load")
            page.screenshot(path=str(dest), full_page=False)
            written.append(dest)
        browser.close()
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description="Render editorial light-mode Chinese cards from JSON spec.")
    ap.add_argument("--spec", required=True, help="Path to JSON card specification")
    ap.add_argument("--out-dir", required=True, help="Output directory for *_zh.png files")
    ap.add_argument("--scale", type=int, default=2, help="Device scale factor (default: 2)")
    args = ap.parse_args()

    spec_path = Path(args.spec).expanduser().resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    written = render_cards_from_spec(spec, Path(args.out_dir).expanduser().resolve(), scale=args.scale)
    print(json.dumps({"rendered": [str(p) for p in written], "count": len(written)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
