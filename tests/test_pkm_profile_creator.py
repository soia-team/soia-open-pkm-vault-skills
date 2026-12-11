"""Unit tests for soia-pkm-profile-creator quantitative corpus analyzer."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "soia-pkm-profile-creator"
    / "scripts"
    / "analyze_corpus_stats.py"
)

SPEC = importlib.util.spec_from_file_location("analyze_corpus_stats", SCRIPT_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["analyze_corpus_stats"] = MOD
SPEC.loader.exec_module(MOD)


class TestAnalyzeCorpusStats(unittest.TestCase):
    def test_analyze_creator_dir_counts_and_timing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2025" / "08").mkdir(parents=True)
            (root / "2026" / "07").mkdir(parents=True)
            (root / "2026" / "07" / "10_去水复刻").mkdir(parents=True)

            (root / "2025" / "08" / "2025-08-01-ep1.md").write_text(
                "---\npublished_at: 2025-08-01 23:15\naccess: 免费\nduration_min: 120.0\n---\nbody\n",
                encoding="utf-8",
            )
            (root / "2026" / "07" / "2026-07-10-ep2.md").write_text(
                "---\npublished_at: 2026-07-10 00:20\naccess: 收费专享\nduration_min: 60.0\n---\nbody\n",
                encoding="utf-8",
            )
            # Should be ignored
            (root / "2026" / "07" / "10_去水复刻" / "2026-07-10-ep2-去水复刻.md").write_text(
                "---\npublished_at: 2026-07-10 00:20\n---\n",
                encoding="utf-8",
            )

            stats = MOD.analyze_creator_dir(root)
            self.assertEqual(stats["total_notes"], 2)
            self.assertEqual(stats["date_span"], ["2025-08-01", "2026-07-10"])
            self.assertEqual(stats["monthly"]["2025-08"]["access"], {"免费": 1})
            self.assertEqual(stats["monthly"]["2026-07"]["access"], {"收费专享": 1})
            self.assertEqual(stats["late_night_22_01_share"], 1.0)
            self.assertEqual(stats["duration_stats"]["total_hours"], 3.0)


if __name__ == "__main__":
    unittest.main()
