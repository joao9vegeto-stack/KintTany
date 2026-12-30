#include "local-completion.hpp"
#include <filesystem>
#include <iostream>
#include <cstdlib>
using namespace ssss::progress;
static unsigned checks=0;
#define CHECK(x) do{++checks;if(!(x)){std::cerr<<"FAIL "<<__LINE__<<" "<<#x<<"\n";std::abort();}}while(0)
int main(){char root[]="/tmp/ssss-completion-XXXXXX";CHECK(::mkdtemp(root));
 Session s(root);Completion c{};CHECK(!s.poll(c));auto a=s.flush();CHECK(a&&s.poll(c)&&c.ticket==a&&c.result==Status::not_loaded);
 auto b=s.load();CHECK(b>a&&s.poll(c)&&c.ticket==b&&c.result==Status::missing&&c.operation==Operation::load);
 CHECK(s.set("score",integer(15))==Status::ok);auto d=s.flush();CHECK(d>b&&s.poll(c)&&c.ticket==d&&c.result==Status::ok);
 for(unsigned i=0;i<64;++i)CHECK(s.flush()==d+i+1);
 CHECK(s.set("score",integer(20))==Status::ok);CHECK(s.flush()==0);
 {Progress p(root);Value v{};CHECK(p.load()==Status::ok);CHECK(p.get("score",Type::integer,v)==Status::ok&&v.bits==15);}
 for(unsigned i=0;i<64;++i)CHECK(s.poll(c)&&c.ticket==d+i+1&&c.result==Status::ok);
 CHECK(!s.poll(c));CHECK(s.flush()!=0&&s.poll(c)&&c.result==Status::ok);
 {Progress p(root);Value v{};CHECK(p.load()==Status::ok);CHECK(p.get("score",Type::integer,v)==Status::ok&&v.bits==20);}
 Session absent(std::string(root)+"/missing");CHECK(absent.load()!=0&&absent.poll(c)&&c.result==Status::io_error);
 std::filesystem::remove_all(root);std::cout<<"SSSS_LOCAL_COMPLETION_TESTS "<<checks<<" 0\n";}
