# VC10 continuation work

The existing AOT archive uses a guest return sentinel and cannot assume a CRT import can implement a nonlocal jump. The public Don't Starve Recomp patch 0017 demonstrates caller-owned setjmp in generated code; Wine's except_i386.c documents x86 SEH semantics. These references are for design only; no external code copied.

This isolated workflow tests C checkpoint lifetimes and discovers direct and thunked calls in the exact private PE without executing it. It deliberately does not register the four missing imports, claim exception unwinding compatibility, change platform authentication, or package an IPA. Next integration requires mapping candidate sites to enclosing lifted functions, regenerating only verified callers with live checkpoints, handling guest SEH unwind and security-cookie checks, proving callback/lock cleanup, and testing on ARM64. Indirect calls remain unresolved until traced.
