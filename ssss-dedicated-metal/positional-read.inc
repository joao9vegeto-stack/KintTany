#if defined(__APPLE__) || (defined(__linux__) && !defined(__EMSCRIPTEN__))
    // The original CRI file reader at 004b3199 supplies an x86 OVERLAPPED
    // even for blocking reads. A sequential read of the shared fd is wrong.
    if (ov) {
        if (!o) { set_last_error(ERROR_INVALID_HANDLE_);set_eax(c,0);return; }
        if (ov<0x10000u||!gm_valid(ov,20)|| (want && (buf<0x10000u||!gm_valid(buf,want)))) {
            set_last_error(87);set_eax(c,0);return;
        }
        const uint32_t event_handle=rd32(ov+16)&~1u;
        HObj *event=event_handle?handle_get(event_handle,H_EVENT):nullptr;
        if(event_handle&&!event){set_last_error(ERROR_INVALID_HANDLE_);set_eax(c,0);return;}
        const uint64_t off=uint64_t(rd32(ov+8))|(uint64_t(rd32(ov+12))<<32);
        if(off>uint64_t(INT64_MAX)-want){set_last_error(87);set_eax(c,0);return;}
        if(event)event->signalled=false;
        // Native local files only; no fabricated pending operation. Complete
        // synchronously at the explicitly requested 64-bit offset.
        int64_t got=0;
        if(want){
            do {got=::pread(o->fd,g_mem+buf,want,static_cast<off_t>(off));}while(got<0&&errno==EINTR);
        }
        if(!o->ssss_overlapped&&got>=0){
            const uint64_t next=off+uint64_t(got);
            if(os_fd_seek(o->fd,int64_t(next),OS_SEEK_SET)<0)got=-1;
            else {wr32(ov+8,uint32_t(next));wr32(ov+12,uint32_t(next>>32));}
        }
        const bool eof=want&&got==0;
        const uint32_t count=got>0?uint32_t(got):0;
        // NTSTATUS in Internal and completed byte count in InternalHigh.
        wr32(ov,got<0?0xc0000001u:eof?0xc0000011u:0u);
        wr32(ov+4,count);if(pread)wr32(pread,count);
        if(event){event->signalled=true;sched_wake_all();}
        static thread_local uint64_t samples=0;
        if(++samples<=16 || (samples%1000000u)==0){
            fprintf(stderr,"SSSS_POSITIONAL_READ handle=%08x offset=%llu want=%u got=%lld async=%d calls=%llu\n",arg(c,0),(unsigned long long)off,want,(long long)got,int(o->ssss_overlapped),(unsigned long long)samples);
            fflush(stderr);
        }
        if(got<0||eof){set_last_error(eof?ERROR_HANDLE_EOF_:ERROR_ACCESS_DENIED_);set_eax(c,0);}
        else{set_last_error(ERROR_SUCCESS_);set_eax(c,1);}
        return;
    }
    if(o&&o->ssss_overlapped){set_last_error(87);set_eax(c,0);return;}
#endif
