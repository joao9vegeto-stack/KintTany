"""Exercise the production overlay against exact preceding source transformations."""
import ast, tempfile
from pathlib import Path
from dispatch_performance import native
H=Path(__file__).resolve().parent
ROOT=H.parent
def replacement(path, needle):
    tree=ast.parse(path.read_text())
    for call in ast.walk(tree):
        if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or call.func.id!="rep" or len(call.args)!=3:continue
        b=call.args[2]
        if isinstance(b,ast.Constant) and isinstance(b.value,str) and needle in b.value:
            return b.value
    raise AssertionError("preceding overlay replacement absent: "+needle)
def once(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b,1)
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);host=root/"ssss-host";host.mkdir()
    bridge=(ROOT/"ssss-host/aot_bridge.c").read_text()
    old='static size_t lookup(uint32_t a){size_t l=0,h=sizeof registry/sizeof registry[0];while(l<h){size_t m=l+(h-l)/2;if(registry[m].a<a)l=m+1;else h=m;}return l;}'
    bridge=once(bridge,old,replacement(H/"collision_batch.py","ssss_lookup_cache[4096]"))
    (host/"aot_bridge.c").write_text(bridge)
    cpp=(ROOT/"ssss-host/host_bridge.cpp").read_text()
    cpp=once(cpp,"static thread_local unsigned trace_imports=0,trace_entries=0;",replacement(ROOT/"ssss-first-frame/prepare.py","static thread_local unsigned native_depth="))
    (host/"host_bridge.cpp").write_text(cpp)
    native(root)
    result=(host/"aot_bridge.c").read_text()
    assert "ssss_lookup_cache[4096]" not in result
    assert result.count("static size_t lookup(")==1
    assert "ssss_dispatch_lookup(registry" in result
    assert (host/"ssss_dispatch_cache.h").is_file()
    cpp=(host/"host_bridge.cpp").read_text()
    assert 'extern "C" void ssss_native_scheduler_checkpoint();' in cpp
    assert "static thread_local uint64_t native_polls=0;" in cpp
    assert "ssss_native_scheduler_checkpoint();" in cpp
print("SSSS_DISPATCH_OVERLAY_CHAIN_OK")
