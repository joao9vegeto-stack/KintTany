// ANSI INI entry points share the existing guest file overlay/parser.
// The host's current ANSI path convention is preserved (ASCII/UTF-8).
static void ssss_profile_get_a(X86*c,bool sections){
    uint32_t section=sections?0:arg(c,0),key=sections?0:arg(c,1),
        out=arg(c,sections?0:3),cap=arg(c,sections?1:4),file=arg(c,sections?2:5);
    if(!out||!cap||!gm_valid(out,cap)||!file){set_last_error(87);set_eax(c,0);return;}
    ProfileFile ini;
    if(!profile_read(gm_str(file),ini)){set_last_error(5);wr8(out,0);set_eax(c,0);return;}
    const auto wanted=section?gm_str(section):std::string(),wanted_key=key?gm_str(key):std::string();
    std::string current,k,value,result=sections||!arg(c,2)?std::string():trim(gm_str(arg(c,2)));
    std::vector<std::string> names;
    for(const auto&line:ini.lines){
        if(profile_section(line,current)){if(!section)names.push_back(current);}
        else if(section&&equal_name(current,wanted)&&profile_key(line,k,value)){
            if(!key)names.push_back(k);
            else if(equal_name(k,wanted_key)){result=value;break;}
        }
    }
    if(section&&key){set_eax(c,gm_put_str(out,result.c_str(),cap));return;}
    wr8(out,0);if(cap==1){set_eax(c,0);return;}
    uint32_t used=0;
    for(const auto&name:names){
        if(name.size()+1>=cap-used){
            uint32_t room=cap-used-2;
            if(room)std::memcpy(gm_ptr(out+used),name.data(),std::min<size_t>(room,name.size()));
            wr8(out+cap-2,0);wr8(out+cap-1,0);set_eax(c,cap-2);return;
        }
        std::memcpy(gm_ptr(out+used),name.c_str(),name.size()+1);used+=uint32_t(name.size()+1);
    }
    wr8(out+used,0);if(!used)wr8(out+1,0);set_eax(c,used);
}
static void ssss_profile_string_a(X86*c){ssss_profile_get_a(c,false);}
static void ssss_profile_sections_a(X86*c){ssss_profile_get_a(c,true);}
