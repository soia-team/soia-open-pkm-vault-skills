#!/usr/bin/env python3
"""Deterministic JSON-to-PNG editorial visual renderer for curated media notes.

Any agent populates one structured JSON spec (mind map + optional overview,
data dashboard, and action roadmap) and runs this script to produce consistent,
2x-DPR Chinese editorial PNGs with zero process/model/ASR meta text.

Usage:
  python3 scripts/render_curated_visuals.py --spec spec.json --out-dir <out-dir> [--html-only]
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

FORBIDDEN_VISUAL_RE = re.compile(
    r"(?i)(?:本地\s*ASR|Qwen3-ASR|Qwen4|线上(?:强)?模型|本地模型|本地\s*35B|终审校勘|转写引擎|加工链路|视觉制图|同音错词)"
)

BRANCH_PALETTE = [
    ("#B91C1C", "#FEF2F2"),
    ("#D97706", "#FFFBEB"),
    ("#2563EB", "#EFF6FF"),
    ("#7C3AED", "#F5F3FF"),
    ("#15803D", "#F0FDF4"),
    ("#0F766E", "#F0FDFA"),
]

COMMON_CSS = """
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: __WIDTH__px;
    background: #F6F4EF;
    color: #1C232B;
    font-family: "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", -apple-system, sans-serif;
    -webkit-font-smoothing: antialiased;
    padding: 36px 40px 32px;
  }
  .canvas {
    background: #FFFFFF;
    border: 1px solid #E3DDD2;
    border-radius: 20px;
    padding: 34px 38px 28px;
    box-shadow: 0 12px 32px rgba(28, 35, 43, 0.06);
  }
  .kicker {
    display: inline-flex;
    align-items: center;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #9A3412;
    background: #FFF1EB;
    border: 1px solid #FAD3C0;
    border-radius: 999px;
    padding: 4px 14px;
    margin-bottom: 12px;
  }
  .header {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    border-bottom: 2px solid #1C232B;
    padding-bottom: 16px;
    margin-bottom: 24px;
    gap: 24px;
  }
  .header h1 { font-size: 31px; line-height: 1.25; font-weight: 800; color: #111827; }
  .header .subtitle { margin-top: 7px; font-size: 15px; color: #52606D; line-height: 1.5; }
  .header .meta-box { text-align: right; flex-shrink: 0; font-size: 13.5px; color: #616E7C; line-height: 1.65; }
  .header .meta-box strong { color: #1F2933; }
  .footer {
    margin-top: 22px;
    padding-top: 12px;
    border-top: 1px dashed #D8D2C7;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 12.5px;
    color: #6B7280;
  }
  .badge { display: inline-block; padding: 2px 9px; border-radius: 6px; font-size: 12px; font-weight: 700; }
  .badge-red { background: #FEE2E2; color: #991B1B; }
  .badge-amber { background: #FEF3C7; color: #92400E; }
  .badge-blue { background: #DBEAFE; color: #1E40AF; }
  .badge-green { background: #DCFCE7; color: #166534; }
"""


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def render_mindmap_html(meta: dict[str, object], mm: dict[str, object], index_label: str) -> tuple[str, int]:
    branches = mm.get("branches", [])
    if not isinstance(branches, list) or not branches:
        raise ValueError("mindmap.branches must be a non-empty list")

    branch_count = len(branches)
    row_h = 46
    row_gap = 8
    branch_gap = 22
    top_pad = 22

    # Compute exact y coordinates for every branch & row so SVG curves align precisely.
    y_cursor = top_pad
    branch_layouts: list[dict[str, object]] = []
    for b_idx, branch in enumerate(branches):
        items = branch.get("items", []) or []
        n_rows = max(1, len(items))
        group_h = n_rows * row_h + (n_rows - 1) * row_gap
        center_y = y_cursor + group_h / 2.0
        row_centers = [y_cursor + i * (row_h + row_gap) + row_h / 2.0 for i in range(n_rows)]
        color, bg = BRANCH_PALETTE[b_idx % len(BRANCH_PALETTE)]
        branch_layouts.append(
            {
                "branch": branch,
                "items": items,
                "top": y_cursor,
                "center_y": center_y,
                "row_centers": row_centers,
                "color": color,
                "bg": bg,
            }
        )
        y_cursor += group_h + branch_gap

    wrap_h = int(y_cursor - branch_gap + top_pad)
    root_h = 128
    root_top = int(wrap_h / 2.0 - root_h / 2.0)
    root_cy = wrap_h / 2.0

    svg_paths: list[str] = []
    nodes_html: list[str] = []
    for layout in branch_layouts:
        color = str(layout["color"])
        bg = str(layout["bg"])
        cy = float(layout["center_y"])
        svg_paths.append(
            f'<path d="M 276 {root_cy:.1f} C 310 {root_cy:.1f}, 308 {cy:.1f}, 344 {cy:.1f}" '
            f'stroke="{color}" stroke-width="2.6" opacity="0.85"/>'
        )
        for ry in layout["row_centers"]:  # type: ignore[union-attr]
            svg_paths.append(
                f'<path d="M 566 {cy:.1f} C 598 {cy:.1f}, 598 {ry:.1f}, 632 {ry:.1f}" '
                f'stroke="{color}" stroke-width="1.8" opacity="0.65"/>'
            )

        branch = layout["branch"]  # type: ignore[assignment]
        l1_top = int(cy - 34)
        nodes_html.append(
            f'<div class="l1" style="top:{l1_top}px; --c:{color}; --bg:{bg};">'
            f'<div class="t">{esc(branch.get("title", ""))}</div>'
            f'<div class="s">{esc(branch.get("subtitle", ""))}</div>'
            f"</div>"
        )
        rows_markup = []
        for item in layout["items"]:  # type: ignore[union-attr]
            rows_markup.append(
                f'<div class="l2-row">'
                f'<div class="l2-key">{esc(item.get("key", ""))}</div>'
                f'<div class="l2-val">{esc(item.get("value", ""))}</div>'
                f"</div>"
            )
        nodes_html.append(
            f'<div class="l2-group" style="top:{int(layout["top"])}px; --c:{color};">'
            + "".join(rows_markup)
            + "</div>"
        )

    width = 1600
    css = COMMON_CSS.replace("__WIDTH__", str(width)) + f"""
  .mm-wrap {{
    position: relative; width: 1444px; height: {wrap_h}px;
    background: radial-gradient(circle at 14% 50%, #FBF9F4 0%, #FFFFFF 65%);
    border: 1px solid #EAE5DC; border-radius: 16px; overflow: hidden;
  }}
  svg.links {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }}
  .node-root {{
    position: absolute; left: 28px; top: {root_top}px; width: 248px; min-height: {root_h}px;
    background: #14213D; color: #FFFFFF; border-radius: 16px; padding: 18px 20px;
    box-shadow: 0 10px 24px rgba(20, 33, 61, 0.22); border: 2px solid #2A3F6E;
  }}
  .node-root .r-tag {{ font-size: 11.5px; font-weight: 700; color: #FCD34D; letter-spacing: 0.06em; margin-bottom: 6px; }}
  .node-root .r-title {{ font-size: 18.5px; font-weight: 800; line-height: 1.35; }}
  .node-root .r-sub {{ margin-top: 6px; font-size: 12px; color: #CBD5E1; line-height: 1.45; }}
  .l1 {{
    position: absolute; left: 344px; width: 222px; border-radius: 12px; padding: 10px 14px;
    background: var(--bg); border: 1.8px solid var(--c); box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
  }}
  .l1 .t {{ font-size: 15px; font-weight: 800; color: var(--c); line-height: 1.3; }}
  .l1 .s {{ font-size: 12px; color: #475569; margin-top: 3px; }}
  .l2-group {{ position: absolute; left: 632px; width: 786px; display: flex; flex-direction: column; gap: {row_gap}px; }}
  .l2-row {{
    display: grid; grid-template-columns: 196px 1fr; align-items: center; gap: 14px; height: {row_h}px;
    background: #FFFFFF; border: 1px solid #E5E7EB; border-left: 4px solid var(--c);
    border-radius: 10px; padding: 0 13px;
  }}
  .l2-key {{ font-size: 13.5px; font-weight: 800; color: #111827; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .l2-val {{ font-size: 12.6px; color: #374151; line-height: 1.35; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }}
"""
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{css}</style></head>
<body><div class="canvas">
  <div class="kicker">思维导图 · 全篇逻辑结构一览</div>
  <div class="header">
    <div>
      <h1>{esc(mm.get("title") or meta.get("title", ""))}</h1>
      <div class="subtitle">{esc(mm.get("subtitle", ""))}</div>
    </div>
    <div class="meta-box">
      <div><strong>来源</strong>：{esc(meta.get("speaker", ""))}</div>
      <div><strong>日期</strong>：{esc(meta.get("date", ""))}</div>
    </div>
  </div>
  <div class="mm-wrap">
    <svg class="links" viewBox="0 0 1444 {wrap_h}" fill="none">{"".join(svg_paths)}</svg>
    <div class="node-root">
      <div class="r-tag">{esc(mm.get("root_tag", "核心命题"))}</div>
      <div class="r-title">{esc(mm.get("root_title", ""))}</div>
      <div class="r-sub">{esc(mm.get("root_subtitle", ""))}</div>
    </div>
    {"".join(nodes_html)}
  </div>
  <div class="footer">
    <span>{esc(meta.get("footer_note", "数据与判断供参考，重要决策请独立核验。"))}</span>
    <span>{esc(index_label)} · 全篇思维导图（{branch_count} 主干）</span>
  </div>
</div></body></html>"""
    return page_html, width


def render_overview_html(meta: dict[str, object], ov: dict[str, object], index_label: str) -> tuple[str, int]:
    width = 1440
    kpis = ov.get("kpis", []) or []
    stages = ov.get("stages", []) or []
    frameworks = ov.get("frameworks", []) or []
    notes = ov.get("reading_notes", []) or []

    kpi_html = "".join(
        f'<div class="kpi" style="--accent:{BRANCH_PALETTE[i % len(BRANCH_PALETTE)][0]}">'
        f'<div class="kpi-num">{esc(k.get("number", ""))}</div>'
        f'<div class="kpi-label">{esc(k.get("label", ""))}</div>'
        f'<div class="kpi-sub">{esc(k.get("sub", ""))}</div></div>'
        for i, k in enumerate(kpis[:4])
    )
    stage_parts = []
    for i, st in enumerate(stages[:4]):
        color = BRANCH_PALETTE[i % len(BRANCH_PALETTE)][0]
        bullets = "".join(f"<li>{esc(b)}</li>" for b in (st.get("bullets") or []))
        if i > 0:
            stage_parts.append('<div class="arrow">→</div>')
        stage_parts.append(
            f'<div class="node" style="--c:{color}">'
            f'<div class="node-step">{esc(st.get("step", f"阶段 0{i+1}"))}</div>'
            f'<h3>{esc(st.get("title", ""))}</h3><ul>{bullets}</ul></div>'
        )
    fw_html = "".join(
        f'<div class="q-item"><strong>{esc(f.get("title", ""))}</strong><span>{esc(f.get("desc", ""))}</span></div>'
        for f in frameworks[:4]
    )
    notes_html = "".join(
        f'<li><strong>{esc(n.get("label", ""))}</strong>：{esc(n.get("text", ""))}</li>'
        for n in notes[:4]
    )

    col_def = " 28px ".join(["1fr"] * max(1, min(4, len(stages))))
    css = COMMON_CSS.replace("__WIDTH__", str(width)) + f"""
  .kpi-strip {{ display: grid; grid-template-columns: repeat({max(1, min(4, len(kpis)))}, 1fr); gap: 16px; margin-bottom: 24px; }}
  .kpi {{ background: #FAF8F4; border: 1px solid #E7E1D6; border-radius: 14px; padding: 16px 18px; position: relative; overflow: hidden; }}
  .kpi::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 5px; background: var(--accent); }}
  .kpi-num {{ font-size: 28px; font-weight: 800; color: var(--accent); line-height: 1.15; }}
  .kpi-label {{ font-size: 13.5px; font-weight: 700; color: #1F2933; margin-top: 4px; }}
  .kpi-sub {{ font-size: 12px; color: #616E7C; margin-top: 4px; line-height: 1.4; }}
  .chain-title {{ font-size: 14px; font-weight: 800; color: #374151; margin-bottom: 12px; }}
  .chain {{ display: grid; grid-template-columns: {col_def}; align-items: stretch; margin-bottom: 22px; }}
  .node {{ background: #FFFFFF; border: 1.5px solid #D9E2EC; border-top: 4px solid var(--c); border-radius: 14px; padding: 16px; display: flex; flex-direction: column; gap: 8px; }}
  .node-step {{ font-size: 11.5px; font-weight: 800; color: var(--c); }}
  .node h3 {{ font-size: 16px; font-weight: 800; color: #111827; line-height: 1.3; }}
  .node ul {{ list-style: none; display: flex; flex-direction: column; gap: 6px; font-size: 13px; color: #334E68; line-height: 1.48; }}
  .node li::before {{ content: "▪ "; color: var(--c); font-weight: 700; }}
  .arrow {{ display: flex; align-items: center; justify-content: center; font-size: 22px; font-weight: 800; color: #9AA5B1; }}
  .bottom-grid {{ display: grid; grid-template-columns: 1.25fr 1fr; gap: 18px; }}
  .panel {{ border-radius: 14px; padding: 18px 20px; border: 1px solid #E2E8F0; }}
  .panel-dark {{ background: #14213D; color: #F8FAFC; border-color: #14213D; }}
  .panel-warm {{ background: #FFF9F2; border-color: #F3D9B1; }}
  .panel h4 {{ font-size: 15.5px; font-weight: 800; margin-bottom: 10px; }}
  .panel-dark h4 {{ color: #FDE68A; }}
  .panel-warm h4 {{ color: #9A3412; }}
  .quote-list {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px 14px; font-size: 13px; line-height: 1.5; }}
  .q-item {{ background: rgba(255,255,255,0.08); border-radius: 10px; padding: 10px 12px; border-left: 3px solid #F59E0B; }}
  .q-item strong {{ color: #FFFFFF; display: block; margin-bottom: 2px; font-size: 13.5px; }}
  .q-item span {{ color: #CBD5E1; font-size: 12.2px; }}
  .stance-list {{ list-style: none; display: flex; flex-direction: column; gap: 8px; font-size: 13px; color: #4B5563; line-height: 1.5; }}
  .stance-list strong {{ color: #111827; }}
"""
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{css}</style></head>
<body><div class="canvas">
  <div class="kicker">逻辑传导全景 · 推演拆解</div>
  <div class="header">
    <div>
      <h1>{esc(ov.get("title", ""))}</h1>
      <div class="subtitle">{esc(ov.get("subtitle", ""))}</div>
    </div>
    <div class="meta-box">
      <div><strong>主讲</strong>：{esc(meta.get("speaker", ""))}</div>
      <div><strong>日期</strong>：{esc(meta.get("date", ""))}</div>
    </div>
  </div>
  <div class="kpi-strip">{kpi_html}</div>
  <div class="chain-title">▍ 核心推演传导链</div>
  <div class="chain">{"".join(stage_parts)}</div>
  <div class="bottom-grid">
    <div class="panel panel-dark"><h4>核心底层框架</h4><div class="quote-list">{fw_html}</div></div>
    <div class="panel panel-warm"><h4>客观核查与阅读提示</h4><ul class="stance-list">{notes_html}</ul></div>
  </div>
  <div class="footer">
    <span>{esc(meta.get("footer_note", "数据以官方统计口径为准。"))}</span>
    <span>{esc(index_label)} · 核心逻辑全景图</span>
  </div>
</div></body></html>"""
    return page_html, width


def render_quote_card_html(meta: dict[str, object], qc: dict[str, object], index_label: str) -> tuple[str, int]:
    """Render verbatim speaker quotes as a poster: one hero line plus up to three supporting lines."""
    width = 1440
    quotes = [q for q in (qc.get("quotes") or []) if isinstance(q, dict) and str(q.get("text", "")).strip()]
    if not quotes:
        raise ValueError("quote_card.quotes must contain at least one {text}")
    hero, rest = quotes[0], quotes[1:]
    rest_html = "".join(
        f'<div class="q-mini"><div class="q-mini-text">「{esc(q.get("text", ""))}」</div>'
        f'<div class="q-mini-ctx">{esc(q.get("context", ""))}</div></div>'
        for q in rest
    )
    css = COMMON_CSS.replace("__WIDTH__", str(width)) + f"""
  .hero {{ position: relative; background: #14213D; color: #F8FAFC; border-radius: 18px; padding: 44px 56px 38px; margin-bottom: 22px; }}
  .hero::before {{ content: "“"; position: absolute; left: 22px; top: -18px; font-size: 140px; line-height: 1; color: #F59E0B; font-family: Georgia, serif; }}
  .hero-text {{ font-size: 38px; line-height: 1.45; font-weight: 800; letter-spacing: 0.01em; }}
  .hero-ctx {{ margin-top: 16px; font-size: 15px; color: #CBD5E1; }}
  .hero-ctx strong {{ color: #FDE68A; }}
  .q-grid {{ display: grid; grid-template-columns: repeat({max(1, min(3, len(rest)))}, 1fr); gap: 16px; }}
  .q-mini {{ background: #FFF9F2; border: 1px solid #F3D9B1; border-left: 5px solid #D97706; border-radius: 14px; padding: 18px 20px; }}
  .q-mini-text {{ font-size: 19px; line-height: 1.55; font-weight: 700; color: #1F2933; }}
  .q-mini-ctx {{ margin-top: 10px; font-size: 13px; color: #7B8794; line-height: 1.45; }}
"""
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{css}</style></head>
<body><div class="canvas">
  <div class="kicker">原声金句 · 一句话记住这期</div>
  <div class="header">
    <div>
      <h1>{esc(qc.get("title", "") or "这一期最想让你记住的话")}</h1>
      <div class="subtitle">{esc(qc.get("subtitle", ""))}</div>
    </div>
    <div class="meta-box">
      <div><strong>主讲</strong>：{esc(meta.get("speaker", ""))}</div>
      <div><strong>日期</strong>：{esc(meta.get("date", ""))}</div>
    </div>
  </div>
  <div class="hero">
    <div class="hero-text">{esc(hero.get("text", ""))}</div>
    <div class="hero-ctx"><strong>{esc(meta.get("speaker", ""))}</strong>{(" · " + esc(hero.get("context", ""))) if hero.get("context") else ""}</div>
  </div>
  {f'<div class="q-grid">{rest_html}</div>' if rest else ""}
  <div class="footer">
    <span>{esc(meta.get("footer_note", "原话摘录，仅做去口癖与错字校正。"))}</span>
    <span>{esc(index_label)} · 原声金句卡</span>
  </div>
</div></body></html>"""
    return page_html, width


def render_data_board_html(meta: dict[str, object], db: dict[str, object], index_label: str) -> tuple[str, int]:
    """Render a multi-group horizontal bar / tier comparison data card."""
    width = 1440
    groups = db.get("groups", []) or []
    if not isinstance(groups, list) or not groups:
        raise ValueError("data_board.groups must be a non-empty list")
    takeaways = db.get("takeaways", []) or []
    tone_colors = {
        "danger": "#DC2626",
        "warn": "#D97706",
        "info": "#2563EB",
        "success": "#16A34A",
        "neutral": "#475569",
    }

    group_cards: list[str] = []
    for grp in groups[:2]:
        rows_html: list[str] = []
        max_val = float(grp.get("max_value") or 100.0)
        unit = str(grp.get("unit", "%"))
        for row in (grp.get("rows") or []):
            val = float(row.get("value") or 0.0)
            pct = max(4.0, min(100.0, (val / max_val) * 100.0 if max_val > 0 else 0.0))
            tone = str(row.get("tone") or "info")
            bar_color = tone_colors.get(tone, "#2563EB")
            val_text = str(row.get("display") or f"{val:g}{unit}")
            note = str(row.get("note") or "")
            rows_html.append(
                f'<div class="db-row">'
                f'<div class="db-head"><span class="db-name">{esc(row.get("label", ""))}</span>'
                f'<span class="db-val" style="color:{bar_color}">{esc(val_text)}</span></div>'
                f'<div class="db-track"><div class="db-fill" style="width:{pct:.1f}%; background:{bar_color};"></div></div>'
                + (f'<div class="db-note">{esc(note)}</div>' if note else "")
                + "</div>"
            )
        group_cards.append(
            f'<div class="db-card">'
            f'<div class="db-card-head"><h3>{esc(grp.get("title", ""))}</h3>'
            f'<span class="badge badge-blue">{esc(grp.get("badge", ""))}</span></div>'
            f'<div class="db-list">{"".join(rows_html)}</div></div>'
        )

    takeaway_html = "".join(
        f'<li><strong>{esc(t.get("label", ""))}</strong>：{esc(t.get("text", ""))}</li>'
        for t in takeaways[:4]
    )
    cols = 2 if len(group_cards) >= 2 else 1
    css = COMMON_CSS.replace("__WIDTH__", str(width)) + f"""
  .db-grid {{ display: grid; grid-template-columns: repeat({cols}, 1fr); gap: 20px; margin-bottom: 20px; }}
  .db-card {{ background: #FAF9F6; border: 1px solid #E5E0D5; border-radius: 16px; padding: 18px 22px; }}
  .db-card-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid #E8E3D9; }}
  .db-card-head h3 {{ font-size: 17px; font-weight: 800; color: #111827; }}
  .db-list {{ display: flex; flex-direction: column; gap: 11px; }}
  .db-row {{ display: flex; flex-direction: column; gap: 4px; }}
  .db-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }}
  .db-name {{ font-size: 13.5px; font-weight: 700; color: #1F2937; }}
  .db-val {{ font-size: 14px; font-weight: 800; white-space: nowrap; }}
  .db-track {{ width: 100%; height: 10px; background: #EAE6DC; border-radius: 999px; overflow: hidden; }}
  .db-fill {{ height: 100%; border-radius: 999px; }}
  .db-note {{ font-size: 11.8px; color: #64748B; line-height: 1.35; }}
  .db-takeaways {{ background: #14213D; color: #F8FAFC; border-radius: 14px; padding: 16px 20px; }}
  .db-takeaways h4 {{ font-size: 15px; font-weight: 800; color: #FDE68A; margin-bottom: 8px; }}
  .db-takeaways ul {{ list-style: none; display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px 18px; font-size: 13px; line-height: 1.5; color: #E2E8F0; }}
  .db-takeaways strong {{ color: #FFFFFF; }}
"""
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{css}</style></head>
<body><div class="canvas">
  <div class="kicker">核心数据对比 · 量化刻度</div>
  <div class="header">
    <div>
      <h1>{esc(db.get("title", ""))}</h1>
      <div class="subtitle">{esc(db.get("subtitle", ""))}</div>
    </div>
    <div class="meta-box">
      <div><strong>主讲</strong>：{esc(meta.get("speaker", ""))}</div>
      <div><strong>日期</strong>：{esc(meta.get("date", ""))}</div>
    </div>
  </div>
  <div class="db-grid">{"".join(group_cards)}</div>
  {f'<div class="db-takeaways"><h4>关键量化解读</h4><ul>{takeaway_html}</ul></div>' if takeaway_html else ''}
  <div class="footer">
    <span>{esc(meta.get("footer_note", "数据以官方统计公报为准。"))}</span>
    <span>{esc(index_label)} · 核心数据对比榜</span>
  </div>
</div></body></html>"""
    return page_html, width


def render_roadmap_html(meta: dict[str, object], rm: dict[str, object], index_label: str) -> tuple[str, int]:
    width = 1440
    steps = rm.get("top_steps", []) or []
    tiers = rm.get("tiers", []) or []
    avoid = rm.get("avoid_pills", []) or []
    focus = rm.get("focus_pills", []) or []

    step_html = "".join(
        f'<div class="a-card"><div class="a-num">{esc(s.get("tag", f"STEP 0{i+1}"))}</div>'
        f'<h3>{esc(s.get("title", ""))}</h3><p>{esc(s.get("desc", ""))}</p></div>'
        for i, s in enumerate(steps[:4])
    )
    tone_map = {
        "danger": ("#FCA5A5", "#FEF2F2", "#B91C1C", True),
        "warn": ("#FCD34D", "#FFFBEB", "#B45309", False),
        "info": ("#93C5FD", "#EFF6FF", "#1D4ED8", False),
        "success": ("#86EFAC", "#F0FDF4", "#15803D", False),
    }
    default_tones = ["danger", "info", "success"]
    tier_html = []
    for i, t in enumerate(tiers[:3]):
        tone_key = str(t.get("tone") or default_tones[i % len(default_tones)]).lower()
        bd, bg, fg, default_bad = tone_map.get(tone_key, tone_map["info"])
        bullet_style = str(t.get("bullet_style") or "").lower()
        is_bad = (bullet_style == "cross") if bullet_style in {"cross", "check"} else default_bad
        cls = "tier tier-bad" if is_bad else "tier"
        bullets = "".join(f"<li>{esc(b)}</li>" for b in (t.get("bullets") or []))
        tier_html.append(
            f'<div class="{cls}" style="--bd:{bd}; --bg:{bg}; --fg:{fg};">'
            f'<div class="tier-top"><span class="tier-tag">{esc(t.get("badge", ""))}</span>'
            f'<span style="font-size:12px; color:{fg}; font-weight:700;">{esc(t.get("hint", ""))}</span></div>'
            f'<h3>{esc(t.get("title", ""))}</h3><ul>{bullets}</ul>'
            f'<div class="tier-foot">{esc(t.get("footer", ""))}</div></div>'
        )

    avoid_html = "".join(f'<span class="pill">{esc(p)}</span>' for p in avoid)
    focus_html = "".join(f'<span class="pill">{esc(p)}</span>' for p in focus)

    css = COMMON_CSS.replace("__WIDTH__", str(width)) + f"""
  .section-head {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }}
  .section-head h2 {{ font-size: 18px; font-weight: 800; color: #111827; }}
  .asset-grid {{ display: grid; grid-template-columns: repeat({max(1, min(4, len(steps)))}, 1fr); gap: 14px; margin-bottom: 24px; }}
  .a-card {{ background: #FFFDF9; border: 1px solid #E7DFD3; border-top: 4px solid #C2410C; border-radius: 13px; padding: 14px 16px; }}
  .a-num {{ font-size: 11.5px; font-weight: 800; color: #C2410C; margin-bottom: 4px; }}
  .a-card h3 {{ font-size: 15px; font-weight: 800; color: #111827; margin-bottom: 6px; }}
  .a-card p {{ font-size: 12.6px; color: #4B5563; line-height: 1.5; }}
  .tier-grid {{ display: grid; grid-template-columns: repeat({max(1, min(3, len(tiers)))}, 1fr); gap: 18px; margin-bottom: 20px; }}
  .tier {{ border-radius: 16px; padding: 18px 20px; border: 1.5px solid var(--bd); background: var(--bg); display: flex; flex-direction: column; gap: 10px; }}
  .tier-top {{ display: flex; justify-content: space-between; align-items: center; }}
  .tier-tag {{ font-size: 12px; font-weight: 800; padding: 3px 10px; border-radius: 999px; color: #FFFFFF; background: var(--fg); }}
  .tier h3 {{ font-size: 18px; font-weight: 800; color: #0F172A; }}
  .tier ul {{ list-style: none; display: flex; flex-direction: column; gap: 7px; font-size: 13px; color: #334155; line-height: 1.48; }}
  .tier li::before {{ content: "✓ "; color: var(--fg); font-weight: 800; }}
  .tier-bad li::before {{ content: "✗ "; }}
  .tier-foot {{ margin-top: auto; padding-top: 10px; border-top: 1px dashed rgba(15,23,42,0.14); font-size: 12.2px; font-weight: 700; color: var(--fg); }}
  .matrix {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  .m-box {{ border-radius: 14px; padding: 15px 18px; border: 1px solid #E2E8F0; }}
  .m-avoid {{ background: #FEF2F2; border-color: #FECACA; }}
  .m-focus {{ background: #F0FDF4; border-color: #BBF7D0; }}
  .m-box h4 {{ font-size: 14.5px; font-weight: 800; margin-bottom: 8px; }}
  .m-avoid h4 {{ color: #991B1B; }}
  .m-focus h4 {{ color: #166534; }}
  .pill-wrap {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .pill {{ font-size: 12.5px; padding: 5px 11px; border-radius: 8px; font-weight: 600; background: #FFFFFF; border: 1px solid rgba(0,0,0,0.08); color: #1F2937; }}
"""
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{css}</style></head>
<body><div class="canvas">
  <div class="kicker">行动路线与决策框架</div>
  <div class="header">
    <div>
      <h1>{esc(rm.get("title", ""))}</h1>
      <div class="subtitle">{esc(rm.get("subtitle", ""))}</div>
    </div>
    <div class="meta-box">
      <div><strong>主讲</strong>：{esc(meta.get("speaker", ""))}</div>
      <div><strong>日期</strong>：{esc(meta.get("date", ""))}</div>
    </div>
  </div>
  <div class="section-head"><h2>▍ {esc(rm.get("top_title", "防守步骤"))}</h2><span class="badge badge-amber">{esc(rm.get("top_badge", ""))}</span></div>
  <div class="asset-grid">{step_html}</div>
  <div class="section-head"><h2>▍ {esc(rm.get("tiers_title", "分级决策路线"))}</h2><span class="badge badge-green">{esc(rm.get("tiers_badge", ""))}</span></div>
  <div class="tier-grid">{"".join(tier_html)}</div>
  <div class="matrix">
    <div class="m-box m-avoid"><h4>避坑清单（慎投入）</h4><div class="pill-wrap">{avoid_html}</div></div>
    <div class="m-box m-focus"><h4>重点关注方向</h4><div class="pill-wrap">{focus_html}</div></div>
  </div>
  <div class="footer">
    <span>{esc(meta.get("footer_note", "大额资产处置或重要决策请多方独立核验。"))}</span>
    <span>{esc(index_label)} · 行动路线与决策框架</span>
  </div>
</div></body></html>"""
    return page_html, width


def find_browser_executable() -> str | None:
    env_bin = os.environ.get("SOIA_CHROME_BIN")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


# Layout caps per list field; documented in references/visual-spec.md. Exceeding one is an error, not a silent drop.
SPEC_LIST_LIMITS: dict[str, dict[str, int]] = {
    "overview": {"kpis": 4, "stages": 4, "frameworks": 4, "reading_notes": 4},
    "quote_card": {"quotes": 4},
    "data_board": {"groups": 2, "takeaways": 4},
    "roadmap": {"top_steps": 4, "tiers": 3},
}


def check_spec_limits(spec: dict[str, object]) -> None:
    problems: list[str] = []
    for section, limits in SPEC_LIST_LIMITS.items():
        body = spec.get(section)
        if not isinstance(body, dict):
            continue
        for field, cap in limits.items():
            value = body.get(field)
            if isinstance(value, list) and len(value) > cap:
                problems.append(f"{section}.{field} has {len(value)} items, max {cap}")
    if problems:
        raise ValueError("spec exceeds layout limits (merge or trim, see references/visual-spec.md): " + "; ".join(problems))


def build_pages(spec: dict[str, object]) -> list[tuple[str, str, int]]:
    check_spec_limits(spec)
    meta = spec.get("meta", {}) if isinstance(spec.get("meta"), dict) else {}
    planned: list[tuple[str, str, dict[str, object]]] = []
    if isinstance(spec.get("mindmap"), dict):
        planned.append(("全篇思维导图.png", "mindmap", spec["mindmap"]))
    if isinstance(spec.get("quote_card"), dict):
        planned.append(("原声金句卡.png", "quote_card", spec["quote_card"]))
    if isinstance(spec.get("overview"), dict):
        planned.append(("核心逻辑全景图.png", "overview", spec["overview"]))
    if isinstance(spec.get("data_board"), dict):
        planned.append(("核心数据对比榜.png", "data_board", spec["data_board"]))
    if isinstance(spec.get("roadmap"), dict):
        planned.append(("行动路线与决策框架.png", "roadmap", spec["roadmap"]))

    total = len(planned)
    pages: list[tuple[str, str, int]] = []
    for idx, (base_name, kind, section) in enumerate(planned):
        filename = f"{idx:02d}-{base_name}"
        label = f"配图 {idx + 1} / {total}"
        if kind == "mindmap":
            doc, width = render_mindmap_html(meta, section, label)
        elif kind == "overview":
            doc, width = render_overview_html(meta, section, label)
        elif kind == "quote_card":
            doc, width = render_quote_card_html(meta, section, label)
        elif kind == "data_board":
            doc, width = render_data_board_html(meta, section, label)
        else:
            doc, width = render_roadmap_html(meta, section, label)
        forbidden = FORBIDDEN_VISUAL_RE.search(doc)
        if forbidden:
            raise ValueError(f"forbidden process/model text in {filename}: {forbidden.group(0)!r}")
        pages.append((filename, doc, width))
    return pages


async def render_pngs(pages: list[tuple[str, str, int]], out_dir: Path) -> list[dict[str, object]]:
    from playwright.async_api import async_playwright  # lazy import so --html-only works without playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    executable = find_browser_executable()
    launch_kwargs: dict[str, object] = {"headless": True}
    if executable:
        launch_kwargs["executable_path"] = executable

    outputs: list[dict[str, object]] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_kwargs)
        for filename, html_doc, width in pages:
            page = await browser.new_page(viewport={"width": width, "height": 900}, device_scale_factor=2)
            await page.set_content(html_doc, wait_until="networkidle")
            body = page.locator("body")
            out_path = out_dir / filename
            await body.screenshot(path=str(out_path))
            box = await body.bounding_box() or {"width": width, "height": 0}
            outputs.append(
                {
                    "file": str(out_path),
                    "size_kb": round(out_path.stat().st_size / 1024.0, 1),
                    "width_px": int(round(box["width"] * 2)),
                    "height_px": int(round(box["height"] * 2)),
                }
            )
            await page.close()
        await browser.close()
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, help="JSON spec file describing mindmap/overview/roadmap.")
    parser.add_argument("--out-dir", required=True, help="Output directory for PNG (or HTML with --html-only).")
    parser.add_argument("--html-only", action="store_true", help="Write compiled HTML without launching Chromium.")
    args = parser.parse_args()

    spec = json.loads(Path(args.spec).expanduser().read_text(encoding="utf-8"))
    pages = build_pages(spec)
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.html_only:
        written = []
        for filename, doc, width in pages:
            html_path = out_dir / Path(filename).with_suffix(".html").name
            html_path.write_text(doc, encoding="utf-8")
            written.append({"file": str(html_path), "logical_width": width})
        print(json.dumps({"ok": True, "mode": "html-only", "outputs": written}, ensure_ascii=False, indent=2))
        return 0

    outputs = asyncio.run(render_pngs(pages, out_dir))
    print(json.dumps({"ok": True, "mode": "png", "outputs": outputs}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
