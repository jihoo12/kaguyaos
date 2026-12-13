#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct { uint32_t *base; uint64_t stride, width, height; } Surface;
typedef struct {
    Surface surface;
    uint32_t format, wrapped;
    uint64_t origin_x, origin_y, width, height, x, y;
} Console;
typedef struct { uint32_t character, foreground, background; } Cell;

extern void jihoo_console_init(Console *, Surface *, uint32_t);
extern void jihoo_console_viewport(Console *, uint64_t, uint64_t, uint64_t, uint64_t);
extern void jihoo_console_clear(Console *, uint32_t);
extern void jihoo_console_cell(Console *, uint64_t, uint64_t, uint32_t, uint32_t, uint32_t);
extern void jihoo_console_byte(Console *, uint8_t);
extern void jihoo_console_write(Console *, const void *, uint64_t);
extern void test_write_rows(Console *, const void *, uint64_t, uint64_t *);
extern void test_history_reset(Console *);
extern void test_history_write(Console *, const void *, uint64_t);
extern uint64_t test_history_page(Console *, uint64_t);
extern void jihoo_console_toggle_cursor(Console *);
extern void jihoo_console_region(Console *, uint64_t, uint64_t, const Cell *, uint64_t, uint64_t);
void kaguya_kernel_panic(const void *p, uint64_t n) {
    fwrite(p, 1, n, stderr);
    assert(!"unexpected jihoo panic");
    __builtin_trap();
}

static uint32_t memory[2 + 40 * 48];
static const uint32_t sentinel = 0xdeadbeef;
static void reset(void) { for (unsigned i = 0; i < sizeof(memory)/sizeof(*memory); i++) memory[i] = sentinel; }
static void guards(void) {
    assert(memory[0] == sentinel && memory[1 + 40*48] == sentinel);
    for (unsigned y = 0; y < 48; y++) for (unsigned x = 32; x < 40; x++)
        assert(memory[1 + y*40 + x] == sentinel);
}

static void scroll_stream(const char *text, unsigned width, unsigned height) {
    uint32_t a[40 * 48], b[40 * 48];
    for (unsigned i = 0; i < 40 * 48; i++) a[i] = b[i] = sentinel;
    Surface first = {a, 40, 32, 48}, second = {b, 40, 32, 48};
    Console batch, single;
    jihoo_console_init(&batch, &first, 1);
    jihoo_console_init(&single, &second, 1);
    jihoo_console_viewport(&batch, 3, 5, width, height);
    jihoo_console_viewport(&single, 3, 5, width, height);
    jihoo_console_write(&batch, text, strlen(text));
    for (size_t i = 0; text[i]; i++) jihoo_console_byte(&single, text[i]);
    assert(!memcmp(a, b, sizeof(a)));
    assert(batch.x == single.x && batch.y == single.y && batch.wrapped == single.wrapped);
    assert(batch.x <= width && batch.y + 16 <= height);
    for (unsigned y = 0; y < 48; y++) {
        for (unsigned x = 0; x < 40; x++) {
            if (x < 3 || x >= 3 + width || y < 5 || y >= 5 + (height / 16) * 16)
                assert(a[y * 40 + x] == sentinel);
        }
    }
}

static void check_rows(const char *seed, const char *text, unsigned top, unsigned height) {
    uint32_t back[40*80], front[40*80];
    for (unsigned i = 0; i < 40*80; i++) back[i] = sentinel;
    Surface surface = {back, 40, 32, 80};
    Console c;
    jihoo_console_init(&c, &surface, 1);
    jihoo_console_viewport(&c, 3, 5, 24, 70);
    jihoo_console_write(&c, seed, strlen(seed));
    bool visible = *seed && seed[strlen(seed)-1] != '\n';
    if (visible) jihoo_console_toggle_cursor(&c);
    memcpy(front, back, sizeof(back));

    uint64_t rows[2];
    if (visible) jihoo_console_toggle_cursor(&c);
    test_write_rows(&c, text, strlen(text), rows);
    if (*text && text[strlen(text)-1] != '\n') jihoo_console_toggle_cursor(&c);
    assert(rows[0] == top && rows[1] == height);
    for (unsigned y = top; y < top + height; y++) {
        unsigned offset = (c.origin_y + y) * surface.stride + c.origin_x;
        memcpy(front + offset, back + offset, c.width * sizeof(*front));
    }
    assert(!memcmp(front, back, sizeof(front)));
}

static void scrollback(void) {
    uint32_t live[40*80], saved[40*80];
    for (unsigned i = 0; i < 40*80; i++) live[i] = sentinel;
    Surface surface = {live, 40, 32, 80};
    Console c;
    jihoo_console_init(&c, &surface, 1);
    jihoo_console_viewport(&c, 3, 5, 24, 64);
    test_history_reset(&c);
    test_history_write(&c, "A\nB\nC\nD", 7);
    assert(test_history_page(&c, 1) == 0);
    memcpy(saved, live, sizeof(saved));
    test_history_write(&c, "\nE\nF", 4);
    assert(test_history_page(&c, 1) == 2 && test_history_page(&c, 1) == 2);
    assert(!memcmp(saved, live, (5 + 3*16) * 40 * sizeof(*saved)));
    assert(c.x == 8 && c.y == 48);
    assert(test_history_page(&c, 2) == 0 && test_history_page(&c, 2) == 0);
    // Reach the ring boundary several times and exercise live line editing.
    for (unsigned i = 0; i < 600; i++) test_history_write(&c, "\n1\n2\n3", 6);
    const char text[] = "\nhello\b\bAB\n\tX\rY";
    test_history_write(&c, text, strlen(text));
    memcpy(saved, live, sizeof(saved));
    for (unsigned i = 0; i < 300; i++) test_history_page(&c, 1);
    assert(test_history_page(&c, 1) == 512-4);
    assert(test_history_page(&c, 0) == 0 && !memcmp(saved, live, sizeof(live)));
    test_history_reset(&c);
    assert(test_history_page(&c, 1) == 0);
}

int main(void) {
    scrollback();
    Surface surface = { memory + 1, 40, 32, 48 };
    Console c;
    reset();
    jihoo_console_init(&c, &surface, 1);
    jihoo_console_clear(&c, 0x123456);
    for (unsigned y = 0; y < 48; y++) for (unsigned x = 0; x < 32; x++)
        assert(surface.base[y*40+x] == 0x123456);
    guards();
    // A: the same Basic Latin glyph as the font8x8 reference.
    const uint8_t glyph_a[8] = {0x0c,0x1e,0x33,0x33,0x3f,0x33,0x33,0};
    jihoo_console_cell(&c, 1, 2, 'A', 0x12ab34, 0x567890);
    for (unsigned y = 0; y < 16; y++) for (unsigned x = 0; x < 8; x++) {
        uint8_t bits = (y < 2 || y >= 14) ? 0 : glyph_a[(y-2)*2/3];
        assert(surface.base[(y+16)*40+x+16] == ((bits >> x & 1) ? 0x12ab34 : 0x567890));
    }
    assert(surface.base[15*40+16] == 0x123456 && surface.base[32*40+16] == 0x123456);
    uint32_t saved[sizeof(memory)/sizeof(*memory)];
    memcpy(saved, memory, sizeof(memory));
    jihoo_console_cell(&c, UINT64_MAX, 0, 'A', 0, 0);
    jihoo_console_cell(&c, 0, UINT64_MAX, 'A', 0, 0);
    jihoo_console_cell(&c, 0, 0, 128, 0, 0);
    assert(memcmp(saved, memory, sizeof(memory)) == 0);
    jihoo_console_init(&c, &surface, 0);
    jihoo_console_clear(&c, 0x123456);
    assert(surface.base[0] == 0x563412);
    jihoo_console_cell(&c, 0, 0, 'A', 0x12ab34, 0x567890);
    assert(surface.base[0] == 0x907856 && surface.base[2*40+2] == 0x34ab12);
    jihoo_console_viewport(&c, 8, 16, UINT64_MAX, UINT64_MAX);
    assert(c.width == 24 && c.height == 32);
    jihoo_console_clear(&c, 0);
    assert(surface.base[0] == 0x907856 && surface.base[16*40+8] == 0);
    jihoo_console_viewport(&c, 32, 0, 1, 1); // invalid origin preserves viewport
    assert(c.origin_x == 8 && c.width == 24);
    jihoo_console_write(&c, "AA_", 3);
    assert(c.x == 24 && c.y == 0);
    memcpy(saved, memory, sizeof(memory));
    jihoo_console_toggle_cursor(&c);
    for (unsigned y = 0; y < 48; y++) for (unsigned x = 0; x < 32; x++) {
        uint32_t diff = surface.base[y*40+x] ^ saved[1+y*40+x];
        assert(diff == ((y == 30 || y == 31) && x >= 24 ? 0xffffff : 0));
        if (y >= 29 && y <= 31 && x >= 24) assert(surface.base[y*40+x] == 0xffffff);
    }
    jihoo_console_toggle_cursor(&c);
    assert(memcmp(saved, memory, sizeof(memory)) == 0);
    jihoo_console_write(&c, "B\b\b", 3);
    assert(c.x == 16 && c.y == 0 && c.wrapped == 0);
    jihoo_console_write(&c, "A\bA", 3);
    jihoo_console_write(&c, "B\bC", 3);
    assert(c.x == 8 && c.y == 16 && c.wrapped == 1);
    memcpy(saved, memory, sizeof(memory));
    jihoo_console_write(&c, "\n", 1);
    assert(c.x == 0 && c.y == 16 && c.wrapped == 0);
    for (unsigned y = 0; y < 16; y++) for (unsigned x = 8; x < 32; x++) {
        assert(surface.base[(y+16)*40+x] == saved[1+(y+32)*40+x]);
        assert(surface.base[(y+32)*40+x] == 0);
    }
    assert(surface.base[0] == 0x907856);
    jihoo_console_write(&c, "D", 1);
    assert(c.x == 8 && c.y == 16);
    jihoo_console_write(&c, "\b\b", 2);
    assert(c.x == 0 && c.y == 16); // explicit newline blocks backspace
    jihoo_console_write(&c, "\t", 1);
    assert(c.x == 24 && c.y == 16);
    jihoo_console_write(&c, "\r", 1);
    assert(c.x == 0 && c.y == 16);
    jihoo_console_write(&c, "\xc3\xa9", 2);
    assert(c.x == 0);
    Cell cells[] = {{' ',0,0x1234ab}, {' ',0,0x2345bc}, {' ',0,0x3456cd}};
    jihoo_console_region(&c, 0, 0, cells, 3, 2);
    for (unsigned y = 0; y < 16; y++) for (unsigned x = 0; x < 8; x++) {
        assert(surface.base[(y+16)*40+x+8] == 0xab3412);
        assert(surface.base[(y+16)*40+x+16] == 0xbc4523);
        assert(surface.base[(y+32)*40+x+8] == 0xcd5634);
    }
    memcpy(saved, memory, sizeof(memory));
    jihoo_console_region(&c, 0, 0, cells, 3, 0);
    jihoo_console_region(&c, UINT64_MAX, UINT64_MAX, cells, 3, 1);
    assert(memcmp(saved, memory, sizeof(memory)) == 0);
    jihoo_console_viewport(&c, 31, 47, 10, 10);
    jihoo_console_write(&c, "A\n\n\t\b", 5);
    jihoo_console_toggle_cursor(&c);
    assert(c.width == 1 && c.height == 1 && c.x == 0);
    assert(memcmp(saved, memory, sizeof(memory)) == 0);
    guards();
    scroll_stream("A\nB\nC\nD\nE\nend", 25, 39);
    scroll_stream("ab cd\nefg\b\b*\n\nf\nabc defghij\n\rZ", 24, 32);
    scroll_stream("1\n22\n333\n4\n5", 8, 16);
    check_rows("", "", 0, 0);
    check_rows("a\n", "BC", 16, 16);
    check_rows("ab\nx", "\rZ\t", 16, 16);
    check_rows("a\nb", "\n", 16, 32);
    check_rows("a\nbb", "CD", 16, 32);
    check_rows("a\nxxxx", "\b\bZ", 16, 32);
    check_rows("a\nxxxx", "\b\bZZ", 16, 32); // edits the previous row and wraps back
    check_rows("a\nb\nc\nabc", "Z", 0, 64); // wraps in place on the bottom row
    check_rows("a\nb\nc\nd", "\nX\nY", 0, 64);
    puts("jihoo console: glyphs, formats, clipping, scroll, cursor, wrapped editing and cells passed");
}
