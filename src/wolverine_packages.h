#pragma once
// Big-endian UE3 CookedXenon packages. Format references: XMOW-nx
// tools/shaders/src/xmow_extract_shaders.cpp and XenosRecomp/shader.h.
// No platform shader binaries, game data or pipeline states are bundled.
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <span>
#include <string>
#include <unordered_set>
#include <vector>

namespace logan::packages {
namespace fs = std::filesystem;
using Bytes = std::span<const uint8_t>;
using Buffer = std::vector<uint8_t>;
using Decode = bool (*)(Bytes, std::span<uint8_t>, unsigned);
using Hash = uint64_t (*)(const void*, size_t);
constexpr size_t kBlock = 131072, kLimit = 64u << 20;
inline uint32_t BE(const uint8_t* p) {
  return uint32_t(p[0])<<24 | uint32_t(p[1])<<16 | uint32_t(p[2])<<8 | p[3];
}
struct Record {
  uint64_t hash;
  uint32_t stage, size;
};
static_assert(sizeof(Record)==16);
struct Library {
  Hash hash;
  Buffer bytes;
  std::unordered_set<uint64_t> seen;
  unsigned bad=0, streams=0, files=0, vertex=0, pixel=0;
  bool full=false, cached=false;
  explicit Library(Hash h):hash(h){}
  void Add(uint32_t stage, Bytes code) {
    if (full) return;
    Record r{hash(code.data(),code.size()),stage,uint32_t(code.size())};
    if (seen.contains(r.hash)) return;
    if (seen.size()>=32768 || bytes.size()+sizeof(r)+code.size()>kLimit) {
      full=true;
      return;
    }
    seen.insert(r.hash);
    auto offset=bytes.size();
    bytes.resize(offset+sizeof(r)+code.size());
    std::memcpy(bytes.data()+offset,&r,sizeof r);
    std::memcpy(bytes.data()+offset+sizeof r,code.data(),code.size());
    (stage ? vertex : pixel)++;
  }
  template<class F> bool Visit(F emit) const {
    size_t i=0;
    while (i<bytes.size()) {
      if (bytes.size()-i<sizeof(Record)) return false;
      Record r{};
      std::memcpy(&r,bytes.data()+i,sizeof r);
      i+=sizeof r;
      if (r.stage>1 || !r.size || r.size%12 || r.size>65535*4 ||
          r.size>bytes.size()-i || hash(bytes.data()+i,r.size)!=r.hash) return false;
      emit(r,bytes.data()+i);
      i+=r.size;
    }
    return true;
  }
  // Compact, disposable index. Never write to the game's .xxx or native .xsh.
  bool Restore(const fs::path& path, uint64_t id) {
    std::ifstream in(path,std::ios::binary);
    uint64_t h[4]{};
    if (!in.read(reinterpret_cast<char*>(h),sizeof h) || h[0]!=0x584f573831000001ull ||
        h[1]!=id || !h[2] || h[2]>kLimit) return false;
    bytes.resize(h[2]);
    if (!in.read(reinterpret_cast<char*>(bytes.data()),bytes.size()) ||
        in.peek()!=EOF || hash(bytes.data(),bytes.size())!=h[3] ||
        !Visit([&](Record r,const uint8_t*){(r.stage?vertex:pixel)++;}) ||
        vertex+pixel>32768) {
      bytes.clear();
      vertex=pixel=0;
      return false;
    }
    return cached=true;
  }
  bool Save(const fs::path& path, uint64_t id) const {
    if (bytes.empty() || full) return false;
    auto tmp=path;
    tmp+=".tmp";
    std::ofstream out(tmp,std::ios::binary|std::ios::trunc);
    uint64_t h[]={0x584f573831000001ull,id,bytes.size(),hash(bytes.data(),bytes.size())};
    out.write(reinterpret_cast<const char*>(h),sizeof h);
    out.write(reinterpret_cast<const char*>(bytes.data()),bytes.size());
    out.close();
    std::error_code ec;
    if (out) fs::rename(tmp,path,ec);
    if (out && !ec) return true;
    fs::remove(tmp,ec);
    return false;
  }
};

// Keep incomplete containers between LZX blocks or adjacent UE3 streams.
// Never concatenate across an unreadable range or a package boundary.
struct Scanner {
  Library& lib;
  Decode decode;
  Buffer tail, compressed, raw, bits, plain;
  Scanner(Library& l,Decode d):lib(l),decode(d){}
  void Feed(Bytes input,bool end=false) {
    tail.insert(tail.end(),input.begin(),input.end());
    size_t i=0;
    while (tail.size()-i>=36 && !lib.full) {
      auto p=tail.data()+i;
      if (*p!=0x10 || (BE(p)&~1u)!=0x102a1100u) {++i;continue;}
      size_t v=BE(p+4), b=BE(p+8), offset=BE(p+24);
      if (v<36 || offset<28 || offset+24>v || b<12 || v+b>(4u<<20)) {++i;continue;}
      if (tail.size()-i<v+b) {
        if (!end) break;
        ++i; continue;
      }
      size_t start=BE(p+offset), size=BE(p+offset+4);
      if (start%4 || !size || size%12 || size>65535*4 || start+size>b) {++i;continue;}
      lib.Add(p[3],Bytes(p+v+start,size));
      i+=v+b;
    }
    if (end || lib.full) tail.clear();
    else if (i) tail.erase(tail.begin(),tail.begin()+i);
  }
  bool Expand(Bytes data,size_t expected) {
    bits.clear();
    size_t frames=0;
    while (frames<expected) {
      if (data.size()<2) return false;
      size_t header=data[0]==255?5:2;
      if (data.size()<header) return false;
      size_t packed=(size_t(data[header-2])<<8)|data[header-1];
      size_t decoded=header==5 ? (size_t(data[1])<<8)|data[2] : 32768;
      if (!packed || packed>data.size()-header || !decoded || decoded>expected-frames) return false;
      bits.insert(bits.end(),data.data()+header,data.data()+header+packed);
      frames+=decoded;
      data=data.subspan(header+packed);
    }
    plain.resize(expected);
    for (unsigned window=17;window<=21;++window)
      if (decode(bits,plain,window)) return true;
    return false;
  }
  void File(const fs::path& path,uint64_t length) {
    std::ifstream in(path,std::ios::binary);
    if (!in) {++lib.bad;return;}
    auto read=[&](uint64_t pos,size_t n,Buffer& out){
      out.resize(n);
      in.clear();
      in.seekg(pos);
      return bool(in.read(reinterpret_cast<char*>(out.data()),n));
    };
    uint64_t pos=0;
    bool stream=false;
    Buffer table;
    while (pos<length && !lib.full) {
      const size_t count=std::min<uint64_t>(length-pos,4*kBlock);
      if (!read(pos,count,raw)) {++lib.bad;break;}
      size_t i=0;
      for (;i+16<=count;++i) {
        auto p=raw.data()+i;
        if (*p!=0x9e || BE(p)!=0x9e2a83c1 || BE(p+4)!=kBlock) continue;
        size_t packed=BE(p+8), out=BE(p+12);
        if (!packed || !out || out>(1u<<30)) continue;
        size_t words=(out+kBlock-1)/kBlock;
        uint64_t start=pos+i+16, payload=start+words*8;
        if (payload+packed>length || !read(start,words*8,table)) continue;
        uint64_t sum=0, size=0;
        for(size_t k=0;k<words;k++) {
          auto t=table.data()+8*k;
          size_t n=BE(t), m=BE(t+4);
          if (!n || n>2*kBlock || !m || m>kBlock) {sum=0;break;}
          sum+=n;size+=m;
        }
        if (sum!=packed || size!=out) continue;
        if (!stream) Feed(Bytes(raw.data(),i),true);
        stream=true;
        ++lib.streams;
        for(size_t k=0;k<words && !lib.full;k++) {
          auto t=table.data()+8*k;
          size_t n=BE(t), m=BE(t+4);
          if (!read(payload,n,compressed) || !Expand(compressed,m)) {
            ++lib.bad; Feed({},true);
          } else Feed(plain);
          payload+=n;
        }
        pos=payload;
        break;
      }
      if (i+16<=count) continue;
      size_t advance=count==length-pos?count:i;
      if (!stream) Feed(Bytes(raw.data(),advance));
      pos+=advance;
    }
    Feed({},true);
  }
};
struct Source {fs::path path; uint64_t length;};
inline std::vector<Source> Discover(const fs::path& root,Hash hash,uint64_t& key) {
  std::vector<Source> files;
  std::error_code ec;
  for(fs::recursive_directory_iterator it(root,ec),end;!ec && it!=end;it.increment(ec)){
    if(it->is_symlink(ec) || !it->is_regular_file(ec)) continue;
    auto ext=it->path().extension().string();
    for(auto& ch:ext) ch=char(std::tolower(static_cast<unsigned char>(ch)));
    if(ext!=".xxx") continue;
    auto size=it->file_size(ec);
    if(!ec && size && size<=UINT32_MAX) files.push_back({it->path(),size});
  }
  if (ec) return {};
  std::sort(files.begin(),files.end(),[](auto& a,auto& b){return a.path<b.path;});
  std::string meta;
  for(auto& f:files) {
    const auto time=fs::last_write_time(f.path,ec);
    if(ec) return {};
    meta+=f.path.lexically_relative(root).string()+"\n"+std::to_string(f.length)+"/"+
          std::to_string(static_cast<uint64_t>(time.time_since_epoch().count()))+"\n";
  }
  key=hash(meta.data(),meta.size());
  return files;
}
}
