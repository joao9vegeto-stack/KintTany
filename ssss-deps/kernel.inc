// File time follows this runtime's existing OsStat -> FILETIME convention.
static void ssss_get_file_time(X86*c){
    auto*o=handle_get(arg(c,0),H_FILE);
    if(!o){set_last_error(6);set_eax(c,0);return;}
    uint32_t out[3]={arg(c,1),arg(c,2),arg(c,3)};
    for(uint32_t p:out)if(p&&(!gm_valid(p,8)||p<0x10000)){set_last_error(87);set_eax(c,0);return;}
    OsStat st{};
    if(os_fd_stat(o->fd,&st)!=0){set_last_error(5);set_eax(c,0);return;}
    const int64_t times[]={st.ctime,st.atime,st.mtime};
    for(unsigned i=0;i<3;++i)if(out[i])put_filetime(out[i],times[i]);
    set_eax(c,1);
}
static void ssss_set_handle_info(X86*c){
    auto*o=handle_any(arg(c,0));uint32_t mask=arg(c,1),flags=arg(c,2);
    if(!o){set_last_error(6);set_eax(c,0);return;}
    if(mask&~3u||flags&~3u){set_last_error(87);set_eax(c,0);return;}
    o->ssss_handle_flags=(o->ssss_handle_flags&~mask)|(flags&mask);set_eax(c,1);
}
