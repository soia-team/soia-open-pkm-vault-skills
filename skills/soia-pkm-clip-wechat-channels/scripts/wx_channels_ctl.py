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
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name).strip()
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


def ensure_creator_bases(videos_root: Path, author: str, username: str = "") -> Path:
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
                    "    name: 全部回放",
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
                    f"title: {author} · 视频号专辑总览",
                    f"platform: {PLATFORM_NAME}",
                    f"author: {author}",
                    f'account_id: "{username}"',
                    f"updated: {datetime.now().strftime('%Y-%m-%d')}",
                    "---",
                    "",
                    f"# {author} · 视频号专辑",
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
    return creator_dir


def find_existing_external_ids(creator_dir: Path) -> set[str]:
    found: set[str] = set()
    for md in creator_dir.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r'^external_id:\s*"?([^"\n]+)"?', text, re.MULTILINE)
        if match:
            found.add(match.group(1).strip())
    return found


def normalize_catalog_item(raw: dict[str, object], default_kind: str) -> dict[str, object]:
    item_id = str(raw.get("id") or raw.get("oid") or raw.get("objectId") or "").strip()
    title = str(raw.get("title") or raw.get("description") or "").strip() or f"未命名-{item_id[-6:]}"
    price = int(raw.get("price_wecoin") or raw.get("wecoinAmount") or raw.get("price") or 0)
    access = str(raw.get("access") or ("收费专享" if price > 0 else "免费"))
    is_paid = access == "收费专享" or price > 0
    published = str(raw.get("published_at") or "").strip()
    if not published and raw.get("createTime"):
        try:
            published = datetime.fromtimestamp(int(raw["createTime"])).strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError, OSError):
            published = now_stamp()
    if not published:
        published = now_stamp()
    duration_min = float(raw.get("duration_min") or 0.0)
    if duration_min <= 0 and raw.get("duration"):
        dur_raw = float(raw["duration"])
        duration_min = round(dur_raw / 60000.0 if dur_raw > 10000 else dur_raw / 60.0, 1)
    share_url = sanitize_share_url(str(raw.get("url") or raw.get("feedH5Url") or ""))
    return {
        "external_id": item_id,
        "title": title,
        "content_kind": str(raw.get("content_kind") or default_kind),
        "access": "收费专享" if is_paid else "免费",
        "price_wecoin": price,
        "transcribe_status": "待解锁" if is_paid else "未下载",
        "published_at": published,
        "duration_min": round(duration_min, 1),
        "url": share_url,
    }


def render_skeleton_note(author: str, item: dict[str, object]) -> str:
    safe_title = str(item["title"]).replace('"', '\\"')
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
            f'external_id: "{item["external_id"]}"',
            f'url: "{item["url"]}"',
            f"published_at: {item['published_at']}",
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

    report = {
        "checked_at": now_rfc3339(),
        "config_file_found": bool(config_file),
        "wx_channels_home_exists": wx_home.is_dir(),
        "wx_binary_exists": (wx_home / "wx_video_download").is_file(),
        "services": {
            "en0_direct_proxy": {"port": direct_port, "listening": tcp_port_open(direct_port)},
            "wx_video_download_proxy": {"port": proxy_port, "listening": tcp_port_open(proxy_port)},
            "wx_video_download_mcp": {"port": mcp_port, "listening": mcp_listening, "status": wx_status},
            "soiadeck_omlx": probe_omlx(omlx_url),
        },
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
        raw_items = loaded if isinstance(loaded, list) else loaded.get("items", loaded.get("list", []))
    else:
        mcp_url = env.get("WX_CHANNELS_MCP_URL", DEFAULT_MCP_URL)
        tool = "get_wxchannels_live_replays" if args.kind == "live-replays" else "get_wxchannels_feed_list"
        resp = call_mcp_tool(mcp_url, tool, {"username": args.username})
        raw_items = resp.get("list", resp.get("items", [])) if isinstance(resp, dict) else []

    creator_dir = ensure_creator_bases(videos_root, args.author, username=args.username)
    existing_ids = find_existing_external_ids(creator_dir)
    default_kind = "直播回放" if args.kind == "live-replays" else "短视频"

    created: list[str] = []
    skipped = 0
    paid_locked = 0
    for raw in raw_items[: args.limit]:
        if not isinstance(raw, dict):
            continue
        item = normalize_catalog_item(raw, default_kind)
        if item["external_id"] and item["external_id"] in existing_ids:
            skipped += 1
            continue
        if item["access"] == "收费专享":
            paid_locked += 1
        pub = str(item["published_at"])
        date_prefix = pub[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", pub) else datetime.now().strftime("%Y-%m-%d")
        note_dir = creator_dir / date_prefix[:4] / date_prefix[5:7]
        note_dir.mkdir(parents=True, exist_ok=True)
        note_path = note_dir / f"{date_prefix}-视频号-{sanitize_filename(str(item['title']))}.md"
        if note_path.exists():
            skipped += 1
            continue
        note_path.write_text(render_skeleton_note(args.author, item), encoding="utf-8")
        created.append(note_path.name)
        if item["external_id"]:
            existing_ids.add(str(item["external_id"]))

    print(
        json.dumps(
            {
                "checked_at": now_rfc3339(),
                "ok": True,
                "author": args.author,
                "created_count": len(created),
                "skipped_count": skipped,
                "paid_locked_count": paid_locked,
                "created_notes": created,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def find_matching_skeleton_note(creator_dir: Path, title: str) -> Path | None:
    if not creator_dir.is_dir():
        return None
    norm = re.sub(r"\s+", "", title).lower()
    for md in sorted(creator_dir.rglob("*.md"), reverse=True):
        if md.name == "00_专辑总览.md" or md.name.endswith("-深度整理.md"):
            continue
        stem_norm = re.sub(r"\s+", "", md.stem).lower()
        if norm and norm in stem_norm:
            return md
    return None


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
        if args.author and parsed_author and parsed_author != args.author:
            continue
        if not has_valid_mp4_ftyp(mp4):
            skipped_invalid.append(mp4.name)
            continue

        clean_title = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", raw_title).strip()
        date_match = re.match(r"^(\d{4}-\d{2}-\d{2})-", raw_title)
        date_prefix = date_match.group(1) if date_match else datetime.fromtimestamp(mp4.stat().st_mtime).strftime("%Y-%m-%d")

        matched_note: Path | None = None
        if creator_vault_dir:
            matched_note = find_matching_skeleton_note(creator_vault_dir, clean_title)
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
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WeChat Channels service controller & catalog/download manager.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect all 3 local services, MCP status, and download queue.")
    p_doc.add_argument("--json", action="store_true")

    p_start = sub.add_parser("start", help="Start en0_direct_proxy and wx_video_download and record PIDs.")
    p_start.add_argument("--no-direct-proxy", action="store_true")
    p_start.add_argument("--json", action="store_true")

    p_stop = sub.add_parser("stop", help="Stop only PIDs recorded by this skill after verifying command line.")
    p_stop.add_argument("--json", action="store_true")

    p_sync = sub.add_parser("sync-catalog", help="Sync creator catalog to vault skeleton notes and Bases.")
    p_sync.add_argument("--author", required=True)
    p_sync.add_argument("--username", default="")
    p_sync.add_argument("--kind", choices=("live-replays", "feeds"), default="live-replays")
    p_sync.add_argument("--limit", type=int, default=10)
    p_sync.add_argument("--from-json", default="")
    p_sync.add_argument("--vault", default="")
    p_sync.add_argument("--videos-dir", default="")

    p_ing = sub.add_parser("ingest-downloads", help="Normalize completed WeChat UI MP4s while ignoring .part files.")
    p_ing.add_argument("--author", default="")
    p_ing.add_argument("--download-dir", default="")
    p_ing.add_argument("--vault", default="")
    p_ing.add_argument("--videos-dir", default="")
    p_ing.add_argument("--dry-run", action="store_true")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    env, config_file = load_effective_env()

    if args.command == "doctor":
        return cmd_doctor(args, env, config_file)
    if args.command == "start":
        return cmd_start(args, env)
    if args.command == "stop":
        return cmd_stop()
    if args.command == "sync-catalog":
        return cmd_sync_catalog(args, env)
    if args.command == "ingest-downloads":
        return cmd_ingest_downloads(args, env)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
