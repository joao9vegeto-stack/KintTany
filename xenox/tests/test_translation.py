import sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"colab"))
from translation import mod_files, translation_sets, select_release, USA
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

    def test_release_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"mod.zip"
            with zipfile.ZipFile(p,"w") as z:
                for version,data in (("1.0.1",b"old"),("1.0.2",b"new")):
                    root=f"XBXDE_NX_STEINS/{version}/Nintendo Switch/{USA}"
                    z.writestr(root+"/romfs/bdat/us/common_ms.bdat",data)
                    z.writestr(root+"/exefs/subsdk9",data)
                z.writestr(f"XBXDE_NX_STEINS/1.0.2/Emulator/{USA}/romfs/bdat/us/common_ms.bdat",b"other")
            with zipfile.ZipFile(p) as z:
                sets=translation_sets(z)
                self.assertEqual(set(sets),{"1.0.1","1.0.2"})
                for version,data in (("1.0.1",b"old"),("1.0.2",b"new")):
                    files,_=mod_files(z,version)
                    self.assertEqual(z.read(files["bdat/us/common_ms.bdat"]),data)
                with self.assertRaises(ValueError): mod_files(z)
                with self.assertRaises(ValueError): select_release(sets,"2.0.0")
                self.assertEqual(select_release(sets,"2.0.0",True),"1.0.2")
                self.assertEqual(select_release(sets,"1.0.1"),"1.0.1")
