// The game's limiter calls Sleep(0) at 00444946 until edi:ebx (counter at the last frame)
// plus the period at [esi+0x280] has passed. Most of that is slept here in one go. The
// spare is how late this thread has lately woken: the loop, not this, ends the frame.
static std::atomic<double> g_frame_spare{0.0012}; // seconds
static bool ssss_frame_wait(X86 *c) {
    const uint32_t sp = c->r[R_ESP], at = c->r[R_ESI] + 0x280u;
    if (!gm_valid(sp, 8) || rd32(sp) != 0x0044494cu || rd32(sp + 4) || !gm_valid(at, 4) ||
        sched_free_running())
        return false;
    const uint32_t bits = rd32(at);
    float period;
    memcpy(&period, &bits, 4);
    if (!(period > 0.004f && period < 0.1f))
        return false;
    const uint64_t from = uint64_t(c->r[R_EBX]) << 32 | c->r[R_EDI];
    const int64_t passed = int64_t(host_micros() * 10ull - from); // 100 ns
    if (passed < 0 || passed > 1000000)
        return false;
    const double spare = g_frame_spare.load(std::memory_order_relaxed);
    const double rest = double(period) - double(passed) * 1e-7 - spare;
    if (rest < 0.0005)
        return false;
    sched_run_checkpoint();
    GuestThread *me = cur_thread();
    g_sched_m.lock();
    const double until = sched_now() + rest;
    me->blocked = true;
    me->wait_kind = W_NONE;
    me->wait_n = 0;
    me->has_deadline = true;
    me->deadline = until;
    g_sched_m.unlock();
    guest_block("frame");
    const double late = sched_now() - until;
    g_frame_spare.store(late > spare * 0.7 ? std::min(0.004, late * 1.4 + 0.0002)
                                           : std::max(0.0008, spare * 0.998),
                        std::memory_order_relaxed);
    return true;
}
