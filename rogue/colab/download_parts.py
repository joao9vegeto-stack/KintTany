"""Resumable multipart ZIP download. URLs remain in the user's runtime, never logs."""
import hashlib,json,time,re
from pathlib import Path
from urllib.parse import urlsplit
import requests
from progress import say
def download_part(url,dest,index):
    dest=Path(dest);statefile=dest.with_suffix(dest.suffix+".json");partial=dest.with_suffix(dest.suffix+".part")
    if urlsplit(url).scheme!="https":raise ValueError("HTTPS required")
    key=hashlib.sha256(url.encode()).hexdigest()
    try:s=json.loads(statefile.read_text())
    except (OSError,ValueError):s={}
    if s.get("key")!=key:
        partial.unlink(missing_ok=True);s={"key":key}
    if dest.is_file() and s.get("complete") and dest.stat().st_size==s.get("size"):
        with dest.open("rb") as f: sha=hashlib.file_digest(f,"sha256").hexdigest()
        if sha==s.get("sha256"):say(f"Volume {index}: cache verificado");return
    def save():statefile.write_text(json.dumps(s))
    for attempt in range(1,7):
        offset=partial.stat().st_size if partial.exists() else 0
        validator=s.get("etag") or s.get("modified")
        if offset and not validator:partial.unlink();offset=0
        headers={"Accept-Encoding":"identity"}
        if offset:headers.update({"Range":f"bytes={offset}-","If-Range":validator})
        try:
            with requests.get(url,headers=headers,stream=True,timeout=(25,90),allow_redirects=True) as response:
                if any(urlsplit(r.url).scheme!="https" for r in [*response.history,response]):raise ValueError("Non-HTTPS redirect")
                if response.status_code in (401,403,404,410):raise ValueError(f"Volume {index}: HTTP {response.status_code}, URL expired or unavailable")
                if response.status_code not in (200,206):raise OSError("Unexpected HTTP status")
                if "html" in response.headers.get("Content-Type","").lower() or "json" in response.headers.get("Content-Type","").lower():raise ValueError("URL returned page, not ZIP volume")
                if response.headers.get("Content-Encoding","identity").lower()!="identity":raise ValueError("Compressed transport")
                if response.status_code==206:
                    m=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",response.headers.get("Content-Range",""))
                    if not m or not offset or int(m[1])!=offset or int(m[3])!=s.get("size") or int(m[2])!=int(m[3])-1:
                        partial.unlink(missing_ok=True);s={"key":key};save();raise OSError("Invalid Range")
                    total=int(m[3])
                else:offset=0;total=int(response.headers.get("Content-Length") or 0)
                etag=response.headers.get("ETag")
                if etag and etag.startswith("W/"):etag=None
                if offset and validator!=(etag or response.headers.get("Last-Modified")):
                    partial.unlink(missing_ok=True);s={"key":key};save();raise OSError("Remote validator changed")
                s={"key":key,"size":total,"etag":etag,"modified":response.headers.get("Last-Modified")};save()
                done=offset;last=0;t=time.monotonic()
                with partial.open("ab" if offset else "wb") as f:
                    for chunk in response.iter_content(1024*1024):
                        if not chunk:continue
                        f.write(chunk);done+=len(chunk)
                        now=time.monotonic()
                        if now-last>=3:
                            say(f"ZIP {index}/3: {done/2**20:.1f} MiB"+(f" / {total/2**20:.1f} MiB ({done/total:.1%})" if total else "")+f" | {(done-offset)/2**20/max(.01,now-t):.1f} MiB/s");last=now
                if done<4 or (total and done!=total):raise OSError("Incomplete volume")
                if index==1:
                    with partial.open("rb") as f:
                        if f.read(4) not in (b"PK\x03\x04",b"PK\x07\x08"):raise ValueError("Invalid first ZIP volume")
                with partial.open("rb") as f: sha=hashlib.file_digest(f,"sha256").hexdigest()
                partial.replace(dest);s.update(size=done,sha256=sha,complete=True);save()
                say(f"ZIP {index}: SHA-256 {sha}");return
        except (OSError,requests.RequestException):
            say(f"ZIP {index}: retry {attempt}/6")
            if attempt==6:raise RuntimeError("ZIP download interrupted; verified parts retained") from None
            time.sleep(min(20,2**attempt))
