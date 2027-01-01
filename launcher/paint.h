// paint.h - anti-aliased shapes and real type on a premultiplied pixel buffer.
// The launcher and the in-game counters draw with it. iOS sets the text with
// CoreText; elsewhere (the tests) the kit's bitmap font stands in.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#if defined(__APPLE__)
#include <TargetConditionals.h>
#if TARGET_OS_IOS
#include <CoreGraphics/CoreGraphics.h>
#include <CoreText/CoreText.h>
#endif
#endif
extern "C" const uint8_t *mods_font6x8_glyph(char c); // mods/font6x8.cpp

namespace paint {
struct Rgba { uint8_t r, g, b, a; };
enum class Face { Body, Strong, Heavy, Title, Count };
enum class Align { Left, Center, Right };
#ifdef SSSS_PAINT_PREVIEW // a desktop renderer of these screens brings its own fonts
float preview_text(uint8_t *px, int w, int h, bool bgra, float x, float y, float size,
                   const std::string &s, Rgba c, Face face, float track, bool draw);
#endif

class Paint {
  public:
    Paint(uint8_t *px, int w, int h, bool bgra) : px_(px), w_(w), h_(h), bgra_(bgra) {
#if defined(__APPLE__) && TARGET_OS_IOS
        CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
        const CGBitmapInfo info = static_cast<CGBitmapInfo>(
            bgra ? (uint32_t(kCGBitmapByteOrder32Little) | uint32_t(kCGImageAlphaPremultipliedFirst))
                 : (uint32_t(kCGBitmapByteOrder32Big) | uint32_t(kCGImageAlphaPremultipliedLast)));
        ctx_ = CGBitmapContextCreate(px, size_t(w), size_t(h), 8, size_t(w) * 4, space, info);
        CGColorSpaceRelease(space);
#endif
    }
    ~Paint() {
#if defined(__APPLE__) && TARGET_OS_IOS
        if (ctx_)
            CGContextRelease(ctx_);
#endif
    }
    Paint(const Paint &) = delete;
    Paint &operator=(const Paint &) = delete;
    int width() const { return w_; }
    int height() const { return h_; }

    // A rounded box, `top` fading to `bottom`.
    void box(float x, float y, float w, float h, float radius, Rgba top, Rgba bottom) {
        shape(x, y, w, h, radius, 1, top, bottom, [](float d) { return .5f - d; });
    }
    void box(float x, float y, float w, float h, float radius, Rgba c) { box(x, y, w, h, radius, c, c); }
    void frame(float x, float y, float w, float h, float radius, float thick, Rgba c) {
        shape(x, y, w, h, radius, 1, c, c,
              [thick](float d) { return std::min(.5f - d, .5f + d + thick); }, thick + radius + 2);
    }
    // Light around a box, gone after `spread` pixels. Nothing inside it.
    void glow(float x, float y, float w, float h, float radius, float spread, Rgba c) {
        shape(x, y, w, h, radius, spread, c, c, [spread](float d) {
            if (d < 0) return std::max(0.f, 1 + d);
            const float k = std::max(0.f, 1 - d / spread);
            return k * k * k;
        }, radius + 2);
    }
    void disc(float x, float y, float r, Rgba c) { box(x - r, y - r, 2 * r, 2 * r, r, c); }
    void line(float x0, float y0, float x1, float y1, float thick, Rgba c) {
        const float half = thick / 2, dx = x1 - x0, dy = y1 - y0, n = dx * dx + dy * dy;
        const int l = clip(std::min(x0, x1) - half - 1, w_), r = clip(std::max(x0, x1) + half + 2, w_);
        const int t = clip(std::min(y0, y1) - half - 1, h_), b = clip(std::max(y0, y1) + half + 2, h_);
        for (int py = t; py < b; ++py)
            for (int px = l; px < r; ++px) {
                const float ax = px + .5f - x0, ay = py + .5f - y0;
                const float k = n > 0 ? std::clamp((ax * dx + ay * dy) / n, 0.f, 1.f) : 0;
                blend(px, py, c, half + .5f - std::hypot(ax - dx * k, ay - dy * k));
            }
    }
    // Returns the width set. `y` is the top of the line, `w` the room (0: no limit).
    float text(float x, float y, float w, float size, const std::string &s, Rgba c,
               Face face = Face::Body, Align align = Align::Left, float track = 0) {
        if (s.empty() || size < 2) return 0;
        float wide = measure(size, s, face, track);
        if (w > 0 && wide > w) { // smaller before shorter: nothing is ever cut off
            size *= std::max(.5f, w / wide);
            wide = measure(size, s, face, track);
        }
        if (align == Align::Center) x += (w - wide) / 2;
        if (align == Align::Right) x += w - wide;
        set(x, y, size, s, c, face, track, true);
        return wide;
    }
    float measure(float size, const std::string &s, Face face = Face::Body, float track = 0) {
        return set(0, 0, size, s, {0, 0, 0, 0}, face, track, false);
    }

  private:
    static int clip(float v, int top) { return std::clamp(int(std::floor(v)), 0, top); }
    void blend(int x, int y, Rgba c, float cover) {
        if (cover <= 0) return;
        const float a = std::min(cover, 1.f) * c.a / 255.f;
        uint8_t *p = px_ + (size_t(y) * size_t(w_) + size_t(x)) * 4;
        const uint8_t s[4] = {bgra_ ? c.b : c.r, c.g, bgra_ ? c.r : c.b, 255};
        for (int i = 0; i < 4; ++i) p[i] = uint8_t(s[i] * a + p[i] * (1 - a) + .5f);
    }
    template <class F>
    void shape(float x, float y, float w, float h, float radius, float out, Rgba top, Rgba bottom,
               F cover, float ring = 0) {
        if (w <= 0 || h <= 0) return;
        radius = std::min({radius, w / 2, h / 2});
        const int t = clip(y - out - 1, h_), b = clip(y + h + out + 2, h_);
        const int l = clip(x - out - 1, w_), r = clip(x + w + out + 2, w_);
        for (int py = t; py < b; ++py) {
            const float k = std::clamp((py + .5f - y) / h, 0.f, 1.f);
            auto mix = [k](int a, int z) { return uint8_t(a + (z - a) * k + .5f); };
            const Rgba c{mix(top.r, bottom.r), mix(top.g, bottom.g), mix(top.b, bottom.b), mix(top.a, bottom.a)};
            const float qy = std::fabs(py + .5f - y - h / 2) - h / 2 + radius;
            const bool deep = ring > 0 && py > y + ring && py < y + h - ring;
            for (int px = l; px < r; ++px) {
                if (deep && px > x + ring && px < x + w - ring) {
                    px = std::max(px, int(x + w - ring)); // an outline has nothing in the middle
                    if (px >= r) break;
                }
                const float qx = std::fabs(px + .5f - x - w / 2) - w / 2 + radius;
                blend(px, py, c, cover(std::hypot(std::max(qx, 0.f), std::max(qy, 0.f)) +
                                       std::min(std::max(qx, qy), 0.f) - radius));
            }
        }
    }
    float set(float x, float y, float size, const std::string &s, Rgba c, Face face, float track, bool draw) {
#if defined(__APPLE__) && TARGET_OS_IOS
        if (!ctx_) return 0;
        CFStringRef text = CFStringCreateWithBytes(kCFAllocatorDefault, reinterpret_cast<const UInt8 *>(s.data()),
                                                   CFIndex(s.size()), kCFStringEncodingUTF8, false);
        if (!text) return 0;
        const CGFloat parts[] = {c.r / 255.0, c.g / 255.0, c.b / 255.0, c.a / 255.0}, kern = track * size;
        CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
        CGColorRef color = CGColorCreate(space, parts);
        CGColorSpaceRelease(space);
        CFNumberRef spacing = CFNumberCreate(kCFAllocatorDefault, kCFNumberCGFloatType, &kern);
        CTFontRef font = CTFontCreateWithName(name(face), size, nullptr);
        const void *keys[] = {kCTFontAttributeName, kCTForegroundColorAttributeName, kCTKernAttributeName};
        const void *values[] = {font, color, spacing};
        CFDictionaryRef attributes = CFDictionaryCreate(kCFAllocatorDefault, keys, values, 3, &kCFTypeDictionaryKeyCallBacks,
                                                        &kCFTypeDictionaryValueCallBacks);
        CFAttributedStringRef full = CFAttributedStringCreate(kCFAllocatorDefault, text, attributes);
        CTLineRef set_line = CTLineCreateWithAttributedString(full);
        const float wide = float(CTLineGetTypographicBounds(set_line, nullptr, nullptr, nullptr) - kern);
        if (draw) {
            CGContextSetTextMatrix(ctx_, CGAffineTransformIdentity);
            CGContextSetTextPosition(ctx_, x, h_ - y - CTFontGetAscent(font));
            CTLineDraw(set_line, ctx_);
        }
        CFRelease(set_line); CFRelease(full); CFRelease(attributes); CFRelease(font); CFRelease(spacing);
        CGColorRelease(color); CFRelease(text);
        return wide;
#elif defined(SSSS_PAINT_PREVIEW)
        return preview_text(px_, w_, h_, bgra_, x, y, size, s, c, face, track, draw);
#else
        (void)face;
        const float unit = size / 9, step = unit * 6 + track * size;
        float at = x;
        for (size_t i = 0; i < s.size(); ++i) {
            if ((s[i] & 0xc0) == 0x80) continue; // one glyph per character, whatever its bytes
            if (draw) {
                const uint8_t *g = mods_font6x8_glyph(s[i] < 0 ? '?' : s[i]);
                for (int row = 0; row < 8; ++row)
                    for (int col = 0; col < 6; ++col)
                        if (g[row] & (0x20 >> col))
                            box(at + col * unit, y + (row + 1) * unit, unit, unit, 0, c);
            }
            at += step;
        }
        return at - x;
#endif
    }
#if defined(__APPLE__) && TARGET_OS_IOS
    static CFStringRef name(Face f) {
        switch (f) {
        case Face::Strong: return CFSTR("AvenirNext-DemiBold");
        case Face::Heavy: return CFSTR("AvenirNext-Heavy");
        case Face::Title: return CFSTR("Copperplate-Bold");
        default: return CFSTR("AvenirNext-Medium");
        }
    }
    CGContextRef ctx_ = nullptr;
#endif
    uint8_t *px_;
    int w_, h_;
    bool bgra_;
};
} // namespace paint
