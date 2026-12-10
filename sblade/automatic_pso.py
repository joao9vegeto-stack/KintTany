"""Pack GPU archives as ordinary gzip resources and unpack in the app's cache."""
import gzip, hashlib, json, re, shutil

def digest(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def pack_resources(app):
    source=app/"pso"
    if not source.exists(): return None
    dest=app/"dm/pso-resources"
    dest.mkdir(parents=True,exist_ok=False)
    files=[]
    for p in sorted(source.iterdir()):
        if not p.is_file() or p.is_symlink() or not re.fullmatch(r"applegpu_g18p(?:-part-\d+-of-\d+|-prewarm-\d+)?\.mtl4a(?:\.keys)?|prebuilt\.tsv|archive\.tsv|rest_pairs\.tsv",p.name):
            raise RuntimeError("Unexpected pipeline resource: "+p.name)
        with p.open("rb") as f, (dest/(p.name+".gz")).open("wb") as raw:
            with gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0,compresslevel=3) as z:
                shutil.copyfileobj(f,z,1024*1024)
        expected=digest(p)
        with gzip.open(dest/(p.name+".gz"),"rb") as z:
            if hashlib.file_digest(z,"sha256").hexdigest()!=expected: raise RuntimeError("PSO roundtrip mismatch")
        files.append({"name":p.name,"size":p.stat().st_size,"sha256":expected})
    if not any(f["name"].endswith(".mtl4a") for f in files): raise RuntimeError("No GPU archive")
    if sum(f["size"] for f in files)>384*1024**2: raise RuntimeError("PSO resource budget exceeded")
    index=json.dumps(files,sort_keys=True,separators=(",",":")).encode()
    (dest/"index.json").write_bytes(index)
    shutil.rmtree(source)
    if list(app.rglob("*.mtl4a")): raise RuntimeError("Raw GPU archive in signed package")
    return {"files":files,"index_sha256":hashlib.sha256(index).hexdigest(),"automatic":True}

BOOT = r'''
#include <zlib.h>
#include <CommonCrypto/CommonDigest.h>
#include <unistd.h>
static NSString *sb_pso_hex(const unsigned char *d) {
    char b[CC_SHA256_DIGEST_LENGTH*2+1];
    for (int i=0;i<CC_SHA256_DIGEST_LENGTH;i++) snprintf(b+2*i,3,"%02x",d[i]);
    return [NSString stringWithUTF8String:b];
}
static BOOL sb_pso_valid(NSString *path, NSNumber *size, NSString *expected) {
    FILE *f=fopen(path.fileSystemRepresentation,"rb");
    if (!f) return NO;
    CC_SHA256_CTX ctx; CC_SHA256_Init(&ctx);
    unsigned char buf[65536], d[CC_SHA256_DIGEST_LENGTH]; unsigned long long total=0;
    size_t n;
    while ((n=fread(buf,1,sizeof buf,f))) { total+=n; CC_SHA256_Update(&ctx,buf,(CC_LONG)n); }
    BOOL ok=!ferror(f); fclose(f); CC_SHA256_Final(d,&ctx);
    return ok && total==size.unsignedLongLongValue && [sb_pso_hex(d) isEqualToString:expected];
}
static BOOL sb_pso_extract(NSString *src, NSString *dst, NSNumber *size, NSString *expected) {
    NSString *tmp=[dst stringByAppendingString:@".partial"];
    gzFile z=gzopen(src.fileSystemRepresentation,"rb");
    if (!z) return NO;
    FILE *f=fopen(tmp.fileSystemRepresentation,"wb");
    if (!f) { gzclose(z); return NO; }
    unsigned char buf[65536]; unsigned long long total=0; int n; BOOL ok=YES;
    while ((n=gzread(z,buf,sizeof buf))>0) {
        total+=(unsigned)n;
        if (total>size.unsignedLongLongValue || fwrite(buf,1,(size_t)n,f)!=(size_t)n) { ok=NO; break; }
    }
    if (n<0) ok=NO;
    if (gzclose(z)!=Z_OK) ok=NO;
    if (fclose(f)!=0) ok=NO;
    if (ok && sb_pso_valid(tmp,size,expected) && rename(tmp.fileSystemRepresentation,dst.fileSystemRepresentation)==0) return YES;
    unlink(tmp.fileSystemRepresentation); return NO;
}
static NSString *sb_pso_prepare(NSString *res) {
    NSString *src=[res stringByAppendingPathComponent:@"dm/pso-resources"];
    NSData *index=[NSData dataWithContentsOfFile:[src stringByAppendingPathComponent:@"index.json"]];
    if (!index || index.length>65536) return nil;
    id rows=[NSJSONSerialization JSONObjectWithData:index options:0 error:nil];
    if (![rows isKindOfClass:NSArray.class] || ![rows count] || [rows count]>128) return nil;
    unsigned char d[CC_SHA256_DIGEST_LENGTH]; CC_SHA256(index.bytes,(CC_LONG)index.length,d);
    NSString *cache=NSSearchPathForDirectoriesInDomains(NSCachesDirectory,NSUserDomainMask,YES).firstObject;
    if (!cache) return nil;
    NSString *dir=[cache stringByAppendingPathComponent:[@"SBlade-PSO-" stringByAppendingString:sb_pso_hex(d)]];
    NSFileManager *fm=NSFileManager.defaultManager;
    if (![fm createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil]) return nil;
    unsigned long long total=0; NSMutableSet *seen=[NSMutableSet set]; BOOL archive=NO;
    for (id row in rows) {
        if (![row isKindOfClass:NSDictionary.class]) return nil;
        NSString *name=row[@"name"], *sha=row[@"sha256"]; NSNumber *size=row[@"size"];
        if (![name isKindOfClass:NSString.class] || ![sha isKindOfClass:NSString.class] || ![size isKindOfClass:NSNumber.class] ||
            ![name isEqualToString:name.lastPathComponent] || [name hasPrefix:@"."] || sha.length!=64 || [seen containsObject:name] ||
            size.unsignedLongLongValue>384ull*1024*1024) return nil;
        if (![name hasSuffix:@".mtl4a"] && ![name hasSuffix:@".keys"] && ![name hasSuffix:@".tsv"]) return nil;
        [seen addObject:name]; archive |= [name hasSuffix:@".mtl4a"];
        total+=size.unsignedLongLongValue;
        if (total>384ull*1024*1024) return nil;
        NSString *dst=[dir stringByAppendingPathComponent:name];
        if (!sb_pso_valid(dst,size,sha)) {
            NSString *gz=[src stringByAppendingPathComponent:[name stringByAppendingString:@".gz"]];
            if (!sb_pso_extract(gz,dst,size,sha)) { fprintf(stderr,"SBlade PSO: extraction failed; using on-device preparation\n"); return nil; }
        }
    }
    if (!archive || ![seen containsObject:@"prebuilt.tsv"]) return nil;
    fprintf(stderr,"SBlade PSO: verified automatic GPU archive (%llu bytes) in cache\n",total);
    return dir;
}
'''
def patch_boot(engine, replace_one):
    p=engine/"dm/ios/Sources/main.m"
    replace_one(p,"static NSString *program_env(void);\nstatic int boot_env(void) {",
        BOOT+"\nstatic NSString *program_env(void);\nstatic int boot_env(void) {")
    replace_one(p,'    if ([fm fileExistsAtPath:pso]) setenv("DM_PSO_BUNDLE", pso.fileSystemRepresentation, 0);',
        '    if ([fm fileExistsAtPath:pso]) setenv("DM_PSO_BUNDLE", pso.fileSystemRepresentation, 0);\n'
        '    if (!getenv("DM_PSO_BUNDLE")) {\n'
        '        NSString *automatic = sb_pso_prepare(res);\n'
        '        if (automatic) setenv("DM_PSO_BUNDLE", automatic.fileSystemRepresentation, 0);\n'
        '    }')
