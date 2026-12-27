# SSSS2iOS engineering milestone 01

This branch does not yet contain a playable port. The workflow verifies the PC PE against Drive hashes, compares it to the base inventory, records actual dependencies and samples x86 opcodes without executing or distributing any game binary. The AOT probe lifts three **synthetic** x86 routines to C and validates arithmetic, wraparound and zero-flag control flow on ARM64, then compiles a separate iOS object. It does not demonstrate whole-game lifting.

Next gate: evaluate a maintained PE32 lifter (Plastiquewind/x86-recomp-lifter or Awis13/x86recomp) against an authorized original binary; recover CFG, calling conventions, memory, exceptions, SIMD and x87 coverage. Build Win32/graphics/audio/input host as required by the actual import and runtime trace. Preserve legitimate license checks. No JIT or runtime executable-code generation intended. No Steam overrides included.
