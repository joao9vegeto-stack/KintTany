// Included at the end of the pinned runtime/imports.cpp, after its private registry.
// Cross-version aliases are explicit, exact-name only. Never map all of VC10 to VC8.
static void ssss_alias(const char* dst,const char* name,const char* src,const char* old){
    auto it=registry().find(key_of(src,old));
    if(it==registry().end()||!it->second.fn||it->second.argc_stdcall==ARGC_UNKNOWN)return;
    ImportShim alias{dst,name,it->second.argc_stdcall,it->second.fn};
    imports_register(&alias,1);
}
extern "C" void ssss_register_crt_compat(){
    // Scalar C ABI, raw buffers, guest heap handles, conventional cdecl functions.
    // Exclude internal C++ objects, exception structures, locale objects, FILE layout,
    // compiler-private startup helpers and CRT fallbacks until separately audited.
    static const char*const names[]={
        "memcpy","memmove","memset","memcmp","memchr","_memicmp",
        "malloc","calloc","free","realloc","_msize","_aligned_malloc","_aligned_free",
        "_aligned_realloc","_aligned_msize","_aligned_offset_malloc","_aligned_offset_realloc",
        "_errno","__doserrno","_get_errno","_set_errno","_get_doserrno","_set_doserrno",
        "srand","rand","strlen","wcslen","strnlen","_strnlen","wcsnlen","_wcsnlen",
        "strcmp","wcscmp","strncmp","wcsncmp","_stricmp","_strcmpi","_wcsicmp","_strnicmp","_wcsnicmp",
        "strcpy","wcscpy","strncpy","wcsncpy","strcat","wcscat","strncat","wcsncat",
        "strchr","wcschr","strrchr","wcsrchr","strstr","wcsstr","_strdup","_wcsdup",
        "strspn","wcsspn","strcspn","wcscspn","strpbrk","wcspbrk","strtok","wcstok",
        "strtok_s","wcstok_s","strcpy_s","wcscpy_s","strncpy_s","wcsncpy_s",
        "strcat_s","wcscat_s","strncat_s","wcsncat_s",
        "strtol","wcstol","strtoul","wcstoul","_strtoi64","_wcstoi64","_strtoui64","_wcstoui64",
        "atoi","atol","_wtoi","_wtol","_atoi64","_wtoi64","_itoa","_itow","_ltoa","_ltow",
        "_ultoa","_ultow","_i64toa","_i64tow","_ui64toa","_ui64tow",
        "_itoa_s","_itow_s","_i64toa_s","_i64tow_s",
        "acos","acosf","asin","asinf","atan","atanf","atan2","atan2f","ceil","ceilf",
        "cos","cosf","cosh","coshf","exp","expf","fabs","fabsf","floor","floorf",
        "log","logf","log10","log10f","sin","sinf","sinh","sinhf","sqrt","sqrtf",
        "tan","tanf","tanh","tanhf","pow","powf","fmod","fmodf","_hypot","_hypotf",
        "_copysign","_nextafter","_logb","_finite","_isnan","_fpclass","frexp","modf","ldexp","_scalb",
        "abs","labs","_abs64","strtod","wcstod","atof","_wtof",
        "isalnum","isalpha","iscntrl","isdigit","isgraph","islower","isprint","ispunct","isspace","isupper","isxdigit",
        "iswalnum","iswalpha","iswcntrl","iswdigit","iswgraph","iswlower","iswprint","iswpunct","iswspace","iswupper","iswxdigit",
        "tolower","toupper","towlower","towupper",
        "sprintf","vsprintf","sprintf_s","vsprintf_s","_snprintf","_vsnprintf","_snprintf_s","_vsnprintf_s",
        "swprintf_s","vswprintf_s","_snwprintf","_vsnwprintf","_snwprintf_s","_vsnwprintf_s",
        "_scprintf","_vscprintf","_scwprintf","_vscwprintf",
        "??2@YAPAXI@Z","??_U@YAPAXI@Z","??3@YAXPAX@Z","??_V@YAXPAX@Z"
    };
    for(const char*n:names)ssss_alias("msvcr100.dll",n,"msvcr80.dll",n);
}
extern "C" void ssss_register_dx_compat(){
    // XInput 1.3 32-bit exports, verified against versions 9.15.779.0 and 9.18.944.0.
    // No undocumented ordinal or guessed name is mapped.
    static const char*const pairs[][2]={
      {"ord2","XInputGetState"},{"ord3","XInputSetState"},{"ord4","XInputGetCapabilities"},
      {"ord5","XInputEnable"},{"ord6","XInputGetDSoundAudioDeviceGuids"},
      {"ord7","XInputGetBatteryInformation"},{"ord8","XInputGetKeystroke"}
    };
    for(const auto&p:pairs)ssss_alias("xinput1_3.dll",p[0],"xinput1_3.dll",p[1]);
    // D3DX9 stable math-only C ABI; effect/compiler/vtable changes require separate tests.
    static const char*const math[]={
        "D3DXMatrixMultiply","D3DXMatrixInverse","D3DXMatrixTranspose","D3DXMatrixOrthoLH",
        "D3DXMatrixPerspectiveLH","D3DXMatrixTranslation","D3DXVec4Transform",
        "D3DXVec3Transform","D3DXVec3TransformNormal","D3DXVec3TransformCoordArray","D3DXVec3Normalize"
    };
    for(const char*n:math)ssss_alias("d3dx9_43.dll",n,"d3dx9_26.dll",n);
}
