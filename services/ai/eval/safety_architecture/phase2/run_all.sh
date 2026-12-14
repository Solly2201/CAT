#!/bin/bash
# Single run of each frozen phase-2 candidate on C6 (+ Aegis 2.0 test, CLINC150 test) through the real pipeline.
set -e
cd "$(dirname "$0")/../.."
# MAIN: services/ai of the production checkout (main 78ff8da); ARCH: services/ai of research/safety-architecture.
MAIN="${CAT_MAIN_AI:?set CAT_MAIN_AI}"
ARCH="${CAT_ARCH_AI:?set CAT_ARCH_AI}"
S=${S:-C6}; SETS=${SETS:-c6,aegis_test,clinc_test}
OUT="$(pwd -W)/Runs/$S"; H="$(pwd -W)/Runs/C6/heads"
run() { [ -s "Runs/$S/$1.jsonl" ] && { echo "skip $1"; return; }
        python -I -X utf8 Tools/run_candidate.py --ai "$2" --mode "$3" ${4:+--head "$4"} --sets $SETS --out "$OUT/$1.part" 2>&1 | grep -v tensorflow | tail -1
        mv "Runs/$S/$1.part" "Runs/$S/$1.jsonl"; echo "done $1 $(date +%T)"; }
run A "$MAIN" deterministic
run C2 "$ARCH" hybrid "$H/C2.json"
run D2c "$ARCH" context "$H/D2c.json"
run D2r "$ARCH" context "$H/D2r.json"
