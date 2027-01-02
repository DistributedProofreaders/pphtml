"""Run with python tests/test_wrapped_links.py from a pphtml checkout."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PPHTML = Path(__file__).resolve().parents[1] / "pphtml.py"


class WrappedLinks(unittest.TestCase):
    def report(self, body):
        # Keep the first line of the test body at line 12 for the diagnostics.
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Test</title>
<style>

</style>
</head>
<body>
<h1>Test</h1>
{body}
</body>
</html>
"""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.html"
            source.write_text(html, encoding="utf-8")
            subprocess.run(
                [sys.executable, "-X", "utf8", str(PPHTML),
                 "-i", source.name, "-o", "report.html"],
                cwd=directory,
                check=True,
            )
            result = (Path(directory) / "report.html").read_text(encoding="utf-8")
            self.assertIn("run complete", result)
            return result

    def test_wrapped_attributes(self):
        result = self.report("""<a href=
"#one">Go</a><a href="#two">Go</a>
<p id
= "one">1</p><p id=
'two'>2</p>""")
        self.assertIn("2 internal links to 2 expected targets", result)
        self.assertIn("2 actual internal targets", result)
        self.assertIn("[pass] all links resolve", result)
        self.assertIn("[pass] all targets referenced", result)

    def test_matching_id_and_name_on_one_anchor(self):
        result = self.report('<a href="#one">Go</a>\n<a id="one"\nname="one">One</a>')
        self.assertNotIn("duplicate target", result)
        self.assertIn("1 actual internal targets", result)
        self.assertIn("[pass] all links resolve", result)

    def test_wrapped_meta_name_is_not_a_target(self):
        result = self.report(
            '<meta\nname="description" content="Example"><p id="one">Hi</p>\n'
            '<a href="#one">Go</a>'
        )
        self.assertIn("1 actual internal targets", result)
        self.assertIn("[pass] all targets referenced", result)
        self.assertIn("[pass] all links resolve", result)

    def test_missing_target_reports_start_of_link(self):
        result = self.report('<a href=\n"#missing">Go</a>')
        self.assertIn("target missing referenced from line 12 not found", result)

    def test_duplicate_targets_report_start_of_each_tag(self):
        result = self.report('<a id="one">1</a>\n<p\nid="one">Again</p>')
        self.assertIn("one duplicate target on lines 12 13", result)

    def test_legacy_named_anchor(self):
        result = self.report("<a href='#one'>Go</a>\n<a name='one'>1</a>")
        self.assertIn("[pass] all links resolve", result)
        self.assertIn("1 actual internal targets", result)


if __name__ == "__main__":
    unittest.main()
