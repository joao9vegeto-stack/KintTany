#include <metal_stdlib>
using namespace metal;
// The launcher's sky. The slow nebula is soft and costs most, so a first pass draws it
// alone into a small texture (sky.w = 1); the full-screen pass adds three layers of
// stars, the constellation of Pegasus (real positions) with cosmo running through
// it, the golden emblem that cosmo forges, a meteor now and then, and the interface
// on top. cosmos-test.cpp runs this same file on the CPU.
struct CosmosVertex { float4 position [[position]]; float2 uv; };
struct CosmosParams {
    float4 screen; // width, height in pixels; seconds; how much the sky steps back (0-1)
    float4 touch;  // uv of the last touch, seconds since it, launch (0-1)
    float4 ui;     // interface opacity, its slide in uv, the whole picture's light, 1: the emblem stays
    float4 sky;    // centre of the constellation in uv, its half width over the height; 1: only the gas
};

static float cosmos_hash(float2 p) {
    float3 q = fract(float3(p.x, p.y, p.x) * 0.1031f);
    q += dot(q, q.yzx + 33.33f);
    return fract((q.x + q.y) * q.z);
}
static float cosmos_noise(float2 p) {
    const float2 i = floor(p), f = p - i, s = f * f * (3.f - 2.f * f);
    const float a = cosmos_hash(i), b = cosmos_hash(i + float2(1.f, 0.f));
    const float c = cosmos_hash(i + float2(0.f, 1.f)), d = cosmos_hash(i + float2(1.f, 1.f));
    return mix(mix(a, b, s.x), mix(c, d, s.x), s.y);
}
static float cosmos_cloud(float2 p) {
    float sum = 0.f, k = 0.5f;
    for (int i = 0; i < 4; ++i) {
        sum += k * cosmos_noise(p);
        p = float2(1.6f * p.x + 1.2f * p.y, 1.6f * p.y - 1.2f * p.x) + 7.3f;
        k *= 0.5f;
    }
    return sum;
}
static float3 cosmos_stars(float2 p, float cell, float pixel, float time) {
    const float2 at = p / cell, id = floor(at);
    const float pick = cosmos_hash(id + 3.7f);
    if (pick < 0.55f) return float3(0.f, 0.f, 0.f);
    const float2 star = float2(0.15f + 0.7f * cosmos_hash(id + 11.1f), 0.15f + 0.7f * cosmos_hash(id + 23.9f));
    const float d = length(at - id - star) * cell / pixel; // in points
    const float size = 0.35f + 1.1f * (pick - 0.55f) * (pick - 0.55f) * 5.f;
    const float beat = 0.72f + 0.28f * sin(time * (0.5f + 2.f * pick) + pick * 90.f);
    const float light = exp(-d * d / (size * size)) * beat * (0.25f + 1.5f * (pick - 0.55f));
    return mix(float3(0.62f, 0.76f, 1.f), float3(1.f, 0.9f, 0.74f), fract(pick * 37.f)) * light;
}
// Distance to a segment, and how far along it (0-1).
static float2 cosmos_segment(float2 p, float2 a, float2 b) {
    const float2 d = b - a, e = p - a;
    const float k = clamp((e.x * d.x + e.y * d.y) / max(d.x * d.x + d.y * d.y, 1e-9f), 0.f, 1.f);
    return float2(length(e - d * k), k);
}
// Right ascension and declination, flattened around the Great Square; then magnitude.
constant float3 kPegasus[13] = {
    float3(-0.893f, -0.560f, 2.1f), // Alpheratz
    float3(-0.050f, -0.504f, 2.4f), // Scheat
    float3(-0.061f, 0.210f, 2.5f),  // Markab
    float3(-0.955f, 0.212f, 2.8f),  // Algenib
    float3(0.222f, -0.623f, 2.9f),  // Matar
    float3(0.652f, -0.788f, 4.2f),  // Pi
    float3(0.242f, 0.454f, 3.4f),   // Homam
    float3(0.650f, 0.711f, 3.5f),   // Biham
    float3(0.990f, 0.507f, 2.3f),   // Enif
    float3(0.131f, -0.311f, 3.5f),  // Sadalbari
    float3(0.176f, -0.254f, 3.9f),  // Lambda
    float3(0.692f, -0.353f, 3.8f),  // Iota
    float3(0.984f, -0.369f, 4.1f),  // Kappa
};
constant int kPegasusLines[26] = {8, 7, 7, 6, 6, 2, 2, 3, 3, 0, 0, 1, 1, 2, 1, 4, 4, 5, 1, 9, 9, 10, 10, 11, 11, 12};

static float3 cosmos_constellation(float2 p, float point, float time, float launch) {
    // `p` in units of the constellation, `point` one screen point in the same units.
    if (abs(p.x) > 1.25f || abs(p.y) > 1.1f) return float3(0.f, 0.f, 0.f);
    float3 sum = float3(0.f, 0.f, 0.f);
    const float run = fract(time * 0.07f) * 16.f; // a pulse from Enif, the nose, outwards
    for (int i = 0; i < 13; ++i) {
        const float3 a = kPegasus[kPegasusLines[2 * i]], b = kPegasus[kPegasusLines[2 * i + 1]];
        const float2 s = cosmos_segment(p, float2(a.x, a.y), float2(b.x, b.y));
        const float d = s.x / point;
        if (d > 42.f) continue; // its light ends before this
        const float here = (i > 8 ? float(i) - 2.f : float(i)) + s.y - run;
        const float pulse = exp(-here * here * 7.f);
        sum += float3(0.42f, 0.62f, 1.f) * (0.30f * exp(-d * d * 1.6f) + 0.05f * exp(-d * 0.35f));
        sum += float3(1.f, 0.80f, 0.42f) * (pulse + launch * 1.5f) * (0.9f * exp(-d * d * 0.7f) + 0.22f * exp(-d * 0.22f));
    }
    for (int i = 0; i < 13; ++i) {
        const float3 a = kPegasus[i];
        const float2 e = (p - float2(a.x, a.y)) / point;
        const float d = length(e), size = 4.4f - a.z * 0.75f;
        if (d > 42.f) continue;
        const float beat = 0.82f + 0.18f * sin(time * (1.1f + 0.17f * float(i)) + float(i) * 2.4f);
        const float rays = exp(-abs(e.x) * 0.22f - abs(e.y) * 2.2f) + exp(-abs(e.y) * 0.22f - abs(e.x) * 2.2f);
        sum += float3(0.9f, 0.95f, 1.f) * (exp(-d * d / (size * size) * 2.2f) + rays * 0.3f * beat * clamp(3.6f - a.z, 0.f, 1.f));
        sum += float3(0.38f, 0.56f, 1.f) * 0.34f * beat * exp(-d / (size * 2.2f));
    }
    return sum;
}

// --- The emblem: a winged figure in a ring, over a crescent. Lengths: the ring's
// radius is 1. Every part is a signed distance; the later parts lie on the earlier.
static float cosmos_moon(float2 p, float y0, float r0, float y1, float r1) { // one disc less another
    return max(length(p - float2(0.f, y0)) - r0, r1 - length(p - float2(0.f, y1)));
}
static float cosmos_blade(float2 p, float2 a, float2 b, float wa, float wb) { // a feather from a to b
    const float2 d = b - a, e = p - a;
    const float n = length(d), x = (e.x * d.x + e.y * d.y) / n, k = clamp(x / n, 0.f, 1.f);
    const float side = e.x * d.y / n - e.y * d.x / n + 0.07f * k * k; // swept outwards
    return max(abs(side) - mix(wa, wb, k), max(-x + side * 0.5f, x - n));
}
static float cosmos_raise(float h, float d, float level) {
    if (d > 0.f) return h * (1.f - 0.25f * exp(-d * 45.f)); // the shade a part lays on those below
    const float edge = clamp(-d / 0.030f, 0.f, 1.f), dome = clamp(-d / 0.13f, 0.f, 1.f);
    return level + 0.034f * (1.f - (1.f - edge) * (1.f - edge)) + 0.022f * dome * (2.f - dome);
}
constant float2 kHead[10] = {float2(-0.070f, -0.02f), float2(-0.086f, -0.17f), float2(-0.056f, -0.235f), float2(0.030f, -0.268f), float2(0.125f, -0.238f),
    float2(0.200f, -0.180f), float2(0.222f, -0.085f), float2(0.160f, -0.158f), float2(0.085f, -0.145f), float2(0.070f, -0.02f)};
static float cosmos_head(float2 p) {
    float d = 9.f;
    bool in = false;
    for (int i = 0, j = 9; i < 10; j = i++) {
        const float2 a = kHead[i], b = kHead[j];
        d = min(d, cosmos_segment(p, a, b).x);
        if ((a.y > p.y) != (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x) in = !in;
    }
    return (in ? -d : d) - 0.020f; // round
}
// x: height, y: distance to the outline.
static float2 cosmos_emblem(float2 q) {
    const float2 p = float2(abs(q.x), q.y);
    float h = 0.05f, all = 9.f, d; // the outline meets nothing lower, so it stays clean
    // The ring, thin above and broad below, and the crescent that carries it.
    d = cosmos_moon(p, 0.f, 1.f, -0.20f, 0.66f);
    h = cosmos_raise(h, d, 0.05f); all = min(all, d);
    d = max(cosmos_moon(p, 0.10f, 1.24f, -0.05f, 1.200f), -p.y);
    const float2 tip = p - float2(1.212f, -0.005f); // its points open like a spear's
    d = min(d, max(abs(tip.x * 0.94f + tip.y * 0.34f) * 1.25f + abs(tip.y * 0.94f - tip.x * 0.34f) * 0.55f - 0.085f, -tip.x - 0.080f));
    h = cosmos_raise(h, d, 0.05f); all = min(all, d);
    // The wing: a horn of three feathers following the ring.
    d = cosmos_moon(p, 0.f, 0.915f, -0.20f, 0.745f);
    d = max(d, p.y - 0.62f);
    for (int i = 0; i < 3; ++i) { // the cuts between them
        const float2 n = float2(i == 0 ? 0.18f : i == 1 ? -0.16f : -0.50f, i == 0 ? 0.984f : i == 1 ? 0.987f : 0.866f);
        d = max(d, 0.008f - abs(p.x * n.x + p.y * n.y - (i == 0 ? -0.14f : i == 1 ? 0.06f : 0.02f)));
    }
    h = cosmos_raise(h, d, 0.075f); all = min(all, d);
    // Long feathers fanning out of the body, the inner ones in front.
    const float rim = length(p - float2(0.f, 0.02f)) - 1.03f;
    d = max(cosmos_blade(p, float2(0.36f, 0.26f), float2(0.80f, 0.90f), 0.085f, 0.095f), rim);
    h = cosmos_raise(h, d, 0.10f); all = min(all, d);
    d = max(cosmos_blade(p, float2(0.24f, 0.30f), float2(0.56f, 1.04f), 0.075f, 0.085f), rim);
    h = cosmos_raise(h, d, 0.125f); all = min(all, d);
    d = max(cosmos_blade(p, float2(0.13f, 0.34f), float2(0.31f, 1.08f), 0.065f, 0.075f), rim);
    h = cosmos_raise(h, d, 0.15f); all = min(all, d);
    // The body widens into the tail; the head looks to the right.
    const float t = clamp((p.y + 0.24f) / 1.25f, 0.f, 1.f);
    d = max((p.x - (0.088f + 0.03f * t + 0.10f * t * t)) * 0.97f, max(-0.20f - p.y, rim - 0.02f));
    d = max(d, -0.06f - p.y);
    if (p.x < 0.5f && p.y < 0.2f) d = min(d, cosmos_head(q));
    h = cosmos_raise(h, d, 0.18f); all = min(all, d);
    const float eye = length(float2(q.x - 0.055f, (q.y + 0.200f) * 1.5f)) / 0.026f;
    h -= 0.03f * exp(-eye * eye);
    if (d < 0.f && p.y > 0.22f) { // plumage cut into the body
        const float v = fract((p.y - p.x * 0.9f) * 6.5f) - 0.5f;
        h -= 0.012f * exp(-v * v * 160.f) * clamp(-d * 30.f, 0.f, 1.f);
    }
    return float2(h, all);
}
// Polished gold: what a curved mirror would show of a dark hall with one warm light.
static float3 cosmos_gold(float2 p, float h, float point, float time) { // h: its height here
    const float e = max(0.003f, point * 0.34f);
    float2 slope = float2(cosmos_emblem(p + float2(e, 0.f)).x - h, cosmos_emblem(p + float2(0.f, e)).x - h) / e;
    slope = float2(clamp(slope.x, -3.f, 3.f), clamp(slope.y, -3.f, 3.f));
    const float wear = cosmos_cloud(p * 3.1f + 5.f), fine = cosmos_noise(float2(p.x * 9.f + p.y * 3.f, p.y * 70.f));
    slope += (wear - 0.47f) * 0.16f;
    const float up = 1.f / sqrt(1.f + slope.x * slope.x + slope.y * slope.y);
    const float2 n = slope * -up;
    const float swing = 0.35f * sin(time * 0.23f);
    const float key = max(0.f, n.x * (-0.42f + swing) + n.y * -0.62f + up * 0.62f);
    const float low = max(0.f, n.x * 0.5f + n.y * 0.75f);
    // Turned metal shines along two opposite rays from its centre.
    const float r = max(length(p), 0.05f);
    const float ray = abs(p.x * (0.62f + swing * 0.5f) - p.y * (0.78f - swing * 0.3f)) / r;
    const float shine = ray * ray * ray * ray * ray * ray * ray * ray * smoothstep(0.35f, 0.95f, r);
    const float tone = 0.02f + 0.84f * key + 0.58f * shine * up + 0.22f * (wear - 0.45f) + 0.03f * (fine - 0.5f) - 0.13f * p.y;
    float3 c = mix(float3(0.13f, 0.035f, 0.012f), float3(0.80f, 0.34f, 0.070f), smoothstep(0.02f, 0.42f, tone));
    c = mix(c, float3(1.f, 0.74f, 0.29f), smoothstep(0.36f, 0.72f, tone));
    c = mix(c, float3(1.f, 0.96f, 0.76f), smoothstep(0.72f, 1.10f, tone));
    c += float3(0.42f, 0.30f, 0.52f) * low * 0.60f; // the nebula, from below
    const float spark = key * key * key * key * key * key;
    c += float3(1.f, 0.90f, 0.62f) * spark * 0.55f * (1.f - up);
    // Now and then a light runs over it.
    const float sweep = (p.x + p.y * 0.55f) - (fract(time / 7.f) * 7.f - 2.2f) * 1.6f;
    c += float3(1.f, 0.88f, 0.58f) * 0.55f * exp(-sweep * sweep * 26.f) * (0.35f + key);
    return c;
}
// How much of the emblem is there. It is the first thing seen: alight as the launcher
// opens, whole a third of a second later. After a while it lets Pegasus have the sky alone.
static float cosmos_forged(float time, float keep) {
    const float t = fract(time / 52.f) * 52.f;
    const float away = smoothstep(38.f, 40.5f, t) * (1.f - smoothstep(47.f, 49.5f, t));
    return max(keep, (0.72f + 0.28f * smoothstep(0.f, 0.35f, time)) * (1.f - away));
}

vertex CosmosVertex cosmos_vertex(uint i [[vertex_id]]) {
    const float2 q = float2(float(i & 1u), float(i >> 1u));
    CosmosVertex v;
    v.position = float4(q.x * 2.f - 1.f, 1.f - q.y * 2.f, 0.f, 1.f);
    v.uv = q;
    return v;
}
fragment float4 cosmos_fragment(CosmosVertex v [[stage_in]], constant CosmosParams& u [[buffer(0)]],
                                texture2d<float, access::sample> ui [[texture(0)]],
                                texture2d<float, access::sample> small [[texture(1)]]) {
    constexpr sampler linear(coord::normalized, address::clamp_to_edge, filter::linear);
    const float w = u.screen.x, h = u.screen.y, time = u.screen.z, back = u.screen.w, launch = u.touch.w;
    const float side = min(w, h), point = 1.f / 402.f; // lengths below: the short side is 1
    const float2 p = float2(v.uv.x * w, v.uv.y * h) / side;
    const float2 centre = float2(u.sky.x * w, u.sky.y * h) / side;
    const float2 q = p - centre;
    const float4 page = ui.sample(linear, float2(v.uv.x, v.uv.y - u.ui.y));
    if (u.sky.w < 0.5f && page.w * u.ui.x > 0.997f && launch <= 0.f) // nothing of the sky shows here
        return float4(clamp(float3(page.x, page.y, page.z) * u.ui.z, float3(0.f, 0.f, 0.f), float3(1.f, 1.f, 1.f)), 1.f);

    float3 c;
    if (u.sky.w > 0.5f) {
        // Gas, folded onto itself so it seems to breathe instead of sliding by.
        const float fold = cosmos_cloud(p * 1.7f + float2(time * 0.012f, -time * 0.008f));
        const float gas = cosmos_cloud(p * 2.3f + fold * 2.1f + float2(-time * 0.01f, time * 0.006f));
        const float near = exp(-dot(float3(q.x, q.y * 0.85f, 0.f), float3(q.x, q.y * 0.85f, 0.f)) * 3.2f);
        const float dense = smoothstep(0.34f, 0.86f, gas);
        c = mix(float3(0.016f, 0.024f, 0.062f), float3(0.030f, 0.046f, 0.125f), 1.f - v.uv.y);
        c += float3(0.085f, 0.170f, 0.430f) * dense * (0.25f + 1.05f * near);
        c += float3(0.330f, 0.110f, 0.420f) * smoothstep(0.5f, 0.95f, fold + 0.25f * gas) * (0.15f + 0.6f * near);
        c += float3(0.620f, 0.380f, 0.140f) * dense * dense * near * 0.34f;
        return float4(sqrt(c.x), sqrt(c.y), sqrt(c.z), 1.f); // eight bits go further in the dark
    }
    c = small.sample(linear, v.uv).xyz;
    c = c * c;

    c += cosmos_stars(p + time * 0.0006f, 0.045f, point, time);
    c += cosmos_stars(p + 4.1f + time * 0.0013f, 0.085f, point * 1.4f, time);
    c += cosmos_stars(p + 9.4f + time * 0.0024f, 0.190f, point * 2.0f, time) * 1.3f;

    const float reach = u.sky.z * h / side; // half the constellation's width
    const float forged = cosmos_forged(time, u.ui.w);
    const float wide = reach * 1.12f;
    c += cosmos_constellation(q / wide, point / wide, time, launch) * (1.f - 0.45f * forged);
    const float unit = reach * 0.77f;
    const float2 m = float2(q.x, q.y + unit * 0.13f) / unit;
    if (forged > 0.f && abs(m.x) < 1.6f && m.y > -1.45f && m.y < 1.75f) {
        const float grainy = forged >= 1.f ? 1.f : cosmos_cloud(m * 3.4f + 2.f) * 0.8f + 0.10f + 0.16f * m.y; // it grows from below
        const float born = (forged * 1.5f - 0.1f) - (1.f - grainy) ;
        const float there = smoothstep(0.f, 0.05f, born);
        const float2 relief = cosmos_emblem(m);
        const float out = relief.y, pixel = 402.f / side * point / unit;
        c *= 1.f - 0.55f * forged * exp(-max(out, 0.f) * 9.f); // it stands before the sky
        c += float3(1.f, 0.56f, 0.18f) * forged * (0.13f + 0.5f * launch) * exp(-max(out, 0.f) * 6.5f);
        const float cover = clamp(-0.9f - out / pixel, 0.f, 1.f) /* the slope needs a neighbour inside */;
        if (cover > 0.f) {
            c = mix(c, cosmos_gold(m, relief.x, point / unit, time) * (1.22f + launch * 1.2f), cover * there);
            const float burn = born / 0.09f;
            c += float3(1.f, 0.66f, 0.26f) * cover * 1.6f * exp(-burn * burn) * (1.f - smoothstep(0.96f, 1.f, forged));
        }
    }

    // A meteor every nine seconds, from a new place each time.
    const float turn = floor(time / 9.f), age = time - turn * 9.f;
    if (age < 1.1f) {
        const float2 from = float2(w / side * (0.35f + 0.75f * cosmos_hash(float2(turn, 2.f))), h / side * 0.38f * cosmos_hash(float2(turn, 5.f)));
        const float2 head = from + float2(-0.95f, 0.52f) * age;
        const float2 s = cosmos_segment(p, head, head - float2(-0.95f, 0.52f) * 0.24f);
        const float fade = smoothstep(0.f, 0.15f, age) * (1.f - smoothstep(0.7f, 1.1f, age)) * (1.f - s.y);
        c += float3(0.80f, 0.90f, 1.f) * fade * (exp(-s.x / point * 1.3f) + 0.18f * exp(-s.x / point * 0.2f));
    }
    c *= 1.f - 0.62f * back;

    // Where the finger came down, cosmo spreads.
    const float ring = length(p - float2(u.touch.x * w, u.touch.y * h) / side);
    if (u.touch.z < 1.2f) {
        const float t = u.touch.z, d = (ring - t * 0.55f) / (0.012f + 0.03f * t);
        c += float3(0.45f, 0.66f, 1.f) * 0.55f * (1.f - t / 1.2f) * (1.f - t / 1.2f) * exp(-d * d);
        c += float3(1.f, 0.82f, 0.46f) * 0.35f * exp(-ring * 9.f) * exp(-t * 5.f);
    }
    c = c / (1.f + max(c.x, max(c.y, c.z)) * 0.22f); // bright cores keep their colour

    c = c * (1.f - page.w * u.ui.x) + float3(page.x, page.y, page.z) * u.ui.x;

    if (launch > 0.f) { // JOGAR: everything rushes into light
        const float r = length(q);
        const float front = launch * launch * 2.6f;
        c += float3(1.f, 0.86f, 0.55f) * ((1.f - smoothstep(front - 0.3f, front + 0.12f, r)) * launch + 0.7f * launch * exp(-abs(r - front) * 9.f));
    }
    const float grain = (cosmos_hash(float2(v.uv.x * w, v.uv.y * h) + fract(time) * 61.f) - 0.5f) / 255.f;
    c = clamp((c + grain) * u.ui.z, float3(0.f, 0.f, 0.f), float3(1.f, 1.f, 1.f));
    return float4(c, 1.f);
}
