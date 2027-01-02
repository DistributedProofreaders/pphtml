"""Run with python tests/test_alt_filenames.py (requires pphtml's dependencies and file)."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


class AltFilenames(unittest.TestCase):
    def report(self, body, images=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            if images:
                (root / "images").mkdir()
                Image.new("RGB", (32, 32)).save(root / "images" / "tb.jpg")
            (root / "sample.html").write_text(
                '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
                '<title>Test</title>\n<style>\n</style>\n</head>\n<body>\n<h1>Test</h1>\n'
                + body + '\n</body>\n</html>\n', encoding="utf-8"
            )
            script = Path(__file__).resolve().parents[1] / "pphtml.py"
            subprocess.run(
                [sys.executable, "-X", "utf8", str(script), "-i", "sample.html", "-o", "report.html"],
                cwd=root, check=True,
            )
            return (root / "report.html").read_text(encoding="utf-8")

    def test_issue_17(self):
        report = self.report('<img alt="Thought break.jpg"  src="images/tb.jpg">')
        self.assertIn("[pass] all target images", report)
        self.assertIn("[pass] all images in", report)
        self.assertIn("warn</span>] image alt tag tests", report)
        self.assertIn("image filename in alt text on line 11", report)

    def test_real_missing_and_unused_files(self):
        report = self.report("<img ALT = 'Thought\ntb.jpg' src='images/absent.png'>")
        self.assertIn("image filename in alt text on line 11", report)
        self.assertIn("image 'tb.jpg' in images folder not used", report)
        self.assertIn("image 'absent.png' referenced", report)
        self.assertNotIn("some images have no alt tag", report)

    def test_attribute_variants_without_images_folder(self):
        report = self.report(
            '<IMG title="a > b"\n alt=map.JPEG><img alt="A &amp; B&#46;png">\n'
            '<img alt=\'See 猫.svg and dog.jpg.\' /><img alt="tree.png">', images=False
        )
        self.assertEqual(report.count("image filename in alt text on line 11"), 1)
        self.assertEqual(report.count("image filename in alt text on line 12"), 1)
        self.assertEqual(report.count("image filename in alt text on line 13"), 2)

    def test_other_text_and_existing_errors(self):
        report = self.report(
            '<!-- <img alt="no.jpg"> -->\n<p alt="no.jpg">Image.jpg</p>\n'
            '<img title="photo.jpg" data-alt="no.png" alt="Cat">\n'
            '<img alt="A .jpg, a.jpgx or a.jpg.txt">\n<img alt="">\n<img alt=" ">\n<img>',
            images=False,
        )
        self.assertNotIn("image filename in alt text", report)
        self.assertIn("1 images with missing alt tags", report)
        self.assertIn("1 images with empty alt tags", report)
        self.assertIn("1 images with blank alt tags", report)


if __name__ == "__main__":
    unittest.main()
