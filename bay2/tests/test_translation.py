import sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"colab"))
from translation import mod_files, USA
class TranslationTests(unittest.TestCase):
    def test_correct_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"mod.zip"
            with zipfile.ZipFile(p,"w") as z:
                z.writestr(f"atmosphere/contents/{USA}/romfs/data/test.bin",b"translated")
            with zipfile.ZipFile(p) as z:
                files,title=mod_files(z)
                self.assertEqual(title,USA)
                self.assertEqual(list(files),["data/test.bin"])
    def test_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"mod.zip"
            with zipfile.ZipFile(p,"w") as z:
                z.writestr(f"{USA}/romfs/../bad",b"x")
            with zipfile.ZipFile(p) as z:
                with self.assertRaises(ValueError): mod_files(z)
