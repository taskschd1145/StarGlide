"""Execute the packaged ARM module and selected .043 firmware paths, offline."""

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
assert fingerprint(ap) == 0xA7D9B581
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


for base in (0xC0C0000, 0x2C0C0000):
    cpu.mem_map(base, 0xD40000)
    write(base, ap)
cpu.mem_map(0x1C000000, 0x81000)
write(0x1C000000, ap[0x4D440:0xCD940])
cpu.mem_map(0x20000000, 0x200000)
cpu.mem_map(0x21000000, 0x50000)
with tempfile.TemporaryDirectory() as td:
    obj = Path(td) / "module.o"
    exe = Path(td) / "stage.elf"
    with tarfile.open(ROOT / "dist/starglide-0.1.1.canopus") as tar:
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
TABLE, NAV = 0x200EB658, 0x200EB6E0
STOCK, BACK = 0x2CDBB054, 0xCA6D2D1
STACK = 0x2013EDE4
APP, HOME, REQ, PKG = 0x20020000, 0x20021000, 0x20022000, 0x20023000
MODE = 0x2013F52C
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
        rv = resolved
    if tag == "pop":
        assert arg == APP and u(APP + 104) == 0xC547099
        return  # Run .043 page_finish and its actual list removal.
    if tag == "back":
        assert u(STACK) == 0x10001 and u(STACK + 12) == 0x20030000
    if tag in ("enter", "back"):
        pair = (APP, HOME) if tag == "enter" else (HOME, APP)
        assert (u(arg), u(arg1)) == pair
        assert (u(arg + 4), u(arg1 + 4)) == tuple(p + 0x100 for p in pair)
        assert (u(arg + 8), u(arg1 + 8)) == (0xCA6B589, 0xCA6B455)
        return  # Run both firmware dispatchers through animator selection.
    if tag == "default":
        rv = 93
    if tag in ("in-track", "out-track"):
        assert arg in (APP + 256, HOME + 256)
        assert arg1 == (0xCA6B589 if tag == "in-track" else 0xCA6B455)
    if a in (0xC588980, 0xCAC0C40):
        write(arg, bytes([arg1]) * reg(UC_ARM_REG_R2))
        rv = arg
    if a == 0xCA6AE64:
        assert arg == HOME
        w(HOME + 48, HOME + 256)
        write(HOME + 40, b"\x05")
    if a == 0xCAC02B8:
        rv = 0x20032100
    if a == 0xCAC0838:
        rv = 2
    setreg(UC_ARM_REG_R0, rv)
    setreg(UC_ARM_REG_PC, reg(UC_ARM_REG_LR))


# Unavailable UI, JavaScript and registry services. No stubbing of the
# transition decision, page stack reads, system gesture handler or module.
for address, tag in {
    0xCAC0C40: None,
    0xCA45698: None,
    0xCA456D0: None,
    0xC589448: None,
    0xCA464AC: "in-track",
    0xCA46558: "out-track",
    0xCA46248: "in-track",
    0xCA462D8: "out-track",
    0xCA6B314: None,
    0xC4C448C: "enter",
    0xC4C46B8: "back",
    0xCA4621C: "instant-out",
    0xCA461F0: "instant-in",
    0xC54A53C: "js-back",
    0xCA69EAC: "resolve",
    0xCA6D2D0: "default",
    0xCAC0540: None,
    0xCA6B9E8: "pop",
    0xCAC02B8: None,
    0xCAC0838: None,
    0xCA454D8: None,
    0xCAC08D0: None,
    0xCA69AA0: None,
    0xCAA4AEC: None,
    0xCAA43B4: None,
    0xCA6AE64: "recreate",
    0xCA6A8E8: None,
    0xCAA1FCC: None,
    0xCA6B894: None,
    0xCAC06E8: None,
    0xC1F0D20: None,
    0xC588980: None,
    0xC547950: None,
    0xC5472E8: None,
}.items():
    cpu.hook_add(UC_HOOK_CODE, stub, tag, begin=address, end=address)


def reset():
    global resolved
    resolved = APP
    w(0x2013F524, 0)
    w(MODE, 2)
    w(STACK, 0x20002, 44, 0x20030000, 0x20030100)
    for i, page in enumerate((HOME, APP)):
        node = 0x20030000 + 0x100 * i
        w(node, page + 512, 1, STACK, 4, node + 80, node + 80)
        w(node + 44, 0x20030000 if i else 0, 0x20030100 if not i else 0)
        w(page + 520, PKG)
        w(node + 80, page, 0, 0)
        w(page + 0x14, (0x101 if i else 16) << 16, 0)
        w(page + 0x1C, 0x7FFFFFFF, 0x7FFFFFFF)
        w(page + 0x24, 0, 0x30511 if i else 0x20412)
        w(page + 0x30, page + 0x100)
    w(APP + 104, 0xC547099)
    w(REQ, 0, 0, 0, 0, PKG)
    write(PKG, b"org.example.test\0")


def check(name, actual, expected):
    assert actual == expected, (name, actual, expected)
    print("PASS", name)


def launch(expected):
    call(0xCA6B658, APP, 0, HOME, 0)
    check("launch " + str(expected), TRACE, expected)


def exit_event():
    call(0xC548060, PKG, 4)
    assert u(APP + 104) == 0xC547099


reset()
write(TABLE, ap[0xD27CD0 : 0xD27CD0 + 0x8C])
assert (u(TABLE), u(NAV)) == (STOCK, BACK)
launch(["instant-out", "instant-in"])
for location in [0xC0C0810, 0xCA6B686, STOCK + 52]:
    saved = bytes(read(location, 1))
    write(location, bytes([saved[0] ^ 1]))
    check("mismatch " + hex(location), call(syms["activate"], 0), (-38) & 0xFFFFFFFF)
    write(location, saved)
w(NAV, 0x20008001)
check("foreign slot", call(syms["activate"], 0), (-16) & 0xFFFFFFFF)
assert u(TABLE) == STOCK
w(NAV, BACK)
check("prepare", call(syms["prepare"], 0), 0)
for _ in range(2):
    check("activate", call(syms["activate"], 0), 0)
changed = [i for i in range(34) if u(u(TABLE) + 4 * i) != u(STOCK + 4 * i)]
check("only classifier changed", changed, [13])
for app_id in [1, 255, 256, 0xFFFF]:
    check(
        "ordinary query " + str(app_id),
        call(u(u(TABLE) + 52), app_id),
        int(app_id > 255),
    )
reset()
launch(["enter", "out-track", "in-track"])
w(MODE, 1)
launch(["instant-out", "instant-in"])
reset()
w(REQ, 0, 0, 0, 74)
call(0xCA6D02C, 0, REQ)
check("real swipe goes to JS first", TRACE, ["js-back"])
reset()
exit_event()
check(
    "event 4 native return", TRACE, ["resolve", "pop", "back", "in-track", "out-track"]
)
reset()
w(HOME + 48, 0)
write(HOME + 40, b"\x04")
exit_event()
check(
    "uncached previous page",
    TRACE,
    ["resolve", "pop", "recreate", "back", "in-track", "out-track"],
)
for n in range(50):
    reset()
    exit_event()
    assert TRACE == ["resolve", "pop", "back", "in-track", "out-track"]
print("PASS 50 consecutive returns")
for name, address, value in [
    ("disabled animation", MODE, 1),
    ("in transition", APP + 36, 1),
    ("not QuickApp", APP + 40, 0x20511),
    ("not foreground", APP + 40, 0x30512),
    ("empty root", APP + 48, 0),
    ("bad previous page", HOME + 48, 0),
    ("gesture disabled", APP + 24, 1),
    ("only page", STACK, 0x10001),
    ("native id", APP + 20, 13 << 16),
]:
    reset()
    w(address, value)
    exit_event()
    check(name, TRACE, ["resolve", "default"] if address == HOME + 48 else ["default"])
reset()
resolved = HOME
exit_event()
check("background exit", TRACE, ["resolve", "default"])
reset()
call(0xC548060, PKG, 5)
check("OOM", TRACE, ["default"])
check("unrelated navigation result", call(u(NAV), REQ), 93)
check("detach", call(syms["detach"], 0), 0)
check("both restored", (u(TABLE), u(NAV)), (STOCK, BACK))
check("reactivate", call(syms["activate"], 0), 0)
w(NAV, 0x20009999)
call(syms["detach"], 0)
check("preserve later owner", u(NAV), 0x20009999)
