    {
        // Beside the saves, where the Files app shows it. Build 70 kept it out of sight.
        const std::string before=host_layout().profile_dir;
        std::string folder=before;
        std::error_code e;
        if(const char*saves=getenv("SSSS_LOCAL_SAVE_ROOT");saves&&*saves){
            const auto shown=std::filesystem::path(saves).parent_path()/"shaders";
            std::filesystem::create_directories(shown,e);
            if(!e){
                folder=shown.string();
                std::filesystem::copy_file(before+"/d3d9-warm.txt",folder+"/d3d9-warm.txt",
                                           std::filesystem::copy_options::skip_existing,e);
            }
        }
        os_setenv("RECOMP_EFFECTS_DIR",folder.c_str());
        os_setenv("RECOMP_EFFECTS_LATE","1");
        fprintf(stderr,"SSSS_EFFECTS_FOLDER %s\n",folder.c_str());
    }
