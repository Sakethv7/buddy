import tempfile
import unittest
from pathlib import Path

from tools.wiki_health import wiki_autofix_metadata, wiki_health_check


class WikiHealthTests(unittest.TestCase):
    def test_wiki_health_flags_entry_count_and_connectivity_issues(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alpha.md").write_text(
                """---
title: "Alpha"
entry_count: 3
---
## [Alpha]() · 2026-04-11
- I learned that alpha links to beta.
**Key insight:** Alpha insight.

Related: [[beta]]
""",
                encoding="utf-8",
            )
            (root / "beta.md").write_text(
                """---
title: "Beta"
entry_count: 1
---
## [Beta]() · 2026-04-11
- I learned that beta is disconnected.
**Key insight:** Beta insight.
""",
                encoding="utf-8",
            )

            report, has_findings = wiki_health_check(str(root))

        self.assertEqual(has_findings, 1)
        self.assertIn("entry_count mismatch", report)
        self.assertIn("weak connectivity", report)
        self.assertIn("orphaned page", report)
        self.assertIn("Quick wins:", report)

    def test_open_thread_is_exempt_from_orphan_penalty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "open-thread.md").write_text(
                """---
title: "Open Thread"
entry_count: 1
open_thread: true
---
## [Open Thread]() · 2026-04-11
- I learned that this is intentionally unfinished.
**Key insight:** Keep exploring.
""",
                encoding="utf-8",
            )

            report, has_findings = wiki_health_check(str(root))

        self.assertEqual(has_findings, 0)
        self.assertIn("No structural issues detected.", report)

    def test_inconsistency_uses_material_conflict_not_wording_noise(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.md").write_text(
                """---
title: "A"
entry_count: 1
---
## [Router]() · 2026-04-11
- I learned that routing selects top-k experts.
**Key insight:** Router selects top-k experts for sparse compute efficiency.

Related: [[b]]
""",
                encoding="utf-8",
            )
            (root / "b.md").write_text(
                """---
title: "B"
entry_count: 1
---
## [Router]() · 2026-04-12
- I learned that routing chooses experts token-wise.
**Key insight:** Router chooses top-k experts per token to keep compute sparse.

Related: [[a]]
""",
                encoding="utf-8",
            )
            report_similar, _ = wiki_health_check(str(root))
            self.assertNotIn("Inconsistencies:", report_similar)

            (root / "b.md").write_text(
                """---
title: "B"
entry_count: 1
---
## [Router]() · 2026-04-12
- I learned that router logic manages training schedules.
**Key insight:** Router config controls optimizer cadence, checkpoint timing, and epoch-level training orchestration.

Related: [[a]]
""",
                encoding="utf-8",
            )
            report_conflict, _ = wiki_health_check(str(root))
            self.assertIn("Inconsistencies:", report_conflict)

    def test_wiki_autofix_metadata_updates_entry_count_and_last_updated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "note.md"
            page.write_text(
                """---
title: "Test"
entry_count: 9
last_updated: 2020-01-01
---
## [A]() · 2026-04-11
- One
## [B]() · 2026-04-12
- Two
""",
                encoding="utf-8",
            )
            report, code = wiki_autofix_metadata(str(root), dry_run=False)
            updated = page.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertIn("Changed: 1", report)
        self.assertIn("entry_count: 2", updated)
        self.assertNotIn("entry_count: 9", updated)
        self.assertRegex(updated, r"last_updated:\s*\d{4}-\d{2}-\d{2}")

    def test_wiki_autofix_metadata_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "note.md"
            original = """---
title: "Test"
entry_count: 3
---
## [Only]() · 2026-04-11
- One
"""
            page.write_text(original, encoding="utf-8")
            report, code = wiki_autofix_metadata(str(root), dry_run=True)
            after = page.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertIn("Mode: dry-run", report)
        self.assertEqual(after, original)


if __name__ == "__main__":
    unittest.main()
