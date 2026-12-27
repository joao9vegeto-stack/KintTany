"""Read-only, bounded static analysis; never execute or publish a PE image."""
import collections
import hashlib
import json
import os
import pathlib
import tempfile
import time
import zipfile
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

ROOT_ID="1yP1Kd0DZip3_KwbzYnmZVyWgDslQh7TW"
EXE=("10z4RQzuQiK2C9vsbbEDf9Pn-71YXsFJ0",29981696,"509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac")
BASE=("1qnTeHgp72UQV-2EBgnnRHoy2fdWtX9hG",30613799,"13c7de6cf0a6b2ed9eb359f79cec7cbdca10fbd3224131dc0b38fd549344e46f")
CHUNK=8*1024*1024

def get(api,spec,path):
    id,size,sha=spec
    m=api.files().get(fileId=id,fields="id,size,parents,trashed,sha256Checksum",supportsAllDrives=True).execute(num_retries=5)
    if m.get("trashed") or ROOT_ID not in m.get("parents",[]) or int(m["size"])!=size or m.get("sha256Checksum") not in (None,sha):
        raise RuntimeError("Drive source mismatch")
    start=time.monotonic()
    with path.open("wb") as f:
        downloader=MediaIoBaseDownload(f,api.files().get_media(fileId=id,supportsAllDrives=True),chunksize=CHUNK)
        done=False
        while not done:
            s,done=downloader.next_chunk(num_retries=5)
            if s:
                n=s.resumable_progress
                speed=n/max(time.monotonic()-start,.01)
                print(f"Download {100*n/size:.1f}% | {speed/1024**2:.1f} MiB/s | ETA {max(size-n,0)/max(speed,1):.1f}s",flush=True)
    if path.stat().st_size!=size or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
        raise RuntimeError("SHA-256 mismatch")

def name(x):
    return x.decode("ascii","replace").lower()

def imports(pe,attr):
    return {name(x.dll):len(x.imports) for x in getattr(pe,attr,[])}

def main():
    print("[1/4] Verify uploaded executable and previous inventory",flush=True)
    info=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    credentials=service_account.Credentials.from_service_account_info(info,scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=credentials,cache_discovery=False)
    with tempfile.TemporaryDirectory() as td:
        root=pathlib.Path(td)
        get(api,EXE,root/"current.exe")
        get(api,BASE,root/"base.zip")
        with zipfile.ZipFile(root/"base.zip") as z:
            item=z.getinfo("binary-inventory.json")
            if item.file_size>8*1024**2:
                raise RuntimeError("Invalid inventory size")
            base=json.loads(z.read(item))
        previous=next((f for f in base["files"] if pathlib.PurePosixPath(f["path"]).name.lower()=="ssss.exe"),None)
        print("[2/4] Read PE headers, import tables, relocations and TLS",flush=True)
        pe=pefile.PE(str(root/"current.exe"),fast_load=True)
        if pe.FILE_HEADER.Machine!=0x14c or pe.OPTIONAL_HEADER.Magic!=0x10b:
            raise RuntimeError("Expected 32-bit x86 PE")
        directories=["IMAGE_DIRECTORY_ENTRY_IMPORT","IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT","IMAGE_DIRECTORY_ENTRY_BASERELOC","IMAGE_DIRECTORY_ENTRY_TLS"]
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY[x] for x in directories])
        imp=imports(pe,"DIRECTORY_ENTRY_IMPORT")
        delay=imports(pe,"DIRECTORY_ENTRY_DELAY_IMPORT")
        exe_sections=[s for s in pe.sections if s.Characteristics&0x20000000]
        print("[3/4] Linear opcode sampling (not CFG or recompilation coverage)",flush=True)
        decoder=Cs(CS_ARCH_X86,CS_MODE_32)
        decoder.skipdata=True
        counts=collections.Counter()
        section_report=[]
        for s in exe_sections:
            raw=s.get_data()
            data=raw[:min(len(raw),int(s.Misc_VirtualSize) or len(raw),2*1024**2)]
            for addr,size,mnemonic,operands in decoder.disasm_lite(data,pe.OPTIONAL_HEADER.ImageBase+s.VirtualAddress):
                counts[mnemonic]+=1
            section_report.append({"raw_bytes":len(raw),"sampled_bytes":len(data)})
        groups={"graphics":[],"audio":[],"input":[],"system":[],"other":[]}
        for dll in sorted(set(imp)|set(delay)):
            if dll.startswith(("d3d","dxgi","d3dx","opengl")): k="graphics"
            elif dll.startswith(("xaudio","dsound","x3daudio","winmm","fmod")): k="audio"
            elif dll.startswith(("xinput","dinput")): k="input"
            elif dll in {"kernel32.dll","user32.dll","gdi32.dll","advapi32.dll","ole32.dll","shell32.dll","ntdll.dll"}: k="system"
            else: k="other"
            groups[k].append(dll)
        result={"machine":"x86 PE32","current_sha256":EXE[2],"source_provenance":"third-party installation, not verified official",
                "same_as_base":previous["sha256"]==EXE[2] if previous else None,
                "file_bytes":EXE[1],"entrypoint_rva":hex(pe.OPTIONAL_HEADER.AddressOfEntryPoint),
                "image_size":pe.OPTIONAL_HEADER.SizeOfImage,"section_count":len(pe.sections),
                "executable_sections":section_report,"imports":imp,"delay_imports":delay,
                "dependency_groups":groups,"tls_directory_present":hasattr(pe,"DIRECTORY_ENTRY_TLS"),
                "relocation_blocks":len(getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[])),
                "linear_sample_instruction_count":sum(counts.values()),
                "linear_sample_top_mnemonics":counts.most_common(35),
                "limitations":["linear samples may include data or unreachable code","no code lifted from game","no game execution","no authentication behavior modified"]}
        pe.close()
        print("[4/4] Write metadata-only report",flush=True)
        out=pathlib.Path("build-ssss")
        out.mkdir(exist_ok=True)
        (out/"pe-summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
        print(json.dumps(result,indent=2),flush=True)
        print("STATIC_PE_ANALYSIS_OK",flush=True)
if __name__=="__main__":
    main()
