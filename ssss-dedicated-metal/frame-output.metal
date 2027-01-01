// frame-output.metal - the last step before the display: intermediate images
// (frame generation) and the HDR expansion. Everything works on the finished
// picture only; the game gives neither motion vectors nor depth.
// frame-output-test.cpp compiles this same file on the CPU.
#include <metal_stdlib>
using namespace metal;

constexpr sampler fo_linear(coord::normalized, address::clamp_to_edge, filter::linear);

struct SearchParams {
    float scale;   // luma-0 pixels in one pixel of this level
    int cell;      // pixels of this level per vector
    int coarsest;  // no coarser field to start from: search the whole window
    int finest;    // finish with half-pixel steps
};
struct OutputParams {
    float phase;    // 0: the older image, 1: the newer one, above 1: where the movement leads
    int generate;   // 0: show `next` as it is
    float peak;     // HDR: brightness of full white, in SDR whites; 0: SDR output
    float cut;      // residual above which the two images may be another scene
};
struct Scene { float residual; float motion; float still; float disorder; };

static float fo_luma(float3 c) { return dot(c, float3(0.299f, 0.587f, 0.114f)); }

// A quarter of the picture in each direction, 16 pixels averaged by 4 taps.
kernel void fo_quarter(texture2d<float, access::sample> src [[texture(0)]],
                       texture2d<float, access::write> dst [[texture(1)]],
                       uint2 id [[thread_position_in_grid]]) {
    const float2 size = float2(dst.get_width(), dst.get_height());
    const float2 uv = (float2(id) + 0.5f) / size;
    const float2 o = 0.25f / size;
    float v = fo_luma(src.sample(fo_linear, uv + float2(-o.x, -o.y)).xyz) +
              fo_luma(src.sample(fo_linear, uv + float2(o.x, -o.y)).xyz) +
              fo_luma(src.sample(fo_linear, uv + float2(-o.x, o.y)).xyz) +
              fo_luma(src.sample(fo_linear, uv + float2(o.x, o.y)).xyz);
    dst.write(float4(v * 0.25f, 0.f, 0.f, 1.f), id);
}
kernel void fo_half(texture2d<float, access::sample> src [[texture(0)]],
                    texture2d<float, access::write> dst [[texture(1)]],
                    uint2 id [[thread_position_in_grid]]) {
    const float2 uv = (float2(id) + 0.5f) / float2(dst.get_width(), dst.get_height());
    dst.write(src.sample(fo_linear, uv), id);
}

// Difference between the surroundings of `at` in one image and of at + v in the
// other (pixels of this level).
static float fo_cost(texture2d<float, access::sample> from, texture2d<float, access::sample> to,
                     float2 at, float2 v, float2 size) {
    float sum = 0.f;
    for (int y = -1; y <= 2; ++y)
        for (int x = -1; x <= 2; ++x) {
            const float2 p = at + (float2(x, y) - 0.5f) * 1.5f;
            sum += abs(from.sample(fo_linear, p / size).x - to.sample(fo_linear, (p + v) / size).x);
        }
    return sum / 16.f;
}
// Where each block of one image is in the other. Run both ways: a match centred
// between the images would find background on both sides of a fighter and erase it.
// field: xy = movement in luma-0 pixels, z = residual, w = residual standing still.
kernel void fo_search(texture2d<float, access::sample> from [[texture(0)]],
                      texture2d<float, access::sample> to [[texture(1)]],
                      texture2d<float, access::read> coarse [[texture(2)]],
                      texture2d<float, access::write> field [[texture(3)]],
                      constant SearchParams &p [[buffer(0)]],
                      uint2 id [[thread_position_in_grid]]) {
    const float2 size = float2(from.get_width(), from.get_height());
    const float2 at = (float2(id) + 0.5f) * float(p.cell);
    const float still = fo_cost(from, to, at, float2(0.f, 0.f), size);
    float2 best = float2(0.f, 0.f);
    float cost = still * 0.97f; // a flat area stays still
    const float rate = 0.0012f;
    if (p.coarsest) {
        for (int y = -5; y <= 5; ++y)
            for (int x = -5; x <= 5; ++x) {
                const float2 v = float2(x, y);
                const float c = fo_cost(from, to, at, v, size) + rate * length(v);
                if (c < cost) { cost = c; best = v; }
            }
    } else {
        const int2 limit = int2(coarse.get_width(), coarse.get_height()) - 1;
        const float2 ratio = float2(coarse.get_width(), coarse.get_height()) /
                             float2(field.get_width(), field.get_height());
        const int2 c0 = int2((float2(id) + 0.5f) * ratio);
        const int2 around[5] = {int2(0, 0), int2(-1, 0), int2(1, 0), int2(0, -1), int2(0, 1)};
        for (int i = 0; i < 5; ++i) {
            const float2 v = coarse.read(uint2(clamp(c0 + around[i], int2(0, 0), limit))).xy / p.scale;
            const float c = fo_cost(from, to, at, v, size) + (i ? rate : 0.f);
            if (c < cost) { cost = c; best = v; }
        }
        for (int pass = 0; pass < (p.finest ? 2 : 1); ++pass) {
            const float2 start = best;
            const float step = pass ? 0.5f : 1.f;
            for (int y = -1; y <= 1; ++y)
                for (int x = -1; x <= 1; ++x) {
                    if (!x && !y) continue;
                    const float2 v = start + float2(x, y) * step;
                    const float c = fo_cost(from, to, at, v, size) + rate * 0.5f;
                    if (c < cost) { cost = c; best = v; }
                }
        }
    }
    field.write(float4(best * p.scale, cost, still), id);
}
// The vector of the neighbourhood that agrees best with all the others: a lone
// wrong match would tear a hole in a fighter.
kernel void fo_agree(texture2d<float, access::read> field [[texture(0)]],
                     texture2d<float, access::write> out [[texture(1)]],
                     uint2 id [[thread_position_in_grid]]) {
    const int2 limit = int2(field.get_width(), field.get_height()) - 1;
    const int2 centre = int2(float2(id));
    float4 v[9];
    for (int i = 0; i < 9; ++i)
        v[i] = field.read(uint2(clamp(centre + int2(i % 3 - 1, i / 3 - 1), int2(0, 0), limit)));
    int best = 4;
    float least = 1e9f;
    for (int i = 0; i < 9; ++i) {
        float sum = v[i].z * 60.f;
        for (int k = 0; k < 9; ++k)
            sum += min(length(v[i].xy - v[k].xy), 12.f);
        if (i == 4) sum *= 0.9f;
        if (sum < least) { least = sum; best = i; }
    }
    out.write(float4(v[best].xy, v[best].z, v[best].w), id);
}
// The same movement seen at `phase`: every block of both images is carried to
// where it is at that moment. Two layers: what moves most (in front) and least.
// Each: xy = movement from the older to the newer image, z = residual, w = 1 if found.
kernel void fo_carry(texture2d<float, access::read> forward [[texture(0)]],
                     texture2d<float, access::read> back [[texture(1)]],
                     texture2d<float, access::write> front [[texture(2)]],
                     texture2d<float, access::write> behind [[texture(3)]],
                     constant OutputParams &p [[buffer(0)]],
                     uint2 id [[thread_position_in_grid]]) {
    const int2 size = int2(forward.get_width(), forward.get_height());
    const int2 centre = int2(float2(id));
    const float cell = 4.f; // luma-0 pixels
    float4 most = float4(0.f, 0.f, 1.f, 0.f), least = most;
    float high = -1e9f, low = 1e9f;
    for (int y = -7; y <= 7; ++y)
        for (int x = -7; x <= 7; ++x) {
            const int2 at = centre + int2(x, y);
            if (at.x < 0 || at.y < 0 || at.x >= size.x || at.y >= size.y) continue;
            for (int side = 0; side < 2; ++side) {
                const float4 f = side ? back.read(uint2(at)) : forward.read(uint2(at));
                const float2 move = f.xy * (side ? 1.f - p.phase : p.phase);
                const float2 miss = abs(float2(x, y) * cell + move);
                if (max(miss.x, miss.y) > cell * 0.75f) continue;
                const float2 v = side ? f.xy * -1.f : f.xy;
                const float far = length(v), near = (miss.x + miss.y) * 0.05f;
                const float good = far - f.z * 300.f - near, still = far + f.z * 300.f + near;
                if (good > high) { high = good; most = float4(v, f.z, 1.f); }
                if (still < low) { low = still; least = float4(v, f.z, 1.f); }
            }
        }
    front.write(most, id);
    behind.write(least, id);
}
// Past the newer image: one smooth field, its own movement (older to newer, luma-0
// pixels). There is nothing on the other side to check a choice against, and a field
// without jumps bends a wrong guess a little where sharp choices would tear it.
kernel void fo_smooth(texture2d<float, access::read> back [[texture(1)]],
                      texture2d<float, access::write> flow [[texture(2)]],
                      uint2 id [[thread_position_in_grid]]) {
    const int2 limit = int2(back.get_width(), back.get_height()) - 1;
    const int2 centre = int2(float2(id));
    float2 sum = float2(0.f, 0.f);
    float weight = 0.f, all = 0.f;
    for (int y = -2; y <= 2; ++y)
        for (int x = -2; x <= 2; ++x) {
            const float4 f = back.read(uint2(clamp(centre + int2(x, y), int2(0, 0), limit)));
            const float w = exp(-0.3f * float(x * x + y * y)), sure = w * exp(-f.z * 25.f);
            sum += f.xy * sure;
            weight += sure;
            all += w;
        }
    // Where few blocks found themselves again, move less.
    const float trust = smoothstep(0.1f, 0.45f, weight / all);
    flow.write(float4(sum * (-trust / max(weight, 1e-6f)), 0.f, 1.f), id);
}
// One thread: is this still the same scene?
kernel void fo_scene(texture2d<float, access::read> field [[texture(0)]],
                     device Scene &scene [[buffer(0)]], uint id [[thread_position_in_grid]]) {
    float cost = 0.f, moved = 0.f, still = 0.f, torn = 0.f, n = 0.f;
    const uint w = field.get_width(), h = field.get_height();
    for (uint y = 0; y + 1 < h; y += 2)
        for (uint x = 0; x + 1 < w; x += 2) {
            const float4 f = field.read(uint2(x, y));
            cost += f.z;
            moved += length(f.xy);
            still += f.w;
            torn += min(length(f.xy - field.read(uint2(x + 1, y)).xy), 8.f) +
                    min(length(f.xy - field.read(uint2(x, y + 1)).xy), 8.f);
            n += 1.f;
        }
    scene.residual = cost / n;
    scene.motion = moved / n;
    scene.still = still / n;
    scene.disorder = torn / (2.f * n);
}

// The picture at uv built from one layer; w = how badly the two images disagree.
static float4 fo_layer(texture2d<float, access::sample> prev,
                       texture2d<float, access::sample> next,
                       texture2d<float, access::read> layer, float2 uv, float t) {
    const float2 px = 1.f / float2(next.get_width(), next.get_height());
    const float2 grid = float2(layer.get_width(), layer.get_height());
    const int2 limit = int2(layer.get_width(), layer.get_height()) - 1;
    const float2 g = uv * grid - 0.5f;
    const float2 base = floor(g), f = g - base;
    const float2 taps[4] = {float2(-2.f, -1.f), float2(2.f, 1.f), float2(1.f, -2.f), float2(-1.f, 2.f)};
    float3 sum = float3(0.f, 0.f, 0.f);
    float weight = 0.f, error = 0.f;
    float4 near[4];
    for (int i = 0; i < 4; ++i)
        near[i] = layer.read(uint2(clamp(int2(base) + int2(i & 1, i >> 1), int2(0, 0), limit)));
    // Where all four move alike, which is most of a picture, one of them is enough.
    float apart = 0.f;
    for (int i = 1; i < 4; ++i)
        apart = max(apart, max(abs(near[i].x - near[0].x), abs(near[i].y - near[0].y)));
    const bool alike = apart < 0.13f && min(min(near[0].w, near[1].w), min(near[2].w, near[3].w)) > 0.5f;
    for (int i = 0; i < (alike ? 1 : 4); ++i) {
        const int2 corner = int2(i & 1, i >> 1);
        const float4 m = near[i];
        if (m.w < 0.5f) continue;
        const float2 v = m.xy * (4.f * px); // luma-0 pixels to texture coordinates
        float w = (corner.x ? f.x : 1.f - f.x) * (corner.y ? f.y : 1.f - f.y) + 0.02f;
        const float2 pa = uv - v * t, pb = uv + v * (1.f - t);
        const float3 a = prev.sample(fo_linear, pa).xyz, b = next.sample(fo_linear, pb).xyz;
        float e = dot(abs(a - b), float3(0.2f, 0.2f, 0.2f));
        for (int k = 0; k < 4; ++k)
            e += dot(abs(prev.sample(fo_linear, pa + taps[k] * px).xyz -
                         next.sample(fo_linear, pb + taps[k] * px).xyz), float3(0.1f, 0.1f, 0.1f));
        // Only the image in which the point is visible, near the border of the picture.
        const bool ina = pa.x >= 0.f && pa.y >= 0.f && pa.x <= 1.f && pa.y <= 1.f;
        const bool inb = pb.x >= 0.f && pb.y >= 0.f && pb.x <= 1.f && pb.y <= 1.f;
        const float3 c = ina == inb ? mix(a, b, t) : (ina ? a : b);
        w *= exp(-e * 30.f) + 1e-4f;
        sum += c * w;
        error += e * w;
        weight += w;
    }
    if (weight <= 0.f) return float4(0.f, 0.f, 0.f, 1.f);
    return float4(sum / weight, error / weight);
}
static float3 fo_between(texture2d<float, access::sample> prev,
                         texture2d<float, access::sample> next,
                         texture2d<float, access::read> front,
                         texture2d<float, access::read> behind, float2 uv, float t) {
    const float2 px = 1.f / float2(next.get_width(), next.get_height());
    const float3 a0 = prev.sample(fo_linear, uv).xyz, b0 = next.sample(fo_linear, uv).xyz;
    // What did not move stays exact: life bars, text and the touch buttons.
    const float2 taps[4] = {float2(-1.5f, 0.f), float2(1.5f, 0.f), float2(0.f, -1.5f), float2(0.f, 1.5f)};
    float3 d = abs(a0 - b0);
    float moving = max(d.x, max(d.y, d.z)), detail = 0.f;
    for (int i = 0; i < 4; ++i) {
        const float3 n = next.sample(fo_linear, uv + taps[i] * px).xyz;
        d = abs(prev.sample(fo_linear, uv + taps[i] * px).xyz - n);
        moving = max(moving, max(d.x, max(d.y, d.z)));
        d = abs(n - b0);
        detail = max(detail, max(d.x, max(d.y, d.z)));
    }
    if (moving < 0.012f) {
        // Look a little farther for the still detail that tells a bar from empty floor.
        const float2 around = px * (1.f / (36.f * px.y)) / 1.5f; // a 36th of the height away
        for (int i = 0; i < 4; ++i) {
            const float3 n = next.sample(fo_linear, uv + taps[i] * around).xyz;
            d = abs(prev.sample(fo_linear, uv + taps[i] * around).xyz - n);
            const float3 c = abs(n - b0);
            if (max(d.x, max(d.y, d.z)) < 0.012f) detail = max(detail, max(c.x, max(c.y, c.z)));
        }
        if (detail > 0.03f) return b0;
    }
    const float4 near = fo_layer(prev, next, front, uv, t);
    // The layer behind only matters where the one in front does not hold.
    const float4 far = near.w < 0.012f ? near : fo_layer(prev, next, behind, uv, t);
    // Still and plain: unless something passed here between the two pictures.
    if (moving < 0.012f && near.w > 0.012f) return b0;
    // In front if both images agree on it, else what lies behind.
    const float pick = 1.f - smoothstep(0.03f, 0.10f, near.w - far.w * 0.5f);
    const float4 made = mix(far, near, pick);
    // Nothing matches (a new effect, an uncovered background): cross over softly.
    return mix(mix(a0, b0, t), made.xyz, 1.f - smoothstep(0.06f, 0.18f, made.w));
}

static float2 fo_flow(texture2d<float, access::read> flow, float2 uv) {
    const int2 limit = int2(flow.get_width(), flow.get_height()) - 1;
    const float2 g = uv * float2(flow.get_width(), flow.get_height()) - 0.5f;
    const float2 base = floor(g), f = g - base;
    float2 sum = float2(0.f, 0.f);
    for (int i = 0; i < 4; ++i)
        sum += flow.read(uint2(clamp(int2(base) + int2(i & 1, i >> 1), int2(0, 0), limit))).xy *
               ((i & 1 ? f.x : 1.f - f.x) * (i >> 1 ? f.y : 1.f - f.y));
    return sum;
}
// How surely this point belongs to something that stands still over a moving scene (life
// bars, text, the touch buttons): the same in both images although there is an edge in it.
static float fo_fixed(texture2d<float, access::sample> prev,
                      texture2d<float, access::sample> next, float2 uv, float2 px) {
    const float2 taps[4] = {float2(-1.f, 0.f), float2(1.f, 0.f), float2(0.f, -1.f), float2(0.f, 1.f)};
    const float3 b = next.sample(fo_linear, uv).xyz;
    float3 d = abs(prev.sample(fo_linear, uv).xyz - b);
    const float own = max(d.x, max(d.y, d.z));
    float with = 0.f, edge = 0.f; // neighbours that stand still too: a lone one is chance
    for (int i = 0; i < 4; ++i) {
        const float3 n = next.sample(fo_linear, uv + taps[i] * px).xyz;
        d = abs(prev.sample(fo_linear, uv + taps[i] * px).xyz - n);
        with += 1.f - smoothstep(0.006f, 0.02f, max(d.x, max(d.y, d.z)));
        d = abs(n - b);
        edge = max(edge, max(d.x, max(d.y, d.z)));
    }
    const float same = 1.f - smoothstep(0.006f, 0.02f, own);
    return same * max(smoothstep(3.2f, 3.9f, with), smoothstep(1.3f, 2.f, with) * smoothstep(0.03f, 0.08f, edge));
}
// The newer image carried on by `by` of the last movement.
static float3 fo_ahead(texture2d<float, access::sample> prev,
                       texture2d<float, access::sample> next,
                       texture2d<float, access::read> flow, float2 uv, float by) {
    const float2 px = 1.f / float2(next.get_width(), next.get_height());
    const float3 b0 = next.sample(fo_linear, uv).xyz;
    // Two looks: what arrives here moves as it does where it comes from.
    const float2 reach = px * (4.f * by);
    float2 v = fo_flow(flow, uv);
    v = fo_flow(flow, uv - v * reach);
    v = fo_flow(flow, uv - v * reach);
    const float2 from = uv - v * reach;
    if (length(v) < 0.02f || from.x < 0.f || from.y < 0.f || from.x > 1.f || from.y > 1.f) return b0;
    // What stands still stays exact, and is not dragged over what moves beside it.
    const float fixed = fo_fixed(prev, next, uv, px);
    if (fixed > 0.99f) return b0;
    const float3 moved = next.sample(fo_linear, from).xyz;
    return mix(moved, b0, max(fixed, fo_fixed(prev, next, from, px)));
}

static float3 fo_linearize(float3 c) {
    const float3 low = c / 12.92f, high = pow((c + 0.055f) / 1.055f, float3(2.4f, 2.4f, 2.4f));
    return float3(c.x <= 0.04045f ? low.x : high.x, c.y <= 0.04045f ? low.y : high.y,
                  c.z <= 0.04045f ? low.z : high.z);
}
// The game's picture is SDR. Middle tones stay where they are; from there up the light
// grows smoothly to `peak`, all three channels together so hues hold. Strong colours
// also open half way into the display's wider gamut (Display P3), greys do not move.
static float3 fo_expand(float3 c, float peak) {
    const float3 l = fo_linearize(c);
    const float3 exact = float3(dot(l, float3(0.8225f, 0.1775f, 0.f)), dot(l, float3(0.0332f, 0.9668f, 0.f)),
                                dot(l, float3(0.0171f, 0.0724f, 0.9105f)));
    const float top = max(l.x, max(l.y, l.z));
    const float k = clamp((top - 0.216f) / 0.784f, 0.f, 1.f);
    return mix(exact, l, 0.5f) * (1.f + (peak - 1.f) * k * (0.35f + 0.65f * k));
}

struct OutputVertex { float4 position [[position]]; float2 uv; };
vertex OutputVertex fo_vertex(uint id [[vertex_id]]) {
    OutputVertex v;
    const float2 p = float2(id == 1 ? 3.f : -1.f, id == 2 ? 3.f : -1.f);
    v.position = float4(p, 0.f, 1.f);
    v.uv = float2(p.x * 0.5f + 0.5f, 0.5f - p.y * 0.5f);
    return v;
}
fragment float4 fo_fragment(OutputVertex in [[stage_in]],
                            texture2d<float, access::sample> prev [[texture(0)]],
                            texture2d<float, access::sample> next [[texture(1)]],
                            texture2d<float, access::read> front [[texture(2)]],
                            texture2d<float, access::read> behind [[texture(3)]],
                            constant OutputParams &p [[buffer(0)]],
                            constant Scene &scene [[buffer(1)]]) {
    float3 c;
    // Another scene: something always looks alike somewhere, but neighbours then
    // point every way. Measured on a recorded match: 28 cuts at 2.3 and more,
    // 158 ordinary pairs, fast blows included, at 2.0 and less.
    const bool same = scene.residual < p.cut || scene.disorder < 2.12f;
    if (p.generate && same && p.phase > 1.f)
        c = fo_ahead(prev, next, front, in.uv, p.phase - 1.f);
    else if (p.generate && same)
        c = fo_between(prev, next, front, behind, in.uv, p.phase);
    else if (p.generate && p.phase < 0.5f)
        c = prev.sample(fo_linear, in.uv).xyz;
    else
        c = next.sample(fo_linear, in.uv).xyz;
    if (p.peak > 0.f)
        c = fo_expand(c, p.peak);
    return float4(c, 1.f);
}
