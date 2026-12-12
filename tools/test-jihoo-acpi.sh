#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-acpi-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -I src/jihoo tools/jihoo-acpi-root.jh -o "$output/acpi.o"
    "${CC:-cc}" -Wall -Wextra -Werror tools/jihoo-acpi-test.c "$output/acpi.o" -o "$output/acpi-test"
    "$output/acpi-test"
done
