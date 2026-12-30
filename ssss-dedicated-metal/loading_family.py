"""Build 11 device-loading candidate audit: real aligned direct-call targets.
No runtime patches or authentication changes. Required crash target is separate.
"""
import struct
LOADING_OPTIONAL=(0x00c47f80,0x00c485e0,0x00c60ed0,0x00c62570,0x00c74040,0x00c740e0,0x00c74220,0x00c742c0,0x00c74360,0x00c74400,0x00c744a0,0x00c745e0,0x00c74680,0x00c74720,0x00c747c0,0x00c74850,0x00c748e0,0x00c74ac0,0x00c74b50,0x00c74be0,0x00c74d90,0x00c75270,0x00c75310,0x00c753b0,0x00c75450,0x00c754f0,0x00c77b50,0x00c77d50,0x00c77df0,0x00c77e90,0x00c77f30,0x00c78140,0x00c781e0,0x00c78280,0x00c7d710)
LOADING_REQUIRED=0x00c77ab0
def verify_loading_family(pe,md):
    base=pe.OPTIONAL_HEADER.ImageBase
    assert base==0x400000
    targets=set(LOADING_OPTIONAL)|{LOADING_REQUIRED}
    # Direct rel32 call bytes in executable range. The offline audit also
    # decoded the full range with objdump and verified each padded entry.
    text=pe.get_data(0xc40000-base,0x40000)
    assert len(text)==0x40000
    found=set()
    for i in range(len(text)-4):
        if text[i]!=0xe8:continue
        target=0xc40000+i+5+struct.unpack_from("<i",text,i+1)[0]
        if target in targets:
            inst=next(md.disasm(text[i:i+5],0xc40000+i,count=1),None)
            if inst and inst.mnemonic=="call" and inst.size==5:found.add(target)
    assert targets==found, "loading direct-call evidence changed"
    for va in targets:
        assert va%16==0 and pe.get_data(va-base-1,1) in (b"\xcc",b"\x90")
        assert pe.get_data(va-base,1) not in (b"\x00",b"\xcc",b"\xf4")
    print(f"SSSS_LOADING_FAMILY_AUDIT {len(targets)} verified direct-call candidates",flush=True)
