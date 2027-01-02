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
#include <algorithm>
#include <atomic>
#include <execinfo.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <mach/mach.h>
#include <os/proc.h>
#include <pthread.h>
#include <signal.h>
#include <sys/stat.h>
#include <unistd.h>
#include <string>
#include <utility>
#include <vector>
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

/* Os shaders e a lista de pipelines que o jogo ja' pediu, em Documentos/shaders:
 * na abertura seguinte o backend monta todos enquanto o jogo carrega. Fica a'
 * vista de proposito, para copiar entre aparelhos e sobreviver a uma
 * reinstalacao. Nao tem nada da GPU, so' o texto MSL e o estado de desenho. */
static NSString* shader_cache_dir(void) {
    NSString* dir = docs(@"shaders");
    [NSFileManager.defaultManager createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:NULL];
    return dir;
}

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
        {"PS3RECOMP_METAL_FRAME_DUMP_MS", @"3000"},
        {"PS3RECOMP_METAL_SHADER_CACHE", shader_cache_dir()},
        /* trechos de SPU que ainda caem no interpretador, para traduzi-los no proximo build */
        {"SPU_PIC_CAPTURE", docs(@"m10-spu-pendentes.txt")},
    };
    for (auto& p : paths) setenv(p.k, p.v.fileSystemRepresentation, 1);
    /* Os mesmos padroes de gowa-pc/scripts/run.sh, a configuracao em que o port
     * de PC chega 'a primeira fase. SPU_INTERP_UNLIFTED e' obrigatorio: o jogo
     * copia fragmentos de codigo SPU em tempo de execucao, e interpretar isso
     * nao e' JIT, logo e' permitido no iOS. */
    static const char* const env[][2] = {
        {"SPU_INTERP_UNLIFTED", "1"}, {"SPURS_PM_OWNS_READY", "1"}, {"GCM_SEMA_ACQUIRE", "1"},
        {"GCM_PARK_RESYNC_MS", "2000000000"}, {"GCM_FLIP_MIN_MS", "250"}, {"GCM_FLIP_PACE_WINDOW", "3"},
        {"GCM_FLIP_CAP_HZ", "60"},
        /* Seis, como as SPUs do console. Uma thread para cada uma das 18 filas foi
         * testada: o jogo chegou a pedir memoria de video alem dos 256 MB e a travar
         * (4 de 6 corridas no Linux; com seis, nenhuma). Causa ainda aberta. */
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

/* O controle na tela. Uma view so, que recebe todos os toques: assim o dedo
 * desliza de um botao a outro, o direcional aceita diagonais e cada analogico
 * segue o dedo que o segurou, mesmo fora do circulo. */
struct PadItem { int bit; CGPoint c; CGFloat r; CALayer* layer; };
struct PadStick { int shift; CGPoint c, origin; CGFloat r; CAShapeLayer *base, *knob; UITouch* held; };

@interface M10Pad : UIView
- (void)releaseAll;
@end
@implementation M10Pad {
    std::vector<PadItem> _items;
    PadStick _stick[2];
    CGPoint _dpad; CGFloat _dpadR;
    CAShapeLayer* _arrows[4];                         /* cima, direita, baixo, esquerda */
    NSMutableSet<UITouch*>* _touches;
    uint32_t _down;
    CGRect _laidOut;
    UIImpactFeedbackGenerator* _tap;
}
- (instancetype)initWithFrame:(CGRect)f {
    self = [super initWithFrame:f];
    self.multipleTouchEnabled = YES;
    self.backgroundColor = UIColor.clearColor;
    _touches = [NSMutableSet new];
    _tap = [[UIImpactFeedbackGenerator alloc] initWithStyle:UIImpactFeedbackStyleLight];
    return self;
}

- (CAShapeLayer*)shape:(UIBezierPath*)path fill:(CGFloat)fill line:(CGFloat)line {
    CAShapeLayer* l = [CAShapeLayer layer];
    l.path = path.CGPath;
    l.fillColor = [UIColor colorWithWhite:0 alpha:fill].CGColor;
    l.strokeColor = [UIColor colorWithWhite:1 alpha:line].CGColor;
    l.lineWidth = 1.5;
    l.contentsScale = self.traitCollection.displayScale;
    [self.layer addSublayer:l];
    return l;
}
- (void)label:(NSString*)t size:(CGFloat)size color:(UIColor*)c in:(CALayer*)l box:(CGSize)box {
    CATextLayer* x = [CATextLayer layer];
    UIFont* f = [UIFont systemFontOfSize:size weight:UIFontWeightSemibold];
    x.font = (__bridge CFTypeRef)f;
    x.fontSize = size;
    x.string = t;
    x.alignmentMode = kCAAlignmentCenter;
    x.foregroundColor = c.CGColor;
    x.contentsScale = self.traitCollection.displayScale;
    x.frame = CGRectMake(-box.width / 2, -f.lineHeight / 2, box.width, f.lineHeight);
    [l addSublayer:x];
}
- (void)key:(NSString*)t bit:(int)bit at:(CGPoint)c size:(CGSize)z {
    CAShapeLayer* l = [self shape:[UIBezierPath bezierPathWithRoundedRect:
        CGRectMake(-z.width / 2, -z.height / 2, z.width, z.height) cornerRadius:z.height / 2] fill:.28 line:.45];
    l.position = c;
    [self label:t size:z.height * .42 color:[UIColor colorWithWhite:1 alpha:.85] in:l box:z];
    _items.push_back({bit, c, MAX(z.width, z.height) / 2, l});
}
/* Os quatro simbolos em traco, nas cores do controle original. */
- (void)face:(int)bit at:(CGPoint)c radius:(CGFloat)r {
    CAShapeLayer* l = [self shape:[UIBezierPath bezierPathWithOvalInRect:CGRectMake(-r, -r, 2 * r, 2 * r)] fill:.28 line:.4];
    l.position = c;
    UIBezierPath* p = [UIBezierPath bezierPath];
    const CGFloat k = r * .38;
    UIColor* tint;
    if (bit == B_TRI) {
        [p moveToPoint:CGPointMake(0, -k * 1.1)]; [p addLineToPoint:CGPointMake(k * 1.1, k * .8)];
        [p addLineToPoint:CGPointMake(-k * 1.1, k * .8)]; [p closePath];
        tint = [UIColor colorWithRed:.45 green:.9 blue:.75 alpha:.95];
    } else if (bit == B_CIRCLE) {
        p = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(-k, -k, 2 * k, 2 * k)];
        tint = [UIColor colorWithRed:1 green:.5 blue:.5 alpha:.95];
    } else if (bit == B_CROSS) {
        [p moveToPoint:CGPointMake(-k, -k)]; [p addLineToPoint:CGPointMake(k, k)];
        [p moveToPoint:CGPointMake(k, -k)]; [p addLineToPoint:CGPointMake(-k, k)];
        tint = [UIColor colorWithRed:.6 green:.75 blue:1 alpha:.95];
    } else {
        p = [UIBezierPath bezierPathWithRect:CGRectMake(-k, -k, 2 * k, 2 * k)];
        tint = [UIColor colorWithRed:1 green:.65 blue:.9 alpha:.95];
    }
    CAShapeLayer* m = [CAShapeLayer layer];
    m.path = p.CGPath; m.fillColor = nil; m.strokeColor = tint.CGColor;
    m.lineWidth = 2.5; m.lineCap = kCALineCapRound; m.lineJoin = kCALineJoinRound;
    [l addSublayer:m];
    _items.push_back({bit, c, r, l});
}

- (void)layoutSubviews {
    [super layoutSubviews];
    const UIEdgeInsets in = self.safeAreaInsets;
    const CGRect b = self.bounds;
    const CGRect now = CGRectMake(in.left, in.right, b.size.width, b.size.height);
    if (CGRectEqualToRect(now, _laidOut)) return;
    _laidOut = now;
    [self releaseAll];
    self.layer.sublayers = nil;
    _items.clear();

    /* Desenhado para 400 pt de altura; em telas maiores cresce ate' 1,35x. */
    const CGFloat W = b.size.width, H = b.size.height, k = MIN(H / 400, 1.35);
    const CGFloat lx = MAX(in.left, 16) + 72 * k, rx = W - MAX(in.right, 16) - 72 * k;
    const CGFloat low = H - 84 * k;
    const CGSize trig = CGSizeMake(84 * k, 36 * k), small = CGSizeMake(44 * k, 30 * k), pill = CGSizeMake(70 * k, 26 * k);
    [self key:@"L2" bit:B_L2 at:CGPointMake(lx, 30 * k) size:trig];
    [self key:@"L1" bit:B_L1 at:CGPointMake(lx, 76 * k) size:trig];
    [self key:@"R2" bit:B_R2 at:CGPointMake(rx, 30 * k) size:trig];
    [self key:@"R1" bit:B_R1 at:CGPointMake(rx, 76 * k) size:trig];
    [self key:@"L3" bit:B_L3 at:CGPointMake(lx + 100 * k, H - 30 * k) size:small];
    [self key:@"R3" bit:B_R3 at:CGPointMake(rx - 100 * k, H - 30 * k) size:small];
    [self key:@"SELECT" bit:B_SELECT at:CGPointMake(W / 2 - 46 * k, H - 24 * k) size:pill];
    [self key:@"START" bit:B_START at:CGPointMake(W / 2 + 46 * k, H - 24 * k) size:pill];

    const CGPoint f = CGPointMake(rx - 2 * k, 180 * k);
    const CGFloat d = 45 * k, r = 27 * k;
    [self face:B_TRI at:CGPointMake(f.x, f.y - d) radius:r];
    [self face:B_CROSS at:CGPointMake(f.x, f.y + d) radius:r];
    [self face:B_SQUARE at:CGPointMake(f.x - d, f.y) radius:r];
    [self face:B_CIRCLE at:CGPointMake(f.x + d, f.y) radius:r];

    /* Direcional: uma cruz inteira; a seta acende conforme a direcao. */
    _dpad = CGPointMake(lx, 174 * k); _dpadR = 54 * k;
    const CGFloat a = 18 * k, R = _dpadR;
    UIBezierPath* cross = [UIBezierPath bezierPath];
    const CGPoint pts[] = {{-a,-R},{a,-R},{a,-a},{R,-a},{R,a},{a,a},{a,R},{-a,R},{-a,a},{-R,a},{-R,-a},{-a,-a}};
    [cross moveToPoint:pts[0]];
    for (int i = 1; i < 12; i++) [cross addLineToPoint:pts[i]];
    [cross closePath];
    CAShapeLayer* body = [self shape:cross fill:.28 line:.4];
    body.lineJoin = kCALineJoinRound;
    body.position = _dpad;
    for (int i = 0; i < 4; i++) {
        UIBezierPath* t = [UIBezierPath bezierPath];
        const CGFloat u = 7 * k, at = R - 16 * k;
        [t moveToPoint:CGPointMake(0, -at - u)]; [t addLineToPoint:CGPointMake(u, -at + u * .6)];
        [t addLineToPoint:CGPointMake(-u, -at + u * .6)]; [t closePath];
        _arrows[i] = [CAShapeLayer layer];
        _arrows[i].path = t.CGPath;
        _arrows[i].fillColor = [UIColor colorWithWhite:1 alpha:.6].CGColor;
        _arrows[i].transform = CATransform3DMakeRotation(i * M_PI_2, 0, 0, 1);
        [body addSublayer:_arrows[i]];
    }

    for (int i = 0; i < 2; i++) {
        PadStick& s = _stick[i];
        s.shift = i ? 0 : 16;
        s.r = 54 * k;
        s.c = s.origin = CGPointMake(i ? rx : lx, low + 12 * k);
        s.held = nil;
        s.base = [self shape:[UIBezierPath bezierPathWithOvalInRect:CGRectMake(-s.r, -s.r, 2 * s.r, 2 * s.r)] fill:.2 line:.35];
        const CGFloat q = 25 * k;
        s.knob = [self shape:[UIBezierPath bezierPathWithOvalInRect:CGRectMake(-q, -q, 2 * q, 2 * q)] fill:0 line:.6];
        s.knob.fillColor = [UIColor colorWithWhite:1 alpha:.28].CGColor;
        s.base.position = s.knob.position = s.c;
    }
}

- (void)move:(PadStick&)s to:(const CGPoint*)p {
    CGFloat x = 0, y = 0;
    if (p) {
        x = (p->x - s.origin.x) / s.r; y = (p->y - s.origin.y) / s.r;
        const CGFloat n = hypot(x, y);
        if (n > 1) { x /= n; y /= n; }
    }
    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    s.base.position = s.origin;
    s.knob.position = CGPointMake(s.origin.x + x * s.r, s.origin.y + y * s.r);
    [CATransaction commit];
    /* O curso util chega ao maximo um pouco antes da borda. */
    uint32_t v = (uint32_t)stick((float)(x * 1.12)) << 8 | stick((float)(y * 1.12)), old = g_touch_sticks.load();
    while (!g_touch_sticks.compare_exchange_weak(old, (old & ~(0xFFFFu << s.shift)) | v << s.shift)) {}
}

/* Os botoes sao o conjunto do que esta' sob os dedos agora. */
- (void)refresh {
    uint32_t b = 0;
    for (UITouch* t in _touches) {
        const CGPoint p = [t locationInView:self];
        const PadItem* best = nullptr;
        CGFloat near = 1e9;
        for (const PadItem& i : _items) {
            const CGFloat n = hypot(p.x - i.c.x, p.y - i.c.y);
            if (n < i.r + 12 && n < near) { near = n; best = &i; }
        }
        if (best) { b |= 1u << best->bit; continue; }
        const CGFloat x = p.x - _dpad.x, y = p.y - _dpad.y, n = hypot(x, y);
        if (n > 8 && n < _dpadR + 16) {
            if (y < -n * .38) b |= 1u << B_UP;
            if (x >  n * .38) b |= 1u << B_RIGHT;
            if (y >  n * .38) b |= 1u << B_DOWN;
            if (x < -n * .38) b |= 1u << B_LEFT;
        }
    }
    if (b & ~_down) [_tap impactOccurred];
    _down = b;
    g_touch_buttons = b;
    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    for (const PadItem& i : _items)
        ((CAShapeLayer*)i.layer).fillColor = (b >> i.bit & 1)
            ? [UIColor colorWithWhite:1 alpha:.45].CGColor : [UIColor colorWithWhite:0 alpha:.28].CGColor;
    for (int i = 0; i < 4; i++)
        _arrows[i].fillColor = [UIColor colorWithWhite:1 alpha:(b >> (B_UP + i) & 1) ? 1 : .6].CGColor;
    [CATransaction commit];
}
- (void)releaseAll {
    [_touches removeAllObjects];
    for (PadStick& s : _stick) { s.held = nil; s.origin = s.c; if (s.base) [self move:s to:nullptr]; }
    if (_arrows[0]) [self refresh];
    g_touch_buttons = 0;
    g_touch_sticks = 0x80808080u;
}
- (void)touchesBegan:(NSSet<UITouch*>*)ts withEvent:(UIEvent*)e {
    for (UITouch* t in ts) {
        const CGPoint p = [t locationInView:self];
        bool stick = false;
        for (PadStick& s : _stick) {
            if (s.held || hypot(p.x - s.c.x, p.y - s.c.y) > s.r + 14) continue;
            /* Comeca em zero sob o dedo: pousar fora do centro nao empurra. */
            s.held = t; s.origin = p; stick = true;
            [self move:s to:&p];
            break;
        }
        if (!stick) [_touches addObject:t];
    }
    [self refresh];
}
- (void)touchesMoved:(NSSet<UITouch*>*)ts withEvent:(UIEvent*)e {
    for (PadStick& s : _stick)
        if (s.held && [ts containsObject:s.held]) {
            const CGPoint p = [s.held locationInView:self];
            [self move:s to:&p];
        }
    [self refresh];
}
- (void)touchesEnded:(NSSet<UITouch*>*)ts withEvent:(UIEvent*)e {
    for (PadStick& s : _stick)
        if (s.held && [ts containsObject:s.held]) { s.held = nil; s.origin = s.c; [self move:s to:nullptr]; }
    [_touches minusSet:ts];
    [self refresh];
}
- (void)touchesCancelled:(NSSet<UITouch*>*)ts withEvent:(UIEvent*)e { [self touchesEnded:ts withEvent:e]; }
@end

/* As threads que mais gastam CPU, para o log dizer onde o quadro demora. */
static void log_threads(void) {
    thread_act_array_t list; mach_msg_type_number_t n = 0;
    if (task_threads(mach_task_self(), &list, &n) != KERN_SUCCESS) return;
    std::vector<std::pair<int, std::string>> top;
    for (unsigned i = 0; i < n; i++) {
        thread_extended_info_data_t x; mach_msg_type_number_t c = THREAD_EXTENDED_INFO_COUNT;
        if (thread_info(list[i], THREAD_EXTENDED_INFO, (thread_info_t)&x, &c) == KERN_SUCCESS && x.pth_cpu_usage > 20)
            top.push_back({x.pth_cpu_usage / 10, x.pth_name[0] ? x.pth_name : "sem nome"});
        mach_port_deallocate(mach_task_self(), list[i]);
    }
    vm_deallocate(mach_task_self(), (vm_address_t)list, n * sizeof *list);
    std::sort(top.rbegin(), top.rend());
    fprintf(stderr, "[m10] cpu:");
    for (size_t i = 0; i < top.size() && i < 10; i++) fprintf(stderr, " %s=%d%%", top[i].second.c_str(), top[i].first);
    fprintf(stderr, " (%u threads)\n", n);
}

@interface M10Controller : UIViewController <UIDocumentPickerDelegate>
@end
@implementation M10Controller {
    M10MetalView* _metal;
    UIStackView* _menu;
    UILabel* _message;
    UILabel* _hud;
    M10Pad* _pad;
    UIButton* _menuButton;
    UIView* _panel;
    UIButton *_padToggle, *_infoToggle;
    unsigned _lastShown;
    BOOL _showInfo, _hidePad, _ended;
    BOOL _pickingElf;
    CFTimeInterval _start;
    unsigned _ticks;
    unsigned _shaderNote;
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
    _hud.textColor = [UIColor colorWithWhite:1 alpha:.8];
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
        [_hud.topAnchor constraintEqualToAnchor:g.topAnchor constant:50],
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
    _showInfo = [NSUserDefaults.standardUserDefaults boolForKey:@"m10.info"];
    _hidePad = [NSUserDefaults.standardUserDefaults boolForKey:@"m10.semControle"];
    _start = CACurrentMediaTime();
    [self buildPad];
    [self buildPanel];
    [self applyChoices];
    [NSTimer scheduledTimerWithTimeInterval:1 target:self selector:@selector(tick) userInfo:nil repeats:YES];
}

- (void)tick {
    const unsigned shown = ppu_boot_frames_presented(), asked = cellGcm_flip_request_count();
    const unsigned draws = rsx_draw_engine_guest_draws();
    const double t = CACurrentMediaTime() - _start, mem = os_proc_available_memory() / 1048576.0;
    const unsigned fps = shown - _lastShown;
    _lastShown = shown;
    _ended = g_guest_state.load() == 2;
    _hud.text = _ended
        ? [NSString stringWithFormat:@"  O jogo encerrou (codigo %d). Detalhes em m10-log.txt  ", g_guest_rc.load()]
        : [NSString stringWithFormat:@"  %u q/s   %u desenhos   %.0f MB livres  ", fps, draws, mem];
    rsx_metal_engine_stats m;
    rsx_metal_backend_engine_stats(&m);
    /* So' quando a espera aparece: a tela para enquanto o quadro aguarda. */
    const bool compiling = !_ended && m.pipelines_pending > 0 && (fps == 0 || m.pipelines_warmed > m.pipelines_warm_hits);
    if (compiling)
        _hud.text = [NSString stringWithFormat:@"  Preparando shaders: faltam %u de %u  ", m.pipelines_pending, m.pipelines];
    /* Ao terminar, diz quantos ficaram prontos por alguns segundos. */
    if (compiling && m.pipelines_warmed) _shaderNote = 6;
    const bool done = !_ended && !compiling && _shaderNote > 0;
    if (done) {
        _shaderNote--;
        _hud.text = [NSString stringWithFormat:@"  Shaders prontos: %u (guardados em Documents/shaders)  ", m.pipelines];
    }
    _hud.hidden = !(_showInfo || _ended || compiling || done);
    if (_ticks++ % 5) return;
    static rsx_metal_engine_stats was;
    fprintf(stderr, "[m10] t=%.0fs quadros=%u (%u/s) flips=%u draws=%u livre=%.0fMB | metal: %u passes, "
            "%u esperas da GPU (%.0f ms), %u envios antecipados, %u conversoes, %u texturas, %u erros | "
            "shaders: %u (%u do cache), %u pipelines (%u preparados na abertura, %u deles usados), %u pendentes, %.0f ms esperando\n", t, shown, fps, asked, draws, mem,
            m.passes - was.passes, m.waits - was.waits, (m.wait_us - was.wait_us) / 1000.0, m.early - was.early,
            m.conversions - was.conversions, m.objects, m.gpu_errors,
            m.programs, m.programs_cached, m.pipelines, m.pipelines_warmed, m.pipelines_warm_hits, m.pipelines_pending,
            (m.compile_wait_us - was.compile_wait_us) / 1000.0);
    was = m;
    log_threads();
}

/* ---- controles na tela ---- */
- (void)buildPad {
    _pad = [[M10Pad alloc] initWithFrame:self.view.bounds];
    _pad.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    [self.view addSubview:_pad];
    for (NSNotificationName n in @[GCControllerDidConnectNotification, GCControllerDidDisconnectNotification])
        [NSNotificationCenter.defaultCenter addObserverForName:n object:nil queue:NSOperationQueue.mainQueue
            usingBlock:^(NSNotification*) { [self applyChoices]; }];
}

/* ---- menu durante o jogo ---- */
- (void)buildPanel {
    UILayoutGuide* g = self.view.safeAreaLayoutGuide;
    UIButtonConfiguration* c = UIButtonConfiguration.plainButtonConfiguration;
    c.image = [UIImage systemImageNamed:@"ellipsis.circle"
                      withConfiguration:[UIImageSymbolConfiguration configurationWithPointSize:20]];
    c.baseForegroundColor = [UIColor colorWithWhite:1 alpha:.55];
    _menuButton = [UIButton buttonWithConfiguration:c primaryAction:nil];
    _menuButton.accessibilityLabel = @"Menu";
    [_menuButton addTarget:self action:@selector(openPanel) forControlEvents:UIControlEventTouchUpInside];
    _menuButton.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:_menuButton];

    _panel = [[UIView alloc] initWithFrame:self.view.bounds];
    _panel.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _panel.backgroundColor = [UIColor colorWithWhite:0 alpha:.7];
    _panel.hidden = YES;
    UILabel* head = [UILabel new];
    head.text = @"God of War: Ascension";
    head.textColor = UIColor.whiteColor;
    head.font = [UIFont boldSystemFontOfSize:20];
    head.textAlignment = NSTextAlignmentCenter;
    UILabel* note = [UILabel new];
    note.text = @"O jogo continua rodando por tras deste menu.";
    note.textColor = [UIColor colorWithWhite:1 alpha:.6];
    note.font = [UIFont systemFontOfSize:13];
    note.textAlignment = NSTextAlignmentCenter;
    _padToggle = [self menuButton:@" " action:@selector(togglePad)];
    _infoToggle = [self menuButton:@" " action:@selector(toggleInfo)];
    UIButton* quit = [self menuButton:@"Sair do jogo" action:@selector(askQuit)];
    UIButtonConfiguration* q = quit.configuration;
    q.baseBackgroundColor = UIColor.systemRedColor;
    quit.configuration = q;
    UIStackView* v = [[UIStackView alloc] initWithArrangedSubviews:@[
        head, note, [self menuButton:@"Continuar" action:@selector(closePanel)], _padToggle, _infoToggle, quit]];
    v.axis = UILayoutConstraintAxisVertical;
    v.spacing = 10;
    v.translatesAutoresizingMaskIntoConstraints = NO;
    [_panel addSubview:v];
    [self.view addSubview:_panel];
    [NSLayoutConstraint activateConstraints:@[
        [_menuButton.topAnchor constraintEqualToAnchor:g.topAnchor constant:4],
        [_menuButton.centerXAnchor constraintEqualToAnchor:g.centerXAnchor],
        [_menuButton.widthAnchor constraintEqualToConstant:48],
        [_menuButton.heightAnchor constraintEqualToConstant:44],
        [v.centerXAnchor constraintEqualToAnchor:_panel.centerXAnchor],
        [v.centerYAnchor constraintEqualToAnchor:_panel.centerYAnchor],
        [v.widthAnchor constraintEqualToConstant:320],
    ]];
}
- (void)title:(NSString*)t of:(UIButton*)b {
    UIButtonConfiguration* c = b.configuration;
    c.title = t;
    c.baseBackgroundColor = [UIColor colorWithWhite:.25 alpha:1];
    b.configuration = c;
}
- (void)applyChoices {
    const BOOL hide = _hidePad || GCController.controllers.count > 0;
    if (hide && !_pad.hidden) [_pad releaseAll];
    _pad.hidden = hide;
    _hud.hidden = !(_showInfo || _ended);
    [self title:_hidePad ? @"Mostrar controles na tela" : @"Ocultar controles na tela" of:_padToggle];
    [self title:_showInfo ? @"Ocultar desempenho" : @"Mostrar desempenho" of:_infoToggle];
}
- (void)openPanel { [_pad releaseAll]; _panel.hidden = NO; }
- (void)closePanel { _panel.hidden = YES; }
- (void)togglePad {
    _hidePad = !_hidePad;
    [NSUserDefaults.standardUserDefaults setBool:_hidePad forKey:@"m10.semControle"];
    [self applyChoices];
}
- (void)toggleInfo {
    _showInfo = !_showInfo;
    [NSUserDefaults.standardUserDefaults setBool:_showInfo forKey:@"m10.info"];
    [self applyChoices];
}
- (void)askQuit {
    UIAlertController* a = [UIAlertController alertControllerWithTitle:@"Sair do jogo?"
        message:@"O que nao foi salvo desde o ultimo ponto de controle sera' perdido. Nao saia enquanto o jogo estiver salvando."
        preferredStyle:UIAlertControllerStyleAlert];
    [a addAction:[UIAlertAction actionWithTitle:@"Cancelar" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"Sair" style:UIAlertActionStyleDestructive
                                        handler:^(UIAlertAction*) { [self quit]; }]];
    [self presentViewController:a animated:YES completion:nil];
}
/* O jogo nao tem como ser desmontado e iniciado de novo no mesmo processo, e
 * exit() rodaria destrutores com dezenas de threads dele ainda em uso. */
- (void)quit {
    fprintf(stderr, "[m10] encerrado pelo usuario\n");
    fflush(NULL);
    [NSUserDefaults.standardUserDefaults synchronize];
    ARGameFolderEndGuestSession();
    _exit(0);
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
