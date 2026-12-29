// Compile against the actual edited header plus pre-patch fin and the scalar
// reference half of ps2_vu_lift.cpp, extracted by test_vu_zero.py.
#include "runtime/ps2_vu_lift_rt.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>

#pragma float_control(precise, on, push)
#pragma fp_contract(off)
namespace vl
{
#include "reference.inc"
    static unsigned long long calls;
    VL_NOINLINE uint32_t finSlow(int kind, __m128 *r, const __m128 *a, const __m128 *b, const __m128 *acc, int m, int fast)
    {
        ++calls;
        return finSlowReference(kind, r, a, b, acc, m, fast);
    }
    VL_NOINLINE uint32_t stickySlow(const __m128 *a, const __m128 *b, const __m128 *p, int m, int fast)
    {
        ++calls;
        return stickySlowReference(a, b, p, m, fast);
    }
}
static unsigned long long total, failures, oldCalls, newCalls;
static unsigned rng = 42;
static unsigned nextWord()
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}
static __m128 input()
{
    static constexpr unsigned edges[] = {0, 0, 0, 0x80000000u, 0x80000000u, 1, 0x80000001u,
        0x007fffffu, 0x00800000u, 0x00800001u, 0x80800000u, 0x80800001u, 0x00ffffffu,
        0x01000000u, 0x3f800000u, 0xbf800000u, 0x3f000000u, 0x7f000000u, 0xff000000u,
        0x7f7fffffu, 0xff7fffffu, 0x7f800000u, 0xff800000u, 0x7fffffffu};
    unsigned lane[4];
    for (auto &x : lane)
    {
        const unsigned v = nextWord();
        x = v & 1u ? v : edges[(v >> 1) % (sizeof(edges) / sizeof(*edges))];
    }
    __m128 result;
    std::memcpy(&result, lane, sizeof result);
    return vl::nrm(result);
}
template<int K, int M>
static void check(__m128 a, __m128 b, __m128 acc)
{
    using namespace vl;
    __m128 p = _mm_mul_ps(a, b);
    __m128 r;
    if constexpr (K == kAdd) r = p = _mm_add_ps(a, b);
    else if constexpr (K == kSub) r = p = _mm_sub_ps(a, b);
    else if constexpr (K == kMadd) r = _mm_add_ps(acc, p);
    else if constexpr (K == kMsub || K == kOpmsub) r = _mm_sub_ps(acc, p);
    else r = p;
    if constexpr (K == kOpmula || K == kOpmsub)
        r = _mm_blend_ps(r, _mm_setzero_ps(), 8);
    uint32_t om, oc, oe, nm, nc, ne;
    const auto begin = calls;
    const auto old = oldFin<K,M>(r, a, b, acc, p, om, oc, oe);
    const auto mid = calls;
    const auto now = fin<K,M>(r, a, b, acc, p, nm, nc, ne);
    oldCalls += mid - begin;
    newCalls += calls - mid;
    ++total;
    if (om != nm || oc != nc || oe != ne || std::memcmp(&old, &now, sizeof old))
    {
        if (++failures <= 10)
            std::printf("mismatch op=%d mask=%x mxcsr=%x old=%x/%x/%x now=%x/%x/%x\n",
                        K,M,_mm_getcsr(),om,oc,oe,nm,nc,ne);
    }
}
template<int K, int M>
static void all(__m128 a, __m128 b, __m128 acc)
{
    check<K,M>(a,b,acc);
    if constexpr (M < 15) all<K,M+1>(a,b,acc);
    else if constexpr (K < vl::kOpmula) all<K+1,1>(a,b,acc);
}
int main(int argc, char **argv)
{
    const unsigned count = argc > 1 ? static_cast<unsigned>(std::atoi(argv[1])) : 4096;
    const unsigned saved = _mm_getcsr();
    for (unsigned mode = 0; mode < 16; ++mode)
    {
        _mm_setcsr((saved & ~0xe040u) | ((mode & 3) << 13) | ((mode & 4) << 13) | ((mode & 8) << 3));
        for (unsigned i = 0; i < count; ++i)
        {
            __m128 a = input(), b = input(), c = input();
            switch (i % 16)
            {
            case 0: b = a; break;
            case 1: b = _mm_xor_ps(a, _mm_set1_ps(-0.0f)); break;
            case 2: c = vl::nrm(_mm_mul_ps(a,b)); break;
            case 3: a = _mm_set1_ps(-0.0f); c = _mm_setzero_ps(); break;
            case 4: b = _mm_setzero_ps(); c = _mm_set1_ps(-0.0f); break;
            case 5: a = _mm_set1_ps(FLT_MIN); b = _mm_set1_ps(FLT_MIN); c = _mm_setzero_ps(); break;
            case 6: a = _mm_set1_ps(FLT_MIN); b = _mm_set1_ps(vl::bitsf(0x00800001u)); break;
            default: break;
            }
            all<vl::kAdd,1>(a,b,c);
        }
    }
    _mm_setcsr(saved);
    std::printf("7 ops, 15 masks, 4 rounding modes x FTZ/DAZ off/on, %llu vectors, %llu differences, slow helpers %llu -> %llu\n",
                total, failures, oldCalls, newCalls);
    return failures || !total || newCalls >= oldCalls;
}
#pragma float_control(pop)
