
// Test-only callback reached via the actual guest callback dispatch path.
static void ssss_test_fill(X86*c){
    uint32_t out=arg(c,0),coord=arg(c,1),data=arg(c,3);
    wr32(data,rd32(data)+1);
    wr32(out,rd32(coord));wr32(out+4,rd32(coord+4));
    wr32(out+8,0);wr32(out+12,0x3f800000u);
}
