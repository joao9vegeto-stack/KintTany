// Does this draw paint every pixel of its target? Then the target's old contents need not
// be read back into tile memory. The vertex shader itself is evaluated for the four
// corners, on the CPU; anything not understood answers "no", which only costs time.
#pragma once
#include "../../../dx/d3d9_shader.h"
#include <cmath>
#include <cstdint>
#include <cstring>
namespace ssss_cover {
struct Value {
    float v[4] = {};
    uint32_t known = 0; // a bit per component
};
struct Corner {
    Value input[16];
};
inline bool position(const d9sh::Program &p, const Corner &in, const float *consts, uint32_t count,
                     float out[4]) {
    using namespace d9sh;
    if (!p.ok || p.pixel || p.code.size() > 256)
        return false;
    Value temp[32], pos;
    uint32_t pos_reg = UINT32_MAX;
    if (p.major >= 3)
        for (const DclIn &d : p.outputs)
            if (d.usage == 0 && d.usage_index == 0)
                pos_reg = d.index;
    auto constant = [&](uint32_t i) {
        Value r;
        auto def = p.defs.find(i);
        if (def != p.defs.end())
            memcpy(r.v, def->second.data(), 16);
        else if (i < count && consts)
            memcpy(r.v, consts + i * 4, 16);
        r.known = 15;
        return r;
    };
    auto read = [&](const Src &s, uint32_t step) {
        Value r, o;
        if (s.rel || s.rel_loop)
            return o;
        const uint32_t i = s.index + step;
        if (s.type == R_TEMP && i < 32)
            r = temp[i];
        else if (s.type == R_INPUT && i < 16)
            r = in.input[i];
        else if (s.type == R_CONST)
            r = constant(i);
        if (s.mod != 0 && s.mod != 1 && s.mod != 11 && s.mod != 12)
            return o;
        for (int k = 0; k < 4; ++k) {
            const uint32_t from = s.swz >> (2 * k) & 3;
            float f = r.v[from];
            if (s.mod >= 11)
                f = std::fabs(f);
            if (s.mod == 1 || s.mod == 12)
                f = -f;
            o.v[k] = f;
            o.known |= (r.known >> from & 1) << k;
        }
        return o;
    };
    for (const Inst &in_ : p.code) {
        const uint32_t op = in_.op;
        if (op == OP_NOP || op == OP_DCL || op == OP_DEF || op == OP_DEFB || op == OP_DEFI ||
            op == OP_COMMENT || op == OP_END)
            continue;
        if ((op >= 25 && op <= 30) || (op >= OP_REP && op <= OP_BREAKC))
            return false; // flow control
        if (!in_.has_dst)
            continue;
        Value r;
        const Value a = in_.nsrc > 0 ? read(in_.src[0], 0) : Value{};
        const Value b = in_.nsrc > 1 ? read(in_.src[1], 0) : Value{};
        const Value c = in_.nsrc > 2 ? read(in_.src[2], 0) : Value{};
        const uint32_t ab = a.known & b.known, abc = ab & c.known;
        auto dot = [](const Value &x, const Value &y, int n) {
            float s = 0;
            for (int k = 0; k < n; ++k)
                s += x.v[k] * y.v[k];
            return s;
        };
        auto all = [&](float f, bool ok) {
            for (float &x : r.v)
                x = f;
            r.known = ok ? 15 : 0;
        };
        switch (op) {
        case OP_MOV:
            r = a;
            break;
        case OP_ADD:
        case OP_SUB:
        case OP_MUL:
        case OP_MIN:
        case OP_MAX:
        case OP_SLT:
        case OP_SGE:
            for (int k = 0; k < 4; ++k) {
                const float x = a.v[k], y = b.v[k];
                r.v[k] = op == OP_ADD   ? x + y
                         : op == OP_SUB ? x - y
                         : op == OP_MUL ? x * y
                         : op == OP_MIN ? (x < y ? x : y)
                         : op == OP_MAX ? (x > y ? x : y)
                         : op == OP_SLT ? (x < y ? 1.f : 0.f)
                                        : (x >= y ? 1.f : 0.f);
            }
            r.known = ab;
            break;
        case OP_MAD:
            for (int k = 0; k < 4; ++k)
                r.v[k] = a.v[k] * b.v[k] + c.v[k];
            r.known = abc;
            break;
        case OP_LRP:
            for (int k = 0; k < 4; ++k)
                r.v[k] = a.v[k] * (b.v[k] - c.v[k]) + c.v[k];
            r.known = abc;
            break;
        case OP_RCP:
            all(a.v[0] != 0 ? 1.f / a.v[0] : 0, (a.known & 1) && a.v[0] != 0);
            break;
        case OP_DP3:
            all(dot(a, b, 3), (ab & 7) == 7);
            break;
        case OP_DP4:
            all(dot(a, b, 4), ab == 15);
            break;
        case OP_M4X4:
        case OP_M4X3:
        case OP_M3X4:
        case OP_M3X3:
        case OP_M3X2: {
            const int n = op == OP_M4X4 || op == OP_M4X3 ? 4 : 3;
            const int rows = op == OP_M4X4 || op == OP_M3X4 ? 4 : op == OP_M3X2 ? 2 : 3;
            for (int k = 0; k < rows; ++k) {
                const Value row = read(in_.src[1], (uint32_t)k);
                r.v[k] = dot(a, row, n);
                const uint32_t need = n == 4 ? 15 : 7;
                r.known |= ((a.known & row.known & need) == need ? 1u : 0u) << k;
            }
            break;
        }
        default:
            break; // the result stays unknown
        }
        Value *d = nullptr;
        if (in_.dst.type == R_TEMP && in_.dst.index < 32)
            d = &temp[in_.dst.index];
        else if (in_.dst.type == R_RASTOUT && in_.dst.index == 0)
            d = &pos;
        else if (p.major >= 3 && in_.dst.type == R_TEXCRDOUT && in_.dst.index == pos_reg)
            d = &pos;
        if (!d)
            continue;
        for (int k = 0; k < 4; ++k)
            if (in_.dst.mask >> k & 1) {
                float f = r.v[k];
                if (in_.dst.saturate)
                    f = f < 0 ? 0 : f > 1 ? 1 : f;
                d->v[k] = f;
                d->known = (d->known & ~(1u << k)) | (r.known >> k & 1) << k;
            }
        if (in_.dst.shift)
            d->known &= ~in_.dst.mask;
    }
    if (pos.known != 15)
        return false;
    memcpy(out, pos.v, 16);
    for (int k = 0; k < 4; ++k)
        if (!std::isfinite(out[k]))
            return false;
    return true;
}
// Four clip-space corners of a fan or a strip against a w x h target drawn through
// `viewport`, in the game's pixels; `scale` is real pixels per game pixel.
inline bool covers(const float corner[4][4], bool strip, uint32_t cull, const int32_t viewport[4],
                   uint32_t w, uint32_t h, float scale) {
    float x[4], y[4];
    for (int i = 0; i < 4; ++i) {
        const float *c = corner[i];
        if (!(c[3] > 1e-6f) || c[2] < 0 || c[2] > c[3])
            return false;
        // The half pixel of D3D9, as the vertex shaders add it.
        x[i] = viewport[0] + (c[0] / c[3] * .5f + .5f) * viewport[2] + 63.f / 128.f;
        y[i] = viewport[1] + (.5f - c[1] / c[3] * .5f) * viewport[3] + 63.f / 128.f;
    }
    const int order[4] = {0, 1, strip ? 3 : 2, strip ? 2 : 3}; // around the edge
    float lo_x = x[0], hi_x = x[0], lo_y = y[0], hi_y = y[0];
    for (int i = 1; i < 4; ++i) {
        lo_x = std::fmin(lo_x, x[i]);
        hi_x = std::fmax(hi_x, x[i]);
        lo_y = std::fmin(lo_y, y[i]);
        hi_y = std::fmax(hi_y, y[i]);
    }
    const float near_ = .01f;
    float area = 0;
    for (int i = 0; i < 4; ++i) {
        const int a = order[i], b = order[(i + 1) & 3];
        const bool on_x = std::fabs(x[a] - lo_x) < near_ || std::fabs(x[a] - hi_x) < near_;
        const bool on_y = std::fabs(y[a] - lo_y) < near_ || std::fabs(y[a] - hi_y) < near_;
        const bool dx = std::fabs(x[a] - x[b]) > near_, dy = std::fabs(y[a] - y[b]) > near_;
        if (!on_x || !on_y || dx == dy)
            return false; // not an upright rectangle walked along its edge
        area += x[a] * y[b] - x[b] * y[a];
    }
    // y grows downwards here, so a positive area is clockwise on the screen.
    if ((cull == 2 && area > 0) || (cull == 3 && area < 0) || cull < 1 || cull > 3)
        return false;
    const float edge = .5f / scale - .001f;
    return lo_x <= edge && lo_y <= edge && hi_x >= w - edge && hi_y >= h - edge &&
           viewport[0] <= 0 && viewport[1] <= 0 && viewport[0] + viewport[2] >= (int32_t)w &&
           viewport[1] + viewport[3] >= (int32_t)h;
}
} // namespace ssss_cover
