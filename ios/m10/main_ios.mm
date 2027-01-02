/* AscensionRecomp M10 - host iOS do port recompilado.
 *
 * O jogo (main.cpp do gowa-pc, runtime ps3recomp) roda sem modificacao de
 * fluxo: este arquivo so faz o que scripts/run.sh faz no PC -- acha os arquivos
 * do usuario, monta o VFS, define o ambiente -- e entrega ao backend Metal uma
 * CAMetalLayer de verdade. Nenhum contador daqui e' sintetico: todos vem direto
 * do runtime.
 */
#import <UIKit/UIKit.h>
#import <AVFoundation/AVFoundation.h>
#import <GameController/GameController.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#import <CommonCrypto/CommonDigest.h>
#import "ARGameFolderStore.h"
#include "cellPad_host.h"
#include "rsx_metal_backend.h"
#include <atomic>
#include <execinfo.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <os/proc.h>
#include <pthread.h>
#include <signal.h>
#include <sys/stat.h>
#include <unistd.h>
#include <TargetConditionals.h>

#ifndef GOWA_ELF_SHA256
#error "GOWA_ELF_SHA256: sha256 do ELF de que o codigo embutido foi gerado"
#endif

int gowa_guest_main(int argc, char** argv);             /* main.cpp, renomeado */
extern "C" unsigned ppu_boot_frames_presented(void);    /* main.cpp */
extern "C" unsigned cellGcm_flip_request_count(void);   /* libs/video/cellGcmSys.c */
extern "C" uint32_t rsx_draw_engine_guest_draws(void);  /* draws do quadro atual */
extern "C" void (*g_ps3_guest_exit_hook)(int32_t);       /* libs/system/sysPrxForUser.c */

static NSString* const kTitle = @"NPUA80918";

static NSString* docs(NSString* name) {
    NSString* d = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    return name ? [d stringByAppendingPathComponent:name] : d;
}

/* ---- log e falhas -------------------------------------------------------- */

static void start_log(void) {
    NSString* now = docs(@"m10-log.txt");
    NSString* old = docs(@"m10-log-anterior.txt");
    unlink(old.fileSystemRepresentation);
    rename(now.fileSystemRepresentation, old.fileSystemRepresentation);
    int fd = open(now.fileSystemRepresentation, O_CREAT | O_WRONLY | O_TRUNC | O_APPEND, 0644);
    if (fd < 0) return;
    dup2(fd, STDOUT_FILENO);
    dup2(fd, STDERR_FILENO);
    close(fd);
    setvbuf(stdout, NULL, _IOLBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
}

/* O runtime encadeia o handler que ja estava instalado, entao este roda por
 * ultimo, depois do diagnostico dele. Com o slide, atos resolve os enderecos. */
static void on_crash(int sig, siginfo_t* si, void*) {
    char line[160];
    int n = snprintf(line, sizeof line, "\n[m10] FALHA sinal=%d endereco=%p slide=0x%lx\n",
                     sig, si ? si->si_addr : NULL, (unsigned long)_dyld_get_image_vmaddr_slide(0));
    write(STDERR_FILENO, line, (size_t)n);
    void* pcs[64];
    backtrace_symbols_fd(pcs, backtrace(pcs, 64), STDERR_FILENO);
    signal(sig, SIG_DFL);          /* volta a' instrucao e deixa o iOS gerar o .ips */
}

static void install_crash_log(void) {
    void* warm[2]; backtrace(warm, 2);                  /* carrega o que o handler usa */
    struct sigaction sa = {};
    sa.sa_sigaction = on_crash;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    for (int s : {SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT, SIGTRAP}) sigaction(s, &sa, NULL);
}

/* ---- controle ------------------------------------------------------------ */
/* Ordem dos bits do cellPad host: select l3 r3 start / cima dir baixo esq /
 * l2 r2 l1 r1 / triangulo circulo X quadrado. */
enum { B_SELECT, B_L3, B_R3, B_START, B_UP, B_RIGHT, B_DOWN, B_LEFT,
       B_L2, B_R2, B_L1, B_R1, B_TRI, B_CIRCLE, B_CROSS, B_SQUARE };

static std::atomic<uint32_t> g_touch_buttons{0};
static std::atomic<uint32_t> g_touch_sticks{0x80808080u};  /* lx ly rx ry */

static uint8_t stick(float v) { return (uint8_t)(MAX(0.f, MIN(255.f, 128.f + v * 127.f))); }

static void pad_read(unsigned port, CellPadHostSample* s) {
    if (port != 0) return;
    s->connected = 1;
    uint32_t b = g_touch_buttons.load(), t = g_touch_sticks.load();
    s->lx = t >> 24; s->ly = t >> 16; s->rx = t >> 8; s->ry = t;
    s->l2 = (b >> B_L2 & 1) ? 255 : 0;
    s->r2 = (b >> B_R2 & 1) ? 255 : 0;
    @autoreleasepool {
        GCExtendedGamepad* g = GCController.current.extendedGamepad;
        if (g) {
            auto add = [&](GCControllerButtonInput* i, int bit) { if (i.pressed) b |= 1u << bit; };
            add(g.buttonOptions, B_SELECT); add(g.buttonMenu, B_START);
            add(g.leftThumbstickButton, B_L3); add(g.rightThumbstickButton, B_R3);
            add(g.dpad.up, B_UP); add(g.dpad.right, B_RIGHT);
            add(g.dpad.down, B_DOWN); add(g.dpad.left, B_LEFT);
            add(g.leftTrigger, B_L2); add(g.rightTrigger, B_R2);
            add(g.leftShoulder, B_L1); add(g.rightShoulder, B_R1);
            add(g.buttonY, B_TRI); add(g.buttonB, B_CIRCLE);
            add(g.buttonA, B_CROSS); add(g.buttonX, B_SQUARE);
            s->l2 = MAX(s->l2, (uint8_t)(g.leftTrigger.value * 255));
            s->r2 = MAX(s->r2, (uint8_t)(g.rightTrigger.value * 255));
            float lx = g.leftThumbstick.xAxis.value, ly = g.leftThumbstick.yAxis.value;
            float rx = g.rightThumbstick.xAxis.value, ry = g.rightThumbstick.yAxis.value;
            if (fabsf(lx) > .12f || fabsf(ly) > .12f) { s->lx = stick(lx); s->ly = stick(-ly); }
            if (fabsf(rx) > .12f || fabsf(ry) > .12f) { s->rx = stick(rx); s->ry = stick(-ry); }
        }
    }
    s->buttons = (uint16_t)b;
}
static void pad_rumble(unsigned, uint8_t, uint8_t) {}

/* ---- arquivos do jogo ---------------------------------------------------- */

static NSString* find_ci(NSString* dir, NSString* name) {
    for (NSString* f in [NSFileManager.defaultManager contentsOfDirectoryAtPath:dir error:NULL])
        if ([f caseInsensitiveCompare:name] == NSOrderedSame) return [dir stringByAppendingPathComponent:f];
    return nil;
}

static NSString* sha256_of(NSString* path) {
    NSData* d = [NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:NULL];
    if (!d.length) return nil;
    unsigned char h[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(d.bytes, (CC_LONG)d.length, h);
    NSMutableString* s = [NSMutableString string];
    for (unsigned char c : h) [s appendFormat:@"%02x", c];
    return s;
}

static BOOL link_to(NSString* target, NSString* at) {
    NSFileManager* fm = NSFileManager.defaultManager;
    [fm createDirectoryAtPath:at.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:NULL];
    struct stat st;
    if (lstat(at.fileSystemRepresentation, &st) == 0) {
        if (!S_ISLNK(st.st_mode)) return NO;            /* nunca apaga algo que nao seja link nosso */
        unlink(at.fileSystemRepresentation);
    }
    return symlink(target.fileSystemRepresentation, at.fileSystemRepresentation) == 0;
}

/* ---- o que o jogo precisa encontrar -------------------------------------- */

static const struct GameFile { const char* name; uint64_t bytes; char list; } kFiles[] = {
#include "game_files.inc"
};

static uint64_t file_size(NSString* path) {
    struct stat st;
    return path && stat(path.fileSystemRepresentation, &st) == 0 && S_ISREG(st.st_mode) ? (uint64_t)st.st_size : 0;
}

/* A pasta que tem mesmo os PSARC: USRDIR, ou a de uma copia aninhada. */
static NSString* find_usrdir(NSString* title) {
    NSString* usr = find_ci(title, @"USRDIR");
    if (usr && find_ci(usr, @"GAME.PSARC")) return usr;
    NSDirectoryEnumerator* e = [NSFileManager.defaultManager enumeratorAtPath:title];
    for (NSString* p in e) {
        if (e.level > 4) [e skipDescendants];
        if ([p.lastPathComponent caseInsensitiveCompare:@"GAME.PSARC"] == NSOrderedSame)
            return [title stringByAppendingPathComponent:p].stringByDeletingLastPathComponent;
    }
    return usr;
}

static NSData* list_bytes(char which) {
    if (which == 'P') return [NSData dataWithBytes:"5" length:1];       /* PATCHES: TPPS1 a TPPS5 */
    NSMutableArray* names = [NSMutableArray array];
    for (auto& f : kFiles) if (f.list == which) [names addObject:@(f.name)];
    return [[NSString stringWithFormat:@"%lu\r\n%@", (unsigned long)names.count,
             [names componentsJoinedByString:@"\r\n"]] dataUsingEncoding:NSASCIIStringEncoding];
}

/* Confere a copia e escreve o resultado no log. As tres listas pequenas, se
 * faltarem, entram por NPUA80918-DATA, onde o jogo procura primeiro: a pasta do
 * usuario nunca e' alterada. Devolve nil, ou o que falta. */
static NSString* check_files(NSString* usr, NSString* data_usr) {
    NSFileManager* fm = NSFileManager.defaultManager;
    NSMutableArray<NSString*>* bad = [NSMutableArray array];
    NSMutableSet* known = [NSMutableSet set];
    unsigned good = 0;
    for (auto& f : kFiles) {
        NSString* name = @(f.name), *p = find_ci(usr, name);
        [known addObject:name];
        uint64_t n = file_size(p);
        if (n == f.bytes) { good++; continue; }
        [bad addObject:p ? [NSString stringWithFormat:@"%@ (incompleto: %llu de %llu bytes)", name, n, f.bytes]
                         : [name stringByAppendingString:@" (falta)"]];
    }
    static const struct { const char* name; char which; } lists[] = {
        {"ARCHIVES", 'A'}, {"LOCALIZED_ARCHIVES", 'L'}, {"PATCHES", 'P'}};
    [fm createDirectoryAtPath:data_usr withIntermediateDirectories:YES attributes:nil error:NULL];
    for (auto& l : lists) {
        NSString* name = @(l.name), *ours = [data_usr stringByAppendingPathComponent:name];
        NSData* want = list_bytes(l.which);
        [known addObject:name];
        if (file_size(find_ci(usr, name))) {
            if ([[NSData dataWithContentsOfFile:ours] isEqualToData:want]) [fm removeItemAtPath:ours error:NULL];
            continue;
        }
        fprintf(stderr, "[m10] dados: %s falta em USRDIR; fornecido pelo app%s\n", l.name,
                [want writeToFile:ours atomically:YES] ? "" : " FALHOU");
    }
    fprintf(stderr, "[m10] dados: %u de %zu PSARC completos em %s\n", good, sizeof kFiles / sizeof *kFiles,
            usr.fileSystemRepresentation);
    for (NSString* b in bad) fprintf(stderr, "[m10] dados: %s\n", b.UTF8String);
    unsigned other = 0;
    for (NSString* f in [fm contentsOfDirectoryAtPath:usr error:NULL])
        if (![known containsObject:f.uppercaseString] && other++ < 40)
            fprintf(stderr, "[m10] dados: tambem ha %s\n", f.UTF8String);
    if (!bad.count) return nil;
    NSArray* head = [bad subarrayWithRange:NSMakeRange(0, MIN(bad.count, 5u))];
    return [NSString stringWithFormat:@"A copia do jogo tem %lu arquivo(s) com problema em USRDIR:\n%@%@\n"
            "Copie-os de novo. Toque em Iniciar outra vez para tentar mesmo assim.", (unsigned long)bad.count,
            [head componentsJoinedByString:@"\n"], bad.count > head.count ? @"\n..." : @""];
}

/* ---- VFS ----------------------------------------------------------------- */

/* Fora de Documentos: la' o app Arquivos mostrava os links como copias do jogo. */
static NSString* vfs(NSString* name) {
    NSString* d = [NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject
                   stringByAppendingPathComponent:@"AscensionRecomp/vfs"];
    return name ? [d stringByAppendingPathComponent:name] : d;
}

/* O primeiro M10 usava Documentos/m10 (com os saves) e, por um caminho cortado em
 * 127 bytes, criava uma pasta vazia fora do lugar. rmdir so apaga pasta vazia. */
static void migrate_old_vfs(void) {
    NSFileManager* fm = NSFileManager.defaultManager;
    NSString* old = docs(@"m10");
    const char* was = [old stringByAppendingPathComponent:@"hdd0/game"].fileSystemRepresentation;
    if (strlen(was) > 127 && was[127] != '/' && was[126] != '/') {
        char cut[128];
        memcpy(cut, was, 127); cut[127] = 0;
        if (rmdir(cut) == 0) fprintf(stderr, "[m10] pasta vazia do build anterior removida: %s\n", cut);
    }
    if (![fm fileExistsAtPath:old] || [fm fileExistsAtPath:vfs(nil)]) return;
    [fm createDirectoryAtPath:vfs(nil).stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:NULL];
    NSError* e = nil;
    BOOL ok = [fm moveItemAtPath:old toPath:vfs(nil) error:&e];
    fprintf(stderr, "[m10] Documentos/m10 movida para fora de Documentos: %s\n", ok ? "ok" : e.localizedDescription.UTF8String);
}

/* Monta hdd0/game/NPUA80918 como pasta de links, um por item do titulo, com
 * USRDIR e PARAM.SFO nos nomes exatos que o jogo usa. */
static BOOL mount_title(NSString* title, NSString* usr) {
    NSFileManager* fm = NSFileManager.defaultManager;
    NSString* at = vfs([@"hdd0/game/" stringByAppendingString:kTitle]);
    struct stat st;
    if (lstat(at.fileSystemRepresentation, &st) == 0 && S_ISLNK(st.st_mode)) unlink(at.fileSystemRepresentation);
    if (![fm createDirectoryAtPath:at withIntermediateDirectories:YES attributes:nil error:NULL]) return NO;
    for (NSString* f in [fm contentsOfDirectoryAtPath:at error:NULL]) {
        NSString* p = [at stringByAppendingPathComponent:f];
        if (lstat(p.fileSystemRepresentation, &st) == 0 && S_ISLNK(st.st_mode)) unlink(p.fileSystemRepresentation);
    }
    for (NSString* f in [fm contentsOfDirectoryAtPath:title error:NULL]) {
        NSString* up = f.uppercaseString;
        if ([up isEqualToString:@"USRDIR"] || [up isEqualToString:@"PARAM.SFO"]) continue;
        link_to([title stringByAppendingPathComponent:f], [at stringByAppendingPathComponent:f]);
    }
    return link_to(usr, [at stringByAppendingPathComponent:@"USRDIR"]) &&
           link_to(find_ci(title, @"PARAM.SFO"), [at stringByAppendingPathComponent:@"PARAM.SFO"]) &&
           link_to(at, vfs(@"bdvd/PS3_GAME"));
}

/* Devolve nil se pronto, ou o motivo de nao poder iniciar. */
static NSString* prepare_session(NSString* __strong* out_elf, BOOL anyway) {
    char buf[1024];
    int rc = ARGameFolderBeginGuestSession(buf, sizeof buf);
    if (rc != 0) return @"Escolha primeiro a pasta do jogo (NPUA80918).";
    NSString* title = [NSFileManager.defaultManager stringWithFileSystemRepresentation:buf length:strlen(buf)];
    if (!find_ci(title, @"USRDIR") && find_ci(title.stringByDeletingLastPathComponent, @"PARAM.SFO"))
        title = title.stringByDeletingLastPathComponent;
    NSString* usr = find_usrdir(title);
    if (usr && find_ci(usr.stringByDeletingLastPathComponent, @"PARAM.SFO")) title = usr.stringByDeletingLastPathComponent;
    NSString* why = nil, *elf = nil, *seen = nil;
    if (!usr || !find_ci(title, @"PARAM.SFO")) {
        why = @"A pasta escolhida precisa conter PARAM.SFO e USRDIR.";
    } else {
        for (NSString* dir in @[docs(nil), docs(@"AscensionRecomp"), usr, title]) {
            for (NSString* name in @[@"GOWA.ELF", @"EBOOT.ELF"]) {
                NSString* p = find_ci(dir, name);
                NSString* h = p ? sha256_of(p) : nil;
                if (!h) continue;
                if ([h isEqualToString:@GOWA_ELF_SHA256]) { elf = p; break; }
                seen = [NSString stringWithFormat:@"%@ (sha256 %@...)", p.lastPathComponent, [h substringToIndex:12]];
            }
            if (elf) break;
        }
        if (!elf) why = seen
            ? [NSString stringWithFormat:@"%@ nao e' o ELF de que este app foi compilado (%.12s...). Use o da versao 1.12.", seen, GOWA_ELF_SHA256]
            : @"GOWA.ELF descriptografado nao encontrado. Use \"Importar GOWA.ELF\".";
    }
    if (!why) {
        migrate_old_vfs();
        for (NSString* d in @[@"hdd1", @"hdd0/home/00000001/savedata"])
            [NSFileManager.defaultManager createDirectoryAtPath:vfs(d) withIntermediateDirectories:YES attributes:nil error:NULL];
        if (!mount_title(title, usr)) why = @"Nao consegui montar o VFS do jogo.";
    }
    if (!why) {
        NSString* missing = check_files(usr, vfs(@"hdd0/game/NPUA80918-DATA/USRDIR"));
        if (!anyway) why = missing;
    }
    if (why) { ARGameFolderEndGuestSession(); return why; }

    struct { const char* k; NSString* v; } paths[] = {
        {"PS3_VFS_ROOT", vfs(@"bdvd")}, {"PS3_HDD0_ROOT", vfs(@"hdd0")}, {"PS3_HDD1_ROOT", vfs(@"hdd1")},
        {"PS3_DEV_FLASH", docs(@"dev_flash")},
        {"PS3_BOOT_PATH", @"/dev_hdd0/game/NPUA80918/USRDIR/GOWA.SELF"},
        {"PS3RECOMP_METAL_FRAME_DUMP", docs(@"m10-ultimo-quadro.ppm")},
    };
    for (auto& p : paths) setenv(p.k, p.v.fileSystemRepresentation, 1);
    /* Os mesmos padroes de gowa-pc/scripts/run.sh, a configuracao em que o port
     * de PC chega 'a primeira fase. SPU_INTERP_UNLIFTED e' obrigatorio: o jogo
     * copia fragmentos de codigo SPU em tempo de execucao, e interpretar isso
     * nao e' JIT, logo e' permitido no iOS. */
    static const char* const env[][2] = {
        {"SPU_INTERP_UNLIFTED", "1"}, {"SPURS_PM_OWNS_READY", "1"}, {"GCM_SEMA_ACQUIRE", "1"},
        {"GCM_PARK_RESYNC_MS", "2000000000"}, {"GCM_FLIP_MIN_MS", "250"}, {"GCM_FLIP_PACE_WINDOW", "3"},
        {"SPURS_KERN_THREADS", "6"}, {"SPURS_KERN_PARALLEL", "7,13,14,15,16"},
        {"SPURS_KERN_BUSY_RERUN", "1"}, {"SPURS_KERN_IDLE_SHIFT", "0"},
    };
    for (auto& e : env) setenv(e[0], e[1], 0);
    /* O runtime usa alguns caminhos relativos (saves, caches); o cwd de um app
     * iOS e' "/", que nao e' gravavel. */
    chdir(vfs(nil).fileSystemRepresentation);
    fprintf(stderr, "[m10] jogo=%s\n[m10] elf=%s\n", title.fileSystemRepresentation, elf.fileSystemRepresentation);
    *out_elf = elf;
    return nil;
}

static std::atomic<int> g_guest_state{0};   /* 0 parado, 1 rodando, 2 terminou */
static std::atomic<int> g_guest_rc{0};

/* O jogo pediu para encerrar. exit() num app iOS parece um crash e leva o
 * motivo junto: para-se a thread e a tela diz o que houve. */
static void guest_exit(int32_t rc) {
    g_guest_rc = rc;
    g_guest_state = 2;
    fprintf(stderr, "[m10] o jogo encerrou a si mesmo, codigo %d\n", rc);
    for (;;) sleep(3600);
}

static void* guest_thread(void* arg) {
    pthread_setname_np("gowa.ppu.main");
    char* elf = (char*)arg;
    char name[] = "gowa";
    char* argv[] = {name, elf, NULL};
    g_guest_rc = gowa_guest_main(2, argv);
    g_guest_state = 2;
    fprintf(stderr, "[m10] o jogo retornou %d\n", g_guest_rc.load());
    return NULL;
}

/* ---- interface ----------------------------------------------------------- */

@interface M10MetalView : UIView @end
@implementation M10MetalView
+ (Class)layerClass { return CAMetalLayer.class; }
@end

@interface M10Stick : UIView
@property(nonatomic) int shift;                       /* 16 = esquerdo, 0 = direito */
@end
@implementation M10Stick
- (void)set:(UITouch*)t {
    float x = 0, y = 0;
    if (t) {
        CGPoint p = [t locationInView:self];
        CGFloat r = self.bounds.size.width / 2;
        x = (float)((p.x - r) / r); y = (float)((p.y - r) / r);
    }
    uint32_t v = (uint32_t)stick(x) << 8 | stick(y), old = g_touch_sticks.load();
    while (!g_touch_sticks.compare_exchange_weak(old, (old & ~(0xFFFFu << self.shift)) | v << self.shift)) {}
}
- (void)touchesBegan:(NSSet<UITouch*>*)t withEvent:(UIEvent*)e { [self set:t.anyObject]; }
- (void)touchesMoved:(NSSet<UITouch*>*)t withEvent:(UIEvent*)e { [self set:t.anyObject]; }
- (void)touchesEnded:(NSSet<UITouch*>*)t withEvent:(UIEvent*)e { [self set:nil]; }
- (void)touchesCancelled:(NSSet<UITouch*>*)t withEvent:(UIEvent*)e { [self set:nil]; }
@end

@interface M10Controller : UIViewController <UIDocumentPickerDelegate>
@end
@implementation M10Controller {
    M10MetalView* _metal;
    UIStackView* _menu;
    UILabel* _message;
    UILabel* _hud;
    UIView* _pad;
    BOOL _pickingElf;
    CFTimeInterval _start;
    unsigned _ticks;
    BOOL _warned;
}
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (BOOL)prefersStatusBarHidden { return YES; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }
- (UIRectEdge)preferredScreenEdgesDeferringSystemGestures { return UIRectEdgeAll; }

- (UIButton*)menuButton:(NSString*)title action:(SEL)action {
    UIButtonConfiguration* c = UIButtonConfiguration.filledButtonConfiguration;
    c.title = title;
    UIButton* b = [UIButton buttonWithConfiguration:c primaryAction:nil];
    [b addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    return b;
}

- (void)viewDidLoad {
    [super viewDidLoad];
    self.view.backgroundColor = UIColor.blackColor;
    _metal = [[M10MetalView alloc] initWithFrame:self.view.bounds];
    _metal.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _metal.userInteractionEnabled = NO;
    CAMetalLayer* layer = (CAMetalLayer*)_metal.layer;
    /* Configurada aqui, na main thread; o backend so troca drawableSize. */
    layer.device = MTLCreateSystemDefaultDevice();
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = YES;
    layer.drawableSize = CGSizeMake(1280, 720);
    layer.contentsGravity = kCAGravityResizeAspect;
    layer.backgroundColor = UIColor.blackColor.CGColor;
    [self.view addSubview:_metal];

    _message = [UILabel new];
    _message.textColor = UIColor.whiteColor;
    _message.numberOfLines = 0;
    _message.textAlignment = NSTextAlignmentCenter;
    _message.font = [UIFont systemFontOfSize:14];
    UILabel* head = [UILabel new];
    head.text = @"God of War: Ascension";
    head.textColor = UIColor.whiteColor;
    head.font = [UIFont boldSystemFontOfSize:22];
    head.textAlignment = NSTextAlignmentCenter;
    _menu = [[UIStackView alloc] initWithArrangedSubviews:@[
        head, _message,
        [self menuButton:@"Iniciar" action:@selector(startGame)],
        [self menuButton:@"Escolher pasta NPUA80918" action:@selector(pickFolder)],
        [self menuButton:@"Detectar pasta em Documentos" action:@selector(detectFolder)],
        [self menuButton:@"Importar GOWA.ELF" action:@selector(pickElf)]]];
    _menu.axis = UILayoutConstraintAxisVertical;
    _menu.spacing = 10;
    _menu.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:_menu];

    _hud = [UILabel new];
    _hud.textColor = UIColor.greenColor;
    _hud.backgroundColor = [UIColor colorWithWhite:0 alpha:.5];
    _hud.font = [UIFont monospacedSystemFontOfSize:10 weight:UIFontWeightRegular];
    _hud.numberOfLines = 2;
    _hud.hidden = YES;
    _hud.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:_hud];
    UILayoutGuide* g = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [_menu.centerXAnchor constraintEqualToAnchor:g.centerXAnchor],
        [_menu.centerYAnchor constraintEqualToAnchor:g.centerYAnchor],
        [_menu.widthAnchor constraintEqualToConstant:420],
        [_hud.topAnchor constraintEqualToAnchor:g.topAnchor],
        [_hud.centerXAnchor constraintEqualToAnchor:g.centerXAnchor],
    ]];
    NSDictionary* m = ARGameFolderRestore(NULL);
    _message.text = m ? [NSString stringWithFormat:@"Pasta: %@ (%@ arquivos)", m[@"root_name"], m[@"file_count"]]
                      : @"Escolha a pasta NPUA80918 (PARAM.SFO + USRDIR) e importe o GOWA.ELF 1.12 descriptografado.";
}

- (void)showFolder:(NSDictionary*)m error:(NSError*)e {
    _message.text = m ? [NSString stringWithFormat:@"Pasta: %@ (%@ arquivos, %.1f GB)", m[@"root_name"],
                         m[@"file_count"], [m[@"total_bytes"] doubleValue] / 1e9]
                      : e.localizedDescription;
}
- (void)detectFolder {
    NSError* e = nil;
    NSDictionary* m = ARGameFolderImportLocalDocuments(&e);
    [self showFolder:m error:e];
}
- (void)pick:(NSArray<UTType*>*)types elf:(BOOL)elf {
    _pickingElf = elf;
    UIDocumentPickerViewController* p =
        [[UIDocumentPickerViewController alloc] initForOpeningContentTypes:types asCopy:elf];
    p.delegate = self;
    [self presentViewController:p animated:YES completion:nil];
}
- (void)pickFolder { [self pick:@[UTTypeFolder] elf:NO]; }
- (void)pickElf { [self pick:@[UTTypeItem] elf:YES]; }
- (void)documentPicker:(UIDocumentPickerViewController*)c didPickDocumentsAtURLs:(NSArray<NSURL*>*)urls {
    NSURL* u = urls.firstObject;
    if (!u) return;
    NSError* e = nil;
    if (!_pickingElf) {
        NSDictionary* m = ARGameFolderImport(u, &e);
        [self showFolder:m error:e];
        return;
    }
    if (![sha256_of(u.path) isEqualToString:@GOWA_ELF_SHA256]) {
        _message.text = @"Esse arquivo nao e' o GOWA.ELF 1.12 descriptografado de que o app foi compilado.";
        return;
    }
    NSString* to = docs(@"GOWA.ELF");
    [NSFileManager.defaultManager removeItemAtPath:to error:NULL];
    _message.text = [NSFileManager.defaultManager copyItemAtPath:u.path toPath:to error:&e]
                  ? @"GOWA.ELF importado." : e.localizedDescription;
}

- (void)startGame {
    if (g_guest_state.load()) return;
    NSString* elf = nil;
    NSString* why = prepare_session(&elf, _warned);
    if (why) { _message.text = why; _warned = [why hasPrefix:@"A copia"]; return; }
    [self run:elf];
}

#if TARGET_OS_SIMULATOR
/* CI: o titulo sintetico do ps3recomp, sem nada do jogo, pelo mesmo caminho. */
- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    const char* smoke = getenv("M10_SMOKE_ELF");
    if (smoke && !g_guest_state.load()) [self run:@(smoke)];
    else if (getenv("M10_SMOKE_FOLDER") && !g_guest_state.load()) {
        [self detectFolder];        /* o caminho inteiro do usuario, com uma pasta sintetica */
        [self startGame];           /* avisa dos arquivos sinteticos */
        fprintf(stderr, "[m10] aviso: %s\n", _message.text.UTF8String);
        [self startGame];           /* inicia mesmo assim */
    }
}
#endif

- (void)run:(NSString*)elf {
    if (rsx_metal_backend_set_ios_layer((__bridge void*)_metal.layer) != 0) {
        _message.text = @"Este aparelho nao ofereceu uma camada Metal.";
        ARGameFolderEndGuestSession();
        return;
    }
    cellPad_set_host_adapter(pad_read, pad_rumble);
    g_ps3_guest_exit_hook = guest_exit;
    [AVAudioSession.sharedInstance setCategory:AVAudioSessionCategoryPlayback error:NULL];
    [AVAudioSession.sharedInstance setActive:YES error:NULL];
    UIApplication.sharedApplication.idleTimerDisabled = YES;

    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 64u << 20);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    pthread_attr_set_qos_class_np(&a, QOS_CLASS_USER_INTERACTIVE, 0);
    pthread_t t;
    g_guest_state = 1;
    if (pthread_create(&t, &a, guest_thread, strdup(elf.fileSystemRepresentation)) != 0) {
        g_guest_state = 0;
        _message.text = @"Nao foi possivel criar a thread do jogo.";
        ARGameFolderEndGuestSession();
        return;
    }
    _menu.hidden = YES;
    _hud.hidden = NO;
    _start = CACurrentMediaTime();
    [self buildPad];
    [NSTimer scheduledTimerWithTimeInterval:1 target:self selector:@selector(tick) userInfo:nil repeats:YES];
}

- (void)tick {
    const unsigned shown = ppu_boot_frames_presented(), asked = cellGcm_flip_request_count();
    const unsigned draws = rsx_draw_engine_guest_draws();
    const double t = CACurrentMediaTime() - _start, mem = os_proc_available_memory() / 1048576.0;
    NSString* state = g_guest_state.load() == 2
        ? [NSString stringWithFormat:@"o jogo encerrou (codigo %d), veja m10-log.txt", g_guest_rc.load()] : @"rodando";
    _hud.text = [NSString stringWithFormat:@" %@ %.0fs  quadros %u  flips pedidos %u  draws %u  livre %.0f MB ",
                 state, t, shown, asked, draws, mem];
    if (_ticks++ % 5 == 0)
        fprintf(stderr, "[m10] t=%.0fs quadros=%u flips=%u draws=%u livre=%.0fMB\n", t, shown, asked, draws, mem);
}

/* ---- controles na tela ---- */
- (void)down:(UIButton*)b { g_touch_buttons.fetch_or(1u << b.tag); }
- (void)up:(UIButton*)b { g_touch_buttons.fetch_and(~(1u << b.tag)); }

- (void)buildPad {
    _pad = [[UIView alloc] initWithFrame:self.view.bounds];
    _pad.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _pad.multipleTouchEnabled = YES;
    [self.view addSubview:_pad];
    /* x,y em pontos a partir do canto: x<0 mede da direita, y<0 de baixo. */
    static const struct { const char* label; int bit, x, y, w; } keys[] = {
        {"△", B_TRI, -130, -190, 48}, {"✕", B_CROSS, -130, -90, 48},
        {"□", B_SQUARE, -180, -140, 48}, {"○", B_CIRCLE, -80, -140, 48},
        {"↑", B_UP, 130, -190, 44}, {"↓", B_DOWN, 130, -90, 44},
        {"←", B_LEFT, 82, -140, 44}, {"→", B_RIGHT, 178, -140, 44},
        {"L2", B_L2, 70, 24, 56}, {"L1", B_L1, 140, 24, 56},
        {"R2", B_R2, -70, 24, 56}, {"R1", B_R1, -140, 24, 56},
        {"L3", B_L3, 210, 24, 44}, {"R3", B_R3, -210, 24, 44},
        {"SELECT", B_SELECT, 290, -36, 70}, {"START", B_START, -290, -36, 70},
    };
    const CGSize z = self.view.bounds.size;
    for (auto& k : keys) {
        UIButton* b = [UIButton buttonWithType:UIButtonTypeSystem];
        b.tag = k.bit;
        b.frame = CGRectMake(0, 0, k.w, 44);
        b.center = CGPointMake(k.x < 0 ? z.width + k.x : k.x, k.y < 0 ? z.height + k.y : k.y + 20);
        b.tintColor = UIColor.whiteColor;
        b.backgroundColor = [UIColor colorWithWhite:1 alpha:.15];
        b.layer.cornerRadius = 10;
        [b setTitle:@(k.label) forState:UIControlStateNormal];
        [b addTarget:self action:@selector(down:) forControlEvents:UIControlEventTouchDown | UIControlEventTouchDragEnter];
        [b addTarget:self action:@selector(up:) forControlEvents:UIControlEventTouchUpInside | UIControlEventTouchUpOutside |
             UIControlEventTouchDragExit | UIControlEventTouchCancel];
        [_pad addSubview:b];
    }
    for (int i = 0; i < 2; i++) {
        M10Stick* s = [[M10Stick alloc] initWithFrame:CGRectMake(0, 0, 100, 100)];
        s.shift = i ? 0 : 16;
        s.center = CGPointMake(i ? z.width - 270 : 270, z.height - 120);
        s.backgroundColor = [UIColor colorWithWhite:1 alpha:.1];
        s.layer.cornerRadius = 50;
        [_pad addSubview:s];
    }
    [NSNotificationCenter.defaultCenter addObserverForName:GCControllerDidConnectNotification object:nil
        queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) { self->_pad.hidden = YES; }];
    [NSNotificationCenter.defaultCenter addObserverForName:GCControllerDidDisconnectNotification object:nil
        queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) { self->_pad.hidden = NO; }];
    _pad.hidden = GCController.controllers.count > 0;
}
@end

@interface M10AppDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic, strong) UIWindow* window;
@end
@implementation M10AppDelegate
- (BOOL)application:(UIApplication*)app didFinishLaunchingWithOptions:(NSDictionary*)o {
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController = [M10Controller new];
    [self.window makeKeyAndVisible];
    return YES;
}
@end

int main(int argc, char** argv) {
    @autoreleasepool {
        start_log();
        install_crash_log();
        fprintf(stderr, "[m10] build %s, iOS %s, ELF %s\n", GOWA_BUILD_ID,
                UIDevice.currentDevice.systemVersion.UTF8String, GOWA_ELF_SHA256);
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(M10AppDelegate.class));
    }
}
