// Included inside the application's UI namespace. Coordinates are normalized,
// with control size measured on the short edge just like the SDL input driver.
namespace pad = rex::input::touch;
using PadId = pad::TouchControlId;

void FitTouchLayoutToGameViewport(ImVec2 screen, bool save = true, bool alignment_only = false) {
  const float aspect = std::max(screen.x, screen.y) / std::max(1.f, std::min(screen.x, screen.y));
  const float unit = 1.f / std::max(1.32f, aspect);
  const float side = std::max(.112f, .255f * unit);
  // Snapshot before writing any placements. Realign only resets centres.
  std::array<float, size_t(PadId::kCount)> radii{};
  if (alignment_only) {
    size_t count = 0;
    const auto* layout = pad::TouchLayout(&count);
    for (size_t i=0; i<count; ++i) radii[size_t(layout[i].id)] = layout[i].radius;
  }
  auto at = [&](PadId id, float x, float y, float r) {
    if (alignment_only) r = radii[size_t(id)];
    else pad::LoganHide(id, false);
    pad::SetTouchControlPlacement(id,x,y,r);
  };
  at(PadId::kLeftTrigger,side,.085f,.055f);
  at(PadId::kLeftShoulder,side,.207f,.055f);
  at(PadId::kRightTrigger,1-side,.085f,.055f);
  at(PadId::kRightShoulder,1-side,.207f,.055f);
  at(PadId::kLeftStick,side,.462f,.145f);
  at(PadId::kL3,side+.177f*unit,.612f,.046f);
  const float d = side+.079f*unit;
  at(PadId::kDPadUp,d,.711f,.048f);
  at(PadId::kDPadDown,d,.899f,.048f);
  at(PadId::kDPadLeft,d-.094f*unit,.805f,.048f);
  at(PadId::kDPadRight,d+.094f*unit,.805f,.048f);
  const float x=1-side-.043f*unit;
  at(PadId::kY,x,.335f,.061f);
  at(PadId::kA,x,.607f,.061f);
  at(PadId::kX,x-.146f*unit,.471f,.061f);
  at(PadId::kB,x+.146f*unit,.471f,.061f);
  at(PadId::kRightStick,1-side-.088f*unit,.821f,.139f);
  at(PadId::kR3,1-side-.273f*unit,.672f,.046f);
  at(PadId::kBack,.5f-.126f*unit,.886f,.049f);
  at(PadId::kStart,.5f+.126f*unit,.886f,.049f);
  at(PadId::kMenu,.5f,.886f,.048f);
  if (save) pad::SaveTouchLayout();
}

class WolverineTouchHudDialog final : public rex::ui::ImGuiDialog {
 public:
  WolverineTouchHudDialog(rex::ui::ImGuiDrawer* drawer, bool fit,
                          std::function<bool()> settings_visible)
    : ImGuiDialog(drawer), fit_(fit), settings_visible_(std::move(settings_visible)) {}

  // Fresh guest frames already schedule a paint. Don't re-run the upscaler
  // for a static pad between them. The editor still needs its own refresh.
  bool WantsContinuousRepaint() const override { return pad::TouchLayoutEditing(); }

 protected:
  void OnDraw(ImGuiIO& io) override {
    const auto s = io.DisplaySize;
    if (s.y <= 0 || s.x <= s.y || settings_visible_()) return;
    if (fit_) {
      FitTouchLayoutToGameViewport(s);
      fit_ = false;
    }
    const auto state = pad::GetTouchVisualState();
    const bool editing = pad::TouchLayoutEditing();
    const auto selected = pad::TouchLayoutSelectedControl();
    const float u = WolverineUiScale(s);
    auto* draw = ImGui::GetForegroundDrawList();
    auto* font = imgui_drawer()->ui_font_semibold();
    auto text = [&](ImVec2 p, float size, ImU32 ink, const char* str) {
      const auto b=font->CalcTextSizeA(size,FLT_MAX,0,str);
      draw->AddText(font,size,{p.x-b.x*.5f,p.y-b.y*.5f},ink,str);
    };
    const float step = s.y / 22.f;
    if (editing) {
      draw->AddRectFilled({0,0},s,IM_COL32(9,15,22,255));
      if (grid_) {
        for(float x=s.x*.5f; x<s.x; x+=step) {
          draw->AddLine({x,0},{x,s.y},IM_COL32(195,216,237,30),u*.55f);
          draw->AddLine({s.x-x,0},{s.x-x,s.y},IM_COL32(195,216,237,30),u*.55f);
        }
        for(float y=step;y<s.y;y+=step)
          draw->AddLine({0,y},{s.x,y},IM_COL32(195,216,237,30),u*.55f);
      }
    } else if (REXCVAR_GET(xowue2ios_simple_fps) && !rex::cvar::Query<bool>("show_fps_counter")) {
      const int fps = xowue2ios_display_fps();
      char label[24] = "-- FPS";
      if (fps >= 0) std::snprintf(label,sizeof(label),"%d FPS",fps);
      const ImVec2 p(s.x*.5f,22*u);
      draw->AddRectFilled({p.x-33*u,p.y-12*u},{p.x+33*u,p.y+12*u},IM_COL32(5,11,17,180),12*u);
      text(p,13*u,IM_COL32(250,252,255,255),label);
    }
    size_t n = 0;
    const auto* layout = pad::TouchLayout(&n);
    const float alpha = editing ? 1.f : std::clamp(float(REXCVAR_GET(touch_opacity)),0.f,1.5f);
    const bool gear_only = !editing && (!state.active || !REXCVAR_GET(touch_controls) || alpha == 0);
    const char* name = "Selecionar";
    const auto held = pad::TouchLayoutHeldControl();
    for (size_t i=0;i<n;++i) {
      const auto c = layout[i];
      const auto id = c.id;
      const bool gear = id == PadId::kMenu;
      const bool hidden = pad::LoganHidden(id);
      if ((!editing && hidden) || (gear_only && !gear)) continue;
      const bool focus = editing && id == selected;
      const bool hit = !editing && state.active && state.pressed[size_t(id)];
      const bool shoulder = pad::LoganShoulder(id);
      const bool dpad = id >= PadId::kDPadUp && id <= PadId::kDPadRight;
      const float r = c.radius * s.y;
      const float rx = shoulder ? pad::kLoganShoulderWidth*r : r;
      const float ry = shoulder ? pad::kLoganShoulderHeight*r : r;
      ImVec2 p(c.centre_x*s.x,c.centre_y*s.y);
      if (focus) {
        name = id==PadId::kLeftStick ? "Analógico E" : id==PadId::kRightStick ? "Analógico D" :
               id==PadId::kDPadUp ? "Cima" : id==PadId::kDPadDown ? "Baixo" :
               id==PadId::kDPadLeft ? "Esquerda" : id==PadId::kDPadRight ? "Direita" :
               gear ? "Ajustes" : c.label;
      }
      const float a = hidden ? .37f : gear ? std::max(.64f,alpha) : alpha;
      auto tint = [a](int red,int green,int blue,int opacity) {
        return IM_COL32(red,green,blue,std::min(255,int(opacity*a)));
      };
      const auto ink = tint(250,252,255,hit?255:212);
      const auto rim = focus ? IM_COL32(255,192,82,255) : tint(225,238,253,hit?252:128);
      const auto body = hit ? tint(169,192,212,156) : tint(16,23,32,104);
      const float line = (focus || hit ? 2.f : 1.2f)*u;
      if (shoulder || dpad) {
        const ImVec2 lo(p.x-rx,p.y-ry), hi(p.x+rx,p.y+ry);
        const float round = dpad ? .21f*r : .49f*r;
        draw->AddRectFilled(lo,hi,body,round);
        draw->AddRect(lo,hi,rim,round,0,line);
        if (shoulder) text(p,.82f*r,ink,c.label);
        else {
          const float dx = id==PadId::kDPadLeft ? -1 : id==PadId::kDPadRight ? 1 : 0;
          const float dy = id==PadId::kDPadUp ? -1 : id==PadId::kDPadDown ? 1 : 0;
          const ImVec2 tip(p.x+dx*.28f*r,p.y+dy*.28f*r);
          for(float sign : {-1.f,1.f})
            draw->AddLine({p.x+(-dx*.16f+sign*dy*.41f)*r,p.y+(-dy*.16f+sign*dx*.41f)*r},
                          tip,ink,r*.115f);
        }
      } else {
        const int opacity = hit ? 244 : 160;
        ImU32 fill = body;
        if (id==PadId::kA) fill=tint(49,160,77,opacity);
        if (id==PadId::kB) fill=tint(207,53,56,opacity);
        if (id==PadId::kX) fill=tint(47,118,203,opacity);
        if (id==PadId::kY) fill=tint(200,145,25,opacity);
        draw->AddCircleFilled(p,r,fill,40);
        draw->AddCircle(p,r,rim,40,line);
        if (c.is_stick) {
          const bool left=id==PadId::kLeftStick;
          const float dx=left ? state.left_x : state.right_x;
          const float dy=left ? state.left_y : state.right_y;
          const ImVec2 knob(p.x+dx*r*.46f,p.y-dy*r*.46f);
          draw->AddCircleFilled(knob,.51f*r,tint(181,196,212,hit?148:68),36);
          draw->AddCircle(knob,.51f*r,rim,36,1.25f*u);
          for(int j=0;j<8;++j) {
            const float x=std::cos(.78539816f*j)*r, y=std::sin(.78539816f*j)*r;
            draw->AddLine({p.x+.83f*x,p.y+.83f*y},{p.x+.91f*x,p.y+.91f*y},rim,u);
          }
        } else if (gear) {
          draw->AddCircle(p,.33f*r,ink,20,.13f*r);
          for(int j=0;j<8;++j) {
            const float x=std::cos(.78539816f*j)*r, y=std::sin(.78539816f*j)*r;
            draw->AddLine({p.x+.33f*x,p.y+.33f*y},{p.x+.53f*x,p.y+.53f*y},ink,.14f*r);
          }
        } else if (id==PadId::kStart) {
          for(int j=-1;j<=1;++j)
            draw->AddLine({p.x-.43f*r,p.y+j*.29f*r},{p.x+.43f*r,p.y+j*.29f*r},ink,.105f*r);
        } else if (id==PadId::kBack) {
          for(float shift : {-.13f,.13f})
            draw->AddRect({p.x+(shift-.35f)*r,p.y+(shift-.27f)*r},
                          {p.x+(shift+.35f)*r,p.y+(shift+.27f)*r},ink,u,0,.09f*r);
        } else {
          text(p,r*((id==PadId::kL3 || id==PadId::kR3) ? .77f : 1.08f),ink,c.label);
        }
      }
      if (hidden) draw->AddLine({p.x-r*.64f,p.y+r*.64f},{p.x+r*.64f,p.y-r*.64f},IM_COL32(255,169,126,240),u*2);
    }
    if (!editing) return;

    const float v = std::min(u,s.x/715.f);
    const float x = s.x*.5f-178*v, y = top_ ? 10*v : s.y-118*v;
    const ImVec2 lo(x,y), hi(x+356*v,y+98*v);
    pad::SetTouchLayoutReservedRect(lo.x/s.x,lo.y/s.y,hi.x/s.x,hi.y/s.y);
    ImGui::SetNextWindowPos(lo,ImGuiCond_Always);
    ImGui::SetNextWindowSize({356*v,98*v},ImGuiCond_Always);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding,ImVec2(0,0));
    ImGui::Begin("##logan_layout_panel",nullptr,ImGuiWindowFlags_NoDecoration |
        ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoBackground);
    draw->AddRectFilled(lo,hi,IM_COL32(235,240,244,248),14*v);
    auto button = [&](const char* label,float left,float row,float width,bool active=false,bool enabled=true) {
      const ImVec2 pos(x+left*v,y+row*v);
      ImGui::SetCursorScreenPos(pos);
      const bool clicked=ImGui::InvisibleButton(label,{width*v,40*v});
      const bool down=enabled && ImGui::IsItemActive();
      draw->AddRectFilled(pos,{pos.x+width*v,pos.y+40*v},
          active ? IM_COL32(23,117,72,255) : down ? IM_COL32(172,196,210,255) :
          IM_COL32(212,222,231,255),9*v);
      text({pos.x+width*v*.5f,pos.y+20*v},12*v,!enabled ? IM_COL32(123,135,148,255) :
          active ? IM_COL32(255,255,255,255) : IM_COL32(19,37,52,255),label);
      return enabled && clicked;
    };
    const bool has = selected != PadId::kCount;
    if (button(name,7,7,88)) pad::LoganSelectNext();
    if (button("-",99,7,40,false,has)) pad::NudgeTouchControlSize(.91f);
    if (button("+",143,7,40,false,has)) pad::NudgeTouchControlSize(1.1f);
    if (button(pad::LoganHidden(selected)?"Mostrar":"Ocultar",187,7,76,false,has && selected!=PadId::kMenu))
      pad::LoganHide(selected,!pad::LoganHidden(selected));
    if (button("Grade",267,7,82,grid_)) grid_=!grid_;
    if (button(top_?"Descer":"Subir",7,51,74)) top_=!top_;
    if (button("Realinhar",85,51,74,false,held==PadId::kCount))
      FitTouchLayoutToGameViewport(s,false,true);
    if (button("Cancelar",163,51,92)) {
      pad::LoganRestoreSaved();
      pad::SetTouchLayoutEditing(false);
    }
    if (button("Salvar",259,51,90,true)) pad::SetTouchLayoutEditing(false);
    ImGui::End();
    ImGui::PopStyleVar();
  }

 private:
  bool fit_, grid_=false, top_=true;
  std::function<bool()> settings_visible_;
};
