"""Streaming HTTPS downloads of authorized personal backups, with safe retry."""
import hashlib,json,re,time
from pathlib import Path
from urllib.parse import urlsplit
import requests
from progress import say,digest_pair

def file_type(p):
    with p.open("rb") as f:head=f.read(8)
    if head.startswith(b"Rar!\x1a\x07"):return ".rar"
    if head.startswith(b"PFS0"):return ".nsp"
    raise ValueError("Resposta não é arquivo RAR/NSP: verifique se o link é direto.")

def download_direct(url,root,kind):
    u=urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password:
        raise ValueError("Use um link HTTPS direto para um backup autorizado.")
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(url.encode()).hexdigest()
    part=root/(kind+".https.part");meta=root/(kind+".https.json")
    try:state=json.loads(meta.read_text())
    except (OSError,ValueError):state={}
    if state.get("key")!=key:
        part.unlink(missing_ok=True);state={"key":key}
    def save():
        tmp=meta.with_suffix(".tmp");tmp.write_text(json.dumps(state));tmp.replace(meta)
    def finish():
        ext=file_type(part)
        sha,md5=digest_pair(part)
        out=root/(kind+ext);part.replace(out)
        meta.unlink(missing_ok=True)
        return out,ext,{"id":"https:"+key,"md5Checksum":md5,"sha256":sha,"size":out.stat().st_size}
    with requests.Session() as session:
        session.max_redirects=8
        for attempt in range(1,7):
            offset=part.stat().st_size if part.exists() else 0
            if offset and offset==state.get("total") and state.get("complete"):
                return finish()
            validator=state.get("etag") or state.get("last_modified")
            if offset and (not validator or offset>=state.get("total",float("inf"))):
                part.unlink(missing_ok=True);offset=0
            headers={"Accept-Encoding":"identity"}
            if offset:
                headers.update(Range=f"bytes={offset}-",**{"If-Range":validator})
            try:
                with session.get(url,headers=headers,stream=True,timeout=(25,60),allow_redirects=True) as r:
                    if any(urlsplit(x.url).scheme!="https" for x in [*r.history,r]):
                        raise ValueError("Redirecionamento não HTTPS recusado.")
                    if r.status_code in (401,403,404,410):
                        raise ValueError(f"HTTP {r.status_code}: link inválido, expirado ou sem permissão.")
                    if r.status_code not in (200,206):
                        raise OSError(f"HTTP {r.status_code}")
                    if r.headers.get("Content-Encoding","identity").lower()!="identity":
                        raise ValueError("Servidor aplicou compactação de transporte incompatível.")
                    ctype=r.headers.get("Content-Type","").lower()
                    if "text/html" in ctype or "application/json" in ctype:
                        raise ValueError("O link retornou uma página, não um arquivo.")
                    if r.status_code==206:
                        m=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",r.headers.get("Content-Range",""))
                        if not offset or not m or int(m[1])!=offset or int(m[3])!=state.get("total") or int(m[2])!=int(m[3])-1:
                            part.unlink(missing_ok=True);state={"key":key};save()
                            raise OSError("Range incompatível; reiniciando com segurança.")
                        if state.get("etag") and r.headers.get("ETag") and r.headers["ETag"]!=state["etag"]:
                            part.unlink(missing_ok=True);state={"key":key};save()
                            raise OSError("Arquivo remoto mudou.")
                        total=int(m[3])
                    else:
                        offset=0
                        total=int(r.headers.get("Content-Length") or 0)
                    state={"key":key,"total":total,"etag":r.headers.get("ETag") or (validator if r.status_code==206 and state.get("etag") else None),"last_modified":r.headers.get("Last-Modified"),"complete":False}
                    if state["etag"] and state["etag"].startswith("W/"):state["etag"]=None
                    save()
                    start=time.monotonic();last=0;done=offset
                    with part.open("ab" if offset else "wb") as out:
                        for chunk in r.iter_content(1024*1024):
                            if not chunk:continue
                            out.write(chunk);done+=len(chunk)
                            if not offset and done>=8 and done==len(chunk):
                                if not (chunk.startswith(b"Rar!\x1a\x07") or chunk.startswith(b"PFS0")):
                                    raise ValueError("Resposta não contém um RAR ou NSP válido.")
                            now=time.monotonic()
                            if now-last>=2 or (total and done==total):
                                pct=f"{done/total:.1%} | " if total else ""
                                say(f"DOWNLOAD {kind.upper()}: {pct}{done/2**20:.1f} MiB"+(f"/{total/2**20:.1f} MiB" if total else "")+f" | {(done-offset)/2**20/max(.01,now-start):.1f} MiB/s")
                                last=now
                    if total and done!=total:raise OSError("Download incompleto.")
                    if done<8:raise ValueError("Arquivo vazio ou inválido.")
                    state.update(total=done,complete=True);save()
                    say(f"DOWNLOAD {kind.upper()} CONCLUÍDO · {done/2**20:.1f} MiB")
                    return finish()
            except ValueError:
                part.unlink(missing_ok=True);meta.unlink(missing_ok=True);raise
            except (requests.RequestException,OSError) as exc:
                say(f"DOWNLOAD {kind.upper()} · tentativa {attempt}/6 · {type(exc).__name__}")
                if attempt==6:raise RuntimeError(f"Download {kind} falhou; parcial preservado quando retomável.") from None
                time.sleep(min(20,2**attempt))
