#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
case "${1:-}" in band9pro|band10|band10pro|band11) ;; *) echo 'Choose band9pro, band10, band10pro or band11'; exit 1;; esac
export CANOPUS_ROOT="${CANOPUS_ROOT:-$PWD/.sdk/Canopus}"
rev=48c426859c24e465af04bd35f2fe02ab97d69c29
if [ ! -e "$CANOPUS_ROOT" ]; then
 gh repo clone AstralSightStudios/Canopus "$CANOPUS_ROOT"
 git -C "$CANOPUS_ROOT" checkout --detach "$rev"
fi
[ "$(git -C "$CANOPUS_ROOT" rev-parse HEAD)" = "$rev" ] || { echo "Expected Canopus $rev"; exit 1; }
if [ ! -x "$CANOPUS_ROOT/target/debug/canopus" ]; then
 cargo build --locked --manifest-path "$CANOPUS_ROOT/Cargo.toml" -p canopus-cli
fi
export PATH="$CANOPUS_ROOT/target/debug:$PATH"
python3 "$1/port.py"
if [ -n "${2:-}" ]; then python3 "$1/tests/arm.py" "$2"; fi
