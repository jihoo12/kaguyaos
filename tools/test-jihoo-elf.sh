#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-elf-test"
mkdir -p "$output"
printf 'fn main() { println("Linux ELF") }\n' > "$output/hello.jh"
"$JIHOO_BIN" build --freestanding "$output/hello.jh" -o "$output/hello"
# Exercise real libc startup layouts where the host has static archives.
# Additional command-line paths can include a distribution's static BusyBox.
images=("$output/hello")
for mode in static static-pie; do
    if "${CC:-cc}" "-$mode" -x c -o "$output/libc-$mode" - 2>"$output/$mode.log" \
            <<< 'int main(int argc, char **argv) { return argc != 1 || !argv[0]; }'; then
        images+=("$output/libc-$mode")
    else
        echo "Skipping libc -$mode image (see $output/$mode.log)" >&2
    fi
done
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo tools/jihoo-elf-test.jh -o "$output/elf-test"
    "$output/elf-test" "${images[@]}" "$@"
done
