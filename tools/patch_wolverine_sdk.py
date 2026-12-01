#!/usr/bin/env python3
"""Apply XOWUE2iOS runtime, performance, and settings patches to pinned ReXGlue."""
from pathlib import Path
import argparse
import subprocess
import sys
import re

EXPECTED_SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"


def replace_all(path: Path, source: str, old: str, new: str, marker: str) -> str:
    # Cached patches may still contain the old anchor (notably the shared
    # Vulkan CVar). Prefer an exact applied block, then its UNIQUE marker,
    # and only then replace an unpatched old anchor.
    if new in source or marker in source:
        return source
    if old in source:
        return source.replace(old, new)
    raise RuntimeError(
        f"{path}: neither old anchor nor applied marker found: {old[:100]!r}"
    )


def edit(sdk: Path, relative: str, operations: list[tuple[str, str, str]]) -> None:
    path = sdk / relative
    source = path.read_text(encoding="utf-8")
    original = source
    for old, new, marker in operations:
        source = replace_all(path, source, old, new, marker)
    if source != original:
        path.write_text(source, encoding="utf-8")
        print(f"Patched {relative}")


def preflight_host_fps_cap(sdk: Path) -> None:
    """Repair an SDK cached with the old host-link-unsafe CVar declaration.

    The host code generator links command_processor.cpp before the iOS app
    exists. If the SDK has the old declaration, it must be defined before
    codegen_macos builds the host rexglue binary.
    """
    path = sdk / "src/graphics/vulkan/command_processor.cpp"
    original = path.read_text(encoding="utf-8")
    old = "REXCVAR_DECLARE(double, xowue2ios_guest_fps_cap);"
    defined = "REXCVAR_DEFINE_DOUBLE(xowue2ios_guest_fps_cap, 0.0,"
    declaration = """REXCVAR_DEFINE_DOUBLE(xowue2ios_guest_fps_cap, 0.0, "XOWUE2iOS",
                      "Maximum guest frame production rate; 0 disables the cap")
    .range(0.0, 120.0)
    .lifecycle(rex::cvar::Lifecycle::kHotReload);"""
    if defined in original:
        if old in original or original.count(defined) != 1:
            raise RuntimeError("duplicated or mixed FPS CVar storage in cached SDK")
        print("Wolverine FPS CVar: storage already defined for host ARM64")
        return
    if old not in original:
        # Unpatched SDK: codegen builds its own stock command processor;
        # the main patch will add the implementation for iOS after codegen.
        print("Wolverine FPS CVar: stock SDK, no host symbol reference")
        return
    if original.count(old) != 1:
        raise RuntimeError("ambiguous FPS CVar declaration in cached SDK")
    path.write_text(original.replace(old, declaration, 1), encoding="utf-8")
    print("Wolverine FPS CVar: promoted cached declaration to host definition")



def repair_simple_settings_array(sdk: Path) -> None:
    """Keep the fixed std::array size equal to actual entries in cached SDK.

    The old marker 'kOptionalSimpleSettingsCvars = {' is also in unmodified
    upstream code; it falsely skipped increasing 52 -> 53 after appending
    xowue2ios_guest_fps_cap. The host ARM64 build then failed with
    'excess elements in struct initializer' at line 301.
    """
    path = sdk / "src/ui/overlay/simple_settings_overlay.cpp"
    source = path.read_text(encoding="utf-8")
    declaration = re.compile(
        r"constexpr std::array<std::string_view, "
        r"(?P<count>\d+)> kOptionalSimpleSettingsCvars = \{"
    )
    matches = list(declaration.finditer(source))
    if len(matches) != 1:
        raise RuntimeError(
            "SimpleSettings: expected exactly one optional-cvar array declaration"
        )
    match = matches[0]
    close = source.find("};", match.end())
    if close < 0:
        raise RuntimeError("SimpleSettings: optional-cvar initializer is unterminated")
    body = source[match.end():close]
    elements = re.findall(r'"([^"]+)"', body)
    expected = len(elements)
    # 52 upstream entries, FPS cap added by build 41, plus five independently
    # persisted Wolverine video/quality settings. Cached SDKs can be at any
    # intermediate stage; count the actual list instead of hardcoding 53.
    extras = (
        "xowue2ios_guest_fps_cap",
        "video_mode_width", "video_mode_height",
        "vulkan_reuse_transient_texture_descriptors",
        "vulkan_reuse_unchanged_draw_bindings",
        "vulkan_skip_inert_no_pixel_draws",
        "present_effect",
    )
    extra_count = sum(elements.count(name) for name in extras)
    if expected != 52 + extra_count or any(elements.count(name)>1 for name in extras):
        raise RuntimeError(
            f"SimpleSettings: invalid Wolverine video CVar list size {expected}"
        )
    declared = int(match.group("count"))
    if declared != expected:
        if declared not in (52, 53, 58, 59):
            raise RuntimeError(
                f"SimpleSettings: unknown array declaration size {declared}"
            )
        start, end = match.span("count")
        source = source[:start] + str(expected) + source[end:]
        path.write_text(source, encoding="utf-8")
        print(
            f"Wolverine SimpleSettings: repaired cached array "
            f"{declared} -> {expected} entries"
        )
    else:
        print(f"Wolverine SimpleSettings: validated {expected} optional settings")


def check_replace_all_contract() -> None:
    """Verify the patcher is idempotent on clean and cached SDK content."""
    path = Path("touch_input_driver.cpp")
    old = "fire_menu = existing;\\n  f = {};"
    new = "fire_menu = fixed;\\n  tap_count = 2;\\n  f = {};"
    marker = "tap_count = 2;"
    assert replace_all(path, old, old, new, marker) == new
    assert replace_all(path, new, old, new, marker) == new
    # A marker means already patched, even when the old anchor remains.
    partial = old + "\\n" + marker
    assert replace_all(path, partial, old, new, marker) == partial
    # A DIFFERENT marker must not prevent applying this patch.
    unrelated = old + "\\n" + "another_patch"
    assert replace_all(path, unrelated, old, new, marker) == (
        new + "\\n" + "another_patch"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", required=True, type=Path)
    parser.add_argument("--host-preflight", action="store_true",
                        help="repair cached CVar storage before host codegen")
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True
        ).strip()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"cannot identify SDK checkout at {sdk}") from exc
    if commit != EXPECTED_SDK_COMMIT:
        raise RuntimeError(
            f"pinned SDK mismatch: expected {EXPECTED_SDK_COMMIT}, got {commit}"
        )
    check_replace_all_contract()
    if args.host_preflight:
        preflight_host_fps_cap(sdk)
        repair_simple_settings_array(sdk)
        return 0

    edit(
        sdk,
        "src/graphics/vulkan/command_processor.cpp",
        [
            ("#include <string_view>\n", "#include <string_view>\n#include <thread>\n",
             "#include <thread>"),
            (
                "REXCVAR_DECLARE(double, native_render_output_scale);\n",
                """REXCVAR_DECLARE(double, native_render_output_scale);

// Host AOT codegen also links command_processor.cpp, not wolverine_app.mm.
// Define the shared setting here, once, in the SDK common Vulkan object.
REXCVAR_DEFINE_DOUBLE(xowue2ios_guest_fps_cap, 0.0, "XOWUE2iOS",
                      "Maximum guest frame production rate; 0 disables the cap")
    .range(0.0, 120.0)
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

namespace {
void PaceXowue2iOSGuestFrame() {
  using Clock = std::chrono::steady_clock;
  static thread_local Clock::time_point next_frame{};
  const double cap = REXCVAR_GET(xowue2ios_guest_fps_cap);
  if (cap < 1.0) {
    next_frame = {};
    return;
  }
  const auto period = std::chrono::duration_cast<Clock::duration>(
      std::chrono::duration<double>(1.0 / cap));
  if (period <= Clock::duration::zero()) {
    return;
  }
  const auto now = Clock::now();
  if (next_frame.time_since_epoch().count() == 0) {
    next_frame = now;
    return;
  }
  auto target = next_frame + period;
  if (target > now) {
    std::this_thread::sleep_until(target);
  } else {
    target = now;
  }
  next_frame = target;
}
}  // namespace
""",
                "void PaceXowue2iOSGuestFrame()",
            ),
            (
                """void VulkanCommandProcessor::IssueSwap(uint32_t frontbuffer_ptr, uint32_t frontbuffer_width,
                                       uint32_t frontbuffer_height) {
  SCOPE_profile_cpu_f("gpu");""",
                """void VulkanCommandProcessor::IssueSwap(uint32_t frontbuffer_ptr, uint32_t frontbuffer_width,
                                       uint32_t frontbuffer_height) {
  PaceXowue2iOSGuestFrame();
  SCOPE_profile_cpu_f("gpu");""",
                "  PaceXowue2iOSGuestFrame();",
            ),
        ],
    )

    # Adjacent-draw bindings, transient descriptor reuse and inert-draw
    # elimination use explicit shader/texture/depth/stencil/occlusion guards.
    # All can be disabled in Wolverine Settings without another build.
    edit(
        sdk,
        "src/graphics/vulkan/command_processor.cpp",
        [
            (
                'REXCVAR_DEFINE_BOOL(vulkan_reuse_transient_texture_descriptors, false, "GPU/Vulkan",',
                'REXCVAR_DEFINE_BOOL(vulkan_reuse_transient_texture_descriptors, true, "GPU/Vulkan",',
                'REXCVAR_DEFINE_BOOL(vulkan_reuse_transient_texture_descriptors, true,',
            ),
            (
                'REXCVAR_DEFINE_BOOL(vulkan_reuse_unchanged_draw_bindings, false, "GPU/Vulkan",',
                'REXCVAR_DEFINE_BOOL(vulkan_reuse_unchanged_draw_bindings, true, "GPU/Vulkan",',
                'REXCVAR_DEFINE_BOOL(vulkan_reuse_unchanged_draw_bindings, true,',
            ),
            (
                'REXCVAR_DEFINE_BOOL(vulkan_skip_inert_no_pixel_draws, false, "GPU/Vulkan",',
                'REXCVAR_DEFINE_BOOL(vulkan_skip_inert_no_pixel_draws, true, "GPU/Vulkan",',
                'REXCVAR_DEFINE_BOOL(vulkan_skip_inert_no_pixel_draws, true,',
            ),
        ],
    )

    edit(
        sdk,
        "src/ui/overlay/simple_settings_overlay.cpp",
        [
            (
                'constexpr const char* kApplyActionName = "Apply & Quit";',
                'constexpr const char* kApplyActionName = "APLICAR E ENCERRAR";',
                'kApplyActionName = "APLICAR E ENCERRAR"',
            ),
            (
                """bool HasCvar(std::string_view name) {
  return rex::cvar::GetFlagInfo(name) != nullptr;
}""",
                """bool HasCvar(std::string_view name) {
  if (rex::cvar::GetFlagInfo("xowue2ios_guest_fps_cap") != nullptr &&
      name.size() >= 7 && name.substr(0, 7) == "skate3_") {
    return false;
  }
  return rex::cvar::GetFlagInfo(name) != nullptr;
}""",
                'name.substr(0, 7) == "skate3_"',
            ),
            (
                '"720p (1x)"',
                '"720p nativo"',
                '"720p nativo"',
            ),
            (
                'constexpr std::array<double, 11> kFrameCapRates = {24.0,  30.0,  40.0, 45.0,  50.0, 60.0,\n                                                   90.0,  120.0, 144.0, 165.0, 240.0};\nconstexpr std::array<const char*, 12> kFrameCapLabels = {\n    "Unlimited", "24 FPS",  "30 FPS",  "40 FPS",  "45 FPS",  "50 FPS",\n    "60 FPS",    "90 FPS",  "120 FPS", "144 FPS", "165 FPS", "240 FPS"};',
                'constexpr std::array<double, 2> kFrameCapRates = {30.0, 60.0};\nconstexpr std::array<const char*, 3> kFrameCapLabels = {\n    "Sem limite", "30 FPS", "60 FPS"};',
                'kFrameCapRates = {30.0, 60.0}',
            ),
            (
                'constexpr std::array<std::string_view, 52> kOptionalSimpleSettingsCvars = {',
                'constexpr std::array<std::string_view, 53> kOptionalSimpleSettingsCvars = {',
                'constexpr std::array<std::string_view, 53> kOptionalSimpleSettingsCvars = {',
            ),
            (
                '    "audio_device_sample_frames",\n    "user_language"};',
                '    "audio_device_sample_frames",\n    "user_language",\n    "xowue2ios_guest_fps_cap"};',
                '"xowue2ios_guest_fps_cap"};',
            ),
            (
                'constexpr std::array<const char*, 5> kTouchOpacityLabels = {\n    "Invisible", "Faint", "Normal", "Clear", "Solid"};',
                'constexpr std::array<const char*, 5> kTouchOpacityLabels = {\n    "Invisível", "Discreto", "Normal", "Nítido", "Sólido"};',
                '"Invisível"',
            ),
            (
                'constexpr std::array<const char*, 5> kTouchStickLabels = {"Small", "Normal", "Large",\n                                                          "Larger", "Huge"};',
                'constexpr std::array<const char*, 5> kTouchStickLabels = {"Pequeno", "Normal", "Grande",\n                                                          "Maior", "Máximo"};',
                '"Pequeno"',
            ),
            (
                '''constexpr std::array<CategoryInfo, 6> kCategories = {{
    {"Video", "Display, resolution, framerate and renderer quality settings."},
    {"Performance", "Live frame timings and the settings that move them most."},
    {"Controls", "Controller, mouse and keyboard input settings."},
    {"Audio", "Sound output settings."},
    {"Profile", "Local player profile and sign-in."},
    {"System", "Game language, pending changes and closing the settings."},
}};''',
                '''constexpr std::array<CategoryInfo, 6> kCategories = {{
    {"Vídeo", "Resolução, taxa de quadros e opções de imagem."},
    {"Desempenho", "Leituras e ajustes de desempenho da sessão."},
    {"Controles", "Controles táteis e mapeamento do gamepad."},
    {"Áudio", "Saída e comportamento do áudio."},
    {"Perfil", "Perfil local do jogador."},
    {"Sistema", "Idioma, aplicação de ajustes e encerramento do jogo."},
}};''',
                '{"Vídeo", "Resolução, taxa de quadros',
            ),
            (
                '''bool UseGuestFrameCap() {
  return HasCvar("skate3_guest_fps_cap") && HasCvar("skate3_native_render") &&
         rex::cvar::Query<bool>("skate3_native_render");
}''',
                '''std::string_view GuestFrameCapCvarName() {
  return HasCvar("xowue2ios_guest_fps_cap") ? "xowue2ios_guest_fps_cap"
                                             : "skate3_guest_fps_cap";
}

bool UseGuestFrameCap() {
  if (HasCvar("xowue2ios_guest_fps_cap")) {
    return true;
  }
  return HasCvar("skate3_guest_fps_cap") && HasCvar("skate3_native_render") &&
         rex::cvar::Query<bool>("skate3_native_render");
}''',
                "std::string_view GuestFrameCapCvarName()",
            ),
            (
                'rex::cvar::Query<double>("skate3_guest_fps_cap")',
                'rex::cvar::Query<double>(GuestFrameCapCvarName())',
                'rex::cvar::Query<double>(GuestFrameCapCvarName())',
            ),
            (
                'rex::cvar::SetFlagByName("skate3_guest_fps_cap", std::to_string(cap_fps));',
                'rex::cvar::SetFlagByName(GuestFrameCapCvarName(), std::to_string(cap_fps));',
                'SetFlagByName(GuestFrameCapCvarName(), std::to_string(cap_fps))',
            ),
            (
                'CvarDefaultDouble("skate3_guest_fps_cap", 0.0)',
                'CvarDefaultDouble(GuestFrameCapCvarName(), 0.0)',
                'CvarDefaultDouble(GuestFrameCapCvarName(), 0.0)',
            ),
            (
                '''    row.label = "Render Scale";
    row.desc =
        "Internal 3D render resolution, as a multiple of the game's native 720p. "
        "The image is always displayed at your monitor's native resolution - "
        "higher settings supersample down to it.";''',
                '''    row.label = "Escala de resolução";
    row.desc =
        "Resolução interna do jogo. 1x usa 720p nativo; 2x e 3x aumentam "
        "o custo gráfico e podem reduzir o desempenho.";''',
                'row.label = "Escala de resolução"',
            ),
            (
                '''    row.label = "Framerate Cap";
    row.desc =
        "Limit how fast the game runs. A steady cap slightly below your display's "
        "refresh rate gives the smoothest pacing on variable-refresh displays; "
        "Auto tracks the current display and does exactly that. Frames above the "
        "refresh rate cannot be shown and only make steady motion judder. A cap "
        "below your refresh rate is applied at the next launch, because the game "
        "is told the matching refresh rate once at startup."
#if REX_PLATFORM_IOS
        " Applied with Apply & Quit.";
#else
        " Applied with Apply & Restart.";
#endif''',
                '''    row.label = "Limite de FPS";
    row.desc =
        "Limita a produção de quadros do jogo. Use 30 FPS para reduzir consumo "
        "ou 60 FPS para movimento mais fluido. O ajuste do XOWUE2iOS entra em "
        "vigor imediatamente; se o processamento não acompanhar, o limite não "
        "promete atingir essa taxa.";''',
                'row.label = "Limite de FPS"',
            ),
            (
                '''    row.index = &frame_cap_index_;
    row.reset = [this] {
      if (FrameCapHasAuto() &&''',
                '''    row.index = &frame_cap_index_;
    row.on_enum_change = [this](int value) {
      value = std::clamp(value, 0, FrameCapUnlimitedIndex());
      const int base = FrameCapRateBaseIndex();
      if (FrameCapHasAuto()) {
        SetBoolCvar("skate3_guest_fps_cap_auto", value == 0);
        if (value == 0) {
          SaveSimpleSettingsConfig(config_path_);
          return;
        }
      }
      const double cap = value >= base && value < FrameCapUnlimitedIndex()
                             ? kFrameCapRates[value - base]
                             : 0.0;
      rex::cvar::SetFlagByName(GuestFrameCapCvarName(), std::to_string(cap));
      SaveSimpleSettingsConfig(config_path_);
    };
    row.reset = [this] {
      if (FrameCapHasAuto() &&''',
                'row.on_enum_change = [this](int value)',
            ),
            (
                '''    row.label = "Control Opacity";
    row.desc =
        "How visible the on-screen controls are. They are deliberately faint - "
        "they sit over the game the whole time - but that can be too faint "
        "against bright ground on some screens. Applies immediately.";''',
                '''    row.label = "Opacidade do HUD tátil";
    row.desc =
        "Ajusta a visibilidade dos controles sobre a imagem do jogo. "
        "A alteração é imediata.";''',
                'row.label = "Opacidade do HUD tátil"',
            ),
            (
                'row.label = "Move the On-screen Controls";',
                'row.label = "Ajustar HUD tátil";',
                'row.label = "Ajustar HUD tátil"',
            ),
            (
                '''    row.desc =
        "Closes this menu and lets you drag each control where you want it. "
        "Tap a control to select it, then use Smaller and Bigger. Press Done "
        "when you are finished, or tap the gear; the arrangement is remembered.";''',
                '''    row.desc =
        "Arraste cada botão para reposicioná-lo. Toque em um controle e use "
        "− ou + para redimensionar. Toque em Concluído ou no botão de ajustes; "
        "o layout fica salvo.";''',
                'Arraste cada botão para reposicioná-lo.',
            ),
            (
                '''    row.label = "Reset Control Positions";
    row.desc = "Put every on-screen control back where it started.";''',
                '''    row.label = "Restaurar HUD";
    row.desc = "Volta os controles táteis para a posição original.";''',
                'row.label = "Restaurar HUD"',
            ),
            (
                '"Close Game"',
                '"Encerrar jogo"',
                '"Encerrar jogo"',
            ),
            (
                '"Quit Skate 3. Unsaved game progress is lost."',
                '"Encerrar o jogo e sair do aplicativo. O progresso não salvo será perdido."',
                '"Encerrar o jogo e sair do aplicativo. O progresso não salvo será perdido."',
            ),
            (
                '"Quit to the desktop. Unsaved game progress is lost."',
                '"Encerrar o jogo e sair do aplicativo. O progresso não salvo será perdido."',
                '"Encerrar o jogo e sair do aplicativo. O progresso não salvo será perdido."',
            ),
            (
                'row.label = "GPU Wait";',
                'row.label = "Espera de GPU";',
                'row.label = "Espera de GPU"',
            ),
            (
                """        row.desc =
            "How much of each frame the emulator spent waiting on the "
            "graphics card. Close to the frame time means the GPU is the "
            "limit and the quality settings below will buy frames; close to "
            "zero means the emulation itself is the limit and they will not.";""",
                """        row.desc =
            "Tempo que a thread do jogo recompilado espera pela GPU. Se a "
            "espera dominar o quadro, a GPU limita o desempenho; se for baixa, "
            "o custo da recompilação AOT ou da apresentação limita os quadros.";""",
                "Tempo que a thread do jogo recompilado espera pela GPU.",
            ),
            (
                '"Emulates a controller from mouse and keyboard input."',
                '"Converte entradas de mouse e teclado em comandos do controle."',
                '"Converte entradas de mouse e teclado em comandos do controle."',
            ),
            (
                '"Emulation (CPU)"',
                '"CPU (recompilação AOT)"',
                '"CPU (recompilação AOT)"',
            ),
        ],
    )

    edit(
        sdk,
        "src/input/touch/touch_input_driver.cpp",
        [
            (
                "  float down_x = 0.0f, down_y = 0.0f;\n};",
                "  float down_x = 0.0f, down_y = 0.0f;\n"
                "  // Touch coordinates are normalized to their SDL window.\n"
                "  float aspect = 0.0f;\n};",
                "float aspect = 0.0f;",
            ),
            (
                "Finger g_fingers[kMaxFingers];\n",
                "Finger g_fingers[kMaxFingers];\n"
                "// A quick finger tap can begin and end between guest input polls.\n"
                "// Keep each discrete button pressed until the next guest sample.\n"
                "std::array<uint8_t, size_t(TouchControlId::kCount)> g_tap_latches{};\n",
                "g_tap_latches{};",
            ),
            (
                """float WindowAspect() {
  // The layout only needs a ratio, and every iOS window here is the display.
  int w = 0, h = 0;
  if (const SDL_DisplayID display = SDL_GetPrimaryDisplay()) {
    if (const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(display)) {
      w = mode->w;
      h = mode->h;
    }
  }
  return (w > 0 && h > 0) ? float(w) / float(h) : 16.0f / 9.0f;
}""",
                """float WindowAspect(uint32_t window_id = 0) {
  // The physical display can remain portrait after UIKit rotates the game
  // window. SDL finger coordinates are normalized to the event's window, so
  // use that window's current size for hit tests and stick deflection.
  SDL_Window* window = window_id != 0 ? SDL_GetWindowFromID(window_id) : nullptr;
  if (window == nullptr) {
    window = SDL_GetKeyboardFocus();
  }
  int w = 0, h = 0;
  if (window != nullptr && SDL_GetWindowSize(window, &w, &h) && w > 0 && h > 0) {
    return float(w) / float(h);
  }

  // Fallback for setup and teardown, when SDL has not published a focused
  // window yet. This is not used for normal gameplay touch events.
  if (const SDL_DisplayID display = SDL_GetPrimaryDisplay()) {
    if (const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(display)) {
      w = mode->w;
      h = mode->h;
    }
  }
  return (w > 0 && h > 0) ? float(w) / float(h) : 16.0f / 9.0f;
}""",
                "float WindowAspect(uint32_t window_id",
            ),
            (
                "bool HandleFingerEvent(const SDL_Event& e) {\n"
                "  const float aspect = WindowAspect();",
                "bool HandleFingerEvent(const SDL_Event& e) {\n"
                "  const float aspect = WindowAspect(e.tfinger.windowID);",
                "WindowAspect(e.tfinger.windowID)",
            ),
            (
                "          f.x = e.tfinger.x;\n"
                "          f.y = e.tfinger.y;\n"
                "          f.control = ControlAt(f.x, f.y, aspect);",
                "          f.x = e.tfinger.x;\n"
                "          f.y = e.tfinger.y;\n"
                "          f.down_x = f.x;\n"
                "          f.down_y = f.y;\n"
                "          f.aspect = aspect;\n"
                "          f.control = ControlAt(f.x, f.y, aspect);",
                "          f.aspect = aspect;",
            ),
            (
                """            fire_menu = e.type == SDL_EVENT_FINGER_UP && f.control >= 0 &&
                        IsMenuControl(f.control) &&
                        ControlAt(f.x, f.y, aspect) == f.control;
            f = {};""",
                """            fire_menu = e.type == SDL_EVENT_FINGER_UP && f.control >= 0 &&
                        IsMenuControl(f.control) &&
                        ControlAt(f.x, f.y, f.aspect) == f.control;
            if (e.type == SDL_EVENT_FINGER_UP && f.control >= 0 &&
                !IsMenuControl(f.control)) {
              size_t count = 0;
              const TouchControl* layout = TouchLayout(&count);
              if (size_t(f.control) < count && !layout[f.control].is_stick) {
                g_tap_latches[size_t(layout[f.control].id)] = 2;
              }
            }
            f = {};""",
                "g_tap_latches[size_t(layout[f.control].id)] = 2;",
            ),
            (
                "TouchVisualState Sample() {",
                "TouchVisualState Sample(bool consume_tap_latches = false) {",
                "Sample(bool consume_tap_latches = false)",
            ),
            (
                "  const float aspect = WindowAspect();\n"
                "  size_t layout_count = 0;\n"
                "  const TouchControl* layout = TouchLayout(&layout_count);\n"
                "  std::lock_guard<std::mutex> lock(g_mutex);\n"
                "  for (const Finger& f : g_fingers) {",
                "  size_t layout_count = 0;\n"
                "  const TouchControl* layout = TouchLayout(&layout_count);\n"
                "  std::lock_guard<std::mutex> lock(g_mutex);\n"
                "  for (size_t i = 0; i < g_tap_latches.size(); ++i) {\n"
                "    if (g_tap_latches[i]) {\n"
                "      out.pressed[i] = true;\n"
                "      if (consume_tap_latches) --g_tap_latches[i];\n"
                "    }\n"
                "  }\n"
                "  for (const Finger& f : g_fingers) {",
                "if (consume_tap_latches) --g_tap_latches[i];",
            ),
            (
                "    float dx = (f.x - c.centre_x) * aspect / travel;",
                "    const float aspect = f.aspect > 0.0f ? f.aspect : WindowAspect();\n"
                "    float dx = (f.x - f.down_x) * aspect / travel;",
                "f.aspect > 0.0f ? f.aspect : WindowAspect()",
            ),
            (
                "    float dy = -(f.y - c.centre_y) / travel;",
                "    float dy = -(f.y - f.down_y) / travel;",
                "f.y - f.down_y",
            ),
            (
                "  const TouchVisualState s = Sample();",
                "  const TouchVisualState s = Sample(true);",
                "Sample(true);",
            ),
            (
                "  out_state->gamepad.buttons = buttons;",
                """  out_state->gamepad.buttons = buttons;
  // Report the first standalone touch button that actually reaches guest
  // XInput, not just the visual on-screen HUD. This is independent of USB.
  static std::atomic<bool> s_touch_input_logged{false};
  if (buttons && !s_touch_input_logged.exchange(true)) {
    REXLOG_INFO("touch: first guest XInput buttons={:04X}", buttons);
  }""",
                "touch: first guest XInput buttons",
            ),
            (
                "    for (Finger& f : g_fingers) {\n"
                "      f = {};\n"
                "    }\n"
                "  }\n"
                "  g_held_control.store(uint32_t(TouchControlId::kCount));",
                "    for (Finger& f : g_fingers) {\n"
                "      f = {};\n"
                "    }\n"
                "    g_tap_latches.fill(false);\n"
                "  }\n"
                "  g_held_control.store(uint32_t(TouchControlId::kCount));",
                "    g_tap_latches.fill(false);\n"
                "  }\n"
                "  g_held_control.store(uint32_t(TouchControlId::kCount));",
            ),
            (
                "    std::lock_guard<std::mutex> lock(g_mutex);\n"
                "    for (Finger& f : g_fingers) {\n"
                "      f = {};\n"
                "    }\n"
                "  }\n"
                "}\n\n"
                "TouchInputDriver::TouchInputDriver",
                "    std::lock_guard<std::mutex> lock(g_mutex);\n"
                "    for (Finger& f : g_fingers) {\n"
                "      f = {};\n"
                "    }\n"
                "    g_tap_latches.fill(false);\n"
                "  }\n"
                "}\n\n"
                "TouchInputDriver::TouchInputDriver",
                "    g_tap_latches.fill(false);\n"
                "  }\n"
                "}\n\n"
                "TouchInputDriver::TouchInputDriver",
            ),
        ],
    )
    # The default simple-settings serializer does not persist arbitrary CVars:
    # store both guest video dimensions and the reversible Vulkan A/B switches.
    # Without this whitelist the menu appeared to work but reverted on launch.
    edit(
        sdk,
        "src/ui/overlay/simple_settings_overlay.cpp",
        [
            (
                '    "xowue2ios_guest_fps_cap"};',
                '    "xowue2ios_guest_fps_cap",\n'
                '    "video_mode_width",\n'
                '    "video_mode_height",\n'
                '    "vulkan_reuse_transient_texture_descriptors",\n'
                '    "vulkan_reuse_unchanged_draw_bindings",\n'
                '    "vulkan_skip_inert_no_pixel_draws"};',
                '"vulkan_skip_inert_no_pixel_draws"};',
            ),
        ],
    )
    edit(sdk, "src/ui/overlay/simple_settings_overlay.cpp", [(
        '    "vulkan_skip_inert_no_pixel_draws"};',
        '    "present_effect",\n    "vulkan_skip_inert_no_pixel_draws"};',
        '    "present_effect",\n    "vulkan_skip_inert_no_pixel_draws"};',
    )])
    # Recompute exact list size, including the spatial upscaler.
    repair_simple_settings_array(sdk)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"patch_wolverine_sdk: {exc}", file=sys.stderr)
        raise SystemExit(1)
