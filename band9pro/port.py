"""Local 3.1.190 ABI records. No changes to the installed SDK or its approvals."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TARGET = "xiaomi-band-9-pro-3.1.190"
SHA = "3e264bc267431ec71843cc7c2e4acd928b9280ea39ee1cd888636adcebabf82f"
ROOT = Path(__file__).resolve().parent
# name, instruction VA, byte count checked, ABI or role
RECORDS = [
    ("classify", 0xC44671C, 14, "int32_t(uint32_t id)"),
    ("transition", 0xC44A198, 0x160, "page transition dispatcher"),
    ("open_lr", 0xC44A1D4, 0, "classifier return site"),
    ("exit_event", 0xC2C6004, 0x108, "QuickApp event dispatch"),
    ("exit_lr", 0xC2C6048, 0, "return site shared by events 4 and 5"),
    ("navigate_back", 0xC44D684, 0x58, "navigate back and finish by id"),
    ("path_query", 0xC446AFC, 0x1C, "query page by path"),
    ("query_lr", 0xC446B0A, 0, "resolver return site"),
    ("nav_lr", 0xC44D6D8, 0, "query return site"),
    ("resolve", 0xC44DFB8, 0x80, "void *(const char *path)"),
    ("lookup", 0xC448748, 0x20, "void *(uint32_t id)"),
    ("page_at", 0xC44A5AC, 0x18, "void *(int32_t index)"),
    ("list_at", 0xC44A480, 0x78, "stock list access"),
    ("quick_back", 0xC2C4944, 0x30, "int32_t(void *page, void *event)"),
    ("system_back", 0xC44D6DC, 0x1D8, "void(void *event)"),
    ("mode", 0xC448910, 0x1C, "uint32_t(void)"),
    ("finish", 0xC44D608, 0x7C, "stock page finish"),
    ("services", 0x2C68CAE8, 34 * 4, "34 immutable service table entries"),
    ("table_slot", 0x200A1DE8, 0, "active service table pointer"),
    ("foreground", 0x200D120C, 0, "foreground stack header"),
]


def fingerprint(ap):
    assert hashlib.sha256(ap).hexdigest() == SHA, "wrong AP"
    h = 2166136261
    for _, addr, count, _ in RECORDS:
        off = (addr & 0xFFFFFFF) - 0xC080000
        for byte in ap[off : off + count]:
            h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def header():
    lines = [
        "/* Generated from port.py. All addresses are specific to n67cn 3.1.190. */"
    ]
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
    evidence = "EVID-STARGLIDE-9190"
    ids = []
    for name, addr, _, prototype in RECORDS:
        sym = f"{TARGET}.starglide.{name}"
        ids.append(sym)
        code = addr < 0x10000000
        obj = {
            "schema": 1,
            "symbol_id": sym,
            "target_id": TARGET,
            "name": "sg_" + name,
            "kind": "function" if code else "global",
            "instruction_set": "thumb" if code else "n/a",
            "entry_address": hex(addr),
            "prototype": prototype,
            "contexts": {"allowed": ["target-private-ui-owner"], "blocking": False},
            "proof": {
                "static": "recovered",
                "device": "not_probed",
                "evidence_ids": [evidence],
            },
            "policy": "restricted",
            "status": "STATIC_RECOVERED",
            "approval_state": "PENDING",
            "provenance": {
                "firmware_sha256": SHA,
                "evidence_ids": [evidence],
                "source": "StarGlide README and tests/arm.py",
            },
        }
        if code and name in ("open_lr", "exit_lr", "query_lr", "nav_lr", "exit_event"):
            # These are addresses of instructions used as data, never called.
            obj.update(kind="data", instruction_set="n/a")
            if name.endswith("_lr"):
                obj["entry_address"] = hex(addr | 1)
        elif code:
            obj["callable_address"] = hex(addr | 1)
        (folder / "symbols" / (sym + ".json")).write_text(
            json.dumps(obj, indent=2) + "\n"
        )
    report = {
        "schema": 1,
        "evidence_id": evidence,
        "target_id": TARGET,
        "candidate_symbols": ids,
        "question": "Where does the stock 3.1.190 UI skip QuickApp animations?",
        "callsite_evidence": [
            "0xc44a1d2 BLX classifier via slot 13",
            "0xc2c6044 BL navigate_back then 0xc446b08 BLX slot 21",
        ],
        "control_flow_evidence": [
            "0xc44a2c0 starts native enter",
            "0xc44d736 callback +100 then 0xc44d790 finish and 0xc44d85c or 0xc44d80e animate",
        ],
        "unsafe_assumptions": ["No physical device validation. See README."],
        "verdict": "STATIC_RECOVERED",
        "created": "2026-12-18T00:00:00Z",
        "artifacts": [
            {
                "uri": "fw://" + TARGET + "/vela_ap.bin",
                "sha256": SHA,
                "role": "not-distributed",
            }
        ],
    }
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
        run("evidence", "validate", str(folder / "evidence/EVID-STARGLIDE-9190.json"))
        run("target", "generate", TARGET)
        run("target", "generate", TARGET, "--check")
        run("package", "--build")
        run("package", "verify", "dist/starglide-0.1.2.canopus")


if __name__ == "__main__":
    build()
