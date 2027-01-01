/* SSSS2iOS / COSMOS — original vector art, native typography on iOS.
 * Included into launcher_ui.cpp inside namespace launcher.
 * All buttons use the real upstream launcher model and hit rectangles. */
namespace cosmos {
static constexpr Color ink{8,12,27,255}, pearl{247,240,222,255}, gold{242,199,114,255};
static constexpr Color muted{160,177,205,255}, aqua{106,219,213,255}, amber{255,179,98,255};
static constexpr Color shadow{10,17,38,232};
static uint32_t rng(uint32_t &s){s^=s<<13;s^=s>>17;s^=s<<5;return s;}
static void line(Canvas&c,int x0,int y0,int x1,int y1,int t,Color col){
    int dx=std::abs(x1-x0),dy=-std::abs(y1-y0),sx=x0<x1?1:-1,sy=y0<y1?1:-1,err=dx+dy;
    for(;;){c.fill({x0-t/2,y0-t/2,t,t},col);if(x0==x1&&y0==y1)break;int e=2*err;if(e>=dy){err+=dy;x0+=sx;}if(e<=dx){err+=dx;y0+=sy;}}
}
static void ring(Canvas&c,float x,float y,float r,int t,Color col){
    const int steps=120;
    int lx=int(x+r),ly=int(y);
    for(int i=1;i<=steps;i++){double a=i*6.283185307179586/steps;int nx=int(x+r*std::cos(a)),ny=int(y+r*std::sin(a));line(c,lx,ly,nx,ny,t,col);lx=nx;ly=ny;}
}
static void emblem(Canvas&c,int cx,int cy,int r){
    const int t=std::max(1,r/110);
    ring(c,cx,cy,r,t,{231,192,110,92});
    ring(c,cx,cy,r*0.86f,t,{231,192,110,105});
    ring(c,cx,cy,r*0.59f,t,{104,155,235,105});
    for(int i=0;i<24;i++){
        double a=i*6.283185307179586/24;
        int a0=(i%2==0?int(r*.88):int(r*.94));
        line(c,cx+int(a0*std::cos(a)),cy+int(a0*std::sin(a)),cx+int(r*std::cos(a)),cy+int(r*std::sin(a)),t,{234,196,116,135});
    }
    // Pegasus-inspired twin wings, a central crest, and a falling star.
    const int crest[][2]={{0,-44},{17,-15},{10,26},{0,43},{-10,26},{-17,-15},{0,-44}};
    auto pt=[&](int a,int b){return std::pair<int,int>{cx+a*r/100,cy+b*r/100};};
    auto seg=[&](int a,int b,int d,int e,Color co,int wt){auto p=pt(a,b),q=pt(d,e);line(c,p.first,p.second,q.first,q.second,wt,co);};
    for(int i=1;i<7;i++)seg(crest[i-1][0],crest[i-1][1],crest[i][0],crest[i][1],gold,t*2);
    for(int side:{-1,1}){
        const int wing[][2]={{14,10},{31,-5},{43,-25},{62,-40},{53,-11},{76,-30},{62,3},{44,20},{21,30},{14,10}};
        for(int i=1;i<10;i++)seg(side*wing[i-1][0],wing[i-1][1],side*wing[i][0],wing[i][1],{244,202,126,225},t*2);
        seg(side*19,12,side*56,-15,{255,232,170,150},t);
        seg(side*24,23,side*60,0,{255,232,170,130},t);
    }
    seg(0,-72,0,-54,gold,t);seg(-9,-63,9,-63,gold,t);
    seg(0,54,0,70,gold,t);seg(-8,62,8,62,gold,t);
}
static void background(Canvas&c,bool wide){
    const int w=c.width(),h=c.height();if(w<1||h<1)return;
    // Cached procedural nebula: independent of game files, no external assets.
    static std::vector<uint8_t> cache;
    static int cw=0,ch=0;static bool cb=false;
    if(cw!=w||ch!=h||cb!=c.bgra()||cache.empty()){
        cw=w;ch=h;cb=c.bgra();
        cache.resize(size_t(w)*size_t(h)*4);
        for(int y=0;y<h;y++)for(int x=0;x<w;x++){
            float u=float(x)/w,v=float(y)/h;
            float dx=u-(wide?.77f:.57f),dy=v-(wide?.46f:.33f);
            float g=std::max(0.f,1.f-2.3f*dx*dx-4.1f*dy*dy);
            float ribbon=std::max(0.f,1.f-9.f*std::abs(v-.28f-.18f*u));
            float edge=std::max(0.f,1.f-1.1f*((u-.5f)*(u-.5f)+(v-.5f)*(v-.5f)));
            int r=int((5+17*g+10*ribbon)*edge),gg=int((9+23*g+7*ribbon)*edge),bl=int((22+53*g+18*ribbon)*edge);
            auto *p=&cache[(size_t(y)*w+x)*4];p[0]=cb?bl:r;p[1]=gg;p[2]=cb?r:bl;p[3]=255;
        }
    }
    std::memcpy(c.mutable_pixels(),cache.data(),cache.size());
    uint32_t seed=0x53535353u;
    const int starCount=int(std::min<int64_t>(300,std::max<int64_t>(60,int64_t(w)*h/9000)));
    for(int i=0;i<starCount;i++){
        int x=int(rng(seed)%uint32_t(w)),y=int(rng(seed)%uint32_t(h)),a=35+int(rng(seed)%125);
        int t=(i%13==0)?std::max(1,w/750):1;
        c.fill({x,y,t,t},{181,209,255,uint8_t(a)});
        if(i%31==0){c.fill({x-2,y,5,1},{211,225,255,80});c.fill({x,y-2,1,5},{211,225,255,80});}
    }
    const int cx=wide?w*77/100:w/2,cy=wide?h*48/100:h*33/100; // portrait: between the texts and the buttons
    const int r=std::min(wide?w*21/100:w*36/100,wide?h*40/100:h*14/100);
    if(r>10)emblem(c,cx,cy,r);
    // Observatory grid and fine gold horizon.
    for(int k=0;k<4;k++){
        int x=wide?w*53/100:w*12/100;int yy=h*(k+1)/6;
        line(c,x,yy,w-1,yy+h/9,1,{112,146,205,21});
    }
}
class Type {
    Canvas &c;
#if defined(__APPLE__) && TARGET_OS_IOS
    CGContextRef ctx=nullptr;
#endif
public:
    explicit Type(Canvas &v):c(v){
#if defined(__APPLE__) && TARGET_OS_IOS
        CGColorSpaceRef cs=CGColorSpaceCreateDeviceRGB();
        CGBitmapInfo bi=static_cast<CGBitmapInfo>(c.bgra()?(kCGBitmapByteOrder32Little|kCGImageAlphaPremultipliedFirst):(kCGBitmapByteOrder32Big|kCGImageAlphaPremultipliedLast));
        ctx=CGBitmapContextCreate(c.mutable_pixels(),c.width(),c.height(),8,size_t(c.width())*4,cs,bi);
        CGColorSpaceRelease(cs);
        if(ctx){CGContextSetShouldAntialias(ctx,true);CGContextSetAllowsAntialiasing(ctx,true);CGContextSetTextMatrix(ctx,CGAffineTransformIdentity);}
#endif
    }
    ~Type(){
#if defined(__APPLE__) && TARGET_OS_IOS
        if(ctx)CGContextRelease(ctx);
#endif
    }
    void text(int x,int y,int w,int px,const std::string &str,Color col,bool strong=false,bool center=false){
        if(w<4||px<5||str.empty())return;
#if defined(__APPLE__) && TARGET_OS_IOS
        if(ctx){
            CFStringRef v=CFStringCreateWithBytes(kCFAllocatorDefault,reinterpret_cast<const UInt8*>(str.data()),str.size(),kCFStringEncodingUTF8,false);
            if(!v)return;
            CTFontRef font=CTFontCreateWithName(strong?CFSTR("AvenirNext-DemiBold"):CFSTR("AvenirNext-Medium"),px,nullptr);
            CGFloat comp[]={col.r/255.0,col.g/255.0,col.b/255.0,col.a/255.0};
            CGColorSpaceRef cs=CGColorSpaceCreateDeviceRGB();CGColorRef color=CGColorCreate(cs,comp);CGColorSpaceRelease(cs);
            const void *keys[]={kCTFontAttributeName,kCTForegroundColorAttributeName};
            const void *values[]={font,color};
            CFDictionaryRef attrs=CFDictionaryCreate(nullptr,keys,values,2,&kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
            CFAttributedStringRef a=CFAttributedStringCreate(nullptr,v,attrs);
            CTLineRef l=CTLineCreateWithAttributedString(a);
            double width=CTLineGetTypographicBounds(l,nullptr,nullptr,nullptr);
            if(width>w){CFAttributedStringRef dots=CFAttributedStringCreate(nullptr,CFSTR("…"),attrs);CTLineRef token=CTLineCreateWithAttributedString(dots);CTLineRef cut=CTLineCreateTruncatedLine(l,w,kCTLineTruncationEnd,token);if(cut){CFRelease(l);l=cut;}CFRelease(token);CFRelease(dots);width=CTLineGetTypographicBounds(l,nullptr,nullptr,nullptr);}
            CGContextSaveGState(ctx);CGContextClipToRect(ctx,CGRectMake(x,c.height()-y-px*1.35,w,px*1.35));
            CGContextSetTextPosition(ctx,x+(center?std::max(0.0,(w-width)/2):0),c.height()-y-CTFontGetAscent(font));
            CTLineDraw(l,ctx);CGContextRestoreGState(ctx);
            CFRelease(l);CFRelease(a);CFRelease(attrs);CGColorRelease(color);CFRelease(font);CFRelease(v);
            return;
        }
#endif
        // Portable test fallback. iOS uses full Unicode CoreText above.
        std::string ascii;for(unsigned char a:str)if(a<128)ascii+=char(a);else if((a&0xc0)==0xc0)ascii+='?';
        int sz=std::max(1,px/9),limit=std::max(1,w/(6*sz));
        if(int(ascii.size())>limit)ascii=ascii.substr(0,limit);
        c.text(x+(center?std::max(0,(w-Canvas::text_width(ascii,sz))/2):0),y,ascii,sz,col);
    }
};
static void cut_panel(Canvas&c,Rect b,Color fill,Color edge,int t){
    if(b.w<1||b.h<1)return;
    c.fill(b,fill);
    const int q=std::max(4,std::min(b.h/3,b.w/12));
    line(c,b.x,b.y,b.x+q,b.y,t,edge);line(c,b.x,b.y,b.x,b.y+q,t,edge);
    line(c,b.x+b.w-q,b.y,b.x+b.w-1,b.y,t,edge);line(c,b.x+b.w-1,b.y,b.x+b.w-1,b.y+q,t,edge);
    line(c,b.x,b.y+b.h-1,b.x+q,b.y+b.h-1,t,edge);line(c,b.x,b.y+b.h-q,b.x,b.y+b.h-1,t,edge);
    line(c,b.x+b.w-q,b.y+b.h-1,b.x+b.w-1,b.y+b.h-1,t,edge);line(c,b.x+b.w-1,b.y+b.h-q,b.x+b.w-1,b.y+b.h-1,t,edge);
}
static const char *resolution(int v){static const char*names[]={"480p","720p","1080p","1440p","2160p"};return names[std::clamp(v,0,4)];}
static const char *fps(int v){static const char*names[]={"30","60","120 BETA"};return names[std::clamp(v,0,2)];}
}
void Launcher::layout(int w,int h,int s,int top){
    (void)s;(void)top;
    const bool wide=w>h*1.30;
    const int n=int(buttons_.size());if(!n)return;
    const int margin=std::max(8,int(std::min(w,h)*.065));
    int x=margin,area=wide?int(w*.53)-2*margin:w-2*margin;
    const int upper=wide?int(h*.47):int(h*.48),bottom=h-margin*2;
    columns_=(n>4||wide)?2:1;
    int rows=(n+columns_-1)/columns_;
    const int gap=std::max(4,int(std::min(w,h)*.012)),bw=(area-(columns_-1)*gap)/columns_;
    const int bh=std::max(1,std::min(int(h*.106),(bottom-upper-(rows-1)*gap)/std::max(1,rows)));
    const int y=std::max(margin,bottom-rows*bh-(rows-1)*gap);
    for(int i=0;i<n;i++)buttons_[size_t(i)].rect={x+(i%columns_)*(bw+gap),y+(i/columns_)*(bh+gap),bw,bh};
}
void Launcher::draw(Canvas &c,int s){
    (void)s;dirty_=false;
    int w=c.width(),h=c.height();if(w<1||h<1)return;
    bool wide=w>h*1.30;
    int m=std::max(8,int(std::min(w,h)*.065)), left=wide?int(w*.53):w;
    int body=std::max(10,int(std::min(w,h)*.035)),small=std::max(8,int(body*.77));
    cosmos::background(c,wide);
    // Dark foreground panel retains contrast over the constellations.
    c.fill({0,0,left,h},{5,10,26,wide?uint8_t(222):uint8_t(135)});
    if(wide)c.fill({left,0,2,h},{202,164,87,108});
    cosmos::Type type(c);
    type.text(m,m,left-2*m,small,"COSMOS  /  EDIÇÃO iOS",cosmos::gold,true);
    int titleY=m+small*2;
    int headline=std::max(16,int(std::min(w,h)*.076));
    type.text(m,titleY,left-2*m,headline,"SAINT SEIYA",cosmos::pearl,true);
    type.text(m,titleY+headline+2,left-2*m,int(headline*.52),"SOLDIERS’ SOUL",cosmos::gold,true);
    int y=titleY+headline+int(headline*.68)+body/2;
    c.fill({m,y,left-2*m,std::max(1,body/12)},{242,199,114,116});y+=body/2;
    std::string label,detail,more;
    Color accent=cosmos::amber;
    if(screen_==Screen::Settings){
        label="PREFERÊNCIAS DE EXIBIÇÃO";detail=cosmos_fps_==0?"30 FPS: metade das imagens, jogo na velocidade normal.":
               cosmos_fps_==2?"120 FPS: imagens criadas entre as do jogo.":
                              "Valem quando você tocar em JOGAR.";
        more=cosmos_fps_==0?"A GPU trabalha menos e o aparelho esquenta menos.":
             cosmos_fps_==2?"Experimental. Os comandos respondem um pouco depois.":"";
    }else if(screen_==Screen::Diagnostics){
        label="DIAGNÓSTICO";detail=status_.root.empty()?"Pasta do jogo ainda não localizada":display(status_.root);
    }else if(screen_==Screen::Importing){
        label="IMPORTANDO ARQUIVOS";Progress p;
        {std::lock_guard<std::mutex> lock(shared_->m);p=shared_->progress;}
        double f=p.bytes_total?std::clamp(double(p.bytes_done)/p.bytes_total,0.,1.):0.;
        detail=std::to_string(int(f*100))+"%  |  "+human_bytes(p.bytes_done)+" / "+human_bytes(p.bytes_total);
        c.fill({m,y+body*3,left-2*m,body/3},{57,66,88,255});
        c.fill({m,y+body*3,int((left-2*m)*f),body/3},cosmos::gold);
    }else if(screen_==Screen::Message){
        label="AVISO";detail=message_;
    }else if(screen_==Screen::Manage){
        label="GERENCIAR DADOS";detail="Seus saves são mantidos ao importar novamente.";
    }else{
        switch(status_.state){
          case State::Ready:label="PRONTO PARA JOGAR";detail="Arquivos do jogo verificados";accent=cosmos::aqua;break;
          case State::WrongVersion:label="VERSÃO INCOMPATÍVEL";detail="O SHA-256 do executável não corresponde à build.";break;
          case State::Incomplete:label="ARQUIVOS INCOMPLETOS";detail="Faltam ou estão inválidos:";for(const auto &name:status_.missing)detail+=" "+name;break;
          case State::NotFound:label="ARQUIVOS NÃO ENCONTRADOS";detail="Importe sua instalação original do jogo.";break;
        }
    }
    type.text(m,y,left-2*m,body,label,accent,true);
    type.text(m,y+int(body*1.4),left-2*m,small,detail,cosmos::muted);
    if(!more.empty())type.text(m,y+int(body*1.4)+int(small*1.5),left-2*m,small,more,cosmos::muted);
    layout(w,h,1,y+body*3);
    if(wide){
        int rx=left+m,rw=w-rx-m;
        type.text(rx,m,rw,small,"SANTUÁRIO  /  ARM64",cosmos::muted,true,true);
        type.text(rx,h-int(h*.18),rw,body,"QUEIME SEU COSMO",cosmos::pearl,true,true);
        type.text(rx,h-int(h*.12),rw,small,"SSSS2iOS • recompilação estática",cosmos::gold,false,true);
    }
    for(size_t i=0;i<buttons_.size();i++){
        const auto&b=buttons_[i];bool focus=int(i)==focus_,primary=b.id==kPlay;
        Color fill=primary&&b.enabled?Color{169,111,40,245}:focus?Color{38,57,94,246}:cosmos::shadow;
        if(!b.enabled)fill={20,25,37,228};
        cosmos::cut_panel(c,b.rect,fill,focus||primary?cosmos::gold:Color{115,145,189,112},std::max(1,body/14));
        if(focus&&b.enabled)c.fill({b.rect.x+2,b.rect.y+3,std::max(2,body/6),std::max(1,b.rect.h-6)},cosmos::gold);
        std::string txt=b.label;
        switch(b.id){
          case kPlay:txt="JOGAR";break;case kImportFolder:txt="IMPORTAR PASTA";break;case kImportZip:txt="IMPORTAR ZIP";break;
          case kLocate:txt="LOCALIZAR PASTA";break;case kCopyIntoApp:txt="COPIAR PARA O APP";break;
          case kManage:txt="GERENCIAR DADOS";break;case kExportSaves:txt="EXPORTAR SAVES";break;
          case kImportSaves:txt="IMPORTAR SAVES";break;case kDeleteData:txt=confirm_delete_?"CONFIRMAR EXCLUSÃO":"EXCLUIR DADOS";break;
          case kOpenFolder:txt="ABRIR PASTA";break;case kStore:txt="ONDE OBTER O JOGO";break;
          case kBack:txt="VOLTAR";break;case kCancel:txt="CANCELAR";break;case kOk:txt="OK";break;case kQuit:txt="SAIR";break;
          case kCosmosSettings:txt="CONFIGURAÇÕES";break;case kCosmosRefresh:txt="ATUALIZAR PASTA";break;
          case kCosmosDiagnostics:txt="DIAGNÓSTICO";break;
          case kCosmosResolution:txt=std::string("RESOLUÇÃO  ")+cosmos::resolution(cosmos_resolution_);break;
          case kCosmosFPS:txt=std::string("FPS  ")+cosmos::fps(cosmos_fps_);break;
          case kCosmosHDR:txt=cosmos_hdr_?"HDR  LIGADO":"HDR  DESLIGADO";break;
          case kCosmosHUD:txt=cosmos_hud_?"CONTADOR  LIGADO":"CONTADOR  DESLIGADO";break;
          default:break;
        }
        int px=std::max(8,std::min(body,int(b.rect.h*.44)));
        type.text(b.rect.x+body/2,b.rect.y+std::max(0,(b.rect.h-px)/2),b.rect.w-body,px,txt,b.enabled?cosmos::pearl:cosmos::muted,true,true);
    }
    type.text(m,h-m,left-2*m,small,info_.touch?"Toque ou use o controle":"D-pad: navegar  •  A: selecionar  •  B: voltar",cosmos::muted);
}
