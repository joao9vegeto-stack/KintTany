#pragma once
// Independent app-owned progress. No Steam identity, ownership, entitlement,
// network or fabricated platform callbacks. Persist only explicit local updates.
#include <algorithm>
#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fcntl.h>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
namespace ssss::progress {
enum class Status {ok, missing, invalid, corrupt, io_error, not_loaded, limit};
enum class Type:uint8_t {integer=1, real=2, achievement=3};
struct Value {Type type;uint32_t bits;};
using Bytes=std::vector<uint8_t>;
inline bool key_ok(const std::string& s){
    if(s.empty()||s.size()>120)return false;
    for(unsigned char c:s)if(!((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||c=='_'||c=='-'||c=='.'))return false;
    return s.front()!='.';
}
inline bool value_ok(Value v){
    if(v.type==Type::integer)return true;
    if(v.type==Type::achievement)return v.bits<=1;
    if(v.type!=Type::real)return false;
    float f;std::memcpy(&f,&v.bits,4);return std::isfinite(f);
}
inline uint32_t checksum(const Bytes& b,size_t n){
    uint32_t crc=~0u;for(size_t i=0;i<n;++i){crc^=b[i];for(unsigned j=0;j<8;++j)crc=(crc>>1)^(0xedb88320u&uint32_t(0u-(crc&1u)));}return ~crc;
}
inline void put32(Bytes& b,uint32_t v){for(unsigned i=0;i<4;++i)b.push_back(uint8_t(v>>(8*i)));}
inline uint32_t get32(const Bytes& b,size_t p){uint32_t v=0;for(unsigned i=0;i<4;++i)v|=uint32_t(b[p+i])<<(8*i);return v;}
class Fd {int n_;public:explicit Fd(int n):n_(n){}~Fd(){if(n_>=0)::close(n_);}Fd(const Fd&)=delete;Fd&operator=(const Fd&)=delete;int get()const{return n_;}};
class Progress {
    static constexpr size_t max_records=4096,max_file=1024*1024;
    static constexpr const char* filename="local-progress-v1.bin";
    Fd root_;std::mutex mutex_;std::map<std::string,Value> values_;bool loaded_=false,dirty_=false;uint64_t seq_=0;
    static Bytes encode(const std::map<std::string,Value>& m){
        Bytes b={'S','S','P','1'};put32(b,uint32_t(m.size()));
        for(auto& entry:m){b.push_back(uint8_t(entry.first.size()));b.insert(b.end(),entry.first.begin(),entry.first.end());b.push_back(uint8_t(entry.second.type));put32(b,entry.second.bits);}
        put32(b,checksum(b,b.size()));return b;
    }
    static Status decode(const Bytes& b,std::map<std::string,Value>& out){
        if(b.size()<12||b.size()>max_file||std::memcmp(b.data(),"SSP1",4)||checksum(b,b.size()-4)!=get32(b,b.size()-4))return Status::corrupt;
        uint32_t n=get32(b,4);if(n>max_records)return Status::corrupt;size_t p=8,end=b.size()-4;std::map<std::string,Value> m;
        for(uint32_t i=0;i<n;++i){if(p>=end)return Status::corrupt;size_t l=b[p++];if(!l||l>120||end-p<l+5)return Status::corrupt;
            std::string k(reinterpret_cast<const char*>(b.data()+p),l);p+=l;Value v{Type(b[p]),get32(b,p+1)};p+=5;
            if(!key_ok(k)||!value_ok(v)||!m.emplace(k,v).second)return Status::corrupt;}
        if(p!=end)return Status::corrupt;
        out.swap(m);return Status::ok;
    }
    Status read_snapshot(std::map<std::string,Value>& out){
        if(root_.get()<0)return Status::io_error;
        Fd f(::openat(root_.get(),filename,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK));if(f.get()<0)return errno==ENOENT?Status::missing:Status::io_error;
        struct stat st{};if(::fstat(f.get(),&st)||!S_ISREG(st.st_mode)||st.st_size<0||uint64_t(st.st_size)>max_file)return Status::corrupt;
        Bytes b(size_t(st.st_size));size_t p=0;while(p<b.size()){ssize_t n=::read(f.get(),b.data()+p,b.size()-p);if(n<0&&errno==EINTR)continue;if(n<=0)return Status::io_error;p+=size_t(n);}return decode(b,out);
    }
    Status write_snapshot(const Bytes& b){
        if(root_.get()<0)return Status::io_error;
        std::string tmp;int raw=-1;for(unsigned i=0;i<64;++i){tmp=".progress-"+std::to_string(::getpid())+"-"+std::to_string(++seq_);raw=::openat(root_.get(),tmp.c_str(),O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);if(raw>=0||errno!=EEXIST)break;}
        if(raw<0)return Status::io_error;
        Fd f(raw);auto fail=[&]{::unlinkat(root_.get(),tmp.c_str(),0);return Status::io_error;};size_t p=0;
        while(p<b.size()){ssize_t n=::write(f.get(),b.data()+p,b.size()-p);if(n<0&&errno==EINTR)continue;if(n<=0)return fail();p+=size_t(n);}
        if(::fsync(f.get())||::renameat(root_.get(),tmp.c_str(),root_.get(),filename))return fail();
        if(::fsync(root_.get())&&errno!=EINVAL&&errno!=ENOTSUP)return Status::io_error;
        return Status::ok;
    }
public:
    // The caller must provide a trusted, existing, dedicated app profile directory.
    explicit Progress(const std::string& root):root_(::open(root.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW)){}
    Status load(){std::lock_guard<std::mutex> g(mutex_);if(dirty_)return Status::invalid;std::map<std::string,Value> m;auto s=read_snapshot(m);if(s==Status::ok||s==Status::missing){values_.swap(m);loaded_=true;}else loaded_=false;return s;}
    Status get(const std::string& k,Type t,Value& out){std::lock_guard<std::mutex> g(mutex_);if(!loaded_)return Status::not_loaded;if(!key_ok(k))return Status::invalid;auto i=values_.find(k);if(i==values_.end())return Status::missing;if(i->second.type!=t)return Status::invalid;out=i->second;return Status::ok;}
    Status set(const std::string& k,Value v){std::lock_guard<std::mutex> g(mutex_);if(!loaded_)return Status::not_loaded;if(!key_ok(k)||!value_ok(v))return Status::invalid;auto i=values_.find(k);if(i!=values_.end()&&i->second.type!=v.type)return Status::invalid;if(i==values_.end()&&values_.size()>=max_records)return Status::limit;values_[k]=v;dirty_=true;return Status::ok;}
    Status flush(){std::lock_guard<std::mutex> g(mutex_);if(!loaded_)return Status::not_loaded;if(!dirty_)return Status::ok;auto s=write_snapshot(encode(values_));if(s==Status::ok)dirty_=false;return s;}
};
inline Value integer(int32_t v){uint32_t u;std::memcpy(&u,&v,4);return {Type::integer,u};}
inline Value real(float v){uint32_t u;std::memcpy(&u,&v,4);return {Type::real,u};}
inline Value achievement(bool v){return {Type::achievement,uint32_t(v)};}
}
