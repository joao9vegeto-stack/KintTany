"""XCX DE 2.0.0 signed ARM64 frame-step backport.
Source: XCX Recomp patches-upd.txt, MIT; adapted to NXNative's existing
host vsync step page. Only embedded main and its loader metadata change.
No writable executable pages, no shader or GPU pipeline ABI changes.
"""
import struct,re
from pathlib import Path
SOURCE=Path(__file__).with_name("xcx_fps_sites.txt")
BID="ec4ed46bbc4a9ebb"
INTERVAL=0x1d943a0
EVENT=0x1fefaf4
PRESENT=0x95eed8
NOP=0xd503201f
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def u32(b,o): return struct.unpack_from("<I",b,o)[0]
def put(b,o,v):struct.pack_into("<I",b,o,v)
def branch(pc,target):
    d=target-pc
    need(d%4==0 and -(1<<27)<=d<(1<<27),"branch reach")
    return 0x14000000|((d//4)&0x3ffffff)
def adrp(reg,pc,target):
    d=(target>>12)-(pc>>12)
    need(-(1<<20)<=d<(1<<20),"adrp reach")
    return 0x90000000|((d&3)<<29)|(((d>>2)&0x7ffff)<<5)|reg
def add(reg,offset):
    need(0<=offset<4096,"add immediate")
    return 0x91000000|(offset<<10)|(reg<<5)|reg
def ldr(reg,base,off):
    need(off%4==0 and 0<=off<16384,"ldr offset")
    return 0xb9400000|((off//4)<<10)|(base<<5)|reg
def strw(reg,base,off):
    need(off%4==0 and 0<=off<16384,"str offset")
    return 0xb9000000|((off//4)<<10)|(base<<5)|reg
def sub(reg,n):return 0x51000000|(n<<10)|(reg<<5)|reg
def mov(reg,n):return 0x52800000|(n<<5)|reg
class Asm:
    def __init__(self,start):self.start=start;self.words=[];self.labels={};self.links=[]
    @property
    def pc(self):return self.start+4*len(self.words)
    def emit(self,*words):self.words.extend(words)
    def mark(self,label):
        need(label not in self.labels,"duplicate label");self.labels[label]=self.pc
    def addr(self,reg,addr):self.emit(adrp(reg,self.pc,addr),add(reg,addr&0xfff))
    def jump(self,dst):self.emit(branch(self.pc,dst))
    def link(self,op,label,bits,shift=5):
        self.links.append((len(self.words),op,label,bits,shift));self.emit(op)
    def b(self,label):self.link(0x14000000,label,26,0)
    def cbz(self,r,label,nonzero=False):self.link((0x35000000 if nonzero else 0x34000000)|r,label,19)
    def tbnz(self,r,bit,label):self.link(0x37000000|((bit&31)<<19)|((bit>>5)<<31)|r,label,14)
    def finish(self):
        for i,op,label,bits,shift in self.links:
            d=(self.labels[label]-self.start-4*i)//4
            need(-(1<<(bits-1))<=d<(1<<(bits-1)),"local branch reach")
            self.words[i]=op|((d&((1<<bits)-1))<<shift)
        return self.words
def table_addr(a,r,state,tag,nominal=False):
    # Existing NXNative writes +0 target, +0x20 step and +0x24 fixed hold.
    # Never clobber flags: these replacements may feed a later conditional.
    a.addr(r,state);a.emit(ldr(r,r,0x24));a.cbz(r,tag+"notfixed")
    a.b(tag+"two")
    a.mark(tag+"notfixed")
    if not nominal:
        a.addr(r,state);a.emit(ldr(r,r,0x20));a.cbz(r,tag+"target")
        a.emit(sub(r,1));a.cbz(r,tag+"one")
        a.emit(sub(r,1));a.cbz(r,tag+"two")
        a.b(tag+"three")
    a.mark(tag+"target")
    a.addr(r,state);a.emit(ldr(r,r,0));a.tbnz(r,25,tag+"one");a.b(tag+"two")
    for n,label in ((1,"one"),(2,"two"),(3,"three")):
        a.mark(tag+label);a.addr(r,state+n*0x400)
        a.b(tag+"done")
    a.mark(tag+"done")
def sections(data):
    need(len(data)>=32 and data[:4]==b"\xcf\xfa\xed\xfe" and u32(data,4)==0x100000c,"expected arm64 Mach-O")
    n,sz=struct.unpack_from("<II",data,16); pos=32;result={}
    need(pos+sz<=len(data),"load command bounds")
    for _ in range(n):
        cmd,length=struct.unpack_from("<II",data,pos)
        need(length>=8 and pos+length<=32+sz,"invalid load command")
        if cmd==0x19:
            count=u32(data,pos+64);need(72+80*count<=length,"invalid section count")
            for j in range(count):
                q=pos+72+80*j;name,seg=struct.unpack_from("<16s16s",data,q)
                size,off=struct.unpack_from("<QI",data,q+40)
                key=(seg.rstrip(b"\0").decode(),name.rstrip(b"\0").decode())
                need(key not in result,"duplicate section");result[key]=(off,size)
        pos+=length
    return result
def site_rows():
    out=[]
    for line in SOURCE.read_text().splitlines():
        if not line or line.startswith("#"):continue
        a,old,*words=line.split();out.append((int(a,16),int(old,16),words))
    need(len(out)>60 and len({s[0] for s in out})==len(out),"incomplete site inventory")
    return out
def install(data,fix):
    hdr=dict(re.findall(r"^#\s+(\S+)\s+(\S+)",fix,re.M))
    need(hdr.get("BUILD_ID","").lower().startswith(BID),"wrong main Build ID")
    need(int(hdr.get("NATIVE_FPS_BLOCKED","0"),16)==1,"unexpected FPS guard")
    need("FPS_STATE_OFF" not in hdr,"existing frame state")
    po=int(hdr["PATCH_OFF"],16);ko=int(hdr["KEY_PAGE_OFF"],16);ks=int(hdr["KEY_PAGE_SIZE"],16)
    state=ko+ks; te=int(hdr["TEXT_END"],16)
    sec=sections(data);x0,z0=sec[("__TEXT","__dmmainx0")];w,zw=sec[("__DMmainW","__img")];x1,z1=sec[("__TEXT","__dmmainx1")]
    need(po==z0+zw and ks==0x4000 and state+0x1000<=po and state%0x4000==0,"no safe writable frame-state padding; framework rebuild needed")
    need(all(o+s<=len(data) for o,s in ((x0,z0),(w,zw),(x1,z1))),"section bounds")
    off=w+state-z0;need(off>=w and off+0x1000<=w+zw and not any(data[off:off+0x1000]),"frame-state padding not zero")
    need(INTERVAL+8<ko and EVENT+4<ko,"game globals out of range")
    rows=site_rows()
    # The title material factor is world-state-dependent in the PC runtime.
    # Leave that cosmetic site unchanged rather than affect the sea/Skells.
    skipped=[0x972dc8]
    rows=[x for x in rows if x[0] not in skipped]
    need(all(0<=s<te-3 and u32(data,x0+s)==old for s,old,_ in rows),"one or more original instruction guards did not match")
    need(PRESENT<te and u32(data,x0+PRESENT)==0xd63f0100,"present call is not the reviewed BLR x8")
    # Locate trailing signed padding only, not holes among original stubs.
    tail=bytes(data[x1:x1+z1]);used=(len(tail.rstrip(b"\0"))+3)&~3
    cursor=(used+15)&~15
    need(cursor<z1,"no signed code padding")
    audit=[]
    def write_stub(site,old,a):
        nonlocal cursor
        words=a.finish();size=4*len(words)
        need(a.start==po+cursor and cursor+size<=z1,"insufficient signed code padding")
        need(not any(data[x1+cursor:x1+cursor+size]),"code padding occupied")
        for i,word in enumerate(words):put(data,x1+cursor+i*4,word)
        put(data,x0+site,branch(site,a.start))
        audit.append({"site":hex(site),"old":hex(old),"stub":hex(a.start),"words":len(words)})
        cursor+=size
    # Tables use the same relative fields as XCX Recomp, indexed by actual
    # whole-vsync step (1,2,3); +0x200 of state holds the AM accumulator.
    for n in (1,2,3):
        for field,value in ((0x40,n/60),(0x44,60/n),(0x48,n/60),(0x4c,n/2),(0x78,n/60),(0x7c,1.0)):
            struct.pack_into("<f",data,off+n*0x400+field,value)
    for site,old,tokens in rows:
        if len(tokens)==1 and not tokens[0].startswith("@"):
            put(data,x0+site,int(tokens[0],16));audit.append({"site":hex(site),"old":hex(old),"new":tokens[0]});continue
        a=Asm(po+cursor)
        for i,t in enumerate(tokens):
            if t.startswith("@page:x"):
                reg=int(t[7:]);table_addr(a,reg,state,"p"+str(i),nominal=site==0x13a9af4)
            else:
                word=int(t,16)
                # AM accumulator is shared across the tables. Its final CBZ
                # goes to the original function's not-done exit, not the cave.
                if site==0x6cbcbc and word==0xbd420122:a.addr(9,state)
                if site==0x6cbcbc and word==0x34000eca:
                    a.cbz(10,"am_continue",True);a.jump(0x6cbe94);a.mark("am_continue")
                else:a.emit(word)
        a.jump(site+4);write_stub(site,old,a)
    # Prior to each present, keep one engine interval and tell the host when
    # an event/movie must hold two vsyncs. Host already paces and publishes
    # the actual whole-vsync step. Preserve call arguments and flags.
    a=Asm(po+cursor)
    a.emit(0xa9bf2be9)  # stp x9,x10,[sp,#-16]!
    a.addr(9,state)
    a.emit(ldr(10,9,4));a.cbz(10,"event");a.b("cut")
    a.mark("event");a.addr(10,EVENT);a.emit(ldr(10,10,0),sub(10,2));a.tbnz(10,31,"play")
    a.mark("cut");a.emit(mov(10,2));a.b("set")
    a.mark("play");a.emit(mov(10,0))
    a.mark("set");a.emit(strw(10,9,0x24))
    # Count the previous host-decided step only outside fixed-step intervals;
    # hle_nvn already accounts for the fixed ones.
    a.cbz(10,"count");a.b("interval")
    a.mark("count");a.emit(ldr(10,9,0x20));a.cbz(10,"interval")
    # ldr x9,[x9,#0x30]; add x10,x9,x10; restore state pointer; str x10
    a.emit(0xf9401929,0x8b0a012a);a.addr(9,state);a.emit(0xf900192a)
    a.mark("interval");a.addr(9,INTERVAL);a.emit(mov(10,1),strw(10,9,0),strw(10,9,4))
    a.emit(0xa8c12be9)  # ldp x9,x10,[sp],#16
    # Tail-call original function with the original return address in LR.
    a.addr(30,PRESENT+4);a.emit(0xd61f0100) # br x8
    write_stub(PRESENT,0xd63f0100,a)
    fixed=re.sub(r"^#\s+NATIVE_FPS_BLOCKED\s+\S+\s*$","# NATIVE_FPS_BLOCKED\t0x0",fix,flags=re.M)
    fixed=fixed.rstrip()+"\n# FPS_STATE_OFF\t"+hex(state)+"\n# STEP_MAX\t0x3\n"
    need(len(audit)==len(rows)+1,"patch inventory")
    print("XCX frame step: validated",len(audit),"sites; state",hex(state),"code",hex(po+used),"..",hex(po+cursor),flush=True)
    return fixed,{"build_id":hdr["BUILD_ID"],"sites":audit,"state":hex(state),"code_bytes":cursor-used,"title_material_site_not_applied":hex(skipped[0]),"timing":"NXNative adaptive whole vsyncs; movies/events 30; target 30 or 60"}
def selftest():
    need(branch(0,4)==0x14000001 and branch(4,0)==0x17ffffff,"branch test")
    need(adrp(8,0,0x1000)==0xb0000008 and ldr(8,8,0x20)==0xb9402108,"instruction test")
    need(0x41f00000&(1<<25)==0 and 0x42700000&(1<<25)!=0,"target flag test")
    a=Asm(0x1000);table_addr(a,9,0x20000,"t");need(len(a.finish())>10,"table expansion test")
    print("Frame-step encoding tests passed; source sites:",len(site_rows()),flush=True)
