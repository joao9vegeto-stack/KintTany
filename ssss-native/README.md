# SSSS2iOS — phase 2

Pinned pcrecomp MIT toolchain: a21419f672449b719a658c2edcc6c2bac198eaab. This phase compiles actual PE32 function bodies into iOS device objects in private temporary storage, without running them, publishing them, or patching authentication. Only aggregate metadata goes to public CI artifacts. The bounded candidate catalog is not proof of complete function recovery. The guest memory adapter is non-executable and bounds checked; it is not a complete Win32 process loader. x87 double precision, callbacks, thread state, full address permissions and imported API semantics remain open.

Pinned recomp-kit host: 4a7da07447e59f02491484c17e4b35543f50f3dd. The game-free iOS host build checks feasibility of the existing D3D9/Metal implementation. It is not linked to the private pcrecomp-generated routines; their CPU/dispatch interfaces require a real adapter before integration. No game IPA is promised by this phase.
