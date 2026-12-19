"""Local .043 ABI records. No changes to the installed SDK or its approvals."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TARGET = "xiaomi-band-10-pro-3.101.043"
SHA = "519307675665e4866d722a8119a98589c397b614ac3294cb87bfc86de45756ec"
ROOT = Path(__file__).resolve().parent
# name, instruction VA, byte count checked, ABI or role
RECORDS = [
    ("classify", 0xCA69AB0, 20, "int32_t(uint32_t id)"),
    ("transition", 0xCA6B658, 0x140, "fingerprint of page transition dispatcher"),
    ("open_lr", 0xCA6B688, 0, "return site of slot 13, comparison only"),
    ("exit_event", 0xC5480EA, 0x28, "normal QuickApp exit event branch"),
    ("exit_lr", 0xC54810C, 0, "return site of navigate_back, comparison only"),
    ("navigate_back", 0xCA6D2D0, 0x22, "int32_t(void *request)"),
    ("resolve", 0xCA69EAC, 0x8E, "void *(const char *path)"),
    ("page_at", 0xCA6A7CC, 0x7A, "void *(void *stack, uint32_t index)"),
    ("quick_back", 0xC547098, 0x16, "int32_t(void *page, void *event)"),
    ("system_back", 0xCA6D02C, 0x22E, "int32_t(void *unused, void *event)"),
    ("mode", 0xCA72F3C, 0x1C, "uint32_t(void)"),
    ("services", 0x2CDBB054, 34 * 4, "34 immutable service table entries"),
    ("table_slot", 0x200EB658, 0, "active service table pointer"),
    ("nav_slot", 0x200EB6E0, 0, "navigate_back slot"),
    ("foreground", 0x2013EDE4, 0, "foreground stack header"),
]


def fingerprint(ap):
    assert hashlib.sha256(ap).hexdigest() == SHA, "wrong AP"
    h = 2166136261
    for _, addr, count, _ in RECORDS:
        off = (addr & 0xFFFFFFF) - 0xC0C0000
        for byte in ap[off : off + count]:
            h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def header():
    lines = ["/* Generated from port.py. All addresses are specific to p67 .043. */"]
    for name, a, _, _ in RECORDS:
        lines.append(f"#define SG_{name.upper()} UINT32_C(0x{a:08x})")
    lines.append("static const struct span windows[] = {")
    for name, _, n, _ in RECORDS:
        if n:
            lines.append(f"    {{SG_{name.upper()}, {n}u}},")
    lines.append("};")
    return "\n".join(lines) + "\n"


def extend(root):
    folder = root / "targets" / TARGET
    evidence = "EVID-STARGLIDE-043"
    ids = []
    for name, addr, _, prototype in RECORDS:
        sym = f"{TARGET}.starglide.{name}"
        ids.append(sym)
        code = addr < 0x10000000
        obj = dict(
            schema=1,
            symbol_id=sym,
            target_id=TARGET,
            name="sg_" + name,
            kind="function" if code else "global",
            instruction_set="thumb" if code else "n/a",
            entry_address=hex(addr),
            prototype=prototype,
            contexts=dict(allowed=["target-private-ui-owner"], blocking=False),
            proof=dict(
                static="recovered", device="not_probed", evidence_ids=[evidence]
            ),
            policy="restricted",
            status="STATIC_RECOVERED",
            approval_state="PENDING",
            provenance=dict(
                firmware_sha256=SHA,
                evidence_ids=[evidence],
                source="StarGlide README and tests/arm.py",
            ),
        )
        if code and name in ("open_lr", "exit_lr", "exit_event"):
            # These are addresses of instructions used as data, never called.
            obj.update(kind="data", instruction_set="n/a")
            if name.endswith("_lr"):
                obj["entry_address"] = hex(addr | 1)
        elif code:
            obj["callable_address"] = hex(addr | 1)
        (folder / "symbols" / (sym + ".json")).write_text(
            json.dumps(obj, indent=2) + "\n"
        )
    report = dict(
        schema=1,
        evidence_id=evidence,
        target_id=TARGET,
        candidate_symbols=ids,
        question="Where does the stock .043 UI skip QuickApp animations?",
        callsite_evidence=[
            "0xca6b686 BLX classifier via slot 13",
            "0xc54810a BLX navigate_back on request exit",
        ],
        control_flow_evidence=[
            "0xca6b734 starts native enter",
            "0xca6d200 starts system back after +104 returns zero",
        ],
        unsafe_assumptions=["No physical device validation. See README."],
        verdict="STATIC_RECOVERED",
        created="2026-12-18T00:00:00Z",
        artifacts=[
            dict(
                uri="fw://" + TARGET + "/vela_ap.bin",
                sha256=SHA,
                role="not-distributed",
            )
        ],
    )
    (folder / "evidence" / (evidence + ".json")).write_text(
        json.dumps(report, indent=2) + "\n"
    )


def build():
    sdk = Path(os.environ["CANOPUS_ROOT"]).resolve()
    if SHA not in (sdk / "targets" / TARGET / "target.toml").read_text():
        raise ValueError("unexpected SDK target")
    if (ROOT / "src/port.h").read_text() != header():
        raise ValueError("port.h is stale")
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        tmp = Path(temp)
        for d in [
            "sdk",
            "runtime",
            "templates",
            "targets/_families",
            "targets/" + TARGET,
        ]:
            shutil.copytree(sdk / d, tmp / d)
        # Preserve actual SDK base revision (local extension is documented separately).
        if (sdk / ".canopus-commit").exists():
            shutil.copyfile(sdk / ".canopus-commit", tmp / ".canopus-commit")
        elif (sdk / ".git").exists():
            info = subprocess.check_output(
                ["git", "-C", str(sdk), "log", "-1", "--format=%H%n%cI"]
            )
            (tmp / ".canopus-commit").write_bytes(info)
        extend(tmp)
        env = dict(os.environ, CANOPUS_ROOT=temp, CANOPUS_WERROR="1")

        def run(*args):
            subprocess.run(["canopus", *args], cwd=ROOT, check=True, env=env)

        folder = tmp / "targets" / TARGET
        for record in sorted((folder / "symbols").glob("*.starglide.*.json")):
            run("symbol", "validate", str(record))
        run("evidence", "validate", str(folder / "evidence/EVID-STARGLIDE-043.json"))
        run("target", "generate", TARGET)
        run("target", "generate", TARGET, "--check")
        run("package", "--build")
        run("package", "verify", "dist/starglide-0.1.1.canopus")


if __name__ == "__main__":
    build()
