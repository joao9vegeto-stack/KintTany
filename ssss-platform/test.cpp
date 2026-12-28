#include "local.hpp"
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <thread>
using namespace ssss::local;
static unsigned checks=0;
#define CHECK(x) do{++checks;if(!(x)){std::cerr<<"FAIL "<<__LINE__<<" "<<#x<<"\n";return 1;}}while(0)
int main(){
    char path[]="/tmp/ssss-local-XXXXXX";if(!::mkdtemp(path))return 1;
    struct Cleanup{std::string path;~Cleanup(){std::error_code e;std::filesystem::remove_all(path,e);}} cleanup{path};
    std::cerr<<"[1/4] Validating saves and file replacement\n";
    Bytes data={0,1,2,255},out;
    {
        Store store(path);
        CHECK(store.read("save.bin",out)==Result::missing);
        CHECK(store.write("save.bin",data)==Result::ok);
        CHECK(store.read("save.bin",out)==Result::ok&&out==data);
        CHECK(store.write("save.bin",{3,4})==Result::ok);
        CHECK(store.read("save.bin",out)==Result::ok&&out==Bytes({3,4}));
        CHECK(store.write("empty.bin",{})==Result::ok);
        CHECK(store.read("empty.bin",out)==Result::ok&&out.empty());
        CHECK(store.write("../outside",data)==Result::invalid);
        CHECK(store.write("/tmp/outside",data)==Result::invalid);
        CHECK(store.write(".hidden",data)==Result::invalid);
        CHECK(store.read("sub/file",out)==Result::invalid);
        CHECK(store.erase("..")==Result::invalid);
        CHECK(store.write(std::string(121,'a'),data)==Result::invalid);
        CHECK(store.write("x",Bytes(64u*1024u*1024u+1))==Result::too_large);
        std::string link=std::string(path)+"/linked";
        CHECK(::symlink("/dev/null",link.c_str())==0);
        CHECK(store.read("linked",out)==Result::io_error);
        CHECK(store.write("linked",data)==Result::ok);
        CHECK(store.read("linked",out)==Result::ok&&out==data);
        std::cerr<<"[2/4] Validating persistent local statistics\n";
        CHECK(set_stat(store,"counter",-1234567890123LL)==Result::ok);
        CHECK(set_stat(store,"../bad",0)==Result::invalid);
        int64_t value=0;
        CHECK(get_stat(store,"counter",value)==Result::ok&&value==-1234567890123LL);
        CHECK(get_stat(store,"not-present",value)==Result::missing);
        CHECK(store.write("stat-invalid",{1})==Result::ok);
        CHECK(get_stat(store,"invalid",value)==Result::io_error);
    }
    {
        Store store(path);int64_t value=0;
        CHECK(store.read("save.bin",out)==Result::ok&&out==Bytes({3,4}));
        CHECK(get_stat(store,"counter",value)==Result::ok&&value==-1234567890123LL);
        CHECK(store.erase("save.bin")==Result::ok);
        CHECK(store.erase("save.bin")==Result::missing);
    }
    std::cerr<<"[3/4] Validating event ordering and lifetime\n";
    Events events;std::vector<uint32_t> received;uint64_t second=0;bool removed=false,posted=false,reentrant=false;
    uint64_t first=events.subscribe(7,[&](uint32_t id,const Bytes& b){
        received.push_back(id*100+b.at(0));removed=events.unsubscribe(second);
        posted=events.post(8,{9});reentrant=events.pump()==0;
    });
    second=events.subscribe(7,[&](uint32_t,const Bytes&){received.push_back(999);});
    uint64_t third=events.subscribe(8,[&](uint32_t id,const Bytes& b){received.push_back(id*100+b.at(0));});
    CHECK(first&&second&&third);
    CHECK(events.post(7,{1}));
    CHECK(events.pump()==1&&removed&&posted&&reentrant);
    CHECK(received==std::vector<uint32_t>({701}));
    CHECK(events.pump()==1&&received==std::vector<uint32_t>({701,809}));
    CHECK(events.unsubscribe(first));CHECK(!events.unsubscribe(first));
    CHECK(events.post(7,{2}));CHECK(events.pump()==0);
    CHECK(!events.post(8,Bytes(65537)));
    std::cerr<<"[4/4] Validating bounded queue and concurrent producer\n";
    unsigned sent=0;std::thread producer([&]{for(unsigned i=0;i<256;++i)if(events.post(8,{0}))++sent;});producer.join();
    CHECK(sent==256);CHECK(!events.post(8,{0}));CHECK(events.pump()==256);
    CHECK(events.pump()==0);
    std::cout<<"{\"checks\":"<<checks<<",\"failures\":0,\"standalone_local_services\":true,\"steam_adapter\":false,\"gameplay_verified\":false}\n";
}
