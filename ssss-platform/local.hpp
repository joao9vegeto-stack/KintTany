#pragma once
// Independent local services. No Steam imports, license answers, identities,
// entitlement manipulation or network calls. Caller supplies its own profile.
// All names are flat, bounded and portable; no guest-controlled host paths.
#include <algorithm>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <fcntl.h>
#include <functional>
#include <map>
#include <mutex>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <utility>
#include <vector>

namespace ssss::local {
using Bytes=std::vector<uint8_t>;
enum class Result { ok, missing, invalid, too_large, io_error };
class Fd {
    int fd_;
public:
    explicit Fd(int f=-1):fd_(f){}
    ~Fd(){if(fd_>=0)::close(fd_);}
    Fd(const Fd&)=delete;Fd&operator=(const Fd&)=delete;
    int get()const{return fd_;}
};
inline bool name_ok(const std::string& s){
    if(s.empty()||s.size()>120||s.front()=='.')return false;
    for(unsigned char c:s)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||
       (c>='0'&&c<='9')||c=='_'||c=='-'||c=='.'))return false;
    return true;
}
class Store {
    Fd root_;
    std::mutex mutex_;
    uint64_t counter_=0;
    static constexpr size_t max_bytes=64u*1024u*1024u;
public:
    // Root must already exist in the trusted app's writable profile.
    explicit Store(const std::string& root):root_(::open(root.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW)){
        if(root_.get()<0)throw std::runtime_error("local profile unavailable");
    }
    Result write(const std::string& name,const Bytes& bytes){
        if(!name_ok(name))return Result::invalid;
        if(bytes.size()>max_bytes)return Result::too_large;
        std::lock_guard<std::mutex> guard(mutex_);
        std::string temp;
        int raw=-1;
        for(unsigned attempt=0;attempt<64;++attempt){
            temp=".write-"+std::to_string(::getpid())+"-"+std::to_string(++counter_);
            raw=::openat(root_.get(),temp.c_str(),O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
            if(raw>=0||errno!=EEXIST)break;
        }
        if(raw<0)return Result::io_error;
        Fd fd(raw);
        auto fail=[&](){::unlinkat(root_.get(),temp.c_str(),0);return Result::io_error;};
        size_t pos=0;
        while(pos<bytes.size()){
            ssize_t n=::write(fd.get(),bytes.data()+pos,bytes.size()-pos);
            if(n<0&&errno==EINTR)continue;
            if(n<=0)return fail();
            pos+=static_cast<size_t>(n);
        }
        if(::fsync(fd.get())!=0)return fail();
        if(::renameat(root_.get(),temp.c_str(),root_.get(),name.c_str())!=0)return fail();
        // The rename is atomic. Sync directory metadata where supported.
        if(::fsync(root_.get())!=0&&errno!=EINVAL&&errno!=ENOTSUP)return Result::io_error;
        return Result::ok;
    }
    Result read(const std::string& name,Bytes& out){
        out.clear();
        if(!name_ok(name))return Result::invalid;
        std::lock_guard<std::mutex> guard(mutex_);
        Fd fd(::openat(root_.get(),name.c_str(),O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK));
        if(fd.get()<0)return errno==ENOENT?Result::missing:Result::io_error;
        struct stat st{};
        if(::fstat(fd.get(),&st)!=0||!S_ISREG(st.st_mode)||st.st_size<0)return Result::io_error;
        if(static_cast<uint64_t>(st.st_size)>max_bytes)return Result::too_large;
        Bytes tmp(static_cast<size_t>(st.st_size));
        size_t pos=0;
        while(pos<tmp.size()){
            ssize_t n=::read(fd.get(),tmp.data()+pos,tmp.size()-pos);
            if(n<0&&errno==EINTR)continue;
            if(n<=0)return Result::io_error;
            pos+=static_cast<size_t>(n);
        }
        out.swap(tmp);return Result::ok;
    }
    Result erase(const std::string& name){
        if(!name_ok(name))return Result::invalid;
        std::lock_guard<std::mutex> guard(mutex_);
        if(::unlinkat(root_.get(),name.c_str(),0)!=0)return errno==ENOENT?Result::missing:Result::io_error;
        if(::fsync(root_.get())!=0&&errno!=EINVAL&&errno!=ENOTSUP)return Result::io_error;
        return Result::ok;
    }
};
// Local-only stat values, separate namespace from save names. These values
// are for app-owned telemetry/settings; not Steam entitlements or DLC state.
inline Result set_stat(Store& store,const std::string& key,int64_t v){
    if(!name_ok(key)||key.size()>114)return Result::invalid;
    Bytes b(8);uint64_t n=static_cast<uint64_t>(v);
    for(unsigned i=0;i<8;++i)b[i]=static_cast<uint8_t>(n>>(8*i));
    return store.write("stat-"+key,b);
}
inline Result get_stat(Store& store,const std::string& key,int64_t& v){
    if(!name_ok(key)||key.size()>114)return Result::invalid;
    Bytes b;auto r=store.read("stat-"+key,b);
    if(r!=Result::ok)return r;
    if(b.size()!=8)return Result::io_error;
    uint64_t n=0;for(unsigned i=0;i<8;++i)n|=uint64_t(b[i])<<(8*i);
    std::memcpy(&v,&n,8);return Result::ok;
}
// Generic application event queue. Only events explicitly posted by a
// local caller are delivered. No synthetic authentication or online events.
// Callbacks run on the caller's pump thread, not a hidden worker.
class Events {
public:
    using Fn=std::function<void(uint32_t,const Bytes&)>;
private:
    struct Sub{uint32_t event;Fn fn;};
    struct Event{uint32_t id;Bytes data;};
    std::mutex mutex_;
    std::map<uint64_t,Sub> subs_;
    std::vector<Event> queue_;
    uint64_t next_=0;
    bool pumping_=false;
public:
    uint64_t subscribe(uint32_t event,Fn fn){
        if(!fn)return 0;
        std::lock_guard<std::mutex> lock(mutex_);
        if(subs_.size()>=4096||next_==UINT64_MAX)return 0;
        uint64_t id=++next_;subs_.emplace(id,Sub{event,std::move(fn)});return id;
    }
    bool unsubscribe(uint64_t id){std::lock_guard<std::mutex> lock(mutex_);return subs_.erase(id)!=0;}
    bool post(uint32_t event,Bytes data){
        if(data.size()>65536)return false;
        std::lock_guard<std::mutex> lock(mutex_);
        if(queue_.size()>=256)return false;
        queue_.push_back({event,std::move(data)});return true;
    }
    size_t pump(){
        std::vector<Event> batch;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if(pumping_)return 0;
            pumping_=true;batch.swap(queue_);
        }
        struct Reset{Events& e;~Reset(){std::lock_guard<std::mutex> lock(e.mutex_);e.pumping_=false;}} reset{*this};
        size_t count=0;
        for(const auto& event:batch){
            std::vector<uint64_t> ids;
            {std::lock_guard<std::mutex> lock(mutex_);for(const auto& p:subs_)if(p.second.event==event.id)ids.push_back(p.first);}
            for(uint64_t id:ids){
                Fn fn;
                {std::lock_guard<std::mutex> lock(mutex_);auto i=subs_.find(id);if(i!=subs_.end())fn=i->second.fn;}
                if(fn){fn(event.id,event.data);++count;}
            }
        }
        return count;
    }
};
}
