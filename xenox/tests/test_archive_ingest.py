"""Test RAR fallback ordering and multipart guard without game files or apt."""
import importlib.util, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"colab"))
sys.path.insert(0,str(ROOT))
import archive_ingest as arc
class ExtractTests(unittest.TestCase):
    def test_multipart_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"base.part1.rar";p.write_bytes(b"Rar!"+b"0"*100)
            with patch.object(arc,"_install_rar_reader") as install:
                with self.assertRaisesRegex(RuntimeError,"base.part2.rar"):
                    arc.extract_packages(p,Path(tmp)/"out",".nsp",1)
                install.assert_not_called()
    def test_existing_unrar_preferred_and_xci_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(1,4): (root/f"base.part{i}.rar").write_bytes(b"Rar!"+b"0"*100)
            def run(command,directory,label):
                self.assertEqual(command[0],"/usr/bin/unrar")
                (directory/"base.xci").write_bytes(b"\0"*256+b"HEAD"+b"0"*256)
                return 0,"OK"
            with patch.object(arc.shutil,"which",side_effect=lambda k:"/usr/bin/"+k if k in ("unrar","7z") else None), patch.object(arc,"_run_extractor",side_effect=run), patch.object(arc,"_install_rar_reader") as install:
                files=arc.extract_packages(root/"base.part1.rar",root/"out",".xci",1)
                self.assertEqual(len(files),1)
                install.assert_not_called()


class TranslationDownloadTests(unittest.TestCase):
    def test_direct_get_without_range_and_public_page_fallback(self):
        import io, zipfile
        from unittest.mock import MagicMock
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("0100453019AA8000/romfs/test.bin",b"data")
        payload=buf.getvalue()
        def response(status, body=b"", text=""):
            r=MagicMock()
            r.__enter__.return_value=r
            r.status_code=status
            r.headers={"Content-Length":str(len(body))}
            r.text=text
            r.iter_content.return_value=[body[:2],body[2:]]
            return r
        denied=response(403)
        landing=response(200,text='<a id="downloadButton" href="https://download1.mediafire.com/file.zip">Download</a>')
        download=response(200,payload)
        with tempfile.TemporaryDirectory() as tmp, patch.object(arc.requests,"Session") as factory:
            session=factory.return_value.__enter__.return_value
            session.get.side_effect=[denied,landing,download]
            dest=Path(tmp)/"translation.zip"
            arc.download_translation("https://download2.mediafire.com/old.zip",dest)
            self.assertEqual(dest.read_bytes(),payload)
            self.assertEqual(session.get.call_count,3)
            for call in session.get.call_args_list:
                self.assertNotIn("Range",call.kwargs["headers"])
