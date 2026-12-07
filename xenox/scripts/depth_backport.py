"""Additive depth-gating backport of NXNative 10fc6ef2 to the older pinned ABI.
Only two identified pixel shaders get regenerated. The original shader chain
header and generator are restored before the framework build; old side
libraries never receive the new function constant.
"""
RUNTIME = [
  [
    "int u_side, ulib_state, u_alpha, u_logic;",
    "int u_side, ulib_state, u_alpha, u_logic, u_depth;"
  ],
  [
    "o->u_logic = [j[@\"entry_u_logic\"] boolValue];",
    "o->u_logic = [j[@\"entry_u_logic\"] boolValue]; o->u_depth = [j[@\"entry_u_depth\"] boolValue];"
  ],
  [
    "static id<MTLFunction> side_spec(id<MTLLibrary> lib, NSString *name, uint32_t cls, int at, int lo, uint32_t targets, NSError **e) {",
    "static id<MTLFunction> side_spec(id<MTLLibrary> lib, NSString *name, uint32_t cls, int at, int lo, int wd, uint32_t targets, NSError **e) {"
  ],
  [
    "    return fn_lib_spec(lib, name, cv, e);\n}\n// The side library <key>_bx",
    "    if (wd >= 0) { bool depth = wd != 0; [cv setConstantValue:&depth type:MTLDataTypeBool atIndex:235]; }\n    return fn_lib_spec(lib, name, cv, e);\n}\n// The side library <key>_bx"
  ],
  [
    "static id<MTLFunction> typed_fn(NvShader *fs, uint32_t cls, int at, int lo, uint32_t targets) {",
    "static id<MTLFunction> typed_fn(NvShader *fs, uint32_t cls, int at, int lo, int nd, uint32_t targets) {"
  ],
  [
    "if (!fs->u_name || (at && !fs->u_alpha) || (lo && !fs->u_logic)) return nil;",
    "if (!fs->u_name || (at && !fs->u_alpha) || (lo && !fs->u_logic) || (nd && !fs->u_depth)) return nil;"
  ],
  [
    "(uint64_t)!!lo << 17 | (uint64_t)(lo ? targets & 0xff : 0) << 24",
    "(uint64_t)!!lo << 17 | (uint64_t)!!nd << 18 | (uint64_t)(lo ? targets & 0xff : 0) << 24"
  ],
  [
    "side_spec(fs->ulib, fs->u_name, cls, at, lo, lo ? targets : 0, &e)",
    "side_spec(fs->ulib, fs->u_name, cls, at, lo, fs->u_depth ? !nd : -1, lo ? targets : 0, &e)"
  ],
  [
    "side_spec(fs->llib, name, 0, 0, 1, targets, &e)",
    "side_spec(fs->llib, name, 0, 0, 1, -1, targets, &e)"
  ],
  [
    "static MTLRenderPipelineDescriptor *pso_desc(const pso_key *k, NvShader *vs, NvShader *fs, id<MTLFunction> fsfn, int merged) {",
    "static int pso4_on(void);\nstatic MTLRenderPipelineDescriptor *pso_desc(const pso_key *k, NvShader *vs, NvShader *fs, id<MTLFunction> fsfn, int merged) {"
  ],
  [
    "int need = pso_cls(k, fs, &cls), lo = k->logic && fs->u_logic, at = k->atest && fs->u_alpha && (need || lo);\n        id<MTLFunction> tf = need || lo ? typed_fn(fs, cls, at, lo, targets) : nil;",
    "int need = pso_cls(k, fs, &cls), lo = k->logic && fs->u_logic;\n        // Upstream 10fc6ef2: classic MTLDevice rejects depth outputs on depthless passes.\n        int nd = !k->dfmt && fs->u_depth && !pso4_on();\n        int at = k->atest && fs->u_alpha && (need || lo || nd);\n        id<MTLFunction> tf = need || lo || nd ? typed_fn(fs, cls, at, lo, nd, targets) : nil;\n        if (nd && tf) { static unsigned noted; if (noted++ < 12) MLOG(\"XCX depth-gated fragment %s: depthless MTLDevice pass\", fs->key); }"
  ]
]
ENTRY = [
  [
    "    col = {}   # member → (scalar type, width suffix, colour)",
    "    col, depth = {}, {}   # colour outputs and depth outputs"
  ],
  [
    "        if c and t: col[nm] = (t.group(1), t.group(2), int(c.group(1)))\n    if not col: return None",
    "        if c and t: col[nm] = (t.group(1), t.group(2), int(c.group(1)))\n        elif re.fullmatch(r'\\[\\[depth\\((?:any|greater|less)\\)\\]\\]', at or ''): depth[nm] = at\n    if not col and not depth: return None"
  ],
  [
    "    kinds = (('float', '', 'dm_uf'), ('uint', '_ui', 'dm_ui'), ('int', '_si', 'dm_si'))",
    "    if depth: consts += 'constant bool dm_wd [[function_constant(235)]];\\n'\n    kinds = (('float', '', 'dm_uf'), ('uint', '_ui', 'dm_ui'), ('int', '_si', 'dm_si'))"
  ],
  [
    "    def member(ty, nm, at):\n        if nm not in col:",
    "    def member(ty, nm, at):\n        if nm in depth: return f'    {ty} {nm} {at[:-2]}, function_constant(dm_wd)]];\\n'\n        if nm not in col:"
  ],
  [
    "    def store(nm):\n        if nm not in col:",
    "    def store(nm):\n        if nm in depth: return f'    if (dm_wd) r.{nm} = out.{nm};\\n'\n        if nm not in col:"
  ],
  [
    "'logic': f'dm_lo [[function_constant({dmsh_abi.TYPED_LOGIC_FC})]]' in msl}",
    "'logic': f'dm_lo [[function_constant({dmsh_abi.TYPED_LOGIC_FC})]]' in msl, 'depth': 'dm_wd [[function_constant(235)]]' in msl}"
  ]
]

def apply(text, replacements):
    for old,new in replacements:
        count=text.count(old)
        if count!=1: raise RuntimeError(f"backport anchor count {count}: {old[:120]}")
        text=text.replace(old,new,1)
    return text
