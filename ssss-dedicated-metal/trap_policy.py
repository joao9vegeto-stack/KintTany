"""Do not reject a function just because its original failure path has INT3.
The emitted abort remains in the generated body. Other traps still reject it.
"""
import re
INT3=re.compile(r'\s*fprintf\(stderr,"AOT_UNSUPPORTED_INSTRUCTION [0-9a-f]{8} int3\\n"\);fflush\(stderr\);abort\(\);\s*')
def unsupported_non_breakpoint(body):
    return any(("AOT_UNSUPPORTED_INSTRUCTION" in line or "AOT_INVALID_FALLTHROUGH" in line)
               and not INT3.fullmatch(line) for line in body.splitlines())
if __name__=="__main__":
    a=r'fprintf(stderr,"AOT_UNSUPPORTED_INSTRUCTION 0043f773 int3\n");fflush(stderr);abort();'
    b=r'fprintf(stderr,"AOT_UNSUPPORTED_INSTRUCTION 0043f773 movq\n");fflush(stderr);abort();'
    assert not unsupported_non_breakpoint(a)
    assert unsupported_non_breakpoint(a+"\n"+b)
    assert unsupported_non_breakpoint('AOT_INVALID_FALLTHROUGH 0043f773')
    assert unsupported_non_breakpoint(a+'extra')
    assert not unsupported_non_breakpoint('return;')
    print("SSSS_TRAP_POLICY_TESTS 5 0")
