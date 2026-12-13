# Console fonts

## Basic Latin

`basic.jh` contains the 128 eight-byte Basic Latin glyphs from
`font8x8` 0.3.1 (`src/legacy.rs`, `BASIC_LEGACY`), previously used by the
Rust console. Bits run from left to right, with eight rows per glyph.
The data is vendored so standalone jihoo builds do not need Cargo or a
Rust font crate. See [LICENSE](LICENSE) for the upstream MIT license.

Compiler [issue #22](https://github.com/jihoolang/jihoo/issues/22) is fixed
in `d0b3d31`. The native renderer tests at `-O0` and `-O2` and standalone
UEFI/QEMU text output now pass with this static initializer.

## Hangul

`hangul.jh` draws original strokes on a 16×16 grid. It splits a modern Hangul
syllable (U+AC00 through U+D7A3) into its initial consonant, vowel and optional
final consonant. Vowel orientation and the presence of a final consonant
determine how much space each component gets. The same strokes render
standalone compatibility jamo (U+3131 through U+3163).

The terminal accepts these characters as UTF-8 across writes. Each uses two
columns. A region write supplies the code point in the first cell and zero in
the second cell on the same row. The first cell supplies both colors. The
renderer expects precomposed syllables and leaves unrelated Unicode input
undrawn. `tools/test-jihoo-console.sh` checks that all 11,223 bitmaps are
nonempty and distinct at both optimization levels.
