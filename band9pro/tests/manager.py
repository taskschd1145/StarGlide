"""n67 watchface re-open regression using the locked Canopus manager and hook engine."""
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB
from unicorn.arm_const import (UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_CPU_ARM_CORTEX_M33)

ROOT = Path(__file__).resolve().parents[2]
SDK = Path(os.environ.get("CANOPUS_ROOT", ROOT / ".sdk/Canopus")).resolve()
TARGET = SDK / "targets/xiaomi-band-9-pro-3.1.190/generated"
STOCK, SLOT, STOP = 0x2C68CAE8, 0x200A1DE8, 0x200FF000
BUSY = (-16) & 0xFFFFFFFF

# Exercise the same pointer-identity gate that canopus_manager_native_open
# reaches through canopus_manager_native_install. No real UI or AP image.
BACKEND = SDK / "manager/target/lvgl_v8/canopus_manager_target_lvgl_v8.c"
source = BACKEND.read_text(encoding="utf8")
start = source.index("enum { ACTIVITY_DISPATCH_ENTRIES =")
manager = source[start:source.index("#endif", start)]
fixture = r"""
#include "starglide.c"
#include "canopus_memory.h"
#include "canopus_hook.h"
#define CANOPUS_MANAGER_TARGET_APP_ID 0xca
#define module_launcher_for_app(id) ((void *)0)
""" + manager + r"""
static int fail_resolution;
static int32_t install(const struct canopus_context_v1 *ctx, uintptr_t slot,
                       uintptr_t fn, uintptr_t *prev, canopus_hook_type_t type)
{
    if (type != CANOPUS_HOOK_POINTER || (fail_resolution && fn == (uintptr_t)query_path))
        return CANOPUS_SVC_ERR_BUSY;
    return canopus_hook_install(ctx->slot, slot, fn, prev, type);
}
static int32_t remove_hook(const struct canopus_context_v1 *ctx, int32_t id)
{
    return canopus_hook_uninstall(ctx->slot, id);
}
static struct canopus_services_v1 services = {
    .struct_size = sizeof services, .group_version = {[CANOPUS_SVC_HOOK] = 1}
};
static struct canopus_hook_obj hooks = {.install = install, .uninstall = remove_hook};
static struct canopus_context_v1 context = {
    .struct_size = sizeof context, .services = &services, .hook = &hooks
};
int reopen(void) { return module_activity_dispatch_install(); }
int old_start(void) { return install_dispatch(); }
int begin(int fail) { fail_resolution = fail; return install9(&context); }
int end(void) { return detach9(&context); }
"""


def exercise(tmp, text, data):
    unit, exe = tmp / "fixture.c", tmp / "test.elf"
    unit.write_text(fixture, encoding="utf8")
    objects = []
    for src in (unit, SDK / "runtime/hook/canopus_hook.c"):
        obj = tmp / (src.stem + ".o")
        subprocess.run(["clang", "--target=arm-none-eabi", "-mcpu=cortex-m33",
                        "-mthumb", "-Os", "-ffreestanding", "-Werror", "-DCANOPUS_TARGET=1",
                        "-I", ROOT / "band9pro/src", "-I", SDK / "sdk/c", "-I", TARGET,
                        "-I", SDK / "runtime/hook", "-c", src, "-o", obj], check=True)
        objects.append(obj)
    subprocess.run([shutil.which("ld.lld") or "ld.lld", f"-Ttext={text:#x}", f"-Tdata={data:#x}",
                    "-z", "max-page-size=4096", "--entry=reopen", "-o", exe, *objects], check=True)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_MCLASS | UC_MODE_THUMB)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M33)
    for base, size in [(0x20000000, 0x200000), (0x1d000000, 0x80000),
                       (0x3d000000, 0x80000), (STOCK & ~4095, 4096), (0xc440000, 65536)]:
        cpu.mem_map(base, size)
    with exe.open("rb") as f:
        elf = ELFFile(f)
        for sec in elf.iter_sections():
            if sec["sh_flags"] & 2 and sec["sh_size"]:
                cpu.mem_write(sec["sh_addr"], sec.data())
        symbols = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}

    def put(addr, val):
        cpu.mem_write(addr, struct.pack("<I", val))

    def get(addr):
        return int.from_bytes(cpu.mem_read(addr, 4), "little")

    def call(fn, arg=0, lr=STOP):
        cpu.reg_write(UC_ARM_REG_SP, 0x201ff000)
        cpu.reg_write(UC_ARM_REG_LR, lr | 1)
        cpu.reg_write(UC_ARM_REG_R0, arg)
        cpu.emu_start(symbols[fn] if isinstance(fn, str) else fn, lr, count=30000)
        assert cpu.reg_read(UC_ARM_REG_PC) == lr
        return cpu.reg_read(UC_ARM_REG_R0)

    put(SLOT, STOCK)
    put(STOCK + 52, 0xc44671d)
    put(STOCK + 84, 0xc44dfb9)
    cpu.mem_write(0xc44671c, bytes.fromhex("01207047"))  # sample QuickApp
    cpu.mem_write(0xc44dfb8, bytes.fromhex("44207047"))  # sample lookup
    assert call("reopen") == 0
    table = get(SLOT)
    assert table != STOCK and data <= table < data + 184320
    before = bytes(cpu.mem_read(table, 136))
    assert call("old_start") == 0 and get(SLOT) != table
    assert call("reopen") == 0xffffffff  # 0.1.1 reproduced
    assert call("end") == 0 and get(SLOT) == table
    assert call("begin", 1) == BUSY  # second registration fails
    assert get(SLOT) == table and cpu.mem_read(table, 136) == before
    for _ in range(3):
        assert call("begin") == 0 and call("begin") == 0
        assert get(SLOT) == table and call("reopen") == 0
        assert [i for i in range(34) if get(table + 4*i) != get(STOCK + 4*i)] == [13, 21]
        assert call(get(table + 52), 0xca) == 0  # Manager
        assert call(get(table + 52), 0x52) == 1  # ordinary classifier
        assert call(get(table + 52), 0x52, 0xc44a1d4) == 0  # animation
        assert call(get(table + 84)) == 0x44
        assert call("end") == 0 and call("reopen") == 0
        assert get(SLOT) == table and cpu.mem_read(table, 136) == before
    # Do not overwrite a third party's entry or replace a moved table.
    put(table + 84, 0xc440001)
    assert call("begin") == BUSY and get(table + 84) == 0xc440001
    put(table + 84, 0xc44dfb9)
    assert call("begin") == 0
    installed = get(table + 84)
    put(table + 84, 0xc440001)
    assert call("end") == BUSY and get(table + 84) == 0xc440001
    put(table + 84, installed)
    assert call("end") == 0 and cpu.mem_read(table, 136) == before
    assert call("begin") == 0
    put(SLOT, STOCK)
    assert call("end") == 0 and get(SLOT) == STOCK
    assert cpu.mem_read(table, 136) == before
    print(f"PASS Manager table {table:#x}: old rejection, rollback, re-open, detach")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with tempfile.TemporaryDirectory() as folder:
        exercise(Path(folder), 0x20010000, 0x20020000)
        exercise(Path(folder), 0x1d000000, 0x3d010000)
