import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "colab"))
from source_archive import validate_required_keys

class KeyPreflightTests(unittest.TestCase):
    def test_missing_and_malformed(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "prod.keys"
            for content in ("", "key_area_key_application_16 = invalid"):
                p.write_text(content)
                with self.assertRaisesRegex(RuntimeError, "key_area_key_application_16"):
                    validate_required_keys(p)
    def test_synthetic_format_only(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "prod.keys"
            p.write_text("key_area_key_application_16 = " + "ab"*16 + "\n")
            validate_required_keys(p)
