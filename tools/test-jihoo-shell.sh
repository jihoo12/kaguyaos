#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-shell-test"
mkdir -p "$output"
for optimization in 0 2; do
    for program in init ls write; do
        name="$output/$program-O$optimization"
        "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
            "user/jihoo/$program.jh" -o "$name.o"
        "$JIHOO_BIN" build "-O$optimization" tools/jihoo-shell-test.jh "$name.o" -o "$name"
    done
    "$output/init-O$optimization"
    ls_program="$output/ls-O$optimization"
    write_program="$output/write-O$optimization"
    "$ls_program" ""
    "$ls_program" "-1"
    "$ls_program" "-1 ."
    "$ls_program" "-1 src" 0 $'main.jh\npart name.jh\nlib/\n'
    "$ls_program" "src/" 0 $'lib/\n'
    "$ls_program" "work notes" 0 "first draft"
    "$ls_program" "empty" 0 "No files."
    "$ls_program" "-- -dir" 0 "No files."
    "$ls_program" "missing" 1 "no such file or directory"
    "$ls_program" "welcome.txt" 1 "not a directory"
    "$ls_program" "-2" 2 "Usage: ls"
    "$write_program" "source/project/library/file.jh two words" 0 "Wrote 9 bytes" "source/project/library/file.jh" "two words"
    "$write_program" "/src/empty" 0 "Wrote 0 bytes" "/src/empty" ""
    "$write_program" "missing/file test" 1 "no such file or directory" "missing/file" "test"
    "$write_program" "src/" 1 "expected a file name"
    "$write_program" "src/more-than-twenty-one-bytes data" 1 "21 bytes"
    "$write_program" "directory-over-twenty-seven-bytes/a data" 1 "27 bytes"
    "$write_program" "" 1 "Usage: write"
    printf 'Jihoo paths O%s: nested listings, completion, safe redirection and write passed\n' "$optimization"
done
