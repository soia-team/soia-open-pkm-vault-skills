#!/usr/bin/env python3
"""Unit and fixture-backed forward tests for soia-pkm-clip-wechat-channels."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "soia-pkm-clip-wechat-channels" / "scripts" / "wx_channels_ctl.py"
SPEC = importlib.util.spec_from_file_location("wx_channels_ctl_under_test", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load {SCRIPT}")
ctl = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = ctl
SPEC.loader.exec_module(ctl)


class ClipWeChatChannelsTests(unittest.TestCase):
    def test_sanitize_share_url_strips_signed_cdn_urls(self) -> None:
        self.assertEqual(
            ctl.sanitize_share_url("https://weixin.qq.com/sph/AbCdEf123"),
            "https://weixin.qq.com/sph/AbCdEf123",
        )
        self.assertEqual(
            ctl.sanitize_share_url("https://finder.video.qq.com/251/20302/stodownload?encfilekey=abc&token=xyz"),
            "",
        )
        self.assertEqual(
            ctl.sanitize_share_url("https://example.com/video?sign=abcdef123456"),
            "",
        )

    def test_sync_catalog_respects_paywall_dedupes_and_builds_clickable_bases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = root / "vault"
            vault.mkdir()
            fixture = root / "catalog.json"
            fixture.write_text(
                json.dumps(
                    [
                        {
                            "id": "1001",
                            "title": "免费公开课示例",
                            "published_at": "2026-12-07 21:00",
                            "duration_min": 65.4,
                            "price_wecoin": 0,
                            "url": "https://weixin.qq.com/sph/FreeDemo01",
                        },
                        {
                            "id": "1002",
                            "title": "收费粉丝专享示例",
                            "published_at": "2026-12-07 22:30",
                            "duration_min": 0,
                            "price_wecoin": 99,
                            "url": "https://finder.video.qq.com/secret?encfilekey=LEAKED&token=SECRET",
                        },
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            cmd = [
                sys.executable,
                str(SCRIPT),
                "sync-catalog",
                "--author",
                "示例博主",
                "--username",
                "v2_demo@finder",
                "--from-json",
                str(fixture),
                "--vault",
                str(vault),
                "--videos-dir",
                "Videos",
            ]
            first = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(first.returncode, 0, first.stderr)
            res1 = json.loads(first.stdout)
            self.assertEqual(res1["created_count"], 2)
            self.assertEqual(res1["paid_locked_count"], 1)

            # Re-run must skip both without overwriting
            second = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(second.returncode, 0, second.stderr)
            res2 = json.loads(second.stdout)
            self.assertEqual(res2["created_count"], 0)
            self.assertEqual(res2["skipped_count"], 2)

            creator_dir = vault / "Videos" / "微信视频号" / "示例博主"
            paid_note = (creator_dir / "2026" / "12" / "2026-12-07-视频号-收费粉丝专享示例.md").read_text(encoding="utf-8")
            self.assertIn("access: 收费专享", paid_note)
            self.assertIn("transcribe_status: 待解锁", paid_note)
            self.assertNotIn("encfilekey", paid_note)
            self.assertNotIn("finder.video.qq.com", paid_note)

            creator_base = (creator_dir / "示例博主.base").read_text(encoding="utf-8")
            self.assertIn("- file.name", creator_base)
            self.assertIn("- curated_note", creator_base)

    def test_ingest_downloads_ignores_part_files_validates_ftyp_and_updates_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "vault"
            dl_dir = root / "downloads"
            dl_dir.mkdir()
            note_dir = vault / "Videos" / "微信视频号" / "示例博主" / "2026" / "12"
            note_dir.mkdir(parents=True)
            note = note_dir / "2026-12-04-视频号-中办国办发布教师轮岗示例.md"
            note.write_text(
                '---\ntranscribe_status: 未下载\nmedia_local_path: ""\nmedia_sha256: ""\n---\n# 测试\n',
                encoding="utf-8",
            )

            valid_mp4 = dl_dir / "示例博主_中办国办发布教师轮岗示例_xWT111.mp4"
            valid_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"real-mp4-data")
            bad_mp4 = dl_dir / "示例博主_损坏文件_xWT111.mp4"
            bad_mp4.write_bytes(b"not-a-valid-mp4-header")
            part_file = dl_dir / "15070709122875268726_xWT111.part"
            part_file.write_bytes(b"downloading-in-progress")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "ingest-downloads",
                    "--author",
                    "示例博主",
                    "--download-dir",
                    str(dl_dir),
                    "--vault",
                    str(vault),
                    "--videos-dir",
                    "Videos",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["ingested_count"], 1)
            self.assertEqual(payload["skipped_invalid_mp4"], [bad_mp4.name])
            self.assertEqual(payload["in_progress_part_untouched"], [part_file.name])
            self.assertTrue(part_file.is_file())

            moved = dl_dir / "微信视频号" / "示例博主" / "2026-12-04-中办国办发布教师轮岗示例.mp4"
            self.assertTrue(moved.is_file())
            self.assertFalse(valid_mp4.exists())

            note_after = note.read_text(encoding="utf-8")
            self.assertIn("transcribe_status: 待转写", note_after)
            self.assertIn(f'media_local_path: "{moved}"', note_after)
            self.assertEqual(len(payload["refreshed_overviews"]), 1)
            overview_after = (vault / "Videos" / "微信视频号" / "示例博主" / "00_专辑总览.md").read_text(encoding="utf-8")
            self.assertIn("## 二、分类概览", overview_after)

    def test_stop_skips_mismatched_pid_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "SOIA_SKILLS_STATE_HOME": tmp}
            state_dir = Path(tmp) / "soia-pkm-clip-wechat-channels"
            state_dir.mkdir(parents=True)
            (state_dir / "services.json").write_text(
                json.dumps(
                    {
                        "en0_direct_proxy": {
                            "pid": os.getpid(),
                            "marker": "definitely_not_this_test_runner_marker",
                        }
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "stop", "--json"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["results"][0]["status"], "skipped_pid_reused")

    def test_sync_nested_mcp_schema_dedupe_disambiguation_and_rebuild_overview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "vault"
            vault.mkdir()
            rules_file = root / "cats.json"
            rules_file.write_text(
                json.dumps(
                    {
                        "categories": [
                            {"name": "转岗轮岗", "pattern": "转岗|轮岗"},
                            {"name": "宏观资产", "pattern": "银行|财政"},
                        ],
                        "default": "综合讨论",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            fixture = root / "nested.json"
            fixture.write_text(
                json.dumps(
                    {
                        "data": {
                            "continueFlag": 0,
                            "object": [
                                {
                                    "id": "90000111111",
                                    "createtime": 1765065600,
                                    "objectDesc": {
                                        "description": "同类标题测试",
                                        "media": [{"videoPlayLen": 3600}],
                                    },
                                    "liveInfo": {"chargeInfo": {"wecoinAmount": 0}},
                                },
                                {
                                    "id": "90000222222",
                                    "createtime": 1765069200,
                                    "objectDesc": {
                                        "description": "同类标题测试",
                                        "media": [{"videoPlayLen": 1800}],
                                    },
                                    "liveInfo": {"chargeInfo": {"wecoinAmount": 0}},
                                },
                                {
                                    "id": "90000333333",
                                    "createtime": 1762387200,
                                    "objectDesc": {
                                        "description": "小银行与财政压力分析",
                                        "media": [{"videoPlayLen": 2400}],
                                    },
                                    "liveInfo": {"chargeInfo": {"chargeFlag": 1, "wecoinAmount": 50}},
                                },
                            ],
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "sync-catalog",
                    "--author",
                    "嵌套博主",
                    "--from-json",
                    str(fixture),
                    "--limit",
                    "0",
                    "--vault",
                    str(vault),
                    "--videos-dir",
                    "Videos",
                    "--categories-json",
                    str(rules_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["created_count"], 3)
            self.assertEqual(res["paid_locked_count"], 1)

            creator_dir = vault / "Videos" / "微信视频号" / "嵌套博主"
            overview = (creator_dir / "00_专辑总览.md").read_text(encoding="utf-8")
            self.assertIn("## 一、已完成四件套", overview)
            self.assertIn("## 二、分类概览", overview)
            self.assertIn("## 三、全部回放动态视图", overview)
            self.assertIn("宏观资产", overview)
            # Compact dashboard should NOT duplicate hundreds of static callout items alongside .base
            self.assertNotIn("> [!abstract]- 🗂️", overview)
            self.assertNotIn("> [!note]- 📅", overview)

            base_text = (creator_dir / "嵌套博主.base").read_text(encoding="utf-8")
            self.assertIn("name: 精修与待办", base_text)
            self.assertIn("name: 按分类分组", base_text)
            self.assertIn("name: 按年月分组", base_text)

            # Place a curated note and voiceover script under YYYY/MM/深度整理/ and verify rebuild-overview links both
            raw_note = next((creator_dir / "2025").rglob("*.md"))
            cur_dir = raw_note.parent / "深度整理"
            cur_dir.mkdir(exist_ok=True)
            cur_stem = f"{raw_note.stem}-深度整理"
            vo_stem = f"{raw_note.stem}-配音稿"
            (cur_dir / f"{cur_stem}.md").write_text("---\ntags: [视频精修整理]\n---\n# 精修\n", encoding="utf-8")
            (cur_dir / f"{vo_stem}.md").write_text("---\ntags: [视频配音稿]\n---\n# 配音\n", encoding="utf-8")
            raw_txt = raw_note.read_text(encoding="utf-8").replace('curated_note: ""', f'curated_note: "[[{cur_stem}]]"')
            raw_note.write_text(raw_txt, encoding="utf-8")

            reb = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "rebuild-overview",
                    "--author",
                    "嵌套博主",
                    "--vault",
                    str(vault),
                    "--videos-dir",
                    "Videos",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(reb.returncode, 0, reb.stderr)
            overview2 = (creator_dir / "00_专辑总览.md").read_text(encoding="utf-8")
            expected_rel = (cur_dir / cur_stem).relative_to(creator_dir).as_posix()
            expected_vo_rel = (cur_dir / vo_stem).relative_to(creator_dir).as_posix()
            self.assertIn(f"[[{expected_rel}\\|", overview2)
            self.assertIn(f"[[{expected_vo_rel}\\|二次配音稿]]", overview2)

    def test_download_batch_skips_locked_backfills_share_url_and_never_matches_voiceover(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "vault"
            dl_dir = root / "downloads"
            dl_dir.mkdir()
            month_dir = vault / "Videos" / "微信视频号" / "测试博主" / "2026" / "11"
            cur_dir = month_dir / "深度整理"
            cur_dir.mkdir(parents=True)

            locked_note = month_dir / "2026-11-28-视频号-隐性收费专场.md"
            locked_note.write_text(
                '---\ntitle: "隐性收费专场"\naccess: 免费\ntranscribe_status: 未下载\nexternal_id: "9001"\nurl: ""\npublished_at: 2026-11-28 23:30\nduration_min: 0.0\n---\n\n> [!source]- 来源与媒体\n> - 发布时间：2026-11-28 23:30 ｜ 时长：0.0 分钟 ｜ 权限：免费\n> - 原链接：未提供\n',
                encoding="utf-8",
            )
            free_note = month_dir / "2026-11-28-视频号-免费公开专场.md"
            free_note.write_text(
                '---\ntitle: "免费公开专场"\naccess: 免费\ntranscribe_status: 未下载\nexternal_id: "9002"\nurl: ""\npublished_at: 2026-11-28 22:00\nduration_min: 0.0\n---\n\n> [!source]- 来源与媒体\n> - 发布时间：2026-11-28 22:00 ｜ 时长：0.0 分钟 ｜ 权限：免费\n> - 原链接：未提供\n',
                encoding="utf-8",
            )
            # Voiceover script with overlapping title must never be matched as raw skeleton
            (cur_dir / "2026-11-28-视频号-免费公开专场-配音稿.md").write_text("---\ntags: [视频配音稿]\n---\n", encoding="utf-8")
            creator_dir = vault / "Videos" / "微信视频号" / "测试博主"
            matched = ctl.find_matching_skeleton_note(creator_dir, "免费公开专场")
            self.assertEqual(matched, free_note)

            def fake_mcp(_url: str, tool_name: str, arguments: dict[str, object], timeout: float = 15.0) -> dict[str, object]:
                if tool_name == "get_wxchannels_status":
                    return {"available": True}
                if tool_name == "get_wxchannels_video_share_url":
                    if arguments.get("oid") == "9001":
                        return {"data": {"urlList": []}}
                    return {"data": {"feedH5Url": "https://weixin.qq.com/sph/FreeDemo9002"}}
                if tool_name == "get_wxchannels_video_profile":
                    return {
                        "data": {
                            "object": {
                                "objectDesc": {"media": [{"videoPlayLen": 3600, "spec": [{"fileFormat": "xWT111"}]}]},
                                "liveInfo": {},
                                "likeCount": 5,
                                "forwardCount": 9,
                                "favCount": 12,
                                "commentCount": 3,
                            }
                        }
                    }
                if tool_name == "download_wxchannels_video":
                    return {"created": True, "ids": [42], "skipped": False, "task": {"id": 42}}
                raise AssertionError(f"unexpected MCP call: {tool_name}")

            import argparse, io
            from contextlib import redirect_stdout

            ns = argparse.Namespace(
                author="测试博主",
                vault=str(vault),
                videos_dir="Videos",
                download_dir=str(dl_dir),
                batch_size=5,
                spec="xWT111",
                oldest_first=False,
                no_mark_unavailable=False,
                wait=False,
                wait_timeout=60,
                poll_interval=2,
                dry_run=False,
            )
            buf = io.StringIO()
            # WeChat Channels page not open: must refuse and leave every note untouched.
            before = {p: p.read_text(encoding="utf-8") for p in (locked_note, free_note)}
            unavailable = lambda _u, tool, _a, timeout=15.0: {"available": False} if tool == "get_wxchannels_status" else {"data": None}
            with mock.patch.object(ctl, "call_mcp_tool", side_effect=unavailable):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(ctl.cmd_download_batch(ns, {}), 1)
            self.assertEqual({p: p.read_text(encoding="utf-8") for p in before}, before)
            # Session drops mid-batch (share lookup returns null data): stop without marking anything paid.
            dropped = lambda _u, tool, _a, timeout=15.0: {"available": True} if tool == "get_wxchannels_status" else {"data": None}
            with mock.patch.object(ctl, "call_mcp_tool", side_effect=dropped):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(ctl.cmd_download_batch(ns, {}), 1)
            self.assertEqual({p: p.read_text(encoding="utf-8") for p in before}, before)

            with mock.patch.object(ctl, "call_mcp_tool", side_effect=fake_mcp):
                with redirect_stdout(buf):
                    rc = ctl.cmd_download_batch(ns, {})
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["queued_count"], 1)
            self.assertEqual(out["queued"][0]["task_id"], 42)
            self.assertEqual(out["locked_or_unavailable_count"], 1)

            locked_after = locked_note.read_text(encoding="utf-8")
            self.assertIn("access: 收费专享", locked_after)
            self.assertIn("transcribe_status: 待解锁", locked_after)

            free_after = free_note.read_text(encoding="utf-8")
            self.assertIn('url: "https://weixin.qq.com/sph/FreeDemo9002"', free_after)
            self.assertIn("duration_min: 60.0", free_after)
            self.assertIn("赞 5 ｜ 转发 9 ｜ 收藏 12 ｜ 评论 3", free_after)

            # Verify parser accepts status alias for doctor
            parsed = ctl.build_parser().parse_args(["status", "--json"])
            self.assertEqual(parsed.command, "status")

    def test_four_piece_dirs_same_title_priority_empty_profile_and_onboarding_steps(self) -> None:
        import io
        from contextlib import redirect_stdout
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "vault"
            creator_dir = vault / "Videos" / "微信视频号" / "四件套博主"
            m11 = creator_dir / "2026" / "11"
            for sub in ("10_去水复刻", "20_配音稿", "30_深度整理"):
                (m11 / sub).mkdir(parents=True)

            # Same title on two dates: newer is already curated, older is 未下载 -> must match older!
            newer = m11 / "2026-11-30-视频号-同名专题.md"
            newer.write_text(
                '---\ntags: [视频摘抄]\ntitle: "同名专题"\naccess: 免费\ntranscribe_status: 已精修\npublished_at: 2026-11-30 22:00\ncurated_note: "[[2026-11-30-视频号-同名专题-深度整理]]"\ncleaned_transcript: "[[2026-11-30-视频号-同名专题-去水复刻]]"\nvoiceover_script: "[[2026-11-30-视频号-同名专题-配音稿]]"\n---\n',
                encoding="utf-8",
            )
            older = m11 / "2026-11-24-视频号-同名专题.md"
            older.write_text(
                '---\ntags: [视频摘抄]\ntitle: "同名专题"\naccess: 免费\ntranscribe_status: 未下载\nexternal_id: "7701"\nurl: "https://weixin.qq.com/sph/EmptyDemo"\npublished_at: 2026-11-24 22:00\n---\n',
                encoding="utf-8",
            )
            (m11 / "10_去水复刻" / "2026-11-30-视频号-同名专题-去水复刻.md").write_text("---\ntags: [视频去水复刻]\n---\n", encoding="utf-8")
            (m11 / "20_配音稿" / "2026-11-30-视频号-同名专题-配音稿.md").write_text("---\ntags: [视频配音稿]\n---\n", encoding="utf-8")
            (m11 / "30_深度整理" / "2026-11-30-视频号-同名专题-深度整理.md").write_text("---\ntags: [视频深度整理]\n---\n", encoding="utf-8")

            self.assertEqual(ctl.find_matching_skeleton_note(creator_dir, "同名专题"), older)

            # Rebuild overview should discover 10_去水复刻 / 20_配音稿 / 30_深度整理 and include cleaned_transcript in .base
            (creator_dir / "99_制作成本与Token实测账单.md").write_text("# 账单\n", encoding="utf-8")
            ctl.rebuild_creator_overview(vault / "Videos", "四件套博主")
            ov = (creator_dir / "00_专辑总览.md").read_text(encoding="utf-8")
            self.assertIn("2026/11/10_去水复刻/2026-11-30-视频号-同名专题-去水复刻\\|1:1去水复刻", ov)
            self.assertIn("2026/11/20_配音稿/2026-11-30-视频号-同名专题-配音稿\\|二次配音稿", ov)
            self.assertIn("2026/11/30_深度整理/2026-11-30-视频号-同名专题-深度整理\\|", ov)
            self.assertIn("[[99_制作成本与Token实测账单]]", ov)
            # Re-running rebuild-overview must be idempotent
            ctl.rebuild_creator_overview(vault / "Videos", "四件套博主")
            self.assertEqual((creator_dir / "00_专辑总览.md").read_text(encoding="utf-8"), ov)
            base_txt = (creator_dir / "四件套博主.base").read_text(encoding="utf-8")
            self.assertIn("note.cleaned_transcript:", base_txt)

            # Empty / deleted profile must be treated as unavailable (not free!)
            is_free, _, _, _ = ctl.inspect_profile_free_status({"data": {"object": {"title": None, "has_url": False}}})
            self.assertFalse(is_free)

            # Doctor emits actionable onboarding_steps when binary is missing
            buf = io.StringIO()
            ns = ctl.build_parser().parse_args(["doctor", "--json"])
            with mock.patch.object(ctl, "tcp_port_open", return_value=False), mock.patch.object(
                ctl, "probe_omlx", return_value={"reachable": False}
            ):
                with redirect_stdout(buf):
                    ctl.cmd_doctor(ns, {"WX_CHANNELS_HOME": str(root / "missing_home")}, None)
            doc = json.loads(buf.getvalue())
            steps = [s["step"] for s in doc["onboarding_steps"]]
            self.assertIn("install_wx_video_download", steps)
            self.assertIn("prepare_or_wake_omlx", steps)

    def test_purchased_phone_only_replay_and_ingest_without_author(self) -> None:
        def live_item(oid: str, title: str, purchased: bool) -> dict[str, object]:
            return {
                "id": oid,
                "createtime": 1796658264,
                "objectDesc": {"description": title, "media": [{"videoPlayLen": 0}]},
                "liveInfo": {"purchaseInfo": {"chargeFlag": 16, "isPurchased": purchased, "unitPriceInWecoin": 99}},
            }

        bought = ctl.normalize_catalog_item(live_item("2001", "收费粉丝专享-已购示例", True), "直播回放")
        self.assertEqual(bought["access"], "收费专享")
        self.assertEqual(bought["price_wecoin"], 99)
        self.assertEqual(bought["transcribe_status"], "已购待录音")
        locked = ctl.normalize_catalog_item(live_item("2002", "收费粉丝专享-未购示例", False), "直播回放")
        self.assertEqual(locked["transcribe_status"], "待解锁")
        free = ctl.normalize_catalog_item({"id": "2003", "objectDesc": {"description": "免费示例"}}, "直播回放")
        self.assertEqual((free["access"], free["transcribe_status"]), ("免费", "未下载"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "vault"
            fixture = root / "catalog.json"
            # First sync: not yet purchased -> 待解锁; second sync after purchase -> upgraded in place.
            fixture.write_text(json.dumps([live_item("2001", "收费粉丝专享-已购示例", False)], ensure_ascii=False), encoding="utf-8")
            cmd = [sys.executable, str(SCRIPT), "sync-catalog", "--author", "购买博主", "--username", "v2_demo@finder",
                   "--from-json", str(fixture), "--vault", str(vault), "--videos-dir", "Videos"]
            self.assertEqual(subprocess.run(cmd, capture_output=True, text=True, check=False).returncode, 0)
            creator_dir = vault / "Videos" / "微信视频号" / "购买博主"
            note = next(p for p in creator_dir.rglob("*.md") if "已购示例" in p.name)
            self.assertIn("transcribe_status: 待解锁", note.read_text(encoding="utf-8"))

            fixture.write_text(json.dumps([live_item("2001", "收费粉丝专享-已购示例", True)], ensure_ascii=False), encoding="utf-8")
            second = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout)["purchased_upgraded_count"], 1)
            self.assertIn("transcribe_status: 已购待录音", note.read_text(encoding="utf-8"))
            ov = (creator_dir / "00_专辑总览.md").read_text(encoding="utf-8")
            self.assertIn("🎧 已购待录音", ov)
            self.assertIn('transcribe_status == "已购待录音"', (creator_dir / "购买博主.base").read_text(encoding="utf-8"))

            # ingest-downloads without --author must still match the note by the creator parsed from the filename
            month = creator_dir / "2026" / "12"
            free_note = month / "2026-12-08-视频号-免费最新一期.md"
            free_note.write_text('---\ntags: [视频摘抄]\ntitle: "免费最新一期"\ntranscribe_status: 未下载\nmedia_local_path: ""\nmedia_sha256: ""\n---\n', encoding="utf-8")
            dl_dir = root / "downloads"
            dl_dir.mkdir()
            (dl_dir / "购买博主_免费最新一期_xWT111.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"data")
            proc = subprocess.run([sys.executable, str(SCRIPT), "ingest-downloads", "--download-dir", str(dl_dir),
                                   "--vault", str(vault), "--videos-dir", "Videos"], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            target = dl_dir / "微信视频号" / "购买博主" / "2026-12-08-免费最新一期.mp4"
            self.assertTrue(target.is_file())
            after = free_note.read_text(encoding="utf-8")
            self.assertIn(f'media_local_path: "{target}"', after)
            self.assertIn("transcribe_status: 待转写", after)

    def test_clip_url_and_hashtag_filename_sanitization(self) -> None:
        import io
        from contextlib import redirect_stdout
        from unittest import mock

        self.assertEqual(
            ctl.sanitize_filename("请听一听一线老师的心声！#高考#高中#教育"),
            "请听一听一线老师的心声！",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "vault"
            dl_dir = root / "downloads"
            dl_dir.mkdir()
            url = "https://liteapp.weixin.qq.com/a/finder/wxalite123/pages/lite/feed?oid=abc&nid=def"

            def fake_mcp(_url: str, tool_name: str, arguments: dict[str, object], timeout: float = 15.0) -> dict[str, object]:
                if tool_name == "get_wxchannels_status":
                    return {"available": True}
                if tool_name == "get_wxchannels_video_profile":
                    return {
                        "data": {
                            "object": {
                                "id": "15063300103355632525",
                                "nickname": "郭老师727",
                                "username": "v2_guo@finder",
                                "createtime": 1796549280,
                                "objectDesc": {
                                    "description": "请听一听一线老师的心声！#高考#高中#教育",
                                    "media": [{"videoPlayLen": 458, "spec": [{"fileFormat": "xWR111"}]}],
                                },
                            }
                        }
                    }
                if tool_name == "download_wxchannels_video":
                    self.assertEqual(arguments.get("video_variant_spec"), "xWR111")
                    return {"created": True, "ids": [25], "task": {"id": 25}}
                raise AssertionError(f"unexpected MCP call: {tool_name}")

            ns = ctl.build_parser().parse_args([
                "clip-url", "--url", url, "--vault", str(vault), "--videos-dir", "Videos", "--download-dir", str(dl_dir)
            ])
            buf = io.StringIO()
            with mock.patch.object(ctl, "call_mcp_tool", side_effect=fake_mcp):
                with redirect_stdout(buf):
                    rc = ctl.cmd_clip_url(ns, {})
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["author"], "郭老师727")
            self.assertEqual(out["task_id"], 25)
            note_path = Path(out["note"])
            self.assertTrue(note_path.is_file())
            self.assertNotIn("#", note_path.name)

    def test_reset_wechat_cache_removes_marker_and_is_idempotent(self) -> None:
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / ".wxchannels-liteapp-sdk-version"
            marker.write_text("261123\n", encoding="utf-8")

            ns = ctl.build_parser().parse_args([
                "reset-wechat-cache",
                "--marker-path",
                str(marker),
                "--skip-wechat-check",
                "--no-restart",
            ])
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ctl.cmd_reset_wechat_cache(ns, {})
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertTrue(out["ok"])
            self.assertEqual(out["marker_action"], "removed")
            self.assertFalse(marker.exists())

            # Second run when marker is already absent stays idempotent.
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = ctl.cmd_reset_wechat_cache(ns, {})
            self.assertEqual(rc2, 0)
            out2 = json.loads(buf2.getvalue())
            self.assertEqual(out2["marker_action"], "not_found")

    def test_video_skills_contain_no_restricted_network_brand_terms(self) -> None:
        import re

        forbidden = re.compile(r"(?i)\b(?:vpn|shadowrocket|clash|v2ray)\b")
        for skill_dir_name in ("soia-pkm-clip-wechat-channels", "soia-pkm-transcribe-media"):
            skill_root = REPO_ROOT / "skills" / skill_dir_name
            for path in skill_root.rglob("*"):
                if not path.is_file():
                    continue
                self.assertIsNone(
                    forbidden.search(path.name),
                    f"forbidden keyword in filename: {path}",
                )
                content = path.read_text(encoding="utf-8", errors="ignore")
                match = forbidden.search(content)
                self.assertIsNone(
                    match,
                    f"forbidden keyword {match.group(0)!r} found in {path}" if match else "",
                )


if __name__ == "__main__":
    unittest.main()
