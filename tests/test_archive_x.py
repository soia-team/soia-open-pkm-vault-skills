"""Regression tests for X archive layout and Article media extraction."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "soia-pkm-clip-x" / "scripts" / "archive_x.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("archive_x", SCRIPT)
assert SPEC and SPEC.loader
archive_x = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = archive_x
SPEC.loader.exec_module(archive_x)


class ArchiveXTests(unittest.TestCase):
    def test_archive_month_dir_uses_zero_padded_year_and_month(self) -> None:
        root = Path("/vault/articles")
        dt = datetime(2026, 8, 1, tzinfo=timezone.utc)
        self.assertEqual(archive_x.archive_month_dir(root, dt), root / "2026" / "08")

    def test_collect_media_includes_article_entities_and_deduplicates(self) -> None:
        image_url = "https://pbs.twimg.com/media/article-image.jpg"
        media = archive_x.collect_media(
            [{"media": {"photos": [{"url": image_url}]}}],
            {
                "media_entities": [
                    {"media_info": {"original_img_url": image_url}},
                    {"media_info": {"original_img_url": "https://pbs.twimg.com/media/article-2.jpg"}},
                ]
            },
        )
        self.assertEqual(
            media,
            [
                {"type": "image", "url": image_url},
                {"type": "image", "url": "https://pbs.twimg.com/media/article-2.jpg"},
            ],
        )

    def test_expanded_tweet_text_uses_fxtwitter_url_facets(self) -> None:
        tweet = {
            "raw_text": {
                "text": "论文下载：https://t.co/abc123",
                "facets": [
                    {
                        "type": "url",
                        "original": "https://t.co/abc123",
                        "replacement": "https://arxiv.org/abs/1234.5678",
                    }
                ],
            }
        }
        self.assertEqual(
            archive_x.expanded_tweet_text(tweet),
            "论文下载：https://arxiv.org/abs/1234.5678",
        )

    def test_find_existing_archive_prefers_source_over_translation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="clip-x-") as temp:
            root = Path(temp)
            (root / "2026-01-01-source.md").write_text(
                'url: https://x.com/user/status/123\n', encoding="utf-8"
            )
            (root / "2026-01-01-source-中文版.md").write_text(
                'url: https://x.com/user/status/123\n', encoding="utf-8"
            )
            self.assertEqual(
                archive_x.find_existing_archive(root, "123"),
                root / "2026-01-01-source.md",
            )

    def test_clean_title_text_strips_trailing_tco_link(self) -> None:
        self.assertEqual(
            archive_x.clean_title_text("如何用第一性原理解决任何问题 https://t.co/AbCd1234"),
            "如何用第一性原理解决任何问题",
        )
        self.assertEqual(
            archive_x.clean_title_text("https://t.co/OnlyLink"),
            "https://t.co/OnlyLink",
        )

    def test_is_image_heavy_post_detects_short_caption_multi_image_cards(self) -> None:
        media = [
            {"type": "image", "url": "https://pbs.twimg.com/media/1.jpg"},
            {"type": "image", "url": "https://pbs.twimg.com/media/2.jpg"},
        ]
        self.assertTrue(archive_x.is_image_heavy_post("图解手册 https://t.co/x", media))
        self.assertFalse(archive_x.is_image_heavy_post("长文" * 150, media))
        self.assertFalse(archive_x.is_image_heavy_post("单图", media[:1]))

    def test_guess_image_ext_handles_query_and_path(self) -> None:
        self.assertEqual(
            archive_x.guess_image_ext("https://pbs.twimg.com/media/abc?format=png&name=orig"),
            ".png",
        )
        self.assertEqual(
            archive_x.guess_image_ext("https://pbs.twimg.com/media/abc.jpeg?name=orig"),
            ".jpg",
        )
        self.assertEqual(
            archive_x.guess_image_ext("https://pbs.twimg.com/media/noext"),
            ".jpg",
        )

    def test_localize_images_downloads_and_rewrites_markdown_and_media(self) -> None:
        url1 = "https://pbs.twimg.com/media/one.jpg?name=orig"
        url2 = "https://pbs.twimg.com/media/two.png?name=orig"
        body = f"标题\n\n![]({url1})\n\n![]({url2})"
        media = [
            {"type": "image", "url": url1},
            {"type": "image", "url": url2},
            {"type": "mosaic", "url": "https://mosaic.example/m.jpg"},
        ]

        def fake_download(url: str, dest: Path) -> bool:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"fake-img")
            return True

        with tempfile.TemporaryDirectory(prefix="clip-x-img-") as temp:
            month_dir = Path(temp)
            new_body, new_media, local_paths = archive_x.localize_images(
                body, media, month_dir, "2026-12-16-X-demo-123456", downloader=fake_download
            )
            self.assertEqual(len(local_paths), 2)
            self.assertIn("![](_配图/2026-12-16-X-demo-123456/01.jpg)", new_body)
            self.assertIn("![](_配图/2026-12-16-X-demo-123456/02.png)", new_body)
            self.assertEqual(new_media[0]["local"], "_配图/2026-12-16-X-demo-123456/01.jpg")
            self.assertEqual(new_media[1]["local"], "_配图/2026-12-16-X-demo-123456/02.png")
            self.assertNotIn("local", new_media[2])

    def test_build_image_ocr_section_and_fallback(self) -> None:
        paths = [Path("/tmp/01.jpg"), Path("/tmp/02.jpg")]
        section, count = archive_x.build_image_ocr_section(
            paths, ui_lang="zh", ocr_runner=lambda p: f"识别内容:{p.name}"
        )
        self.assertEqual(count, 2)
        self.assertIn("## 图片文字解析（OCR）", section)
        self.assertIn("### 图 1\n\n识别内容:01.jpg", section)
        self.assertIn("### 图 2\n\n识别内容:02.jpg", section)

        fallback_section, fallback_count = archive_x.build_image_ocr_section(
            paths, ui_lang="zh", ocr_runner=lambda _: None
        )
        self.assertEqual(fallback_count, 0)
        self.assertIn("当前环境不支持本地 OCR", fallback_section)

    def test_render_zh_cards_generates_editorial_light_html_with_tip_box(self) -> None:
        render_script = SCRIPT.parent / "render_zh_cards.py"
        spec = importlib.util.spec_from_file_location("render_zh_cards", render_script)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        cover_html = mod.render_card_html(
            {
                "type": "cover",
                "title": "测试封面",
                "lead": "学习本身产生复利。",
                "tip_label": "规则",
                "tip": "先问五年后是否增值。",
            },
            series_title="测试系列",
            page_no=1,
        )
        self.assertIn("background: #FFFFFF", cover_html)
        self.assertIn("tip-box", cover_html)
        self.assertIn("先问五年后是否增值。", cover_html)

        card_html = mod.render_card_html(
            {
                "type": "card",
                "tag": "第 01 节",
                "title": "金钱",
                "bullets": ["财务规划", "复利思维"],
                "tip_label": "行动提示",
                "tip": "先理清现金流。",
            },
            series_title="测试系列",
            page_no=3,
        )
        self.assertIn("财务规划", card_html)
        self.assertIn("行动提示", card_html)
        self.assertIn("<span>3</span>", card_html)


if __name__ == "__main__":
    unittest.main()
