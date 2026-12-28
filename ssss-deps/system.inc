// Explicit x86 Windows compatibility, installed after ALL base registrations.
// No Steam shim, licensing substitution, or fake successful network operation.
static bool ssss_dep_ptr(uint32_t p,uint64_t n){return p>=0x10000u&&n<=GUEST_SIZE&&uint64_t(p)+n<=GUEST_SIZE;}
template<bool Directory> static void ssss_path_exists(X86*c){
    uint32_t p=arg(c,0);
    if(!ssss_dep_ptr(p,2)){set_eax(c,0);return;}
    auto path=win32_host_path(gm_wstr(p,32768));
    OsStat st{};
    set_eax(c,!path.empty()&&os_stat(path.c_str(),&st)==0&&(!Directory||st.is_dir));
}
static void ssss_strcat_w(X86*c){
    uint32_t d=arg(c,0),s=arg(c,1);
    if(!ssss_dep_ptr(d,2)||!ssss_dep_ptr(s,2)){set_eax(c,0);return;}
    uint32_t a=0,b=0;
    while(a<32768&&ssss_dep_ptr(d+2*a,2)&&rd16(d+2*a))++a;
    while(b<32768&&ssss_dep_ptr(s+2*b,2)&&rd16(s+2*b))++b;
    if(a==32768||b==32768||!ssss_dep_ptr(d,2ull*(a+b+1))||!ssss_dep_ptr(s,2ull*(b+1))){set_eax(c,0);return;}
    std::memmove(gm_ptr(d+2*a),gm_ptr(s),2ull*(b+1));set_eax(c,d);
}
static void ssss_special_folder_w(X86*c){
    uint32_t p=arg(c,1),id=arg(c,2);
    if(!ssss_dep_ptr(p,520)){set_eax(c,0);return;}
    // Only virtualized per-user folders with a sandbox-backed location.
    if(id!=5&&id!=26&&id!=28&&id!=35){wr16(p,0);set_eax(c,0);return;}
    const auto path=shell_folder_guest_path(id,arg(c,3)!=0);
    if(path.empty()){wr16(p,0);set_eax(c,0);return;}
    gm_put_wstr(p,path,260);set_eax(c,1);
}
static void ssss_typeinfo_compare(X86*c,bool unequal){
    uint32_t a=c->r[R_ECX],b=arg(c,0);
    if(!ssss_dep_ptr(a,9)||!ssss_dep_ptr(b,9))crt::fail("invalid VC10 type_info comparison");
    // x86 TypeDescriptor: vftable, cached demangled pointer, decorated name.
    const auto x=gm_str(a+8,4096),y=gm_str(b+8,4096);
    if(x.empty()||y.empty()||x.size()>=4096||y.size()>=4096)crt::fail("invalid VC10 type name");
    set_eax(c,(x!=y)==unequal);
}
static void ssss_typeinfo_eq(X86*c){ssss_typeinfo_compare(c,false);}
static void ssss_typeinfo_ne(X86*c){ssss_typeinfo_compare(c,true);}
static void ssss_register_dependency_compat(){
    // These functions were registered by earlier patches, but the executable
    // imports them by PE ordinal. Bind the actual loader names as well.
    const ImportShim entries[]={
        {"ws2_32.dll","ord8",1,ssss_net32},{"ws2_32.dll","ord9",1,ssss_net16},
        {"ws2_32.dll","ord14",1,ssss_net32},{"ws2_32.dll","ord15",1,ssss_net16},
        {"oleaut32.dll","ord2",1,ssss_bstr_alloc},{"oleaut32.dll","ord6",1,ssss_bstr_free},
        {"shlwapi.dll","PathFileExistsW",1,ssss_path_exists<false>},
        {"shlwapi.dll","PathIsDirectoryW",1,ssss_path_exists<true>},
        {"shlwapi.dll","StrCatW",2,ssss_strcat_w},
        {"shell32.dll","SHGetSpecialFolderPathW",4,ssss_special_folder_w},
        {"msvcr100.dll","??8type_info@@QBE_NABV0@@Z",1,ssss_typeinfo_eq},
        {"msvcr100.dll","??9type_info@@QBE_NABV0@@Z",1,ssss_typeinfo_ne}
    };
    imports_register(entries,sizeof entries/sizeof entries[0]);
    ssss_alias("shell32.dll","SHGetFolderPathW","shfolder.dll","SHGetFolderPathW");
    // Exact common VC8/VC10 exception object layout (vptr, message, owned flag).
    // These constructors and destructors are tested for ownership and thiscall.
    // Do NOT alias frame handlers, throw, longjmp, RTTI casts, or SEH until
    // the native AOT bridge has actual frame-unwind metadata.
    static const char*const exception_names[]={
        "??0exception@std@@QAE@XZ","??0exception@std@@QAE@ABQBD@Z",
        "??0exception@std@@QAE@ABQBDH@Z","??0exception@std@@QAE@ABV01@@Z",
        "??1exception@std@@UAE@XZ","?what@exception@std@@UBEPBDXZ"
    };
    for(const char*n:exception_names)ssss_alias("msvcr100.dll",n,"msvcr80.dll",n);
    ssss_alias("msvcp100.dll","?uncaught_exception@std@@YA_NXZ","msvcr80.dll","?uncaught_exception@std@@YA_NXZ");
}
