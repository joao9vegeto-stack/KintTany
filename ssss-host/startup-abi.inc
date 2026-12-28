    // Startup 11 regression: exact HeapSetInformation(NULL,1,NULL,0).
    CHECK(invoke(c,"kernel32.dll","HeapSetInformation",{0,1,0,0},4)==1);
    CHECK(invoke(c,"kernel32.dll","HeapSetInformation",{0,1,0,4},4)==0);
    CHECK(invoke(c,"kernel32.dll","GetLastError",{},0)==87);
    CHECK(invoke(c,"kernel32.dll","HeapSetInformation",{0xdeadbeef,1,0,0},4)==0);
    CHECK(invoke(c,"kernel32.dll","GetLastError",{},0)==6);
    uint32_t encoded=invoke(c,"kernel32.dll","EncodePointer",{0x12345678},1);
    CHECK(encoded!=0x12345678);
    CHECK(invoke(c,"kernel32.dll","DecodePointer",{encoded},1)==0x12345678);
    encoded=invoke(c,"kernel32.dll","EncodePointer",{0},1);
    CHECK(invoke(c,"kernel32.dll","DecodePointer",{encoded},1)==0);
    CHECK(invoke(c,"kernel32.dll","IsProcessorFeaturePresent",{0xffffffff},1)==0);
    uint32_t cs=heap_alloc(32,true);
    CHECK(cs&&invoke(c,"kernel32.dll","InitializeCriticalSectionAndSpinCount",{cs,4000},2)==1);
    if(cs){CHECK(rd32(cs+4)==0xffffffffu&&rd32(cs+20)==0);heap_free(cs);}
    uint32_t sem=invoke(c,"kernel32.dll","CreateSemaphoreW",{0,1,2,0},4);
    CHECK(sem);if(sem){CHECK(invoke(c,"kernel32.dll","ReleaseSemaphore",{sem,1,0},3)==1);CHECK(invoke(c,"kernel32.dll","CloseHandle",{sem},1)==1);}
    CHECK(invoke(c,"kernel32.dll","CreateSemaphoreW",{0,3,2,0},4)==0);
    uint32_t ft=heap_alloc(16,true);
    if(ft){wr64(ft,0x01d123456789abcdull);CHECK(invoke(c,"kernel32.dll","LocalFileTimeToFileTime",{ft,ft+8},2)==1&&rd64(ft)==rd64(ft+8));heap_free(ft);}
    CHECK(invoke(c,"kernel32.dll","GetFileSizeEx",{0xdeadbeef,0},2)==0);
    CHECK(invoke(c,"kernel32.dll","SetCurrentDirectoryW",{0},1)==0);
