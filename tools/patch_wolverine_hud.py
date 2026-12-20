"""Touch layout v6. Apply after touch FIFO migration to clean and cached SDKs."""
from pathlib import Path


def apply(root: Path):
    h = root / 'include/rex/input/touch_input_driver.h'
    d = root / 'src/input/touch/touch_input_driver.cpp'

    def edit(file, anchor, new):
        source = file.read_text()
        if source.count(new) == 1:
            return
        if source.count(anchor) != 1:
            raise RuntimeError(f"Unexpected HUD anchor in {file}: {anchor[:80]}")
        file.write_text(source.replace(anchor, new))

    def after(file, anchor, more):
        edit(file, anchor, anchor + more)

    edit(h, '  kMenu,\n  kCount,', '  kMenu,\n  kL3,\n  kR3,\n  kCount,')
    after(h, 'TouchControlId TouchLayoutSelectedControl();', '''
bool LoganHidden(TouchControlId id);
void LoganHide(TouchControlId id, bool hidden);
void LoganSelectNext();
void LoganRestoreSaved();
inline bool LoganShoulder(TouchControlId id) {
  return id == TouchControlId::kLeftShoulder || id == TouchControlId::kRightShoulder ||
         id == TouchControlId::kLeftTrigger || id == TouchControlId::kRightTrigger;
}
constexpr float kLoganShoulderWidth = 1.87f;
constexpr float kLoganShoulderHeight = 0.88f;''')
    after(d, '     TouchGlyph::kMenu},', '''
    {TouchControlId::kL3, .205f, .602f, .044f, "L3", false},
    {TouchControlId::kR3, .786f, .656f, .044f, "R3", false},''')
    after(d, '    case TouchControlId::kMenu: return "menu";', '''
    case TouchControlId::kL3: return "l3";
    case TouchControlId::kR3: return "r3";''')
    after(d, '  set(TouchControlId::kBack, 0x0020);', '''
  set(TouchControlId::kL3, 0x0040);
  set(TouchControlId::kR3, 0x0080);''')
    after(d, 'std::atomic<bool> g_layout_dirty{true};', '''
std::atomic<uint32_t> logan_hidden{0};
static_assert(size_t(TouchControlId::kCount) < 32);''')
    after(d, 'void LoadTouchLayoutLocked() {', '\n  logan_hidden.store(0);')
    edit(d, '    if (SDL_sscanf(line.c_str(), "%31s = %f %f %f", key, &cx, &cy, &r) != 4) {',
         '''    int hidden = 0;
    if (SDL_sscanf(line.c_str(), "%31s = %f %f %f %d", key, &cx, &cy, &r, &hidden) < 4 ||
        !std::isfinite(cx) || !std::isfinite(cy) || !std::isfinite(r)) {''')
    after(d, '      g_placements[i] = {true, true, cx, cy, r};',
          '\n      LoganHide(TouchControlId(i), hidden != 0);')
    edit(d, '# Skate 3 on-screen control layout.', '# Wolverine HUD v6')
    edit(d, '<centre y> <radius>', '<centre y> <radius> <hidden>')
    edit(d, '"%s = %.4f %.4f %.4f\\n",', '"%s = %.6f %.6f %.6f %d\\n",')
    edit(d, 'ControlKey(TouchControlId(i)), p.centre_x, p.centre_y, p.radius);',
         'ControlKey(TouchControlId(i)), p.centre_x, p.centre_y, p.radius, int(LoganHidden(TouchControlId(i))));')
    after(d, 'void ResetTouchLayout() {', '\n  logan_hidden.store(0);')
    after(d, 'bool TouchLayoutEditing() { return g_layout_editing.load(std::memory_order_relaxed); }', '''
bool LoganHidden(TouchControlId id) {
  return id < TouchControlId::kCount && (logan_hidden.load() & (1u << uint32_t(id)));
}
void LoganHide(TouchControlId id, bool hide) {
  if (id >= TouchControlId::kCount || id == TouchControlId::kMenu) return;
  const auto bit = 1u << uint32_t(id);
  if (hide) logan_hidden.fetch_or(bit);
  else logan_hidden.fetch_and(~bit);
}
void LoganSelectNext() {
  const uint32_t id = g_selected_control.load();
  g_selected_control.store(id >= uint32_t(TouchControlId::kCount) ? 0 :
                           (id + 1) % uint32_t(TouchControlId::kCount));
}
void LoganRestoreSaved() {
  std::lock_guard<std::mutex> lock(g_layout_mutex);
  LoadTouchLayoutLocked();
  g_layout_dirty.store(true);
}''')
    # Never let invisible buttons steal taps. Keep the gear accessible.
    edit(d, '    const float r = c.radius * (c.is_stick ? 1.15f : 1.0f);',
         '''    const bool editing = TouchLayoutEditing();
    if (!editing && c.id != TouchControlId::kMenu &&
        (LoganHidden(c.id) || !REXCVAR_GET(touch_controls))) continue;
    const float r = c.radius * (c.is_stick ? 1.09f : 1.0f);''')
    edit(d, '    if (d2 <= r * r && (best < 0 || d2 < best_d2)) {',
         '''    const bool pad = c.id >= TouchControlId::kDPadUp && c.id <= TouchControlId::kDPadRight;
    const bool hit = LoganShoulder(c.id)
        ? std::abs(dx) <= kLoganShoulderWidth * r && std::abs(dy) <= kLoganShoulderHeight * r
        : pad ? std::max(std::abs(dx), std::abs(dy)) <= r : d2 <= r * r;
    if (hit && (c.id == TouchControlId::kMenu && !editing)) return int(i);
    if (hit && editing && c.id == TouchLayoutSelectedControl()) return int(i);
    if (hit && (best < 0 || d2 < best_d2)) {''')
    # Tapping the gear selects it in the editor. Do not fire gameplay callbacks.
    source = d.read_text()
    if 'Logan editor release' not in source:
        start = source.index('      // Tapping the gear leaves the editor')
        end = source.index('      return true;', source.index('      if (fire_menu)', start))
        source = source[:start] + """      // Logan editor release. Only the toolbar exits edit mode.
      for (Finger& f : g_fingers) {
        if (f.down && f.id == e.tfinger.fingerID) {
          f = {};
          break;
        }
      }
      g_held_control.store(uint32_t(TouchControlId::kCount));
""" + source[end:]
        d.write_text(source.replace("constexpr float kTapRadius = 0.02f;", ""))

    # Use the original grab offset for the whole gesture. The grid is visual.
    # Clamp only the centre to screen bounds, at the same point for move/up/load.
    edit(d, '''  cx = std::clamp(cx, 0.02f, 0.98f);
  cy = std::clamp(cy, 0.04f, 0.96f);''', '''  cx = std::clamp(cx, 0.0f, 1.0f);
  cy = std::clamp(cy, 0.0f, 1.0f);''')
    after(d, 'struct Finger {', '\n  float grab_x = 0.0f, grab_y = 0.0f;')
    after(d, '        f.control = control;', '''
        if (control >= 0) {
          const auto c = TouchLayout(nullptr)[control];
          f.grab_x = c.centre_x - f.x;
          f.grab_y = c.centre_y - f.y;
        }''')
    edit(d, '''      SetTouchControlPlacement(c.id, c.centre_x + (moved->x - prev_x),
                               c.centre_y + (moved->y - prev_y), c.radius);''',
         '''      SetTouchControlPlacement(c.id, moved->x + moved->grab_x,
                               moved->y + moved->grab_y, c.radius);''')
    edit(d, '''      // Logan editor release. Only the toolbar exits edit mode.
      for (Finger& f : g_fingers) {
        if (f.down && f.id == e.tfinger.fingerID) {
          f = {};
          break;
        }
      }
      g_held_control.store(uint32_t(TouchControlId::kCount));''',
         '''      // Logan editor release. Only the toolbar exits edit mode.
      for (Finger& f : g_fingers) {
        if (!f.down || f.id != e.tfinger.fingerID) continue;
        if (f.control >= 0) {
          const auto c = TouchLayout(nullptr)[f.control];
          bool resizing = false;
          for (Finger& peer : g_fingers) {
            if (&peer == &f || !peer.down || peer.control != f.control) continue;
            // Resume dragging from the current centre after a pinch.
            peer.grab_x = c.centre_x - peer.x;
            peer.grab_y = c.centre_y - peer.y;
            resizing = true;
          }
          if (!resizing && e.type == SDL_EVENT_FINGER_UP &&
              std::isfinite(e.tfinger.x) && std::isfinite(e.tfinger.y)) {
            SetTouchControlPlacement(c.id, e.tfinger.x + f.grab_x,
                                     e.tfinger.y + f.grab_y, c.radius);
          }
        }
        f = {};
        break;
      }
      auto held = TouchControlId::kCount;
      for (const Finger& f : g_fingers) {
        if (f.down && f.control >= 0) held = TouchLayout(nullptr)[f.control].id;
      }
      g_held_control.store(uint32_t(held));''')
