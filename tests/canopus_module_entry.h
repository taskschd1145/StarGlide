/* Test-only declarations. No firmware calls or ABI compatibility are tested. */
#include <stdint.h>
#include <stddef.h>
#define CANOPUS_SVC_ERR_BUSY (-16)
#define CANOPUS_SVC_ERR_UNSUPPORTED (-38)
#define CANOPUS_ABI_MAJOR 2
#define CANOPUS_ABI_MINOR 0
#define CANOPUS_TARGET_ID "fixture"
#define CANOPUS_MODULE_ENTRY(d)
struct canopus_context_v1;
#ifdef CANOPUS_VENEER_XIAOMI_BAND_9_PRO_3_1_190_H
#define CANOPUS_SVC_HOOK 6
#define CANOPUS_HOOK_POINTER 3
struct canopus_hook_obj {
    int32_t (*install)(const struct canopus_context_v1 *, uintptr_t, uintptr_t, uintptr_t *, int);
    int32_t (*uninstall)(const struct canopus_context_v1 *, int32_t);
};
struct canopus_context_v1 { const struct canopus_hook_obj *hook; };
#define canopus_services_has(ctx, group, version) ((ctx) != 0)
#endif
struct canopus_status_writer_v1;
struct canopus_module_descriptor_v1 {
    unsigned size, major, minor, flags;
    const char *id, *version, *name, *target;
    int32_t (*prepare)(const struct canopus_context_v1 *);
    int32_t (*activate)(const struct canopus_context_v1 *);
    int32_t (*detach)(const struct canopus_context_v1 *);
    int32_t (*stop)(const struct canopus_context_v1 *);
    int32_t (*query)(struct canopus_status_writer_v1 *);
    unsigned reserved[2];
};
typedef struct {
    uint32_t page_kind, app_id, lifecycle_state, flags, async_destroy_state;
    void *root_object;
    uint8_t unused[80];
    uintptr_t extension_callback_104, padding[2];
} firmware_page_descriptor;
static inline int canopus_identity_guard(void) { return -1; }
