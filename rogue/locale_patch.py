"""Reversible localization overlay for the registered Rogue v0 program.
The LANG layout is independently documented in AC.Rogue-PatchFix's LocLangGenerator.
Do not assume the PC layout on Switch: verify the actual file before packing.
"""
import json, struct
from pathlib import Path
EDITS=json.loads("{\"dm/ios/Sources/front_ios.m\":[[\"    front_ios_boot();\\n}\\n\",\"    // The language-only overlay is activated only for PT-BR with the official audio AOC installed.\\n    NSString *languageMod = [NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@\\\"mods/000\\\"];\\n    NSString *langFile = [languageMod stringByAppendingPathComponent:@\\\"localization.lang\\\"];\\n    if ([NSFileManager.defaultManager fileExistsAtPath:langFile]) {\\n        const char *lang = getenv(\\\"DM_LANG\\\");\\n        const char *aoc = getenv(\\\"DM_AOC_DIR\\\");\\n        NSString *aoc7 = aoc ? [@(aoc) stringByAppendingPathComponent:@\\\"7.img\\\"] : nil;\\n        BOOL enable = lang && !strcmp(lang, \\\"pt-BR\\\") && aoc7 && [NSFileManager.defaultManager fileExistsAtPath:aoc7];\\n        const char *spec = getenv(\\\"DM_ROMFS_OVERLAY\\\");\\n        NSMutableArray<NSString *> *parts = [NSMutableArray arrayWithArray:spec ? [@(spec) componentsSeparatedByString:@\\\":\\\"] : @[]];\\n        [parts removeObject:languageMod];\\n        if (enable) [parts insertObject:languageMod atIndex:0];\\n        if (parts.count) setenv(\\\"DM_ROMFS_OVERLAY\\\", [parts componentsJoinedByString:@\\\":\\\"].fileSystemRepresentation, 1);\\n        else unsetenv(\\\"DM_ROMFS_OVERLAY\\\");\\n        fprintf(stderr, \\\"Rogue2iOS: PT-BR localization overlay %s (language=%s; AOC7=%s)\\\\n\\\", enable ? \\\"active\\\" : \\\"inactive\\\", lang ?: \\\"unset\\\", aoc7 && [NSFileManager.defaultManager fileExistsAtPath:aoc7] ? \\\"present\\\" : \\\"missing\\\");\\n    }\\n    front_ios_boot();\\n}\\n\"]],\"dm/host/hle_fs.c\":[[\"Result, h_fs_OpenFile, uint64_t *out, const char *path, int mode) { dm_thread_service_request();\",\"Result, h_fs_OpenFile, uint64_t *out, const char *path, int mode) { dm_thread_service_request();\\n    if (path && (strstr(path, \\\"localization.lang\\\") || strstr(path, \\\"sounds_bra\\\") || strstr(path, \\\"sounds_eng\\\")))\\n        LOG(\\\"Rogue2iOS language file open request: %s\\\", path);\"]],\"dm/host/hle_oe.c\":[[\"    const char *e = oe_lang();\\n    char code[8] = {0};\",\"    const char *e = oe_lang();\\n    LOG(\\\"Rogue2iOS: guest GetDesiredLanguage=%s\\\", e);\\n    char code[8] = {0};\"],[\"    if ((!(f && *f) && !*DM_GAME_LAUNCH_PARAM) || atomic_exchange(&popped, 1)) return 0;\",\"    if (!(f && *f) && !*DM_GAME_LAUNCH_PARAM) {\\n        LOG(\\\"Rogue2iOS: guest requested launch parameter; no selector parameter configured\\\");\\n        return 0;\\n    }\\n    if (atomic_exchange(&popped, 1)) return 0;\"]]}")
FORMAT=struct.Struct(">4sBIIB")
BRA=18

def parse(data):
    if len(data)!=FORMAT.size: raise ValueError("Unexpected Switch localization.lang size: "+str(len(data)))
    magic,sub,sm,am,aud=FORMAT.unpack(data)
    if magic!=b"LANG" or sub>31 or aud>31 or not sm or not am or sm>>23 or am>>23:
        raise ValueError("Unrecognized localization.lang structure: "+data.hex())
    if not (sm & (1<<sub)) or not (am & (1<<aud)):
        raise ValueError("Original language defaults are not in their masks: "+data.hex())
    return sub,sm,am,aud

def localized(data):
    sub,sm,am,aud=parse(data)
    # Preserve existing language availability/region bits; choose Brazil for both defaults.
    out=FORMAT.pack(b"LANG",BRA,sm|(1<<BRA),am|(1<<BRA),BRA)
    assert parse(out)==(BRA,sm|(1<<BRA),am|(1<<BRA),BRA)
    return out

def apply(engine, work, env):
    import romfs as rfs
    source=rfs.Path(Path(work)/"extract/v0/RomFS.img")/"localization.lang"
    old=source.read_bytes()
    new=localized(old)
    print("Rogue localization.lang original:",old.hex(),parse(old),flush=True)
    print("Rogue localization.lang PT-BR:",new.hex(),parse(new),flush=True)
    overlay=Path(work)/"rogue-ptbr-overlay"
    overlay.mkdir(exist_ok=True)
    (overlay/"localization.lang").write_bytes(new)
    existing=env.get("DM_IOS_ROMFS_OVERLAY","")
    env["DM_IOS_ROMFS_OVERLAY"]=str(overlay)+(":"+existing if existing else "")
    pending=[]
    for name, edits in EDITS.items():
        p=Path(engine)/name
        text=p.read_text()
        for old,new in edits:
            if text.count(old)!=1: raise RuntimeError("Rogue locale source anchor mismatch: "+name+" "+old[:80])
            text=text.replace(old,new,1)
        pending.append((p,text))
    for p,text in pending:
        p.write_text(text,encoding="utf-8")
        print("Rogue locale diagnostic patch:",p.name,flush=True)
