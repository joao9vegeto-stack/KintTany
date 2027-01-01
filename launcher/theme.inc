/* SSSS2iOS / COSMOS - the launcher's pages. Included into launcher_ui.cpp inside
 * namespace launcher. Everything is measured in points of a 402-point-wide phone and
 * shrinks as a whole when a page needs more room, so nothing is cut off. The sky
 * behind is cosmos.metal; without a GPU backdrop() stands in. */
namespace cosmos {
using paint::Align;
using paint::Face;
using paint::Paint;
using paint::Rgba;
constexpr Rgba pearl{244, 241, 232, 255}, soft{178, 190, 214, 255}, faint{128, 142, 170, 255};
constexpr Rgba gold{246, 204, 118, 255}, good{112, 240, 180, 255}, warm{255, 184, 92, 255}, bad{255, 116, 100, 255};
constexpr Rgba night{30, 22, 8, 255}, edge{140, 164, 214, 70}, glass{16, 24, 48, 208};

static const char *resolution(int v) {
    static const char *const names[] = {"480p", "720p", "1080p", "1440p", "4K"};
    return names[std::clamp(v, 0, 4)];
}
static const char *rate(int v) {
    static const char *const names[] = {"30", "60", "120"};
    return names[std::clamp(v, 0, 2)];
}
static std::string decimal(double v, int digits = 0) {
    char b[32];
    snprintf(b, sizeof b, "%.*f", digits, v);
    std::string s = b;
    if (auto at = s.find('.'); at != std::string::npos) s[at] = ',';
    return s;
}
// What the shared model says in English, as the player reads it.
static std::string portuguese(const std::string &m) {
    static const std::pair<const char *, const char *> whole[] = {
        {"Import cancelled", "Importação cancelada. Importe de novo para continuar de onde parou."},
        {"Game data deleted", "Arquivos do jogo excluídos. Seus saves continuam guardados."},
        {"Saves imported", "Saves importados."},
        {"Saves exported", "Saves exportados. Escolha onde guardar o arquivo."},
        {"That is the game this app already", "Esse é o jogo que já está no app. Escolha a pasta original da instalação."}};
    for (const auto &w : whole)
        if (m.compare(0, strlen(w.first), w.first) == 0) return w.second;
    static const std::pair<const char *, const char *> start[] = {
        {"Not enough free space: the import needs ", "Falta espaço. A importação precisa de "},
        {"The chosen files do not contain ", "Nos arquivos escolhidos não há "},
        {"The chosen files are incomplete: ", "Os arquivos escolhidos estão incompletos: "},
        {"This is not the supported version of ", "Esta não é a versão compatível de "},
        {"The import failed: ", "A importação falhou: "},
        {"The import finished, but the game is ", "A importação terminou, mas o jogo está assim: "},
        {"The picker failed: ", "A escolha de arquivos falhou: "},
        {"Could not export saves: ", "Não foi possível exportar os saves: "},
        {"Could not import saves: ", "Não foi possível importar os saves: "},
        {"Could not delete ", "Não foi possível excluir "},
        {"Cannot read ", "Não foi possível ler "}};
    std::string out = m;
    for (const auto &s : start)
        if (m.compare(0, strlen(s.first), s.first) == 0) out = s.second + m.substr(strlen(s.first));
    static const std::pair<const char *, const char *> inside[] = {
        {" and the device has ", ", e o aparelho tem "},
        {". Free some space and import again; copied files are kept.", ". Libere espaço e importe de novo; o que já foi copiado fica."},
        {". Choose the folder the game is installed in (or a ZIP of it).", ". Escolha a pasta onde o jogo está instalado, ou um ZIP dela."}};
    for (const auto &i : inside)
        if (auto at = out.find(i.first); at != std::string::npos) out.replace(at, strlen(i.first), i.second);
    return out;
}
// Wrapped text; returns the height used.
static float flow(Paint &p, float x, float y, float w, float size, const std::string &s, Rgba c,
                  Face face = Face::Body, Align align = Align::Left, int lines = 9) {
    std::string line;
    float at = y;
    size_t i = 0;
    while (i < s.size()) {
        size_t end = s.find(' ', i);
        if (end == std::string::npos) end = s.size();
        const std::string word = s.substr(i, end - i), longer = line.empty() ? word : line + " " + word;
        if (!line.empty() && lines > 1 && p.measure(size, longer, face) > w) {
            p.text(x, at, w, size, line, c, face, align);
            at += size * 1.38f;
            line = word;
            --lines;
        } else
            line = longer;
        i = end + 1;
    }
    if (!line.empty()) {
        p.text(x, at, w, size, line, c, face, align);
        at += size * 1.38f;
    }
    return at - y;
}
enum class Icon { Play, Sliders, Chart, Folder, Power, In, None };
static void icon(Paint &p, Icon i, float x, float y, float s, Rgba c) { // centred on x, y
    const float t = s * .11f, r = s / 2;
    switch (i) {
    case Icon::Play:
        for (float k = 0; k <= 1.001f; k += .1f) // a rounded triangle, filled by strokes
            p.line(x - r * .5f, y + r * .74f * (2 * k - 1), x + r * .8f, y, s * .17f, c);
        break;
    case Icon::Sliders:
        for (int k = -1; k <= 1; ++k) {
            const float at = y + k * r * .62f, knob = x + (k == 0 ? -.35f : k < 0 ? .4f : .1f) * r;
            p.line(x - r * .85f, at, x + r * .85f, at, t, {c.r, c.g, c.b, uint8_t(c.a * 3 / 5)});
            p.disc(knob, at, t * 1.7f, c);
        }
        break;
    case Icon::Chart:
        for (int k = 0; k < 4; ++k) {
            const float h = s * (k == 0 ? .35f : k == 1 ? .7f : k == 2 ? .5f : .9f);
            p.box(x - r * .9f + k * s * .25f, y + r * .85f - h, s * .15f, h, s * .05f, c);
        }
        break;
    case Icon::Folder:
        p.box(x - r * .9f, y - r * .7f, s * .42f, s * .3f, s * .07f, c);
        p.box(x - r * .9f, y - r * .45f, s * .9f, s * .6f, s * .09f, c);
        break;
    case Icon::Power:
        p.frame(x - r * .75f, y - r * .7f, s * .75f, s * .75f, s * .375f, t, c);
        p.line(x, y - r * .95f, x, y - r * .05f, t, c);
        break;
    case Icon::In:
        p.line(x, y - r * .8f, x, y + r * .3f, t, c);
        p.line(x - r * .4f, y - r * .08f, x, y + r * .32f, t, c);
        p.line(x + r * .4f, y - r * .08f, x, y + r * .32f, t, c);
        p.line(x - r * .75f, y + r * .8f, x + r * .75f, y + r * .8f, t, c);
        break;
    case Icon::None: break;
    }
}
// Without the GPU sky: a quiet gradient and a few stars.
static void backdrop(Canvas &c) {
    const int w = c.width(), h = c.height();
    uint8_t *px = c.mutable_pixels();
    for (int y = 0; y < h; ++y) {
        const int k = 255 - y * 255 / std::max(1, h);
        const uint8_t r = uint8_t(6 + k * 12 / 255), g = uint8_t(9 + k * 16 / 255), b = uint8_t(20 + k * 44 / 255);
        for (int x = 0; x < w; ++x, px += 4) {
            px[0] = c.bgra() ? b : r;
            px[1] = g;
            px[2] = c.bgra() ? r : b;
            px[3] = 255;
        }
    }
    uint32_t seed = 0x53535353u;
    const auto next = [&seed] { seed ^= seed << 13; seed ^= seed >> 17; return seed ^= seed << 5; };
    for (int i = 0; i < 160; ++i) {
        const int x = int(next() % uint32_t(w)), y = int(next() % uint32_t(h)), t = 1 + std::min(w, h) / 900;
        c.fill({x, y, t, t}, {200, 218, 255, uint8_t(50 + next() % 150)});
    }
}
// Height of one button, of what is above its row, and how many share the row.
struct Kind { float h, above; int across; };
} // namespace cosmos

// The host reads this file at Play (host/sdl/main.cpp): mode, fps, HDR, technical
// counter, format, simple counter. Format 2 had one counter; before it nothing worked.
void Launcher::cosmos_load() {
    if (info_.profile_dir.empty()) return;
    {
        std::ifstream f(info_.profile_dir + "/ssss-display-request.txt");
        int a = 2, b = 1, hdr = 0, hud = 0, format = 0, simple = 1;
        if (f >> a >> b >> hdr >> hud) {
            cosmos_resolution_ = std::clamp(a, 0, 4);
            cosmos_fps_ = std::clamp(b, 0, 2);
            cosmos_hdr_ = hdr != 0;
            cosmos_hud_ = hud != 0;
            if (!(f >> format) || format < 2) { cosmos_fps_ = 1; cosmos_hdr_ = false; }
            if (format >= 3 && f >> simple) cosmos_simple_ = simple != 0;
        }
    }
    session_ = {};
    std::ifstream f(info_.profile_dir + "/ssss-last-session.txt");
    std::string tag;
    int version = 0;
    Session s;
    size_t n = 0;
    if (f >> tag >> version >> s.started >> s.seconds >> s.mode >> s.fps >> s.hdr >> s.average >> s.steady >>
            s.hitches >> s.worst >> s.heat >> s.step >> n &&
        tag == "SSSS_SESSION" && version == 1 && s.seconds > 0 && n < 4096) {
        for (float v; s.series.size() < n && f >> v;) s.series.push_back(std::clamp(v, 0.f, 240.f));
        s.mode = std::clamp(s.mode, 0, 4);
        s.fps = std::clamp(s.fps, 0, 2);
        s.heat = std::clamp(s.heat, 0, 3);
        s.valid = true;
        session_ = std::move(s);
    }
}
void Launcher::cosmos_save() {
    if (info_.profile_dir.empty()) return;
    const std::string file = info_.profile_dir + "/ssss-display-request.txt", tmp = file + ".tmp";
    {
        std::ofstream f(tmp, std::ios::trunc);
        f << cosmos_resolution_ << " " << cosmos_fps_ << " " << int(cosmos_hdr_) << " " << int(cosmos_hud_) << " 3 "
          << int(cosmos_simple_) << "\n";
        if (!f) return;
    }
    if (std::rename(tmp.c_str(), file.c_str()) != 0) std::remove(tmp.c_str());
}
// A session writes a new log and keeps the one before it: that one is the match.
std::string Launcher::cosmos_log() const {
    const size_t cut = info_.import_root.rfind('/');
    if (cut == std::string::npos) return "";
    for (const char *name : {"/log.prev.txt", "/log.txt"}) {
        const std::string path = info_.import_root.substr(0, cut) + name;
        if (std::ifstream(path).good()) return path;
    }
    return "";
}
bool Launcher::cosmos_choose(int id) {
    if (id >= kResolution0 && id < kResolution0 + 5) cosmos_resolution_ = id - kResolution0;
    else if (id >= kRate0 && id < kRate0 + 3) cosmos_fps_ = id - kRate0;
    else if (id == kPresetLight) cosmos_resolution_ = 1, cosmos_fps_ = 1, cosmos_hdr_ = false;
    else if (id == kPresetEven) cosmos_resolution_ = 2, cosmos_fps_ = 1, cosmos_hdr_ = false;
    else if (id == kPresetFull) cosmos_resolution_ = 3, cosmos_fps_ = 2, cosmos_hdr_ = true;
    else if (id == kCosmosHDR) cosmos_hdr_ = !cosmos_hdr_;
    else if (id == kCosmosHUD) cosmos_hud_ = !cosmos_hud_;
    else if (id == kCosmosSimple) cosmos_simple_ = !cosmos_simple_;
    else return false;
    cosmos_save();
    return true;
}
bool Launcher::cosmos_chosen(int id) const {
    if (id >= kResolution0 && id < kResolution0 + 5) return cosmos_resolution_ == id - kResolution0;
    if (id >= kRate0 && id < kRate0 + 3) return cosmos_fps_ == id - kRate0;
    switch (id) {
    case kPresetLight: return cosmos_resolution_ == 1 && cosmos_fps_ == 1 && !cosmos_hdr_;
    case kPresetEven: return cosmos_resolution_ == 2 && cosmos_fps_ == 1 && !cosmos_hdr_;
    case kPresetFull: return cosmos_resolution_ == 3 && cosmos_fps_ == 2 && cosmos_hdr_;
    case kCosmosHDR: return cosmos_hdr_;
    case kCosmosHUD: return cosmos_hud_;
    case kCosmosSimple: return cosmos_simple_;
    default: return false;
    }
}

static cosmos::Kind cosmos_kind(Screen screen, int id, bool touch, bool wide) {
    if (screen == Screen::Settings) {
        if (id >= kPresetLight && id <= kPresetFull) return {42, 27, 3};
        if (id >= kResolution0 && id < kResolution0 + 5) return {42, 30, 5};
        if (id >= kRate0 && id < kRate0 + 3) return {42, 30, 3};
        if (id == kBack) return {50, 62, 1}; // the explanation goes above it
        return {58, id == kCosmosHDR ? 14.f : 8.f, 1};
    }
    if (screen == Screen::Main && !touch) return {46, 9, wide ? 2 : 1};
    if (screen == Screen::Main) {
        if (id == kPlay) return {84, 12, 1};
        if (id == kCosmosSettings || id == kSession || id == kManage || id == kQuit) return {76, 10, 2};
        return {62, 10, 1};
    }
    if (id == kBack || id == kOk || id == kCancel) return {52, 16, 1};
    return {56, 10, screen == Screen::Session ? 1 : 2};
}

// Rows from the button list: neighbours of one kind share a row.
void Launcher::layout(int w, int h, int, int) {
    const bool wide = w > h * 1.3f;
    const int n = int(buttons_.size());
    std::vector<std::pair<int, int>> rows; // first button, how many
    for (int i = 0; i < n;) {
        const cosmos::Kind k = cosmos_kind(screen_, buttons_[size_t(i)].id, info_.touch, wide);
        int count = 1;
        while (count < k.across && i + count < n) {
            const cosmos::Kind o = cosmos_kind(screen_, buttons_[size_t(i + count)].id, info_.touch, wide);
            if (o.across != k.across || o.h != k.h) break;
            ++count;
        }
        rows.push_back({i, count});
        i += count;
    }
    float tall = 0;
    for (const auto &r : rows) {
        const cosmos::Kind k = cosmos_kind(screen_, buttons_[size_t(r.first)].id, info_.touch, wide);
        tall += k.h + k.above;
    }
    const bool main = screen_ == Screen::Main;
    page_.panel = main ? 44.f : screen_ == Screen::Session ? 356.f : screen_ == Screen::Settings ? 0.f : 150.f;
    page_.head = main ? 104.f : 74.f;
    const float room = h - safe_.top - safe_.bottom, column = wide ? w * .52f : float(w);
    page_.u = std::min({column / 402.f, (wide ? h / 402.f * 1.1f : h / 640.f), room / (page_.head + page_.panel + tall + 24)});
    const float u = page_.u, width = std::min(column - 2 * 22 * u - (wide ? safe_.left : 0), 380 * u);
    page_.w = width;
    page_.x = wide ? safe_.left + 26 * u : (w - width) / 2;
    const float block = (page_.head + page_.panel + tall) * u;
    // The main page keeps its buttons under the thumb and its name on top, with the
    // sky between them; the others stand in the middle.
    page_.y = main ? safe_.top + 14 * u : safe_.top + std::max(6 * u, (room - block) * .42f);
    float y = main ? std::max(page_.y + (page_.head + page_.panel) * u, h - safe_.bottom - 10 * u - tall * u)
                   : page_.y + (page_.head + page_.panel) * u;
    page_.body = main ? y - page_.panel * u : page_.y + page_.head * u;
    for (const auto &r : rows) {
        const cosmos::Kind k = cosmos_kind(screen_, buttons_[size_t(r.first)].id, info_.touch, wide);
        y += k.above * u;
        const float gap = (k.across > 2 ? 6 : 10) * u, one = (width - gap * (r.second - 1)) / r.second;
        for (int i = 0; i < r.second; ++i)
            buttons_[size_t(r.first + i)].rect = {int(page_.x + i * (one + gap)), int(y), int(one), int(k.h * u)};
        y += k.h * u;
    }
}

// The closest button in a direction, by where they are on the page.
int Launcher::cosmos_beside(int dx, int dy) const {
    const Rect &from = buttons_[size_t(focus_)].rect;
    if (from.w <= 0) return -1;
    int best = -1;
    float least = 0;
    for (size_t i = 0; i < buttons_.size(); ++i) {
        const Rect &r = buttons_[i].rect;
        if (int(i) == focus_ || !buttons_[i].enabled) continue;
        const float x = float(r.x + r.w / 2 - from.x - from.w / 2), y = float(r.y + r.h / 2 - from.y - from.h / 2);
        const float ahead = x * dx + y * dy, aside = std::fabs(dx ? y : x);
        if (ahead < (dx ? from.w : from.h) * .4f || (dx && aside > from.h * .5f)) continue;
        const float cost = dy ? ahead * 4 + aside : ahead;
        if (best < 0 || cost < least) { best = int(i); least = cost; }
    }
    return best;
}

void Launcher::draw(Canvas &c, int) {
    using namespace cosmos;
    dirty_ = false;
    const int w = c.width(), h = c.height();
    if (w < 1 || h < 1) return;
    layout(w, h, 1, 0);
    if (layered_) memset(c.mutable_pixels(), 0, size_t(w) * size_t(h) * 4);
    else backdrop(c);
    Paint p(c.mutable_pixels(), w, h, c.bgra());
    const float u = page_.u, x = page_.x, W = page_.w;
    const bool main = screen_ == Screen::Main;
    std::string setup = std::string(resolution(cosmos_resolution_)) + "  ·  " + rate(cosmos_fps_) + " FPS";
    if (cosmos_hdr_) setup += "  ·  HDR";

    if (main) {
        const bool middle = w <= h * 1.3f;
        const Align side = middle ? Align::Center : Align::Left;
        p.text(x, page_.y, W, 11 * u, "CAVALEIROS DO ZODÍACO", gold, Face::Strong, side, .28f);
        p.text(x, page_.y + 18 * u, W, 43 * u, "SAINT SEIYA", pearl, Face::Title, side, .02f);
        p.text(x, page_.y + 69 * u, W, 15 * u, "SOLDIERS’ SOUL", gold, Face::Title, side, .42f);
        // Is the game here?
        std::string label;
        Rgba light = warm;
        switch (status_.state) {
        case State::Ready: label = "Pronto para jogar"; light = good; break;
        case State::WrongVersion: label = "Este executável não é da versão compatível"; light = bad; break;
        case State::Incomplete:
            label = "Faltam arquivos:";
            for (const auto &name : status_.missing) label += " " + name;
            light = bad;
            break;
        case State::NotFound: label = "Importe a sua cópia do jogo para começar"; break;
        }
        const float size = 13 * u, wide_text = std::min(W - 40 * u, p.measure(size, label, Face::Strong));
        const float pill = wide_text + 40 * u, px = middle ? x + (W - pill) / 2 : x, py = page_.body + 2 * u;
        p.box(px, py, pill, 30 * u, 15 * u, {10, 16, 34, 200});
        p.frame(px, py, pill, 30 * u, 15 * u, std::max(1.f, u), {light.r, light.g, light.b, 90});
        p.glow(px + 14 * u, py + 11.5f * u, 7 * u, 7 * u, 3.5f * u, 7 * u, {light.r, light.g, light.b, 130});
        p.disc(px + 17.5f * u, py + 15 * u, 3.5f * u, light);
        p.text(px + 28 * u, py + 6.5f * u, wide_text + 1, size, label, pearl, Face::Strong);
    } else {
        const char *title = screen_ == Screen::Settings ? "Configurações" : screen_ == Screen::Session ? "Última partida"
                          : screen_ == Screen::Manage ? "Arquivos e saves" : screen_ == Screen::Importing ? "Importando o jogo" : "Aviso";
        p.text(x, page_.y, W, 11 * u, "SOLDIERS’ SOUL", gold, Face::Title, Align::Left, .3f);
        p.text(x, page_.y + 16 * u, W, 32 * u, title, pearl, Face::Heavy);
    }
    const float by = page_.body;
    if (screen_ == Screen::Manage) {
        p.box(x, by, W, 138 * u, 18 * u, glass);
        p.text(x + 18 * u, by + 15 * u, W - 36 * u, 15 * u,
               status_.state == State::Ready ? "Jogo instalado e verificado" : "Jogo ainda não instalado",
               status_.state == State::Ready ? good : warm, Face::Strong);
        flow(p, x + 18 * u, by + 40 * u, W - 36 * u, 13 * u,
             "Importar o jogo de novo não apaga os saves. Exporte os saves antes de trocar a versão do app.", soft, Face::Body, Align::Left, 3);
        p.text(x + 18 * u, by + 108 * u, W - 36 * u, 11 * u,
               status_.root.empty() ? std::string("Nenhuma pasta escolhida") : display(status_.root), faint);
    } else if (screen_ == Screen::Message) {
        p.box(x, by, W, 138 * u, 18 * u, glass);
        flow(p, x + 18 * u, by + 18 * u, W - 36 * u, 15 * u, portuguese(message_), pearl, Face::Body, Align::Left, 5);
    } else if (screen_ == Screen::Importing) {
        Progress done;
        {
            std::lock_guard<std::mutex> lock(shared_->m);
            done = shared_->progress;
        }
        const double part = done.bytes_total ? std::clamp(double(done.bytes_done) / double(done.bytes_total), 0., 1.) : 0;
        p.box(x, by, W, 138 * u, 18 * u, glass);
        p.text(x + 18 * u, by + 14 * u, W - 36 * u, 40 * u, std::to_string(int(part * 100)) + "%", gold, Face::Heavy);
        p.text(x + 18 * u, by + 66 * u, W - 36 * u, 13 * u,
               human_bytes(done.bytes_done) + " de " + human_bytes(done.bytes_total), soft);
        p.box(x + 18 * u, by + 91 * u, W - 36 * u, 8 * u, 4 * u, {70, 84, 120, 255});
        p.box(x + 18 * u, by + 91 * u, std::max(8 * u, (W - 36 * u) * float(part)), 8 * u, 4 * u, gold);
        p.text(x + 18 * u, by + 109 * u, W - 36 * u, 12 * u, "Deixe o app aberto até terminar.", faint);
    } else if (screen_ == Screen::Session) {
        draw_session(p, x, by, W, u);
    }

    for (size_t i = 0; i < buttons_.size(); ++i) {
        const Button &b = buttons_[i];
        const float bx = float(b.rect.x), y = float(b.rect.y), bw = float(b.rect.w), bh = float(b.rect.h);
        const bool down = pressed_ == int(i), focus = pad_ && focus_ == int(i), chosen = cosmos_chosen(b.id);
        if (bw < 1 || bh < 1) continue;
        // Captions of the groups, and the explanation of what was last touched.
        const auto caption = [&](const char *name) {
            p.text(bx + 2 * u, y - 20 * u, W, 11 * u, name, gold, Face::Strong, Align::Left, .14f);
        };
        if (b.id == kPresetLight) caption("ESCOLHA RÁPIDA");
        if (b.id == kResolution0) caption("RESOLUÇÃO");
        if (b.id == kRate0) caption("IMAGENS POR SEGUNDO");
        if (screen_ == Screen::Settings && b.id == kBack) {
            const char *tip =
                cosmos_fps_ == 2 ? "120: cada imagem do jogo aparece na hora, e o app prevê a seguinte para o movimento ficar mais liso. Os comandos respondem como em 60."
                : cosmos_fps_ == 0 ? "30: metade das imagens, na mesma velocidade. É o modo que menos esquenta o aparelho."
                : cosmos_resolution_ >= 3 ? "Acima de 1080p a imagem fica mais nítida, mas o aparelho esquenta mais. Se ele não der conta, o jogo baixa a resolução sozinho e volta depois."
                : cosmos_resolution_ <= 1 ? "720p ou menos alivia a GPU. Use se o aparelho esquentar em partidas longas."
                                          : "1080p com 60 imagens é o modo original do jogo. Vale a partir do próximo JOGAR.";
            flow(p, bx + 2 * u, y - 52 * u, W - 4 * u, 12 * u, tip, soft, Face::Body, Align::Left, 3);
        }
        std::string name = b.label, note;
        Icon mark = Icon::None;
        switch (b.id) {
        case kPlay: name = "JOGAR"; note = setup; mark = Icon::Play; break;
        case kCosmosSettings: name = "Configurações"; note = std::string("Imagem e contadores"); mark = Icon::Sliders; break;
        case kSession:
            name = "Última partida";
            note = session_.valid ? "Média de " + decimal(session_.average) + " fps" : "Nenhuma ainda";
            mark = Icon::Chart;
            break;
        case kManage: name = "Arquivos"; note = "Jogo, saves e log"; mark = Icon::Folder; break;
        case kQuit: name = "Sair"; note = "Fecha o app"; mark = Icon::Power; break;
        case kImportFolder: name = main ? "Importar a pasta do jogo" : "Importar pasta"; note = main ? "A instalação original, do PC" : ""; mark = Icon::In; break;
        case kImportZip: name = main ? "Importar um ZIP" : "Importar ZIP"; note = main ? "A mesma pasta, compactada" : ""; mark = Icon::In; break;
        case kLocate: name = "Localizar a pasta do jogo"; break;
        case kCopyIntoApp: name = "Copiar para o app"; break;
        case kExportSaves: name = "Exportar saves"; break;
        case kImportSaves: name = "Importar saves"; break;
        case kDeleteData: name = confirm_delete_ ? "Toque de novo: excluir" : "Excluir o jogo"; break;
        case kOpenFolder: name = "Abrir pasta do jogo"; break;
        case kOpenFolder + 1000: name = "Abrir pasta dos saves"; break;
        case kStore: name = "Onde obter o jogo"; break;
        case kCosmosRefresh: name = "Verificar arquivos"; break;
        case kSendLog: name = "Enviar log da partida"; break;
        case kBack: name = "Voltar"; break;
        case kCancel: name = "Cancelar"; break;
        case kOk: name = "Entendi"; break;
        case kPresetLight: name = "Leve"; break;
        case kPresetEven: name = "Equilibrado"; break;
        case kPresetFull: name = "Máximo"; break;
        case kCosmosHDR: name = "HDR"; note = "Brilho acima do branco comum nas luzes e golpes"; break;
        case kCosmosSimple: name = "Contador simples"; note = "Só o FPS, grande, no canto esquerdo"; break;
        case kCosmosHUD: name = "Contador técnico"; note = "Tempos, GPU, atraso e calor, à direita"; break;
        default:
            if (b.id >= kResolution0 && b.id < kResolution0 + 5) name = resolution(b.id - kResolution0);
            else if (b.id >= kRate0 && b.id < kRate0 + 3) name = std::string(rate(b.id - kRate0)) + (b.id == kRate0 + 2 ? " beta" : "");
            else if (b.id >= kUseCandidate && main) { name = info_.plays_in_place ? "Usar a pasta encontrada" : "Importar a cópia encontrada"; note = display(found_[size_t(b.id - kUseCandidate)]); mark = Icon::In; }
        }
        const auto ring = [&](float radius) {
            if (focus) p.frame(bx - 3 * u, y - 3 * u, bw + 6 * u, bh + 6 * u, radius + 3 * u, 2 * u, pearl);
        };
        const auto shade = [&](Rgba k) { // pressed: a little darker
            return down ? Rgba{uint8_t(k.r * 4 / 5), uint8_t(k.g * 4 / 5), uint8_t(k.b * 4 / 5), k.a} : k;
        };
        const Rgba ink = b.enabled ? pearl : faint;
        if (b.id == kPlay) {
            p.glow(bx, y, bw, bh, 24 * u, (down ? 12 : 26) * u, {255, 190, 80, 120});
            p.box(bx, y, bw, bh, 24 * u, shade({255, 224, 150, 255}), shade({226, 150, 48, 255}));
            p.frame(bx, y, bw, bh, 24 * u, 1.2f * u, {255, 244, 210, 190});
            ring(24 * u);
            const float s = std::min(46 * u, bh * .6f);
            p.disc(bx + 20 * u + s / 2, y + bh / 2, s / 2, night);
            icon(p, mark, bx + 20 * u + s / 2, y + bh / 2, s * .42f, gold);
            const float tx = bx + 34 * u + s, room = bw - 48 * u - s;
            p.text(tx, y + bh * .13f, room, bh * .36f, name, night, Face::Heavy, Align::Left, .06f);
            p.text(tx, y + bh * .59f, room, bh * .17f, note, {70, 46, 10, 255}, Face::Strong);
        } else if (b.id == kCosmosHDR || b.id == kCosmosSimple || b.id == kCosmosHUD) {
            p.box(bx, y, bw, bh, 16 * u, shade(glass));
            p.frame(bx, y, bw, bh, 16 * u, std::max(1.f, u), edge);
            ring(16 * u);
            p.text(bx + 16 * u, y + 10 * u, bw - 90 * u, 15 * u, name, ink, Face::Strong);
            p.text(bx + 16 * u, y + 32 * u, bw - 90 * u, 11.5f * u, note, soft);
            const float sw = 46 * u, sh = 27 * u, sx = bx + bw - sw - 15 * u, sy = y + (bh - sh) / 2;
            p.box(sx, sy, sw, sh, sh / 2, chosen ? gold : Rgba{66, 78, 108, 255});
            p.disc(chosen ? sx + sw - sh / 2 : sx + sh / 2, sy + sh / 2, sh / 2 - 3 * u, chosen ? night : pearl);
        } else if (screen_ == Screen::Settings && b.id != kBack) {
            p.box(bx, y, bw, bh, 13 * u, shade(chosen ? Rgba{250, 212, 130, 255} : glass), shade(chosen ? Rgba{230, 164, 66, 255} : glass));
            if (!chosen) p.frame(bx, y, bw, bh, 13 * u, std::max(1.f, u), edge);
            ring(13 * u);
            const float size = 14 * u;
            p.text(bx + 5 * u, y + (bh - size * 1.34f) / 2, bw - 10 * u, size, name, chosen ? night : ink, Face::Strong, Align::Center);
        } else {
            const float radius = std::min(20 * u, bh / 2.6f);
            p.box(bx, y, bw, bh, radius, shade({30, 42, 80, 214}), shade({14, 21, 44, 214}));
            const bool danger = b.id == kDeleteData;
            p.frame(bx, y, bw, bh, radius, std::max(1.f, u), danger && confirm_delete_ ? bad : edge);
            ring(radius);
            if (mark != Icon::None && !note.empty()) {
                const float s = std::min(22 * u, bh * .36f);
                icon(p, mark, bx + 17 * u + s / 2, y + bh / 2, s, gold);
                const float tx = bx + 28 * u + s, room = bw - 38 * u - s;
                p.text(tx, y + bh * .2f, room, std::min(15 * u, bh * .26f), name, ink, Face::Strong);
                p.text(tx, y + bh * .56f, room, std::min(11.5f * u, bh * .2f), note, soft);
            } else {
                const float size = std::min(15 * u, bh * .42f);
                p.text(bx + 10 * u, y + (bh - size * 1.34f) / 2, bw - 20 * u, size, name, danger ? bad : ink, Face::Strong, Align::Center);
            }
        }
    }
}

void Launcher::draw_session(paint::Paint &p, float x, float y, float W, float u) {
    using namespace cosmos;
    const Session &s = session_;
    p.box(x, y, W, 344 * u, 20 * u, glass);
    p.frame(x, y, W, 344 * u, 20 * u, std::max(1.f, u), edge);
    const float in = x + 18 * u, iw = W - 36 * u;
    if (!s.valid) {
        icon(p, Icon::Chart, x + W / 2, y + 104 * u, 46 * u, faint);
        flow(p, in, y + 160 * u, iw, 15 * u, "Jogue uma partida e volte aqui: o app mostra como o aparelho se saiu.", soft, Face::Body, Align::Center, 4);
        return;
    }
    const float goal = s.fps == 0 ? 30.f : 60.f; // the game's own pictures, also at 120
    const Rgba mood = s.average >= goal * .93f ? good : s.average >= goal * .72f ? warm : bad;
    const std::string number = decimal(s.average);
    const float wide = p.text(in, y + 8 * u, 0, 56 * u, number, mood, Face::Heavy);
    p.text(in + wide + 8 * u, y + 24 * u, iw - wide - 8 * u, 13 * u, "fps em média", pearl, Face::Strong);
    std::string setup = std::string(resolution(s.mode)) + " · " + rate(s.fps) + " FPS" + (s.hdr ? " · HDR" : "");
    const int minutes = int(s.seconds / 60), rest = int(s.seconds) % 60;
    setup += minutes ? " · " + std::to_string(minutes) + " min" : " · " + std::to_string(rest) + " s";
    p.text(in + wide + 8 * u, y + 44 * u, iw - wide - 8 * u, 11.5f * u, setup, soft);

    // The match, left to right. Dotted: the speed the game wants.
    const float gy = y + 84 * u, gh = 92 * u, top = goal * 1.1f;
    const float line = gy + gh * (1 - goal / top);
    for (float at = in; at < in + iw; at += 9 * u) p.box(at, line, 4 * u, std::max(1.f, u), 0, {178, 190, 214, 110});
    p.text(in, line - 13 * u, iw, 9 * u, decimal(goal), faint, Face::Strong);
    const size_t n = s.series.size();
    if (n > 1) {
        const auto height = [&](size_t i) { return gy + gh * (1 - std::min(s.series[i], top) / top); };
        for (float at = in; at < in + iw; at += std::max(1.f, u)) { // the area under the line
            const float k = (at - in) / iw * float(n - 1);
            const size_t i = std::min(n - 2, size_t(k));
            const float v = height(i) + (height(i + 1) - height(i)) * (k - float(i));
            p.box(at, v, std::max(1.f, u), gy + gh - v, 0, {mood.r, mood.g, mood.b, 70}, {mood.r, mood.g, mood.b, 6});
        }
        for (size_t i = 1; i < n; ++i)
            p.line(in + iw * float(i - 1) / float(n - 1), height(i - 1), in + iw * float(i) / float(n - 1), height(i), 2 * u, mood);
    } else
        p.text(in, gy + gh * .5f, iw, 12 * u, "Partida curta demais para o gráfico", faint, Face::Body, Align::Center);

    static const char *const heats[] = {"Normal", "Morno", "Quente", "Crítico"};
    static const Rgba tint[] = {good, pearl, warm, bad};
    struct Fact { std::string value; const char *name; Rgba ink; };
    const Fact facts[] = {
        {std::to_string(s.steady) + "%", "no ritmo certo", s.steady >= 90 ? good : s.steady >= 60 ? warm : bad},
        {std::to_string(s.hitches), s.hitches == 1 ? "travada" : "travadas", s.hitches == 0 ? good : s.hitches < 10 ? warm : bad},
        {decimal(s.worst / 1000, 2) + " s", "maior pausa", s.worst < 120 ? good : s.worst < 500 ? warm : bad},
        {heats[s.heat], "temperatura", tint[s.heat]}};
    for (int i = 0; i < 4; ++i) {
        const float cw = iw / 4, cx = in + cw * i;
        p.text(cx, y + 194 * u, cw - 6 * u, 20 * u, facts[i].value, facts[i].ink, Face::Heavy);
        p.text(cx, y + 221 * u, cw - 6 * u, 10 * u, facts[i].name, soft);
    }
    const std::string advice =
        s.heat >= 2 ? "O aparelho esquentou, e aí ele mesmo reduz a velocidade. Tente 720p, ou 30 FPS, e jogue sem carregar."
        : s.average >= goal * .93f && s.steady >= 90 && s.hitches < 10 ? "Partida estável. Se quiser, dá para tentar uma resolução maior."
        : s.hitches >= 10 ? "Houve travadas. O log da partida mostra onde: envie para quem cuida do app."
        : s.mode > 1 ? "Em parte da partida o aparelho não deu conta e o jogo andou mais devagar que o certo. Uma resolução menor deixa o ritmo mais constante."
                     : "Em parte da partida o jogo andou mais devagar que o certo. O log da partida mostra onde: envie para quem cuida do app.";
    flow(p, in, y + 252 * u, iw, 13 * u, advice, pearl, Face::Body, Align::Left, 5);
}

// Shown while the game itself starts; nothing moves on it, so it promises nothing.
void cosmos_launch_card(Canvas &c, bool layered) {
    using namespace cosmos;
    const int w = c.width(), h = c.height();
    if (w < 1 || h < 1) return;
    if (layered) memset(c.mutable_pixels(), 0, size_t(w) * size_t(h) * 4);
    else backdrop(c);
    Paint p(c.mutable_pixels(), w, h, c.bgra());
    const float u = std::min(w / 874.f, h / 402.f), x = w * .08f, W = w * .46f;
    p.text(x, h * .30f, W, 12 * u, "CAVALEIROS DO ZODÍACO", gold, Face::Strong, Align::Left, .28f);
    p.text(x, h * .30f + 20 * u, W, 48 * u, "SAINT SEIYA", pearl, Face::Title, Align::Left, .02f);
    p.text(x, h * .30f + 76 * u, W, 17 * u, "SOLDIERS’ SOUL", gold, Face::Title, Align::Left, .42f);
    p.box(x, h * .30f + 112 * u, 46 * u, 2 * u, u, gold);
    p.text(x, h * .30f + 126 * u, W, 17 * u, "Queime o seu cosmo. Iniciando o jogo…", pearl, Face::Strong);
    p.text(x, h * .30f + 152 * u, W, 13 * u, "A primeira abertura pode levar alguns segundos.", soft);
}
