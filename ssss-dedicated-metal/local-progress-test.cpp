#include "local-progress.hpp"
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <thread>
using namespace ssss::progress;
static unsigned checks=0;
#define CHECK(x) do{++checks;if(!(x)){std::cerr<<"FAIL "<<__LINE__<<" "<<#x<<"\n";std::abort();}}while(0)
int main(){
 char root[]="/tmp/ssss-progress-XXXXXX";CHECK(::mkdtemp(root));std::string file=std::string(root)+"/local-progress-v1.bin";Value v{};
 std::cout<<"[1/5] Typed values and validation\n";
 {Progress p(root);CHECK(p.get("score",Type::integer,v)==Status::not_loaded);CHECK(p.load()==Status::missing);CHECK(p.get("score",Type::integer,v)==Status::missing);CHECK(p.set("score",integer(-17))==Status::ok);CHECK(p.set("ratio",real(1.25f))==Status::ok);CHECK(p.set("chapter",achievement(true))==Status::ok);CHECK(p.set("../escape",integer(1))==Status::invalid);CHECK(p.set("score",real(1))==Status::invalid);CHECK(p.set("nan",real(std::numeric_limits<float>::quiet_NaN()))==Status::invalid);CHECK(p.set("infinity",real(std::numeric_limits<float>::infinity()))==Status::invalid);CHECK(p.set("fake",{Type::achievement,2})==Status::invalid);CHECK(p.load()==Status::invalid);CHECK(p.flush()==Status::ok);}
 std::cout<<"[2/5] Persistence across reopen\n";
 {Progress p(root);CHECK(p.load()==Status::ok);CHECK(p.get("score",Type::integer,v)==Status::ok&&v.bits==integer(-17).bits);CHECK(p.get("ratio",Type::real,v)==Status::ok&&v.bits==real(1.25f).bits);CHECK(p.get("chapter",Type::achievement,v)==Status::ok&&v.bits==1);CHECK(p.set("chapter",achievement(false))==Status::ok);CHECK(p.flush()==Status::ok);}
 std::cout<<"[3/5] Concurrent updates and atomic writes\n";
 {Progress p(root);CHECK(p.load()==Status::ok);std::thread t([&]{for(int i=0;i<128;++i)if(p.set("a"+std::to_string(i),integer(i))!=Status::ok)std::abort();});std::thread u([&]{for(int i=0;i<128;++i)if(p.set("b"+std::to_string(i),integer(i))!=Status::ok)std::abort();});t.join();u.join();CHECK(p.flush()==Status::ok);}
 {Progress p(root);CHECK(p.load()==Status::ok);for(int i=0;i<128;++i){CHECK(p.get("a"+std::to_string(i),Type::integer,v)==Status::ok&&v.bits==uint32_t(i));CHECK(p.get("b"+std::to_string(i),Type::integer,v)==Status::ok&&v.bits==uint32_t(i));}CHECK(p.get("chapter",Type::achievement,v)==Status::ok&&v.bits==0);}
 std::cout<<"[4/5] Corrupt file must not be overwritten\n";
 {std::fstream f(file,std::ios::in|std::ios::out|std::ios::binary);f.seekp(8);f.put('\0');}auto original_size=std::filesystem::file_size(file);
 {Progress p(root);CHECK(p.load()==Status::corrupt);CHECK(p.set("x",integer(3))==Status::not_loaded);CHECK(p.flush()==Status::not_loaded);CHECK(std::filesystem::file_size(file)==original_size);}
 std::cout<<"[5/5] Symlink and unavailable root\n";
 CHECK(::unlink(file.c_str())==0);CHECK(::symlink("/dev/null",file.c_str())==0);
 {Progress p(root);CHECK(p.load()==Status::io_error);CHECK(p.flush()==Status::not_loaded);}
 {Progress p(std::string(root)+"/missing");CHECK(p.load()==Status::io_error);}
 std::filesystem::remove_all(root);std::cout<<"SSSS_LOCAL_PROGRESS_TESTS "<<checks<<" 0\n";
}
