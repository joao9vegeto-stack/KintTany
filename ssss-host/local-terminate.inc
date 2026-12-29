
// Explicit std::terminate calls honor a guest-installed handler if any.
// This does not claim to implement C++ exception unwinding.
static uint64_t ssss_terminate_generation=~uint64_t(0);
static uint32_t ssss_terminate_handler=0;
static void ssss_terminate_reset(){
    const auto gen=mem_generation();
    if(gen!=ssss_terminate_generation){ssss_terminate_generation=gen;ssss_terminate_handler=0;}
}
static void ssss_set_terminate(X86*c){
    ssss_terminate_reset();uint32_t old=ssss_terminate_handler;
    ssss_terminate_handler=arg(c,0);set_eax(c,old);
}
static void ssss_terminate(X86*c){
    ssss_terminate_reset();
    uint32_t fn=ssss_terminate_handler;ssss_terminate_handler=0;
    if(fn)guest_call(c,fn);
    fprintf(stderr,"VC10 explicit terminate: process abort\n");fflush(stderr);abort();
}
