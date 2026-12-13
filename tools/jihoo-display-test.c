#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern uint32_t *jihoo_display_init(uint64_t, uint64_t, uint64_t, uint64_t, uint32_t);
extern const char *jihoo_display_backend(uint64_t *);
extern void jihoo_display_mark(uint64_t, uint64_t, uint64_t, uint64_t);
extern void jihoo_display_present(void), jihoo_display_desktop(uint64_t *);
static uint64_t allocations;
// The GOP-only test must also link without PCI, MMIO, or DMA support.
#ifdef TEST_VIRTIO_GPU
static uint32_t config[64];
static uint32_t config_address;
static unsigned pci_reads, commands;
static bool fail_command;
static _Alignas(4096) uint8_t mmio[4096];
uint32_t jihoo_inl(uint16_t port) {
    assert(port == 0xcfc);
    pci_reads++;
    return config_address < 0x80000100 ? config[(config_address & 255)/4] : UINT32_MAX;
}
void jihoo_outl(uint16_t port, uint32_t value) {
    if (port == 0xcf8) {
        config_address = value;
    } else {
        assert(port == 0xcfc && config_address == 0x80000004);
        config[1] = value;
    }
}
bool kaguya_map_mmio(uint64_t p, uint64_t n) {
    assert(p == (uintptr_t)mmio && n == sizeof(mmio));
    return true;
}
void jihoo_dma_fence(void) { __atomic_thread_fence(__ATOMIC_SEQ_CST); }
static void enable_gpu(void) {
    // A 64-bit BAR with common and notify capabilities in the same page.
    config[0x10/4] = (uint32_t)(uintptr_t)mmio | 4;
    config[0x14/4] = (uintptr_t)mmio >> 32;
    config[0x34/4] = 0x40;
    config[0x40/4] = 0x01105009;
    config[0x4c/4] = 56;
    config[0x50/4] = 0x02140009;
    config[0x58/4] = 64;
    config[0x5c/4] = 2;
    config[0x60/4] = 1;
    mmio[4] = 1;   // VIRTIO_F_VERSION_1
    mmio[24] = 8;  // queue size
}
static uint8_t *address(const uint8_t *source) {
    uintptr_t value;
    memcpy(&value, source, sizeof(value));
    return (uint8_t *)value;
}
void jihoo_pause(void) {
    // Complete one request when the driver polls its control queue.
    uint8_t *descriptors = address(mmio + 32);
    uint8_t *available = address(mmio + 40);
    uint8_t *used = address(mmio + 48);
    uint32_t header[4];
    memcpy(header, address(descriptors), sizeof(header));
    bool display_info = header[0] == 0x100;
    header[0] = fail_command ? 0 : (display_info ? 0x1101 : 0x1100);
    uint8_t *response = address(descriptors + 16);
    memcpy(response, header, sizeof(header));
    if (display_info) response[40] = 1;  // scanout 0 enabled
    uint32_t completion[2] = {0, display_info ? 408 : 24};
    memcpy(used + 4 + (commands % 8) * 8, completion, sizeof(completion));
    memcpy(used + 2, available + 2, 2);
    commands++;
}
#endif

static char serial[256];
static size_t logged;
void kaguya_graphics_log(const void *p, uint64_t n) {
    assert(n < sizeof(serial) - logged);
    memcpy(serial + logged, p, n);
    logged += n;
    serial[logged] = 0;
}
static void expect_backend(const char *name) {
    uint64_t length = 0;
    const char *actual = jihoo_display_backend(&length);
    assert(length == strlen(name) && !memcmp(name, actual, length));
}
static void expect_log(const char *message) {
    assert(strcmp(serial, message) == 0);
    logged = 0;
    serial[0] = 0;
}
void kaguya_kernel_panic(const void *p, uint64_t n) { fwrite(p, 1, n, stderr); abort(); }
void *kaguya_runtime_alloc(uint64_t n, uint64_t alignment) { assert(alignment<=16); void *p=malloc(n?n:1); assert(p); allocations++; return p; }
void *kaguya_runtime_realloc(void *p, uint64_t n, uint64_t alignment) { if (!p) return kaguya_runtime_alloc(n,alignment); p=realloc(p,n?n:1); assert(p); return p; }
void kaguya_runtime_free(void *p) { assert(p && allocations); allocations--; free(p); }
static uint32_t gop[2+40*48];
static void guards(void) {
    assert(gop[0]==0xdeadbeef && gop[1+40*48]==0xdeadbeef);
    for (unsigned y=0;y<48;y++) for (unsigned x=32;x<40;x++) assert(gop[1+y*40+x]==0xdeadbeef);
}
static void check_desktop(unsigned w, unsigned h, unsigned columns, unsigned rows, bool framed) {
    const unsigned stride = w + 5;
    uint32_t *screen = malloc((2 + stride * h) * sizeof(*screen));
    assert(screen);
    for (unsigned i = 0; i < 2 + stride * h; i++) screen[i] = 0xdeadbeef;
    uint32_t *pixels = jihoo_display_init((uintptr_t)(screen + 1), stride, w, h, 1);
    assert(pixels && !allocations);
    expect_backend("gop");
#ifdef TEST_VIRTIO_GPU
    expect_log("display: selected gop (virtio-gpu fallback: no virtio GPU)\n");
    pci_reads = 0;
#else
    expect_log("display: selected gop\n");
#endif
    jihoo_display_present();
    uint64_t area[4];
    jihoo_display_desktop(area);
    jihoo_display_present();
    unsigned x = area[0], y = area[1];
    assert(area[2] == columns * 8 && area[3] == rows * 16);
    assert(x + area[2] <= w && y + area[3] <= h);
    if (framed) {
        assert(x == (w - area[2])/2 && y == (h - area[3])/2 + 18);
        assert(pixels[0] != pixels[(h-1)*w]);
        // Three right-aligned letters for the selected GOP provider.
        for (unsigned col = 0; col < columns; col++) {
            bool ink = false;
            for (unsigned dy = 0; dy < 16; dy++) for (unsigned dx = 0; dx < 8; dx++)
                if (pixels[(y - 39 + dy) * w + x + col * 8 + dx] == 0x68dfc4) ink = true;
            assert(ink == (col >= columns - 3));
        }
    }
    for (unsigned dy = 0; dy < area[3]; dy++) for (unsigned dx = 0; dx < area[2]; dx++)
        assert(pixels[(y+dy)*w+x+dx] == 0);
    for (unsigned line = 0; line < h; line++) {
        assert(!memcmp(screen+1+line*stride, pixels+line*w, w*sizeof(*pixels)));
        for (unsigned col = w; col < stride; col++) assert(screen[1+line*stride+col] == 0xdeadbeef);
    }
    assert(!allocations && screen[0] == 0xdeadbeef && screen[1+stride*h] == 0xdeadbeef);
    free(screen);
}

static uint32_t native(uint32_t color, unsigned format) {
    return format ? color : (color & 0xff00ff00) | ((color & 255) << 16) | ((color >> 16) & 255);
}

static void check_scroll_pixels(void) {
    // Odd widths put four independently changing pixel states across rows.
    enum { width = 53, height = 37, stride = width + 3 };
    uint32_t screen[stride * height];
    const uint32_t colors[] = {0, 0xffffff, 0, 0xffffff, 0x2941df, 0, 0x9da103, 0xffffff};
    for (int pass = 0; pass < 2; pass++) {
        for (int i = 0; i < stride * height; i++) screen[i] = 0xdeadbeef;
        uint32_t *pixels = jihoo_display_init((uintptr_t)screen, stride, width, height, pass);
        assert(pixels);
#ifdef TEST_VIRTIO_GPU
        expect_log("display: selected gop (virtio-gpu fallback: no virtio GPU)\n");
        pci_reads = 0;
#else
        expect_log("display: selected gop\n");
#endif
        memset(pixels, 0, width * height * sizeof(*pixels));
        jihoo_display_present();
        for (int frame = 0; frame < 140; frame++) {
            memmove(pixels, pixels + width, (height-1) * width * sizeof(*pixels));
            for (int x = 0; x < width; x++)
                pixels[(height-1)*width+x] = colors[(x * 5 + frame + frame/5) % 8];
            jihoo_display_mark(0, 0, width, height);
            jihoo_display_present();
            for (int y = 0; y < height; y++) for (int x = 0; x < stride; x++)
                assert(screen[y*stride+x] == (x < width ? native(pixels[y*width+x], pass) : 0xdeadbeef));
        }
    }
}

static void check_scaled(unsigned w, unsigned h, unsigned format) {
    const unsigned stride = w + 5, width = w / 2, height = h / 2;
    const unsigned length = 2 + stride * h;
    uint32_t *screen = malloc(length * sizeof(*screen));
    assert(screen);
    for (unsigned i = 0; i < length; i++) screen[i] = 0xdeadbeef;
    screen[1] = 0x123456;
    screen[1 + (h-2)*stride + w-2] = 0x987654;
    uint32_t *pixels = jihoo_display_init((uintptr_t)(screen + 1), stride, w, h, format);
    assert(pixels && !allocations);
    expect_backend("gop");
    expect_log("display: selected gop (2x)\n");
    assert(pixels[0] == native(0x123456, format));
    assert(pixels[width*height-1] == native(0x987654, format));
    uint64_t area[4];
    jihoo_display_desktop(area);
    assert(area[2] == 120 * 8 && area[3] == 38 * 16);
    assert(area[0] == (width-area[2])/2 && area[1] == (height-area[3])/2 + 18);
    jihoo_display_present();
    for (unsigned y = 0; y < h; y++) {
        for (unsigned x = 0; x < stride; x++) {
            uint32_t color = x < w ? native(pixels[(y/2)*width+x/2], format) : 0xdeadbeef;
            assert(screen[1+y*stride+x] == color);
            screen[1+y*stride+x] = 0xdeadbeef;
        }
    }
    // Only the bounding rectangle of the two logical marks should be copied.
    pixels[5*width+3] = 0xfe12ab34;
    pixels[6*width+5] = 0x345678;
    jihoo_display_mark(5, 6, 1, 1);
    jihoo_display_mark(3, 5, 1, 1);
    jihoo_display_mark(width, 0, UINT64_MAX, 1);
    jihoo_display_mark(0, height, 1, UINT64_MAX);
    jihoo_display_present();
    pixels[width*height-1] = 0xabcdef;
    jihoo_display_mark(width-1, height-1, UINT64_MAX, UINT64_MAX);
    jihoo_display_present();
    for (unsigned y = 0; y < h; y++) {
        for (unsigned x = 0; x < stride; x++) {
            bool dirty = (x >= 6 && x < 12 && y >= 10 && y < 14) ||
                         (x >= w-2 && x < w && y >= h-2);
            uint32_t color = dirty ? native(pixels[(y/2)*width+x/2], format) : 0xdeadbeef;
            assert(screen[1+y*stride+x] == color);
        }
    }
    assert(screen[0] == 0xdeadbeef && screen[length-1] == 0xdeadbeef && !allocations);
    free(screen);
}

int main(void) {
    jihoo_display_mark(0, 0, 1, 1);
    jihoo_display_present();
    expect_log("");
    expect_backend("gop");
    for (unsigned format=0;format<2;format++) {
        for (unsigned i=0;i<2+40*48;i++) gop[i]=0xdeadbeef;
        for (unsigned y=0;y<48;y++) for (unsigned x=0;x<32;x++) gop[1+y*40+x]=0x123456;
        uint32_t *pixels=jihoo_display_init((uintptr_t)(gop+1),40,32,48,format);
        expect_backend("gop");
        assert(pixels && !allocations && pixels[0]==(format?0x123456:0x563412));
#ifdef TEST_VIRTIO_GPU
        assert(pci_reads);
        pci_reads = 0;
        expect_log("display: selected gop (virtio-gpu fallback: no virtio GPU)\n");
#else
        expect_log("display: selected gop\n");
#endif
        jihoo_display_present(); guards();
        pixels[3*32+2]=0xaabbcc;
        jihoo_display_mark(2,3,1,1); jihoo_display_present();
        assert(gop[1+3*40+2]==(format?0xaabbcc:0xccbbaa)); guards();
        pixels[0]=0xabcdef;
        jihoo_display_mark(UINT64_MAX,0,1,1); jihoo_display_mark(0,0,0,1); jihoo_display_present();
        assert(gop[1]==0x123456);
        pixels[47*32+31]=0x112233;
        jihoo_display_mark(31,47,UINT64_MAX,UINT64_MAX); jihoo_display_present(); guards();
        assert(gop[1+47*40+31]==(format?0x112233:0x332211) && gop[1]==0x123456);
        uint64_t area[4]; jihoo_display_desktop(area); jihoo_display_present(); guards();
        assert(area[2]==0 && area[3]==0);
    }
    check_desktop(1280, 800, 120, 38, true);
    check_desktop(807, 605, 92, 31, true);
    check_desktop(384, 192, 40, 6, true);
    check_desktop(320, 160, 40, 10, false);
    check_desktop(1920, 1080, 120, 38, true);
    check_scroll_pixels();
    check_scaled(2560, 1440, 0);
    check_scaled(3840, 2160, 1);
#ifdef TEST_VIRTIO_GPU
    assert(!pci_reads);
    config[0] = 0x10501af4;
    assert(jihoo_display_init((uintptr_t)(gop+1),40,32,48,1));
    expect_log("display: selected gop (virtio-gpu fallback: missing virtio capabilities)\n");
    expect_backend("gop");
    assert(pci_reads && !allocations);
    pci_reads = 0;
#endif
    assert(!jihoo_display_init(0,40,32,48,1));
    assert(!jihoo_display_init((uintptr_t)(gop+1),UINT64_MAX,32,48,1));
    assert(!jihoo_display_init((uintptr_t)(gop+1),40,0,48,1));
    assert(!jihoo_display_init((uintptr_t)(gop+1),40,41,48,1));
    assert(!jihoo_display_init((uintptr_t)(gop+1),40,32,48,2));
    assert(!jihoo_display_init((uintptr_t)(gop+1),UINT64_MAX,UINT64_MAX,UINT64_MAX,1));
    assert(!jihoo_display_init((uintptr_t)gop,2559,2560,1440,0));
    assert(!jihoo_display_init((uintptr_t)gop,2561,2561,1440,1));
    assert(!jihoo_display_init((uintptr_t)gop,2560,2560,1439,1));
    assert(!jihoo_display_init((uintptr_t)gop,4096,4096,2160,1));
    assert(!jihoo_display_init((uintptr_t)gop,UINT64_MAX,2560,1440,1));
    assert(!jihoo_display_init((uintptr_t)gop+1,2560,2560,1440,1));
    // The final physical pixel would wrap past the end of address space.
    assert(!jihoo_display_init(UINT64_MAX - 2560*1440*4 + 5,2560,2560,1440,1));
    expect_log("");
#ifdef TEST_VIRTIO_GPU
    assert(!pci_reads);
    enable_gpu();
    uint32_t *pixels = jihoo_display_init((uintptr_t)(gop+1),40,32,48,1);
    assert(pixels && pixels[0] == gop[1] && !allocations);
    expect_backend("virtio-gpu");
    expect_log("virtio-gpu: scanout 0 active 32x48\ndisplay: selected virtio-gpu\n");
    unsigned initial = commands;
    pixels[0] = 0xabcdef;
    jihoo_display_present();
    assert(commands == initial + 2 && gop[1] != pixels[0]);
    jihoo_display_present();
    assert(commands == initial + 2);
    fail_command = true;
    jihoo_display_mark(0,0,1,1);
    jihoo_display_present();
    expect_log("virtio-gpu: invalid GPU response; screen updates stopped\n");
    expect_backend("virtio-gpu");
    jihoo_display_mark(0,0,1,1);
    jihoo_display_present();
    expect_log("");
    assert(commands == initial + 3 && gop[1] != pixels[0] && !allocations);
    guards();
    puts("jihoo display: virtio-gpu probe, GOP fallbacks, control queue and failed updates passed");
#else
    puts("jihoo display: GOP-only rendering without PCI, MMIO mapping or DMA passed");
#endif
}
