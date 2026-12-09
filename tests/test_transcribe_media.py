#!/usr/bin/env python3
"""Unit and fixture-backed forward tests for soia-pkm-transcribe-media."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "soia-pkm-transcribe-media" / "scripts" / "media_pipeline.py"
SPEC = importlib.util.spec_from_file_location("media_pipeline_under_test", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load {SCRIPT}")
mp = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = mp
SPEC.loader.exec_module(mp)


class TranscribeMediaTests(unittest.TestCase):
    def test_plan_chunks_prefers_silence_boundaries(self) -> None:
        silences = [12.0, 58.2, 119.5, 178.0]
        chunks = mp.plan_chunks(185.0, silences, target_sec=60.0)
        self.assertEqual(chunks, [(0.0, 58.2), (58.2, 119.5), (119.5, 185.0)])

    def test_lint_curated_blocks_meta_chatter_and_missing_mindmap(self) -> None:
        dirty = """---
tags: [视频精修整理]
---

# 示例整理稿

本文整理自「示例博主」2026-12-07 晚间 89 分钟直播实录。

## 一、开篇
直播开篇 `[00:00–06:54]`，按主播在 `[04:55–06:54]` 口述口径整理。已由本地 ASR 和线上模型终审校勘。

## 我的看法

这里不小心代写了观点。
"""
        dirty_html = [("card.html", "<div>流程：本地 ASR + 线上模型终审精修</div>")]
        report = mp.lint_curated_document(dirty, dirty_html)
        self.assertFalse(report["ok"])
        rules = {v["rule"] for v in report["violations"]}
        warn_rules = {w["rule"] for w in report["warnings"]}
        self.assertTrue(
            {
                "filler_intro",
                "timestamp_clutter",
                "process_meta_asr_model",
                "non_empty_my_opinion",
            }.issubset(rules)
        )
        self.assertIn("recommend_mindmap_image", warn_rules)

    def test_lint_curated_blocks_stranded_and_consecutive_images(self) -> None:
        bad_layout = """---
tags: [视频精修整理]
---

# 示例

![全篇思维导图](a.png)

![另一张图](b.png)

## 一、第一部分

内容

![路线图](c.png)

---

## 二、第二部分

## 我的看法
"""
        report = mp.lint_curated_document(bad_layout)
        self.assertFalse(report["ok"])
        rules = {v["rule"] for v in report["violations"]}
        warn_rules = {w["rule"] for w in report["warnings"]}
        self.assertIn("consecutive_images_without_text", warn_rules)
        self.assertIn("image_stranded_before_next_section", rules)

    def test_lint_curated_blocks_cjk_quote_bold_break(self) -> None:
        broken = "---\ntags: [视频精修整理]\n---\n\n![全篇思维导图](a.png)\n\n呈现**“通缩与通胀”**的体感。\n\n## 我的看法\n"
        report = mp.lint_curated_document(broken)
        self.assertFalse(report["ok"])
        self.assertIn("cjk_quote_bold_break", {v["rule"] for v in report["violations"]})

    def test_render_curated_visuals_rejects_over_limit_lists_instead_of_dropping(self) -> None:
        renderer = REPO_ROOT / "skills" / "soia-pkm-transcribe-media" / "scripts" / "render_curated_visuals.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            base = {
                "meta": {"speaker": "示例博主", "date": "2026-12-08"},
                "mindmap": {"root_title": "核心", "branches": [{"title": "一", "items": [{"key": "k", "value": "v"}]}]},
                "overview": {"title": "全景", "stages": [{"title": f"阶段{i}", "bullets": ["要点"]} for i in range(4)]},
            }
            ok_spec = root / "ok.json"
            ok_spec.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            ok = subprocess.run([sys.executable, str(renderer), "--spec", str(ok_spec), "--out-dir", str(root / "ok"), "--html-only"],
                                capture_output=True, text=True, check=False)
            self.assertEqual(ok.returncode, 0, ok.stderr)

            base["overview"]["stages"].append({"title": "阶段5", "bullets": ["要点"]})
            bad_spec = root / "bad.json"
            bad_spec.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            bad = subprocess.run([sys.executable, str(renderer), "--spec", str(bad_spec), "--out-dir", str(root / "bad"), "--html-only"],
                                 capture_output=True, text=True, check=False)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("overview.stages has 5 items, max 4", bad.stderr + bad.stdout)

    def test_render_curated_visuals_html_only_and_rejects_meta_text(self) -> None:
        renderer = REPO_ROOT / "skills" / "soia-pkm-transcribe-media" / "scripts" / "render_curated_visuals.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            spec_file = root / "spec.json"
            out_dir = root / "out"
            spec = {
                "meta": {"speaker": "示例博主", "date": "2026-12-08", "footer_note": "整理自示例内容。"},
                "mindmap": {
                    "title": "示例核心脑图",
                    "subtitle": "结构一览",
                    "root_title": "核心命题",
                    "root_subtitle": "三条主线",
                    "branches": [
                        {
                            "title": "一、信号",
                            "subtitle": "先行指标",
                            "items": [
                                {"key": "指标 A", "value": "核心数据 100"},
                                {"key": "指标 B", "value": "对照数据 20"},
                            ],
                        },
                        {
                            "title": "二、应对",
                            "subtitle": "防守策略",
                            "items": [{"key": "动作一", "value": "保留流动性"}],
                        },
                    ],
                },
                "overview": {
                    "title": "逻辑全景",
                    "subtitle": "推演链条",
                    "kpis": [{"number": "100", "label": "核心值", "sub": "说明"}],
                    "stages": [{"step": "阶段 01", "title": "起点", "bullets": ["要点一"]}],
                    "frameworks": [{"title": "框架一", "desc": "短句"}],
                    "reading_notes": [{"label": "提示", "text": "独立核验"}],
                },
                "data_board": {
                    "title": "区域数据对比",
                    "subtitle": "量化刻度",
                    "groups": [
                        {
                            "title": "转移支付样本",
                            "badge": "占比",
                            "max_value": 100,
                            "unit": "%",
                            "rows": [
                                {"label": "样本甲", "value": 82, "tone": "danger", "note": "极高依赖"},
                                {"label": "样本乙", "value": 35, "tone": "success", "note": "相对稳健"},
                            ],
                        }
                    ],
                    "takeaways": [{"label": "结论", "text": "区间差距明显"}],
                },
                "roadmap": {
                    "title": "行动路线",
                    "subtitle": "先防守后进攻",
                    "top_steps": [{"tag": "STEP 01", "title": "排雷", "desc": "核对底仓"}],
                    "tiers": [
                        {"tone": "warn", "badge": "下策", "hint": "保底切入", "title": "跨学段转岗", "bullets": ["正向保底动作"], "footer": "门槛低"}
                    ],
                    "avoid_pills": ["高杠杆"],
                    "focus_pills": ["流动性"],
                },
            }
            spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            ok = subprocess.run(
                [sys.executable, str(renderer), "--spec", str(spec_file), "--out-dir", str(out_dir), "--html-only"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok.returncode, 0, ok.stderr)
            res = json.loads(ok.stdout)
            self.assertEqual(len(res["outputs"]), 4)
            self.assertTrue((out_dir / "00-全篇思维导图.html").is_file())
            self.assertTrue((out_dir / "01-核心逻辑全景图.html").is_file())
            self.assertTrue((out_dir / "02-核心数据对比榜.html").is_file())
            self.assertTrue((out_dir / "03-行动路线与决策框架.html").is_file())
            roadmap_html = (out_dir / "03-行动路线与决策框架.html").read_text(encoding="utf-8")
            self.assertNotIn('class="tier tier-bad"', roadmap_html)

            # Inject forbidden ASR process text -> must fail loudly
            spec["meta"]["footer_note"] = "本地 ASR + 线上模型终审校勘"
            spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            bad = subprocess.run(
                [sys.executable, str(renderer), "--spec", str(spec_file), "--out-dir", str(out_dir), "--html-only"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0)

    def test_lint_curated_passes_clean_article_with_mindmap(self) -> None:
        clean = """---
tags: [视频精修整理]
---

# 示例整理稿

## 摘要

根据示例博主直播整理：三组核心观点与行动清单。

![全篇思维导图](../../_配图/sample/00-mindmap.png)

## 一、核心观点

直奔主题的清晰段落。

## 我的看法

## 关联
- [[原始明细]]
"""
        report = mp.lint_curated_document(clean, [("card.html", "<div>来源：示例博主 · 2026-12-07</div>")])
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["has_mindmap"])
        self.assertEqual(report["violation_count"], 0)

    def test_archive_verifies_sha256_copies_both_media_and_backfills_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src_dir = root / "local_media"
            nas_dir = root / "nas_share"
            src_dir.mkdir()
            mp4 = src_dir / "2026-12-07-sample.mp4"
            mp3 = src_dir / "2026-12-07-sample.mp3"
            mp4_data = b"\x00\x00\x00\x18ftypisom" + b"video-payload-12345"
            mp3_data = b"ID3audio-payload-67890"
            mp4.write_bytes(mp4_data)
            mp3.write_bytes(mp3_data)
            expected_sha = hashlib.sha256(mp4_data).hexdigest()

            note = root / "note.md"
            note.write_text(
                mp.render_raw_note(
                    title="示例视频",
                    platform="微信视频号",
                    author="示例博主",
                    published_at="2026-12-07 20:00",
                    duration_min=12.5,
                    url="https://weixin.qq.com/sph/example",
                    external_id="123456",
                    access="免费",
                    asr_model="Qwen3-ASR-1.7B-bf16",
                    llm_model="",
                    media_path=mp4,
                    audio_path=mp3,
                    media_sha256=expected_sha,
                    summary="示例摘要",
                    outline_md="",
                    transcript_md="**[00:00]** 示例逐字稿",
                    topics=["示例主题"],
                ),
                encoding="utf-8",
            )

            # Dry-run should not create destination files
            dry = subprocess.run(
                [sys.executable, str(SCRIPT), "archive", "--note", str(note), "--archive-to", str(nas_dir), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertTrue(json.loads(dry.stdout)["dry_run"])
            self.assertFalse(nas_dir.exists())

            # Real archive preserves local files by default and backfills note
            real = subprocess.run(
                [sys.executable, str(SCRIPT), "archive", "--note", str(note), "--archive-to", str(nas_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(real.returncode, 0, real.stderr)
            payload = json.loads(real.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(len(payload["copied"]), 2)
            self.assertEqual(payload["deleted_local"], [])
            self.assertTrue((nas_dir / mp4.name).is_file())
            self.assertTrue((nas_dir / mp3.name).is_file())
            self.assertTrue(mp4.is_file())

            updated = note.read_text(encoding="utf-8")
            self.assertIn(f'archive_storage_path: "{nas_dir / mp4.name}"', updated)
            self.assertIn("## 我的看法\n\n## 关联", updated)

    def test_archive_rejects_tampered_source_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mp4 = root / "sample.mp4"
            mp4.write_bytes(b"tampered-bytes")
            note = root / "note.md"
            note.write_text(
                f'---\nmedia_local_path: "{mp4}"\nmedia_sha256: "0000deadbeef"\n---\n',
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "archive", "--note", str(note), "--archive-to", str(root / "nas")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("source_sha256_mismatch", proc.stderr)

    def test_merge_skeleton_metadata_preserves_existing_fields(self) -> None:
        skeleton = (
            '---\n'
            'url: "https://weixin.qq.com/sph/DemoUrl"\n'
            'price_wecoin: 88\n'
            'category: "宏观资产"\n'
            'external_id: "998877"\n'
            'people:\n'
            '  - "[[闫老师]]"\n'
            '---\n'
        )
        merged = mp.merge_skeleton_metadata(
            skeleton,
            {
                "url": "",
                "external_id": "",
                "published_at": "2026-12-07 20:00",
                "published_month": "2026-12",
                "access": "免费",
                "price_wecoin": 0,
                "category": "",
                "curated_note": "",
                "people": None,
            },
        )
        self.assertEqual(merged["url"], "https://weixin.qq.com/sph/DemoUrl")
        self.assertEqual(merged["price_wecoin"], 88)
        self.assertEqual(merged["category"], "宏观资产")
        self.assertEqual(merged["external_id"], "998877")
        self.assertEqual(merged["people"], ["[[闫老师]]"])

    def test_resolve_transcribe_target_from_note_and_clickable_url(self) -> None:
        import argparse

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mp4 = root / "demo.mp4"
            mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            note = root / "2026-12-04-视频号-重复标题-998877.md"
            note.write_text(
                "\n".join(
                    [
                        "---",
                        'title: "重复标题"',
                        "platform: 微信视频号",
                        "author: 示例博主",
                        "published_at: 2026-12-04 22:00",
                        'url: "https://weixin.qq.com/sph/Clickable1"',
                        'external_id: "123456998877"',
                        'category: "转岗轮岗"',
                        f'media_local_path: "{mp4}"',
                        "people:",
                        '  - "[[示例博主]]"',
                        "---",
                        "",
                        "> [!source]- 来源与媒体",
                        "> - 互动快照：赞 12 ｜ 转发 34",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            ns = argparse.Namespace(
                note=str(note),
                media="",
                title="",
                platform="",
                author="",
                published_at="",
                url="",
                external_id="",
                access="免费",
                vault="",
                videos_dir="",
            )
            target = mp.resolve_transcribe_target(ns, {})
            self.assertEqual(target["media"], mp4)
            self.assertEqual(target["note_path"], note)
            self.assertEqual(target["title"], "重复标题")
            self.assertEqual(target["platform"], "微信视频号")
            self.assertEqual(target["author"], "示例博主")
            self.assertEqual(target["meta"]["url"], "https://weixin.qq.com/sph/Clickable1")
            self.assertEqual(target["meta"]["interaction_line"], "> - 互动快照：赞 12 ｜ 转发 34")

            rendered = mp.render_raw_note(
                title="重复标题",
                platform="微信视频号",
                author="示例博主",
                published_at="2026-12-04 22:00",
                duration_min=10.0,
                url="https://weixin.qq.com/sph/Clickable1",
                external_id="123456998877",
                access="免费",
                asr_model="Qwen3-ASR-1.7B-bf16",
                llm_model="",
                media_path=mp4,
                audio_path=root / "demo.mp3",
                media_sha256="abcdef1234567890",
                summary="摘要",
                outline_md="",
                transcript_md="**[00:00]** 正文",
                topics=["主题一"],
                interaction_line="> - 互动快照：赞 12 ｜ 转发 34",
            )
            self.assertIn("[原视频链接](https://weixin.qq.com/sph/Clickable1)", rendered)
            self.assertIn("> - 互动快照：赞 12 ｜ 转发 34", rendered)

    def test_lint_voiceover_blocks_impurities_and_fixes_exact_cjk_count(self) -> None:
        dirty_vo = """---
tags: [视频配音稿]
content_kind: 二次配音稿
source_note: "[[原始稿]]"
curated_note: "[[整理稿]]"
---

# 示例（二次配音口播定稿）

> [!tip]- 配音制作提示
> - **使用方式**：自下方 `## 配音正文` 起为纯净口播脚本。
> - **篇幅与语速**：正文实测 **999 汉字**；按 220–240 字/分钟测算成片约 **4.2–4.5 分钟**。

## 配音正文

### 第一幕：开场

这是一段夹杂了 **粗体**、==高亮==、箭头 → 与 `[01:23]` 以及 [[内链]] 的脏稿。
"""
        bad = mp.lint_voiceover_document(dirty_vo)
        self.assertFalse(bad["ok"])
        rules = {v["rule"] for v in bad["violations"]}
        self.assertTrue(
            {
                "markdown_bold_or_highlight",
                "arrow_symbol",
                "timestamp_token",
                "wikilink_syntax",
                "voiceover_char_count_mismatch",
            }.issubset(rules)
        )

        clean_vo = """---
tags: [视频配音稿]
content_kind: 二次配音稿
source_note: "[[原始稿]]"
curated_note: "[[整理稿]]"
---

# 示例（二次配音口播定稿）

> [!tip]- 配音制作提示
> - **使用方式**：自下方 `## 配音正文` 起为纯净口播脚本。
> - **篇幅与语速**：正文实测 **__CHAR_COUNT__ 汉字**；按 220–240 字/分钟测算成片约 **__MIN_RANGE__ 分钟**。

## 配音正文

### 第一幕：开场

这是一段纯净流畅的口播正文，没有任何加粗或表格符号，可以直接放进提词器里一气呵成朗读。

## 关联

- 原始明细：[[原始稿]]
"""
        with tempfile.TemporaryDirectory() as tmp:
            vo_file = Path(tmp) / "demo-配音稿.md"
            vo_file.write_text(clean_vo, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "lint-voiceover", "--note", str(vo_file), "--fix-count"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            res = json.loads(proc.stdout)
            self.assertTrue(res["ok"])
            self.assertTrue(res["fixed_count"])
            self.assertEqual(res["cjk_chars"], 40)
            self.assertEqual(res["stated_cjk_chars"], 40)
            self.assertIn("正文实测 **40 汉字**", vo_file.read_text(encoding="utf-8"))

    def test_sanitize_asr_repetition_loop_collapses_hallucination_and_preserves_normal_speech(self) -> None:
        loop_sentence = "你们大家认为我们会牺牲就业来保发展吗？"
        hallucinated = "前面的正常句子。" + (loop_sentence * 120) + "后面的正常收尾。"
        cleaned, dropped = mp.sanitize_asr_repetition_loop(hallucinated)
        self.assertEqual(dropped, 119)
        self.assertEqual(cleaned, f"前面的正常句子。{loop_sentence}后面的正常收尾。")

        normal = "哈哈哈哈哈哈，对对对，对对对，对对对，对对对，对对对，来来来来来来，很重要很重要！"
        unchanged, dropped_normal = mp.sanitize_asr_repetition_loop(normal)
        self.assertEqual(dropped_normal, 0)
        self.assertEqual(unchanged, normal)


    def test_lint_voiceover_modular_acts_and_lint_cleaned_transcript(self) -> None:
        raw_note = "---\ntags: [视频摘抄]\n---\n\n## 原始逐字稿\n\n**[00:00]** " + ("这是一段包含大量干货的完整演讲内容。" * 20) + "\n\n## 我的看法\n"
        good_cleaned = (
            "---\ntags: [视频去水复刻]\n---\n\n# 示例（1:1 去水高保真复刻）\n\n"
            "## 一、核心主体\n\n" + ("这是一段包含大量干货的完整演讲内容。" * 12) + "\n\n## 我的看法\n\n## 关联\n"
        )
        bad_cleaned = (
            "---\ntags: [视频去水复刻]\n---\n\n# 示例\n\n"
            "**[00:00]** 大家点个一，点亮粉丝灯牌，本稿由 Qwen3-ASR 生成。\n\n## 我的看法\n\n我替用户写了观点。\n"
        )
        res_ok = mp.lint_cleaned_document(good_cleaned, raw_note)
        self.assertTrue(res_ok["ok"], res_ok)
        self.assertGreater(res_ok["retention_ratio"], 0.5)

        res_bad = mp.lint_cleaned_document(bad_cleaned, raw_note)
        self.assertFalse(res_bad["ok"])
        bad_rules = {v["rule"] for v in res_bad["violations"]}
        self.assertIn("raw_timestamp", bad_rules)
        self.assertIn("live_chat_spam", bad_rules)
        self.assertIn("process_meta_asr_model", bad_rules)
        self.assertIn("non_empty_personal_view", bad_rules)
        self.assertIn("cleaned_over_compressed", bad_rules)

        short_vo = (
            "---\ntags: [视频配音稿]\n---\n\n> - **篇幅与语速**：正文实测 **10 汉字**\n\n"
            "## 配音正文\n\n### 第一幕：开篇\n\n只有十个纯汉字内容啊。\n"
        )
        vo_strict = mp.lint_voiceover_document(short_vo, min_acts=3, min_chars=100)
        self.assertFalse(vo_strict["ok"])
        strict_rules = {v["rule"] for v in vo_strict["violations"]}
        self.assertIn("voiceover_insufficient_acts", strict_rules)
        self.assertIn("voiceover_too_short", strict_rules)

    def test_lint_voiceover_warns_on_third_person_narration_and_quote_card_renders(self) -> None:
        def vo(body: str, pov: str = "") -> str:
            pov_line = f'voiceover_pov: "{pov}"\n' if pov else ""
            return (
                "---\ntags: [视频配音稿]\nsource_note: \"[[a]]\"\ncurated_note: \"[[b]]\"\n" + pov_line
                + "people:\n  - \"[[示例老师]]\"\n---\n\n> - 正文实测 **__CHAR_COUNT__ 汉字**\n\n## 配音正文\n\n### 第一幕：开篇\n\n" + body + "\n"
            )

        third = vo("示例老师说，保大局就会牺牲局部。示例老师认为明年更难。示例老师提醒你早做准备。示例老师还说要转岗。")
        third, *_ = mp.sync_voiceover_char_count(third)
        res = mp.lint_voiceover_document(third)
        self.assertIn("voiceover_third_person_narration", {w["rule"] for w in res["warnings"]})

        first = vo("我跟你说，保大局就一定会牺牲局部。你想想，明年还能靠什么兜底？我的建议是早做准备。")
        first, *_ = mp.sync_voiceover_char_count(first)
        self.assertNotIn("voiceover_third_person_narration", {w["rule"] for w in mp.lint_voiceover_document(first)["warnings"]})

        narrator, *_ = mp.sync_voiceover_char_count(vo(third.split("### 第一幕：开篇\n\n", 1)[1].strip(), pov="旁白解说"))
        self.assertNotIn("voiceover_third_person_narration", {w["rule"] for w in mp.lint_voiceover_document(narrator)["warnings"]})

        renderer = REPO_ROOT / "skills" / "soia-pkm-transcribe-media" / "scripts" / "render_curated_visuals.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            spec = root / "spec.json"
            spec.write_text(json.dumps({
                "meta": {"speaker": "示例老师", "date": "2026-12-08"},
                "mindmap": {"root_title": "核心", "branches": [{"title": "一", "items": [{"key": "k", "value": "v"}]}]},
                "quote_card": {"quotes": [{"text": "保大局，就一定会牺牲局部。", "context": "谈明年定调"}, {"text": "你不了解现实，还想解决问题？"}]},
            }, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run([sys.executable, str(renderer), "--spec", str(spec), "--out-dir", str(root / "out"), "--html-only"],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            html_file = root / "out" / "01-原声金句卡.html"
            self.assertTrue(html_file.is_file(), sorted(p.name for p in (root / "out").iterdir()))
            self.assertIn("保大局，就一定会牺牲局部。", html_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
