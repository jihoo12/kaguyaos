#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-shared-test"
mkdir -p "$output"
if "$JIHOO_BIN" check --lib -I src/jihoo tools/jihoo-guard-escape.jh >"$output/escape.log" 2>&1; then
    echo 'A guard escaped its local lock' >&2
    exit 1
fi
grep -Fq 'goes away here while it is still borrowed' "$output/escape.log"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo/runtime -I src/jihoo tools/jihoo-shared-root.jh -o "$output/shared.o"
    "${CC:-cc}" -pthread -Wall -Wextra -Werror tools/jihoo-shared-test.c "$output/shared.o" -o "$output/shared-test"
    "$output/shared-test"
done
