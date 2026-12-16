#!/usr/bin/env python3
"""
archive_x.py — Archive an X (Twitter) tweet / thread / Article into Obsidian vault.

Data source: api.fxtwitter.com (public, no auth required).

Usage:
    python3 archive_x.py <X URL>
    python3 archive_x.py <X URL> --force                # Force overwrite if archived
    python3 archive_x.py <X URL> --vault /path/to/vault # Override vault path
    python3 archive_x.py <X URL> --articles-dir <articles-subdir>

Environment variables (alternative to --vault):
    OBSIDIAN_VAULT     Path to your Obsidian vault
    OBSIDIAN_ARTICLES  Subdirectory within vault for archived articles
                       (defaults to "Articles")

Private config is auto-loaded from SOIA_PKM_CLIP_X_CONFIG_FILE or the
skill-specific config.yml. Do not store secrets in the vault or committed skill repo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

from clip_x_env import env_source_hint, load_private_env

CST = timezone(timedelta(hours=8))

URL_RE = re.compile(
    r"https?://(?:mobile\.)?(?:x|twitter|fxtwitter)\.com/([^/]+)/(?:status|article)/(\d+)",
    re.IGNORECASE,
)

DEFAULT_ARTICLES_DIR = "Articles"
FALLBACK_ARTICLES_WARNING = (
    "WARN: 未找到 articles 目录配置（--articles-dir / OBSIDIAN_ARTICLES / config.yml），"
    "已落默认 Articles/——该目录不是本 vault 的正式归档位，请确认或配置"
)


def looks_like_vault(path: Path) -> bool:
    return (path / ".obsidian").is_dir() or (path / "AGENTS.md").is_file()


def discover_vault_from_cwd() -> Path | None:
    """Find a vault by walking up from the current working directory.

    Many AI CLIs run non-login shells, so shell startup exports may be absent. When
    the agent is already inside the vault, cwd-based discovery is more reliable
    than asking it to rediscover shell startup behavior.
    """
    cur = Path.cwd().resolve()
    for p in (cur, *cur.parents):
        if looks_like_vault(p):
            return p
    return None


def resolve_vault(cli_vault: str | None) -> Path:
    """Resolve the vault path from CLI arg, env var, or cwd discovery."""
    if cli_vault:
        p = Path(cli_vault).expanduser().resolve()
    else:
        env = os.environ.get("OBSIDIAN_VAULT")
        if env:
            p = Path(env).expanduser().resolve()
        else:
            p = discover_vault_from_cwd()
            if not p:
                print("❌ No vault path found.", file=sys.stderr)
                print("   Fix: run from the vault root, set OBSIDIAN_VAULT, or pass --vault <path>.", file=sys.stderr)
                print(f"   Private env sources checked: {env_source_hint()}.", file=sys.stderr)
                sys.exit(1)
            print(f"ℹ️  Auto-detected vault from cwd: {p}", file=sys.stderr)
    if not p.exists() or not p.is_dir():
        print(f"❌ Vault path does not exist: {p}", file=sys.stderr)
        sys.exit(1)
    return p


def resolve_article_root(vault: Path, cli_articles_dir: str | None = None) -> Path:
    sub = cli_articles_dir or os.environ.get("OBSIDIAN_ARTICLES")
    if sub:
        return vault / sub
    print(FALLBACK_ARTICLES_WARNING, file=sys.stderr)
    return vault / DEFAULT_ARTICLES_DIR


def parse_url(url: str) -> tuple[str, str]:
    m = URL_RE.search(url.strip())
    if not m:
        raise SystemExit(f"❌ Not a valid X URL: {url}")
    return m.group(1), m.group(2)


def http_get_json(url: str, timeout: int = 15) -> dict | None:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 soia-pkm-clip-x/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        print(f"  ⚠️ HTTP {e.code}: {url}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"  ⚠️ {type(e).__name__}: {e}", file=sys.stderr)
        return None


def fetch_tweet(handle: str, status_id: str) -> dict | None:
    return http_get_json(f"https://api.fxtwitter.com/{handle}/status/{status_id}")


def walk_thread(handle: str, status_id: str, max_depth: int = 50) -> list[dict]:
    """Walk back through replying_to chain to get full self-thread."""
    chain: list[dict] = []
    cur_h, cur_id = handle, status_id
    visited = set()
    for _ in range(max_depth):
        if cur_id in visited:
            break
        visited.add(cur_id)
        try:
            resp = fetch_tweet(cur_h, cur_id)
        except Exception:
            break
        if not resp or resp.get("code") != 200:
            break
        t = resp.get("tweet") or {}
        if not isinstance(t, dict):
            break
        chain.append(t)
        replying = t.get("replying_to_status")
        if not replying or not isinstance(replying, dict):
            break
        author_obj = replying.get("author")
        prev_handle = (
            author_obj.get("screen_name") if isinstance(author_obj, dict) else None
        )
        prev_id = replying.get("id")
        cur_author = t.get("author") or {}
        cur_handle = (
            cur_author.get("screen_name") if isinstance(cur_author, dict) else None
        )
        if not prev_id or not prev_handle or prev_handle != cur_handle:
            break
        cur_h, cur_id = prev_handle, str(prev_id)
    chain.reverse()
    return chain


def apply_inline_markup(
    text: str,
    inline_style_ranges: list[dict],
    entity_ranges: list[dict],
    entity_map: dict,
) -> str:
    """Apply Draft.js inlineStyleRanges (BOLD/ITALIC) and LINK entityRanges to Markdown."""
    if not text:
        return text

    n = len(text)
    bold = [False] * n
    italic = [False] * n
    for r in inline_style_ranges or []:
        style = r.get("style", "")
        offset = r.get("offset", 0)
        length = r.get("length", 0)
        end = min(offset + length, n)
        if style.upper() == "BOLD":
            for i in range(offset, end):
                bold[i] = True
        elif style.upper() == "ITALIC":
            for i in range(offset, end):
                italic[i] = True

    # link_url[i] holds the target URL when position i sits inside a LINK entity span
    link_url: list[str | None] = [None] * n
    for r in entity_ranges or []:
        ent = entity_map.get(str(r.get("key"))) or {}
        if ent.get("type") != "LINK":
            continue
        url = (ent.get("data") or {}).get("url")
        if not url:
            continue
        offset = r.get("offset", 0)
        length = r.get("length", 0)
        end = min(offset + length, n)
        for i in range(offset, end):
            link_url[i] = url

    result: list[str] = []
    prev_b, prev_i, prev_link = False, False, None
    for idx, ch in enumerate(text):
        cur_b, cur_i, cur_link = bold[idx], italic[idx], link_url[idx]
        # close in reverse nesting order: italic, bold, link
        if prev_i and not cur_i:
            result.append("*")
        if prev_b and not cur_b:
            result.append("**")
        if prev_link and cur_link != prev_link:
            result.append(f"]({prev_link})")
        # open in nesting order: link, bold, italic
        if cur_link and cur_link != prev_link:
            result.append("[")
        if cur_b and not prev_b:
            result.append("**")
        if cur_i and not prev_i:
            result.append("*")
        result.append(ch)
        prev_b, prev_i, prev_link = cur_b, cur_i, cur_link
    if prev_i:
        result.append("*")
    if prev_b:
        result.append("**")
    if prev_link:
        result.append(f"]({prev_link})")
    return "".join(result)


def render_atomic_block(
    entity_ranges: list[dict], entity_map: dict, media_by_id: dict, source_url: str
) -> str | None:
    """Render the entity behind an `atomic` block: code (MARKDOWN), DIVIDER, or MEDIA.

    Atomic blocks carry no real text of their own (just a placeholder space) —
    the actual content lives in content.entityMap, keyed by the block's entityRanges.
    """
    for r in entity_ranges or []:
        ent = entity_map.get(str(r.get("key"))) or {}
        typ = ent.get("type")
        data = ent.get("data") or {}
        if typ == "DIVIDER":
            return "---"
        if typ == "MARKDOWN":
            md = data.get("markdown", "")
            return md.rstrip() if md else None
        if typ == "MEDIA":
            images = []
            for item in data.get("mediaItems") or []:
                media = media_by_id.get(str(item.get("mediaId")))
                url = ((media or {}).get("media_info") or {}).get("original_img_url")
                if url:
                    images.append(f"![]({url})")
            if images:
                return "\n\n".join(images)
            # couldn't resolve a direct URL — point back to the source instead of a silent gap
            return f"*[图片：见原文]({source_url})*" if source_url else None
    return None


def render_article_blocks(
    blocks: list[dict], entity_map: dict, media_by_id: dict, source_url: str = ""
) -> str:
    out: list[str] = []
    for b in blocks:
        raw_text = (b.get("text") or "").rstrip()
        typ = b.get("type", "unstyled")
        entity_ranges = b.get("entityRanges") or []

        if typ == "atomic":
            rendered = render_atomic_block(entity_ranges, entity_map, media_by_id, source_url)
            if rendered:
                out.append(rendered)
            continue

        if not raw_text and typ in ("unstyled", "header-one", "header-two", "header-three", "header-four"):
            continue
        if re.fullmatch(r"MPH_MARKER_\d+", raw_text):
            # internal fxtwitter placeholder token, not authored content
            continue
        inline_styles = b.get("inlineStyleRanges") or []
        text = apply_inline_markup(raw_text, inline_styles, entity_ranges, entity_map)
        if typ == "header-one":
            out.append(f"\n## {text}\n")
        elif typ == "header-two":
            out.append(f"\n## {text}\n")
        elif typ == "header-three":
            out.append(f"\n### {text}\n")
        elif typ == "header-four":
            out.append(f"\n#### {text}\n")
        elif typ == "unordered-list-item":
            out.append(f"- {text}")
        elif typ == "ordered-list-item":
            out.append(f"1. {text}")
        elif typ == "blockquote":
            for line in text.split("\n"):
                out.append(f"> {line}")
        else:
            out.append(text)
    return "\n\n".join(out)


def render_thread(chain: list[dict]) -> str:
    parts: list[str] = []
    for i, t in enumerate(chain, 1):
        text = expanded_tweet_text(t)
        media = t.get("media") or {}
        for m in (media.get("photos") or []):
            if isinstance(m, dict):
                text += f"\n\n![]({m.get('url','')})"
        parts.append(
            f"**[{i}/{len(chain)}]** {text}" if len(chain) > 1 else text
        )
    return "\n\n---\n\n".join(parts)


def render_single(tweet: dict) -> str:
    text = expanded_tweet_text(tweet)
    media = tweet.get("media") or {}
    if isinstance(media, dict):
        for m in (media.get("photos") or []):
            if isinstance(m, dict):
                text += f"\n\n![]({m.get('url','')})"
    return text


def expanded_tweet_text(tweet: dict) -> str:
    """Return tweet text with FxTwitter facet short links expanded.

    X stores link display text as ``t.co`` while exposing the canonical target
    in ``raw_text.facets[].replacement``.  Prefer that replacement so archived
    notes remain useful when the short-link redirect changes or expires.
    """
    raw = tweet.get("raw_text") or {}
    text = (raw.get("text") or tweet.get("text") or "").strip()
    for facet in raw.get("facets") or []:
        if not isinstance(facet, dict) or facet.get("type") != "url":
            continue
        original = facet.get("original")
        replacement = facet.get("replacement") or facet.get("expanded_url")
        if original and replacement and original in text:
            text = text.replace(original, replacement, 1)
    return text


def collect_media(tweets: list[dict], article: dict | None = None) -> list[dict]:
    """Collect tweet media and X Article ``media_entities``.

    Articles keep their images outside the ordinary tweet ``media`` object.
    De-duplicate URLs because some API responses expose an asset in both
    locations.
    """
    media: list[dict] = []
    seen_urls: set[str] = set()

    def append(item: dict) -> None:
        url = str(item.get("url") or "")
        if url and url in seen_urls:
            return
        if url:
            seen_urls.add(url)
        media.append(item)

    for t in tweets:
        m = t.get("media") or {}
        if not isinstance(m, dict):
            continue
        for p in (m.get("photos") or []):
            if isinstance(p, dict):
                append({"type": "image", "url": p.get("url", "")})
        for v in (m.get("videos") or []):
            if isinstance(v, dict):
                append({
                    "type": "video",
                    "url": v.get("url", ""),
                    "thumbnail": v.get("thumbnail_url", ""),
                })
        mosaic = m.get("mosaic")
        mosaic_items = (
            mosaic
            if isinstance(mosaic, list)
            else ([mosaic] if isinstance(mosaic, dict) else [])
        )
        for g in mosaic_items:
            if not isinstance(g, dict):
                continue
            fmts = g.get("formats")
            if isinstance(fmts, dict):
                append({
                    "type": "mosaic",
                    "url": fmts.get("jpeg") or fmts.get("webp") or "",
                })

    cover_info = (((article or {}).get("cover_media") or {}).get("media_info") or {})
    if isinstance(cover_info, dict):
        cover_img = cover_info.get("original_img_url")
        cover_vid = cover_info.get("original_video_url")
        cover_url = cover_img or cover_vid
        if cover_url:
            append({"type": "video" if cover_vid and not cover_img else "image", "url": cover_url})

    for entity in (article or {}).get("media_entities") or []:
        if not isinstance(entity, dict):
            continue
        info = entity.get("media_info") or {}
        if not isinstance(info, dict):
            continue
        image_url = info.get("original_img_url")
        video_url = info.get("original_video_url")
        url = image_url or video_url
        if not url:
            continue
        append({"type": "video" if video_url and not image_url else "image", "url": url})
    return media


def archive_month_dir(article_root: Path, dt: datetime) -> Path:
    """Return the canonical ``<articles>/<YYYY>/<MM>/`` directory."""
    return article_root / f"{dt.year:04d}" / f"{dt.month:02d}"


def clean_title_text(raw: str) -> str:
    """Strip trailing t.co short links from tweet first-line titles."""
    cleaned = re.sub(r"\s*https?://t\.co/\S+", "", raw or "").strip()
    return cleaned or (raw or "").strip()


def is_image_heavy_post(
    raw_text: str,
    media: list[dict],
    threshold_chars: int = 200,
    min_images: int = 2,
) -> bool:
    """Return True when a post has short text plus multiple images (e.g. infographic cards)."""
    image_count = sum(1 for m in media if isinstance(m, dict) and m.get("type") == "image")
    if image_count < min_images:
        return False
    stripped = re.sub(r"https?://\S+", "", raw_text or "")
    stripped = re.sub(r"\s+", "", stripped)
    return len(stripped) < threshold_chars


def guess_image_ext(url: str) -> str:
    """Infer a safe image file extension from URL path or query format."""
    parsed = urllib.parse.urlparse(url or "")
    qs = urllib.parse.parse_qs(parsed.query)
    fmt = (qs.get("format") or [""])[0].lower()
    if fmt in ("jpg", "jpeg", "png", "webp", "gif"):
        return ".jpg" if fmt == "jpeg" else f".{fmt}"
    ext = Path(parsed.path).suffix.lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


def download_image(url: str, dest: Path, timeout: int = 20) -> bool:
    """Download a remote image to ``dest`` using stdlib urllib."""
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 soia-pkm-clip-x/1.2"}
    )
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
        if not data:
            return False
        dest.write_bytes(data)
        return True
    except Exception as e:
        print(f"  ⚠️ Image download failed ({url}): {e}", file=sys.stderr)
        return False


def localize_images(
    body: str,
    media: list[dict],
    month_dir: Path,
    asset_subdir: str,
    downloader=download_image,
) -> tuple[str, list[dict], list[Path]]:
    """Download image assets into ``<month_dir>/_配图/<asset_subdir>/`` and rewrite Markdown links."""
    asset_dir = month_dir / "_配图" / asset_subdir
    local_paths: list[Path] = []
    updated_media: list[dict] = []
    img_idx = 0
    for item in media:
        m = dict(item)
        if m.get("type") == "image" and m.get("url"):
            img_idx += 1
            ext = guess_image_ext(m["url"])
            filename = f"{img_idx:02d}{ext}"
            dest = asset_dir / filename
            if downloader(m["url"], dest):
                rel_ref = f"_配图/{asset_subdir}/{filename}"
                m["local"] = rel_ref
                body = body.replace(m["url"], rel_ref)
                local_paths.append(dest)
        updated_media.append(m)
    return body, updated_media, local_paths


def run_vision_ocr(image_path: Path, timeout: int = 45) -> str | None:
    """Extract text from an image via macOS native Vision OCR (zero third-party Python deps)."""
    if sys.platform != "darwin":
        return None
    swift_bin = shutil.which("swift")
    helper = Path(__file__).resolve().parent / "vision_ocr.swift"
    if not swift_bin or not helper.is_file():
        return None
    try:
        proc = subprocess.run(
            [swift_bin, str(helper), str(image_path)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()
    except Exception:
        return None


def run_windows_ocr(image_path: Path, timeout: int = 45) -> str | None:
    """Extract text via Windows 10/11 built-in WinRT OcrEngine (zero extra installs)."""
    if sys.platform != "win32":
        return None
    ps_bin = shutil.which("powershell") or shutil.which("pwsh")
    if not ps_bin:
        return None
    ps_script = (
        "$ErrorActionPreference='Stop';"
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];"
        "function Await($op,$t){$m=$asTask.MakeGenericMethod($t);$task=$m.Invoke($null,@($op));$task.Wait();return $task.Result};"
        "[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]|Out-Null;"
        "[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]|Out-Null;"
        "[Windows.Media.Ocr.OcrEngine,Windows.Media.Ocr,ContentType=WindowsRuntime]|Out-Null;"
        "$f=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($args[0])) ([Windows.Storage.StorageFile]);"
        "$s=Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]);"
        "$d=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder]);"
        "$b=Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]);"
        "$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages();"
        "if(-not $e){exit 2};"
        "$r=Await ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult]);"
        "$r.Lines | ForEach-Object { $_.Text }"
    )
    try:
        proc = subprocess.run(
            [ps_bin, "-NoProfile", "-Command", ps_script, str(image_path)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return proc.stdout.strip() or None
    except Exception:
        return None


def run_tesseract_ocr(image_path: Path, timeout: int = 45) -> str | None:
    """Cross-platform fallback OCR via system ``tesseract`` CLI (Linux/Windows/macOS)."""
    tess_bin = shutil.which("tesseract")
    if not tess_bin:
        return None
    for lang_arg in ("chi_sim+eng", "eng"):
        try:
            proc = subprocess.run(
                [tess_bin, str(image_path), "stdout", "-l", lang_arg],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception:
            return None
    return None


def run_local_ocr(image_path: Path, timeout: int = 45) -> str | None:
    """Cross-platform local OCR chain: macOS Vision -> Windows WinRT -> tesseract."""
    for runner in (run_vision_ocr, run_windows_ocr, run_tesseract_ocr):
        result = runner(image_path, timeout=timeout)
        if result:
            return result
    return None


def build_image_ocr_section(
    image_paths: list[Path],
    ui_lang: str = "zh",
    ocr_runner=run_local_ocr,
) -> tuple[str, int]:
    """Build a Markdown section containing OCR text extracted from localized images."""
    if not image_paths:
        return "", 0
    heading = "Image Text (OCR)" if ui_lang == "en" else "图片文字解析（OCR）"
    page_prefix = "Image" if ui_lang == "en" else "图"
    blocks: list[str] = []
    recognized = 0
    for idx, img_path in enumerate(image_paths, 1):
        text = ocr_runner(img_path)
        if text:
            recognized += 1
            blocks.append(f"### {page_prefix} {idx}\n\n{text}")
    if not blocks:
        fallback = (
            "<!-- OCR unavailable on this platform; ask AI to transcribe images via vision -->"
            if ui_lang == "en"
            else "<!-- 当前环境不支持本地 OCR，请让 AI 使用视觉能力逐页转录图片文字 -->"
        )
        return f"\n## {heading}\n\n{fallback}\n", 0
    return f"\n## {heading}\n\n" + "\n\n".join(blocks) + "\n", recognized


def sanitize_title_for_filename(title: str, limit: int = 50) -> str:
    # filesystem-illegal chars + separator-like punctuation (colon/semicolon,
    # half- and full-width) — these join two meaningful phrases, so replace
    # with a dash rather than deleting (deleting would merge the phrases
    # into one confusing run, e.g. "A：B" -> "AB" instead of "A-B")
    title = re.sub(r'[/\\:*?"<>|：；;]+', "-", title)
    # wrapping punctuation (brackets/quotes) — safe to strip since they
    # enclose rather than separate text
    title = re.sub(
        r"[（）()\[\]【】.,，。！!?？\"'""'']+", "", title
    )
    # emoji (supplementary plane)
    title = re.sub(r"[\U00010000-\U0010ffff]", "", title)
    # whitespace
    title = re.sub(r"\s+", "-", title.strip())
    # collapse dashes
    title = re.sub(r"-+", "-", title)
    return title[:limit].rstrip("-")


def detect_language(text: str, hint: str | None) -> str:
    if hint and hint not in (None, "", "und"):
        return hint
    if not text:
        return "und"
    # Japanese: kana takes precedence over CJK Han
    hira = sum(1 for ch in text if "぀" <= ch <= "ゟ")
    kata = sum(1 for ch in text if "゠" <= ch <= "ヿ")
    if (hira + kata) / max(len(text), 1) > 0.05:
        return "ja"
    # Korean: Hangul
    hangul = sum(1 for ch in text if "가" <= ch <= "힯")
    if hangul / max(len(text), 1) > 0.1:
        return "ko"
    # Chinese
    cn = sum(1 for ch in text if "一" <= ch <= "鿿")
    if cn / max(len(text), 1) > 0.15:
        return "zh"
    if re.search(r"[a-zA-Z]", text):
        return "en"
    return "und"


def find_existing_archive(article_root: Path, status_id: str) -> Path | None:
    if not article_root.exists():
        return None
    matches: list[Path] = []
    for f in article_root.rglob("*.md"):
        if "_template" in f.parts or "_templates" in f.parts or "_MOC" in f.parts:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except Exception:
            continue
        m = re.search(r"^url:\s*(.+)$", text, re.MULTILINE)
        if m and f"/status/{status_id}" in m.group(1):
            matches.append(f)
    if not matches:
        return None
    # A translated companion inherits the source URL.  Prefer the canonical
    # source card when both exist, so re-archive/skip reports point to the
    # original rather than a derived ``-中文版`` file.
    matches.sort(key=lambda p: ("中文版" in p.stem or "译文" in p.stem, str(p)))
    return matches[0]


def extract_preserved_fields(existing_path: Path | None) -> dict:
    """Pull hand-filled topics/people/summary out of an already-archived file
    so --force (re-running to pick up a script fix) doesn't wipe out curation
    work a human or AI did after the first archive.
    """
    preserved = {"topics": None, "people": None, "summary": None}
    if not existing_path or not existing_path.exists():
        return preserved
    try:
        text = existing_path.read_text(encoding="utf-8")
    except Exception:
        return preserved

    fm_match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if fm_match:
        fm = fm_match.group(1)
        for key in ("topics", "people"):
            m = re.search(rf"^{key}:\s*\n((?:  - .*\n?)+)", fm, re.MULTILINE)
            if m:
                preserved[key] = f"{key}:\n" + m.group(1).rstrip("\n")
                continue
            m = re.search(rf"^{key}:\s*(\[.+?\])\s*$", fm, re.MULTILINE)
            if m and m.group(1).strip() != "[]":
                preserved[key] = f"{key}: {m.group(1)}"

    m = re.search(r"##\s*(?:摘要|Summary)\s*\n\n(.*?)\n\n##", text, re.DOTALL)
    if m:
        body = m.group(1).strip()
        if body and not body.startswith("<!--"):
            preserved["summary"] = body

    return preserved


def build_frontmatter(
    tweet: dict,
    chain: list[dict],
    is_article: bool,
    captured_at_str: str,
    published_at_str: str,
    media: list[dict],
    lang: str,
    preserved: dict | None = None,
) -> str:
    author = tweet["author"]
    article = tweet.get("article") or {}
    quoted = tweet.get("quote") or {}
    preserved = preserved or {}

    lines = [
        "---",
        "tags: [文章摘抄]",
        "source: X",
        f"url: {tweet['url']}",
        f"author: {author.get('name','')}",
        f'handle: "@{author.get("screen_name","")}"',
        f"published_at: {published_at_str}",
        f"captured_at: {captured_at_str}",
        f"language: {lang}",
        f"type: {'article' if is_article else ('thread' if len(chain) > 1 else 'tweet')}",
        preserved.get("topics") or "topics: []",
        preserved.get("people") or "people: []",
    ]
    if media:
        lines.append("media:")
        for m in media:
            lines.append(f"  - type: {m['type']}")
            lines.append(f"    url: {m['url']}")
            if m.get("local"):
                lines.append(f"    local: {m['local']}")
    else:
        lines.append("media: 0")
    if quoted:
        qa = quoted.get("author", {})
        qtext = (
            (quoted.get("text") or "")
            .replace("\n", " ")
            .replace('"', "'")[:200]
        )
        lines.append("quoted_tweet:")
        lines.append(f"  url: {quoted.get('url','')}")
        lines.append(f"  author: {qa.get('screen_name','')}")
        lines.append(f'  text: "{qtext}"')
    lines.append("content_complete: true")
    if is_article:
        lines.append(f'article_id: "{article.get("id","")}"')
        preview = (
            (article.get("preview_text") or "")
            .replace("\n", " ")
            .replace('"', "'")[:200]
        )
        lines.append(f'preview_text: "{preview}"')
    if len(chain) > 1:
        lines.append(f'thread_root_id: "{chain[0].get("id","")}"')
        lines.append(f"thread_count: {len(chain)}")
    lines.append("metrics:")
    lines.append(f"  views: {tweet.get('views',0)}")
    lines.append(f"  likes: {tweet.get('likes',0)}")
    lines.append(f"  bookmarks: {tweet.get('bookmarks',0)}")
    lines.append(f"  retweets: {tweet.get('retweets',0)}")
    lines.append(f"  replies: {tweet.get('replies',0)}")
    lines.append(f"  quotes: {tweet.get('quotes',0)}")
    lines.append("---")
    return "\n".join(lines)


def main():
    load_private_env()

    ap = argparse.ArgumentParser(description="Archive X tweet/thread/Article into Obsidian vault.")
    ap.add_argument("url", nargs="?", help="X URL (x.com / twitter.com / fxtwitter.com)")
    ap.add_argument("--force", action="store_true", help="Force re-archive even if already exists")
    ap.add_argument("--vault", help="Path to Obsidian vault (overrides OBSIDIAN_VAULT env)")
    ap.add_argument("--articles-dir", help="Article archive dir relative to vault (overrides OBSIDIAN_ARTICLES)")
    ap.add_argument(
        "--download-images",
        action="store_true",
        help="Download tweet/article images into <month>/_配图/ and rewrite links to local paths",
    )
    ap.add_argument(
        "--ocr",
        action="store_true",
        help="Run cross-platform local OCR on downloaded images (implies --download-images; macOS Vision / WinRT / tesseract)",
    )
    args = ap.parse_args()

    if not args.url:
        ap.print_help()
        sys.exit(1)

    vault = resolve_vault(args.vault)
    article_root = resolve_article_root(vault, args.articles_dir)

    handle, status_id = parse_url(args.url)

    existing = find_existing_archive(article_root, status_id)
    if existing and not args.force:
        rel = existing.relative_to(vault)
        print(f"⚠️  Already archived: {rel}", file=sys.stderr)
        print(f"   Author: @{handle}  Status ID: {status_id}", file=sys.stderr)
        print(f"   Use --force to re-archive (will overwrite topics/people)", file=sys.stderr)
        print(f"SKIP: {rel}")
        sys.exit(0)

    if existing and args.force:
        print(f"⚠️  Force-overwriting: {existing.relative_to(vault)}", file=sys.stderr)

    preserved = extract_preserved_fields(existing)

    print(f"📖 Fetching @{handle} / {status_id}", file=sys.stderr)

    resp = fetch_tweet(handle, status_id)
    if not resp or resp.get("code") != 200:
        code = resp.get("code") if resp else "N/A"
        print(f"❌ fxtwitter failed (code={code})", file=sys.stderr)
        sys.exit(2)

    tweet = resp["tweet"]
    article = tweet.get("article") or {}
    is_article = bool(article)

    # thread walk
    if tweet.get("replying_to_status") and not is_article:
        chain = walk_thread(handle, status_id)
        if not chain:
            chain = [tweet]
    else:
        chain = [tweet]
    root = chain[0] if chain else tweet

    # timestamps
    ts = root.get("created_timestamp", 0)
    dt_cst = (
        datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(CST)
        if ts
        else datetime.now(CST)
    )
    published_at_str = dt_cst.strftime("%Y-%m-%d %H:%M")
    captured_at_str = datetime.now(CST).strftime("%Y-%m-%d %H:%M")

    # title
    if is_article:
        title_raw = article.get("title", "").strip()
    elif len(chain) > 1:
        title_raw = (
            chain[0].get("raw_text", {}).get("text")
            or chain[0].get("text", "")
        ).strip().split("\n")[0]
    else:
        title_raw = (
            tweet.get("raw_text", {}).get("text") or tweet.get("text", "")
        ).strip().split("\n")[0]
    title_raw = clean_title_text(title_raw) or f"@{handle}-{status_id}"

    fn_title = sanitize_title_for_filename(title_raw, 50)
    filename = f"{dt_cst.strftime('%Y-%m-%d')}-X-{handle}-{fn_title}.md"

    # body
    if is_article:
        content = article.get("content", {})
        blocks = content.get("blocks", [])
        entity_map = {
            str(e["key"]): e["value"]
            for e in content.get("entityMap", [])
            if isinstance(e, dict)
        }
        media_by_id = {
            str(m["media_id"]): m
            for m in article.get("media_entities", [])
            if isinstance(m, dict)
        }
        body = render_article_blocks(blocks, entity_map, media_by_id, tweet.get("url", ""))
        body_meta = f"X Article ({len(blocks)} blocks)"
    elif len(chain) > 1:
        body = render_thread(chain)
        body_meta = f"thread ({len(chain)} tweets)"
    else:
        body = render_single(tweet)
        body_meta = "single tweet"

    media = collect_media(chain, article if is_article else None)
    month_dir = archive_month_dir(article_root, dt_cst)
    month_dir.mkdir(parents=True, exist_ok=True)

    should_download = bool(args.download_images or args.ocr)
    local_images: list[Path] = []
    if should_download and any(m.get("type") == "image" for m in media):
        asset_subdir = f"{dt_cst.strftime('%Y-%m-%d')}-X-{handle}-{status_id[-6:]}"
        print(f"🖼️  Downloading images to _配图/{asset_subdir}/ ...", file=sys.stderr)
        body, media, local_images = localize_images(body, media, month_dir, asset_subdir)

    ui_lang = os.environ.get("X_ARCHIVE_LANG", "zh").lower()
    ocr_section = ""
    ocr_count = 0
    if args.ocr and local_images:
        print(f"🔎 Running OCR on {len(local_images)} image(s) ...", file=sys.stderr)
        ocr_section, ocr_count = build_image_ocr_section(local_images, ui_lang=ui_lang)

    sample_text = (body[:1000] if body else "") + (ocr_section[:1000] if ocr_section else "")
    lang = detect_language(sample_text, root.get("lang"))

    fm = build_frontmatter(
        tweet, chain, is_article, captured_at_str, published_at_str, media, lang,
        preserved=preserved,
    )

    metrics_line = (
        f"👁 {tweet.get('views',0):,} · "
        f"❤ {tweet.get('likes',0):,} · "
        f"🔖 {tweet.get('bookmarks',0):,}"
    )

    # UI language for section headings. Default: zh (Chinese).
    # Set X_ARCHIVE_LANG=en to use English headings.
    if ui_lang == "en":
        L = {
            "source": "Source", "method": "Method", "metrics": "Metrics",
            "summary": "Summary", "summary_hint": "<!-- AI: fill 1-sentence summary, 30-80 chars -->",
            "content": "Content", "translation": "Translation",
            "translation_hint": "<!-- Ask your AI agent to translate if needed -->",
            "thoughts": "My Thoughts", "thoughts_hint": "<!-- Left blank for the user -->",
            "related": "Related", "rel_articles": "- Related articles:",
            "rel_books": "- Related books:",
            "quoted": "Quoted Tweet", "sep": " | ", "method_val": f"fxtwitter API ({body_meta})",
            "source_header": "Source Info",
        }
    else:
        L = {
            "source": "来源", "method": "抓取方式", "metrics": "元数据",
            "summary": "摘要", "summary_hint": "<!-- AI 补充：1 句话 30-80 字浓缩 -->",
            "content": "原文", "translation": "中文译文",
            "translation_hint": "<!-- 如需翻译，对 AI 说「翻译这篇」 -->",
            "thoughts": "我的看法", "thoughts_hint": "<!-- 留空给用户后续手写 -->",
            "related": "关联", "rel_articles": "- 相关文章：",
            "rel_books": "- 关联书目：",
            "quoted": "引用 / 嵌套推文", "sep": " ｜ ", "method_val": f"fxtwitter API（{body_meta}）",
            "source_header": "来源信息",
        }

    translation_section = ""
    if lang != "zh":
        translation_section = (
            f"\n## {L['translation']}\n\n"
            f"{L['translation_hint']}\n"
        )

    quoted = tweet.get("quote") or {}
    quoted_section = ""
    if quoted:
        qa = quoted.get("author", {})
        qtext = (quoted.get("text") or "").strip()
        quoted_section = (
            f"\n## {L['quoted']}\n\n"
            f"> [@{qa.get('screen_name','')}]({quoted.get('url','')}){L['sep']}{qa.get('name','')}\n\n"
            f"{qtext}\n"
        )

    doc = f"""{fm}

# {title_raw}

> [!source]- {L['source_header']}
> **{L['source']}**{L['sep']}[@{handle}]({tweet['url']}){L['sep']}{published_at_str} CST
> **{L['method']}**{L['sep']}{L['method_val']}
> **{L['metrics']}**{L['sep']}{metrics_line}

## {L['summary']}

{preserved.get('summary') or L['summary_hint']}

## {L['content']}

{body}
{ocr_section}{translation_section}{quoted_section}
## {L['thoughts']}

{L['thoughts_hint']}

## {L['related']}

{L['rel_articles']}
{L['rel_books']}
"""

    # write
    if existing and args.force:
        # Force re-archives from the pre-month-layout version should be
        # written to the canonical month directory. The operator can migrate
        # the old path separately without silently deleting it here.
        out_path = existing if existing.parent == month_dir else month_dir / filename
    else:
        out_path = month_dir / filename
        if out_path.exists():
            out_path = month_dir / f"{filename[:-3]}-{status_id[-6:]}.md"
    out_path.write_text(doc, encoding="utf-8")

    rel = out_path.relative_to(vault)
    print(f"✓ Archived: {rel}")
    print(
        f"  Type: {'X Article' if is_article else ('thread (' + str(len(chain)) + ')' if len(chain) > 1 else 'tweet')}"
    )
    print(f"  Author: @{handle} ({tweet['author'].get('name','')})")
    print(f"  Published: {published_at_str} CST")
    print(f"  Language: {lang}")
    print(f"  Content length: {len(body):,} chars")
    print(f"  Media: {len(media)}" + (f" (localized: {len(local_images)})" if local_images else ""))
    if args.ocr:
        print(f"  OCR: {ocr_count}/{len(local_images)} image(s) recognized")
    print(f"  Metrics: {metrics_line}")
    print()
    print("👉 Next step (AI):")
    print(f"   1. Open {rel}")
    print(f"   2. Fill '## Summary' (30-80 chars)")
    print(f"   3. Fill frontmatter topics / people")
    next_idx = 4
    if not args.ocr and is_image_heavy_post(re.sub(r"!\[[^\]]*\]\([^)]*\)", "", body), media):
        print(
            f"   {next_idx}. Detected image-heavy card post — re-run with --download-images --ocr "
            "or transcribe image text via vision"
        )
        next_idx += 1
    if lang != "zh":
        print(f"   {next_idx}. (Optional) Fill '## Translation' if user asks")


if __name__ == "__main__":
    main()
