"""Unit tests that the documented configuration is actually forwarded.

Run: python3 -m unittest discover -s tests   (no container needed)
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPOSE = ROOT / "docker-compose.yml"
README = ROOT / "README.md"


def documented_variables():
    """Names from the README configuration table."""
    names = set()
    for line in README.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\|\s*`([A-Z][A-Z0-9_]*)`\s*\|", line)
        if match:
            names.add(match.group(1))
    return names


def variables_documented_anywhere():
    """Names documented in the README or in a docs/ page."""
    names = documented_variables()
    for page in (ROOT / "docs").glob("*.md"):
        names.update(re.findall(r"\b([A-Z][A-Z0-9_]{2,})\b", page.read_text(encoding="utf-8")))
    return names


def forwarded_variables():
    """Names the compose file passes to the container or interpolates."""
    text = COMPOSE.read_text(encoding="utf-8")
    names = set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", text))
    names.update(re.findall(r"^ {6}([A-Z][A-Z0-9_]*):", text, re.MULTILINE))
    return names


class ComposeForwardsDocumentedSettingsTest(unittest.TestCase):
    def test_readme_table_is_found(self):
        self.assertIn("PUSH_PASSWORD", documented_variables())
        self.assertIn("SESSION_LIMIT", documented_variables())

    def test_every_documented_variable_reaches_the_container(self):
        missing = documented_variables() - forwarded_variables()
        self.assertEqual(missing, set(), f"documented but not in docker-compose.yml: {sorted(missing)}")

    def test_every_compose_variable_is_documented(self):
        extra = forwarded_variables() - variables_documented_anywhere()
        self.assertEqual(extra, set(), f"in docker-compose.yml but documented nowhere: {sorted(extra)}")


if __name__ == "__main__":
    unittest.main()
