"""Execute the packaged ARM module and selected n67cn 3.1.190 firmware paths, offline."""

import hashlib
import json
import struct
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_M33,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from port import ROOT, SHA, TARGET, fingerprint

if not __debug__:
    raise RuntimeError("Assertions must be enabled")
ap = Path(sys.argv[1]).read_bytes()
assert fingerprint(ap) == 0x4B96AF78
cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M33)
write = cpu.mem_write
read = cpu.mem_read
reg = cpu.reg_read
setreg = cpu.reg_write


def w(addr, *vals):
    write(addr, struct.pack("<" + "I" * len(vals), *vals))


def u(addr):
    return int.from_bytes(read(addr, 4), "little")


for base in (0xC080000, 0x2C080000):
    cpu.mem_map(base, 0x780000)
    write(base, ap)
cpu.mem_map(0x20000000, 0x200000)
cpu.mem_map(0x21000000, 0x50000)
with tempfile.TemporaryDirectory() as td:
    obj = Path(td) / "module.o"
    exe = Path(td) / "stage.elf"
    with tarfile.open(ROOT / "dist/starglide-0.1.2.canopus") as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        (art,) = manifest["artifacts"]
        assert art["target_id"] == TARGET and art["firmware_sha256"] == SHA
        data = tar.extractfile(art["path"]).read()
        assert hashlib.sha256(data).hexdigest() == art["sha256"]
        obj.write_bytes(data)
    subprocess.run(
        [shutil.which("ld.lld") or "ld.lld", "-Ttext=0x21000000", "--entry=0", "-o", exe, obj], check=True
    )
    with exe.open("rb") as f:
        elf = ELFFile(f)
        for sec in elf.iter_segments():
            if sec["p_type"] == "PT_LOAD" and sec["p_vaddr"] >= 0x21000000:
                write(sec["p_vaddr"], sec.data())
        syms = {
            s.name: s["st_value"]
            for s in elf.get_section_by_name(".symtab").iter_symbols()
        }

STOP = 0x2104F000
TABLE = 0x200A1DE8
STOCK = 0x2C68CAE8
STACK = 0x200D120C
APP, HOME, REQ, PKG = 0x20020000, 0x20021000, 0x20022000, 0x20023000
MODE = 0x200B5D94
TRACE = []
resolved = APP


def call(address, *args, lr=STOP):
    TRACE.clear()
    for i, v in enumerate(args):
        setreg(UC_ARM_REG_R0 + i, v)
    setreg(UC_ARM_REG_SP, 0x201FF000)
    setreg(UC_ARM_REG_LR, lr | 1)
    try:
        cpu.emu_start(address | 1, lr, count=200000)
    except Exception:
        print("failed at", hex(reg(UC_ARM_REG_PC)), TRACE)
        raise
    assert reg(UC_ARM_REG_PC) == lr, hex(reg(UC_ARM_REG_PC))
    assert reg(UC_ARM_REG_SP) == 0x201FF000
    return reg(UC_ARM_REG_R0)


def stub(cpu, a, size, tag):
    arg = reg(UC_ARM_REG_R0)
    arg1 = reg(UC_ARM_REG_R1)
    rv = 0
    if tag:
        TRACE.append(tag)
    if tag == "resolve":
        assert arg == PKG
        return
    if a == 0xC43718C:
        assert bytes(read(arg1, 17)) == b"org.example.test\x00"
        w(reg(UC_ARM_REG_R2), 0x20039000)
        w(0x20039000 + 44, 0x20039100)
        w(0x20039100, 1, 0, resolved)
    if a == 0xC4B4888:
        rv = 16
    if a == 0xC0E69B4:
        write(arg, bytes(read(arg1, 17)))
        rv = arg
    if a == 0xC0E6952:
        rv = arg
    if a == 0xC257E94:
        rv = (
            0x20039500
            if "animate" in TRACE and TRACE.count("animate") == 1
            else 0x20039600
        )

    if tag == "finish":
        if not arg:
            TRACE[-1] = "miss"
        elif "gesture" in TRACE:
            assert arg == APP and u(APP + 100) == 0xC2C4945
        else:
            TRACE[-1] = "default"
            return setreg(UC_ARM_REG_PC, reg(UC_ARM_REG_LR))
        return
    if tag == "gesture":
        return
    if tag == "animate":
        return
    if tag == "instant":
        TRACE[-1] += "-in" if arg1 == 0xC44A2F9 else "-out"
    if tag in ("in-track", "out-track"):
        incoming = tag == "in-track"
        assert arg1 == (0xC44A2F9 if incoming else 0xC44A0AD)
        assert (
            arg
            == (
                (HOME if incoming else APP)
                if "gesture" in TRACE
                else (APP if incoming else HOME)
            )
            + 256
        )
    if a == 0xC4B49C0:
        write(arg, bytes([arg1]) * reg(UC_ARM_REG_R2))
        rv = arg
    if a == 0xC44D49C and not u(arg + 44):
        assert arg == HOME
        TRACE.append("recreate")
        w(arg + 44, arg + 256)
        write(arg + 36, b"\x05")
    if a == 0xC43A874:
        write(arg, bytes(32))
    if a == 0xC43A840:
        rv = 0x20038000
    setreg(UC_ARM_REG_R0, rv)
    setreg(UC_ARM_REG_PC, reg(UC_ARM_REG_LR))


# Execute the stock dispatcher, navigation, path resolution, gesture and stack
# operations. Mock registry data, C library, logging, allocation, JS and UI.
# Stop default (unmodified) exits at finish_page. For animated returns run
# finish_page including the second by-ID miss, to detect a double pop.
for address, tag in {
    0xC44DFB8: "resolve",
    0xC44D608: "finish",
    0xC44D6DC: "gesture",
    0xC449FD0: "animate",
    0xC436480: "instant",
    0xC43B530: "out-track",
    0xC43B368: "in-track",
    0xC43B138: "in-track",
    0xC43B1DC: "out-track",
    0xC2C0140: None,
    0xC0EB0E8: None,
    0xC4B49C0: None,
    0xC2C5CD4: None,
    0xC43A874: None,
    0xC43A840: None,
    0xC434758: None,
    0xC23BABA: None,
    0xC2E9430: None,
    0xC23AF34: None,
    0xC446A58: None,
    0xC258498: None,
    0xC461A9C: None,
    0xC44D49C: None,
    0xC23E9DC: None,
    0xC257E94: None,
    0xC43718C: None,
    0xC4B4888: None,
    0xC0E69B4: None,
    0xC0E6952: None,
    0x2104E000: "js-back",
}.items():
    cpu.hook_add(UC_HOOK_CODE, stub, tag, begin=address, end=address)


def reset():
    global resolved
    resolved = APP
    w(0x200B5D8C, 0)
    w(0x200A0204 + 0x40, HOME)
    w(HOME + 0x40, APP)
    w(APP + 0x40, 0)
    w(0x200CBB88, 0x200301D0)
    w(0x200301D0, 0x20030200)
    w(0x20030218, 0x2104E001)
    w(0x200D6BD8, 0)
    w(0x200D10E8, 8, 0, 0)
    w(MODE, 2)
    w(STACK, 0x20002, 44, 0x20030000, 0x20030100)
    for i, page in enumerate((HOME, APP)):
        node = 0x20030000 + 0x100 * i
        w(node, page + 512, 1, STACK, 4, node + 80, node + 80)
        w(node + 44, 0x20030000 if i else 0, 0x20030100 if not i else 0)
        w(page + 520, PKG)
        w(node + 80, page, 0, 0)
        w(page + 0x14, (0x52 if i else 16) << 16, 0)
        w(page + 0x1C, 0, 0)
        w(page + 0x24, 0x30511 if i else 0x20412)
        w(page + 44, page + 0x100)
    w(APP + 100, 0xC2C4945)
    w(REQ, 0, 0, 0, 0, PKG)
    write(PKG, b"org.example.test\0")


def check(name, actual, expected):
    assert actual == expected, (name, actual, expected)
    print("PASS", name)


def launch(expected):
    call(0xC44A198, APP, 0, HOME, 0)
    check("launch " + str(expected), TRACE, expected)


def exit_event():
    call(0xC2C6004, PKG, 4)
    assert u(APP + 100) == 0xC2C4945


reset()
write(TABLE, ap[0x75C8B4:0x75C8B8])
assert u(TABLE) == STOCK
instant = ["animate", "instant-out", "animate", "instant-in"]
opened = ["animate", "out-track", "animate", "in-track"]
closed = [
    "resolve",
    "gesture",
    "animate",
    "finish",
    "animate",
    "in-track",
    "out-track",
    "miss",
]
launch(instant)
reset()
exit_event()
check("without module", TRACE, ["resolve", "default"])
for location in [
    0xC080810,
    0xC080850,
    0xC44A1D2,
    0xC446B08,
    0xC2C6044,
    STOCK + 52,
    STOCK + 84,
]:
    saved = bytes(read(location, 1))
    write(location, bytes([saved[0] ^ 1]))
    check("mismatch " + hex(location), call(syms["activate9"], 0), (-38) & 0xFFFFFFFF)
    write(location, saved)
w(TABLE, 0x20008000)
check("foreign table", call(syms["activate9"], 0), (-16) & 0xFFFFFFFF)
COPY = 0x20010000
write(COPY, bytes(read(STOCK, 136)))
w(TABLE, COPY)
check("occupied prepare", call(syms["prepare"], 0), 0)
check("occupied activate", call(syms["activate9"], 0), 0)
OURS = u(TABLE)
assert OURS not in (STOCK, COPY)
check(
    "occupied changed slots",
    [i for i in range(34) if u(OURS + 4 * i) != u(COPY + 4 * i)],
    [13, 21],
)
check("occupied untouched", u(COPY + 52), u(STOCK + 52))
check("occupied detach", call(syms["detach9"], 0), 0)
check("occupied restored", u(TABLE), COPY)
w(COPY + 52, 0x2104E101)
write(0x2104E100, b"\x42\x20\x70\x47")
check("chained activate", call(syms["activate9"], 0), 0)
check("chained classify", call(u(u(TABLE) + 52), 5), 0x42)
check("chained detach", call(syms["detach9"], 0), 0)
check("chained restored", u(TABLE), COPY)
check("chained reactivate", call(syms["activate9"], 0), 0)
check("chained detach 2", call(syms["detach9"], 0), 0)
w(TABLE, STOCK)
w(COPY + 52, u(STOCK + 52))
check("prepare", call(syms["prepare"], 0), 0)
for _ in range(2):
    check("activate", call(syms["activate9"], 0), 0)
check(
    "changed slots",
    [i for i in range(34) if u(u(TABLE) + 4 * i) != u(STOCK + 4 * i)],
    [13, 21],
)
for app_id in [1, 81, 82, 255, 256, 0xFFFF]:
    check("query " + str(app_id), call(u(u(TABLE) + 52), app_id), int(app_id > 81))
check("unrelated lookup", call(u(u(TABLE) + 84), PKG), APP)
reset()
launch(opened)
reset()
w(MODE, 1)
launch(instant)
reset()
w(REQ, 0, 0, 0, 54)
call(0xC44D6DC, REQ)
check("real swipe goes to JS first", TRACE, ["gesture", "js-back"])
reset()
exit_event()
check("normal exit", TRACE, closed)
check(
    "deferred destruction",
    (u(APP + 32), read(APP + 36, 1)[0], u(0x200D6B90)),
    (1, 4, APP),
)
check("previous resumed", (u(HOME + 32), read(HOME + 36, 1)[0]), (1, 17))
check("one page left", (u(STACK), u(STACK + 12)), (0x10001, 0x20030000))
reset()
w(HOME + 44, 0)
write(HOME + 36, b"\x04")
exit_event()
check("uncached previous", TRACE, closed[:4] + ["recreate"] + closed[4:])
for _ in range(50):
    reset()
    exit_event()
    assert TRACE == closed and u(STACK) == 0x10001
print("PASS 50 independent returns")
for name, address, value in [
    ("animation disabled", MODE, 1),
    ("busy", APP + 32, 1),
    ("not QuickApp", APP + 36, 0x20511),
    ("not foreground", APP + 36, 0x30512),
    ("empty root", APP + 44, 0),
    ("no prev root", HOME + 44, 0),
    ("disable gesture", APP + 24, 1),
    ("only page", STACK, 0x10001),
    ("native", APP + 20, 81 << 16),
    ("id collision", HOME + 20, 0xFFFFFFFF),
    ("prev busy", HOME + 32, 1),
]:
    reset()
    w(address, value)
    exit_event()
    check(name, TRACE, ["resolve", "default"])
reset()
resolved = HOME
exit_event()
check("background exit", TRACE, ["resolve", "default"])
reset()
w(APP + 100, 0)
call(0xC2C6004, PKG, 4)
check("foreign callback", (TRACE, u(APP + 100)), (["resolve", "default"], 0))
reset()
w(HOME + 24, 0x00100000, 0x20)
exit_event()
check("alternate transition", TRACE, closed)
reset()
call(0xC2C6004, PKG, 1)
check("non-exit event", TRACE, [])
reset()
w(REQ, 0, 0, 0, 53)
call(0xC44D6DC, REQ)
check("incomplete gesture", TRACE, ["gesture"])
reset()
call(0xC2C6004, PKG, 5)
check("OOM", TRACE, ["resolve", "default"])
call(0xC44D6A8, REQ)
check("ordinary navigation", TRACE, ["resolve", "default"])
check("detach", call(syms["detach9"], 0), 0)
check("restored", u(TABLE), STOCK)
check("reactivate", call(syms["activate9"], 0), 0)
w(TABLE, 0x20009900)
call(syms["detach9"], 0)
check("preserve later owner", u(TABLE), 0x20009900)
