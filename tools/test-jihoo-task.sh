#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-task-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I drivers/net/e1000 -I src/jihoo/runtime -I src/jihoo tools/jihoo-task-root.jh -o "$output/task.o"
    "${CC:-cc}" -Wall -Wextra -Werror -mgeneral-regs-only tools/jihoo-task-test.c \
        tools/jihoo-task-switch.S tools/jihoo-network-platform.c "$output/task.o" -o "$output/task-test"
    "$output/task-test"
done
