/* 星渡 StarGlide, Xiaomi Band 10 Pro / p67 / 3.101.043 only. */
#include "canopus_module_entry.h"

#ifndef CANOPUS_VENEER_XIAOMI_BAND_10_PRO_3_101_043_H
#error "Requires the p67 3.101.043 target pack"
#endif

struct span { uintptr_t address; unsigned size; };
#include "port.h"
typedef firmware_page_descriptor Page;
typedef int32_t (*Navigate)(void *);
typedef int32_t (*Back)(Page *, void *);
typedef Page *(*Resolve)(const char *);
typedef Page *(*PageAt)(const void *, uint32_t);
typedef uint32_t (*Mode)(void);
#define THUMB(x) ((x) | 1u)
#define SLOT(a) ((uintptr_t *)(uintptr_t)(a))
#define CALLER ((uintptr_t)__builtin_return_address(0))
enum { CLASSIFIER = 13, RESOLVE_PATH = 21, WORDS = 34, COMPLETE = 0x4a };
static uintptr_t table[WORDS];
static int enabled;

_Static_assert(sizeof(Page) == 116 && offsetof(Page, extension_callback_104) == 104, "page layout");
_Static_assert(sizeof(uintptr_t) == 4, "ARM32 only");

static uintptr_t load(uintptr_t address)
{
    return __atomic_load_n(SLOT(address), __ATOMIC_ACQUIRE);
}

static int replace(uintptr_t address, uintptr_t old, uintptr_t next)
{
    return __atomic_compare_exchange_n(SLOT(address), &old, next, 0,
                                      __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}

/* Fast mismatch detection, in addition to the SDK build guard and package SHA. */
static int compatible(void)
{
    if (canopus_identity_guard() != 0) return 0;
    uint32_t h = UINT32_C(2166136261);
    for (unsigned i = 0; i < sizeof windows / sizeof windows[0]; ++i) {
        const volatile uint8_t *p = (const volatile uint8_t *)windows[i].address;
        for (unsigned j = 0; j < windows[i].size; ++j)
            h = (h ^ p[j]) * UINT32_C(16777619);
    }
    return h == UINT32_C(0xa7d9b581);
}

/* This is a shared service. In particular, registration must still see a
 * QuickApp. Only the page transition dispatcher's BLX gets a different answer. */
__attribute__((noinline)) static int32_t classify(uint32_t id)
{
    if (CALLER == THUMB(SG_OPEN_LR) && __atomic_load_n(&enabled, __ATOMIC_ACQUIRE))
        return 0;
    return ((int32_t (*)(uint32_t))THUMB(SG_CLASSIFY))(id);
}

struct gesture {
    uint32_t type;
    void *root;
    uint32_t reserved;
    uint32_t phase;
};
struct pending {
    Page *page;
    void *payload;
    int accepted;
};
static struct pending pending;

/* The app has already asked to exit. For precisely this synchronous event,
 * let the system perform its normal pop. Restore the callback BEFORE the
 * firmware can release the page. Never keep a page alive ourselves. */
static int32_t pass_once(Page *page, void *payload)
{
    if (page == pending.page && payload == pending.payload) {
        pending.accepted = replace((uintptr_t)&page->extension_callback_104,
                                   (uintptr_t)pass_once, THUMB(SG_QUICK_BACK));
        return !pending.accepted;
    }
    return ((Back)THUMB(SG_QUICK_BACK))(page, payload);
}

static int animate_exit(const uint32_t *request)
{
    if (!request || request[1] || !request[4] || pending.page ||
        load(SG_TABLE_SLOT) != (uintptr_t)table ||
        ((Mode)THUMB(SG_MODE))() != 2) return 0;

    const uint16_t *stack = (const uint16_t *)SG_FOREGROUND;
    unsigned count = stack[1];
    if (!stack[0] || count < 2) return 0;
    PageAt at = (PageAt)THUMB(SG_PAGE_AT);
    Page *page = at(stack, count - 1);
    if (!page || page->page_kind != 3 || page->app_id <= 255 ||
        page->lifecycle_state != 0x11 || (page->flags & 3u) == 1u ||
        page->async_destroy_state || !page->root_object ||
        (uintptr_t)page->extension_callback_104 != THUMB(SG_QUICK_BACK)) return 0;

    /* Use the stock resolver, just as navigate_back does. An exit from a
     * background app must never pop the foreground page. */
    if (((Resolve)THUMB(SG_RESOLVE))((const char *)request[4]) != page) return 0;
    Page *below = at(stack, count - 2);
    if (!below || below == page || below->async_destroy_state) return 0;
    /* The previous page need not have a cached LVGL tree. In states 2 and 4
     * the stock pop recreates it before the system handler requests its root. */
    if (!below->root_object && below->lifecycle_state != 2 &&
        below->lifecycle_state != 4) return 0;

    struct gesture event = {0, 0, 0, COMPLETE};
    uintptr_t slot = (uintptr_t)&page->extension_callback_104;
    pending.payload = &event.root;
    pending.accepted = 0;
    pending.page = page;
    if (replace(slot, THUMB(SG_QUICK_BACK), (uintptr_t)pass_once)) {
        ((Back)THUMB(SG_SYSTEM_BACK))(0, &event);
        if (!pending.accepted) replace(slot, (uintptr_t)pass_once, THUMB(SG_QUICK_BACK));
    }
    pending.page = 0;
    pending.payload = 0;
    return pending.accepted;
}

__attribute__((noinline)) static int32_t navigate(void *request)
{
    /* The caller ignores the result of normal request-exit. Preserve the
     * original result for every other caller, including OOM and uninstall. */
    if (CALLER == THUMB(SG_EXIT_LR) && __atomic_load_n(&enabled, __ATOMIC_ACQUIRE)
        && animate_exit(request)) return 0;
    return ((Navigate)THUMB(SG_NAVIGATE_BACK))(request);
}

static int32_t prepare(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    return compatible() ? 0 : CANOPUS_SVC_ERR_UNSUPPORTED;
}

static int32_t activate(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    if (!compatible()) return CANOPUS_SVC_ERR_UNSUPPORTED;
    uintptr_t current = load(SG_TABLE_SLOT), nav = load(SG_NAV_SLOT);
    if (current == (uintptr_t)table && nav == (uintptr_t)navigate) {
        __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
        return 0;
    }
    if (current != SG_SERVICES || nav != THUMB(SG_NAVIGATE_BACK))
        return CANOPUS_SVC_ERR_BUSY;
    for (unsigned i = 0; i < WORDS; ++i)
        table[i] = ((volatile const uintptr_t *)SG_SERVICES)[i];
    if (table[CLASSIFIER] != THUMB(SG_CLASSIFY) || table[RESOLVE_PATH] != THUMB(SG_RESOLVE))
        return CANOPUS_SVC_ERR_UNSUPPORTED;
    table[CLASSIFIER] = (uintptr_t)classify;
    if (!replace(SG_TABLE_SLOT, current, (uintptr_t)table)) return CANOPUS_SVC_ERR_BUSY;
    if (!replace(SG_NAV_SLOT, nav, (uintptr_t)navigate)) {
        replace(SG_TABLE_SLOT, (uintptr_t)table, current);
        return CANOPUS_SVC_ERR_BUSY;
    }
    __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
    return 0;
}

static int32_t detach(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    __atomic_store_n(&enabled, 0, __ATOMIC_RELEASE);
    replace(SG_NAV_SLOT, (uintptr_t)navigate, THUMB(SG_NAVIGATE_BACK));
    replace(SG_TABLE_SLOT, (uintptr_t)table, SG_SERVICES);
    return 0;
}

static int32_t query(struct canopus_status_writer_v1 *writer) { (void)writer; return 0; }
static const struct canopus_module_descriptor_v1 descriptor = {
    sizeof(struct canopus_module_descriptor_v1), CANOPUS_ABI_MAJOR, CANOPUS_ABI_MINOR, 0u,
    "starglide", "0.1.0", "p67-043", CANOPUS_TARGET_ID,
    prepare, activate, detach, detach, query, 0, 0,
};
CANOPUS_MODULE_ENTRY(descriptor)
