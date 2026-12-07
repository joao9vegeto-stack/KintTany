"""Apply the US/Asia LayeredFS translation to the actual indexed RomFS before shader discovery."""
import hashlib, json, os, re, shutil, stat, zipfile
from pathlib import Path, PurePosixPath

USA="0100453019AA8000"
ASIA=USA

def sha256(path):
    h=hashlib.sha256()
    with open(path,"rb") as inp:
        for chunk in iter(lambda:inp.read(8<<20),b""): h.update(chunk)
    return h.hexdigest()

def translation_sets(z):
    """Keep each release and platform separate. Reject duplicates only within a release."""
    groups={}
    for member in z.infolist():
        name=member.filename.replace("\\","/")
        if name.startswith("/") or any(x==".." for x in name.split("/")) or (member.external_attr>>16)&0o170000==stat.S_IFLNK:
            raise ValueError("Unsafe ZIP path")
        parts=PurePosixPath(name).parts
        ids=[i for i,x in enumerate(parts) if x.upper()==USA]
        if not ids or member.is_dir(): continue
        i=ids[-1]
        if len(parts)<=i+2: continue
        versions=[x for x in parts[:i] if re.fullmatch(r"\d+\.\d+\.\d+",x)]
        if len(versions)>1: raise ValueError("Ambiguous translation release: "+name)
        version=versions[0] if versions else "unversioned"
        if versions and (i==0 or parts[i-1].casefold()!="nintendo switch"): continue
        kind=parts[i+1].lower()
        if kind not in ("romfs","exefs"): continue
        group=groups.setdefault(version,{"romfs":{},"exefs":{},"root":tuple(parts[:i+1])})
        if group["root"]!=tuple(parts[:i+1]): raise ValueError("Ambiguous translation root: "+version)
        rel="/".join(parts[i+2:])
        if not rel or rel in group[kind]: raise ValueError("Duplicate/empty translation member within "+version+": "+rel)
        group[kind][rel]=member
    groups={v:g for v,g in groups.items() if g["romfs"]}
    if not groups: raise ValueError("No exact Nintendo Switch Title ID / romfs translation set")
    return groups

def select_release(groups, game_version, allow_experimental=False):
    if game_version in groups: return game_version
    if game_version=="2.0.0" and "1.0.2" in groups and allow_experimental:
        return "1.0.2"
    raise ValueError("No matching translation for game "+str(game_version)+
                     "; available: "+", ".join(sorted(groups))+
                     ". 2.0.0 with 1.0.2 requires explicit experimental opt-in.")

def mod_files(z, release=None):
    groups=translation_sets(z)
    if release is None:
        if len(groups)!=1: raise ValueError("Select one translation release explicitly")
        release=next(iter(groups))
    if release not in groups: raise ValueError("Unknown translation release: "+release)
    return groups[release]["romfs"],USA

def exefs_inventory(z,release):
    records=[]
    for member in translation_sets(z)[release]["exefs"].values():
        h=hashlib.sha256()
        with z.open(member) as inp:
            for block in iter(lambda:inp.read(8<<20),b""): h.update(block)
        records.append({"path":member.filename,"bytes":member.file_size,"sha256":h.hexdigest(),"status":"not_applied"})
    return records

def ensure_identity(directory,title,version):
    import romfs_image as ri
    image=Path(directory)/"RomFS.img"
    meta={"title":title.lower(),"version":version,"bytes":image.stat().st_size,
          "sha256":sha256(image),"identity":ri.identity(str(image),title,version)}
    image.with_name("RomFS.img.id").write_text(json.dumps(meta,indent=2)+"\n")
    return meta

def apply_translation(directory,archive,title,version):
    import romfs_image as ri
    import xcx_archive as xa
    directory=Path(directory); archive=Path(archive)
    if title!=USA or not version.startswith("v") or not version[1:].isdigit() or int(version[1:]) <= 0: raise ValueError("Translation version/title mismatch")
    image=directory/"RomFS.img"
    identity=directory/"RomFS.img.id"
    original=directory/"RomFS.original.img"
    original_id=directory/"RomFS.original.img.id"
    report_path=directory/"translation-report.json"
    zip_hash=sha256(archive)
    import nacp
    game_version=nacp.version(directory/"control.nacp")
    with zipfile.ZipFile(archive) as z:
        groups=translation_sets(z)
        release=select_release(groups,game_version,os.environ.get("XCXDE_ALLOW_EXPERIMENTAL_TRANSLATION")=="1")
    experimental=release!=game_version
    print("PT-BR: game",game_version,"translation",release,
          "EXPERIMENTAL RomFS only" if experimental else "matching release",flush=True)
    if report_path.is_file() and original.is_file() and image.is_file() and identity.is_file():
        old=json.loads(report_path.read_text())
        if old.get("integration_format")=="arh2-v1" and old.get("translation_release")==release and old.get("game_display_version")==game_version and old.get("zip_sha256")==zip_hash and old.get("sha256")==sha256(image) and old.get("sha256")==json.loads(identity.read_text()).get("sha256"):
            return old
    if original.exists() and not original_id.exists():
        raise RuntimeError("Original RomFS metadata absent")
    with zipfile.ZipFile(archive) as z:
        mods,source_title=mod_files(z,release)
        skipped_exefs=exefs_inventory(z,release)
        index=ri.read_index(original if original.exists() else image)
        original_files={k:v for k,v in index.items() if not v[0]}
        plans,packed=xa.make_plans(original if original.exists() else image,index,mods)
        # Loose game assets still use the RomFS directly; internal files must be
        # replaced inside ARD, not added as ineffective LayeredFS files.
        plugin_paths=sorted(p for p in mods if p.lower().startswith(("skyline/","exefs/")))
        loose={p:m for p,m in mods.items() if p not in packed and p not in plugin_paths}
        if not packed and not any(p in original_files for p in loose):
            raise ValueError("No matching ARH2 hashes or loose assets; RomFS entries: "+repr(sorted(original_files)[:60]))
        unmatched=sorted(p for p in loose if p not in original_files)
        if unmatched: print("PT-BR: additional loose paths (runtime use unverified):",unmatched[:30],flush=True)
        if not original.exists():
            ensure_identity(directory,title,version)
            image.replace(original)
            shutil.copy2(identity,original_id)
        merged=dict(index)
        for path in loose:
            if path in merged and merged[path][0]: raise ValueError("Translation replaces a directory: "+path)
            merged[path]=(False,0,0)
            for parent in PurePosixPath(path).parents:
                if str(parent)==".": continue
                name=str(parent)
                if name in merged and not merged[name][0]: raise ValueError("Translation directory conflicts with file: "+name)
                merged.setdefault(name,(True,0,0))
        if shutil.disk_usage(directory).free < original.stat().st_size+sum(x.file_size for x in mods.values()):
            raise RuntimeError("Insufficient space to rebuild translated RomFS")
        # Preserve directory layout, filenames and every unmodified byte.
        children={}
        for path,(isdir,off,size) in merged.items():
            parent,_,name=path.rpartition("/")
            children.setdefault(parent,[]).append((name,path,isdir))
        entries=[[b"","",True,0,0]]
        i=0
        while i<len(entries):
            _,path,isdir,_,_=entries[i]
            if isdir:
                kids=sorted(children.get(path,[]),key=lambda x:x[0].encode())
                entries[i][3:]=[len(entries),len(kids)]
                entries.extend([[name.encode(),p,d,0,0] for name,p,d in kids])
            i+=1
        changed={}
        with original.open("rb") as inp:
            def copy(path,out):
                if path in plans:
                    plan=plans[path]
                    if path==plan["header"]:
                        out.write(plan["header_bytes"]); return len(plan["header_bytes"])
                    return xa.stream_data(plan,inp,out,z,mods)
                if path in loose:
                    member=loose[path]; h=hashlib.sha256(); total=0
                    with z.open(member) as source:
                        for block in iter(lambda:source.read(8<<20),b""):
                            out.write(block); h.update(block); total+=len(block)
                    if total!=member.file_size: raise ValueError("Translation member truncated")
                    changed[path]={"bytes":total,"sha256":h.hexdigest()}
                    return total
                _,off,size=original_files[path]
                inp.seek(off); left=size
                while left:
                    block=inp.read(min(left,8<<20))
                    if not block: raise ValueError("Original RomFS truncated")
                    out.write(block); left-=len(block)
                return size
            partial=Path(ri.write(entries,str(image),copy))
        new_index=ri.read_index(partial)
        if set(new_index)!=set(merged): raise ValueError("RomFS inventory changed")
        with partial.open("rb") as inp:
            for path,record in changed.items():
                _,off,size=new_index[path]
                inp.seek(off); h=hashlib.sha256(); left=size
                while left:
                    block=inp.read(min(left,8<<20))
                    if not block: raise ValueError("Repacked translation truncated")
                    h.update(block); left-=len(block)
                if size!=record["bytes"] or h.hexdigest()!=record["sha256"]: raise ValueError("Translation verification failed")
        archive_records=xa.verify_plans(partial,new_index,plans,z,mods)
        for path,records in archive_records.items():
            changed[path]={"bytes":records[0]["bytes"],"sha256":records[0]["sha256"],"archives":records}
        if set(archive_records)!=packed: raise ValueError("Incomplete ARD replacement verification")
        digest=sha256(partial)
        meta=json.loads(original_id.read_text())
        meta.update(bytes=partial.stat().st_size,sha256=digest,title=title.lower(),version=version,identity=ri.identity(str(partial),title,version))
        partial.replace(image)
        identity.write_text(json.dumps(meta,indent=2)+"\n")
        report={"title_id":title,"version":version,"language":"pt-BR","game_display_version":game_version,"translation_release":release,"compatibility":"experimental" if experimental else "matching_release","source_title":source_title,"zip_sha256":zip_hash,"sha256":digest,"identity":meta["identity"],"integration_format":"arh2-v1","file_count":len(changed),"archive_file_count":len(archive_records),"loose_unverified":unmatched,"plugins_not_applied":plugin_paths,"files":changed,"exefs_not_applied":skipped_exefs,"exefs_status":"requires_native_audit" if skipped_exefs else "none"}
        report_path.write_text(json.dumps(report,indent=2)+"\n")
        # Cached shader source survey must reflect the translated image.
        for name in ("RomFS.img.sources","RomFS.img.formats"):
            (directory/name).unlink(missing_ok=True)
        print("Tradução PT-BR aplicada e verificada:",len(changed),"arquivos",flush=True)
        return report
