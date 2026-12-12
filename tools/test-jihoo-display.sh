#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${JIHOO_BIN:-}" ]]; then
    compiler_package="$(nix build path:../jihoo#jihoo --no-link --print-out-paths)"
    JIHOO_BIN="$compiler_package/bin/jihoo"
fi
output="$PWD/target/jihoo-display-test"
mkdir -p "$output"
for provider in virtio-gpu gop; do
    flags=()
    if [[ "$provider" == virtio-gpu ]]; then
        flags+=(-DTEST_VIRTIO_GPU)
    fi
    for optimization in 0 2; do
        name="$output/$provider-O$optimization"
        "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
            -I "drivers/display/$provider" -I src/jihoo/runtime -I src/jihoo \
            tools/jihoo-display-root.jh -o "$name.o"
        "${CC:-cc}" -Wall -Wextra -Werror "${flags[@]}" tools/jihoo-display-test.c "$name.o" -o "$name"
        "$name"
    done
done
