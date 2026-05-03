import unittest

from tools.markdown import split_frontmatter, unwrap_markdown_response


class MarkdownHelpersTests(unittest.TestCase):
    def test_split_frontmatter_separates_yaml_block(self):
        text = (
            "---\n"
            "title: Test\n"
            "tags:\n"
            "  - one\n"
            "---\n"
            "# Heading\n"
            "Body.\n"
        )
        frontmatter, body = split_frontmatter(text)
        self.assertTrue(frontmatter.startswith("---\n"))
        self.assertIn("title: Test", frontmatter)
        self.assertEqual(body, "# Heading\nBody.\n")

    def test_split_frontmatter_returns_empty_when_not_present(self):
        text = "# Heading\nBody.\n"
        frontmatter, body = split_frontmatter(text)
        self.assertEqual(frontmatter, "")
        self.assertEqual(body, text)

    def test_unwrap_markdown_response_removes_single_outer_fence(self):
        raw = "```markdown\n# Heading\nBody\n```"
        self.assertEqual(unwrap_markdown_response(raw), "# Heading\nBody")

    def test_unwrap_markdown_response_keeps_plain_markdown(self):
        raw = "# Heading\nBody"
        self.assertEqual(unwrap_markdown_response(raw), raw)


if __name__ == "__main__":
    unittest.main()
