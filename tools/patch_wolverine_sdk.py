#!/usr/bin/env python3
"""Apply XOWUE2iOS runtime, performance, and settings patches to pinned ReXGlue."""
from pathlib import Path
import argparse
import subprocess
import sys

EXPECTED_SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"


def replace_all(path: Path, source: str, old: str, new: str, marker: str) -> str:
    if old not in source:
        if marker in source:
            return source
        raise RuntimeError(f"{path}: patch anchor missing: {old[:100]!r}")
    return source.replace(old, new)


def edit(sdk: Path, relative: str, operations: list[tuple[str, str, str]]) -> None:
    path = sdk / relative
    source = path.read_text(encoding="utf-8")
    original = source
    for old, new, marker in operations:
        source = replace_all(path, source, old, new, marker)
    if source != original:
        path.write_text(source, encoding="utf-8")
        print(f"Patched {relative}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", required=True, type=Path)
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

    edit(
        sdk,
        "src/graphics/vulkan/command_processor.cpp",
        [
            ("#include <string_view>\n", "#include <string_view>\n#include <thread>\n",
             "#include <thread>"),
            (
                "REXCVAR_DECLARE(double, native_render_output_scale);\n",
                """REXCVAR_DECLARE(double, native_render_output_scale);
REXCVAR_DECLARE(double, xowue2ios_guest_fps_cap);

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
                'kOptionalSimpleSettingsCvars = {',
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
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"patch_wolverine_sdk: {exc}", file=sys.stderr)
        raise SystemExit(1)
