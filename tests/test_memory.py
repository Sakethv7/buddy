import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import memory


class MemoryContextTests(unittest.TestCase):
    def test_as_context_string_includes_optional_identity_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            memory_file = tmpdir / "buddy_memory.md"
            identity_file = tmpdir / "identity.md"
            memory_file.write_text(
                """# Buddy Memory

## Identity And Preferences

- Stable preference

## Session Notes
""",
                encoding="utf-8",
            )
            identity_file.write_text("Founder path toward AI x hardware.", encoding="utf-8")

            with patch.object(memory, "MEMORY_FILE", memory_file), patch.object(memory, "IDENTITY_FILE", identity_file):
                context = memory.as_context_string()

        self.assertIn("Identity context: Founder path toward AI x hardware.", context)
        self.assertIn("Identity And Preferences:", context)

    def test_as_context_string_uses_legacy_identity_file_when_primary_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            memory_file = tmpdir / "buddy_memory.md"
            primary_identity = tmpdir / "identity.md"
            legacy_identity = tmpdir / "indenty.md"
            memory_file.write_text(
                """# Buddy Memory

## Identity And Preferences

- Stable preference

## Session Notes
""",
                encoding="utf-8",
            )
            legacy_identity.write_text("Legacy identity context.", encoding="utf-8")

            with (
                patch.object(memory, "MEMORY_FILE", memory_file),
                patch.object(memory, "IDENTITY_FILE", primary_identity),
                patch.object(memory, "LEGACY_IDENTITY_FILE", legacy_identity),
            ):
                context = memory.as_context_string()

        self.assertIn("Identity context: Legacy identity context.", context)

    def test_load_coding_guidelines_text_reads_file_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            guide = tmpdir / "coding_guidelines.md"
            guide.write_text("Surgical changes only.", encoding="utf-8")
            with patch.object(memory, "CODING_GUIDELINES_FILE", guide):
                loaded = memory.load_coding_guidelines_text()
        self.assertEqual(loaded, "Surgical changes only.")


if __name__ == "__main__":
    unittest.main()
