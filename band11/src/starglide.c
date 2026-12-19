/* 星渡 StarGlide, Xiaomi Band 11 / NFC / band11 / 4.100.179 only. */
#include "canopus_module_entry.h"

#ifndef CANOPUS_VENEER_XIAOMI_BAND_11_4_100_179_H
#error "Requires the band11 4.100.179 target pack"
#endif

struct span { uintptr_t address; unsigned size; };
#include "port.h"
/* band11 descriptor prefix, only used at the verified UI entry points. */
typedef struct {
    uint8_t unused[20];
    uint32_t id;
    uint8_t flags, padding[11];
    uint32_t animating;
    uint8_t state, policy, kind, extra;
    uint32_t reserved;
    void *root;
    uint8_t callbacks[52];
    uintptr_t back;
} Page;
typedef int32_t (*Back)(Page *, void *);
typedef Page *(*Resolve)(const char *);
typedef Page *(*PageAt)(int32_t);
typedef Page *(*Lookup)(uint32_t);
typedef uint32_t (*Mode)(void);
#define THUMB(x) ((x) | 1u)
#define SLOT(a) ((uintptr_t *)(uintptr_t)(a))
#define CALLER ((uintptr_t)__builtin_return_address(0))
enum { CLASSIFIER = 13, RESOLVE_PATH = 22, WORDS = 48, COMPLETE = 0x48 };
static uintptr_t table[WORDS];
static int enabled;

_Static_assert(offsetof(Page, id) == 20 && offsetof(Page, root) == 48 && offsetof(Page, back) == 104, "page layout");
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
    return h == UINT32_C(0x19b41691);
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
        pending.accepted = replace((uintptr_t)&page->back,
                                   (uintptr_t)pass_once, THUMB(SG_QUICK_BACK));
        return !pending.accepted;
    }
    return ((Back)THUMB(SG_QUICK_BACK))(page, payload);
}

static int animate_exit(Page *page)
{
    if (!page || pending.page || load(SG_TABLE_SLOT) != (uintptr_t)table ||
        *(volatile uint8_t *)SG_MODE != 2) return 0;
    const uint16_t *stack = (const uint16_t *)SG_FOREGROUND;
    if (!stack[0] || stack[1] < 2) return 0;
    PageAt at = (PageAt)THUMB(SG_PAGE_AT);
    Lookup lookup = (Lookup)THUMB(SG_LOOKUP);
    if (at(-1) != page || page->kind != 3 || (page->id >> 16) < 256 || (page->id >> 16) >= 4096 ||
        page->state != 0x11 || (page->flags & 3u) == 1u ||
        page->animating || !page->root || page->back != THUMB(SG_QUICK_BACK) ||
        lookup(page->id) != page || lookup(UINT32_MAX)) return 0;
    Page *below = at(-2);
    if (!below || below == page || below->animating) return 0;
    if (!below->root && below->state != 2 && below->state != 4) return 0;

    struct gesture event = {0, 0, 0, COMPLETE};
    uintptr_t slot = (uintptr_t)&page->back;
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

/* A NULL resolution yields id 0, which would pop the next page. Instead
 * supply an unused, nonzero ID to the stock by-id lookup after a successful
 * animated pop. Only the id is read by path_query. The normal miss is logged. */
static const Page consumed = { .id = UINT32_MAX };

/* The stock path_query frame saves LR at +12. navigate_back saves the
 * caller LR at +68 and keeps the event number in r5 relative to this SP.
 * Read only after matching each parent. No saved registers are modified. */
__attribute__((used,noinline))
static const Page *resolve_event(const char *path, const volatile uintptr_t *frame,
                                 uintptr_t caller, uint32_t event)
{
    Page *page = ((Resolve)THUMB(SG_RESOLVE))(path);
    if (caller == THUMB(SG_QUERY_LR) && frame[3] == THUMB(SG_NAV_LR) &&
        frame[17] == THUMB(SG_EXIT_LR) && event == 4 &&
        __atomic_load_n(&enabled, __ATOMIC_ACQUIRE) && animate_exit(page))
        return &consumed;
    return page;
}

__attribute__((naked)) static const Page *query_path(const char *path)
{
    __asm volatile("mov r1, sp\nmov r3, r5\nmov r2, lr\nb resolve_event");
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
    uintptr_t current = load(SG_TABLE_SLOT);
    if (current == (uintptr_t)table) {
        __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
        return 0;
    }
    if (current != SG_SERVICES)
        return CANOPUS_SVC_ERR_BUSY;
    for (unsigned i = 0; i < WORDS; ++i)
        table[i] = ((volatile const uintptr_t *)SG_SERVICES)[i];
    if (table[CLASSIFIER] != THUMB(SG_CLASSIFY) || table[RESOLVE_PATH] != THUMB(SG_RESOLVE))
        return CANOPUS_SVC_ERR_UNSUPPORTED;
    table[CLASSIFIER] = (uintptr_t)classify;
    table[RESOLVE_PATH] = (uintptr_t)query_path;
    if (!replace(SG_TABLE_SLOT, current, (uintptr_t)table)) return CANOPUS_SVC_ERR_BUSY;
    __atomic_store_n(&enabled, 1, __ATOMIC_RELEASE);
    return 0;
}

static int32_t detach(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    __atomic_store_n(&enabled, 0, __ATOMIC_RELEASE);
    replace(SG_TABLE_SLOT, (uintptr_t)table, SG_SERVICES);
    return 0;
}

static int32_t query(struct canopus_status_writer_v1 *writer) { (void)writer; return 0; }
static const struct canopus_module_descriptor_v1 descriptor = {
    sizeof(struct canopus_module_descriptor_v1), CANOPUS_ABI_MAJOR, CANOPUS_ABI_MINOR, 0u,
    "starglide", "0.1.0", "band11-4.100.179", CANOPUS_TARGET_ID,
    prepare, activate, detach, detach, query, 0, 0,
};
CANOPUS_MODULE_ENTRY(descriptor)
