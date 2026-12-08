"""Verified portable checkpoint for SBlade2iOS, without dispatching Actions."""
from pathlib import Path
import datetime, hashlib, json, sys, tarfile
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drive_chunks import download_drive_file
from archive_ingest import upload_checked, file_hashes
C = json.loads((ROOT / 'config.json').read_text())
FOLDER = C['drive_folder_id']
PREFIX = 'sblade-checkpoint-'
IDENTITY = {k:C[k] for k in ('title_id','engine_pin','package_version')}
def sha(path):
    return file_hashes(Path(path))[1]
def save_checkpoint(api, work, include_romfs=False):
    work = Path(work).resolve()
    version = work / 'extract/v0'
    required = ['patched_v0.key','patched_v0/main.patched.bin','patched_v0/sdk.patched.bin',
                'patched_v0/subsdk2.patched.bin','profile/'+C['title_id']+'/game.tsv',
                'extract/v0/ue_shaders/stamp','extract/v0/ExeFS/main','extract/v0/RomFS.img']
    for name in required:
        if not (work/name).is_file(): raise RuntimeError('Incomplete checkpoint: '+name)
    label = PREFIX + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    archive = work.parent / (label+'.tar')
    manifest = work.parent / (label+'.json')
    def select(info):
        if info.issym() or info.islnk() or not (info.isdir() or info.isfile()): return None
        if info.name == 'extract/v0/RomFS.img': return None
        if any(p.endswith(('.partial','.part')) or '.recovery-' in p for p in Path(info.name).parts): return None
        return info
    with tarfile.open(archive, 'w') as t:
        for name in ('extract','profile','patched_v0','patched_v0.key','nro_v0','nro_v0.key','logs','shader','aoc'):
            p=work/name
            if p.exists(): t.add(p,arcname=name,filter=select)
    data = {**IDENTITY,'format':1,'source':{'romfs_sha256':sha(version/'RomFS.img'),
             'main_sha256':sha(version/'ExeFS/main')},'archive':upload_checked(api,archive,archive.name)}
    if include_romfs:
        data['romfs']=upload_checked(api,version/'RomFS.img',label+'-romfs.img')
    manifest.write_text(json.dumps(data,indent=2))
    rec=upload_checked(api,manifest,manifest.name)
    archive.unlink()
    print('[SBlade2iOS] CHECKPOINT DRIVE VERIFIED:', rec['id'], flush=True)
    return rec
def restore_checkpoint(api, work):
    work=Path(work).resolve()
    if (work/'patched_v0.key').is_file():
        print('[SBlade2iOS] Existing local rewrite cache; restore not needed.')
        return False
    q=f"'{FOLDER}' in parents and trashed = false and name contains '{PREFIX}'"
    files=[]; page=None
    while True:
        result=api.files().list(q=q,fields='nextPageToken,files(id,name,size,md5Checksum,createdTime)',
                                orderBy='createdTime desc',pageToken=page,pageSize=1000).execute()
        files.extend(result.get('files',[])); page=result.get('nextPageToken')
        if not page: break
    manifests=[f for f in files if f['name'].startswith(PREFIX) and f['name'].endswith('.json')]
    if not manifests: raise RuntimeError('No committed checkpoint manifest found in Drive')
    info=json.loads(api.files().get_media(fileId=manifests[0]['id']).execute())
    if info.get('format')!=1 or any(info.get(k)!=v for k,v in IDENTITY.items()):
        raise RuntimeError('Checkpoint identity mismatch')
    archive=work.parent / 'sblade-checkpoint-restore.tar'
    download_drive_file(api,info['archive'],archive)
    work.mkdir(parents=True,exist_ok=True)
    with tarfile.open(archive,'r') as t:
        t.extractall(work,filter='data')
    if info.get('romfs'):
        download_drive_file(api,info['romfs'],work/'extract/v0/RomFS.img')
    (work/'sblade-restore.json').write_text(json.dumps(info))
    archive.unlink()
    print('[SBlade2iOS] Checkpoint restored. Original upstream cache keys retained.',flush=True)
    return True
def rebind_decoded(builder, repo, dirs, work):
    # Upstream stamps contain inode/ctime, which necessarily change across Colab sessions.
    # Rebind only after both original input contents and the decoder fingerprint match.
    work=Path(work); marker=work/'sblade-restore.json'
    if not marker.is_file(): return
    info=json.loads(marker.read_text())
    d=Path(dirs['v0']); stamp=d/'ue_shaders/stamp'
    if stamp.is_file():
        old=stamp.read_text()
        new=builder.ue_stamp(d,repo)
        if old!=new:
            old_data=json.loads(old.splitlines()[1]); new_data=json.loads(new.splitlines()[1])
            if (old.splitlines()[0]==new.splitlines()[0] and
                old_data['decoder']==new_data['decoder'] and
                sha(d/'RomFS.img')==info['source']['romfs_sha256'] and
                sha(d/'ExeFS/main')==info['source']['main_sha256']):
                stamp.write_text(new)
                print('[SBlade2iOS] Decoded shader cache restored and input SHA-256 verified.',flush=True)
            else: print('[SBlade2iOS] Decoder/input identity changed; upstream will decode again.',flush=True)
    marker.unlink()
