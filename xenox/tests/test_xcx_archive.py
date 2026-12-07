import io, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"colab"))
import xcx_archive as xa

class ArchiveTests(unittest.TestCase):
    def test_stream_replacement(self):
        path="bdat/us/common_ms.bdat"
        h=xa.path_hash(path)
        raw=xa.HEAD.pack(b"arh2",2,16,0)+xa.ENTRY.pack(h,3,0)+xa.ENTRY.pack(123,4,9)
        data=b"old"+b"\0"*13+b"keep"+b"\0"*12
        with tempfile.TemporaryDirectory() as tmp:
            img=Path(tmp)/"romfs"
            img.write_bytes(raw+data)
            index={"sts.arh":(False,0,len(raw)),"sts.ard":(False,len(raw),len(data))}
            with zipfile.ZipFile(Path(tmp)/"mod.zip","w") as z: z.writestr(path,b"translated longer than 16")
            with zipfile.ZipFile(Path(tmp)/"mod.zip") as z:
                mods={path:z.getinfo(path)}
                plans,found=xa.make_plans(img,index,mods)
                self.assertEqual(found,{path})
                p=plans["sts.ard"]; out=io.BytesIO()
                with img.open("rb") as inp: xa.stream_data(p,inp,out,z,mods)
                new=p["header_bytes"]+out.getvalue()
                img.write_bytes(new)
                idx={"sts.arh":(False,0,len(raw)),"sts.ard":(False,len(raw),len(out.getvalue()))}
                records=xa.verify_plans(img,idx,plans,z,mods)
                self.assertEqual(set(records),{path})
                self.assertTrue(out.getvalue().endswith(b"keep"+b"\0"*12))
                self.assertEqual(xa.parse_header(p["header_bytes"],len(out.getvalue()))[1][1][2],9)
    def test_truncated(self):
        with self.assertRaises(ValueError): xa.parse_header(b"arh2",0)
