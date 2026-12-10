"""Retrieve only the latest successful FF2iOS IPA, verify, and upload to Drive."""
import hashlib, json, os, re, time, zipfile, shutil, subprocess, tempfile
from urllib.parse import urlsplit
from pathlib import Path
import requests
from run_colab import drive_api, list_children, create_folder
REPO="joao9vegeto-stack/KintTany"
TITLE="01004BC0166CC000"
FOLDER="17jXX1--KwG4pmo_qPKLFNnVg6vwIBB0b"
CHUNK=64*1024*1024

def progress(label, done, size, started, initial=0):
    elapsed=max(time.monotonic()-started,0.001)
    speed=max(0,done-initial)/elapsed/2**20
    chunks=(size+CHUNK-1)//CHUNK
    completed=min(chunks,(done+CHUNK-1)//CHUNK)
    print(f"{label}: chunk {completed}/{chunks} | {done/size:.1%} | {done/2**20:,.1f}/{size/2**20:,.1f} MiB | {speed:.1f} MiB/s",flush=True)

def upload_verified(drive, ipa, folder, name, expected_sha):
    from googleapiclient.http import MediaFileUpload
    size=ipa.stat().st_size
    md5=hashlib.md5()
    with ipa.open("rb") as src:
        for block in iter(lambda:src.read(8<<20),b""): md5.update(block)
    expected_md5=md5.hexdigest()
    for existing in list_children(drive,folder):
        if existing.get("name")==name and int(existing.get("size",0))==size and existing.get("md5Checksum")==expected_md5:
            print("Drive: IPA idêntica já disponível; upload dispensado.",flush=True)
            return {"id":existing["id"],"name":name,"size":size,"sha256":expected_sha}
    print(f"Colab → Drive: upload resumível, chunks de 64 MiB ({CHUNK:,} bytes); {(size+CHUNK-1)//CHUNK} chunks, último pode ser menor.",flush=True)
    media=MediaFileUpload(str(ipa),mimetype="application/octet-stream",chunksize=CHUNK,resumable=True)
    request=drive.files().create(body={"name":name,"parents":[folder]},media_body=media,fields="id,name,size,md5Checksum,webViewLink",supportsAllDrives=True)
    started=time.monotonic()
    result=None
    while result is None:
        status,result=request.next_chunk(num_retries=5)
        if status is not None:
            progress("Colab → Drive",int(status.resumable_progress),size,started)
        if result is not None:
            progress("Colab → Drive",size,size,started)
    if int(result.get("size",-1))!=size or result.get("md5Checksum")!=expected_md5:
        raise RuntimeError("Drive: tamanho ou MD5 divergente; upload não validado.")
    print(f"Drive: tamanho e MD5 confirmados ({expected_md5}).",flush=True)
    return {"id":result["id"],"name":name,"size":size,"sha256":expected_sha}

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(8<<20),b""): h.update(b)
    return h.hexdigest()
def normalize_token(value):
    # Accept a copied token or a copied Authorization value, not a shell command.
    value = (value or "").strip().strip("\"'").strip()
    value = re.sub(r"^(?:Authorization:\s*)?(?:Bearer|token)\s+", "", value, flags=re.I).strip().strip("\"'").strip()
    return value if value and not any(c.isspace() for c in value) else ""

class ExplicitAuth(requests.auth.AuthBase):
    def __init__(self, token=""):
        self.token = token
    def __call__(self, request):
        # Explicit auth prevents requests from silently using ~/.netrc instead.
        if self.token:
            request.headers["Authorization"] = "Bearer " + self.token
        else:
            request.headers.pop("Authorization", None)
        return request

def github_browser_token():
    """Authenticate via official GitHub CLI device flow; never print/store a PAT."""
    if not shutil.which("gh"):
        print("Instalando GitHub CLI oficial pelo gerenciador de pacotes...",flush=True)
        subprocess.run(["apt-get","update","-qq"],check=True)
        subprocess.run(["apt-get","install","-y","-qq","gh"],check=True)
    if not shutil.which("gh"):
        raise RuntimeError("GitHub CLI indisponível.")
    env=os.environ.copy()
    for key in ("GH_TOKEN","GITHUB_TOKEN","GH_ENTERPRISE_TOKEN","GITHUB_ENTERPRISE_TOKEN","GH_HOST","GH_DEBUG","GH_FORCE_TTY"):
        env.pop(key,None)
    env.update({"GH_BROWSER":"/bin/true","BROWSER":"/bin/true","GH_PROMPT_DISABLED":"1","NO_COLOR":"1"})
    print("Abra https://github.com/login/device no Safari, entre na sua conta GitHub e digite o código exibido abaixo.",flush=True)
    print("Autorize o GitHub CLI; o notebook continuará após a autorização. Não é necessário colar PAT.",flush=True)
    # Isolate the CLI's temporary credential storage; delete it after obtaining
    # the OAuth token. The token is kept only in Python memory for this transfer.
    with tempfile.TemporaryDirectory(prefix="ffvii-gh-auth-") as cfg:
        env["GH_CONFIG_DIR"]=cfg
        proc=subprocess.Popen(["gh","auth","login","--hostname","github.com","--web","--git-protocol","https","--skip-ssh-key"],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1)
        try:
            for line in proc.stdout:
                print(line.rstrip(),flush=True)
            if proc.wait()!=0:
                raise RuntimeError("Login GitHub não concluído; utilize o link direto do artefato ou execute a célula novamente.")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
        token=subprocess.check_output(["gh","auth","token","--hostname","github.com"],env=env,text=True).strip()
    if not normalize_token(token):
        raise RuntimeError("GitHub CLI não retornou credencial válida.")
    return token

def artifact_redirect(artifact_id, token=None, login=None):
    endpoint=f"https://api.github.com/repos/{REPO}/actions/artifacts/{artifact_id}/zip"
    headers={"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    candidate=normalize_token(token)
    login=login or github_browser_token
    used_browser=False
    while True:
        if not candidate:
            if used_browser:
                raise RuntimeError("OAuth não retornou credencial válida.")
            candidate=normalize_token(login())
            used_browser=True
        r=requests.get(endpoint,headers=headers,auth=ExplicitAuth(candidate),timeout=60,allow_redirects=False)
        if r.status_code==302 and urlsplit(r.headers.get("Location","")).scheme=="https":
            return r.headers["Location"],candidate
        if r.status_code in (401,403,404):
            if r.status_code==403 and r.headers.get("X-RateLimit-Remaining")=="0":
                raise RuntimeError("GitHub: limite de API atingido.")
            if used_browser:
                raise RuntimeError(f"GitHub recusou o OAuth (HTTP {r.status_code}). Abra a página do run com sua conta GitHub e baixe o ZIP diretamente.")
            print(f"GitHub recusou a credencial anterior (HTTP {r.status_code}); usando login oficial pelo navegador, sem solicitar PAT.",flush=True)
            candidate=""
            continue
        r.raise_for_status()
        raise RuntimeError(f"GitHub: redirecionamento inesperado ({r.status_code})")

def transfer(token=None):
    headers={"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    api_url="https://api.github.com/repos/"+REPO
    def get(path,**kwargs):
        # Public workflow metadata needs no PAT. Never let an invalid secret
        # block discovering the latest successful run.
        r=requests.get(api_url+path,headers=headers,auth=ExplicitAuth(),timeout=60,**kwargs)
        r.raise_for_status()
        return r
    runs=[]
    for workflow in ("ffvii.yml",):
        response=get(f"/actions/workflows/{workflow}/runs",params={"branch":"FF2iOS","status":"success","per_page":100})
        runs.extend(response.json()["workflow_runs"])
    if not runs: raise RuntimeError("Ainda não existe build FF2iOS bem-sucedido.")
    runs.sort(key=lambda x:x["id"],reverse=True)
    run=runs[0]
    arts=get(f"/actions/runs/{run['id']}/artifacts",params={"per_page":100}).json()["artifacts"]
    valid=[a for a in arts if a["name"]==f"FF2iOS-CrisisCoreFFVII-{run['run_number']}" and not a["expired"]]
    if len(valid)!=1: raise RuntimeError("O último build não tem exatamente um artefato IPA disponível.")
    art=valid[0]; size=art["size_in_bytes"]; digest=art.get("digest","")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}",digest): raise RuntimeError("GitHub não informou SHA-256 do artefato.")
    print("="*64,flush=True)
    print("FF2iOS — ÚLTIMA IPA BEM-SUCEDIDA LOCALIZADA",flush=True)
    print(f"Build: #{run['run_number']} | Run ID: {run['id']}",flush=True)
    print(f"Commit da IPA: {run['head_sha']}",flush=True)
    print(f"Run: https://github.com/{REPO}/actions/runs/{run['id']}",flush=True)
    print(f"Commit: https://github.com/{REPO}/commit/{run['head_sha']}",flush=True)
    print(f"Artefato: {art['name']} (ID {art['id']})",flush=True)
    print(f"ZIP: {size:,} bytes ({size/2**30:.2f} GiB)",flush=True)
    print(f"Download e upload: 64 MiB por chunk ({CHUNK:,} bytes); último pode ser menor.",flush=True)
    print(f"GitHub → Colab: {(size+CHUNK-1)//CHUNK} chunks.",flush=True)
    print("="*64,flush=True)
    work=Path("/content/ffvii-transfer")/str(art["id"]);work.mkdir(parents=True,exist_ok=True)
    archive=work/"artifact.zip"; partial=work/"artifact.zip.part"
    if not archive.exists() or archive.stat().st_size!=size or sha(archive)!=digest[7:]:
        if partial.exists() and partial.stat().st_size>size: partial.unlink()
        done=partial.stat().st_size if partial.exists() else 0
        # Retome somente ranges completos: uma interrupção pode deixar meio chunk.
        if done<size and done%CHUNK:
            done=done//CHUNK*CHUNK
            with partial.open("r+b") as out: out.truncate(done)
        initial=done
        started=time.monotonic()
        if initial: print(f"Retomando download em {initial/2**20:,.0f} MiB já armazenados.",flush=True)
        # Validate the actual download permission before the range retry loop.
        # If a saved secret was refused, ask for a fresh value in the same cell.
        url,token=artifact_redirect(art["id"],token)
        print("GitHub: acesso ao ZIP autorizado.",flush=True)
        while done<size:
            end=min(size,done+CHUNK)-1
            for attempt in range(5):
                try:
                    if done!=initial or attempt:
                        url,token=artifact_redirect(art["id"],token)
                    with requests.get(url,headers={"Range":f"bytes={done}-{end}","Accept-Encoding":"identity"},stream=True,timeout=(30,180)) as resp:
                        if resp.status_code!=206 or resp.headers.get("Content-Range")!=f"bytes {done}-{end}/{size}": raise RuntimeError("Range inválido")
                        with partial.open("ab") as out:
                            for b in resp.iter_content(1<<20):out.write(b)
                    if partial.stat().st_size!=end+1:raise RuntimeError("Range incompleto")
                    break
                except Exception:
                    if partial.exists():
                        with partial.open("r+b") as out:out.truncate(done)
                    if attempt==4:raise
                    time.sleep(2**attempt)
            done=end+1;progress("GitHub → Colab",done,size,started,initial)
        if sha(partial)!=digest[7:]:
            partial.unlink();raise RuntimeError("SHA-256 do artefato divergente")
        partial.replace(archive)
        print("ZIP: SHA-256 confirmado.",flush=True)
    else:
        print("ZIP completo já presente e verificado; download dispensado.",flush=True)
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        ipas=[n for n in names if n.endswith(".ipa") and not n.endswith("/")]
        reports=[n for n in names if Path(n).name=="build-report.json"]
        if len(ipas)!=1 or len(reports)!=1:raise RuntimeError("Artefato ambíguo")
        report=json.loads(z.read(reports[0]))
        if (report.get("project"),report.get("title_id"),report.get("github_sha"))!=("FF2iOS",TITLE,run["head_sha"]) or not re.fullmatch(r"v[1-9][0-9]*",report.get("package_version","")):raise RuntimeError("Proveniência incompatível")
        ipa=work/"FF2iOS-CrisisCoreFFVII.ipa"
        with z.open(ipas[0]) as inp,ipa.open("wb") as out:
            for b in iter(lambda:inp.read(8<<20),b""):out.write(b)
    if ipa.stat().st_size!=report["ipa_size_bytes"] or sha(ipa)!=report["ipa_sha256"]:raise RuntimeError("IPA divergente do relatório")
    with zipfile.ZipFile(ipa) as z:
        prefix=f"Payload/DmShell.app/Frameworks/DmGame{TITLE}.framework/"
        names=z.namelist()
        assert "Payload/DmShell.app/DmShell" in names
        assert prefix+"game.manifest.json" in names
        manifest=json.loads(z.read(prefix+"game.manifest.json"))
        assert manifest["title_id"].upper()==TITLE and prefix+manifest["framework_executable"] in names
        config=json.loads(z.read(prefix+"dm/launcher.json"))
        assert any(s.get("env")=="DM_FPS_TARGET" for s in config["settings"])
        assert not any(n.lower().endswith(("/romfs.img",".xci",".nsp","/prod.keys")) or "/aoc/" in n.lower() for n in names)
        assert z.testzip() is None
    drive=drive_api()
    dirs=[x for x in list_children(drive,FOLDER) if x["name"]=="ipa" and x.get("mimeType")=="application/vnd.google-apps.folder"]
    if len(dirs)>1:raise RuntimeError("Pasta ipa ambígua")
    folder=dirs[0]["id"] if dirs else create_folder(drive,"ipa",FOLDER)
    print(f"IPA validada: {ipa.stat().st_size:,} bytes | SHA-256: {report['ipa_sha256']}",flush=True)
    name=f"FF2iOS-build{run['run_number']}-run{run['id']}-{run['head_sha'][:12]}-{report['ipa_sha256'][:12]}.ipa"
    result=upload_verified(drive,ipa,folder,name,report["ipa_sha256"])
    print(f"Drive: https://drive.google.com/file/d/{result['id']}/view",flush=True)
    print("IPA verificada:",result,"\nRun:",run["id"],"Commit:",run["head_sha"],flush=True)
    return result
