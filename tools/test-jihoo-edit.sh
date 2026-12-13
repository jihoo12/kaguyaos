#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-edit-test"
mkdir -p "$output"
for optimization in 0 2; do
    name="$output/edit-O$optimization"
    "$JIHOO_BIN" build "-O$optimization" -I user/jihoo tools/jihoo-hangul-test.jh -o "$name-hangul"
    "$name-hangul"
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        user/jihoo/edit.jh -o "$name.o"
    "$JIHOO_BIN" build "-O$optimization" tools/jihoo-edit-test.jh "$name.o" -o "$name"
    for test in new new-empty new-path max-path empty unchanged edit vertical crlf tabs discard retry failed scroll limit source jump pages \
        missing-parent directory not-dir trailing-slash long-dir long-path \
        missing-name long-name input-pipe output-pipe small large-screen no-size no-input \
        ko ko-reload ko-navigation ko-vertical ko-read-split ko-combinations ko-undo ko-save ko-clip ko-limit ko-full \
        binary non-ascii truncated invalid-utf8 bad-range bad-cr too-large open-error read-error; do
        "$name" "$test"
    done
    printf 'Jihoo edit O%s: ASCII, Hangul, CRLF, navigation, viewport, limits, discard and save failures passed\n' "$optimization"
done
