"""Exercise actual ARM dispatch code with synthetic tables, without an AP image."""
import re
import struct
import shutil
import subprocess
import tempfile
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_MEM_WRITE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M33,
)

ROOT = Path(__file__).resolve().parents[1]
STOP, COPY, CODE = 0x2104F000, 0x20010000, 0x2104E000
BUSY = (-16) & 0xFFFFFFFF


def exercise(port, tmp):
    src = port / "src"
    text = (src / "starglide.c").read_text(encoding="utf8")
    guard = re.search(r"#ifndef (CANOPUS_VENEER_\w+)", text)[1]
    unit = tmp / "fixture.c"
    unit.write_text(
        '#include "starglide.c"\n'
        'int start(void) { return install_dispatch(); }\n'
        'int stop(void) { return detach(0); }\n'
    )
    obj, elf = tmp / "fixture.o", tmp / "fixture.elf"
    subprocess.run([
        "clang", "--target=arm-none-eabi", "-mcpu=cortex-m33", "-mthumb",
        "-Oz", "-ffreestanding", "-Werror", "-D" + guard, "-I", src,
        "-I", ROOT / "tests", "-c", unit, "-o", obj,
    ], check=True)
    subprocess.run([shutil.which("ld.lld") or "ld.lld", "-Ttext=0x21000000", "--entry=start", "-o", elf, obj],
                   check=True)
    a = {k: int(v, 16) for k, v in re.findall(
        r"#define SG_(\w+) UINT32_C\((0x\w+)\)", (src / "port.h").read_text()
    )}
    slot, stock = a["TABLE_SLOT"], a["SERVICES"]
    nav = a.get("NAV_SLOT")
    count, resolver = (48, 22) if port.name == "band11" else (34, 21)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_MCLASS | UC_MODE_THUMB)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M33)
    cpu.mem_map(0x20000000, 0x200000)
    cpu.mem_map(0x21000000, 0x50000)
    cpu.mem_map(stock & ~4095, 8192)
    with elf.open("rb") as f:
        image = ELFFile(f)
        for seg in image.iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_vaddr"] >= 0x21000000:
                cpu.mem_write(seg["p_vaddr"], seg.data())
        symbols = {s.name: s["st_value"] for s in image.get_section_by_name(".symtab").iter_symbols()}

    def put(addr, val):
        cpu.mem_write(addr, struct.pack("<I", val))

    def get(addr):
        return int.from_bytes(cpu.mem_read(addr, 4), "little")

    def call(fn):
        cpu.reg_write(UC_ARM_REG_SP, 0x201FF000)
        cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
        cpu.reg_write(UC_ARM_REG_R0, 0)
        cpu.emu_start(symbols[fn] if isinstance(fn, str) else fn, STOP, count=20000)
        assert cpu.reg_read(UC_ARM_REG_PC) == STOP
        return cpu.reg_read(UC_ARM_REG_R0)

    entries = [0x0C010001 + 4*i for i in range(count)]
    entries[13], entries[resolver] = a["CLASSIFY"] | 1, a["RESOLVE"] | 1
    raw = struct.pack(f"<{count}I", *entries)
    cpu.mem_write(stock, raw)
    cpu.mem_write(COPY, raw)
    put(slot, stock)
    if nav:
        put(nav, CODE | 1)
        assert call("start") == BUSY and get(slot) == stock
        put(nav, a["NAVIGATE_BACK"] | 1)
        # Simulate losing the navigation slot after publishing the table.
        def take_nav(*args):
            put(nav, CODE | 1)

        hook = cpu.hook_add(UC_HOOK_MEM_WRITE, take_nav, begin=slot, end=slot)
        assert call("start") == BUSY
        cpu.hook_del(hook)
        assert get(slot) == stock and get(nav) == CODE | 1
        put(nav, a["NAVIGATE_BACK"] | 1)
    for bad in [0, COPY + 1, 0x1FFFFFFC, 0x3FFFFFFC, 0x40000000, COPY + 4096]:
        put(slot, bad)
        assert call("start") == BUSY and get(slot) == bad
    # The contributing fix permits dispatch tables in 0x2c... as well as
    # the more common 0x20... RAM. Keep this regression explicit.
    xip_copy = stock + 0x1000
    cpu.mem_write(xip_copy, raw)
    put(slot, xip_copy)
    assert call("start") == 0 and get(slot) != xip_copy
    assert call("stop") == 0 and get(slot) == xip_copy
    for base in [stock, COPY]:
        put(slot, base)
        assert call("start") == 0
        ours = get(slot)
        assert ours != base and call("start") == 0 and get(slot) == ours
        changed = [i for i in range(count) if get(ours + 4*i) != entries[i]]
        assert changed == ([13] if nav else [13, resolver])
        assert call("stop") == 0 and get(slot) == base
        if nav:
            assert get(nav) == a["NAVIGATE_BACK"] | 1
    # A callback in the target firmware text range is also callable.
    put(COPY + 52, 0x0C010001)
    assert call("start") == 0 and get(slot) != COPY
    assert call("stop") == 0 and get(slot) == COPY
    for bad in [0, CODE, 0x0BFFFFFF, 0x40000001, get(ours + 52)]:
        put(COPY + 52, bad)
        assert call("start") == BUSY and get(slot) == COPY
    cpu.mem_write(CODE, bytes.fromhex("4220704743207047"))
    put(COPY + 52, CODE | 1)
    put(COPY + 4*resolver, CODE + 5)
    before = cpu.mem_read(COPY, len(raw))
    assert call("start") == 0
    assert call(get(get(slot) + 52)) == 0x42
    assert call(get(get(slot) + 4*resolver)) == 0x43
    assert call("stop") == 0 and get(slot) == COPY
    assert cpu.mem_read(COPY, len(raw)) == before
    assert call("start") == 0
    put(slot, stock)
    assert call("stop") == 0 and get(slot) == stock
    assert call("start") == BUSY
    print(port.name, "PASS")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with tempfile.TemporaryDirectory() as folder:
        for model in ("band9pro", "band10", "band10pro", "band11"):
            exercise(ROOT / model, Path(folder))
