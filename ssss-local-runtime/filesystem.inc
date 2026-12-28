// ImageHlp ANSI path helper: final component is a file unless the original
// string ends in a slash. Use the existing writable-overlay resolver only.
static void ssss_make_directory_path(X86*c){
    uint32_t ptr=arg(c,0);
    if(ptr<0x10000||!gm_valid(ptr,1)){set_last_error(87);set_eax(c,0);return;}
    std::string raw=gm_str(ptr,1024);
    if(raw.empty()||raw.size()>=1024){set_last_error(87);set_eax(c,0);return;}
    const bool directory=raw.back()=='\\'||raw.back()=='/';
    auto parts=normalise_components(raw);
    if(!directory&&!parts.empty())parts.pop_back();
    std::string guest=RECOMP_GUEST_ROOT;
    for(const auto&part:parts){
        if(part.empty()||part.find_first_of(":*?\"<>|")!=std::string::npos){
            set_last_error(123);set_eax(c,0);return;
        }
        guest+="\\"+part;
        std::string existing=win32_host_path(guest);
        OsStat st{};
        if(!existing.empty()&&os_stat(existing.c_str(),&st)==0){
            if(!st.is_dir){set_last_error(267);set_eax(c,0);return;}
            continue;
        }
        create_directory_named(c,guest);
        if(!c->r[R_EAX]){
            // A resolver may have created the directory concurrently.
            existing=win32_host_path(guest);
            if(existing.empty()||os_stat(existing.c_str(),&st)!=0||!st.is_dir){
                set_eax(c,0);return;
            }
        }
    }
    set_eax(c,1);
}
