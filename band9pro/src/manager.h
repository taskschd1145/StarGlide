/* n67 Manager keeps a writable copy of the firmware table in the resident
 * Supervisor. OPEN_MANAGER calls module_activity_dispatch_install() again
 * and requires exactly that pointer, even if the app is already installed.
 * Use the Supervisor pointer-hook service for this table only. */
static int32_t classifier_hook = -1;
static int32_t resolver_hook = -1;

static int same_image_range(uintptr_t a, uintptr_t b)
{
    /* targets/_families/xiaomi-band-9-pro.toml: supervisor_max_resident. */
    return (a > b ? a - b : b - a) < 184320u;
}

static int32_t remove_entry(const struct canopus_context_v1 *ctx, unsigned index,
                            uintptr_t callback, int32_t *handle)
{
    if (*handle < 0) return 0;
    /* The SDK restores unconditionally. Do not overwrite a later owner. */
    if (load(manager_table + index * sizeof(uintptr_t)) != callback)
        return CANOPUS_SVC_ERR_BUSY;
    int32_t rc = ctx->hook->uninstall(ctx, *handle);
    if (!rc) *handle = -1;
    return rc;
}

static int32_t detach9(const struct canopus_context_v1 *ctx)
{
    if (!manager_table) return detach(ctx);
    __atomic_store_n(&enabled, 0, __ATOMIC_RELEASE);
    if (!canopus_services_has(ctx, CANOPUS_SVC_HOOK, 1) ||
        !ctx->hook || !ctx->hook->uninstall) return CANOPUS_SVC_ERR_UNSUPPORTED;
    int32_t a = remove_entry(ctx, RESOLVE_PATH, (uintptr_t)query_path, &resolver_hook);
    int32_t b = remove_entry(ctx, CLASSIFIER, (uintptr_t)classify, &classifier_hook);
    if (!a && !b) __atomic_store_n(&manager_table, 0, __ATOMIC_RELEASE);
    return a ? a : b;
}

static int manager_ready(uintptr_t base)
{
    return classifier_hook >= 0 && resolver_hook >= 0 &&
           load(SG_TABLE_SLOT) == base &&
           load(base + CLASSIFIER * sizeof(uintptr_t)) == (uintptr_t)classify &&
           load(base + RESOLVE_PATH * sizeof(uintptr_t)) == (uintptr_t)query_path;
}

static int32_t install9(const struct canopus_context_v1 *ctx)
{
    uintptr_t base = load(SG_TABLE_SLOT);
    if (manager_table)
        return manager_ready(manager_table) && __atomic_load_n(&enabled, __ATOMIC_ACQUIRE)
                   ? 0 : CANOPUS_SVC_ERR_BUSY;

    /* The owned loader uses either Kmem or Umem. The context and Manager
     * table are both static Supervisor data. Never hook the flash table. */
    if (previous_table || base == SG_SERVICES ||
        !same_image_range(base, (uintptr_t)ctx))
        return install_dispatch();

    if ((base & 3u) ||
        !((base >= 0x20000000u && base <= 0x20160000u - sizeof table) ||
          (base >= 0x3c000000u && base <= 0x3e000000u - sizeof table)))
        return CANOPUS_SVC_ERR_BUSY;
    if (!canopus_services_has(ctx, CANOPUS_SVC_HOOK, 1) || !ctx->hook ||
        !ctx->hook->install || !ctx->hook->uninstall)
        return CANOPUS_SVC_ERR_UNSUPPORTED;

    /* In the locked Manager the classifier is the only changed entry.
     * Compare code with code: PSRAM may use a separate instruction alias. */
    const volatile uintptr_t *entries = (const volatile uintptr_t *)base;
    const volatile uintptr_t *stock = (const volatile uintptr_t *)SG_SERVICES;
    uintptr_t original = entries[CLASSIFIER];
    if (original == THUMB(SG_CLASSIFY)) return install_dispatch();
    if (!(original & 1u) || original == (uintptr_t)classify ||
        !same_image_range(original, (uintptr_t)ctx->hook->install))
        return CANOPUS_SVC_ERR_BUSY;
    for (unsigned i = 0; i < WORDS; ++i)
        if (i != CLASSIFIER && entries[i] != stock[i])
            return CANOPUS_SVC_ERR_BUSY;
    if (load(SG_TABLE_SLOT) != base || entries[CLASSIFIER] != original)
        return CANOPUS_SVC_ERR_BUSY;

    __atomic_store_n(&manager_table, base, __ATOMIC_RELEASE);
    classifier_hook = ctx->hook->install(ctx, (uintptr_t)&entries[CLASSIFIER],
        (uintptr_t)classify, &previous_classify, CANOPUS_HOOK_POINTER);
    if (classifier_hook < 0) {
        __atomic_store_n(&manager_table, 0, __ATOMIC_RELEASE);
        return classifier_hook;
    }
    int32_t rc = CANOPUS_SVC_ERR_BUSY;
    if (previous_classify == original && load(SG_TABLE_SLOT) == base &&
        entries[RESOLVE_PATH] == THUMB(SG_RESOLVE)) {
        resolver_hook = ctx->hook->install(ctx, (uintptr_t)&entries[RESOLVE_PATH],
            (uintptr_t)query_path, &previous_resolve, CANOPUS_HOOK_POINTER);
        if (resolver_hook < 0) rc = resolver_hook;
        else if (previous_resolve == THUMB(SG_RESOLVE) && manager_ready(base)) {
            __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
            return 0;
        }
    }
    int32_t rollback = detach9(ctx);
    return rollback ? rollback : rc;
}

static int32_t activate9(const struct canopus_context_v1 *ctx)
{
    /* Keep the normal path for the stock-table firmware harness. */
    if (!ctx) return activate(ctx);
    if (!compatible()) return CANOPUS_SVC_ERR_UNSUPPORTED;
    return install9(ctx);
}
