"""Local 3.1.33 ABI records. No changes to the installed SDK or its approvals."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TARGET = "xiaomi-band-10-3.1.33"
SHA = "f8d5e314c6297e43d24078c5dc1f3b7205612d9a49f8d29d2ec45a2f959b9df7"
ROOT = Path(__file__).resolve().parent
# name, instruction VA, byte count checked, ABI or role
RECORDS = [
    ("classify", 0xc471614, 20, "int32_t(uint32_t id)"),
    ("transition", 0xc44e848, 0x170, "page transition dispatcher"),
    ("open_lr", 0xc44e884, 0, "classifier return site"),
    ("exit_event", 0xc2ef9a4, 0x100, "QuickApp event dispatch"),
    ("exit_lr", 0xc2ef9e8, 0, "return site shared by events 4 and 5"),
    ("navigate_back", 0xc44eedc, 0x58, "navigate back and finish by id"),
    ("path_query", 0xc44b9bc, 0x1C, "query page by path"),
    ("query_lr", 0xc44b9ca, 0, "resolver return site"),
    ("nav_lr", 0xc44ef30, 0, "query return site"),
    ("resolve", 0xc477af8, 0x80, "void *(const char *path)"),
    ("lookup", 0xc44cb14, 0x20, "void *(uint32_t id)"),
    ("page_at", 0xc44ec5c, 0x18, "void *(int32_t index)"),
    ("list_at", 0xc44eb30, 0x78, "stock list access"),
    ("quick_back", 0xc2e8004, 0x30, "int32_t(void *page, void *event)"),
    ("system_back", 0xc44f460, 0x2fc, "void(void *event)"),
    ("mode", 0xc472b20, 0x1C, "uint32_t(void)"),
    ("finish", 0xc44ed04, 0x7C, "stock page finish"),
    ("services", 0x2c68acd8, 34 * 4, "34 immutable service table entries"),
    ("table_slot", 0x20081750, 0, "active service table pointer"),
    ("foreground", 0x200b3720, 0, "foreground stack header"),
]


def fingerprint(ap):
    assert hashlib.sha256(ap).hexdigest() == SHA, "wrong AP"
    h = 2166136261
    for _, addr, count, _ in RECORDS:
        off = (addr & 0xFFFFFFF) - 0xc0a0000
        for byte in ap[off : off + count]:
            h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def header():
    lines = [
        "/* Generated from port.py. All addresses are specific to band10 3.1.33. */"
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
    evidence = "EVID-STARGLIDE-10UI"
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
        "question": "Where does the stock 3.1.33 UI skip QuickApp animations?",
        "callsite_evidence": [f"{name} {addr:#x}" for name,addr,_,_ in RECORDS if name.endswith("_lr")],
        "control_flow_evidence": ["Transition reads slot 13", "QuickApp exit queries path before finishing by id", "Back callback at page +104 executes before pop"],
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
        run("evidence", "validate", str(folder / "evidence/EVID-STARGLIDE-10UI.json"))
        run("target", "generate", TARGET)
        run("target", "generate", TARGET, "--check")
        run("package", "--build")
        run("package", "verify", "dist/starglide-0.1.2.canopus")


if __name__ == "__main__":
    build()

