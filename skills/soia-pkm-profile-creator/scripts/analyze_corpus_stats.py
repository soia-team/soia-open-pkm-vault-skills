#!/usr/bin/env python3
"""Quantitative corpus statistics analyzer for soia-pkm-profile-creator.

Scans all archived episode/article notes under a creator directory and outputs:
- Monthly volume & free/paid monetization inflection trend
- Hour-of-day broadcast/publish distribution
- Weekday regularity
- Duration statistics (min/median/avg/max/total hours) for time-budget auditing
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List


EXCLUDE_DIRS = {"10_去水复刻", "20_配音稿", "30_深度整理", "_配图"}
WEEKDAY_ZH = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def analyze_creator_dir(root: Path) -> dict:
    files = [
        p for p in root.rglob("*.md")
        if not any(part in EXCLUDE_DIRS for part in p.parts)
        and not p.name.startswith(("00_", "01_"))
    ]

    months: Counter[str] = Counter()
    access_by_month: Dict[str, Counter[str]] = {}
    hours: Counter[int] = Counter()
    weekdays: Counter[str] = Counter()
    durations: List[float] = []
    dates: List[str] = []

    for p in files:
        head = p.read_text(encoding="utf-8", errors="ignore")[:1800]
        m_pub = re.search(r"published_at:\s*[\"']?(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}):(\d{2}))?", head)
        m_acc = re.search(r"access:\s*[\"']?([^\n\"']+)", head)
        m_dur = re.search(r"duration_min:\s*([0-9.]+)", head)
        acc = m_acc.group(1).strip() if m_acc else "未知"

        if m_pub:
            date_s = m_pub.group(1)
            dates.append(date_s)
            ym = date_s[:7]
            months[ym] += 1
            access_by_month.setdefault(ym, Counter())[acc] += 1
            dt = datetime.strptime(date_s, "%Y-%m-%d")
            weekdays[WEEKDAY_ZH[dt.weekday()]] += 1
            if m_pub.group(2):
                hours[int(m_pub.group(2))] += 1

        if m_dur:
            try:
                d = float(m_dur.group(1))
                if d > 0:
                    durations.append(d)
            except ValueError:
                pass

    durations.sort()
    dur_stats = {}
    if durations:
        dur_stats = {
            "count": len(durations),
            "min_min": round(durations[0], 1),
            "median_min": round(durations[len(durations) // 2], 1),
            "avg_min": round(sum(durations) / len(durations), 1),
            "max_min": round(durations[-1], 1),
            "total_hours": round(sum(durations) / 60.0, 1),
        }

    late_night = sum(hours[h] for h in (22, 23, 0, 1))
    total_with_hour = sum(hours.values())

    return {
        "creator_dir": str(root),
        "total_notes": len(files),
        "date_span": [min(dates), max(dates)] if dates else [],
        "monthly": {ym: {"total": months[ym], "access": dict(access_by_month[ym])} for ym in sorted(months)},
        "hour_distribution": {f"{h:02d}": hours[h] for h in sorted(hours)},
        "late_night_22_01_share": round(late_night / total_with_hour, 3) if total_with_hour else 0.0,
        "weekday_distribution": {wd: weekdays[wd] for wd in WEEKDAY_ZH},
        "duration_stats": dur_stats,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze creator corpus frequency and timing patterns.")
    parser.add_argument("--dir", required=True, help="Path to creator archive directory")
    args = parser.parse_args()
    root = Path(args.dir).expanduser().resolve()
    result = analyze_creator_dir(root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
