#!/usr/bin/env python3
"""YouTube channel & video clipper for Obsidian vaults (powered by yt-dlp).

Subcommands:
  - doctor: check yt-dlp, ffmpeg, ffprobe, and local omlx reachability.
  - sync-channel: pull channel catalog via yt-dlp --flat-playlist, skip all political videos
                  (neither archived nor counted), and build skeleton notes + 00_专辑总览.md + .base.
  - clip-video: fetch a single non-political video (subtitles first -> clean timestamped transcript;
                audio-only fallback for local ASR when no subtitles exist).
  - download-batch: process next N undownloaded non-political skeleton notes (5 per batch default).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SKILL_NAME = "soia-pkm-clip-youtube"
PLATFORM_NAME = "YouTube"
DEFAULT_VIDEOS_DIR = "Videos"
DEFAULT_OMLX_URL = "http://127.0.0.1:21005/v1"

# Strict political-content exclusion pattern (applied before archiving AND before counting/stats).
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


def is_political_content(title: str, description: str = "") -> bool:
    """Return True if title or description matches political topics (must not be archived or counted)."""
    return bool(POLITICAL_PATTERN.search(f"{title}\n{description}"))


def now_rfc3339() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sanitize_filename(name: str, max_len: int = 80) -> str:
    cleaned = re.sub(r"#[^\s#]+", " ", name)
    cleaned = re.sub(r'[\\/:*?"<>|#\[\]\^\r\n\t]+', " ", cleaned).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:max_len].rstrip(" .")) or "untitled"


def default_download_dir() -> Path:
    raw = os.environ.get("YT_CHANNELS_DOWNLOAD_DIR")
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "Downloads" / SKILL_NAME


def probe_omlx(base_url: str, timeout: float = 3.0) -> dict:
    url = base_url.rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        models = [str(m.get("id")) for m in payload.get("data", []) if isinstance(m, dict) and m.get("id")]
        return {"reachable": True, "base_url": base_url, "models": models}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "base_url": base_url, "models": [], "error": str(exc)}


def format_upload_date(raw: str) -> str:
    s = re.sub(r"\D", "", str(raw or ""))
    if len(s) >= 8:
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return datetime.now().strftime("%Y-%m-%d")


def parse_vtt_to_transcript(vtt_text: str) -> str:
    """Convert WebVTT subtitles into clean, deduplicated timestamped markdown paragraphs."""
    blocks: List[Tuple[str, str]] = []
    ts_re = re.compile(r"^(\d{2}:)?(\d{2}:\d{2})\.\d{3}\s+-->\s+")
    cur_ts = ""
    cur_lines: List[str] = []

    def _flush() -> None:
        nonlocal cur_ts, cur_lines
        if not cur_ts or not cur_lines:
            cur_ts, cur_lines = "", []
            return
        text = " ".join(cur_lines)
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            if not blocks or blocks[-1][1] != text:
                blocks.append((cur_ts, text))
        cur_ts, cur_lines = "", []

    for raw_line in vtt_text.splitlines():
        line = raw_line.strip()
        if not line:
            _flush()
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        m = ts_re.match(line)
        if m:
            _flush()
            hh = m.group(1) or ""
            mmss = m.group(2)
            cur_ts = f"{hh}{mmss}" if hh and hh != "00:" else mmss
            continue
        if cur_ts:
            cur_lines.append(line)
    _flush()

    # Merge short consecutive subtitle cues into readable ~25-40s chunks
    merged: List[str] = []
    buf_ts = ""
    buf_texts: List[str] = []
    for ts, txt in blocks:
        if not buf_ts:
            buf_ts = ts
        if buf_texts and txt.startswith(buf_texts[-1]):
            buf_texts[-1] = txt
        else:
            buf_texts.append(txt)
        if sum(len(x) for x in buf_texts) >= 140:
            merged.append(f"**[{buf_ts}]** " + " ".join(buf_texts))
            buf_ts, buf_texts = "", []
    if buf_texts:
        merged.append(f"**[{buf_ts}]** " + " ".join(buf_texts))
    return "\n\n".join(merged)


def render_creator_base_yaml(author: str) -> str:
    return "\n".join(
        [
            "filters:",
            "  and:",
            f'    - author == "{author}"',
            '    - file.hasTag("视频摘抄")',
            "properties:",
            "  file.name:",
            "    displayName: 视频笔记",
            "  note.curated_note:",
            "    displayName: 图文精修稿",
            "  note.cleaned_transcript:",
            "    displayName: 1:1去水复刻",
            "  note.voiceover_script:",
            "    displayName: 二次配音稿",
            "  note.published_at:",
            "    displayName: 发布日期",
            "  note.duration_min:",
            "    displayName: 时长(分)",
            "  note.view_count:",
            "    displayName: 播放量",
            "  note.transcribe_status:",
            "    displayName: 转写状态",
            "views:",
            "  - type: table",
            "    name: 精修与待办",
            "    filters:",
            "      or:",
            '        - transcribe_status == "已精修"',
            '        - transcribe_status == "已转写"',
            '        - transcribe_status == "待转写"',
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - cleaned_transcript",
            "      - voiceover_script",
            "      - transcribe_status",
            "      - duration_min",
            "      - published_at",
            "    sort:",
            "      - property: note.published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 全部视频",
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - cleaned_transcript",
            "      - voiceover_script",
            "      - note.published_at",
            "      - note.duration_min",
            "      - note.view_count",
            "      - note.transcribe_status",
            "    sort:",
            "      - property: note.published_at",
            "        direction: DESC",
            "",
        ]
    )


def render_skeleton_note(item: dict, author: str, channel_url: str) -> str:
    title = str(item.get("title") or "untitled").strip()
    vid = str(item.get("id") or "").strip()
    date_s = format_upload_date(item.get("upload_date") or "")
    dur_sec = float(item.get("duration") or 0)
    dur_min = round(dur_sec / 60.0, 1) if dur_sec > 0 else 0.0
    views = int(item.get("view_count") or 0)
    url = str(item.get("webpage_url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")).strip()

    lines = [
        "---",
        "tags: [视频摘抄, YouTube]",
        f'title: "{title.replace(chr(34), chr(39))}"',
        f"platform: {PLATFORM_NAME}",
        f"author: {author}",
        f'channel_url: "{channel_url}"',
        f'published_at: "{date_s}"',
        f"duration_min: {dur_min}",
        f"view_count: {views}",
        f'external_id: "{vid}"',
        f'url: "{url}"',
        "access: 免费",
        "transcribe_status: 未下载",
        "---",
        "",
        f"# {title}",
        "",
        f"> [!info] 来源信息：{PLATFORM_NAME} · {author} | 发布：`{date_s}` | 时长：`{dur_min} 分钟` | 播放：`{views:,}` | [原视频]({url})",
        "",
        "## 原始逐字稿",
        "",
        "<!-- 待拉取字幕或纯音频转写 -->",
        "",
    ]
    return "\n".join(lines)


def rebuild_overview(creator_dir: Path, author: str, channel_url: str, skipped_political: int = 0) -> Path:
    notes = []
    for p in sorted(creator_dir.rglob("*.md")):
        if p.name.startswith(("00_", "01_")):
            continue
        if any(part in {"10_去水复刻", "20_配音稿", "30_深度整理", "_配图"} for part in p.parts):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")[:1500]
        m_pub = re.search(r'^published_at:\s*["\']?([^"\'\n]+)', txt, re.M)
        m_dur = re.search(r"^duration_min:\s*([0-9.]+)", txt, re.M)
        m_vw = re.search(r"^view_count:\s*(\d+)", txt, re.M)
        m_st = re.search(r"^transcribe_status:\s*(.+?)\s*$", txt, re.M)
        m_ti = re.search(r'^title:\s*["\']?(.+?)["\']?\s*$', txt, re.M)
        rel = p.relative_to(creator_dir).with_suffix("").as_posix()
        notes.append(
            {
                "date": m_pub.group(1).strip() if m_pub else "",
                "dur": float(m_dur.group(1)) if m_dur else 0.0,
                "views": int(m_vw.group(1)) if m_vw else 0,
                "status": m_st.group(1).strip() if m_st else "未下载",
                "title": m_ti.group(1).strip() if m_ti else p.stem,
                "rel": rel,
            }
        )
    notes.sort(key=lambda x: x["date"], reverse=True)
    total_h = round(sum(n["dur"] for n in notes) / 60.0, 1)
    done_cnt = sum(1 for n in notes if n["status"] in {"已转写", "已精修"})

    lines = [
        "---",
        "tags: [专辑总览, YouTube]",
        f'title: "{author} · YouTube 频道总览"',
        f"author: {author}",
        f"platform: {PLATFORM_NAME}",
        f'channel_url: "{channel_url}"',
        f"updated_at: {now_rfc3339()}",
        "---",
        "",
        f"# {author} · YouTube 频道总览",
        "",
        f"> [!summary] 已收录非政治类视频 **{len(notes)}** 条（已转写/字幕入库 **{done_cnt}** 条，合计 **{total_h} 小时**）"
        + (f"；同步时已按合规红线自动跳过政治相关条目 **{skipped_political}** 条（不统计、不采集）。" if skipped_political else "。"),
        "",
        "## 交互筛选视图",
        "",
        f"![[{author}.base]]",
        "",
        "## 视频列表（按发布时间倒序）",
        "",
        "| 日期 | 视频标题 | 时长(分) | 播放量 | 状态 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for n in notes:
        lines.append(f"| `{n['date']}` | [[{n['rel']}\\|{n['title']}]] | {n['dur']:.1f} | {n['views']:,} | {n['status']} |")
    lines.append("")

    ov_path = creator_dir / "00_专辑总览.md"
    ov_path.write_text("\n".join(lines), encoding="utf-8")
    base_path = creator_dir / f"{author}.base"
    base_path.write_text(render_creator_base_yaml(author), encoding="utf-8")
    return ov_path


def fetch_channel_entries_ytdlp(channel_url: str, limit: int = 0) -> Tuple[str, List[dict]]:
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise RuntimeError("yt-dlp_not_installed: run `brew install yt-dlp`")
    url = channel_url.rstrip("/")
    if not any(url.endswith(s) for s in ("/videos", "/streams", "/shorts")):
        url = url + "/videos"
    cmd = [yt_dlp, "--flat-playlist", "--dump-json", "--no-warnings", "--ignore-errors"]
    if limit > 0:
        cmd.extend(["--playlist-end", str(limit)])
    cmd.append(url)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    entries: List[dict] = []
    author = ""
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not author:
            author = str(
                obj.get("channel")
                or obj.get("playlist_channel")
                or obj.get("uploader")
                or obj.get("playlist_uploader")
                or obj.get("playlist_title")
                or ""
            ).strip()
            author = re.sub(r"\s*-\s*Videos\s*$", "", author, flags=re.I).strip()
        entries.append(obj)
    return author or "YouTubeCreator", entries


def cmd_doctor(args: argparse.Namespace) -> int:
    yt_dlp = shutil.which("yt-dlp")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    ver = ""
    if yt_dlp:
        p = subprocess.run([yt_dlp, "--version"], capture_output=True, text=True, check=False)
        ver = p.stdout.strip()
    omlx = probe_omlx(os.environ.get("SOIA_OMLX_BASE_URL", DEFAULT_OMLX_URL))
    report = {
        "checked_at": now_rfc3339(),
        "ok": bool(yt_dlp),
        "yt_dlp": {"installed": bool(yt_dlp), "path": yt_dlp or "", "version": ver},
        "ffmpeg": {"installed": bool(ffmpeg), "path": ffmpeg or ""},
        "ffprobe": {"installed": bool(ffprobe), "path": ffprobe or ""},
        "soiadeck_omlx": omlx,
        "political_filter_enabled": True,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if yt_dlp else 1


def cmd_sync_channel(args: argparse.Namespace) -> int:
    vault = Path(args.vault or os.environ.get("OBSIDIAN_VAULT", "")).expanduser().resolve()
    if not vault.is_dir():
        print(json.dumps({"ok": False, "error": "missing_or_invalid_vault"}), file=sys.stderr)
        return 1
    videos_rel = args.videos_dir or os.environ.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)

    if args.from_json:
        raw = json.loads(Path(args.from_json).expanduser().read_text(encoding="utf-8"))
        entries = raw.get("entries", raw) if isinstance(raw, dict) else raw
        detected_author = raw.get("author", "") if isinstance(raw, dict) else ""
    else:
        detected_author, entries = fetch_channel_entries_ytdlp(args.url, limit=int(args.limit or 0))

    author = sanitize_filename(args.author or detected_author or "YouTubeCreator", max_len=40)
    creator_dir = vault / videos_rel / PLATFORM_NAME / author
    creator_dir.mkdir(parents=True, exist_ok=True)

    # Index existing external_ids so re-sync never duplicates
    existing_ids: set[str] = set()
    for p in creator_dir.rglob("*.md"):
        if p.name.startswith(("00_", "01_")):
            continue
        m = re.search(r'^external_id:\s*["\']?([A-Za-z0-9_-]+)', p.read_text(encoding="utf-8", errors="ignore")[:1200], re.M)
        if m:
            existing_ids.add(m.group(1))

    created = 0
    skipped_existing = 0
    skipped_political = 0

    for item in entries:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        desc = str(item.get("description") or "").strip()
        if not title or is_political_content(title, desc):
            skipped_political += 1
            continue
        vid = str(item.get("id") or "").strip()
        if vid and vid in existing_ids:
            skipped_existing += 1
            continue
        date_s = format_upload_date(item.get("upload_date") or "")
        year, month = date_s[:4], date_s[5:7]
        note_dir = creator_dir / year / month
        note_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{date_s}-{PLATFORM_NAME}-{sanitize_filename(title)}.md"
        note_path = note_dir / fname
        if note_path.exists():
            skipped_existing += 1
            continue
        note_path.write_text(render_skeleton_note(item, author, args.url), encoding="utf-8")
        if vid:
            existing_ids.add(vid)
        created += 1

    ov_path = rebuild_overview(creator_dir, author, args.url, skipped_political=skipped_political)
    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "author": author,
                "creator_dir": str(creator_dir),
                "overview": str(ov_path),
                "created_notes": created,
                "skipped_existing": skipped_existing,
                "skipped_political": skipped_political,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def try_fetch_subtitles(video_url: str, sub_langs: str = "zh-Hans,zh-Hant,zh,en") -> Optional[str]:
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        return None
    with tempfile.TemporaryDirectory(prefix="soia-yt-sub-") as tmp:
        cmd = [
            yt_dlp,
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            sub_langs,
            "--sub-format",
            "vtt",
            "-o",
            str(Path(tmp) / "%(id)s.%(ext)s"),
            video_url,
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=False)
        vtts = sorted(Path(tmp).glob("*.vtt"))
        if not vtts:
            return None
        # Prefer Chinese subtitles over English if multiple exist
        chosen = next((p for p in vtts if ".zh" in p.name.lower()), vtts[0])
        transcript = parse_vtt_to_transcript(chosen.read_text(encoding="utf-8", errors="ignore"))
        return transcript if len(transcript) >= 100 else None


def download_audio_only(video_url: str, out_dir: Path) -> Optional[Path]:
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        yt_dlp,
        "-f",
        "bestaudio[ext=m4a]/bestaudio",
        "--no-playlist",
        "-o",
        str(out_dir / "%(id)s.%(ext)s"),
        "--print",
        "after_move:filepath",
        video_url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    for line in reversed(proc.stdout.splitlines()):
        p = Path(line.strip())
        if p.is_file():
            return p
    return None


def cmd_clip_video(args: argparse.Namespace) -> int:
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        print(json.dumps({"ok": False, "error": "yt-dlp_not_installed"}), file=sys.stderr)
        return 1
    meta_proc = subprocess.run(
        [yt_dlp, "--dump-json", "--no-playlist", "--no-warnings", args.url],
        capture_output=True,
        text=True,
        check=False,
    )
    if meta_proc.returncode != 0 or not meta_proc.stdout.strip():
        print(json.dumps({"ok": False, "error": "metadata_fetch_failed", "stderr": meta_proc.stderr[-300:]}), file=sys.stderr)
        return 1
    meta = json.loads(meta_proc.stdout.splitlines()[0])
    title = str(meta.get("title") or "").strip()
    # Check title only (YouTube descriptions frequently contain unrelated links to other videos/channels).
    if is_political_content(title):
        print(
            json.dumps(
                {
                    "checked_at": now_rfc3339(),
                    "ok": False,
                    "blocked_reason": "political_content_excluded",
                    "title": title,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    vault = Path(args.vault or os.environ.get("OBSIDIAN_VAULT", "")).expanduser().resolve()
    videos_rel = args.videos_dir or os.environ.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
    orig_author = str(meta.get("channel") or meta.get("uploader") or "").strip()
    anonymized = bool(args.author and orig_author and args.author != orig_author)
    author = sanitize_filename(args.author or orig_author or "YouTubeCreator", max_len=40)
    channel_url_out = "" if anonymized else str(meta.get("channel_url") or "")
    creator_dir = vault / videos_rel / PLATFORM_NAME / author
    date_s = format_upload_date(meta.get("upload_date") or "")
    note_dir = creator_dir / date_s[:4] / date_s[5:7]
    note_dir.mkdir(parents=True, exist_ok=True)
    note_path = note_dir / f"{date_s}-{PLATFORM_NAME}-{sanitize_filename(title)}.md"
    if not note_path.exists():
        note_path.write_text(render_skeleton_note(meta, author, channel_url_out), encoding="utf-8")

    transcript = try_fetch_subtitles(args.url)
    audio_path: Optional[Path] = None
    mode = "subtitles"
    if transcript:
        if anonymized and orig_author:
            transcript = transcript.replace(orig_author, "本频道")
        txt = note_path.read_text(encoding="utf-8")
        txt = re.sub(r"^transcribe_status:\s*.*$", "transcribe_status: 已转写", txt, count=1, flags=re.M)
        txt = txt.replace("<!-- 待拉取字幕或纯音频转写 -->", transcript)
        note_path.write_text(txt, encoding="utf-8")
    else:
        mode = "audio_only_for_asr"
        dl_dir = Path(args.download_dir).expanduser().resolve() if args.download_dir else default_download_dir()
        audio_path = download_audio_only(args.url, dl_dir)

    rebuild_overview(creator_dir, author, channel_url_out)
    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "mode": mode,
                "author": author,
                "title": title,
                "note": str(note_path),
                "transcript_chars": len(transcript) if transcript else 0,
                "audio_path": str(audio_path) if audio_path else "",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="YouTube channel & video clipper for Obsidian vaults.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check yt-dlp, ffmpeg, and local omlx availability.")

    p_sync = sub.add_parser("sync-channel", help="Sync non-political videos from a YouTube channel into vault skeletons.")
    p_sync.add_argument("--url", required=True)
    p_sync.add_argument("--author", default="")
    p_sync.add_argument("--vault", default="")
    p_sync.add_argument("--videos-dir", default="")
    p_sync.add_argument("--limit", type=int, default=0)
    p_sync.add_argument("--from-json", default="")

    p_clip = sub.add_parser("clip-video", help="Archive a single non-political YouTube video (subtitles first, audio fallback).")
    p_clip.add_argument("--url", required=True)
    p_clip.add_argument("--author", default="")
    p_clip.add_argument("--vault", default="")
    p_clip.add_argument("--videos-dir", default="")
    p_clip.add_argument("--download-dir", default="")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "doctor":
        return cmd_doctor(args)
    if args.command == "sync-channel":
        return cmd_sync_channel(args)
    if args.command == "clip-video":
        return cmd_clip_video(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
