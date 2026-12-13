# Guest ABI assembler

`kas input.S output.o` writes an x86-64 ELF object for native programs. `kas input.S output.obj` writes an x86-64 COFF object for UEFI. The assembler runs as a freestanding Linux program and uses Jihoo’s tinyasm object writers. It reads `.incbin` paths from the working directory.

From the repository root, build and try it with the adjacent Jihoo checkout.

```bash
source tools/jihoo-env.sh
mkdir -p target/asm-qa
JIHOO_LINKER=tinyasm JIHOO_ELF_BASE=0x400000000000 "$JIHOO_BIN" build \
    --freestanding -I ../jihoo2/compiler tools/guest-asm/main.jh -o target/asm-qa/kas
target/asm-qa/kas user/jihoo/runtime.S target/asm-qa/runtime.o
"$JIHOO_BIN" build --target kaguya user/jihoo/ls.jh target/asm-qa/runtime.o \
    -o target/asm-qa/ls.kef
target/asm-qa/kas src/jihoo/standalone/ap.S target/asm-qa/ap.obj
```

The accepted AT&T syntax follows the ABI sources in this tree. Put each label or instruction on its own line. Numeric local labels use a single digit. Macros accept positional integer arguments, defaults and a single level of conditional assembly. The AP trampoline uses 16-, 32- and 64-bit modes, and its offsets are differences of labels in one section. The assembler has no C preprocessor or general expression evaluator.

When extending the ABI, run `bash tools/test-jihoo-guest-asm.sh`. It compares object sections with Clang, native images with the host linker script, and linked NVMe and embedded-shell EFI images with builds using Clang objects. Override `CLANG` or `JIHOO_SOURCE` to select the reference assembler or Jihoo checkout.
