#!/usr/bin/env python3
"""Cross-agent service manager, catalog sync, and download ingester for WeChat Channels.

Subcommands:
  - doctor: inspect en0_direct_proxy (2024), wx_video_download (2022/2023), WeChat MCP,
            local omlx (21005), and active .mp4/.part downloads in one structured JSON report.
  - start: idempotently launch en0_direct_proxy + wx_video_download and persist PIDs to state dir.
  - stop: strictly verify recorded PIDs + command lines before sending SIGTERM.
  - sync-catalog: sync creator live replays/feeds via local MCP (or JSON fixture) into vault
                  skeleton notes, album overview, and clickable Bases (stripping signed URLs).
  - ingest-downloads: validate MP4 ftyp header, skip in-progress .part files, normalize completed
                      WeChat UI downloads into creator folders, and update matching vault notes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

SKILL_NAME = "soia-pkm-clip-wechat-channels"
CONFIG_ENV_KEYS = (
    "SOIA_PKM_CLIP_WECHAT_CHANNELS_CONFIG_FILE",
    "SOIA_PKM_CLIP_WECHAT_CHANNELS_ENV_FILE",
)
PLATFORM_NAME = "微信视频号"
DEFAULT_MCP_URL = "http://127.0.0.1:2022/mcp"
DEFAULT_OMLX_URL = "http://127.0.0.1:21005/v1"
DEFAULT_VIDEOS_DIR = "Videos"
# Paid replay this account already bought, but WeChat only plays it on the phone app.
STATUS_PURCHASED_PHONE = "已购待录音"
FOUR_PIECE_SUBDIRS = ("10_去水复刻", "20_配音稿", "30_深度整理", "深度整理")
SENSITIVE_QUERY_KEYS = ("encfilekey", "token", "sign", "auth", "cookie", "key", "ticket")


def now_rfc3339() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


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


def default_wx_home(env: dict[str, str]) -> Path:
    raw = env.get("WX_CHANNELS_HOME")
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".local" / "share" / "wx_channels_download"


def default_download_dir(env: dict[str, str]) -> Path:
    raw = env.get("WX_CHANNELS_DOWNLOAD_DIR")
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "Downloads" / SKILL_NAME


def sanitize_filename(name: str, max_len: int = 80) -> str:
    # Strip #hashtag markers and wikilink special chars ([ ] ^) so Obsidian links never treat #tag as a heading anchor.
    cleaned = re.sub(r"#[^\s#]+", " ", name)
    cleaned = re.sub(r'[\\/:*?"<>|#\[\]\^\r\n\t]+', " ", cleaned).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:max_len].rstrip(" .")) or "untitled"


def sanitize_share_url(url: str) -> str:
    """Keep only clean public share URLs; strip any URL containing signed CDN parameters."""
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    query_lower = parsed.query.lower()
    if any(marker in query_lower for marker in SENSITIVE_QUERY_KEYS):
        return ""
    if "finder.video.qq.com" in parsed.netloc.lower():
        return ""
    if parsed.query:
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    return url.strip()


def tcp_port_open(port: int, host: str = "127.0.0.1", timeout: float = 1.0) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def probe_omlx(base_url: str, timeout: float = 3.0) -> dict[str, object]:
    url = base_url.rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        models = [str(m.get("id")) for m in payload.get("data", []) if isinstance(m, dict) and m.get("id")]
        return {"reachable": True, "base_url": base_url, "models": models}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "base_url": base_url, "models": [], "error": str(exc)}


def call_mcp_tool(mcp_url: str, tool_name: str, arguments: dict[str, object], timeout: float = 15.0) -> dict[str, object]:
    payload = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        mcp_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
    if "data:" in raw and not raw.lstrip().startswith("{"):
        data_lines = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
        parsed = json.loads(data_lines[-1])
    else:
        parsed = json.loads(raw)
    if "error" in parsed:
        raise RuntimeError(f"MCP error: {parsed['error']}")
    result = parsed.get("result", {})
    content = result.get("content", [])
    if content and isinstance(content, list) and isinstance(content[0], dict):
        text = content[0].get("text", "")
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"raw_text": text}
    return result if isinstance(result, dict) else {"result": result}


def process_command_line(pid: int) -> str:
    if pid <= 0:
        return ""
    if sys.platform.startswith("win"):
        return ""
    proc = subprocess.run(
        ["ps", "-p", str(pid), "-o", "command="],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def state_file_path() -> Path:
    return resolve_state_dir() / "services.json"


def load_service_state() -> dict[str, dict[str, object]]:
    path = state_file_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_service_state(state: dict[str, dict[str, object]]) -> Path:
    path = state_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not sys.platform.startswith("win"):
        try:
            os.chmod(path.parent, 0o700)
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path


def has_valid_mp4_ftyp(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            head = handle.read(32)
        return len(head) >= 12 and b"ftyp" in head[:16]
    except OSError:
        return False


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
            "  note.category:",
            "    displayName: 分类",
            "  note.published_month:",
            "    displayName: 年月",
            "  note.access:",
            "    displayName: 权限",
            "  note.price_wecoin:",
            "    displayName: 微信豆",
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
            "    name: 精修与待办",
            "    filters:",
            "      or:",
            '        - transcribe_status == "已精修"',
            '        - transcribe_status == "已转写"',
            '        - transcribe_status == "待转写"',
            f'        - transcribe_status == "{STATUS_PURCHASED_PHONE}"',
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - cleaned_transcript",
            "      - voiceover_script",
            "      - category",
            "      - transcribe_status",
            "      - duration_min",
            "      - published_at",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 按分类分组",
            "    groupBy:",
            "      property: category",
            "      direction: ASC",
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - transcribe_status",
            "      - access",
            "      - duration_min",
            "      - published_at",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 按年月分组",
            "    groupBy:",
            "      property: published_month",
            "      direction: DESC",
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - cleaned_transcript",
            "      - voiceover_script",
            "      - category",
            "      - transcribe_status",
            "      - duration_min",
            "      - published_at",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 已精修图文",
            "    filters:",
            "      and:",
            '        - transcribe_status == "已精修"',
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - cleaned_transcript",
            "      - voiceover_script",
            "      - category",
            "      - duration_min",
            "      - published_at",
            "      - topics",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 已下载待转写",
            "    filters:",
            "      and:",
            '        - transcribe_status == "待转写"',
            "    order:",
            "      - file.name",
            "      - category",
            "      - access",
            "      - duration_min",
            "      - published_at",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 收费粉丝专享",
            "    filters:",
            "      and:",
            '        - access == "收费专享"',
            "    order:",
            "      - file.name",
            "      - category",
            "      - price_wecoin",
            "      - transcribe_status",
            "      - published_at",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "  - type: table",
            "    name: 全部回放",
            "    order:",
            "      - file.name",
            "      - curated_note",
            "      - category",
            "      - access",
            "      - transcribe_status",
            "      - duration_min",
            "      - published_at",
            "    sort:",
            "      - property: published_at",
            "        direction: DESC",
            "",
        ]
    )


def ensure_creator_bases(videos_root: Path, author: str, username: str = "", *, refresh_base: bool = False) -> Path:
    videos_root.mkdir(parents=True, exist_ok=True)
    creator_dir = videos_root / PLATFORM_NAME / author
    creator_dir.mkdir(parents=True, exist_ok=True)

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
                    "  note.category:",
                    "    displayName: 分类",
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
                    "      - category",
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
    if refresh_base or not creator_base.exists():
        creator_base.write_text(render_creator_base_yaml(author), encoding="utf-8")

    overview = creator_dir / "00_专辑总览.md"
    if not overview.exists():
        overview.write_text(
            "\n".join(
                [
                    "---",
                    "tags: [视频专辑, 资料库导航]",
                    f"title: {author} · 视频号专辑总览",
                    f"platform: {PLATFORM_NAME}",
                    f"author: {author}",
                    f'account_id: "{username}"',
                    f"updated: {datetime.now().strftime('%Y-%m-%d')}",
                    "---",
                    "",
                    f"# {author} · 视频号专辑",
                    "",
                    "## 动态数据库视图",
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
    return creator_dir


def upgrade_purchased_note(creator_dir: Path, external_id: str, price: int) -> bool:
    """Flip an existing 待解锁 skeleton to 已购待录音 once the catalog reports isPurchased for this account.

    Only metadata is touched; the paid stream itself is never fetched here (phone-only replays are
    captured by the user's own playback recording, see references/paid-and-safety-policy.md).
    """
    for md in creator_dir.rglob("*.md"):
        if any(part in FOUR_PIECE_SUBDIRS for part in md.parts):
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'^external_id:\s*"?([^"\n]+)"?', text, re.MULTILINE)
        if not m or m.group(1).strip() != external_id:
            continue
        if not re.search(r"^transcribe_status:\s*待解锁\s*$", text, re.MULTILINE):
            return False
        new_text = update_note_plain_field(text, "transcribe_status", STATUS_PURCHASED_PHONE)
        if price > 0:
            new_text = update_note_plain_field(new_text, "price_wecoin", str(price))
        md.write_text(new_text, encoding="utf-8")
        return True
    return False


def find_existing_external_ids(creator_dir: Path) -> set[str]:
    found: set[str] = set()
    for md in creator_dir.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r'^external_id:\s*"?([^"\n]+)"?', text, re.MULTILINE)
        if match:
            found.add(match.group(1).strip())
    return found


def extract_mcp_page(resp: object) -> tuple[list[dict[str, object]], str, bool]:
    """Extract item list, next_marker, and continue flag from either flat or nested WeChat MCP payloads."""
    if isinstance(resp, list):
        return [x for x in resp if isinstance(x, dict)], "", False
    if not isinstance(resp, dict):
        return [], "", False
    data = resp.get("data") if isinstance(resp.get("data"), dict) else resp
    items_raw = data.get("object") or data.get("list") or data.get("items") or resp.get("list") or resp.get("items") or []
    items = [x for x in items_raw if isinstance(x, dict)] if isinstance(items_raw, list) else []
    next_marker = str(data.get("lastBuffer") or data.get("next_marker") or resp.get("next_marker") or "").strip()
    cont = bool(int(data.get("continueFlag") or resp.get("continueFlag") or 0)) if next_marker else False
    return items, next_marker, cont


def normalize_catalog_item(raw: dict[str, object], default_kind: str) -> dict[str, object]:
    obj_desc = raw.get("objectDesc") if isinstance(raw.get("objectDesc"), dict) else {}
    live_info = raw.get("liveInfo") if isinstance(raw.get("liveInfo"), dict) else {}
    charge_info: dict[str, object] = {}
    # Real live-replay payloads carry pricing in liveInfo.purchaseInfo; older/other shapes use chargeInfo.
    for key in ("chargeInfo", "purchaseInfo"):
        part = live_info.get(key)
        if isinstance(part, dict):
            charge_info.update({k: v for k, v in part.items() if v not in (None, "", 0, False) or k not in charge_info})
    media_list = obj_desc.get("media") if isinstance(obj_desc.get("media"), list) else []
    first_media = media_list[0] if media_list and isinstance(media_list[0], dict) else {}

    item_id = str(raw.get("id") or raw.get("oid") or raw.get("objectId") or "").strip()
    raw_title = (
        raw.get("title")
        or raw.get("description")
        or obj_desc.get("description")
        or live_info.get("description")
        or ""
    )
    title = re.sub(r"\s+", " ", str(raw_title)).strip() or f"未命名-{item_id[-6:]}"

    price = int(
        raw.get("price_wecoin")
        or raw.get("wecoinAmount")
        or raw.get("price")
        or charge_info.get("wecoinAmount")
        or charge_info.get("unitPriceInWecoin")
        or 0
    )
    charge_flag = bool(charge_info.get("chargeFlag") or charge_info.get("isCharged") or raw.get("chargeFlag"))
    access = str(raw.get("access") or ("收费专享" if (price > 0 or charge_flag) else "免费"))
    is_paid = access == "收费专享" or price > 0 or charge_flag
    purchased = bool(is_paid and charge_info.get("isPurchased"))

    published = str(raw.get("published_at") or "").strip()
    ts_raw = raw.get("createTime") or raw.get("createtime")
    if not published and ts_raw:
        try:
            published = datetime.fromtimestamp(int(ts_raw)).strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError, OSError):
            published = now_stamp()
    if not published:
        published = now_stamp()
    published_month = published[:7] if re.match(r"^\d{4}-\d{2}", published) else datetime.now().strftime("%Y-%m")

    duration_min = float(raw.get("duration_min") or 0.0)
    if duration_min <= 0:
        dur_raw = float(raw.get("duration") or first_media.get("videoPlayLen") or 0.0)
        if dur_raw > 0:
            duration_min = round(dur_raw / 60000.0 if dur_raw > 10000 else dur_raw / 60.0, 1)

    share_url = sanitize_share_url(str(raw.get("url") or raw.get("feedH5Url") or ""))
    return {
        "external_id": item_id,
        "title": title,
        "content_kind": str(raw.get("content_kind") or default_kind),
        "access": "收费专享" if is_paid else "免费",
        "price_wecoin": price,
        "transcribe_status": (STATUS_PURCHASED_PHONE if purchased else "待解锁") if is_paid else "未下载",
        "purchased": purchased,
        "published_at": published,
        "published_month": published_month,
        "duration_min": round(duration_min, 1),
        "url": share_url,
    }


def render_skeleton_note(author: str, item: dict[str, object], category: str = "未分类") -> str:
    safe_title = str(item["title"]).replace('"', '\\"')
    safe_cat = category.replace('"', '\\"')
    pub_month = str(item.get("published_month") or str(item["published_at"])[:7])
    return "\n".join(
        [
            "---",
            "tags: [视频摘抄]",
            f'title: "{safe_title}"',
            f"platform: {PLATFORM_NAME}",
            f"source: {PLATFORM_NAME}{item['content_kind']}",
            f"author: {author}",
            f"content_kind: {item['content_kind']}",
            f"access: {item['access']}",
            f"price_wecoin: {item['price_wecoin']}",
            f"transcribe_status: {item['transcribe_status']}",
            f'category: "{safe_cat}"',
            f'external_id: "{item["external_id"]}"',
            f'url: "{item["url"]}"',
            f"published_at: {item['published_at']}",
            f'published_month: "{pub_month}"',
            f"captured_at: {now_stamp()}",
            f"duration_min: {item['duration_min']}",
            "language: zh",
            'curated_note: ""',
            'media_local_path: ""',
            'audio_local_path: ""',
            'archive_storage_path: ""',
            'media_sha256: ""',
            "topics: []",
            "people:",
            f'  - "[[{author}]]"',
            "content_complete: false",
            "---",
            "",
            f"# {item['title']}",
            "",
            "> [!source]- 来源与媒体",
            f"> - 平台 / 博主：{PLATFORM_NAME} · {author}",
            f"> - 发布时间：{item['published_at']} ｜ 时长：{item['duration_min']} 分钟 ｜ 权限：{item['access']}",
            f"> - 分享链接：{item['url'] or '待补充'}",
            "> - 本地视频：待下载",
            "> - 共享磁盘归档：待转储（`archive_storage_path`）",
            "",
            "## 摘要",
            "",
            "（目录已同步，待下载与本地转写后由线上强模型终审并补充图文深度整理稿。）",
            "",
            "## 原始逐字稿",
            "",
            "（待转写）",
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


def extract_frontmatter_field(note_text: str, key: str) -> str:
    if not note_text.startswith("---\n"):
        return ""
    end = note_text.find("\n---", 4)
    fm = note_text[4:end] if end != -1 else note_text
    match = re.search(rf"^{re.escape(key)}:\s*(.*)$", fm, re.MULTILINE)
    if not match:
        return ""
    raw = match.group(1).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
        return raw[1:-1]
    return raw


def extract_frontmatter_topics(note_text: str) -> list[str]:
    if not note_text.startswith("---\n"):
        return []
    end = note_text.find("\n---", 4)
    fm = note_text[4:end] if end != -1 else note_text
    match = re.search(r"^topics:[ \t]*(.*)$", fm, re.MULTILINE)
    if not match:
        return []
    inline = match.group(1).strip()
    raw_items: list[str] = []
    if inline.startswith("[") and inline.endswith("]"):
        raw_items = [x.strip() for x in inline[1:-1].split(",") if x.strip()]
    else:
        for ln in fm[match.end() :].splitlines():
            if not ln.strip():
                continue
            if ln.startswith("  -") or ln.startswith("- "):
                raw_items.append(ln.split("-", 1)[1].strip())
            else:
                break
    cleaned: list[str] = []
    for item in raw_items:
        val = item.strip().strip('"').strip("'").strip("[]")
        if val and val != "待分类":
            cleaned.append(val)
    return cleaned


def upsert_frontmatter_field(note_text: str, key: str, value: str, *, quote: bool = True) -> str:
    if not note_text.startswith("---\n"):
        return note_text
    end = note_text.find("\n---", 4)
    if end == -1:
        return note_text
    fm = note_text[4:end]
    body = note_text[end:]
    escaped = value.replace('"', '\\"')
    formatted = f'"{escaped}"' if quote else value
    pattern = re.compile(rf"^({re.escape(key)}:\s*).*$", re.MULTILINE)
    if pattern.search(fm):
        new_fm = pattern.sub(rf"\1{formatted}", fm, count=1)
    else:
        new_fm = fm + f"\n{key}: {formatted}"
    return "---\n" + new_fm + body


def load_category_rules(author: str, explicit_path: str = "") -> tuple[list[tuple[str, str]], str]:
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).expanduser())
    xdg = os.environ.get("XDG_CONFIG_HOME")
    cfg_root = (Path(xdg).expanduser() if xdg else Path.home() / ".config") / "soia-skills" / SKILL_NAME / "categories"
    candidates.append(cfg_root / f"{author}.json")
    for path in candidates:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        rules: list[tuple[str, str]] = []
        for entry in data.get("categories", []):
            if isinstance(entry, dict) and entry.get("name") and entry.get("pattern"):
                rules.append((str(entry["name"]), str(entry["pattern"])))
        default_cat = str(data.get("default") or "其他综合")
        return rules, default_cat
    return [], "未分类"


def classify_note(title: str, topics: list[str], rules: list[tuple[str, str]], default_cat: str) -> str:
    for name, pattern in rules:
        if re.search(pattern, title, re.IGNORECASE):
            return name
    if topics:
        topics_str = " ".join(topics)
        for name, pattern in rules:
            if re.search(pattern, topics_str, re.IGNORECASE):
                return name
        if not rules:
            return topics[0]
    return default_cat


def status_badge(status: str, access: str) -> str:
    if status == "已精修":
        return "✅ 精修"
    if status == STATUS_PURCHASED_PHONE:
        return "🎧 已购待录音"
    if status == "已转写":
        return "📝 已转写"
    if status == "待转写":
        return "⏳ 待转写"
    if access == "收费专享" or status == "待解锁":
        return "🔒 收费"
    return "⬜ 未下载"


def rebuild_creator_overview(
    videos_root: Path,
    author: str,
    *,
    username: str = "",
    categories_json: str = "",
    reclassify: bool = False,
) -> dict[str, object]:
    creator_dir = ensure_creator_bases(videos_root, author, username=username, refresh_base=True)
    rules, default_cat = load_category_rules(author, categories_json)
    curated_index: dict[str, str] = {
        p.stem: p.relative_to(creator_dir).with_suffix("").as_posix()
        for p in sorted(creator_dir.rglob("*-深度整理.md"))
    }
    voiceover_index: dict[str, str] = {
        p.stem: p.relative_to(creator_dir).with_suffix("").as_posix()
        for p in sorted(creator_dir.rglob("*-配音稿.md"))
    }
    cleaned_index: dict[str, str] = {
        p.stem: p.relative_to(creator_dir).with_suffix("").as_posix()
        for p in sorted(creator_dir.rglob("*-去水复刻.md"))
    }

    records: list[dict[str, object]] = []
    updated_notes = 0
    for md in sorted(creator_dir.rglob("*.md")):
        if (
            md.name == "00_专辑总览.md"
            or md.name.endswith("-深度整理.md")
            or md.name.endswith("-配音稿.md")
            or md.name.endswith("-去水复刻.md")
        ):
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        if "视频摘抄" not in text[:500]:
            continue
        title = extract_frontmatter_field(text, "title") or md.stem
        published_at = extract_frontmatter_field(text, "published_at")
        if not published_at:
            m_date = re.match(r"^(\d{4}-\d{2}-\d{2})", md.name)
            published_at = m_date.group(1) if m_date else ""
        pub_month = published_at[:7] if re.match(r"^\d{4}-\d{2}", published_at) else "未知月份"
        access = extract_frontmatter_field(text, "access") or "免费"
        status = extract_frontmatter_field(text, "transcribe_status") or ("待解锁" if access == "收费专享" else "未下载")
        curated_note = extract_frontmatter_field(text, "curated_note")
        voiceover_note = extract_frontmatter_field(text, "voiceover_script")
        cleaned_note = extract_frontmatter_field(text, "cleaned_transcript")
        duration_raw = extract_frontmatter_field(text, "duration_min")
        topics = extract_frontmatter_topics(text)
        existing_cat = extract_frontmatter_field(text, "category")

        new_status = "已精修" if curated_note else status
        if existing_cat and not reclassify and existing_cat != "未分类":
            category = existing_cat
        else:
            category = classify_note(title, topics, rules, default_cat)

        new_text = text
        if extract_frontmatter_field(text, "published_month") != pub_month:
            new_text = upsert_frontmatter_field(new_text, "published_month", pub_month, quote=True)
        if existing_cat != category:
            new_text = upsert_frontmatter_field(new_text, "category", category, quote=True)
        if new_status != status:
            new_text = upsert_frontmatter_field(new_text, "transcribe_status", new_status, quote=False)
        if new_text != text:
            md.write_text(new_text, encoding="utf-8")
            updated_notes += 1

        rel_no_ext = md.relative_to(creator_dir).with_suffix("").as_posix()
        curated_rel = ""
        if curated_note:
            clean_cur = curated_note.strip().strip("[]").split("|", 1)[0]
            stem_key = Path(clean_cur).stem
            if stem_key in curated_index:
                curated_rel = curated_index[stem_key]
            elif "/" in clean_cur:
                curated_rel = clean_cur
            elif (md.parent / "30_深度整理" / f"{clean_cur}.md").is_file():
                curated_rel = (md.parent / "30_深度整理" / clean_cur).relative_to(creator_dir).as_posix()
            elif (md.parent / "深度整理" / f"{clean_cur}.md").is_file():
                curated_rel = (md.parent / "深度整理" / clean_cur).relative_to(creator_dir).as_posix()
            elif (creator_dir / "10_深度整理" / f"{clean_cur}.md").is_file():
                curated_rel = f"10_深度整理/{clean_cur}"
            else:
                curated_rel = (md.parent / clean_cur).relative_to(creator_dir).as_posix()
        voiceover_rel = ""
        if voiceover_note:
            clean_vo = voiceover_note.strip().strip("[]").split("|", 1)[0]
            vo_stem = Path(clean_vo).stem
            if vo_stem in voiceover_index:
                voiceover_rel = voiceover_index[vo_stem]
            elif "/" in clean_vo:
                voiceover_rel = clean_vo
            elif (md.parent / "20_配音稿" / f"{clean_vo}.md").is_file():
                voiceover_rel = (md.parent / "20_配音稿" / clean_vo).relative_to(creator_dir).as_posix()
            elif (md.parent / "深度整理" / f"{clean_vo}.md").is_file():
                voiceover_rel = (md.parent / "深度整理" / clean_vo).relative_to(creator_dir).as_posix()
        elif f"{md.stem}-配音稿" in voiceover_index:
            voiceover_rel = voiceover_index[f"{md.stem}-配音稿"]
        cleaned_rel = ""
        if cleaned_note:
            clean_cl = cleaned_note.strip().strip("[]").split("|", 1)[0]
            cl_stem = Path(clean_cl).stem
            if cl_stem in cleaned_index:
                cleaned_rel = cleaned_index[cl_stem]
            elif "/" in clean_cl:
                cleaned_rel = clean_cl
            elif (md.parent / "10_去水复刻" / f"{clean_cl}.md").is_file():
                cleaned_rel = (md.parent / "10_去水复刻" / clean_cl).relative_to(creator_dir).as_posix()
            elif (md.parent / "深度整理" / f"{clean_cl}.md").is_file():
                cleaned_rel = (md.parent / "深度整理" / clean_cl).relative_to(creator_dir).as_posix()
        elif f"{md.stem}-去水复刻" in cleaned_index:
            cleaned_rel = cleaned_index[f"{md.stem}-去水复刻"]
        records.append(
            {
                "title": title,
                "rel": rel_no_ext,
                "published_at": published_at,
                "published_month": pub_month,
                "year": pub_month[:4] if re.match(r"^\d{4}-", pub_month) else "其他",
                "access": access,
                "status": new_status,
                "category": category,
                "duration_min": duration_raw,
                "curated_rel": curated_rel,
                "voiceover_rel": voiceover_rel,
                "cleaned_rel": cleaned_rel,
            }
        )

    records.sort(key=lambda r: (str(r["published_at"]), str(r["rel"])), reverse=True)

    # Preserve existing metadata/custom intro & trailing sections in 00_专辑总览.md if present
    overview_path = creator_dir / "00_专辑总览.md"
    existing_ov = overview_path.read_text(encoding="utf-8", errors="ignore") if overview_path.is_file() else ""
    account_id = username or extract_frontmatter_field(existing_ov, "account_id")
    media_root = extract_frontmatter_field(existing_ov, "media_root")
    archive_root = extract_frontmatter_field(existing_ov, "archive_storage_root")

    preserved_quote_lines: list[str] = []
    for ln in existing_ov.splitlines():
        if ln.startswith("> **平台**") or ln.startswith("> **简介**"):
            preserved_quote_lines.append(ln)
    if not preserved_quote_lines:
        preserved_quote_lines = [f"> **平台**：{PLATFORM_NAME} ｜ **博主**：{author}"]

    total = len(records)
    curated_recs = [r for r in records if r["status"] == "已精修"]
    transcribed_recs = [r for r in records if r["status"] == "已转写"]
    pending_recs = [r for r in records if r["status"] == "待转写"]
    paid_recs = [r for r in records if r["access"] == "收费专享"]
    free_count = total - len(paid_recs)
    undownloaded_count = sum(1 for r in records if r["status"] == "未下载")
    date_span = f"`{records[-1]['published_at'][:10]}` 至 `{records[0]['published_at'][:10]}`" if records else "暂无"

    # Group by category (preserve rule order, then count desc)
    rule_order = {name: idx for idx, (name, _) in enumerate(rules)}
    cat_groups: dict[str, list[dict[str, object]]] = {}
    for rec in records:
        cat_groups.setdefault(str(rec["category"]), []).append(rec)
    sorted_cats = sorted(
        cat_groups.items(),
        key=lambda kv: (rule_order.get(kv[0], 999), -len(kv[1]), kv[0]),
    )

    # Track distinct months for stats return
    sorted_months = sorted({str(rec["published_month"]) for rec in records}, reverse=True)

    lines: list[str] = [
        "---",
        "tags: [视频专辑, 资料库导航]",
        f"title: {author} · 视频号专辑总览",
        f"platform: {PLATFORM_NAME}",
        f"author: {author}",
        f'account_id: "{account_id}"',
    ]
    if media_root:
        lines.append(f'media_root: "{media_root}"')
    lines.extend(
        [
            f'archive_storage_root: "{archive_root}"',
            f"updated: {datetime.now().strftime('%Y-%m-%d')}",
            "---",
            "",
            f"# {author} · 视频号专辑",
            "",
            *preserved_quote_lines,
            f"> **入库全景**：共 **{total} 条**（{date_span}；免费 **{free_count}** · 收费专享 **{len(paid_recs)}**）",
            "",
            "| 全部入库 | ✅ 已精修 | 📝 已转写 | ⏳ 待转写 | ⬜ 未下载 | 🔒 收费专享 | 🎧 已购待录音 |",
            "|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
            f"| **{total}** | **{len(curated_recs)}** | **{len(transcribed_recs)}** | **{len(pending_recs)}** | {undownloaded_count} | {len(paid_recs)} | {sum(1 for r in records if r['status'] == STATUS_PURCHASED_PHONE)} |",
            "",
            "## 一、已完成四件套",
            "",
        ]
    )

    if curated_recs:
        lines.extend(
            [
                "| 日期 | 主题（深度整理） | 分类 | 同源稿件 |",
                "|---|---|---|---|",
            ]
        )
        for r in curated_recs:
            cur_target = str(r["curated_rel"] or r["rel"])
            safe_title = str(r["title"]).replace("|", "｜")
            safe_cat = str(r["category"]).replace("|", "｜")
            siblings: list[str] = []
            if r.get("cleaned_rel"):
                siblings.append(f"[[{r['cleaned_rel']}\\|1:1去水复刻]]")
            if r.get("voiceover_rel"):
                siblings.append(f"[[{r['voiceover_rel']}\\|二次配音稿]]")
            siblings.append(f"[[{r['rel']}\\|原文]]")
            lines.append(
                f"| `{str(r['published_at'])[:10]}` | [[{cur_target}\\|{safe_title}]] | {safe_cat} | {' · '.join(siblings)} |"
            )
    else:
        lines.append("- （暂无已完成图文精修的视频）")

    lines.extend(
        [
            "",
            "## 二、分类概览",
            "",
        ]
    )
    if sorted_cats:
        lines.extend(
            [
                "| 分类 | 总计 | ✅ 精修 | 📝 已转写 | ⏳ 待转写 | 🔒 收费 |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for cat_name, items in sorted_cats:
            c_cur = sum(1 for x in items if x["status"] == "已精修")
            c_tr = sum(1 for x in items if x["status"] == "已转写")
            c_pend = sum(1 for x in items if x["status"] == "待转写")
            c_paid = sum(1 for x in items if x["access"] == "收费专享")
            lines.append(f"| **{cat_name}** | {len(items)} | {c_cur} | {c_tr} | {c_pend} | {c_paid} |")
    else:
        lines.append("- （暂无分类数据）")

    lines.extend(
        [
            "",
            "## 三、全部回放动态视图",
            "",
            "默认聚焦「精修与待办」；点左上角视图切换器可一键按**分类 / 年月 / 已精修 / 待转写 / 收费专享 / 全部回放**筛选：",
            "",
            f"![[{author}.base]]",
            "",
            "> [!info]- 目录约定与关联入口",
            "> - **目录结构**：`<YYYY>/<MM>/` 存原始逐字稿，月下三分夹依次为 `10_去水复刻/`、`20_配音稿/`、`30_深度整理/`。",
        ]
    )
    if media_root:
        lines.append(f"> - **本地媒体目录（不进 vault）**：`{media_root}`")
    if (creator_dir / "99_制作成本与Token实测账单.md").is_file():
        lines.append("> - **制作成本与 Token 账单**：[[99_制作成本与Token实测账单]]")
    lines.extend(
        [
            "> - **全视频馆总库**：[[../../视频馆.base|视频馆.base]] ｜ **模板**：[[../../_模板/视频笔记模板|视频笔记模板]]",
            "",
        ]
    )

    overview_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "overview_path": str(overview_path),
        "base_path": str(creator_dir / f"{author}.base"),
        "total_notes": total,
        "updated_notes": updated_notes,
        "curated_count": len(curated_recs),
        "pending_count": len(pending_recs),
        "categories": {k: len(v) for k, v in sorted_cats},
        "months_count": len(sorted_months),
    }


def update_frontmatter_field(note_text: str, key: str, value: str) -> str:
    escaped = value.replace('"', '\\"')
    pattern = re.compile(rf"^({re.escape(key)}:\s*).*$", re.MULTILINE)
    if pattern.search(note_text):
        return pattern.sub(rf'\1"{escaped}"', note_text, count=1)
    return note_text


def parse_download_filename(filename: str) -> tuple[str, str, str]:
    """Parse `<creator>_<title>_<spec>.mp4` dropped by wx_video_download UI."""
    stem = Path(filename).stem
    parts = stem.split("_")
    if len(parts) >= 3:
        creator = parts[0].strip()
        spec = parts[-1].strip()
        title = "_".join(parts[1:-1]).strip()
        return creator, title, spec
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip(), ""
    return "", stem, ""


def cmd_doctor(args: argparse.Namespace, env: dict[str, str], config_file: Path | None) -> int:
    proxy_port = int(env.get("WX_CHANNELS_PROXY_PORT", "2023"))
    direct_port = int(env.get("DIRECT_PROXY_PORT", "2024"))
    mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
    mcp_port = urllib.parse.urlsplit(mcp_url).port or 2022
    omlx_url = env.get("SOIA_OMLX_BASE_URL", DEFAULT_OMLX_URL)
    wx_home = default_wx_home(env)
    dl_dir = default_download_dir(env)

    mcp_listening = tcp_port_open(mcp_port)
    wx_status: dict[str, object] = {"checked": False, "available": False}
    if mcp_listening:
        try:
            wx_status = {"checked": True, **call_mcp_tool(mcp_url, "get_wxchannels_status", {})}
        except Exception as exc:
            wx_status = {"checked": True, "available": False, "error": str(exc)}

    state = load_service_state()
    recorded_pids = {}
    for svc_name, entry in state.items():
        pid = int(entry.get("pid", 0))
        cmdline = process_command_line(pid)
        recorded_pids[svc_name] = {"pid": pid, "alive": bool(cmdline), "marker": entry.get("marker", "")}

    completed_mp4: list[str] = []
    active_part: list[str] = []
    if dl_dir.is_dir():
        for item in sorted(dl_dir.iterdir()):
            if item.is_file() and item.suffix.lower() == ".mp4":
                completed_mp4.append(item.name)
            elif item.is_file() and item.suffix.lower() == ".part":
                active_part.append(item.name)

    omlx_info = probe_omlx(omlx_url)
    wx_bin_ok = (wx_home / "wx_video_download").is_file()
    direct_up = tcp_port_open(direct_port)
    proxy_up = tcp_port_open(proxy_port)
    onboarding_steps: list[dict[str, str]] = []
    if not wx_bin_ok:
        onboarding_steps.append(
            {
                "step": "install_wx_video_download",
                "summary": "下载并安装开源工具 ltaoo/wx_channels_download 到 WX_CHANNELS_HOME（默认 ~/.local/share/wx_channels_download/）",
                "doc": "references/setup-onboarding.md#第-1-步安装本地下载器-wx_video_download",
            }
        )
    if wx_bin_ok and (not direct_up or not proxy_up or not mcp_listening):
        onboarding_steps.append(
            {
                "step": "start_local_services",
                "summary": "运行 `python3 scripts/wx_channels_ctl.py start --json` 拉起物理网卡直连与 wx_video_download（首次需先初始化 config.yaml）",
                "doc": "references/setup-onboarding.md#第-2-步初始化-configyaml",
            }
        )
    if mcp_listening and not wx_status.get("available"):
        marker_exists = default_wechat_marker_path().is_file()
        summary = "确认用户本人已在系统钥匙串将根证书设为「始终信任」，然后彻底退出桌面端微信（macOS ⌘Q）并重新打开视频号窗口"
        if marker_exists:
            summary += "；若微信 4.x 仍无下载按钮，执行 `bash scripts/wx_channels_service.sh reset-cache` 一键重置视频号前端缓存标记并重启下载器"
        onboarding_steps.append(
            {
                "step": "trust_cert_and_restart_wechat",
                "summary": summary,
                "doc": "references/setup-onboarding.md#第-3-步信任本地根证书并彻底重启微信",
            }
        )
    if not omlx_info.get("reachable"):
        onboarding_steps.append(
            {
                "step": "prepare_or_wake_omlx",
                "summary": "本地转写服务未唤醒：执行 `media_pipeline.py ensure-omlx --json` 或按指引安装 ffmpeg 与 Qwen3-ASR 模型",
                "doc": "references/setup-onboarding.md#第-4-步安装本地音视频转写与配图依赖供-soia-pkm-transcribe-media",
            }
        )

    report = {
        "checked_at": now_rfc3339(),
        "config_file_found": bool(config_file),
        "wx_channels_home_exists": wx_home.is_dir(),
        "wx_binary_exists": wx_bin_ok,
        "services": {
            "en0_direct_proxy": {"port": direct_port, "listening": direct_up},
            "wx_video_download_proxy": {"port": proxy_port, "listening": proxy_up},
            "wx_video_download_mcp": {"port": mcp_port, "listening": mcp_listening, "status": wx_status},
            "soiadeck_omlx": omlx_info,
        },
        "onboarding_steps": onboarding_steps,
        "recorded_pids": recorded_pids,
        "downloads": {
            "completed_top_level_mp4_count": len(completed_mp4),
            "completed_top_level_mp4": completed_mp4,
            "in_progress_part_count": len(active_part),
            "in_progress_part": active_part,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_start(args: argparse.Namespace, env: dict[str, str]) -> int:
    proxy_port = int(env.get("WX_CHANNELS_PROXY_PORT", "2023"))
    direct_port = int(env.get("DIRECT_PROXY_PORT", "2024"))
    direct_iface = env.get("DIRECT_IFACE", "en0")
    mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
    mcp_port = urllib.parse.urlsplit(mcp_url).port or 2022
    wx_home = default_wx_home(env)
    wx_bin = wx_home / "wx_video_download"

    state = load_service_state()
    actions: list[dict[str, object]] = []

    if not args.no_direct_proxy:
        if tcp_port_open(direct_port):
            actions.append({"service": "en0_direct_proxy", "action": "already_listening", "port": direct_port})
        else:
            proxy_script = Path(__file__).resolve().parent / "en0_direct_proxy.py"
            log_dir = resolve_state_dir()
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / "en0_direct_proxy.log"
            log_fh = log_path.open("ab")
            proc = subprocess.Popen(
                [sys.executable, str(proxy_script), "--port", str(direct_port), "--iface", direct_iface],
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            log_fh.close()
            state["en0_direct_proxy"] = {
                "pid": proc.pid,
                "marker": "en0_direct_proxy.py",
                "port": direct_port,
                "log": str(log_path),
                "started_at": now_rfc3339(),
            }
            actions.append({"service": "en0_direct_proxy", "action": "started", "pid": proc.pid, "port": direct_port})

    if tcp_port_open(proxy_port) and tcp_port_open(mcp_port):
        actions.append({"service": "wx_video_download", "action": "already_listening", "ports": [mcp_port, proxy_port]})
    elif not wx_bin.is_file():
        save_service_state(state)
        print(
            json.dumps(
                {
                    "checked_at": now_rfc3339(),
                    "ok": False,
                    "error": "wx_video_download_binary_missing",
                    "expected_dir": str(wx_home),
                    "actions": actions,
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1
    else:
        log_dir = resolve_state_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "wx_video_download.log"
        log_fh = log_path.open("ab")
        proc = subprocess.Popen(
            [str(wx_bin)],
            cwd=str(wx_home),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        log_fh.close()
        state["wx_video_download"] = {
            "pid": proc.pid,
            "marker": "wx_video_download",
            "ports": [mcp_port, proxy_port],
            "log": str(log_path),
            "started_at": now_rfc3339(),
        }
        actions.append({"service": "wx_video_download", "action": "started", "pid": proc.pid})

    save_service_state(state)
    time.sleep(1.0)
    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "state_file": str(state_file_path()),
                "actions": actions,
                "listening": {
                    "direct_proxy": tcp_port_open(direct_port),
                    "wx_proxy": tcp_port_open(proxy_port),
                    "wx_mcp": tcp_port_open(mcp_port),
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def default_wechat_marker_path() -> Path:
    return (
        Path.home()
        / "Library"
        / "Containers"
        / "com.tencent.xinWeChat"
        / "Data"
        / "Documents"
        / "app_data"
        / "radium"
        / "web"
        / "profiles"
        / ".wxchannels-liteapp-sdk-version"
    )


def is_wechat_running() -> bool:
    if sys.platform != "darwin":
        return False
    # Check both main WeChat and WeChatAppEx/WeChatHelper subprocesses inside WeChat.app,
    # because wx_video_download refuses to clear LiteApp SDK cache while any helper is still alive.
    proc = subprocess.run(["pgrep", "-f", "/WeChat.app/Contents/"], capture_output=True, text=True, check=False)
    return proc.returncode == 0 and bool(proc.stdout.strip())


def quit_wechat_gracefully(timeout_sec: float = 10.0) -> bool:
    if sys.platform != "darwin":
        return False
    subprocess.run(["osascript", "-e", 'tell application "WeChat" to quit'], capture_output=True, text=True, check=False)
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if not is_wechat_running():
            return True
        time.sleep(0.4)
    return not is_wechat_running()


def cmd_reset_wechat_cache(args: argparse.Namespace, env: dict[str, str]) -> int:
    marker_path = Path(args.marker_path).expanduser() if args.marker_path else default_wechat_marker_path()
    wechat_actions: list[str] = []

    if not args.skip_wechat_check and is_wechat_running():
        if args.quit_wechat:
            if quit_wechat_gracefully(timeout_sec=6.0):
                wechat_actions.append("wechat_quit_gracefully")
            elif not args.force:
                print(
                    json.dumps(
                        {
                            "checked_at": now_rfc3339(),
                            "ok": False,
                            "error": "wechat_still_running",
                            "hint": "请先彻底退出桌面端微信（⌘Q）后再重试",
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    file=sys.stderr,
                )
                return 1
        elif not args.force:
            print(
                json.dumps(
                    {
                        "checked_at": now_rfc3339(),
                        "ok": False,
                        "error": "wechat_still_running",
                        "hint": "请先彻底退出桌面端微信（⌘Q），或追加 --quit-wechat 自动优雅退出微信后重试",
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                file=sys.stderr,
            )
            return 1

    marker_action = "not_found"
    if marker_path.exists():
        try:
            st = marker_path.stat()
            if hasattr(os, "getuid") and st.st_uid != os.getuid():
                print(
                    json.dumps(
                        {
                            "checked_at": now_rfc3339(),
                            "ok": False,
                            "error": "marker_owner_mismatch",
                            "marker_path": str(marker_path),
                            "hint": f"sudo chown $(whoami):staff '{marker_path}' && rm -f '{marker_path}'",
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    file=sys.stderr,
                )
                return 1
            marker_path.unlink()
            marker_action = "removed"
        except OSError as exc:
            print(
                json.dumps(
                    {
                        "checked_at": now_rfc3339(),
                        "ok": False,
                        "error": f"marker_remove_failed: {exc}",
                        "marker_path": str(marker_path),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                file=sys.stderr,
            )
            return 1

    restarted = False
    if not args.no_restart:
        proxy_port = int(env.get("WX_CHANNELS_PROXY_PORT", "2023"))
        mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
        mcp_port = urllib.parse.urlsplit(mcp_url).port or 2022
        state = load_service_state()
        wx_entry = state.get("wx_video_download")
        if isinstance(wx_entry, dict):
            pid = int(wx_entry.get("pid", 0))
            marker = str(wx_entry.get("marker", ""))
            cmdline = process_command_line(pid)
            if cmdline and (not marker or marker in cmdline):
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
                deadline = time.monotonic() + 4.0
                while time.monotonic() < deadline and (tcp_port_open(proxy_port) or tcp_port_open(mcp_port)):
                    time.sleep(0.2)
            state.pop("wx_video_download", None)
            save_service_state(state)

        start_ns = argparse.Namespace(no_direct_proxy=bool(args.no_direct_proxy), json=True)
        # Capture start output quietly by invoking start logic via helper call
        buf_old = sys.stdout
        import io
        sys.stdout = io.StringIO()
        try:
            rc = cmd_start(start_ns, env)
        finally:
            sys.stdout = buf_old
        if rc != 0:
            return rc
        restarted = True
        if args.reopen_wechat:
            # Give wx_video_download a moment to finish moving/clearing LiteApp SDK cache before WeChat launches.
            time.sleep(2.0)

    if args.reopen_wechat and sys.platform == "darwin":
        subprocess.run(["open", "-a", "WeChat"], capture_output=True, text=True, check=False)
        wechat_actions.append("wechat_reopened")

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "marker_path": str(marker_path),
                "marker_action": marker_action,
                "restarted_wx_video_download": restarted,
                "wechat_actions": wechat_actions,
                "next_step": "打开微信视频号并点进任意一条具体视频播放页，确认出现下载按钮后运行 doctor 核验 available == true",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_stop() -> int:
    state = load_service_state()
    results: list[dict[str, object]] = []
    remaining: dict[str, dict[str, object]] = {}
    for svc_name, entry in state.items():
        pid = int(entry.get("pid", 0))
        marker = str(entry.get("marker", ""))
        cmdline = process_command_line(pid)
        if not cmdline:
            results.append({"service": svc_name, "pid": pid, "status": "already_stopped"})
            continue
        if marker and marker not in cmdline:
            results.append({"service": svc_name, "pid": pid, "status": "skipped_pid_reused"})
            remaining[svc_name] = entry
            continue
        try:
            os.kill(pid, signal.SIGTERM)
            results.append({"service": svc_name, "pid": pid, "status": "sigterm_sent"})
        except OSError as exc:
            results.append({"service": svc_name, "pid": pid, "status": "error", "error": str(exc)})
            remaining[svc_name] = entry
    save_service_state(remaining)
    print(json.dumps({"checked_at": now_rfc3339(), "ok": True, "results": results}, ensure_ascii=False, indent=2))
    return 0


def cmd_sync_catalog(args: argparse.Namespace, env: dict[str, str]) -> int:
    vault_raw = args.vault or env.get("OBSIDIAN_VAULT")
    if not vault_raw:
        print(json.dumps({"ok": False, "error": "missing_vault_path"}), file=sys.stderr)
        return 1
    vault = Path(vault_raw).expanduser().resolve()
    videos_rel = args.videos_dir or env.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
    videos_root = vault / videos_rel

    raw_items: list[dict[str, object]] = []
    if args.from_json:
        loaded = json.loads(Path(args.from_json).expanduser().read_text(encoding="utf-8"))
        raw_items, _, _ = extract_mcp_page(loaded)
    else:
        mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
        tool = "get_wxchannels_live_replays" if args.kind == "live-replays" else "get_wxchannels_feed_list"
        marker = ""
        for _page in range(100):
            call_args: dict[str, object] = {"username": args.username}
            if marker:
                call_args["next_marker"] = marker
            resp = call_mcp_tool(mcp_url, tool, call_args)
            page_items, next_marker, cont = extract_mcp_page(resp)
            raw_items.extend(page_items)
            if args.limit > 0 and len(raw_items) >= args.limit:
                break
            if not cont or not next_marker or next_marker == marker:
                break
            marker = next_marker

    creator_dir = ensure_creator_bases(videos_root, args.author, username=args.username)
    existing_ids = find_existing_external_ids(creator_dir)
    rules, default_cat = load_category_rules(args.author, getattr(args, "categories_json", ""))
    default_kind = "直播回放" if args.kind == "live-replays" else "短视频"

    selected = raw_items if args.limit <= 0 else raw_items[: args.limit]
    created: list[str] = []
    skipped = 0
    paid_locked = 0
    purchased_upgraded = 0
    for raw in selected:
        if not isinstance(raw, dict):
            continue
        item = normalize_catalog_item(raw, default_kind)
        if item["external_id"] and item["external_id"] in existing_ids:
            if item.get("purchased") and upgrade_purchased_note(creator_dir, str(item["external_id"]), int(item["price_wecoin"])):
                purchased_upgraded += 1
            skipped += 1
            continue
        if item["access"] == "收费专享":
            paid_locked += 1
        pub = str(item["published_at"])
        date_prefix = pub[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", pub) else datetime.now().strftime("%Y-%m-%d")
        note_dir = creator_dir / date_prefix[:4] / date_prefix[5:7]
        note_dir.mkdir(parents=True, exist_ok=True)
        base_stem = f"{date_prefix}-视频号-{sanitize_filename(str(item['title']))}"
        note_path = note_dir / f"{base_stem}.md"
        if note_path.exists():
            if item["external_id"]:
                note_path = note_dir / f"{base_stem}-{str(item['external_id'])[-6:]}.md"
            if note_path.exists():
                skipped += 1
                continue
        cat = classify_note(str(item["title"]), [], rules, default_cat)
        note_path.write_text(render_skeleton_note(args.author, item, category=cat), encoding="utf-8")
        created.append(note_path.name)
        if item["external_id"]:
            existing_ids.add(str(item["external_id"]))

    overview_stats = rebuild_creator_overview(
        videos_root,
        args.author,
        username=args.username,
        categories_json=getattr(args, "categories_json", ""),
    )

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "author": args.author,
                "created_count": len(created),
                "skipped_count": skipped,
                "paid_locked_count": paid_locked,
                "purchased_upgraded_count": purchased_upgraded,
                "created_notes": created,
                "overview": overview_stats,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_rebuild_overview(args: argparse.Namespace, env: dict[str, str]) -> int:
    vault_raw = args.vault or env.get("OBSIDIAN_VAULT")
    if not vault_raw:
        print(json.dumps({"ok": False, "error": "missing_vault_path"}), file=sys.stderr)
        return 1
    vault = Path(vault_raw).expanduser().resolve()
    videos_rel = args.videos_dir or env.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
    videos_root = vault / videos_rel
    stats = rebuild_creator_overview(
        videos_root,
        args.author,
        username=args.username,
        categories_json=args.categories_json,
        reclassify=bool(args.reclassify),
    )
    print(json.dumps({"checked_at": now_rfc3339(), "ok": True, "author": args.author, **stats}, ensure_ascii=False, indent=2))
    return 0


def find_matching_skeleton_note(creator_dir: Path, title: str) -> Path | None:
    if not creator_dir.is_dir():
        return None
    norm = re.sub(r"\s+", "", title).lower()
    if not norm:
        return None
    fallback: Path | None = None
    for md in sorted(creator_dir.rglob("*.md"), reverse=True):
        if (
            md.name == "00_专辑总览.md"
            or md.name.endswith("-深度整理.md")
            or md.name.endswith("-配音稿.md")
            or md.name.endswith("-去水复刻.md")
        ):
            continue
        stem_norm = re.sub(r"\s+", "", md.stem).lower()
        if norm not in stem_norm:
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        if md.name.startswith("99_") or "成本账单" in text[:300]:
            continue
        status = extract_frontmatter_scalar(text, "transcribe_status")
        if status == "未下载":
            return md
        if fallback is None:
            fallback = md
    return fallback


DOWNLOAD_TASK_STATUS_LABELS: dict[int, str] = {
    0: "等待",
    1: "准备",
    2: "下载中",
    3: "暂停",
    4: "合并",
    5: "完成",
    6: "失败",
    7: "取消",
}


def extract_frontmatter_scalar(note_text: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}:\s*(.*)$", note_text, re.MULTILINE)
    if not match:
        return ""
    raw = match.group(1).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
        return raw[1:-1]
    return raw


def update_note_plain_field(note_text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^({re.escape(key)}:\s*).*$", re.MULTILINE)
    if pattern.search(note_text):
        return pattern.sub(lambda m: f"{m.group(1)}{value}", note_text, count=1)
    return note_text


def update_note_source_metadata(
    note_text: str,
    *,
    share_url: str = "",
    duration_min: float = 0.0,
    interaction_snapshot: str = "",
) -> str:
    updated = note_text
    clean_url = sanitize_share_url(share_url)
    if clean_url and not extract_frontmatter_scalar(updated, "url"):
        updated = update_frontmatter_field(updated, "url", clean_url)
        updated = re.sub(
            r"^(>\s*-\s*原链接：).*$",
            lambda m: f"{m.group(1)}[原视频链接]({clean_url})",
            updated,
            count=1,
            flags=re.MULTILINE,
        )
    if duration_min > 0:
        cur_dur = extract_frontmatter_scalar(updated, "duration_min")
        try:
            cur_val = float(cur_dur) if cur_dur else 0.0
        except ValueError:
            cur_val = 0.0
        if cur_val <= 0:
            updated = update_note_plain_field(updated, "duration_min", f"{duration_min:.1f}")
            updated = re.sub(
                r"(时长：)0(?:\.0)?\s*分钟",
                lambda m: f"{m.group(1)}{duration_min:.1f} 分钟",
                updated,
                count=1,
            )
    if interaction_snapshot and "互动快照：" not in updated:
        updated = re.sub(
            r"^(>\s*-\s*原链接：.+)$",
            lambda m: f"{m.group(1)}\n> - 互动快照：{interaction_snapshot}",
            updated,
            count=1,
            flags=re.MULTILINE,
        )
    return updated


def mark_note_paid_locked(note_text: str) -> str:
    updated = update_note_plain_field(note_text, "access", "收费专享")
    updated = update_note_plain_field(updated, "transcribe_status", "待解锁")
    return updated


def format_task_summary(task: dict[str, object]) -> dict[str, object]:
    status_code = int(task.get("status") or 0)
    size_bytes = int(task.get("size") or 0)
    dl_bytes = int(task.get("downloaded") or 0)
    speed_bps = float(task.get("speed") or 0.0)
    return {
        "id": int(task.get("id") or 0),
        "content_id": str(task.get("content_id") or ""),
        "name": str(task.get("name") or ""),
        "status": status_code,
        "status_label": DOWNLOAD_TASK_STATUS_LABELS.get(status_code, str(status_code)),
        "progress": round(float(task.get("progress") or 0.0), 1),
        "downloaded_mb": round(dl_bytes / (1024 * 1024), 1),
        "size_mb": round(size_bytes / (1024 * 1024), 1),
        "speed_mb_s": round(speed_bps / (1024 * 1024), 2),
        "error": str(task.get("error") or ""),
    }


def collect_free_download_candidates(creator_dir: Path, oldest_first: bool = False) -> list[dict[str, object]]:
    """Collect skeleton notes eligible for free batch download (never touches paid/locked notes)."""
    candidates: list[dict[str, object]] = []
    if not creator_dir.is_dir():
        return candidates
    for md in creator_dir.rglob("*.md"):
        if (
            md.name == "00_专辑总览.md"
            or md.name.endswith("-深度整理.md")
            or md.name.endswith("-配音稿.md")
            or md.name.endswith("-去水复刻.md")
        ):
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        status = extract_frontmatter_scalar(text, "transcribe_status")
        access = extract_frontmatter_scalar(text, "access") or "免费"
        oid = extract_frontmatter_scalar(text, "external_id")
        if status != "未下载" or access != "免费" or not oid:
            continue
        candidates.append(
            {
                "note_path": md,
                "external_id": oid,
                "title": extract_frontmatter_scalar(text, "title") or md.stem,
                "published_at": extract_frontmatter_scalar(text, "published_at"),
                "url": sanitize_share_url(extract_frontmatter_scalar(text, "url")),
            }
        )
    candidates.sort(key=lambda item: (str(item["published_at"]), str(item["external_id"])), reverse=not oldest_first)
    return candidates


def inspect_profile_free_status(profile_resp: dict[str, object]) -> tuple[bool, float, str, list[str]]:
    """Return (is_free, duration_min, interaction_snapshot, available_specs) without exposing signed URLs."""
    data = profile_resp.get("data") if isinstance(profile_resp.get("data"), dict) else profile_resp
    obj = data.get("object") if isinstance(data.get("object"), dict) else data
    if not isinstance(obj, dict):
        return False, 0.0, "", []
    live_info = obj.get("liveInfo") if isinstance(obj.get("liveInfo"), dict) else {}
    charge_info = live_info.get("chargeInfo") if isinstance(live_info.get("chargeInfo"), dict) else {}
    purchase_info = live_info.get("purchaseInfo") if isinstance(live_info.get("purchaseInfo"), dict) else {}
    price = int(
        charge_info.get("wecoinAmount")
        or charge_info.get("unitPriceInWecoin")
        or purchase_info.get("unitPriceInWecoin")
        or live_info.get("chargeWeCoin")
        or 0
    )
    charge_flag = bool(charge_info.get("chargeFlag") or charge_info.get("isCharged"))
    is_free = (price <= 0) and (not charge_flag)

    obj_desc = obj.get("objectDesc") if isinstance(obj.get("objectDesc"), dict) else {}
    media_list = obj_desc.get("media") if isinstance(obj_desc.get("media"), list) else []
    first_media = media_list[0] if media_list and isinstance(media_list[0], dict) else {}
    dur_raw = float(first_media.get("videoPlayLen") or 0.0)
    duration_min = round(dur_raw / 60000.0 if dur_raw > 10000 else dur_raw / 60.0, 1) if dur_raw > 0 else 0.0
    specs = [
        str(s.get("fileFormat"))
        for s in (first_media.get("spec") or [])
        if isinstance(s, dict) and s.get("fileFormat")
    ]
    # Detect empty / deleted / inaccessible profile returned by MCP when a replay is removed or locked.
    has_media_or_id = bool(media_list or specs or duration_min > 0 or obj.get("id") or obj.get("title") or obj.get("has_url"))
    if not has_media_or_id or (not media_list and obj.get("has_url") is False):
        is_free = False
    stats_parts: list[str] = []
    for key, label in (("likeCount", "赞"), ("forwardCount", "转发"), ("favCount", "收藏"), ("commentCount", "评论")):
        if obj.get(key) is not None:
            stats_parts.append(f"{label} {int(obj.get(key) or 0)}")
    snapshot = " ｜ ".join(stats_parts)
    return is_free, duration_min, snapshot, specs


def cmd_download_status(args: argparse.Namespace, env: dict[str, str]) -> int:
    mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
    resp = call_mcp_tool(mcp_url, "get_download_tasks", {"page": args.page, "page_size": args.limit})
    raw_tasks = resp.get("list") if isinstance(resp.get("list"), list) else []
    summaries = [format_task_summary(t) for t in raw_tasks if isinstance(t, dict)]
    active = [t for t in summaries if t["status"] in {0, 1, 2, 3, 4}]
    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "active_count": len(active),
                "total_returned": len(summaries),
                "tasks": summaries,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_clip_url(args: argparse.Namespace, env: dict[str, str]) -> int:
    """Resolve a single WeChat Channels share/liteapp URL, create its skeleton note, and queue/wait for download."""
    vault_raw = args.vault or env.get("OBSIDIAN_VAULT")
    if not vault_raw:
        print(json.dumps({"ok": False, "error": "missing_vault_path"}), file=sys.stderr)
        return 1
    vault = Path(vault_raw).expanduser().resolve()
    videos_rel = args.videos_dir or env.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
    videos_root = vault / videos_rel
    mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
    dl_dir = Path(args.download_dir).expanduser().resolve() if args.download_dir else default_download_dir(env)

    status = call_mcp_tool(mcp_url, "get_wxchannels_status", {}, timeout=15.0)
    if not (isinstance(status, dict) and status.get("available")):
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "wxchannels_unavailable",
                    "hint": "请在桌面端微信打开任意视频号页面后重试",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1

    raw_url = args.url.strip()
    prof_resp = call_mcp_tool(mcp_url, "get_wxchannels_video_profile", {"url": raw_url}, timeout=30.0)
    data = prof_resp.get("data") if isinstance(prof_resp.get("data"), dict) else {}
    obj = data.get("object") if isinstance(data.get("object"), dict) else {}
    if not obj or not (obj.get("id") or obj.get("objectId")):
        print(json.dumps({"ok": False, "error": "video_profile_unavailable", "url": sanitize_share_url(raw_url)}, ensure_ascii=False), file=sys.stderr)
        return 1

    contact = obj.get("contact") if isinstance(obj.get("contact"), dict) else {}
    author = args.author or str(obj.get("nickname") or contact.get("nickname") or "未命名博主").strip()
    username = str(obj.get("username") or contact.get("username") or "").strip()
    default_kind = "直播回放" if isinstance(obj.get("liveInfo"), dict) and obj.get("liveInfo") else "短视频"
    item = normalize_catalog_item(obj, default_kind)
    item["url"] = sanitize_share_url(raw_url) or item["url"]

    creator_dir = ensure_creator_bases(videos_root, author, username=username)
    rules, default_cat = load_category_rules(author, getattr(args, "categories_json", ""))
    pub = str(item["published_at"])
    date_prefix = pub[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", pub) else datetime.now().strftime("%Y-%m-%d")
    note_dir = creator_dir / date_prefix[:4] / date_prefix[5:7]
    note_dir.mkdir(parents=True, exist_ok=True)
    base_stem = f"{date_prefix}-视频号-{sanitize_filename(str(item['title']))}"
    note_path = note_dir / f"{base_stem}.md"

    oid = str(item["external_id"])
    existing_note = None
    if oid:
        for md in creator_dir.rglob("*.md"):
            if any(part in FOUR_PIECE_SUBDIRS for part in md.parts):
                continue
            if re.search(rf'^external_id:\s*"{re.escape(oid)}"', md.read_text(encoding="utf-8", errors="ignore")[:1500], re.MULTILINE):
                existing_note = md
                break
    if existing_note is not None:
        note_path = existing_note
    elif note_path.exists() and oid:
        note_path = note_dir / f"{base_stem}-{oid[-6:]}.md"

    if not note_path.exists():
        cat = classify_note(str(item["title"]), [], rules, default_cat)
        note_path.write_text(render_skeleton_note(author, item, category=cat), encoding="utf-8")

    is_free, duration_min, snapshot, specs = inspect_profile_free_status(prof_resp)
    if not is_free or item["access"] == "收费专享":
        rebuild_creator_overview(videos_root, author, username=username)
        print(
            json.dumps(
                {
                    "ok": True,
                    "author": author,
                    "title": item["title"],
                    "note": str(note_path),
                    "queued": False,
                    "reason": "paid_or_unavailable",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if not args.dry_run:
        updated_text = update_note_source_metadata(
            note_path.read_text(encoding="utf-8"),
            share_url=str(item["url"]),
            duration_min=duration_min,
            interaction_snapshot=snapshot,
        )
        note_path.write_text(updated_text, encoding="utf-8")

    chosen_spec = args.spec if (not specs or args.spec in specs) else specs[-1]
    dl_args: dict[str, object] = {
        "url": raw_url,
        "download_dir": str(dl_dir),
        "existing_action": "skip",
    }
    if chosen_spec:
        dl_args["video_variant_spec"] = chosen_spec

    task_id = 0
    wait_result: dict[str, object] | None = None
    if not args.dry_run:
        dl_resp = call_mcp_tool(mcp_url, "download_wxchannels_video", dl_args, timeout=30.0)
        task_info = dl_resp.get("task") if isinstance(dl_resp.get("task"), dict) else {}
        task_ids = dl_resp.get("ids") if isinstance(dl_resp.get("ids"), list) else []
        task_id = int(task_info.get("id") or (task_ids[0] if task_ids else 0))
        if args.wait and task_id > 0:
            wait_result = wait_for_download_tasks(
                mcp_url,
                [task_id],
                timeout_sec=float(args.wait_timeout),
                poll_interval=float(args.poll_interval),
            )
        rebuild_creator_overview(videos_root, author, username=username)

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "dry_run": bool(args.dry_run),
                "author": author,
                "external_id": oid,
                "title": item["title"],
                "duration_min": duration_min,
                "spec": chosen_spec,
                "task_id": task_id,
                "note": str(note_path),
                **({"wait_result": wait_result} if wait_result is not None else {}),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_download_batch(args: argparse.Namespace, env: dict[str, str]) -> int:
    vault_raw = args.vault or env.get("OBSIDIAN_VAULT")
    if not vault_raw:
        print(json.dumps({"ok": False, "error": "missing_vault_path"}), file=sys.stderr)
        return 1
    vault = Path(vault_raw).expanduser().resolve()
    videos_rel = args.videos_dir or env.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
    creator_dir = vault / videos_rel / PLATFORM_NAME / args.author
    if not creator_dir.is_dir():
        print(json.dumps({"ok": False, "error": f"creator_dir_missing: {creator_dir}"}), file=sys.stderr)
        return 1

    mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
    dl_dir = Path(args.download_dir).expanduser().resolve() if args.download_dir else default_download_dir(env)
    # Without a live WeChat Channels page every lookup comes back empty; marking on that would flag free replays as paid.
    status = call_mcp_tool(mcp_url, "get_wxchannels_status", {}, timeout=15.0)
    if not (isinstance(status, dict) and status.get("available")):
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "wxchannels_unavailable",
                    "hint": "在桌面端微信打开任意视频号页面（如博主主页）后重试；本次未改动任何笔记",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1
    candidates = collect_free_download_candidates(creator_dir, oldest_first=bool(args.oldest_first))
    batch_size = max(1, int(args.batch_size))

    queued: list[dict[str, object]] = []
    locked_or_unavailable: list[dict[str, object]] = []
    skipped_existing: list[dict[str, object]] = []

    for cand in candidates:
        if len(queued) >= batch_size:
            break
        note_path = Path(cand["note_path"])
        oid = str(cand["external_id"])
        share_url = str(cand["url"])
        if not share_url:
            share_resp = call_mcp_tool(mcp_url, "get_wxchannels_video_share_url", {"oid": oid}, timeout=25.0)
            share_data = share_resp.get("data") if isinstance(share_resp, dict) else None
            if not isinstance(share_data, dict):
                # Tool returned nothing (session dropped mid-batch): stop instead of guessing "paid".
                print(
                    json.dumps(
                        {"ok": False, "error": "share_url_lookup_failed", "external_id": oid, "queued_so_far": len(queued)},
                        ensure_ascii=False,
                    ),
                    file=sys.stderr,
                )
                return 1
            raw_h5 = str(share_data.get("feedH5Url") or "").strip()
            if not raw_h5 and isinstance(share_data.get("urlList"), list) and share_data["urlList"]:
                first_u = share_data["urlList"][0]
                if isinstance(first_u, dict):
                    raw_h5 = str(first_u.get("feedH5Url") or "").strip()
            share_url = sanitize_share_url(raw_h5)

        if not share_url:
            if not args.dry_run and not args.no_mark_unavailable:
                note_path.write_text(mark_note_paid_locked(note_path.read_text(encoding="utf-8")), encoding="utf-8")
            locked_or_unavailable.append(
                {
                    "external_id": oid,
                    "title": cand["title"],
                    "note": str(note_path),
                    "reason": "no_public_share_url_likely_paid_or_private",
                }
            )
            continue

        prof_resp = call_mcp_tool(mcp_url, "get_wxchannels_video_profile", {"url": share_url}, timeout=30.0)
        is_free, duration_min, snapshot, specs = inspect_profile_free_status(prof_resp)
        if not is_free:
            if not args.dry_run and not args.no_mark_unavailable:
                note_path.write_text(mark_note_paid_locked(note_path.read_text(encoding="utf-8")), encoding="utf-8")
            locked_or_unavailable.append(
                {
                    "external_id": oid,
                    "title": cand["title"],
                    "note": str(note_path),
                    "reason": "paid_paywall_detected",
                }
            )
            continue

        if not args.dry_run:
            updated_text = update_note_source_metadata(
                note_path.read_text(encoding="utf-8"),
                share_url=share_url,
                duration_min=duration_min,
                interaction_snapshot=snapshot,
            )
            note_path.write_text(updated_text, encoding="utf-8")

        chosen_spec = args.spec if (not specs or args.spec in specs) else specs[-1]
        if args.dry_run:
            queued.append(
                {
                    "external_id": oid,
                    "title": cand["title"],
                    "url": share_url,
                    "duration_min": duration_min,
                    "spec": chosen_spec,
                    "note": str(note_path),
                    "dry_run": True,
                }
            )
            continue

        dl_args: dict[str, object] = {
            "url": share_url,
            "download_dir": str(dl_dir),
            "existing_action": "skip",
        }
        if chosen_spec:
            dl_args["video_variant_spec"] = chosen_spec
        dl_resp = call_mcp_tool(mcp_url, "download_wxchannels_video", dl_args, timeout=30.0)
        if dl_resp.get("skipped"):
            skipped_existing.append({"external_id": oid, "title": cand["title"], "url": share_url})
            continue
        task_info = dl_resp.get("task") if isinstance(dl_resp.get("task"), dict) else {}
        task_ids = dl_resp.get("ids") if isinstance(dl_resp.get("ids"), list) else []
        task_id = int(task_info.get("id") or (task_ids[0] if task_ids else 0))
        if task_id <= 0:
            if not args.no_mark_unavailable:
                note_path.write_text(mark_note_paid_locked(note_path.read_text(encoding="utf-8")), encoding="utf-8")
            locked_or_unavailable.append(
                {
                    "external_id": oid,
                    "title": cand["title"],
                    "note": str(note_path),
                    "reason": "download_task_not_created_unavailable",
                }
            )
            continue
        queued.append(
            {
                "task_id": task_id,
                "external_id": oid,
                "title": cand["title"],
                "url": share_url,
                "duration_min": duration_min,
                "spec": chosen_spec,
                "note": str(note_path),
            }
        )

    waited_tasks: list[dict[str, object]] = []
    if args.wait and not args.dry_run and queued:
        target_ids = {int(item["task_id"]) for item in queued if int(item.get("task_id") or 0) > 0}
        deadline = time.monotonic() + max(30, int(args.wait_timeout))
        while target_ids and time.monotonic() < deadline:
            t_resp = call_mcp_tool(mcp_url, "get_download_tasks", {"page": 1, "page_size": max(20, len(target_ids) * 2)})
            raw_tasks = t_resp.get("list") if isinstance(t_resp.get("list"), list) else []
            matched = [format_task_summary(t) for t in raw_tasks if isinstance(t, dict) and int(t.get("id") or 0) in target_ids]
            waited_tasks = matched
            if len(matched) == len(target_ids) and all(t["status"] in {5, 6, 7} for t in matched):
                break
            time.sleep(max(2, int(args.poll_interval)))

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "dry_run": bool(args.dry_run),
                "author": args.author,
                "batch_size_requested": batch_size,
                "queued_count": len(queued),
                "queued": queued,
                "locked_or_unavailable_count": len(locked_or_unavailable),
                "locked_or_unavailable": locked_or_unavailable,
                "skipped_existing_count": len(skipped_existing),
                "skipped_existing": skipped_existing,
                "waited_tasks": waited_tasks,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_ingest_downloads(args: argparse.Namespace, env: dict[str, str]) -> int:
    dl_dir = Path(args.download_dir).expanduser().resolve() if args.download_dir else default_download_dir(env)
    vault_raw = args.vault or env.get("OBSIDIAN_VAULT")
    videos_rel = args.videos_dir or env.get("OBSIDIAN_VIDEOS", DEFAULT_VIDEOS_DIR)
    creator_vault_dir = (
        Path(vault_raw).expanduser().resolve() / videos_rel / PLATFORM_NAME / args.author
        if vault_raw and args.author
        else None
    )

    if not dl_dir.is_dir():
        print(json.dumps({"ok": False, "error": f"download_dir_missing: {dl_dir}"}), file=sys.stderr)
        return 1

    ingested: list[dict[str, object]] = []
    skipped_invalid: list[str] = []
    active_parts = sorted(p.name for p in dl_dir.iterdir() if p.is_file() and p.suffix.lower() == ".part")

    for mp4 in sorted(dl_dir.iterdir()):
        if not mp4.is_file() or mp4.suffix.lower() != ".mp4":
            continue
        parsed_author, raw_title, _spec = parse_download_filename(mp4.name)
        author = args.author or parsed_author or "未分类博主"
        # Without --author, still match against the creator folder parsed from the downloader filename,
        # so the note gets media_local_path and the archived MP4 keeps the published date, not the download date.
        file_creator_dir = creator_vault_dir
        if file_creator_dir is None and vault_raw and parsed_author:
            candidate = Path(vault_raw).expanduser().resolve() / videos_rel / PLATFORM_NAME / parsed_author
            file_creator_dir = candidate if candidate.is_dir() else None
        if args.author and parsed_author and parsed_author != args.author:
            continue
        if not has_valid_mp4_ftyp(mp4):
            skipped_invalid.append(mp4.name)
            continue

        clean_title = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", raw_title).strip()
        date_match = re.match(r"^(\d{4}-\d{2}-\d{2})-", raw_title)
        date_prefix = date_match.group(1) if date_match else datetime.fromtimestamp(mp4.stat().st_mtime).strftime("%Y-%m-%d")

        matched_note: Path | None = None
        if file_creator_dir:
            matched_note = find_matching_skeleton_note(file_creator_dir, clean_title)
            if matched_note:
                m_date = re.match(r"^(\d{4}-\d{2}-\d{2})-", matched_note.name)
                if m_date:
                    date_prefix = m_date.group(1)

        target_dir = dl_dir / PLATFORM_NAME / author
        target_mp4 = target_dir / f"{date_prefix}-{sanitize_filename(clean_title)}.mp4"
        digest = sha256_file(mp4) if not args.dry_run else ""

        if not args.dry_run:
            target_dir.mkdir(parents=True, exist_ok=True)
            if not target_mp4.exists():
                shutil.move(str(mp4), str(target_mp4))
            if matched_note and matched_note.is_file():
                text = matched_note.read_text(encoding="utf-8")
                text = update_frontmatter_field(text, "media_local_path", str(target_mp4))
                text = update_frontmatter_field(text, "media_sha256", digest)
                if re.search(r"^transcribe_status:\s*未下载\s*$", text, re.MULTILINE):
                    text = re.sub(
                        r"^transcribe_status:\s*未下载\s*$",
                        "transcribe_status: 待转写",
                        text,
                        count=1,
                        flags=re.MULTILINE,
                    )
                matched_note.write_text(text, encoding="utf-8")

        ingested.append(
            {
                "source_name": mp4.name,
                "target_path": str(target_mp4),
                "author": author,
                "title": clean_title,
                "matched_note": str(matched_note) if matched_note else "",
                "sha256": digest,
            }
        )

    refreshed_overviews: list[dict[str, object]] = []
    if not args.dry_run and ingested and vault_raw:
        videos_root = Path(vault_raw).expanduser().resolve() / videos_rel
        touched_authors = sorted({str(item["author"]) for item in ingested if item.get("author")})
        for touched_author in touched_authors:
            if (videos_root / PLATFORM_NAME / touched_author).is_dir():
                refreshed_overviews.append(rebuild_creator_overview(videos_root, touched_author))

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "dry_run": bool(args.dry_run),
                "ingested_count": len(ingested),
                "ingested": ingested,
                "skipped_invalid_mp4": skipped_invalid,
                "in_progress_part_untouched": active_parts,
                "refreshed_overviews": refreshed_overviews,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WeChat Channels service controller & catalog/download manager.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", aliases=["status"], help="Inspect all 3 local services, MCP status, and download queue.")
    p_doc.add_argument("--json", action="store_true")

    p_start = sub.add_parser("start", help="Start en0_direct_proxy and wx_video_download and record PIDs.")
    p_start.add_argument("--no-direct-proxy", action="store_true")
    p_start.add_argument("--json", action="store_true")

    p_stop = sub.add_parser("stop", help="Stop only PIDs recorded by this skill after verifying command line.")
    p_stop.add_argument("--json", action="store_true")

    p_rc = sub.add_parser(
        "reset-wechat-cache",
        help="Remove WeChat 4.x .wxchannels-liteapp-sdk-version marker and restart wx_video_download so it refreshes LiteApp JS injection.",
    )
    p_rc.add_argument("--quit-wechat", action="store_true", help="Gracefully quit macOS WeChat via AppleScript before resetting.")
    p_rc.add_argument("--reopen-wechat", action="store_true", help="Reopen macOS WeChat after wx_video_download restarts.")
    p_rc.add_argument("--no-restart", action="store_true", help="Only remove marker file without restarting wx_video_download.")
    p_rc.add_argument("--no-direct-proxy", action="store_true", help="Do not start en0_direct_proxy during restart.")
    p_rc.add_argument("--skip-wechat-check", action="store_true", help="Skip checking if WeChat process is running (for tests).")
    p_rc.add_argument("--force", action="store_true", help="Proceed even if WeChat is still running.")
    p_rc.add_argument("--marker-path", default="", help="Override marker file path (for tests).")
    p_rc.add_argument("--json", action="store_true")

    p_sync = sub.add_parser("sync-catalog", help="Sync creator catalog to vault skeleton notes and Bases.")
    p_sync.add_argument("--author", required=True)
    p_sync.add_argument("--username", default="")
    p_sync.add_argument("--kind", choices=("live-replays", "feeds"), default="live-replays")
    p_sync.add_argument("--limit", type=int, default=10, help="Max items to sync (0 = all pages).")
    p_sync.add_argument("--from-json", default="")
    p_sync.add_argument("--vault", default="")
    p_sync.add_argument("--videos-dir", default="")
    p_sync.add_argument("--categories-json", default="")

    p_ov = sub.add_parser("rebuild-overview", help="Rebuild time & category 00_专辑总览.md and multi-view .base.")
    p_ov.add_argument("--author", required=True)
    p_ov.add_argument("--username", default="")
    p_ov.add_argument("--vault", default="")
    p_ov.add_argument("--videos-dir", default="")
    p_ov.add_argument("--categories-json", default="")
    p_ov.add_argument("--reclassify", action="store_true", help="Re-run category rules even if category is already set.")

    p_ing = sub.add_parser("ingest-downloads", help="Normalize completed WeChat UI MP4s while ignoring .part files.")
    p_ing.add_argument("--author", default="")
    p_ing.add_argument("--download-dir", default="")
    p_ing.add_argument("--vault", default="")
    p_ing.add_argument("--videos-dir", default="")
    p_ing.add_argument("--dry-run", action="store_true")

    p_dl = sub.add_parser(
        "download-batch",
        help="Verify & queue next N free undownloaded videos via local wx_video_download MCP (never bypasses paywalls).",
    )
    p_dl.add_argument("--author", required=True)
    p_dl.add_argument("--vault", default="")
    p_dl.add_argument("--videos-dir", default="")
    p_dl.add_argument("--download-dir", default="")
    p_dl.add_argument("--batch-size", type=int, default=5)
    p_dl.add_argument("--spec", default="xWT111", help="Preferred video variant spec (default compact xWT111).")
    p_dl.add_argument("--oldest-first", action="store_true")
    p_dl.add_argument("--no-mark-unavailable", action="store_true", help="Do not mark paywalled/private notes as 待解锁.")
    p_dl.add_argument("--wait", action="store_true", help="Wait until all queued tasks reach terminal status.")
    p_dl.add_argument("--wait-timeout", type=int, default=1800)
    p_dl.add_argument("--poll-interval", type=int, default=10)
    p_dl.add_argument("--dry-run", action="store_true")

    p_ds = sub.add_parser("download-status", help="Inspect active and recent wx_video_download MCP tasks (URLs redacted).")
    p_ds.add_argument("--page", type=int, default=1)
    p_ds.add_argument("--limit", type=int, default=10)

    p_cu = sub.add_parser("clip-url", help="Resolve a single WeChat Channels share/liteapp URL, create note, and download.")
    p_cu.add_argument("--url", required=True, help="Share or liteapp URL (weixin.qq.com/sph/... or liteapp.weixin.qq.com/...).")
    p_cu.add_argument("--author", default="", help="Optional creator override (auto-detected from video profile).")
    p_cu.add_argument("--vault", default="", help="Obsidian vault root.")
    p_cu.add_argument("--videos-dir", default="", help="Relative videos root inside vault.")
    p_cu.add_argument("--download-dir", default="", help="Download directory.")
    p_cu.add_argument("--spec", default="xWT111", help="Preferred variant spec (default compact xWT111).")
    p_cu.add_argument("--categories-json", default="")
    p_cu.add_argument("--wait", action="store_true", help="Poll download-status until task completes.")
    p_cu.add_argument("--wait-timeout", type=int, default=900)
    p_cu.add_argument("--poll-interval", type=int, default=5)
    p_cu.add_argument("--dry-run", action="store_true")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    env, config_file = load_effective_env()

    if args.command in {"doctor", "status"}:
        return cmd_doctor(args, env, config_file)
    if args.command == "start":
        return cmd_start(args, env)
    if args.command == "stop":
        return cmd_stop()
    if args.command == "reset-wechat-cache":
        return cmd_reset_wechat_cache(args, env)
    if args.command == "sync-catalog":
        return cmd_sync_catalog(args, env)
    if args.command == "rebuild-overview":
        return cmd_rebuild_overview(args, env)
    if args.command == "ingest-downloads":
        return cmd_ingest_downloads(args, env)
    if args.command == "download-batch":
        return cmd_download_batch(args, env)
    if args.command == "download-status":
        return cmd_download_status(args, env)
    if args.command == "clip-url":
        return cmd_clip_url(args, env)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
