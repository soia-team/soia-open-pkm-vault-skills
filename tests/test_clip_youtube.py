"""Unit tests for soia-pkm-clip-youtube."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "soia-pkm-clip-youtube"
    / "scripts"
    / "yt_channels_ctl.py"
)

SPEC = importlib.util.spec_from_file_location("yt_channels_ctl", SCRIPT_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["yt_channels_ctl"] = MOD
SPEC.loader.exec_module(MOD)


class TestClipYouTube(unittest.TestCase):
    def test_political_filter_excludes_political_and_keeps_tech_finance(self) -> None:
        self.assertTrue(MOD.is_political_content("2026大选与特朗普关税战深度分析"))
        self.assertTrue(MOD.is_political_content("Geopolitics and NATO expansion"))
        self.assertFalse(MOD.is_political_content("Python 异步编程实战与性能优化"))
        self.assertFalse(MOD.is_political_content("普通家庭十年资产配置与定投复盘"))

    def test_vtt_parser_cleans_tags_and_merges_timestamps(self) -> None:
        vtt = (
            "WEBVTT\nKind: captions\nLanguage: zh-Hans\n\n"
            "00:00:01.000 --> 00:00:04.000\n<c>大家好，欢迎来到今天的编程分享。</c>\n\n"
            "00:00:04.000 --> 00:00:08.000\n大家好，欢迎来到今天的编程分享。\n\n"
            "00:00:08.000 --> 00:00:12.000\n今天我们拆解并发架构与队列设计。\n"
        )
        out = MOD.parse_vtt_to_transcript(vtt)
        self.assertIn("**[00:01]**", out)
        self.assertEqual(out.count("欢迎来到今天的编程分享"), 1)
        self.assertIn("并发架构与队列设计", out)

    def test_sync_channel_from_json_skips_political_and_builds_overview_and_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = root / "vault"
            vault.mkdir()
            fixture = root / "chan.json"
            fixture.write_text(
                json.dumps(
                    {
                        "author": "TechDemo",
                        "entries": [
                            {
                                "id": "vid001",
                                "title": "Python 并发实战指南",
                                "upload_date": "20261101",
                                "duration": 1200,
                                "view_count": 50000,
                            },
                            {
                                "id": "vid002",
                                "title": "美国总统大选与政党博弈",
                                "upload_date": "20261102",
                                "duration": 900,
                                "view_count": 80000,
                            },
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            ns = MOD.build_parser().parse_args(
                [
                    "sync-channel",
                    "--url",
                    "https://www.youtube.com/channel/UCdemo",
                    "--vault",
                    str(vault),
                    "--videos-dir",
                    "Videos",
                    "--from-json",
                    str(fixture),
                ]
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = MOD.cmd_sync_channel(ns)
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertTrue(out["ok"])
            self.assertEqual(out["created_notes"], 1)
            self.assertEqual(out["skipped_political"], 1)
            creator_dir = Path(out["creator_dir"])
            self.assertTrue((creator_dir / "00_专辑总览.md").is_file())
            self.assertTrue((creator_dir / "TechDemo.base").is_file())
            ov = (creator_dir / "00_专辑总览.md").read_text(encoding="utf-8")
            self.assertIn("Python 并发实战指南", ov)
            self.assertNotIn("美国总统大选", ov)


if __name__ == "__main__":
    unittest.main()
