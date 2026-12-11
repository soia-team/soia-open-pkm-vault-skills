#!/usr/bin/env python3
"""Cross-platform local media transcription, vault note writer, and NAS archiver.

Supports:
  - doctor: probe ffmpeg, ffprobe, SoiaDeck CLI, and local OpenAI-compatible omlx server
  - ensure-omlx: wake idle omlx via SoiaDeck and wait for /v1/models readiness
  - extract-audio: extract 16kHz mono MP3 alongside MP4 and compute SHA-256 + duration
  - transcribe: silence-aware chunked ASR with resumable JSONL checkpoint, optional local LLM draft, and vault intake
  - lint-curated: mechanically enforce zero process/meta chatter, no timestamp clutter, mindmap presence, and empty '## 我的看法'
  - archive: SHA-256 verified copy of MP4+MP3 to NAS/shared disk and frontmatter archive_storage_path backfill
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

SKILL_NAME = "soia-pkm-transcribe-media"
CONFIG_ENV_KEYS = (
    "SOIA_PKM_TRANSCRIBE_MEDIA_CONFIG_FILE",
    "SOIA_PKM_TRANSCRIBE_MEDIA_ENV_FILE",
)
DEFAULT_BASE_URL = "http://127.0.0.1:21005/v1"
DEFAULT_ASR_MODEL = "Qwen3-ASR-1.7B-bf16"
DEFAULT_LLM_MODEL = "Qwen4-35B-A3B-oQ8e-mtp"
DEFAULT_WAKE_MODEL = "inkling-2-mini"
DEFAULT_VIDEOS_DIR = "Videos"


def now_rfc3339() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def detect_hardware_profile() -> dict[str, object]:
    """Detect local CPU/RAM profile and choose a safe default ASR chunk concurrency."""
    cpu_cores = os.cpu_count() or 1
    ram_gb = 0.0
    chip = ""
    if sys.platform == "darwin":
        for key, attr in (("machdep.cpu.brand_string", "chip"), ("hw.memsize", "mem")):
            proc = subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                val = proc.stdout.strip()
                if attr == "chip":
                    chip = val
                else:
                    try:
                        ram_gb = round(int(val) / (1024 ** 3), 1)
                    except ValueError:
                        pass
    elif sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    ram_gb = round(int(line.split()[1]) / (1024 ** 2), 1)
                    break
        except OSError:
            pass

    # Conservative sweet spot: 2 concurrent ASR chunk workers on >=24 GB & >=8-core machines
    # (keeps M4 Max / Pro responsive while ~2x faster without any quantization/accuracy loss).
    recommended_workers = 2 if (ram_gb >= 24.0 and cpu_cores >= 8) else 1
    return {
        "platform": sys.platform,
        "chip": chip,
        "cpu_cores": cpu_cores,
        "ram_gb": ram_gb,
        "recommended_asr_workers": recommended_workers,
    }


def now_stamp() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


def resolve_state_dir() -> Path:
    override = os.environ.get("SOIA_SKILLS_STATE_HOME")
    if override:
        base = Path(override).expanduser()
    elif sys.platform.startswith("win"):
        local_app = os.environ.get("LOCALAPPDATA")
        base = (Path(local_app) if local_app else Path.home() / "AppData" / "Local") / "soia-skills" / "state"
    else:
        xdg = os.environ.get("XDG_STATE_HOME")
        base = (Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state") / "soia-skills"
    return base / SKILL_NAME


def resolve_config_candidates() -> list[Path]:
    candidates: list[Path] = []
    for key in CONFIG_ENV_KEYS:
        raw = os.environ.get(key)
        if raw:
            candidates.append(Path(raw).expanduser())
    if sys.platform.startswith("win"):
        app_data = os.environ.get("APPDATA")
        cfg_root = (Path(app_data) if app_data else Path.home() / "AppData" / "Roaming") / "soia-skills"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        cfg_root = (Path(xdg).expanduser() if xdg else Path.home() / ".config") / "soia-skills"
    for name in ("config.yml", "config.yaml"):
        candidates.append(cfg_root / SKILL_NAME / name)
        candidates.append(cfg_root / "soia-open-pkm-vault-skills" / "soia-pkm" / SKILL_NAME / name)
    return candidates


def parse_simple_env_yaml(path: Path) -> dict[str, str]:
    """Read simple `env:` key/value pairs from YAML without requiring PyYAML."""
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    in_env = False
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not raw_line[0].isspace():
            in_env = stripped == "env:"
            continue
        if not in_env or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and value and not value.startswith("<"):
            result[key] = value
    return result


def load_effective_env() -> tuple[dict[str, str], Path | None]:
    config_file: Path | None = None
    merged: dict[str, str] = {}
    for candidate in resolve_config_candidates():
        if candidate.is_file():
            config_file = candidate
            merged.update(parse_simple_env_yaml(candidate))
            break
    for key, value in os.environ.items():
        merged[key] = value
    return merged, config_file


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_filename(name: str, max_len: int = 80) -> str:
    # Strip #hashtag markers and wikilink special chars ([ ] ^) so Obsidian links never treat #tag as a heading anchor.
    cleaned = re.sub(r"#[^\s#]+", " ", name)
    cleaned = re.sub(r'[\\/:*?"<>|#\[\]\^\r\n\t]+', " ", cleaned).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:max_len].rstrip(" .")) or "untitled"


def probe_duration_seconds(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return 0.0
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return 0.0


def probe_omlx_models(base_url: str, timeout: float = 5.0) -> tuple[bool, list[str], str]:
    url = base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        models = [
            str(item.get("id"))
            for item in payload.get("data", [])
            if isinstance(item, dict) and item.get("id")
        ]
        return True, models, ""
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return False, [], str(exc)


def format_timestamp(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def extract_audio_mp3(source: Path, dest_mp3: Path, *, force: bool = False) -> Path:
    dest_mp3.parent.mkdir(parents=True, exist_ok=True)
    if dest_mp3.is_file() and dest_mp3.stat().st_size > 0 and not force:
        return dest_mp3
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "64k",
        str(dest_mp3),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg extract failed: {proc.stderr[-400:]}")
    return dest_mp3


def detect_silence_points(audio_path: Path) -> list[float]:
    cmd = [
        "ffmpeg",
        "-i",
        str(audio_path),
        "-af",
        "silencedetect=noise=-32dB:d=0.45",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    points: list[float] = []
    for match in re.finditer(r"silence_end:\s*([0-9.]+)", proc.stderr):
        try:
            points.append(float(match.group(1)))
        except ValueError:
            continue
    return points


def plan_chunks(duration: float, silence_points: list[float], target_sec: float = 60.0) -> list[tuple[float, float]]:
    if duration <= 0:
        return []
    if duration <= target_sec + 15.0:
        return [(0.0, duration)]
    chunks: list[tuple[float, float]] = []
    start = 0.0
    min_len = max(25.0, target_sec * 0.55)
    max_len = target_sec * 1.35
    while start < duration - 1.0:
        ideal_end = min(duration, start + target_sec)
        if duration - start <= max_len:
            chunks.append((start, duration))
            break
        candidates = [
            pt for pt in silence_points if start + min_len <= pt <= min(duration, start + max_len)
        ]
        if candidates:
            end = min(candidates, key=lambda pt: abs(pt - ideal_end))
        else:
            end = ideal_end
        chunks.append((start, end))
        start = end
    return chunks


def post_audio_chunk(
    base_url: str,
    model: str,
    chunk_path: Path,
    *,
    language: str = "zh",
    timeout: float = 300.0,
    retries: int = 1,
) -> str:
    boundary = f"----SoiaBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []

    def add_field(name: str, value: str) -> None:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )

    add_field("model", model)
    add_field("language", language)
    add_field("response_format", "json")

    file_bytes = chunk_path.read_bytes()
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{chunk_path.name}"\r\n'
            f"Content-Type: audio/mpeg\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    url = base_url.rstrip("/") + "/audio/transcriptions"
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                break
        except (TimeoutError, urllib.error.URLError) as exc:
            last_err = exc
            if attempt >= retries:
                raise
    else:
        assert last_err is not None
        raise last_err
    return str(payload.get("text", "")).strip()


def sanitize_asr_repetition_loop(
    text: str,
    *,
    min_unit_len: int = 4,
    max_unit_len: int = 60,
    min_repeats: int = 5,
) -> tuple[str, int]:
    """Collapse degenerate ASR decoder repetition loops (>=5 consecutive repeats of a 4-60 char phrase).

    Requires >=3 distinct CJK/alphanumeric characters inside the repeated phrase so natural fillers
    like '哈哈哈哈哈哈' or '对对对，对对对，' are preserved verbatim.
    """
    n = len(text)
    if n < min_unit_len * min_repeats:
        return text, 0
    out: list[str] = []
    i = 0
    collapsed_repeats = 0
    while i < n:
        max_len = min(max_unit_len, (n - i) // min_repeats)
        matched = False
        if max_len >= min_unit_len:
            c0 = text[i]
            c1 = text[i + 1]
            for unit_len in range(min_unit_len, max_len + 1):
                if text[i + unit_len] != c0 or text[i + unit_len + 1] != c1:
                    continue
                unit = text[i : i + unit_len]
                k = 1
                while i + (k + 1) * unit_len <= n and text.startswith(unit, i + k * unit_len):
                    k += 1
                if k >= min_repeats:
                    distinct = set(re.findall(r"[A-Za-z0-9\u4e00-\u9fff]", unit))
                    if len(distinct) >= 3:
                        out.append(unit)
                        collapsed_repeats += k - 1
                        i += k * unit_len
                        matched = True
                        break
        if not matched:
            out.append(text[i])
            i += 1
    return "".join(out), collapsed_repeats


def call_local_llm_draft(
    base_url: str,
    model: str,
    title: str,
    author: str,
    transcript_md: str,
    *,
    timeout: float = 240.0,
) -> tuple[str, str, list[str]]:
    """Ask local OpenAI-compatible LLM for a neutral draft summary, 5-8 chapter timeline, and topics."""
    prompt = (
        "你是客观的知识库整理助手。请严格基于以下带时间戳逐字稿，返回合法 JSON 对象（不要加 Markdown 代码围栏），"
        "字段包括：\n"
        '1. "summary": 2-4 句中性客观摘要，说明主播核心议题与主要论点；\n'
        '2. "outline_markdown": 必须将全篇聚类合并为 5 到 8 个主题章节（严禁按 1 分钟分片逐条罗列），'
        '每章使用 `### [起始MM:SS-结束MM:SS] 主题标题`，下挂 2-5 条 `- 要点`，保留关键数字与专名，'
        '始终使用第三人称“主播称/认为/提到”，不编造逐字稿外数据；\n'
        '3. "topics": 3-5 个简短中文主题词数组。\n\n'
        f"标题：{title}\n博主：{author}\n\n逐字稿：\n{transcript_md[:60000]}"
    )
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [
                {"role": "system", "content": "严格只返回合法 JSON，禁止输出思考过程，绝不编造逐字稿之外的事实。"},
                {"role": "user", "content": prompt},
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    url = base_url.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    raw = str(data["choices"][0]["message"].get("content") or "").strip()
    raw = re.sub(r"^<think>.*?</think>\s*", "", raw, flags=re.DOTALL).strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
    parsed = json.loads(raw)
    summary = str(parsed.get("summary", "")).strip()
    outline = str(parsed.get("outline_markdown", "")).strip()
    topics = [str(item).strip() for item in parsed.get("topics", []) if str(item).strip()]
    return summary, outline, topics


def file_uri(path: Path) -> str:
    return path.resolve().as_uri()


def ensure_vault_bases(videos_root: Path, platform: str, author: str) -> None:
    videos_root.mkdir(parents=True, exist_ok=True)
    creator_dir = videos_root / platform / author
    creator_dir.mkdir(parents=True, exist_ok=True)

    rel_videos = videos_root.name
    global_base = videos_root / "视频馆.base"
    if not global_base.exists():
        global_base.write_text(
            "\n".join(
                [
                    "filters:",
                    "  and:",
                    '    - file.hasTag("视频摘抄")',
                    "properties:",
                    "  file.name:",
                    "    displayName: 视频笔记",
                    "  note.curated_note:",
                    "    displayName: 图文精修稿",
                    "  note.platform:",
                    "    displayName: 平台",
                    "  note.author:",
                    "    displayName: 博主",
                    "  note.access:",
                    "    displayName: 权限",
                    "  note.transcribe_status:",
                    "    displayName: 转写状态",
                    "  note.duration_min:",
                    "    displayName: 时长(分)",
                    "  note.published_at:",
                    "    displayName: 发布时间",
                    "views:",
                    "  - type: table",
                    "    name: 全部视频",
                    "    order:",
                    "      - file.name",
                    "      - curated_note",
                    "      - platform",
                    "      - author",
                    "      - access",
                    "      - transcribe_status",
                    "      - duration_min",
                    "      - published_at",
                    "    sort:",
                    "      - property: published_at",
                    "        direction: DESC",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    creator_base = creator_dir / f"{author}.base"
    if not creator_base.exists():
        creator_base.write_text(
            "\n".join(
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
                    "  note.access:",
                    "    displayName: 权限",
                    "  note.transcribe_status:",
                    "    displayName: 转写状态",
                    "  note.duration_min:",
                    "    displayName: 时长(分)",
                    "  note.published_at:",
                    "    displayName: 发布时间",
                    "  note.topics:",
                    "    displayName: 主题",
                    "views:",
                    "  - type: table",
                    "    name: 全部视频",
                    "    order:",
                    "      - file.name",
                    "      - curated_note",
                    "      - access",
                    "      - transcribe_status",
                    "      - duration_min",
                    "      - published_at",
                    "      - topics",
                    "    sort:",
                    "      - property: published_at",
                    "        direction: DESC",
                    "  - type: table",
                    "    name: 已转写文稿",
                    "    filters:",
                    "      and:",
                    '        - transcribe_status == "已转写"',
                    "    order:",
                    "      - file.name",
                    "      - curated_note",
                    "      - duration_min",
                    "      - published_at",
                    "      - topics",
                    "    sort:",
                    "      - property: published_at",
                    "        direction: DESC",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    overview = creator_dir / "00_专辑总览.md"
    if not overview.exists():
        overview.write_text(
            "\n".join(
                [
                    "---",
                    "tags: [视频专辑, 资料库导航]",
                    f"title: {author} · {platform}专辑总览",
                    f"platform: {platform}",
                    f"author: {author}",
                    f"updated: {datetime.now().strftime('%Y-%m-%d')}",
                    "---",
                    "",
                    f"# {author} · {platform}专辑",
                    "",
                    f"> **平台**：{platform} ｜ **视频库根**：`{rel_videos}`",
                    "",
                    "## 专辑列表视图",
                    "",
                    f"![[{author}.base]]",
                    "",
                    "## 关联入口",
                    "",
                    "- 全视频馆总库：[[../../视频馆.base|视频馆.base]]",
                    "",
                ]
            ),
            encoding="utf-8",
        )


def render_raw_note(
    *,
    title: str,
    platform: str,
    author: str,
    published_at: str,
    duration_min: float,
    url: str,
    external_id: str,
    access: str,
    asr_model: str,
    llm_model: str,
    media_path: Path,
    audio_path: Path,
    media_sha256: str,
    summary: str,
    outline_md: str,
    transcript_md: str,
    topics: list[str],
    price_wecoin: int = 0,
    category: str = "",
    published_month: str = "",
    curated_note: str = "",
    people: list[str] | None = None,
    interaction_line: str = "",
) -> str:
    topics_yaml = "\n".join(f'  - "[[{t}]]"' for t in topics) if topics else '  - "[[待分类]]"'
    people_list = people if people else [f"[[{author}]]"]
    people_yaml = "\n".join(f'  - "{p}"' for p in people_list)
    pub_month = published_month or (published_at[:7] if re.match(r"^\d{4}-\d{2}", published_at) else "")
    mp4_mb = round(media_path.stat().st_size / (1024 * 1024), 1) if media_path.is_file() else 0.0
    mp3_mb = round(audio_path.stat().st_size / (1024 * 1024), 1) if audio_path.is_file() else 0.0
    safe_title = title.replace('"', '\\"')
    safe_cat = category.replace('"', '\\"')
    safe_curated = curated_note.replace('"', '\\"')
    status = "已精修" if curated_note else "已转写"
    url_display = f"[原视频链接]({url})" if url.startswith(("http://", "https://")) else (url or "未提供")
    lines = [
        "---",
        "tags: [视频摘抄]",
        f'title: "{safe_title}"',
        f"platform: {platform}",
        f"source: {platform}视频",
        f"author: {author}",
        "content_kind: 视频转写",
        f"access: {access}",
        f"price_wecoin: {price_wecoin}",
        f"transcribe_status: {status}",
        f'category: "{safe_cat}"',
        f'external_id: "{external_id}"',
        f'url: "{url}"',
        f"published_at: {published_at}",
        f'published_month: "{pub_month}"',
        f"captured_at: {now_stamp()}",
        f"duration_min: {duration_min:.1f}",
        "language: zh",
        f'asr_model: "{asr_model}"',
        f'llm_model: "{llm_model}"',
        f'curated_note: "{safe_curated}"',
        f'media_local_path: "{media_path}"',
        f'audio_local_path: "{audio_path}"',
        'archive_storage_path: ""',
        f'media_sha256: "{media_sha256}"',
        "topics:",
        topics_yaml,
        "people:",
        people_yaml,
        "content_complete: true",
        "---",
        "",
        f"# {title}",
        "",
        "> [!source]- 来源与媒体",
        f"> - 平台 / 博主：{platform} · {author}",
        f"> - 发布时间：{published_at} ｜ 时长：{duration_min:.1f} 分钟 ｜ 权限：{access}",
        f"> - 原链接：{url_display}",
        *([interaction_line] if interaction_line else []),
        f"> - 本地视频：[打开 MP4 原视频（{mp4_mb:.1f} MB）]({file_uri(media_path)})",
        f"> - 本地音频：[打开 MP3 轻量音频（{mp3_mb:.1f} MB）]({file_uri(audio_path)})",
        "> - 共享磁盘归档：待转储（`archive_storage_path`）",
        f"> - 转写引擎：本地 `{asr_model}`" + (f" + `{llm_model}`" if llm_model else "") + f"（SHA-256：`{media_sha256[:16]}...`）",
        "",
        "## 摘要",
        "",
        summary or "（待线上强模型终审并补充图文深度整理稿。）",
        "",
    ]
    if outline_md:
        lines.extend(
            [
                "## 核心观点与时间轴（本地模型初版）",
                "",
                f"> [!note] 以下初版提炼由本地模型 `{llm_model}` 生成，待线上强模型终审校勘。",
                "",
                outline_md,
                "",
            ]
        )
    lines.extend(
        [
            "## 原始逐字稿",
            "",
            transcript_md,
            "",
            "## 我的看法",
            "",
            "## 关联",
            "",
            "- 所属专辑：[[00_专辑总览]]",
            f"- 专辑列表：[[{author}.base]]",
            "- 全视频馆：[[../../../../视频馆.base|视频馆.base]]",
            "",
        ]
    )
    return "\n".join(lines)


def update_frontmatter_field(note_text: str, key: str, value: str) -> str:
    escaped = value.replace('"', '\\"')
    pattern = re.compile(rf"^({re.escape(key)}:\s*).*$", re.MULTILINE)
    if pattern.search(note_text):
        return pattern.sub(rf'\1"{escaped}"', note_text, count=1)
    if note_text.startswith("---\n"):
        end = note_text.find("\n---", 4)
        if end != -1:
            return note_text[:end] + f'\n{key}: "{escaped}"' + note_text[end:]
    return note_text


def extract_frontmatter_field(note_text: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}:\s*(.*)$", note_text, re.MULTILINE)
    if not match:
        return ""
    raw = match.group(1).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
        return raw[1:-1]
    return raw


def extract_frontmatter_list(note_text: str, key: str) -> list[str]:
    if not note_text.startswith("---\n"):
        return []
    end = note_text.find("\n---", 4)
    fm = note_text[4:end] if end != -1 else note_text
    match = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", fm, re.MULTILINE)
    if not match:
        return []
    inline = match.group(1).strip()
    if inline.startswith("[") and inline.endswith("]"):
        inner = inline[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip('"').strip("'") for item in inner.split(",") if item.strip()]
    items: list[str] = []
    tail = fm[match.end() :].splitlines()
    for ln in tail:
        if not ln.strip():
            continue
        if ln.startswith("  -") or ln.startswith("- "):
            val = ln.split("-", 1)[1].strip().strip('"').strip("'")
            if val:
                items.append(val)
        else:
            break
    return items


def extract_interaction_line(note_text: str) -> str:
    match = re.search(r"^(>\s*-\s*互动快照：.+)$", note_text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def merge_skeleton_metadata(existing_text: str, defaults: dict[str, object]) -> dict[str, object]:
    """Preserve non-empty skeleton frontmatter fields when transcribing an existing catalog note."""
    merged = dict(defaults)
    for field in ("url", "external_id", "published_at", "published_month", "access", "category", "curated_note"):
        if not merged.get(field):
            existing_val = extract_frontmatter_field(existing_text, field)
            if existing_val:
                merged[field] = existing_val
    raw_price = extract_frontmatter_field(existing_text, "price_wecoin")
    if raw_price.isdigit():
        merged["price_wecoin"] = int(raw_price)
    existing_people = extract_frontmatter_list(existing_text, "people")
    if existing_people:
        merged["people"] = existing_people
    if not merged.get("interaction_line"):
        inter = extract_interaction_line(existing_text)
        if inter:
            merged["interaction_line"] = inter
    return merged


def resolve_transcribe_target(args: argparse.Namespace, env: dict[str, str]) -> dict[str, object]:
    """Resolve media path, exact note path, and metadata from either --note or explicit flags."""
    explicit_note = Path(args.note).expanduser().resolve() if getattr(args, "note", "") else None
    existing_text = explicit_note.read_text(encoding="utf-8", errors="ignore") if (explicit_note and explicit_note.is_file()) else ""

    media_raw = args.media or (extract_frontmatter_field(existing_text, "media_local_path") if existing_text else "")
    if not media_raw:
        raise ValueError("missing_media_path: provide --media or a --note containing media_local_path")
    media = Path(media_raw).expanduser().resolve()

    platform = args.platform or (extract_frontmatter_field(existing_text, "platform") if existing_text else "") or "本地视频"
    author = args.author or (extract_frontmatter_field(existing_text, "author") if existing_text else "") or "示例博主"
    title = args.title or (extract_frontmatter_field(existing_text, "title") if existing_text else "") or media.stem
    pub = args.published_at or (extract_frontmatter_field(existing_text, "published_at") if existing_text else "") or now_stamp()
    date_prefix = pub[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", pub) else datetime.now().strftime("%Y-%m-%d")
    yyyy, mm = date_prefix[:4], date_prefix[5:7]

    note_path = explicit_note
    vault_raw = args.vault or env.get("OBSIDIAN_VAULT")
    if note_path is None and vault_raw:
        vault = Path(vault_raw).expanduser().resolve()
        videos_rel = args.videos_dir or env.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
        videos_root = vault / videos_rel
        ensure_vault_bases(videos_root, platform, author)
        platform_short = "视频号" if platform == "微信视频号" else platform
        note_dir = videos_root / platform / author / yyyy / mm
        note_dir.mkdir(parents=True, exist_ok=True)
        note_path = note_dir / f"{date_prefix}-{platform_short}-{sanitize_filename(title)}.md"

    if not existing_text and note_path and note_path.is_file():
        existing_text = note_path.read_text(encoding="utf-8", errors="ignore")

    meta: dict[str, object] = {
        "url": args.url,
        "external_id": args.external_id,
        "published_at": pub,
        "published_month": f"{yyyy}-{mm}",
        "access": args.access,
        "price_wecoin": 0,
        "category": "",
        "curated_note": "",
        "people": None,
        "interaction_line": "",
    }
    if existing_text:
        meta = merge_skeleton_metadata(existing_text, meta)

    return {
        "media": media,
        "note_path": note_path,
        "title": title,
        "platform": platform,
        "author": author,
        "meta": meta,
    }


def cmd_doctor(args: argparse.Namespace, env: dict[str, str], config_file: Path | None) -> int:
    base_url = args.base_url or env.get("SOIA_OMLX_BASE_URL", DEFAULT_BASE_URL)
    asr_model = args.asr_model or env.get("SOIA_OMLX_ASR_MODEL", DEFAULT_ASR_MODEL)
    llm_model = args.llm_model or env.get("SOIA_OMLX_LLM_MODEL", DEFAULT_LLM_MODEL)
    soiadeck_bin = env.get("SOIA_SOIADECK_BIN", "soiadeck")

    ffmpeg_ok = bool(shutil.which("ffmpeg"))
    ffprobe_ok = bool(shutil.which("ffprobe"))
    soiadeck_ok = bool(shutil.which(soiadeck_bin))
    reachable, models, err = probe_omlx_models(base_url)
    onboarding_steps: list[dict[str, str]] = []
    if not ffmpeg_ok or not ffprobe_ok:
        onboarding_steps.append(
            {
                "step": "install_ffmpeg",
                "summary": "安装 ffmpeg 与 ffprobe（macOS: `brew install ffmpeg`；Ubuntu: `sudo apt install ffmpeg`；Windows: `winget install Gyan.FFmpeg`）",
            }
        )
    if not reachable:
        onboarding_steps.append(
            {
                "step": "start_or_wake_asr_runtime",
                "summary": (
                    "执行 `python3 scripts/media_pipeline.py ensure-omlx --json` 唤醒 SoiaDeck omlx"
                    if soiadeck_ok
                    else "安装 SoiaDeck（Apple Silicon）或配置本地 OpenAI 兼容 STT 服务（如 faster-whisper-server）并设置 SOIA_OMLX_BASE_URL"
                ),
            }
        )
    elif asr_model not in models:
        onboarding_steps.append(
            {
                "step": "install_asr_model",
                "summary": f"拉取本地 ASR 模型：例如 `soiadeck -pl llm market install mlx-community/{asr_model} --source ms --yes`",
            }
        )

    report = {
        "checked_at": now_rfc3339(),
        "config_file_found": bool(config_file),
        "ffmpeg_available": ffmpeg_ok,
        "ffprobe_available": ffprobe_ok,
        "soiadeck_available": soiadeck_ok,
        "omlx": {
            "base_url": base_url,
            "reachable": reachable,
            "models": models,
            "asr_model": asr_model,
            "asr_model_ready": asr_model in models,
            "llm_model": llm_model,
            "llm_model_ready": llm_model in models,
            "error": err,
        },
        "onboarding_steps": onboarding_steps,
        "state_dir": str(resolve_state_dir()),
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "READY" if (report["ffmpeg_available"] and reachable and asr_model in models) else "NEEDS_ATTENTION"
        print(f"[{status}] checked_at={report['checked_at']}")
        print(f"  ffmpeg={report['ffmpeg_available']} ffprobe={report['ffprobe_available']} soiadeck={report['soiadeck_available']}")
        print(f"  omlx={base_url} reachable={reachable} models={models}")
    return 0 if (report["ffmpeg_available"] and report["ffprobe_available"]) else 1


def cmd_ensure_omlx(args: argparse.Namespace, env: dict[str, str]) -> int:
    base_url = args.base_url or env.get("SOIA_OMLX_BASE_URL", DEFAULT_BASE_URL)
    wake_model = args.wake_model or env.get("SOIA_OMLX_WAKE_MODEL", DEFAULT_WAKE_MODEL)
    soiadeck_bin = env.get("SOIA_SOIADECK_BIN", "soiadeck")

    reachable, models, _ = probe_omlx_models(base_url)
    woke = False
    if not reachable:
        if not shutil.which(soiadeck_bin):
            result = {
                "checked_at": now_rfc3339(),
                "ok": False,
                "reason": "omlx_unreachable_and_soiadeck_missing",
                "base_url": base_url,
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1
        subprocess.run([soiadeck_bin, "-pl", "llm", "start", wake_model, "--yes"], check=False)
        woke = True
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            reachable, models, _ = probe_omlx_models(base_url)
            if reachable:
                break
            time.sleep(2.0)

    result = {
        "checked_at": now_rfc3339(),
        "ok": reachable,
        "woke": woke,
        "wake_model": wake_model,
        "base_url": base_url,
        "models": models,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if reachable else 1


def cmd_extract_audio(args: argparse.Namespace) -> int:
    media = Path(args.media).expanduser().resolve()
    if not media.is_file():
        print(json.dumps({"ok": False, "error": f"media_not_found: {media}"}), file=sys.stderr)
        return 1
    audio_out = Path(args.audio_out).expanduser().resolve() if args.audio_out else media.with_suffix(".mp3")
    extract_audio_mp3(media, audio_out, force=args.force)
    duration = probe_duration_seconds(media)
    digest = sha256_file(media)
    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "media_path": str(media),
                "audio_path": str(audio_out),
                "duration_sec": round(duration, 2),
                "duration_min": round(duration / 60.0, 1),
                "media_sha256": digest,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_transcribe(args: argparse.Namespace, env: dict[str, str]) -> int:
    try:
        target = resolve_transcribe_target(args, env)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    media: Path = target["media"]  # type: ignore[assignment]
    if not media.is_file():
        print(json.dumps({"ok": False, "error": f"media_not_found: {media}"}), file=sys.stderr)
        return 1
    title = str(target["title"])
    platform = str(target["platform"])
    author = str(target["author"])
    note_path: Path | None = target["note_path"]  # type: ignore[assignment]
    meta: dict[str, object] = target["meta"]  # type: ignore[assignment]

    base_url = args.base_url or env.get("SOIA_OMLX_BASE_URL", DEFAULT_BASE_URL)
    asr_model = args.asr_model or env.get("SOIA_OMLX_ASR_MODEL", DEFAULT_ASR_MODEL)
    llm_model = args.llm_model or env.get("SOIA_OMLX_LLM_MODEL", DEFAULT_LLM_MODEL)

    reachable, models, err = probe_omlx_models(base_url)
    if not reachable:
        print(json.dumps({"ok": False, "error": "omlx_unreachable", "detail": err}), file=sys.stderr)
        return 2

    audio_path = Path(args.audio_out).expanduser().resolve() if args.audio_out else media.with_suffix(".mp3")
    extract_audio_mp3(media, audio_path)
    duration = probe_duration_seconds(audio_path)
    digest = sha256_file(media)

    state_dir = resolve_state_dir()
    state_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = state_dir / f"asr_{digest[:16]}.jsonl"

    done_chunks: dict[int, dict[str, object]] = {}
    if checkpoint.is_file():
        for line in checkpoint.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            done_chunks[int(row["index"])] = row

    silence_points = detect_silence_points(audio_path)
    chunks = plan_chunks(duration, silence_points, target_sec=args.chunk_sec)

    hw = detect_hardware_profile()
    req_workers = int(getattr(args, "workers", 0) or 0)
    workers = max(1, min(8, req_workers if req_workers > 0 else int(hw["recommended_asr_workers"])))

    started = time.time()
    ckpt_lock = threading.Lock()

    def _process_one_chunk(idx: int, start_sec: float, end_sec: float, tmp_dir: Path) -> None:
        seg_path = tmp_dir / f"chunk_{idx:04d}.mp3"
        seg_cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-to",
            f"{end_sec:.3f}",
            "-i",
            str(audio_path),
            "-c",
            "copy",
            str(seg_path),
        ]
        subprocess.run(seg_cmd, capture_output=True, check=True)
        raw_text = post_audio_chunk(base_url, asr_model, seg_path, language=args.language)
        text, dropped_repeats = sanitize_asr_repetition_loop(raw_text)
        row: dict[str, object] = {
            "index": idx,
            "start": round(start_sec, 2),
            "end": round(end_sec, 2),
            "text": text,
        }
        if dropped_repeats > 0:
            row["collapsed_repeats"] = dropped_repeats
        with ckpt_lock:
            with checkpoint.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            done_chunks[idx] = row

    pending_chunks = [(idx, s, e) for idx, (s, e) in enumerate(chunks) if idx not in done_chunks]
    with tempfile.TemporaryDirectory(prefix="soia-transcribe-") as tmp_str:
        tmp_dir = Path(tmp_str)
        if workers == 1 or len(pending_chunks) <= 1:
            for idx, start_sec, end_sec in pending_chunks:
                _process_one_chunk(idx, start_sec, end_sec, tmp_dir)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(_process_one_chunk, idx, s, e, tmp_dir) for idx, s, e in pending_chunks]
                for fut in concurrent.futures.as_completed(futs):
                    fut.result()

    ordered = [done_chunks[i] for i in sorted(done_chunks)]
    transcript_blocks = [
        f"**[{format_timestamp(float(r['start']))}]** {str(r['text']).strip()}"
        for r in ordered
        if str(r.get("text", "")).strip()
    ]
    transcript_md = "\n\n".join(transcript_blocks)
    elapsed = round(time.time() - started, 1)

    summary = ""
    outline_md = ""
    topics: list[str] = []
    used_llm = ""
    if args.with_local_draft and llm_model in models:
        summary, outline_md, topics = call_local_llm_draft(
            base_url, llm_model, title, author, transcript_md
        )
        used_llm = llm_model

    if note_path is not None:
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_content = render_raw_note(
            title=title,
            platform=platform,
            author=author,
            published_at=str(meta["published_at"]),
            duration_min=duration / 60.0,
            url=str(meta["url"]),
            external_id=str(meta["external_id"]),
            access=str(meta["access"]),
            asr_model=asr_model,
            llm_model=used_llm,
            media_path=media,
            audio_path=audio_path,
            media_sha256=digest,
            summary=summary,
            outline_md=outline_md,
            transcript_md=transcript_md,
            topics=topics,
            price_wecoin=int(meta["price_wecoin"]),
            category=str(meta["category"]),
            published_month=str(meta["published_month"]),
            curated_note=str(meta["curated_note"]),
            people=meta["people"] if isinstance(meta["people"], list) else None,
            interaction_line=str(meta.get("interaction_line", "")),
        )
        note_path.write_text(note_content, encoding="utf-8")

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "chunks": len(ordered),
                "chars": sum(len(str(r.get("text", ""))) for r in ordered),
                "asr_repetition_collapsed": sum(int(r.get("collapsed_repeats", 0) or 0) for r in ordered),
                "elapsed_sec": elapsed,
                "duration_min": round(duration / 60.0, 1),
                "media_sha256": digest,
                "audio_path": str(audio_path),
                "checkpoint_path": str(checkpoint),
                "note_path": str(note_path) if note_path else "",
                "local_llm_used": used_llm,
                "next_step": "Run online strong-model audit & illustrated editorial curation per references/editorial-curation.md",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


CURATED_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("process_meta_asr_model", re.compile(r"(?i)(?:本地\s*ASR|Qwen3-ASR|Qwen4|线上(?:强)?模型|本地模型|本地\s*35B|终审校勘|转写引擎|加工链路|视觉制图|同音错词)")),
    ("filler_intro", re.compile(r"本文整理自.{0,30}(?:晚间|上午|下午)?\s*\d+(?:\.\d+)?\s*分钟(?:直播)?实录")),
    ("timestamp_clutter", re.compile(r"(?:直播开篇|按主播在|在\s*`?\[\d{2}:\d{2}|`?\[(?:\d{2}:)?\d{2}:\d{2}\s*[–—-]\s*(?:\d{2}:)?\d{2}:\d{2}\]`?)")),
    ("verbal_filler_meta", re.compile(r"(?:用相当长的篇幅|口述口径整理|纠正本地|已修正.{0,12}错词)")),
    ("cjk_quote_bold_break", re.compile(r"[\u4e00-\u9fff]\*\*[“「『【]|[”」』】]\*\*[\u4e00-\u9fff]")),
)


def strip_frontmatter_for_lint(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[end + 5 :]
    return text


def lint_curated_document(note_text: str, html_texts: list[tuple[str, str]] | None = None) -> dict[str, object]:
    """Check a curated note: hard-block real defects, emit non-blocking warnings for optional style guidance."""
    body = strip_frontmatter_for_lint(note_text)
    violations: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []

    for line_no, line in enumerate(body.splitlines(), start=1):
        for rule_id, pattern in CURATED_FORBIDDEN_PATTERNS:
            match = pattern.search(line)
            if match:
                violations.append(
                    {
                        "source": "note",
                        "line": line_no,
                        "rule": rule_id,
                        "matched": match.group(0),
                    }
                )

    has_mindmap = bool(re.search(r"!\[[^\]]*(?:思维导图|脑图|mind\s*map)[^\]]*\]\([^)]+\)", body, re.IGNORECASE))
    if not has_mindmap:
        warnings.append(
            {
                "source": "note",
                "line": 0,
                "rule": "recommend_mindmap_image",
                "matched": "long curated articles benefit from a top mind map image (optional for short pieces)",
            }
        )

    img_line_re = re.compile(r"^!\[[^\]]*\]\([^)]+\)\s*$")
    non_empty = [(idx, ln.strip()) for idx, ln in enumerate(body.splitlines(), start=1) if ln.strip()]
    for pos, (line_no, text_ln) in enumerate(non_empty):
        if not img_line_re.match(text_ln):
            continue
        if pos + 1 < len(non_empty):
            next_no, next_ln = non_empty[pos + 1]
            if img_line_re.match(next_ln):
                warnings.append(
                    {
                        "source": "note",
                        "line": next_no,
                        "rule": "consecutive_images_without_text",
                        "matched": next_ln,
                    }
                )
            elif next_ln == "---" or next_ln.startswith("## "):
                if "思维导图" not in text_ln and "全景图" not in text_ln:
                    violations.append(
                        {
                            "source": "note",
                            "line": line_no,
                            "rule": "image_stranded_before_next_section",
                            "matched": text_ln,
                        }
                    )

    my_take_match = re.search(r"^##\s+我的看法\s*$\n([\s\S]*?)(?=^##\s+|\Z)", body, re.MULTILINE)
    if not my_take_match:
        violations.append(
            {
                "source": "note",
                "line": 0,
                "rule": "missing_my_opinion_section",
                "matched": "## 我的看法 section missing",
            }
        )
    elif my_take_match.group(1).strip():
        violations.append(
            {
                "source": "note",
                "line": 0,
                "rule": "non_empty_my_opinion",
                "matched": "## 我的看法 must remain empty for the user",
            }
        )

    for html_name, html_text in html_texts or []:
        for line_no, line in enumerate(html_text.splitlines(), start=1):
            for rule_id, pattern in CURATED_FORBIDDEN_PATTERNS:
                match = pattern.search(line)
                if match:
                    violations.append(
                        {
                            "source": html_name,
                            "line": line_no,
                            "rule": rule_id,
                            "matched": match.group(0),
                        }
                    )

    return {
        "checked_at": now_rfc3339(),
        "ok": len(violations) == 0,
        "has_mindmap": has_mindmap,
        "violation_count": len(violations),
        "violations": violations,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


VOICEOVER_MAX_SPEAKER_MENTIONS = 3
VOICEOVER_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("markdown_bold_or_highlight", re.compile(r"\*\*|==")),
    ("markdown_table_pipe", re.compile(r"\|")),
    ("arrow_symbol", re.compile(r"[→←⇒⇐]")),
    ("timestamp_token", re.compile(r"\[(?:\d{2}:)?\d{2}:\d{2}\]")),
    ("wikilink_syntax", re.compile(r"\[\[|\]\]")),
    ("raw_url", re.compile(r"https?://\S+")),
    ("process_meta_asr_model", CURATED_FORBIDDEN_PATTERNS[0][1]),
)


def extract_voiceover_spoken_body(note_text: str) -> tuple[str, int]:
    """Extract spoken prose under the top-level `## 配音正文` heading (ignoring callout references)."""
    body = strip_frontmatter_for_lint(note_text)
    heading_match = re.search(r"^##\s+配音正文\s*$", body, re.MULTILINE)
    if not heading_match:
        return "", 0
    start_line = body[: heading_match.end()].count("\n") + 1
    after = body[heading_match.end() :]
    tail_match = re.search(r"^##\s+(?:关联|我的看法)\s*$", after, re.MULTILINE)
    section = after[: tail_match.start()] if tail_match else after
    return section, start_line


def measure_voiceover_cjk(section: str) -> tuple[int, float, float]:
    spoken_lines = [
        ln for ln in section.splitlines() if ln.strip() and not ln.strip().startswith("#") and ln.strip() != "---"
    ]
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", "\n".join(spoken_lines)))
    return cjk_count, round(cjk_count / 240.0, 1), round(cjk_count / 220.0, 1)


def sync_voiceover_char_count(note_text: str) -> tuple[str, int, float, float]:
    section, _ = extract_voiceover_spoken_body(note_text)
    cjk, lo, hi = measure_voiceover_cjk(section)
    updated = note_text.replace("__CHAR_COUNT__", f"{cjk:,}").replace("__MIN_RANGE__", f"{lo:.1f}–{hi:.1f}")
    updated = re.sub(
        r"正文实测\s*\*\*[0-9,]+\s*汉字\*\*；按\s*220[–-]240\s*字/分钟测算成片约\s*\*\*[0-9.]+[–-][0-9.]+\s*分钟\*\*",
        f"正文实测 **{cjk:,} 汉字**；按 220–240 字/分钟测算成片约 **{lo:.1f}–{hi:.1f} 分钟**",
        updated,
        count=1,
    )
    return updated, cjk, lo, hi


def lint_voiceover_document(
    note_text: str,
    *,
    min_acts: int = 0,
    min_chars: int = 0,
) -> dict[str, object]:
    """Validate pure spoken-prose voiceover script, modular acts, and exact CJK character count."""
    violations: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []

    tags = extract_frontmatter_list(note_text, "tags")
    if "视频配音稿" not in tags:
        violations.append({"source": "frontmatter", "line": 0, "rule": "missing_voiceover_tag", "matched": "tags missing 视频配音稿"})
    if not extract_frontmatter_field(note_text, "source_note"):
        warnings.append({"source": "frontmatter", "line": 0, "rule": "missing_source_note_link", "matched": "source_note empty"})
    if not extract_frontmatter_field(note_text, "curated_note"):
        warnings.append({"source": "frontmatter", "line": 0, "rule": "missing_curated_note_link", "matched": "curated_note empty"})

    section, start_line = extract_voiceover_spoken_body(note_text)
    if not section.strip():
        violations.append({"source": "note", "line": 0, "rule": "missing_voiceover_body", "matched": "## 配音正文 section missing or empty"})
        return {
            "checked_at": now_rfc3339(),
            "ok": False,
            "cjk_chars": 0,
            "act_count": 0,
            "estimated_min_range": "0.0–0.0",
            "violation_count": len(violations),
            "violations": violations,
            "warning_count": len(warnings),
            "warnings": warnings,
        }

    act_headings = re.findall(r"^###\s+第[一二三四五六七八九十\d]+幕[：:\s].+$", section, re.MULTILINE)
    act_count = len(act_headings)

    for offset, line in enumerate(section.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        for rule_id, pattern in VOICEOVER_FORBIDDEN_PATTERNS:
            match = pattern.search(line)
            if match:
                violations.append(
                    {
                        "source": "note",
                        "line": start_line + offset,
                        "rule": rule_id,
                        "matched": match.group(0),
                    }
                )

    cjk, lo, hi = measure_voiceover_cjk(section)
    # Default voice is the speaker's own first person; repeated "<speaker>说/认为" turns it into a news recap.
    pov = extract_frontmatter_field(note_text, "voiceover_pov")
    if "旁白" not in pov:
        for person in extract_frontmatter_list(note_text, "people"):
            name = person.strip().strip('"').strip("'").strip("[]").split("|", 1)[0].strip()
            if len(name) < 2:
                continue
            mentions = section.count(name)
            if mentions > VOICEOVER_MAX_SPEAKER_MENTIONS:
                warnings.append(
                    {
                        "source": "note",
                        "line": 0,
                        "rule": "voiceover_third_person_narration",
                        "matched": f"{name} x{mentions} (> {VOICEOVER_MAX_SPEAKER_MENTIONS}); rewrite in the speaker's first person or set voiceover_pov: 旁白解说",
                    }
                )
    stated_match = re.search(r"正文实测\s*\*\*([0-9,]+)\s*汉字\*\*", note_text)
    stated_chars = int(stated_match.group(1).replace(",", "")) if stated_match else -1
    if stated_chars != cjk:
        violations.append(
            {
                "source": "note",
                "line": 0,
                "rule": "voiceover_char_count_mismatch",
                "matched": f"stated={stated_chars}, actual={cjk}",
            }
        )
    if min_acts > 0 and act_count < min_acts:
        violations.append(
            {
                "source": "note",
                "line": 0,
                "rule": "voiceover_insufficient_acts",
                "matched": f"acts={act_count} < min_acts={min_acts}",
            }
        )
    elif act_count == 0 and cjk >= 1500:
        warnings.append(
            {
                "source": "note",
                "line": 0,
                "rule": "voiceover_missing_modular_acts",
                "matched": "recommended ### 第一幕..第N幕 modular headings for Plan B voiceover",
            }
        )
    if min_chars > 0 and cjk < min_chars:
        violations.append(
            {
                "source": "note",
                "line": 0,
                "rule": "voiceover_too_short",
                "matched": f"cjk_chars={cjk} < min_chars={min_chars}",
            }
        )

    return {
        "checked_at": now_rfc3339(),
        "ok": len(violations) == 0,
        "cjk_chars": cjk,
        "stated_cjk_chars": stated_chars,
        "act_count": act_count,
        "estimated_min_range": f"{lo:.1f}–{hi:.1f}",
        "violation_count": len(violations),
        "violations": violations,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


CLEANED_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("raw_timestamp", re.compile(r"\*\*\[\d{2}:\d{2}(?::\d{2})?\]\*\*|\[\d{2}:\d{2}(?::\d{2})?\]")),
    ("live_chat_spam", re.compile(r"(?:点个[一二三四]|点[一两三五]?百个赞|点一千个赞|点亮粉丝灯牌|扣个?[一二12])")),
    ("process_meta_asr_model", CURATED_FORBIDDEN_PATTERNS[0][1]),
)


def lint_cleaned_document(note_text: str, raw_note_text: str = "", *, min_ratio: float = 0.25) -> dict[str, object]:
    """Validate 1:1 cleaned transcript purity, empty personal-view section, and optional retention ratio."""
    violations: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []

    tags = extract_frontmatter_list(note_text, "tags")
    if "视频去水复刻" not in tags:
        violations.append({"source": "frontmatter", "line": 0, "rule": "missing_cleaned_tag", "matched": "tags missing 视频去水复刻"})

    body = strip_frontmatter_for_lint(note_text)
    # Strip top callout and trailing sections when measuring cleaned body content
    body_main = body
    tail_m = re.search(r"^##\s+(?:我的看法|关联)\s*$", body_main, re.MULTILINE)
    if tail_m:
        body_main = body_main[: tail_m.start()]
    content_lines = [
        ln
        for ln in body_main.splitlines()
        if ln.strip() and not ln.strip().startswith(">") and not ln.strip().startswith("#") and ln.strip() != "---"
    ]
    cleaned_cjk = len(re.findall(r"[\u4e00-\u9fff]", "\n".join(content_lines)))

    for lineno, line in enumerate(body_main.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(">") or stripped.startswith("#"):
            continue
        for rule_id, pattern in CLEANED_FORBIDDEN_PATTERNS:
            m = pattern.search(line)
            if m:
                violations.append({"source": "note", "line": lineno, "rule": rule_id, "matched": m.group(0)})

    # Ensure `## 我的看法` stays empty
    op_match = re.search(r"^##\s+我的看法\s*\n(.*?)(?=^##\s+|\Z)", body, re.MULTILINE | re.DOTALL)
    if op_match and op_match.group(1).strip():
        violations.append({"source": "note", "line": 0, "rule": "non_empty_personal_view", "matched": op_match.group(1).strip()[:40]})

    raw_cjk = 0
    retention_ratio = 0.0
    if raw_note_text:
        raw_section = raw_note_text.split("## 原始逐字稿", 1)[1] if "## 原始逐字稿" in raw_note_text else raw_note_text
        raw_section = raw_section.split("## 我的看法", 1)[0]
        raw_section = re.sub(r"\*\*\[\d{2}:\d{2}(?::\d{2})?\]\*\*", "", raw_section)
        raw_cjk = len(re.findall(r"[\u4e00-\u9fff]", raw_section))
        if raw_cjk > 0:
            retention_ratio = round(cleaned_cjk / raw_cjk, 3)
            if retention_ratio < min_ratio:
                violations.append(
                    {
                        "source": "note",
                        "line": 0,
                        "rule": "cleaned_over_compressed",
                        "matched": f"ratio={retention_ratio:.1%} < min_ratio={min_ratio:.1%}",
                    }
                )
            elif retention_ratio < 0.38:
                warnings.append(
                    {
                        "source": "note",
                        "line": 0,
                        "rule": "cleaned_low_retention_ratio",
                        "matched": f"ratio={retention_ratio:.1%} (recommended 45%-65%)",
                    }
                )

    return {
        "checked_at": now_rfc3339(),
        "ok": len(violations) == 0,
        "cleaned_cjk_chars": cleaned_cjk,
        "raw_cjk_chars": raw_cjk,
        "retention_ratio": retention_ratio,
        "violation_count": len(violations),
        "violations": violations,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


def cmd_lint_voiceover(args: argparse.Namespace) -> int:
    note_path = Path(args.note).expanduser().resolve()
    if not note_path.is_file():
        print(json.dumps({"ok": False, "error": f"note_not_found: {note_path}"}), file=sys.stderr)
        return 1
    text = note_path.read_text(encoding="utf-8")
    fixed_count = False
    if args.fix_count:
        updated, _cjk, _lo, _hi = sync_voiceover_char_count(text)
        if updated != text:
            note_path.write_text(updated, encoding="utf-8")
            text = updated
            fixed_count = True
    result = lint_voiceover_document(text, min_acts=int(args.min_acts), min_chars=int(args.min_chars))
    result["note"] = str(note_path)
    result["fixed_count"] = fixed_count
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def cmd_lint_cleaned(args: argparse.Namespace) -> int:
    note_path = Path(args.note).expanduser().resolve()
    if not note_path.is_file():
        print(json.dumps({"ok": False, "error": f"note_not_found: {note_path}"}), file=sys.stderr)
        return 1
    raw_text = ""
    if args.source_raw:
        raw_path = Path(args.source_raw).expanduser().resolve()
        if raw_path.is_file():
            raw_text = raw_path.read_text(encoding="utf-8")
    result = lint_cleaned_document(note_path.read_text(encoding="utf-8"), raw_text, min_ratio=float(args.min_ratio))
    result["note"] = str(note_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def cmd_lint_curated(args: argparse.Namespace) -> int:
    note_path = Path(args.note).expanduser().resolve()
    if not note_path.is_file():
        print(json.dumps({"ok": False, "error": f"note_not_found: {note_path}"}), file=sys.stderr)
        return 1
    html_texts: list[tuple[str, str]] = []
    if args.html_dir:
        hdir = Path(args.html_dir).expanduser().resolve()
        if hdir.is_dir():
            for hfile in sorted(hdir.glob("*.html")):
                html_texts.append((hfile.name, hfile.read_text(encoding="utf-8", errors="ignore")))
    result = lint_curated_document(note_path.read_text(encoding="utf-8"), html_texts)
    result["note"] = str(note_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def cmd_archive(args: argparse.Namespace) -> int:
    note_path = Path(args.note).expanduser().resolve()
    if not note_path.is_file():
        print(json.dumps({"ok": False, "error": f"note_not_found: {note_path}"}), file=sys.stderr)
        return 1
    note_text = note_path.read_text(encoding="utf-8")
    media_str = args.media or extract_frontmatter_field(note_text, "media_local_path")
    audio_str = extract_frontmatter_field(note_text, "audio_local_path")
    recorded_sha = extract_frontmatter_field(note_text, "media_sha256")
    if not media_str:
        print(json.dumps({"ok": False, "error": "missing_media_local_path"}), file=sys.stderr)
        return 1

    media_src = Path(media_str).expanduser().resolve()
    if not media_src.is_file():
        print(json.dumps({"ok": False, "error": f"source_media_missing: {media_src}"}), file=sys.stderr)
        return 1

    target_dir = Path(args.archive_to).expanduser().resolve()
    src_sha = sha256_file(media_src)
    if recorded_sha and recorded_sha != src_sha:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "source_sha256_mismatch",
                    "recorded": recorded_sha,
                    "actual": src_sha,
                }
            ),
            file=sys.stderr,
        )
        return 1

    audio_src = Path(audio_str).expanduser().resolve() if audio_str else media_src.with_suffix(".mp3")
    files_to_copy: list[tuple[Path, Path]] = [(media_src, target_dir / media_src.name)]
    if audio_src.is_file() and audio_src != media_src:
        files_to_copy.append((audio_src, target_dir / audio_src.name))

    if args.dry_run:
        print(
            json.dumps(
                {
                    "checked_at": now_rfc3339(),
                    "ok": True,
                    "dry_run": True,
                    "note": str(note_path),
                    "source_sha256": src_sha,
                    "planned_copies": [{"src": str(s), "dst": str(d)} for s, d in files_to_copy],
                    "delete_local": bool(args.delete_local),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    copied: list[dict[str, str]] = []
    for src, dst in files_to_copy:
        expected = sha256_file(src)
        tmp_dst = dst.with_name(dst.name + ".copying")
        shutil.copy2(src, tmp_dst)
        actual = sha256_file(tmp_dst)
        if actual != expected:
            tmp_dst.unlink(missing_ok=True)
            print(json.dumps({"ok": False, "error": "copy_sha256_mismatch", "file": src.name}), file=sys.stderr)
            return 1
        tmp_dst.replace(dst)
        copied.append({"src": str(src), "dst": str(dst), "sha256": actual})

    archived_media_path = str(target_dir / media_src.name)
    updated_text = update_frontmatter_field(note_text, "archive_storage_path", archived_media_path)
    updated_text = updated_text.replace(
        "> - 共享磁盘归档：待转储（`archive_storage_path`）",
        f"> - 共享磁盘归档：`{archived_media_path}`",
    )
    tmp_note = note_path.with_suffix(note_path.suffix + ".tmp")
    tmp_note.write_text(updated_text, encoding="utf-8")
    tmp_note.replace(note_path)

    deleted_local: list[str] = []
    if args.delete_local:
        for src, _ in files_to_copy:
            src.unlink()
            deleted_local.append(str(src))

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "dry_run": False,
                "note": str(note_path),
                "archive_storage_path": archived_media_path,
                "copied": copied,
                "deleted_local": deleted_local,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local media ASR, vault note writer, and NAS archiver.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check ffmpeg, ffprobe, SoiaDeck, and local omlx models.")
    p_doc.add_argument("--base-url", default="")
    p_doc.add_argument("--asr-model", default="")
    p_doc.add_argument("--llm-model", default="")
    p_doc.add_argument("--json", action="store_true")

    p_wake = sub.add_parser("ensure-omlx", help="Ensure local omlx endpoint is up; wake via SoiaDeck if idle.")
    p_wake.add_argument("--base-url", default="")
    p_wake.add_argument("--wake-model", default="")
    p_wake.add_argument("--timeout", type=int, default=90)
    p_wake.add_argument("--json", action="store_true")

    p_ext = sub.add_parser("extract-audio", help="Extract 16kHz mono MP3 and compute SHA-256.")
    p_ext.add_argument("--media", required=True)
    p_ext.add_argument("--audio-out", default="")
    p_ext.add_argument("--force", action="store_true")

    p_tr = sub.add_parser("transcribe", help="Silence-aware chunked ASR and vault note intake.")
    p_tr.add_argument("--note", default="", help="Existing skeleton note path (auto-reads media_local_path & metadata and updates in place).")
    p_tr.add_argument("--media", default="", help="Local media path (optional when --note contains media_local_path).")
    p_tr.add_argument("--audio-out", default="")
    p_tr.add_argument("--title", default="")
    p_tr.add_argument("--platform", default="")
    p_tr.add_argument("--author", default="")
    p_tr.add_argument("--published-at", default="")
    p_tr.add_argument("--url", default="")
    p_tr.add_argument("--external-id", default="")
    p_tr.add_argument("--access", default="免费")
    p_tr.add_argument("--language", default="zh")
    p_tr.add_argument("--chunk-sec", type=float, default=60.0)
    p_tr.add_argument("--workers", type=int, default=0, help="Concurrent ASR chunk workers (0 = auto by hardware, default 2 on >=24GB/8-core).")
    p_tr.add_argument("--base-url", default="")
    p_tr.add_argument("--asr-model", default="")
    p_tr.add_argument("--llm-model", default="")
    p_tr.add_argument("--with-local-draft", action="store_true")
    p_tr.add_argument("--vault", default="")
    p_tr.add_argument("--videos-dir", default="")

    p_lint = sub.add_parser("lint-curated", help="Check curated note for zero meta-chatter, mindmap, and empty opinion section.")
    p_lint.add_argument("--note", required=True)
    p_lint.add_argument("--html-dir", default="")
    p_lint.add_argument("--json", action="store_true")

    p_lvo = sub.add_parser("lint-voiceover", help="Validate spoken-prose voiceover script purity, modular acts, and exact CJK char count.")
    p_lvo.add_argument("--note", required=True)
    p_lvo.add_argument("--fix-count", action="store_true", help="Auto-update measured CJK char count and duration range in tip callout.")
    p_lvo.add_argument("--min-acts", type=int, default=0, help="Require at least N modular act headings (e.g. 3 for Plan B long-form voiceover).")
    p_lvo.add_argument("--min-chars", type=int, default=0, help="Require at least N CJK characters in spoken body.")
    p_lvo.add_argument("--json", action="store_true")

    p_lcl = sub.add_parser("lint-cleaned", help="Validate 1:1 cleaned transcript purity, empty opinion section, and retention ratio.")
    p_lcl.add_argument("--note", required=True)
    p_lcl.add_argument("--source-raw", default="", help="Optional original raw transcript path to verify retention ratio.")
    p_lcl.add_argument("--min-ratio", type=float, default=0.25, help="Minimum cleaned/raw CJK retention ratio when --source-raw is passed.")
    p_lcl.add_argument("--json", action="store_true")

    p_arc = sub.add_parser("archive", help="Copy verified MP4+MP3 to NAS/shared disk and backfill note.")
    p_arc.add_argument("--note", required=True)
    p_arc.add_argument("--archive-to", required=True)
    p_arc.add_argument("--media", default="")
    p_arc.add_argument("--dry-run", action="store_true")
    p_arc.add_argument("--delete-local", action="store_true")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    env, config_file = load_effective_env()

    if args.command == "doctor":
        return cmd_doctor(args, env, config_file)
    if args.command == "ensure-omlx":
        return cmd_ensure_omlx(args, env)
    if args.command == "extract-audio":
        return cmd_extract_audio(args)
    if args.command == "transcribe":
        return cmd_transcribe(args, env)
    if args.command == "lint-curated":
        return cmd_lint_curated(args)
    if args.command == "lint-voiceover":
        return cmd_lint_voiceover(args)
    if args.command == "lint-cleaned":
        return cmd_lint_cleaned(args)
    if args.command == "archive":
        return cmd_archive(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
