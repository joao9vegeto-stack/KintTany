
// Link-only stub can route ONLY the test's own trampoline to real dispatcher.
// This symbol is provided only by ssss_import_audit, never by the app.
static uint32_t ssss_test_fill_target=0;
static unsigned ssss_test_fill_dispatches=0;
extern "C" int ssss_audit_callback_dispatch(X86*c,uint32_t target){
    if(!ssss_test_fill_target||target!=ssss_test_fill_target)return 0;
    if(!imports_dispatch(c,target)){
        fprintf(stderr,"SSSS_TEST_CALLBACK_DISPATCH_FAILED\n");abort();
    }
    ++ssss_test_fill_dispatches;
    return 1;
}

// Test-only callback reached via the actual guest callback dispatch path.
static void ssss_test_fill(X86*c){
    uint32_t out=arg(c,0),coord=arg(c,1),data=arg(c,3);
    wr32(data,rd32(data)+1);
    wr32(out,rd32(coord));wr32(out+4,rd32(coord+4));
    wr32(out+8,0);wr32(out+12,0x3f800000u);
}
