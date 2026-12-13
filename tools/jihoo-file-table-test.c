#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef int32_t (*Transfer)(void *, uint64_t, uint32_t, void *);
extern void *jihoo_table_new(void *, uint64_t, Transfer, Transfer);
extern void jihoo_table_drop(void *);
extern void *jihoo_table_clone(void *);
extern void *jihoo_table_inherit_console(void *);
extern int32_t jihoo_table_chdir(void *, const void *, uint64_t);
extern void *jihoo_table_inherit(void *, const uint64_t *, int32_t *);
extern int64_t jihoo_table_open(void *, const void *, uint64_t, uint64_t);
extern int32_t jihoo_table_close(void *, uint64_t);
extern int64_t jihoo_table_kind(void *, uint64_t);
extern int64_t jihoo_table_read(void *, uint64_t, void *, uint64_t);
extern int64_t jihoo_table_write(void *, uint64_t, const void *, uint64_t);
extern int64_t jihoo_table_seek(void *, uint64_t, int64_t, uint64_t);
extern int32_t jihoo_table_pipe(void *, uint64_t *, uint64_t *);
extern void jihoo_test_user_pages(uint64_t);
extern int64_t jihoo_linux_fs(void *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
static _Atomic uint64_t allocations;
static _Thread_local bool enabled = true;
static pthread_mutex_t scheduler = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static uint64_t event_key, generation, waiting;
uint64_t jihoo_irq_save(void) { bool previous = enabled; enabled = false; return previous ? 0x200 : 0; }
void jihoo_irq_enable(void) { assert(!enabled); enabled = true; }
void jihoo_pause(void) { __asm__ volatile("pause"); }
void kaguya_kernel_panic(const void *p, uint64_t n) { fwrite(p, 1, n, stderr); abort(); }
void *kaguya_runtime_alloc(uint64_t size, uint64_t alignment) {
    assert(alignment <= 16);
    void *p = malloc(size ? size : 1);
    assert(p); atomic_fetch_add(&allocations, 1); return p;
}
void *kaguya_runtime_realloc(void *p, uint64_t size, uint64_t alignment) {
    if (!p) return kaguya_runtime_alloc(size, alignment);
    p = realloc(p, size ? size : 1); assert(p); return p;
}
void kaguya_runtime_free(void *p) { assert(p && allocations); atomic_fetch_sub(&allocations, 1); free(p); }
static void ensure_key(uint64_t key) {
    assert(key);
    if (!event_key) { event_key = key; generation = 0; }
    assert(event_key == key);
}
uint64_t kaguya_event_generation(uint64_t key) {
    assert(enabled); pthread_mutex_lock(&scheduler); ensure_key(key);
    uint64_t result = generation; pthread_mutex_unlock(&scheduler); return result;
}
void kaguya_wake_event(uint64_t key) {
    assert(enabled); pthread_mutex_lock(&scheduler); ensure_key(key);
    generation++; pthread_cond_broadcast(&changed); pthread_mutex_unlock(&scheduler);
}
void kaguya_wait_event(uint64_t key, uint64_t deadline, uint64_t observed) {
    assert(enabled && deadline == 0); pthread_mutex_lock(&scheduler); ensure_key(key);
    waiting++; pthread_cond_broadcast(&changed);
    while (generation == observed) pthread_cond_wait(&changed, &scheduler);
    waiting--; pthread_mutex_unlock(&scheduler);
}
void kaguya_forget_event(uint64_t key) {
    assert(enabled); pthread_mutex_lock(&scheduler);
    assert(waiting == 0 && event_key == key); event_key = generation = 0;
    pthread_mutex_unlock(&scheduler);
}
int64_t kaguya_console_read(void *out, uint64_t count) {
    assert(enabled); if (!count) return 0; *(uint8_t *)out = 'K'; return 1;
}
int64_t kaguya_console_write(const void *in, uint64_t count) {
    assert(enabled); assert(count == 3 && memcmp(in, "log", 3) == 0); return count;
}
static uint8_t disk[(81+4*8)*512], input[6000], output[6000];
static int32_t read_blocks(void *context, uint64_t lba, uint32_t count, void *out) {
    assert(!enabled && context == disk && count && lba <= sizeof(disk)/512 && count <= sizeof(disk)/512-lba);
    memcpy(out, disk+lba*512, count*512); return 0;
}
static int32_t write_blocks(void *context, uint64_t lba, uint32_t count, void *in) {
    assert(!enabled && context == disk && count && lba <= sizeof(disk)/512 && count <= sizeof(disk)/512-lba);
    memcpy(disk+lba*512, in, count*512); return 0;
}
static int64_t open_file(void *table, uint64_t flags) { return jihoo_table_open(table, "file", 4, flags); }
typedef struct { void *table; uint64_t writer; int64_t result; } Write;
static void *write_stream(void *data) {
    Write *work = data;
    work->result = jihoo_table_write(work->table, work->writer, input, sizeof(input));
    assert(enabled); return NULL;
}
static uint64_t field(const uint8_t *p, unsigned size) {
    uint64_t value = 0;
    for (unsigned i = 0; i < size; i++) value |= (uint64_t)p[i] << (8*i);
    return value;
}
// Raw x86-64 syscall numbers, flags, layouts and unaligned destinations.
#define FS(n,a,b,c,d,e) jihoo_linux_fs(table, n, (uintptr_t)(a), (uintptr_t)(b), \
                                      (uintptr_t)(c), (uintptr_t)(d), (uintptr_t)(e))
static void linux_files(void *table) {
    uint8_t *pages = aligned_alloc(4096, 3 * 4096);
    assert(pages);
    memset(pages, 0xa5, 3 * 4096);
    jihoo_test_user_pages((uintptr_t)pages);
    uint8_t *out = pages + 4096 + 33;
    char *root = strcpy((char *)pages, "/./");
    char *name = strcpy((char *)pages + 32, "note");
    char *other = strcpy((char *)pages + 64, "./other");
    char *absolute = strcpy((char *)pages + 96, "/note");
    char *null = strcpy((char *)pages + 128, "/dev/null");
    char *long_name = strcpy((char *)pages + 160, "abcdefghijklmnopqrstuv");
    char *empty = strcpy((char *)pages + 192, "");
    char *edge = strcpy((char *)pages + 8192 - 5, "note");
    char *split = strcpy((char *)pages + 4096 - 2, "note");
    assert(FS(257, -100, root, 0x90800, 0, 0) == 3 && jihoo_table_kind(table, 3) == 4);
    assert(jihoo_table_read(table, 3, out, 1) == -19);
    assert(FS(257, 3, name, 0xc2, 0644, 0) == 4);
    assert(jihoo_table_write(table, 4, "hello", 5) == 5);
    assert(FS(257, 3, name, 0x2c1, 0644, 0) == -EEXIST);
    assert(FS(257, 4, name, 0, 0, 0) == -ENOTDIR);
    assert(FS(257, 90, name, 0, 0, 0) == -EBADF);
    assert(FS(257, 90, absolute, 0, 0, 0) == 5 && jihoo_table_close(table, 5) == 0);
    assert(FS(2, name, 0x10000, 0, 0, 0) == -ENOTDIR);
    assert(FS(2, long_name, 0, 0, 0, 0) == -ENOENT);
    assert(FS(2, long_name, 0x41, 0, 0, 0) == -ENAMETOOLONG);
    assert(FS(2, empty, 0, 0, 0, 0) == -ENOENT);
    assert(FS(2, root, 1, 0, 0, 0) == -EISDIR);
    assert(FS(21, edge, 4, 0, 0, 0) == 0 && FS(21, split, 4, 0, 0, 0) == 0);
    edge[4] = 'x';
    assert(FS(21, edge, 0, 0, 0, 0) == -EFAULT);
    assert(FS(21, NULL, 0, 0, 0, 0) == -EFAULT);
    assert(FS(4, name, pages, 0, 0, 0) == -EFAULT && pages[0] == '/');
    assert(FS(5, 4, pages + 8192 - 143, 0, 0, 0) == -EFAULT);
    assert(FS(4, name, out, 0, 0, 0) == 0 && out[144] == 0xa5);
    uint64_t inode = field(out + 8, 8);
    assert(inode > 1 && field(out + 24, 4) == 0100755 && field(out + 48, 8) == 5);
    assert(FS(262, 4, empty, out, 0x1000, 0) == 0 && field(out + 8, 8) == inode);
    assert(FS(262, 3, name, out, 0x100, 0) == 0 && field(out + 48, 8) == 5);
    assert(FS(332, -100, name, 0, 0x7ff, out) == 0 && out[256] == 0xa5);
    assert(field(out + 32, 8) == inode && field(out + 40, 8) == 5);
    // The Jihoo compiler checks statx words 2 and 3 before replacing an
    // output, then reapplies its permissions to the staging descriptor.
    uint64_t owner = field(out + 16, 8);
    uint64_t mode = field(out + 24, 8) >> 32;
    assert((mode & 0xfe00) == 0x8000 && (uint32_t)owner == 1 && (owner >> 32) == 1000);
    assert(FS(269, -100, name, 2, 0, 0) == 0);
    assert(FS(91, 4, mode & 0777, 0, 0, 0) == 0 && FS(91, 4, 0600, 0, 0, 0) == -EOPNOTSUPP);
    assert(FS(91, 31, 0755, 0, 0, 0) == -EBADF);
    // Status flags and the file position belong to the open description.
    // FD_CLOEXEC belongs only to the descriptor.
    assert(FS(72, 3, 1, 0, 0, 0) == 1 && FS(72, 4, 1, 0, 0, 0) == 0);
    assert(FS(72, 4, 2, 1, 0, 0) == 0 && FS(72, 4, 1, 0, 0, 0) == 1);
    assert(FS(32, 4, 0, 0, 0, 0) == 5 && FS(72, 5, 1, 0, 0, 0) == 0);
    assert(FS(33, 4, 4, 0, 0, 0) == 4 && FS(72, 4, 1, 0, 0, 0) == 1);
    assert(FS(292, 4, 4, 0, 0, 0) == -EINVAL && FS(292, 4, 5, 1, 0, 0) == -EINVAL);
    assert(FS(292, 4, 5, 0x80000, 0, 0) == 5 && FS(72, 5, 1, 0, 0, 0) == 1);
    assert(FS(33, 4, 32, 0, 0, 0) == -EBADF && FS(33, 32, 5, 0, 0, 0) == -EBADF);
    assert(FS(72, 4, 0, 32, 0, 0) == -EINVAL && FS(72, 4, 0, 4, 0, 0) == 6);
    assert(FS(72, 4, 1030, 31, 0, 0) == 31 && FS(72, 31, 1, 0, 0, 0) == 1);
    assert(FS(72, 4, 0, 31, 0, 0) == -EMFILE && jihoo_table_close(table, 31) == 0);
    assert(FS(72, 31, 1, 0, 0, 0) == -EBADF && jihoo_table_close(table, 6) == 0);
    assert(jihoo_table_seek(table, 5, 0, 0) == 0);
    assert(jihoo_table_read(table, 4, out, 1) == 1 && out[0] == 'h');
    uint64_t stdio[] = {5, 1, 2};
    int32_t error = -99;
    void *child = jihoo_table_inherit(table, stdio, &error);
    assert(child && !error && jihoo_table_read(child, 0, out, 1) == 1 && out[0] == 'e');
    jihoo_table_drop(child);
    assert(jihoo_table_read(table, 5, out, 1) == 1 && out[0] == 'e');
    assert(FS(17, 5, out, 4, 2, 0) == 3 && !memcmp(out, "llo", 3));
    assert(FS(18, 4, name, 1, 2, 0) == 1 && jihoo_table_seek(table, 5, 0, 1) == 2);
    assert(FS(17, 4, out, 5, 0, 0) == 5 && !memcmp(out, "henlo", 5));
    assert(FS(17, 5, name, 1, 0, 0) == -EFAULT && FS(18, 4, pages + 8192, 1, 0, 0) == -EFAULT);
    assert(FS(17, 5, out, 1, -1, 0) == -EINVAL && FS(17, 5, out, 1, INT64_MAX, 0) == 0);
    assert(FS(17, 3, out, 1, 0, 0) == -EISDIR && FS(17, 0, out, 1, 0, 0) == -ESPIPE);
    assert(FS(72, 5, 4, 0x402, 0, 0) == 0 && FS(72, 4, 3, 0, 0, 0) == 0x402);
    assert(FS(33, 3, 5, 0, 0, 0) == 5 && FS(72, 5, 1, 0, 0, 0) == 0);
    assert(FS(217, 4, out, 128, 0, 0) == -ENOTDIR);
    assert(FS(217, 3, pages, 128, 0, 0) == -EFAULT);
    assert(FS(217, 3, out, 23, 0, 0) == -EINVAL);
    assert(FS(217, 3, out, 24, 0, 0) == 24 && out[18] == 4 && !strcmp((char *)out + 19, "."));
    assert(FS(217, 5, out, 48, 0, 0) == 48 && !strcmp((char *)out + 19, ".."));
    assert(jihoo_table_close(table, 5) == 0);
    assert(out[42] == 8 && !strcmp((char *)out + 43, "file"));
    assert(FS(217, 3, out, 409, 0, 0) == 24 && field(out, 8) == inode);
    assert(!strcmp((char *)out + 19, "note") && FS(217, 3, out, 409, 0, 0) == 0);
    assert(jihoo_table_seek(table, 3, 0, 0) == 0 && FS(78, 3, out, 24, 0, 0) == 24);
    assert(out[23] == 4 && !strcmp((char *)out + 18, "."));
    assert(FS(85, other, 0644, 0, 0, 0) == 5);
    assert(FS(316, 3, name, 3, other, 1) == -EEXIST);
    assert(FS(82, name, other, 0, 0, 0) == 0 && FS(21, name, 0, 0, 0, 0) == -ENOENT);
    assert(FS(6, other, out, 0, 0, 0) == 0 && field(out + 8, 8) == inode);
    assert(FS(5, 4, out, 0, 0, 0) == 0 && field(out + 48, 8) == 5);
    assert(FS(5, 5, out, 0, 0, 0) == -ENOENT && jihoo_table_close(table, 5) == 0);
    assert(FS(18, 4, name, 1, 0, 0) == 1 && jihoo_table_seek(table, 4, 0, 1) == 2);
    assert(FS(17, 4, out, 6, 0, 0) == 6 && !memcmp(out, "henlon", 6));
    assert(FS(72, 4, 4, 0, 0, 0) == 0 && FS(72, 4, 3, 0, 0, 0) == 2);
    assert(FS(263, 3, other, 0, 0, 0) == 0 && FS(87, other, 0, 0, 0, 0) == -ENOENT);
    assert(FS(2, null, 2, 0, 0, 0) == 5 && jihoo_table_kind(table, 5) == 5);
    assert(jihoo_table_write(table, 5, "hello", 5) == 5 && jihoo_table_read(table, 5, out, 1) == 0);
    assert(FS(5, 5, out, 0, 0, 0) == 0 && field(out + 40, 8) == 0x103);
    assert(FS(65535, 0, 0, 0, 0, 0) == -ENOSYS);
    for (unsigned i = 3; i <= 5; i++) assert(jihoo_table_close(table, i) == 0);
    uint64_t r, w;
    assert(jihoo_table_pipe(table, &r, &w) == 0 && r == 3 && w == 4);
    assert(FS(72, r, 1, 0, 0, 0) == 0 && FS(72, w, 1, 0, 0, 0) == 0);
    assert(FS(72, r, 3, 0, 0, 0) == 0 && FS(72, w, 3, 0, 0, 0) == 1);
    assert(FS(17, r, out, 1, 0, 0) == -ESPIPE && FS(18, w, name, 1, 0, 0) == -ESPIPE);
    assert(FS(32, w, 0, 0, 0, 0) == 5 && jihoo_table_close(table, w) == 0);
    assert(jihoo_table_write(table, 5, "t", 1) == 1);
    assert(FS(33, r, 5, 0, 0, 0) == 5 && jihoo_table_close(table, r) == 0);
    assert(jihoo_table_read(table, 5, out, 1) == 1 && *out == 't');
    assert(jihoo_table_read(table, 5, out, 1) == 0 && jihoo_table_close(table, 5) == 0);
    assert(enabled && event_key == 0);
    free(pages);
}

static void linux_directories(void *table) {
    uint8_t *pages = aligned_alloc(4096, 3 * 4096);
    assert(pages);
    jihoo_test_user_pages((uintptr_t)pages);
    uint8_t *out = pages + 4096 + 33;
    char *root = strcpy((char *)pages, "/");
    char *lib = strcpy((char *)pages + 32, "/lib");
    char *std = strcpy((char *)pages + 64, "std");
    char *nested = strcpy((char *)pages + 96, "/lib///std/.");
    char *module = strcpy((char *)pages + 128, "sample.jh");
    char *inside = strcpy((char *)pages + 160, "std/../std/./sample.jh");
    char *bad = strcpy((char *)pages + 192, "/lib/std/sample.jh/..");
    char *up = strcpy((char *)pages + 224, "..");
    char *empty = strcpy((char *)pages + 256, "");
    char *stage = strcpy((char *)pages + 288, "abcdefghijklmnopqrstuvwxyz0");
    char *too_long = strcpy((char *)pages + 320, "abcdefghijklmnopqrstuvwxyz01");
    char *output_name = strcpy((char *)pages + 352, "abcdefghijklmnopqrstu");
    char *moved = strcpy((char *)pages + 384, "/moved");
    char *utf8 = strcpy((char *)pages + 416, "한글");
    char *invalid = strcpy((char *)pages + 448, "\xc0\x80");
    char *slashes = memset(pages + 480, '/', 256);
    slashes[255] = 0;
    assert(FS(21, slashes, 0, 0, 0, 0) == 0);
    slashes[255] = '/';
    slashes[256] = 0;
    assert(FS(21, slashes, 0, 0, 0, 0) == -ENAMETOOLONG);
    assert(FS(83, invalid, 0755, 0, 0, 0) == -EINVAL);
    assert(FS(83, too_long, 0755, 0, 0, 0) == -ENAMETOOLONG);
    assert(FS(84, root, 0, 0, 0, 0) == -EBUSY);
    assert(FS(83, lib, 0755, 0, 0, 0) == 0 && FS(83, lib, 0755, 0, 0, 0) == -EEXIST);
    assert(FS(2, root, 0x10000, 0, 0, 0) == 3 && FS(2, lib, 0, 0, 0, 0) == 4);
    assert(FS(258, 4, std, 0755, 0, 0) == 0 && FS(257, 4, std, 0x10000, 0, 0) == 5);
    assert(FS(257, 4, std, 0x10001, 0, 0) == -EISDIR && FS(257, 4, std, 0xc1, 0, 0) == -EEXIST);
    assert(FS(84, lib, 0, 0, 0, 0) == -ENOTEMPTY && FS(87, lib, 0, 0, 0, 0) == -EISDIR);
    assert(FS(5, 4, out, 0, 0, 0) == 0 && field(out + 24, 4) == 0040755);
    uint64_t lib_inode = field(out + 8, 8);
    assert(FS(332, 4, std, 0, 0x7ff, out) == 0 && field(out + 28, 2) == 0040755);
    uint64_t std_inode = field(out + 32, 8);
    assert(std_inode != lib_inode && lib_inode != 1 && std_inode != 1);
    assert(FS(217, 4, out, 128, 0, 0) == 72);
    assert(field(out, 8) == lib_inode && field(out + 24, 8) == 1 && field(out + 48, 8) == std_inode);
    assert(out[66] == 4 && !strcmp((char *)out + 67, std));
    assert(FS(80, nested, 0, 0, 0, 0) == 0 && FS(79, out, 8, 0, 0, 0) == -ERANGE);
    assert(FS(79, pages, 9, 0, 0, 0) == -EFAULT);
    assert(FS(79, out, 9, 0, 0, 0) == 9 && !strcmp((char *)out, "/lib/std"));
    assert(FS(262, -100, empty, out, 0x1000, 0) == 0 && field(out + 8, 8) == std_inode);
    assert(FS(2, module, 0x42, 0644, 0, 0) == 6 && jihoo_table_write(table, 6, "data", 4) == 4);
    assert(FS(81, 6, 0, 0, 0, 0) == -ENOTDIR && FS(80, module, 0, 0, 0, 0) == -ENOTDIR);
    assert(FS(263, 5, module, 0x200, 0, 0) == -ENOTDIR);
    assert(FS(262, 4, inside, out, 0, 0) == 0 && field(out + 48, 8) == 4);
    assert(FS(4, bad, out, 0, 0, 0) == -ENOTDIR);
    assert(FS(217, 5, out, 48, 0, 0) == 48 && field(out, 8) == std_inode && field(out + 24, 8) == lib_inode);
    assert(FS(217, 5, out, 32, 0, 0) == 32 && out[18] == 8 && !strcmp((char *)out + 19, module));
    assert(FS(89, module, out, 256, 0, 0) == -EINVAL && FS(89, stage, out, 256, 0, 0) == -ENOENT);
    assert(FS(267, 4, inside, out, 256, 0) == -EINVAL && FS(267, 3, module, out, 256, 0) == -ENOENT);
    uint64_t stdio[] = {0, 1, 2};
    int32_t error = -99;
    void *child = jihoo_table_inherit(table, stdio, &error);
    assert(child && !error && jihoo_linux_fs(child, 79, (uintptr_t)out, 9, 0, 0, 0) == 9);
    assert(!strcmp((char *)out, "/lib/std") && jihoo_linux_fs(child, 80, (uintptr_t)root, 0, 0, 0, 0) == 0);
    assert(FS(79, out, 9, 0, 0, 0) == 9 && !strcmp((char *)out, "/lib/std"));
    jihoo_table_drop(child);

    // Move a staged output to the root and retire the temporary directory.
    assert(FS(258, 3, stage, 0700, 0, 0) == 0 && FS(257, 3, stage, 0, 0, 0) == 7);
    assert(FS(264, 5, module, 7, module, 0) == 0 && FS(21, module, 0, 0, 0, 0) == -ENOENT);
    assert(FS(264, 7, module, 3, output_name, 0) == 0 && FS(17, 6, out, 4, 0, 0) == 4);
    assert(!memcmp(out, "data", 4) && FS(262, 3, output_name, out, 0, 0) == 0 && field(out + 48, 8) == 4);
    assert(jihoo_table_close(table, 6) == 0 && FS(263, 3, output_name, 0, 0, 0) == 0);
    assert(FS(263, 3, stage, 0x200, 0, 0) == 0 && FS(258, 3, stage, 0700, 0, 0) == 0);
    assert(FS(258, 7, utf8, 0755, 0, 0) == -ENOENT && FS(217, 7, out, 128, 0, 0) == -ENOENT);
    assert(jihoo_table_close(table, 7) == 0 && FS(263, 3, stage, 0x200, 0, 0) == 0);

    // Open dirfds and cwd must follow an ancestor rename.
    assert(FS(82, lib, moved, 0, 0, 0) == 0);
    assert(FS(79, out, 64, 0, 0, 0) == 11 && !strcmp((char *)out, "/moved/std"));
    assert(FS(258, 5, utf8, 0755, 0, 0) == 0 && FS(84, utf8, 0, 0, 0, 0) == 0);
    assert(FS(80, up, 0, 0, 0, 0) == 0 && FS(79, out, 64, 0, 0, 0) == 7 && !strcmp((char *)out, moved));
    assert(FS(81, 3, 0, 0, 0, 0) == 0 && FS(79, out, 2, 0, 0, 0) == 2 && !strcmp((char *)out, root));
    assert(FS(263, 4, std, 0x200, 0, 0) == 0 && FS(81, 5, 0, 0, 0, 0) == -ENOENT);
    assert(FS(84, moved, 0, 0, 0, 0) == 0);
    for (unsigned i = 3; i <= 5; i++) assert(jihoo_table_close(table, i) == 0);

    // Reproduce the compiler's AT_FDCWD staging and replacement sequence.
    char *temp = strcpy((char *)pages + 768, "./.jihoo-0123456789abcdef");
    char *data = strcpy((char *)pages + 800, "./.jihoo-0123456789abcdef/data");
    assert(FS(85, output_name, 0644, 0, 0, 0) == 3);
    assert(jihoo_table_write(table, 3, "old", 3) == 3 && jihoo_table_close(table, 3) == 0);
    assert(FS(258, -100, temp, 0700, 0, 0) == 0 && FS(257, -100, data, 0x800c1, 0600, 0) == 3);
    assert(jihoo_table_write(table, 3, "new", 3) == 3);
    assert(FS(332, -100, output_name, 0x100, 0x7ff, out) == 0);
    assert(FS(91, 3, field(out + 28, 2) & 0777, 0, 0, 0) == 0 && jihoo_table_close(table, 3) == 0);
    assert(FS(264, -100, data, -100, output_name, 0) == 0);
    assert(FS(263, -100, data, 0, 0, 0) == -ENOENT && FS(263, -100, temp, 0x200, 0, 0) == 0);
    assert(FS(257, -100, output_name, 0, 0, 0) == 3 && jihoo_table_read(table, 3, out, 8) == 3);
    assert(!memcmp(out, "new", 3) && jihoo_table_close(table, 3) == 0 && FS(87, output_name, 0, 0, 0, 0) == 0);
    free(pages);
}

static void native_directories(void *table) {
    uint8_t *pages = aligned_alloc(4096, 3 * 4096);
    assert(pages);
    jihoo_test_user_pages((uintptr_t)pages);
    char *dir = (char *)pages;
    char *out = (char *)pages + 4096;
    strcpy(dir, "/work");
    assert(FS(83, dir, 0755, 0, 0, 0) == 0 && jihoo_table_chdir(table, dir, 5) == 0);
    assert(jihoo_table_chdir(table, "", 0) == -2 && jihoo_table_chdir(table, "a\0b", 3) == -2);
    assert(jihoo_table_open(table, "\xff", 1, 1) == -2);
    assert(jihoo_table_open(table, "file", 4, 1) == -6 && jihoo_table_open(table, "./file", 6, 7) == 3);
    assert(jihoo_table_write(table, 3, "nested", 6) == 6 && jihoo_table_close(table, 3) == 0);
    assert(jihoo_table_chdir(table, "file/..", 7) == -20);
    uint64_t stdio[] = {0, 1, 2};
    int32_t error = -99;
    void *child = jihoo_table_inherit(table, stdio, &error);
    assert(child && !error && jihoo_table_close(child, 1) == 0);
    void *legacy = jihoo_table_inherit_console(child);
    assert(jihoo_table_kind(legacy, 1) == 0 && jihoo_table_open(legacy, "file", 4, 1) == 3);
    assert(jihoo_table_read(legacy, 3, out, 8) == 6 && !memcmp(out, "nested", 6));
    assert(jihoo_table_chdir(child, "..", 2) == 0 && jihoo_table_open(child, "file", 4, 1) == 1);
    assert(jihoo_table_read(child, 1, out, 8) == 4 && !memcmp(out, "abcz", 4));
    assert(FS(79, out, 256, 0, 0, 0) == 6 && !strcmp(out, dir));
    jihoo_table_drop(legacy);
    jihoo_table_drop(child);

    // A detached working directory must fail relative lookups without
    // preventing access to absolute paths or a return to the root.
    assert(FS(87, strcpy(dir + 32, "file"), 0, 0, 0, 0) == 0 && FS(84, dir, 0, 0, 0, 0) == 0);
    assert(FS(79, out, 256, 0, 0, 0) == -ENOENT && jihoo_table_open(table, "file", 4, 1) == -6);
    assert(jihoo_table_open(table, "/file", 5, 1) == 3 && jihoo_table_close(table, 3) == 0);
    assert(jihoo_table_chdir(table, "/", 1) == 0);

    // Nine full directory names and one final two-byte component reach
    // the 255-byte path limit. Dot lookups still have to work there.
    dir[0] = 0;
    for (unsigned i = 0; i < 9; i++) {
        strcat(dir, "/abcdefghijklmnopqrstuvwxyz0");
        assert(FS(83, dir, 0755, 0, 0, 0) == 0);
    }
    strcat(dir, "/xy");
    assert(strlen(dir) == 255 && FS(83, dir, 0755, 0, 0, 0) == 0);
    assert(jihoo_table_chdir(table, dir, 255) == 0 && jihoo_table_chdir(table, ".", 1) == 0);
    assert(jihoo_table_open(table, "x", 1, 7) == -22 && jihoo_table_chdir(table, "..", 2) == 0);
    assert(FS(79, out, 256, 0, 0, 0) == 253 && !memcmp(out, dir, 252));
    assert(jihoo_table_chdir(table, "/", 1) == 0);
    while (*dir) {
        assert(FS(84, dir, 0, 0, 0, 0) == 0);
        *strrchr(dir, '/') = 0;
    }
    free(pages);
}
#undef FS
int main(void) {
    alarm(20);
    void *table = jihoo_table_new(disk, sizeof(disk)/512, read_blocks, write_blocks);
    assert(jihoo_table_read(table, 0, output, 1) == 1 && output[0] == 'K');
    assert(jihoo_table_write(table, 1, "log", 3) == 3);
    assert(jihoo_table_kind(table, 0) == 0 && jihoo_table_kind(table, 999) == -7);
    assert(open_file(table, 0) == -2 && open_file(table, 32) == -2 && open_file(table, 5) == -2);
    assert(open_file(table, 1) == -6);
    int64_t fd = open_file(table, 15);
    assert(fd == 3 && jihoo_table_kind(table, fd) == 1);
    assert(jihoo_table_write(table, fd, "abc", 3) == 3);
    assert(jihoo_table_seek(table, fd, 0, 0) == 0);
    assert(jihoo_table_read(table, fd, output, 3) == 3 && memcmp(output, "abc", 3) == 0);
    int64_t reader = open_file(table, 1);
    assert(reader == 4 && jihoo_table_write(table, reader, "x", 1) == -7);
    assert(jihoo_table_read(table, reader, output, 1) == 1 && output[0] == 'a');
    uint64_t stdio[] = {reader, fd, 2}; int32_t error = -99;
    void *child = jihoo_table_inherit(table, stdio, &error);
    assert(child && error == 0);
    assert(jihoo_table_read(child, 0, output, 1) == 1 && output[0] == 'b');
    assert(jihoo_table_read(table, reader, output, 1) == 1 && output[0] == 'b');
    void *alias = jihoo_table_clone(table);
    assert(jihoo_table_read(alias, reader, output, 1) == 1 && output[0] == 'c');
    jihoo_table_drop(alias);
    assert(jihoo_table_close(table, reader) == 0);
    assert(jihoo_table_read(child, 0, output, 1) == 1 && output[0] == 'c');
    jihoo_table_drop(child);
    stdio[1] = 999;
    assert(!jihoo_table_inherit(table, stdio, &error) && error == -7);
    int64_t append = open_file(table, 18);
    assert(append == 4 && jihoo_table_seek(table, append, 0, 0) == 0);
    assert(jihoo_table_write(table, append, "z", 1) == 1 && jihoo_table_read(table, append, output, 1) == -7);
    assert(jihoo_table_seek(table, fd, -1, 2) == 3);
    assert(jihoo_table_read(table, fd, output, 1) == 1 && output[0] == 'z');
    assert(jihoo_table_seek(table, fd, -1, 0) == -2);
    assert(jihoo_table_seek(table, fd, INT64_MIN, 1) == -2);
    assert(jihoo_table_seek(table, fd, 0x100000000, 0) == -2);
    assert(jihoo_table_seek(table, fd, 0, 3) == -2);
    assert(jihoo_table_close(table, fd) == 0 && jihoo_table_close(table, fd) == -7);
    assert(jihoo_table_close(table, append) == 0);
    linux_files(table);
    linux_directories(table);
    native_directories(table);
    uint64_t r, w;
    assert(jihoo_table_pipe(table, &r, &w) == 0 && jihoo_table_kind(table, r) == 2 && jihoo_table_kind(table, w) == 2);
    assert(jihoo_table_seek(table, r, 0, 0) == -7);
    assert(jihoo_table_read(table, w, output, 1) == -7 && jihoo_table_write(table, r, input, 1) == -7);
    stdio[0] = r; stdio[1] = w;
    child = jihoo_table_inherit(table, stdio, &error); assert(child && !error);
    assert(jihoo_table_close(table, w) == 0 && jihoo_table_write(child, 1, "y", 1) == 1);
    assert(jihoo_table_read(table, r, output, 2) == 1 && output[0] == 'y');
    jihoo_table_drop(child);
    assert(jihoo_table_read(table, r, output, 1) == 0 && jihoo_table_close(table, r) == 0 && event_key == 0);
    for (unsigned i = 0; i < sizeof(input); i++) input[i] = i*17 % 251;
    assert(jihoo_table_pipe(table, &r, &w) == 0);
    Write work = {table,w,-99}; pthread_t thread;
    assert(pthread_create(&thread, NULL, write_stream, &work) == 0);
    pthread_mutex_lock(&scheduler);
    while (!waiting) pthread_cond_wait(&changed, &scheduler);
    pthread_mutex_unlock(&scheduler);
    assert(jihoo_table_close(table, w) == 0); // in-flight writer still owns a counted end
    uint64_t received = 0;
    for (;;) {
        uint8_t block[500]; int64_t count = jihoo_table_read(table, r, block, sizeof(block));
        assert(count >= 0 && received + count <= sizeof(output));
        if (!count) break;
        memcpy(output+received, block, count); received += count;
    }
    assert(pthread_join(thread, NULL) == 0 && work.result == 6000 && received == 6000 && memcmp(input, output, 6000) == 0);
    assert(jihoo_table_close(table, r) == 0 && event_key == 0);
    for (unsigned i = 3; i < 31; i++) assert(open_file(table, 1) == i);
    uint64_t before = allocations;
    assert(jihoo_table_pipe(table, &r, &w) == -8 && allocations == before && event_key == 0);
    assert(open_file(table, 1) == 31 && open_file(table, 1) == -8);
    assert(jihoo_table_pipe(table, &r, &w) == -8 && allocations == before && event_key == 0);
    stdio[0] = 3; stdio[1] = 4;
    child = jihoo_table_inherit(table, stdio, &error); assert(child && !error);
    jihoo_table_drop(table);
    assert(jihoo_table_read(child, 0, output, 1) == 1 && output[0] == 'a');
    jihoo_table_drop(child);
    assert(enabled && allocations == 0 && event_key == 0 && waiting == 0);
    puts("jihoo file table: nested directories, cwd, staged replacement, metadata, dup/fcntl, positioned I/O and pipes passed");
}
