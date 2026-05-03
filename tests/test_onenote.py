import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import onenote


class OneNoteParsingTests(unittest.TestCase):
    def test_html_to_text_preserves_indented_bold_status_blocks(self):
        html = """
        <div>
          <p>Main task/question</p>
          <p style="margin-left:48px"><strong>continued waiting on vendor reply</strong></p>
          <p>Closed loop item</p>
          <p style="margin-left:48px"><strong>done and sent</strong></p>
        </div>
        """

        text = onenote._html_to_text(html)

        self.assertIn("Main task/question", text)
        self.assertIn("    ANSWER/STATUS: continued waiting on vendor reply", text)
        self.assertIn("Closed loop item", text)
        self.assertIn("    ANSWER/STATUS: done and sent", text)

    def test_open_loop_candidates_follow_note_convention(self):
        page = {
            "section": "Ops",
            "title": "Daily",
            "text": "\n".join(
                [
                    "Main task/question",
                    "    ANSWER/STATUS: continued waiting on vendor reply",
                    "Closed loop item",
                    "    ANSWER/STATUS: done and sent",
                    "No status yet item",
                ]
            ),
        }

        items = onenote._extract_open_loops(page)

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["note"], "Main task/question")
        self.assertIn("in progress", items[0]["state"])
        self.assertEqual(items[1]["note"], "No status yet item")
        self.assertIn("no answer/status block", items[1]["state"])

    def test_open_loops_text_includes_follow_up_questions(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_path = Path(tmp) / "onenote_index.json"
            index_path.write_text(
                """
                {
                  "pages": {
                    "1": {
                      "id": "1",
                      "title": "Daily",
                      "section": "Ops",
                      "lastModifiedDateTime": "2026-04-27T12:00:00+00:00",
                      "text": "Investigate sensor drift\\n    ANSWER/STATUS: pending validation with logs"
                    }
                  }
                }
                """.strip(),
                encoding="utf-8",
            )
            with patch.object(onenote, "INDEX_FILE", index_path):
                rendered = onenote.open_loops_text(max_items=5)

        self.assertIn("Investigate sensor drift", rendered)
        self.assertIn("Follow-up:", rendered)


if __name__ == "__main__":
    unittest.main()
