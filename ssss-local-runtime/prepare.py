#!/usr/bin/env python3
"""Local numeric Winsock and sandboxed directory compatibility."""
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Local runtime patch anchor: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/misc.cpp";s=p.read_text()
    a="void s_WSAGetLastError(X86 *c) {"
    s=rep(s,a,(H/"network.inc").read_text()+"\n"+a)
    a='    {"WS2_32.dll", "WSAGetLastError", 0, s_WSAGetLastError},'
    s=rep(s,a,a+'''
    {"WS2_32.dll","getaddrinfo",4,ssss_getaddrinfo},
    {"WS2_32.dll","freeaddrinfo",1,ssss_freeaddrinfo},
    {"WS2_32.dll","WSASocketW",6,s_socket_down},''')
    p.write_text(s)
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    a="const ImportShim g_kernel32_shims[] = {"
    s=rep(s,a,(H/"filesystem.inc").read_text()+"\n"+a+'\n    {"imagehlp.dll","MakeSureDirectoryPathExists",1,ssss_make_directory_path},')
    p.write_text(s)
    p=H.parent/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+"\n"+a))
    print("SSSS_LOCAL_RUNTIME_APPLIED: numeric addrinfo, allocation lifetime, offline sockets and writable directory overlay",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
