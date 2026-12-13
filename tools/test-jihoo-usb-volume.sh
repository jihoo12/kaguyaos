#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-usb-volume-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo tools/jihoo-usb-volume-test.jh -o "$output/usb-volume-test"
    "$JIHOO_BIN" build "-O$optimization" -I src/jihoo tools/kef-tool/main.jh -o "$output/kef-tool"
    python3 tools/jihoo-usb-volume-test.py "$output/usb-volume-test" "$output/kef-tool"
done
