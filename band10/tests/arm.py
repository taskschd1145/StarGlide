"""Execute the packaged ARM module and selected Band UI firmware paths, offline."""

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
assert fingerprint(ap) == 0x1D55056B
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


for base in (0xC0A0000, 0x2C0A0000):
    cpu.mem_map(base, 0xC00000)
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
APP, HOME, REQ, PKG = 0x20020000, 0x20021000, 0x20022000, 0x20023000
from port import RECORDS

a = {k: v for k, v, *_ in RECORDS}
ten = "band-10-" in TARGET
TABLE = a["table_slot"]
STACK = a["foreground"]
MODE = 0x200A34F4 if ten else a["mode"]
START = 0x2008177C if ten else 0x20084DC4
TRACE = []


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


def stub(cpu, addr, size, tag):
    arg = reg(UC_ARM_REG_R0)
    if tag:
        TRACE.append(tag)
    if tag == "gesture":
        return
    if tag == "finish":
        if arg:
            assert arg == APP and u(APP + 104) == a["quick_back"] + 1
            w(STACK, 0x10001, 44, 0x20030000, 0x20030000)
        else:
            TRACE[-1] = "miss"
    if tag == "resolve":
        assert arg == PKG
    if tag == "zero":
        write(arg, bytes(reg(UC_ARM_REG_R2)))
    setreg(UC_ARM_REG_R0, APP if tag == "resolve" else 0)
    setreg(UC_ARM_REG_PC, reg(UC_ARM_REG_LR))


deps = (
    [
        0xC46230A,
        0xC44E680,
        0xC44E7F0,
        0xC4630C4,
        0xC4622D8,
        0xC2E853C,
        0xC119BA0,
        0xC2EF674,
        0xC261020,
        0xC44CB44,
        0xC44C1F8,
        0xC2320B6,
    ]
    if ten
    else [
        0xC695378,
        0xC6954E4,
        0xC5773F0,
        0xC350364,
        0xC5806A0,
        0xC3822A6,
        0xC694194,
        0xC691ED0,
        0xC380A06,
        0xC694202,
        0xC696D84,
        0xC6941D0,
    ]
)
hooks = {x: None for x in deps}
hooks.update(
    {
        a["finish"]: "finish",
        a["resolve"]: "resolve",
        a["system_back"]: "gesture",
        (0xC4E10A8 if ten else 0xC720F08): "zero",
    }
)
hooks.update(
    {0xC463078: "instant", 0xC4636F8: "out", 0xC463520: "in"}
    if ten
    else {
        0xC69234C: "instant",
        0xC692334: "instant",
        0xC505FB0: "native",
        0xC4F9A08: "back",
        0xC69761C: "track",
        0xC697800: "track",
        0xC696FE0: "track",
        0xC69707C: "track",
    }
)
for addr, tag in hooks.items():
    cpu.hook_add(UC_HOOK_CODE, stub, tag, begin=addr, end=addr)


def reset():
    w(MODE, 2)
    w(START + 68, HOME)
    w(HOME + 68, APP)
    w(APP + 68, 0)
    w(STACK, 0x20002, 44, 0x20030000, 0x20030100)
    for i, page in enumerate((HOME, APP)):
        node = 0x20030000 + 256 * i
        w(node, page + 512, 1, STACK, 4, node + 80, node + 80)
        w(node + 80, page, 0, 0)
        w(node + 44, 0x20030000 if i else 0, 0 if i else 0x20030100)
        w(
            page + 20,
            (0x101 if i else 16) << 16,
            0,
            0,
            0,
            0,
            0x30511 if i else 0x20412,
            0,
            page + 256,
        )
    w(APP + 104, a["quick_back"] + 1)
    write(PKG, b"org.example.test\0")


reset()
write(TABLE, ap[0x71B178:0x71B17C] if ten else ap[0xB90348:0xB9034C])
assert u(TABLE) == a["services"]


def launch():
    call(a["transition"], APP, 0, HOME, 0)
    print("launch", TRACE)


launch()
assert TRACE == ["instant", "instant"]
assert call(syms["activate"], 0) == 0
launch()
assert TRACE == (["out", "in"] if ten else ["native"])
for ev in (4, 5):
    reset()
    call(a["exit_event"], PKG, ev)
    print(ev, TRACE)
    assert ("gesture" in TRACE) == (ev == 4)
    assert TRACE.count("finish") == 1
    if ev == 4:
        assert "miss" in TRACE and ("in" if ten else "track") in TRACE
assert call(syms["detach"], 0) == 0 and u(TABLE) == a["services"]
print("PASS", TARGET)

