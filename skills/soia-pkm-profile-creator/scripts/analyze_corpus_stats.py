#!/usr/bin/env python3
"""Multi-dimensional quantitative corpus analyzer for soia-pkm-profile-creator.

Scans all archived live-replay / video / article notes under a creator directory and outputs:
1. Monthly volume, active days, daily avg, total/avg duration & free/paid monetization inflection
2. Cadence evolution (early vs recent frequency & duration shift)
3. Streak & anomaly gap detection (max streak, long gaps >=7d, low-volume dip months)
4. Time-of-day slots (morning/afternoon/evening/late-night/overnight) & multi-post days (1/2/3+ per day)
5. Duration buckets (<10m short / 10-30m mid / 30-90m std live / 90-180m long live / >180m marathon)
6. Title keyword & monthly topic drift + near-duplicate title template repetition ratio
7. Title-vs-body correlation (front-loaded title hook concentration & cross-episode CTA/motif reuse)
"""

from __future__ import annotations

import argparse
import calendar
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional


EXCLUDE_DIRS = {"10_去水复刻", "20_配音稿", "30_深度整理", "深度整理", "_配图"}
WEEKDAY_ZH = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
POLITICAL_PATTERN = re.compile(
    r"(?i)("
    r"政治|政论|时政|政局|政权|权力|接班人|清洗|落马|反腐|党争|派系|中共|共产党|国民党|民进党|民主党|共和党|"
    r"党中央|政治局|常委|中南海|两会|人大代表|政协|国家主席|总理|总统|首相|大选|选举|投票|竞选|政变|独裁|专制|极权|"
    r"反共|民运|六四|台独|港独|藏独|疆独|统战|意识形态|政党|国会|议会|白宫|克里姆林|北约|外交战|冷战|地缘政治|制裁|关税战|贸易战|"
    r"习近平|邓小平|陈吉宁|特朗普|川普|拜登|普京|泽连斯基|赖清德|蔡英文|金正恩|岸田|石破|"
    r"\b(politics|political|politburo|regime|autocracy|dictator|election|president|congress|senate|parliament|"
    r"geopolitics|ccp|trump|biden|putin|nato|xi|deng|washington|purge|successor|state power|in power|state capitalist|"
    r"chen jining|cold war|trade war|rare-earth war|tightens control|calls the shots)\b"
    r")"
)
STOPWORDS = {
    "视频号", "公众号", "小红书", "抖音", "怎么", "怎么办", "什么", "为什么", "如何",
    "一起", "聊聊", "分析", "真相", "背后", "影响", "未来", "问题", "大家", "今天",
    "这个", "那个", "我们", "你们", "他们", "已经", "开始", "还是", "就是", "不是",
    "可以", "没有", "一个", "一些", "很多", "现在", "以后", "之后", "一下", "一下吧",
}
DEFAULT_MOTIFS = {
    "私域导流与连麦转化": r"连麦|连线|咨询|私信|橱窗|粉丝团|灯牌|加我|主页|助理|付费|报名|预约|扫码|进群",
    "紧迫感与倒计时": r"最后机会|倒计时|抓紧|来不及|红线|逃出生天|停招|清退|解聘|裁员",
    "宏观与周期焦虑": r"人口|出生|少子|财政|负债|经济|通缩|通胀|银行|降薪|失业|泡沫",
}


def _extract_title(path: Path, head: str) -> str:
    m_title = re.search(r'^title:\s*["\']?(.+?)["\']?\s*$', head, re.M)
    if m_title:
        return m_title.group(1).strip()
    m_name = re.match(r"^\d{4}-\d{2}-\d{2}-[^-]+-(.+)$", path.stem)
    if m_name:
        return m_name.group(1).strip()
    return path.stem


def _title_tokens(title: str) -> List[str]:
    cleaned = re.sub(r"[，。！？、：；《》【】（）\(\)\[\]\-\s—·,.!?:;\"'#]+", " ", title)
    tokens: List[str] = []
    for seg in cleaned.split():
        if re.fullmatch(r"[\u4e00-\u9fff]+", seg):
            if 2 <= len(seg) <= 4 and seg not in STOPWORDS:
                tokens.append(seg)
            elif len(seg) > 4:
                for n in (2, 3):
                    for i in range(0, len(seg) - n + 1):
                        g = seg[i : i + n]
                        if g not in STOPWORDS:
                            tokens.append(g)
        elif len(seg) >= 2:
            tokens.append(seg.lower())
    return list(dict.fromkeys(tokens))


def _duration_bucket(dur: float) -> str:
    if dur < 10:
        return "short_lt_10m"
    if dur < 30:
        return "mid_10_30m"
    if dur < 90:
        return "live_std_30_90m"
    if dur < 180:
        return "live_long_90_180m"
    return "live_marathon_gt_180m"


def _time_slot(hour: int) -> str:
    if 6 <= hour <= 11:
        return "morning_06_11"
    if 12 <= hour <= 17:
        return "afternoon_12_17"
    if 18 <= hour <= 21:
        return "evening_18_21"
    if hour >= 22 or hour <= 1:
        return "late_night_22_01"
    return "overnight_02_05"


def analyze_creator_dir(root: Path, motifs: Optional[Dict[str, str]] = None) -> dict:
    motif_map = motifs if motifs is not None else DEFAULT_MOTIFS
    files = sorted(
        p
        for p in root.rglob("*.md")
        if not any(part in EXCLUDE_DIRS for part in p.parts)
        and not p.name.startswith(("00_", "01_"))
    )

    months: Counter[str] = Counter()
    access_by_month: Dict[str, Counter[str]] = defaultdict(Counter)
    days_by_month: Dict[str, set] = defaultdict(set)
    dur_by_month: Dict[str, List[float]] = defaultdict(list)
    day_post_counts: Counter[str] = Counter()
    hours: Counter[int] = Counter()
    slots: Counter[str] = Counter()
    weekdays: Counter[str] = Counter()
    durations: List[float] = []
    dur_buckets: Counter[str] = Counter()
    dates: List[str] = []

    kw_global: Counter[str] = Counter()
    kw_by_month: Dict[str, Counter[str]] = defaultdict(Counter)
    title_char_sets: List[set] = []

    body_samples = 0
    front_quarter_hits = 0
    title_kw_in_body_ratios: List[float] = []
    motif_episode_hits: Counter[str] = Counter()
    total_body_chars = 0

    skipped_political = 0
    for p in files:
        full_text = p.read_text(encoding="utf-8", errors="ignore")
        head = full_text[:1800]
        m_pub = re.search(r"published_at:\s*[\"']?(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}):(\d{2}))?", head)
        m_acc = re.search(r"access:\s*[\"']?([^\n\"']+)", head)
        m_dur = re.search(r"duration_min:\s*([0-9.]+)", head)
        acc = m_acc.group(1).strip() if m_acc else "未知"
        title = _extract_title(p, head)
        if POLITICAL_PATTERN.search(title):
            skipped_political += 1
            continue
        toks = _title_tokens(title)
        for t in toks:
            kw_global[t] += 1
        cset = set(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", title))
        if len(cset) >= 4:
            title_char_sets.append(cset)

        ym = ""
        if m_pub:
            date_s = m_pub.group(1)
            dates.append(date_s)
            ym = date_s[:7]
            months[ym] += 1
            access_by_month[ym][acc] += 1
            days_by_month[ym].add(date_s)
            day_post_counts[date_s] += 1
            for t in toks:
                kw_by_month[ym][t] += 1
            dt = datetime.strptime(date_s, "%Y-%m-%d")
            weekdays[WEEKDAY_ZH[dt.weekday()]] += 1
            if m_pub.group(2):
                h = int(m_pub.group(2))
                hours[h] += 1
                slots[_time_slot(h)] += 1

        if m_dur:
            try:
                d = float(m_dur.group(1))
                if d > 0:
                    durations.append(d)
                    dur_buckets[_duration_bucket(d)] += 1
                    if ym:
                        dur_by_month[ym].append(d)
            except ValueError:
                pass

        # Title-vs-body correlation on notes that contain substantial transcript/body text
        body = full_text.split("## 原始逐字稿", 1)[1] if "## 原始逐字稿" in full_text else re.sub(r"^---.*?---\s*", "", full_text, count=1, flags=re.S)
        if len(body) >= 1000:
            body_samples += 1
            total_body_chars += len(body)
            front_quarter = body[: max(500, len(body) // 4)]
            core_toks = [t for t in toks if len(t) >= 2][:6]
            if core_toks:
                in_body = sum(1 for t in core_toks if t in body)
                in_front = sum(1 for t in core_toks if t in front_quarter)
                title_kw_in_body_ratios.append(in_body / len(core_toks))
                if in_front > 0:
                    front_quarter_hits += 1
            for mname, mpat in motif_map.items():
                if len(re.findall(mpat, body)) >= 3:
                    motif_episode_hits[mname] += 1

    # Duration stats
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

    # Monthly detailed stats
    sorted_months = sorted(months)
    monthly_out: Dict[str, dict] = {}
    for ym in sorted_months:
        y_num, m_num = map(int, ym.split("-"))
        cal_days = calendar.monthrange(y_num, m_num)[1]
        mdurs = dur_by_month[ym]
        multi_days = sum(1 for d_s in days_by_month[ym] if day_post_counts[d_s] >= 2)
        monthly_out[ym] = {
            "total": months[ym],
            "active_days": len(days_by_month[ym]),
            "multi_post_days": multi_days,
            "daily_avg": round(months[ym] / cal_days, 2),
            "total_hours": round(sum(mdurs) / 60.0, 1) if mdurs else 0.0,
            "avg_duration_min": round(sum(mdurs) / len(mdurs), 1) if mdurs else 0.0,
            "access": dict(access_by_month[ym]),
            "top_keywords": [k for k, _ in kw_by_month[ym].most_common(5)],
        }

    # Cadence evolution (early 3 full-ish months vs recent 3 months)
    cadence_evolution = {}
    if len(sorted_months) >= 4:
        early_ms = sorted_months[:3]
        recent_ms = sorted_months[-3:]
        early_cnt = sum(months[m] for m in early_ms) / len(early_ms)
        recent_cnt = sum(months[m] for m in recent_ms) / len(recent_ms)
        early_durs = [d for m in early_ms for d in dur_by_month[m]]
        recent_durs = [d for m in recent_ms for d in dur_by_month[m]]
        cadence_evolution = {
            "early_months": early_ms,
            "recent_months": recent_ms,
            "early_avg_posts_per_month": round(early_cnt, 1),
            "recent_avg_posts_per_month": round(recent_cnt, 1),
            "early_avg_duration_min": round(sum(early_durs) / len(early_durs), 1) if early_durs else 0.0,
            "recent_avg_duration_min": round(sum(recent_durs) / len(recent_durs), 1) if recent_durs else 0.0,
        }

    # Streak, gaps & anomaly dip months
    unique_dates = sorted(set(dates))
    max_streak = 0
    cur_streak = 0
    gaps: List[int] = []
    long_gaps: List[dict] = []
    prev_dt: Optional[datetime] = None
    for ds in unique_dates:
        dt = datetime.strptime(ds, "%Y-%m-%d")
        if prev_dt is None:
            cur_streak = 1
        else:
            diff = (dt - prev_dt).days
            gaps.append(diff)
            if diff == 1:
                cur_streak += 1
            else:
                cur_streak = 1
            if diff >= 7:
                long_gaps.append({"from": prev_dt.strftime("%Y-%m-%d"), "to": ds, "gap_days": diff})
        max_streak = max(max_streak, cur_streak)
        prev_dt = dt

    avg_monthly = (sum(months.values()) / len(months)) if months else 0.0
    dip_months = [
        {"month": ym, "total": months[ym], "ratio_vs_avg": round(months[ym] / avg_monthly, 2)}
        for ym in sorted_months[1:-1]  # exclude partial first/last month
        if avg_monthly > 0 and months[ym] < avg_monthly * 0.4
    ]

    # Daily multi-post distribution
    daily_multi = {
        "days_with_1_post": sum(1 for c in day_post_counts.values() if c == 1),
        "days_with_2_posts": sum(1 for c in day_post_counts.values() if c == 2),
        "days_with_3plus_posts": sum(1 for c in day_post_counts.values() if c >= 3),
        "max_posts_in_one_day": max(day_post_counts.values()) if day_post_counts else 0,
    }

    # Near-duplicate title template repetition ratio (pairwise Jaccard >= 0.5)
    near_dup_count = 0
    n_titles = len(title_char_sets)
    if n_titles >= 2:
        for i, s1 in enumerate(title_char_sets):
            for j in range(n_titles):
                if i == j:
                    continue
                s2 = title_char_sets[j]
                inter = len(s1 & s2)
                if inter and (inter / len(s1 | s2)) >= 0.5:
                    near_dup_count += 1
                    break

    late_night = sum(hours[h] for h in (22, 23, 0, 1))
    total_with_hour = sum(hours.values())

    return {
        "creator_dir": str(root),
        "total_notes": len(files) - skipped_political,
        "skipped_political": skipped_political,
        "date_span": [min(dates), max(dates)] if dates else [],
        "monthly": monthly_out,
        "cadence_evolution": cadence_evolution,
        "streak_and_gaps": {
            "active_days_total": len(unique_dates),
            "max_consecutive_days": max_streak,
            "avg_gap_days": round(sum(gaps) / len(gaps), 2) if gaps else 0.0,
            "long_gaps_ge_7d": long_gaps,
            "anomaly_dip_months": dip_months,
        },
        "daily_multi_post": daily_multi,
        "hour_distribution": {f"{h:02d}": hours[h] for h in sorted(hours)},
        "time_slot_distribution": dict(slots),
        "late_night_22_01_share": round(late_night / total_with_hour, 3) if total_with_hour else 0.0,
        "weekday_distribution": {wd: weekdays[wd] for wd in WEEKDAY_ZH},
        "duration_stats": dur_stats,
        "duration_buckets": dict(dur_buckets),
        "title_topics": {
            "top_keywords": [{"keyword": k, "count": c} for k, c in kw_global.most_common(20)],
            "near_duplicate_title_ratio": round(near_dup_count / n_titles, 3) if n_titles else 0.0,
        },
        "title_body_correlation": {
            "body_samples_analyzed": body_samples,
            "total_body_chars": total_body_chars,
            "avg_title_kw_in_body_ratio": round(sum(title_kw_in_body_ratios) / len(title_kw_in_body_ratios), 3)
            if title_kw_in_body_ratios
            else 0.0,
            "front_quarter_title_hook_share": round(front_quarter_hits / body_samples, 3) if body_samples else 0.0,
            "motif_reuse_rates": {
                mname: {
                    "episodes_ge_3_hits": motif_episode_hits[mname],
                    "share": round(motif_episode_hits[mname] / body_samples, 3) if body_samples else 0.0,
                }
                for mname in motif_map
            },
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-dimensional creator corpus analyzer (frequency, timing, topics, correlation).")
    parser.add_argument("--dir", required=True, help="Path to creator archive directory")
    parser.add_argument("--motifs-json", default="", help="Optional JSON file mapping motif_name -> regex for title-vs-body correlation")
    args = parser.parse_args()
    root = Path(args.dir).expanduser().resolve()
    motifs = None
    if args.motifs_json:
        motifs = json.loads(Path(args.motifs_json).expanduser().read_text(encoding="utf-8"))
    result = analyze_creator_dir(root, motifs=motifs)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
