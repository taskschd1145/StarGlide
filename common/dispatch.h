/* Shared dispatch lifecycle. The port supplies the table layout and callbacks.
 * The supervisor serializes lifecycle calls. Do not edit a published table:
 * a later owner may still be forwarding through it even after detach. */
static uintptr_t previous_table;

static int ram_span(uintptr_t p, unsigned bytes)
{
    /* Conservative windows used by the ARM fixtures. Bounds are a filter,
     * not proof of mapping or of another module's lifetime. */
    return (p >= 0x20000000u && p <= 0x20200000u - bytes) ||
           (p >= 0x21000000u && p <= 0x21050000u - bytes);
}

static int callable_entry(uintptr_t entry)
{
    if (!(entry & 1u)) return 0;
    uintptr_t address = entry - 1u;
    /* Firmware text addresses recorded by each target pack. */
    return (address >= 0x0c000000u && address < 0x0d000000u) ||
           ram_span(address, 2u);
}

static int install_dispatch(void)
{
    uintptr_t current = load(SG_TABLE_SLOT);
#ifdef SG_NAV_SLOT
    uintptr_t nav = load(SG_NAV_SLOT);
#endif
    if (current == (uintptr_t)table) {
        if (!previous_table || table[CLASSIFIER] != (uintptr_t)classify)
            return CANOPUS_SVC_ERR_BUSY;
#ifdef SG_NAV_SLOT
        if (nav != (uintptr_t)navigate) return CANOPUS_SVC_ERR_BUSY;
#else
        if (table[RESOLVE_PATH] != (uintptr_t)query_path)
            return CANOPUS_SVC_ERR_BUSY;
#endif
        __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
        return 0;
    }
    if (previous_table) return CANOPUS_SVC_ERR_BUSY;
#ifdef SG_NAV_SLOT
    /* Band 10 Pro uses a separate navigation slot. Never displace its owner. */
    if (nav != THUMB(SG_NAVIGATE_BACK)) return CANOPUS_SVC_ERR_BUSY;
#endif
    const volatile uintptr_t *stock = (const volatile uintptr_t *)SG_SERVICES;
    if (stock[CLASSIFIER] != THUMB(SG_CLASSIFY) ||
        stock[RESOLVE_PATH] != THUMB(SG_RESOLVE))
        return CANOPUS_SVC_ERR_UNSUPPORTED;

    if (current != SG_SERVICES &&
        ((current & 3u) || !ram_span(current, sizeof table) ||
         (current < (uintptr_t)table + sizeof table &&
          current + sizeof table > (uintptr_t)table)))
        return CANOPUS_SVC_ERR_BUSY;

    const volatile uintptr_t *source = (const volatile uintptr_t *)current;
    for (unsigned i = 0; i < WORDS; ++i) {
        uintptr_t entry = source[i];
        /* Accept exact firmware entries (including reserved slots) or
         * Thumb callbacks in RAM. Reject copies of our own hooks. */
        if (entry != stock[i] &&
            (!callable_entry(entry) ||
             entry == (uintptr_t)classify ||
#ifdef SG_NAV_SLOT
             entry == (uintptr_t)navigate
#else
             entry == (uintptr_t)query_path
#endif
            )) return CANOPUS_SVC_ERR_BUSY;
        table[i] = entry;
    }
    for (unsigned i = 0; i < WORDS; ++i)
        if (source[i] != table[i]) return CANOPUS_SVC_ERR_BUSY;

    /* Publish forwarding targets before a reader can see our callbacks. */
    previous_classify = table[CLASSIFIER];
    previous_resolve = table[RESOLVE_PATH];
    table[CLASSIFIER] = (uintptr_t)classify;
#ifndef SG_NAV_SLOT
    table[RESOLVE_PATH] = (uintptr_t)query_path;
#endif
    if (!replace(SG_TABLE_SLOT, current, (uintptr_t)table))
        return CANOPUS_SVC_ERR_BUSY;
    previous_table = current;
#ifdef SG_NAV_SLOT
    if (!replace(SG_NAV_SLOT, nav, (uintptr_t)navigate)) {
        if (replace(SG_TABLE_SLOT, (uintptr_t)table, current)) previous_table = 0;
        return CANOPUS_SVC_ERR_BUSY;
    }
#endif
    __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
    return 0;
}

static int32_t activate(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    if (!compatible()) return CANOPUS_SVC_ERR_UNSUPPORTED;
    return install_dispatch();
}

static int32_t detach(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    __atomic_store_n(&enabled, 0, __ATOMIC_RELEASE);
    if (!previous_table) return 0;
#ifdef SG_NAV_SLOT
    replace(SG_NAV_SLOT, (uintptr_t)navigate, THUMB(SG_NAVIGATE_BACK));
#endif
    if (replace(SG_TABLE_SLOT, (uintptr_t)table, previous_table))
        previous_table = 0;
    return 0;
}
