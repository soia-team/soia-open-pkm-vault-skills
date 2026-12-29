#!/usr/bin/env python3
"""Publish an Obsidian Markdown note (with local images) to a Feishu Wiki space."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple


CALLOUT_ICON_MAP = {
    "source": "📎",
    "info": "ℹ️",
    "tip": "💡",
    "important": "⚠️",
    "warning": "⚠️",
    "abstract": "📌",
    "quote": "💬",
}

TRAILING_SECTIONS = ("\n## 我的看法", "\n## 关联", "\n## 线上模型校勘表")


def run_lark(args: List[str], stdin_text: Optional[str] = None, cwd: Optional[Path] = None) -> dict:
    """Run lark-cli and parse its JSON payload."""
    cmd = ["lark-cli", *args]
    res = subprocess.run(
        cmd,
        input=stdin_text,
        text=True,
        capture_output=True,
        cwd=str(cwd) if cwd else None,
    )
    out = res.stdout or ""
    idx = out.find("{")
    if idx == -1:
        raise RuntimeError(f"lark-cli failed (exit={res.returncode}): {out}\n{res.stderr}")
    data = json.loads(out[idx:])
    if not data.get("ok", False):
        raise RuntimeError(f"lark-cli error: {json.dumps(data, ensure_ascii=False)}")
    return data


def list_children(profile: str, space_id: str, parent_node_token: str) -> Dict[str, dict]:
    """Return {title: node_dict} for direct children under parent_node_token."""
    data = run_lark([
        "wiki", "+node-list",
        "--profile", profile,
        "--as", "bot",
        "--space-id", space_id,
        "--parent-node-token", parent_node_token,
        "--page-all",
        "--format", "json",
    ])
    nodes = data.get("data", {}).get("nodes", [])
    return {n["title"]: n for n in nodes}


def create_wiki_node(profile: str, space_id: str, parent_node_token: str, title: str) -> dict:
    """Create a docx Wiki node under parent_node_token."""
    data = run_lark([
        "wiki", "+node-create",
        "--profile", profile,
        "--as", "bot",
        "--space-id", space_id,
        "--parent-node-token", parent_node_token,
        "--title", title,
        "--obj-type", "docx",
        "--format", "json",
    ])
    return data["data"]


def clean_obsidian_markdown(raw_text: str, note_dir: Path) -> Tuple[str, List[Tuple[str, Path, str]]]:
    """Clean Obsidian-specific syntax and extract local images as placeholders.

    Returns (cleaned_markdown, [(placeholder, abs_image_path, alt_text), ...]).
    """
    text = raw_text

    # 1. Strip YAML frontmatter
    if text.startswith("---\n"):
        end_fm = text.find("\n---\n", 4)
        if end_fm != -1:
            text = text[end_fm + 5:]

    # 2. Strip top-level # H1 (Wiki node already carries the title)
    text = re.sub(r"^\s*# .*\n+", "", text, count=1)

    # 2b. Strip Obsidian > [!source] / > [!source]- metadata callout block
    text = re.sub(
        r"^> \[!source\]-?[^\n]*\n(?:>[^\n]*\n)*\s*",
        "",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )

    # 3. Strip Obsidian-only trailing sections
    cut_positions = [text.find(sec) for sec in TRAILING_SECTIONS if text.find(sec) != -1]
    if cut_positions:
        text = text[:min(cut_positions)].rstrip() + "\n"

    # 3b. Strip raw local OCR draft section (avoid leaking noisy OCR text into Feishu)
    text = re.sub(
        r"(?ms)^## 图片文字解析(?:（OCR）)?\s*\n.*?(?=^## |\Z)",
        "",
        text,
    )

    # 4. Remove ==highlight== markers while preserving inner text
    text = text.replace("==", "")

    # 5. Convert > [!type]-? Title callouts to bold blockquote headers
    def _replace_callout(match: re.Match[str]) -> str:
        ctype = match.group(1).lower()
        title = match.group(2).strip()
        icon = CALLOUT_ICON_MAP.get(ctype, "")
        prefix = f"{icon} " if icon else ""
        return f"> **{prefix}{title}**" if title else f"> **{prefix}{ctype}**"

    text = re.sub(r"^> \[!([a-zA-Z0-9_-]+)\]-?\s*(.*)$", _replace_callout, text, flags=re.MULTILINE)

    # 6. Strip Obsidian [[wikilinks]] -> plain label (or display alias)
    text = re.sub(r"\[\[[^\]|]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)

    # 7. Extract local images ![alt](path) -> @@IMG_XX@@
    images: List[Tuple[str, Path, str]] = []

    def _replace_image(match: re.Match[str]) -> str:
        alt = match.group(1).strip()
        rel_or_abs = match.group(2).strip()
        if rel_or_abs.startswith(("http://", "https://")):
            return match.group(0)
        img_path = (note_dir / rel_or_abs).resolve()
        placeholder = f"@@IMG_{len(images):02d}@@"
        images.append((placeholder, img_path, alt or img_path.stem))
        return placeholder

    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _replace_image, text)
    return text, images


def ensure_wiki_path(
    profile: str,
    space_id: str,
    root_node: str,
    wiki_path: str,
    dry_run: bool,
) -> Tuple[str, List[dict]]:
    """Resolve or create intermediate folder nodes; return (leaf_parent_token, plan_log)."""
    segments = [s.strip() for s in wiki_path.split("/") if s.strip()]
    current_token = root_node
    plan_log: List[dict] = []

    for seg in segments:
        children = list_children(profile, space_id, current_token) if current_token != "__DRY_NEW__" else {}
        if seg in children:
            node = children[seg]
            current_token = node["node_token"]
            plan_log.append({"title": seg, "action": "reuse", "node_token": current_token})
        else:
            if dry_run:
                plan_log.append({"title": seg, "action": "create (dry-run)", "parent": current_token})
                current_token = "__DRY_NEW__"
            else:
                node = create_wiki_node(profile, space_id, current_token, seg)
                current_token = node["node_token"]
                plan_log.append({"title": seg, "action": "created", "node_token": current_token})
    return current_token, plan_log


def embed_images_in_place(
    profile: str,
    doc_id: str,
    images: List[Tuple[str, Path, str]],
) -> None:
    """Upload local images via +media-insert, move after placeholders, then delete placeholders."""
    if not images:
        return

    uploaded: List[Tuple[str, str]] = []
    for placeholder, img_path, caption in images:
        data = run_lark(
            [
                "docs", "+media-insert",
                "--profile", profile,
                "--as", "bot",
                "--doc", doc_id,
                "--file", f"./{img_path.name}",
                "--align", "center",
                "--caption", caption,
                "--format", "json",
            ],
            cwd=img_path.parent,
        )["data"]
        uploaded.append((placeholder, data["block_id"]))

    fetched = run_lark([
        "docs", "+fetch",
        "--profile", profile,
        "--as", "bot",
        "--doc", doc_id,
        "--scope", "full",
        "--detail", "with-ids",
        "--format", "json",
    ])["data"]["document"]["content"]

    anchor_ids: Dict[str, str] = {}
    for placeholder, _ in uploaded:
        m = re.search(r'id="([^"]+)"[^>]*>[^<]*' + re.escape(placeholder), fetched)
        if not m:
            raise RuntimeError(f"Placeholder {placeholder} not found in document {doc_id}")
        anchor_ids[placeholder] = m.group(1)

    for placeholder, img_block_id in uploaded:
        run_lark([
            "docs", "+update",
            "--profile", profile,
            "--as", "bot",
            "--doc", doc_id,
            "--command", "block_move_after",
            "--block-id", anchor_ids[placeholder],
            "--src-block-ids", img_block_id,
            "--format", "json",
        ])

    run_lark([
        "docs", "+update",
        "--profile", profile,
        "--as", "bot",
        "--doc", doc_id,
        "--command", "block_delete",
        "--block-id", ",".join(anchor_ids.values()),
        "--format", "json",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish Obsidian Markdown note to Feishu Wiki")
    parser.add_argument("--profile", required=True, help="lark-cli profile name")
    parser.add_argument("--space-id", required=True, help="Target Feishu Wiki space_id")
    parser.add_argument("--root-node", required=True, help="Target parent Wiki node_token")
    parser.add_argument("--wiki-path", default="", help="Relative slash-separated Wiki folder path")
    parser.add_argument("--file", required=True, help="Path to local Obsidian .md file")
    parser.add_argument("--title", default="", help="Override Feishu document title (default: file stem)")
    parser.add_argument("--on-exists", choices=("skip", "overwrite"), default="skip")
    parser.add_argument("--dry-run", action="store_true", help="Inspect and plan without writing to Feishu")
    args = parser.parse_args()

    note_path = Path(args.file).expanduser().resolve()
    if not note_path.is_file():
        print(f"ERROR: file not found: {note_path}", file=sys.stderr)
        return 1

    raw_text = note_path.read_text(encoding="utf-8")
    cleaned_md, images = clean_obsidian_markdown(raw_text, note_path.parent)

    missing_imgs = [str(p) for _, p, _ in images if not p.is_file()]
    if missing_imgs:
        print(f"ERROR: missing local images: {missing_imgs}", file=sys.stderr)
        return 1

    doc_title = args.title.strip() or note_path.stem
    parent_token, path_plan = ensure_wiki_path(
        args.profile, args.space_id, args.root_node, args.wiki_path, args.dry_run
    )

    existing = {} if parent_token == "__DRY_NEW__" else list_children(args.profile, args.space_id, parent_token)
    doc_exists = doc_title in existing

    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "path_plan": path_plan,
            "doc_title": doc_title,
            "doc_action": f"exists ({args.on_exists})" if doc_exists else "create",
            "image_count": len(images),
            "images": [str(p) for _, p, _ in images],
        }, ensure_ascii=False, indent=2))
        return 0

    if doc_exists and args.on_exists == "skip":
        node = existing[doc_title]
        print(json.dumps({
            "status": "skipped",
            "reason": "already_exists",
            "node_token": node["node_token"],
            "obj_token": node["obj_token"],
        }, ensure_ascii=False, indent=2))
        return 0

    if doc_exists:
        node = existing[doc_title]
        node_token = node["node_token"]
        obj_token = node["obj_token"]
        doc_url = f"https://feishu.cn/wiki/{node_token}"
    else:
        node = create_wiki_node(args.profile, args.space_id, parent_token, doc_title)
        node_token = node["node_token"]
        obj_token = node["obj_token"]
        doc_url = node.get("url", f"https://feishu.cn/wiki/{node_token}")

    run_lark(
        [
            "docs", "+update",
            "--profile", args.profile,
            "--as", "bot",
            "--doc", obj_token,
            "--command", "overwrite",
            "--doc-format", "markdown",
            "--content", "-",
            "--format", "json",
        ],
        stdin_text=cleaned_md,
    )

    embed_images_in_place(args.profile, obj_token, images)

    outline = run_lark([
        "docs", "+fetch",
        "--profile", args.profile,
        "--as", "bot",
        "--doc", obj_token,
        "--scope", "outline",
        "--doc-format", "markdown",
        "--format", "json",
    ])["data"]["document"]

    print(json.dumps({
        "status": "published",
        "title": doc_title,
        "node_token": node_token,
        "obj_token": obj_token,
        "url": doc_url,
        "revision_id": outline.get("revision_id"),
        "images_embedded": len(images),
        "path_plan": path_plan,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
