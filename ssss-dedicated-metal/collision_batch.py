"""Batch verified sibling case destinations; retain actual traps and guest ABI.
AOT registry stays immutable. TLS cache only stores proven table indices."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Collision batch seam changed: "+a[:140])
    return s.replace(a,b,1)
def apply(root):
    p=root/"ssss-host/native_recovery.py";s=p.read_text()
    # A real x86 INT3 is a terminal trap, not an unsupported decoder opcode.
    # Never make a trap a successful return; preserve abort and report it.
    a='            try:\n                # CPU stores x87 registers as doubles.'
    s=rep(s,a,r'''            if i.mnemonic=="int3":
                out.append(f'fprintf(stderr,"AOT_GUEST_INT3 {a:08x}\\n");fflush(stderr);abort();')
                continue
'''+a)
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-aot-closure/metal-retry.py";s=p.read_text()
    a="        recovery.recover(target)"
    s=rep(s,a,'''        # Recover the whole verified sibling set in one round, not one
        # startup per missing branch. Only observed target is mandatory.
        siblings=sorted({c for _,cases in recovery.ssss_switches.values() if target in cases
                         for c in cases if c!=target and c not in recovery.known
                         and recovery.code(c)[:1] not in (b"",bytes((0xcc,)))})
        print("SSSS_METAL_SIBLING_RECOVERY",f"{target:08x}",len(siblings),flush=True)
        recovery.recover_many([target],siblings)''')
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-first-frame/probe.py";s=p.read_text()
    a='                    if "AOT_INVALID_SWITCH_INDEX" in line:fatal=line.strip()'
    s=rep(s,a,'                    if "AOT_INVALID_SWITCH_INDEX" in line or "AOT_GUEST_INT3" in line:fatal=line.strip()')
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-metal-validation/gate.py";s=p.read_text()
    s=rep(s,"|AOT_INVALID_SWITCH_INDEX|","|AOT_INVALID_SWITCH_INDEX|AOT_GUEST_INT3|")
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-host/aot_bridge.c";s=p.read_text()
    a="static size_t lookup(uint32_t a){size_t l=0,h=sizeof registry/sizeof registry[0];while(l<h){size_t m=l+(h-l)/2;if(registry[m].a<a)l=m+1;else h=m;}return l;}"
    s=rep(s,a,r'''// The registry is immutable for the lifetime of this native host.
static _Thread_local uint32_t ssss_lookup_cache[4096];
static size_t lookup(uint32_t a){
    const size_t count=sizeof registry/sizeof registry[0];
    const uint32_t slot=((a>>2)^(a>>14))&4095u;
    size_t i=ssss_lookup_cache[slot];
    if(i<count&&registry[i].a==a)return i;
    size_t l=0,h=count;
    while(l<h){size_t m=l+(h-l)/2;if(registry[m].a<a)l=m+1;else h=m;}
    if(l<count&&registry[l].a==a)ssss_lookup_cache[slot]=(uint32_t)l;
    return l;
}''')
    p.write_text(s)
    print("SSSS_COLLISION_BATCH_READY verified sibling recovery, actual INT3 trap, TLS native lookup",flush=True)
