#include <metal_stdlib>
using namespace metal;
// The launcher's sky: one full-screen pass draws a slow nebula, three layers of
// stars, the constellation of Pegasus (real positions) with cosmo running through
// it, a meteor now and then, and the interface on top. cosmos-test.cpp runs this
// same file on the CPU.
struct CosmosVertex { float4 position [[position]]; float2 uv; };
struct CosmosParams {
    float4 screen; // width, height in pixels; seconds; how much the sky steps back (0-1)
    float4 touch;  // uv of the last touch, seconds since it, launch (0-1)
    float4 ui;     // interface opacity, its slide in uv, the whole picture's light, unused
    float4 sky;    // centre of the constellation in uv, its half width over the height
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
        const float here = (i > 8 ? float(i) - 2.f : float(i)) + s.y - run;
        const float pulse = exp(-here * here * 7.f);
        sum += float3(0.42f, 0.62f, 1.f) * (0.30f * exp(-d * d * 1.6f) + 0.05f * exp(-d * 0.35f));
        sum += float3(1.f, 0.80f, 0.42f) * (pulse + launch * 1.5f) * (0.9f * exp(-d * d * 0.7f) + 0.22f * exp(-d * 0.22f));
    }
    for (int i = 0; i < 13; ++i) {
        const float3 a = kPegasus[i];
        const float2 e = (p - float2(a.x, a.y)) / point;
        const float d = length(e), size = 4.4f - a.z * 0.75f;
        const float beat = 0.82f + 0.18f * sin(time * (1.1f + 0.17f * float(i)) + float(i) * 2.4f);
        const float rays = exp(-abs(e.x) * 0.22f - abs(e.y) * 2.2f) + exp(-abs(e.y) * 0.22f - abs(e.x) * 2.2f);
        sum += float3(0.9f, 0.95f, 1.f) * (exp(-d * d / (size * size) * 2.2f) + rays * 0.3f * beat * clamp(3.6f - a.z, 0.f, 1.f));
        sum += float3(0.38f, 0.56f, 1.f) * 0.34f * beat * exp(-d / (size * 2.2f));
    }
    return sum;
}

vertex CosmosVertex cosmos_vertex(uint i [[vertex_id]]) {
    const float2 q = float2(float(i & 1u), float(i >> 1u));
    CosmosVertex v;
    v.position = float4(q.x * 2.f - 1.f, 1.f - q.y * 2.f, 0.f, 1.f);
    v.uv = q;
    return v;
}
fragment float4 cosmos_fragment(CosmosVertex v [[stage_in]], constant CosmosParams& u [[buffer(0)]],
                                texture2d<float, access::sample> ui [[texture(0)]]) {
    constexpr sampler linear(coord::normalized, address::clamp_to_edge, filter::linear);
    const float w = u.screen.x, h = u.screen.y, time = u.screen.z, back = u.screen.w, launch = u.touch.w;
    const float side = min(w, h), point = 1.f / 402.f; // lengths below: the short side is 1
    const float2 p = float2(v.uv.x * w, v.uv.y * h) / side;
    const float2 centre = float2(u.sky.x * w, u.sky.y * h) / side;
    const float2 q = p - centre;

    // Gas, folded onto itself so it seems to breathe instead of sliding by.
    const float fold = cosmos_cloud(p * 1.7f + float2(time * 0.012f, -time * 0.008f));
    const float gas = cosmos_cloud(p * 2.3f + fold * 2.1f + float2(-time * 0.01f, time * 0.006f));
    const float near = exp(-dot(float3(q.x, q.y * 0.85f, 0.f), float3(q.x, q.y * 0.85f, 0.f)) * 3.2f);
    const float dense = smoothstep(0.34f, 0.86f, gas);
    float3 c = mix(float3(0.016f, 0.024f, 0.062f), float3(0.030f, 0.046f, 0.125f), 1.f - v.uv.y);
    c += float3(0.085f, 0.170f, 0.430f) * dense * (0.25f + 1.05f * near);
    c += float3(0.330f, 0.110f, 0.420f) * smoothstep(0.5f, 0.95f, fold + 0.25f * gas) * (0.15f + 0.6f * near);
    c += float3(0.620f, 0.380f, 0.140f) * dense * dense * near * 0.34f;

    c += cosmos_stars(p + time * 0.0006f, 0.045f, point, time);
    c += cosmos_stars(p + 4.1f + time * 0.0013f, 0.085f, point * 1.4f, time);
    c += cosmos_stars(p + 9.4f + time * 0.0024f, 0.190f, point * 2.0f, time) * 1.3f;

    const float reach = u.sky.z * h / side; // half the constellation's width
    c += cosmos_constellation(q / reach, point / reach, time, launch);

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

    const float4 page = ui.sample(linear, float2(v.uv.x, v.uv.y - u.ui.y));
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
