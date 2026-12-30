#pragma once
// Completion queue for actual local operations. Not Steam callbacks or call results.
#include "local-progress.hpp"
#include <array>
namespace ssss::progress {
enum class Operation {load, flush};
struct Completion {uint64_t ticket;Operation operation;Status result;};
class Session {
    static constexpr size_t capacity=64;
    Progress progress_;std::mutex mutex_;std::array<Completion,capacity> queue_{};
    size_t head_=0,count_=0;uint64_t next_=0;
    uint64_t submit(Operation op){
        std::lock_guard<std::mutex> g(mutex_);
        if(count_==capacity||next_==UINT64_MAX)return 0;
        auto status=op==Operation::load?progress_.load():progress_.flush();
        const auto ticket=++next_;queue_[(head_+count_)%capacity]={ticket,op,status};++count_;return ticket;
    }
public:
    explicit Session(const std::string& root):progress_(root){}
    uint64_t load(){return submit(Operation::load);}
    uint64_t flush(){return submit(Operation::flush);}
    Status set(const std::string& name,Value value){return progress_.set(name,value);}
    Status get(const std::string& name,Type type,Value& value){return progress_.get(name,type,value);}
    bool poll(Completion& c){std::lock_guard<std::mutex> g(mutex_);if(!count_)return false;c=queue_[head_];head_=(head_+1)%capacity;--count_;return true;}
};
}
