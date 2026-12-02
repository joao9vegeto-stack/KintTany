#!/usr/bin/env python3
"""iOS-only XInput rumble routing, idempotent on restored SDK."""
import argparse
from pathlib import Path
import subprocess

def edit(root, relative, old, new):
    p = root / relative
    s = p.read_text(encoding="utf-8")
    if new in s:
        return
    if s.count(old) != 1:
        raise RuntimeError(f"{relative}: unexpected haptics anchor count {s.count(old)}")
    p.write_text(s.replace(old, new, 1), encoding="utf-8")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdk", required=True, type=Path)
    root = ap.parse_args().sdk.resolve()
    rev = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if rev != "68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError(f"Unknown SDK revision: {rev}")
    edit(root, "src/input/sdl/sdl_input_driver.cpp", "namespace rex::input::sdl {", "#if REX_PLATFORM_IOS\nREXCVAR_DEFINE_INT32(xowue2ios_rumble_route, 0, \"Input\",\n                    \"Wolverine rumble: 0 auto, 1 iPhone, 2 controller\")\n    .range(0, 2).lifecycle(rex::cvar::Lifecycle::kHotReload);\nextern \"C\" void xowue2ios_phone_rumble(uint16_t, uint16_t);\nextern \"C\" bool xowue2ios_gpu_foreground();\n#endif\n\nnamespace rex::input::sdl {")
    edit(root, "src/input/sdl/sdl_input_driver.cpp", "  if (!SDL_RumbleGamepad(controller->sdl, vibration->left_motor_speed,\n                         vibration->right_motor_speed, duration_ms)) {\n    return X_ERROR_FUNCTION_FAILED;\n  }\n  return X_ERROR_SUCCESS;", "#if REX_PLATFORM_IOS\n  if (user_index == 0) {\n    const int route = REXCVAR_GET(xowue2ios_rumble_route);\n    const bool capable = SDL_GetBooleanProperty(SDL_GetGamepadProperties(controller->sdl),\n                                               SDL_PROP_GAMEPAD_CAP_RUMBLE_BOOLEAN, false);\n    const bool foreground = xowue2ios_gpu_foreground();\n    const bool prefer_phone = route == 1 || (route == 0 && !capable);\n    static thread_local SDL_Gamepad* last_pad = nullptr;\n    static thread_local int last_route = -1;\n    static thread_local int last_preference = -1;\n    int selected = prefer_phone ? 1 : 2;\n    bool ok = true;\n    if (!foreground || prefer_phone) {\n      if (last_pad == controller->sdl && last_route == 2)\n        SDL_RumbleGamepad(controller->sdl, 0, 0, 0);\n      xowue2ios_phone_rumble(foreground ? uint16_t(vibration->left_motor_speed) : 0,\n                             foreground ? uint16_t(vibration->right_motor_speed) : 0);\n    } else {\n      ok = SDL_RumbleGamepad(controller->sdl, vibration->left_motor_speed,\n                            vibration->right_motor_speed, duration_ms);\n      if (!ok && route == 0) {\n        selected = 1;\n        xowue2ios_phone_rumble(uint16_t(vibration->left_motor_speed),\n                               uint16_t(vibration->right_motor_speed));\n      } else {\n        xowue2ios_phone_rumble(0, 0);\n      }\n    }\n    if (last_pad != controller->sdl || last_route != selected || last_preference != route) {\n      REXLOG_INFO(\"Wolverine haptics: pad={} capable={} preference={} destination={} SDL_ok={}\",\n                  SDL_GetGamepadName(controller->sdl), capable, route,\n                  selected == 1 ? \"iPhone\" : \"controller\", ok);\n    }\n    last_pad = controller->sdl;\n    last_route = selected;\n    last_preference = route;\n    return X_ERROR_SUCCESS;\n  }\n#endif\n  if (!SDL_RumbleGamepad(controller->sdl, vibration->left_motor_speed,\n                         vibration->right_motor_speed, duration_ms)) {\n    return X_ERROR_FUNCTION_FAILED;\n  }\n  return X_ERROR_SUCCESS;")
    edit(root, "src/input/touch/touch_input_driver.cpp", "namespace rex::input::touch {", "#if REX_PLATFORM_IOS\nextern \"C\" void xowue2ios_phone_rumble(uint16_t, uint16_t);\n#endif\n\nnamespace rex::input::touch {")
    edit(root, "src/input/touch/touch_input_driver.cpp", "  out_caps->gamepad.thumb_ry = int16_t(0xFFC0);\n  return X_ERROR_SUCCESS;", "  out_caps->gamepad.thumb_ry = int16_t(0xFFC0);\n#if REX_PLATFORM_IOS\n  out_caps->vibration.left_motor_speed = 0xFFFF;\n  out_caps->vibration.right_motor_speed = 0xFFFF;\n#endif\n  return X_ERROR_SUCCESS;")
    edit(root, "src/input/touch/touch_input_driver.cpp", "X_RESULT TouchInputDriver::SetState(uint32_t /*user_index*/, X_INPUT_VIBRATION* /*vibration*/) {\n  // No haptics: iOS taptics are not a rumble motor and firing them per frame\n  // would be worse than silence.\n  return X_ERROR_SUCCESS;\n}", "X_RESULT TouchInputDriver::SetState(uint32_t user_index, X_INPUT_VIBRATION* vibration) {\n#if REX_PLATFORM_IOS\n  if (user_index != 0 || !TouchControlsActive()) return X_ERROR_DEVICE_NOT_CONNECTED;\n  if (!vibration) return X_ERROR_BAD_ARGUMENTS;\n  xowue2ios_phone_rumble(uint16_t(vibration->left_motor_speed),\n                         uint16_t(vibration->right_motor_speed));\n#else\n  (void)user_index;\n  (void)vibration;\n#endif\n  return X_ERROR_SUCCESS;\n}")
    print("Wolverine haptics: SDL capability routing and touch rumble enabled")

if __name__ == "__main__":
    main()
