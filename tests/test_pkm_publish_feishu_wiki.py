"""Unit tests for soia-pkm-publish-feishu-wiki Markdown cleaning and image extraction."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "soia-pkm-publish-feishu-wiki"
    / "scripts"
    / "publish_to_feishu.py"
)

SPEC = importlib.util.spec_from_file_location("publish_to_feishu", SCRIPT_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["publish_to_feishu"] = MOD
SPEC.loader.exec_module(MOD)


class TestPublishToFeishu(unittest.TestCase):
    def test_clean_obsidian_markdown_strips_frontmatter_and_extracts_images(self) -> None:
        raw = """---
title: "测试文稿"
tags: [测试]
---

# 测试文稿

> [!source]- 来源信息
> **来源** ｜ @demo ｜ 2026-12-16
> **抓取方式** ｜ fxtwitter API

> [!tip] 一句话总结
> 核心内容包含 ==重点高亮== 与 [[关联笔记|显示名]]。

![思维导图](_配图/00-mindmap.png)

## 正文一

内容段落。

## 我的看法

个人笔记。

## 关联

- [[其他笔记]]
"""
        note_dir = Path("/tmp/vault/2026/12/30_深度整理")
        cleaned, images = MOD.clean_obsidian_markdown(raw, note_dir)

        self.assertNotIn("tags: [测试]", cleaned)
        self.assertNotIn("# 测试文稿", cleaned)
        self.assertNotIn("来源信息", cleaned)
        self.assertNotIn("fxtwitter API", cleaned)
        self.assertNotIn("==", cleaned)
        self.assertNotIn("[[", cleaned)
        self.assertNotIn("## 我的看法", cleaned)
        self.assertNotIn("## 关联", cleaned)
        self.assertIn("> **💡 一句话总结**", cleaned)
        self.assertIn("显示名", cleaned)
        self.assertIn("@@IMG_00@@", cleaned)
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0][0], "@@IMG_00@@")
        self.assertEqual(images[0][1], (note_dir / "_配图/00-mindmap.png").resolve())
        self.assertEqual(images[0][2], "思维导图")

    def test_clean_obsidian_markdown_strips_ocr_draft_section(self) -> None:
        raw = """# Title

## 原文

Hello.

## 图片文字解析（OCR）

### 图 9

How peopie expect tneir stanaard of living

## 中文译文

你好。
"""
        cleaned, images = MOD.clean_obsidian_markdown(raw, Path("/tmp/vault"))
        self.assertNotIn("图片文字解析", cleaned)
        self.assertNotIn("peopie", cleaned)
        self.assertIn("## 原文", cleaned)
        self.assertIn("## 中文译文", cleaned)
        self.assertEqual(images, [])


if __name__ == "__main__":
    unittest.main()
