#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern void jihoo_task_init(void), jihoo_task_schedule(void);
extern uint64_t jihoo_task_current(void), jihoo_kernel_return_address(void);
extern uint64_t jihoo_task_add(uint64_t, uint64_t, uint64_t);
extern uint64_t jihoo_task_user(uint64_t, uint64_t, bool);
extern bool jihoo_task_foreground(void), jihoo_task_interrupted(void);
extern void jihoo_task_interrupt(void);
extern uint64_t jihoo_task_status(uint64_t), jihoo_task_code(uint64_t), jihoo_task_wait(uint64_t);
extern void jihoo_task_exit(uint64_t) __attribute__((noreturn));
extern void jihoo_task_sleep(uint64_t);
extern uint64_t kaguya_event_generation(uint64_t);
extern void kaguya_wait_event(uint64_t, uint64_t, uint64_t), kaguya_wake_event(uint64_t), kaguya_forget_event(uint64_t);
extern void kaguya_scheduler_clock_tick(void), kaguya_scheduler_interrupt(bool);

struct PerCpu {
    uint64_t kernel_stack, user_stack, scratch;
    uint8_t apic_id, cpu_index;
    uint64_t current_task, idle_stack;
    uint32_t ticks_left;
    bool need_reschedule;
};
static struct PerCpu cpu;
static uint64_t fs_base, gs_base;
static bool enabled;
static uint64_t allocations, freed, steps, child, waiter, sleeper, waker;
static void *stacks[8];
static unsigned stack_count, retired;
static unsigned frames;
static _Alignas(4096) uint64_t kernel[512];
uint64_t jihoo_irq_save(void) { bool previous = enabled; enabled = false; return previous ? 0x200 : 0; }
void jihoo_irq_enable(void) { assert(!enabled); enabled = true; }
void jihoo_pause(void) { __asm__ volatile("pause"); }
void kaguya_kernel_panic(const void *p, uint64_t n) { fwrite(p, 1, n, stderr); abort(); }
void *kaguya_runtime_alloc(uint64_t size, uint64_t alignment) {
    assert(alignment <= 16);
    void *p = malloc(size ? size : 1);
    assert(p); allocations++; return p;
}
void *kaguya_runtime_realloc(void *p, uint64_t size, uint64_t alignment) {
    if (!p) return kaguya_runtime_alloc(size, alignment);
    p = realloc(p, size ? size : 1); assert(p); return p;
}
void kaguya_runtime_free(void *p) {
    assert(p && allocations);
    for (unsigned i = 0; i < stack_count; i++) {
        if (stacks[i] == p) { stacks[i] = NULL; retired++; break; }
    }
    allocations--; freed++; free(p);
}
struct PerCpu *kaguya_cpu_state(void) { return &cpu; }
uint64_t kaguya_online_cpus(void) { return 1; }
uint64_t kaguya_kernel_root(void) { return 0x1000; }
void kaguya_kick_cpu(uint64_t index) { (void)index; abort(); }
uint64_t jihoo_read_msr(uint32_t msr) {
    assert(msr == 0xc0000102 || msr == 0xc0000100);
    return msr == 0xc0000100 ? fs_base : gs_base;
}
void kaguya_prepare_switch(uint64_t index, uint64_t stack, uint64_t user_stack, uint64_t gs, uint64_t fs, uint64_t root) {
    assert(!enabled && index == 0 && !user_stack);
    assert(root == 0x1000 || (frames && root && !(root & 4095)));
    if (!stack) assert(!gs && !fs);
    if (stack) cpu.kernel_stack = stack;
    cpu.user_stack = user_stack;
    fs_base = fs;
    gs_base = gs;
}
void jihoo_kernel_task_return(void) { jihoo_task_exit(0); }
uint64_t kaguya_kernel_return_address(void) { return jihoo_kernel_return_address(); }
static void simulated_user(uint64_t role);
uint64_t kaguya_user_trampoline_address(void) { return (uintptr_t)simulated_user; }
uint64_t kaguya_alloc_frame(void) {
    void *p = aligned_alloc(4096, 4096);
    assert(p); frames++;
    memset(p, 0, 4096);
    return (uintptr_t)p;
}
void kaguya_free_frame(uint64_t frame) { assert(frames && frame); frames--; free((void *)(uintptr_t)frame); }
int64_t kaguya_console_read(void *out, uint64_t bytes) { (void)out; (void)bytes; abort(); }
int64_t kaguya_console_write(const void *in, uint64_t bytes) { (void)in; (void)bytes; abort(); }
static uint64_t add(void (*entry)(void)) {
    void *stack = kaguya_runtime_alloc(65536, 16);
    unsigned i = 0;
    while (i < stack_count && stacks[i]) i++;
    assert(i < 8);
    if (i == stack_count) stack_count++;
    stacks[i] = stack;
    uint64_t id = jihoo_task_add((uintptr_t)entry, (uintptr_t)stack, 65536);
    assert(id != UINT64_MAX); return id;
}
static void cooperative(void) {
    assert(jihoo_task_current() == child);
    assert(!fs_base && !gs_base);
    fs_base = 0x1234;
    gs_base = 0x5678;
    for (unsigned i = 0; i < 30; i++) { steps++; jihoo_task_schedule(); }
    assert(fs_base == 0x1234 && gs_base == 0x5678);
    jihoo_task_exit(17);
}
static void waiting(void) {
    assert(jihoo_task_current() == waiter);
    assert(!fs_base && !gs_base);
    fs_base = 0x9abc;
    gs_base = 0xdef0;
    assert(jihoo_task_wait(child) == 17);
    assert(fs_base == 0x9abc && gs_base == 0xdef0);
    assert(jihoo_task_wait(UINT64_MAX) == UINT64_MAX);
    assert(jihoo_task_wait(waiter) == UINT64_MAX);
    steps++;
}
static void sleeping(void) {
    jihoo_task_sleep(21);
    steps++;
}
static void waking(void) {
    assert(jihoo_task_status(sleeper) == 3);
    kaguya_scheduler_clock_tick(); kaguya_scheduler_clock_tick();
    jihoo_task_schedule();
    assert(jihoo_task_status(sleeper) == 3);
    kaguya_scheduler_clock_tick(); jihoo_task_schedule();
    jihoo_task_exit(23);
}
static void event_waiter(void) {
    uint64_t seen = kaguya_event_generation(0x1234);
    kaguya_wake_event(0x1234);
    kaguya_wait_event(0x1234, 0, seen); // wake before sleep must not block
    seen = kaguya_event_generation(0x1234);
    kaguya_wait_event(0x1234, 0, seen);
    assert(jihoo_task_status(waker) == 2);
    kaguya_forget_event(0x1234);
    steps++;
}
static void event_waker(void) {
    assert(jihoo_task_status(waiter) == 4);
    kaguya_wake_event(0x1234);
}
static void preempted(void) {
    uint64_t id = jihoo_task_current();
    uint32_t mxcsr;
    uint16_t control;
    __asm__ volatile("stmxcsr %0; fnstcw %1" : "=m"(mxcsr), "=m"(control));
    assert(mxcsr == 0x1f80 && control == 0x037f);
    assert(!fs_base && !gs_base);
    fs_base = 0x1000 + id;
    gs_base = 0x2000 + id;
    unsigned rounding = id == child ? 1 : 2;
    uint32_t expected_mxcsr = mxcsr | (rounding << 13);
    uint16_t expected_control = control | (rounding << 10);
    __asm__ volatile("ldmxcsr %0; fldcw %1" :: "m"(expected_mxcsr), "m"(expected_control));
    for (unsigned i = 0; i < 30; i++) {
        steps++;
        for (unsigned tick = 0; tick < 5; tick++) kaguya_scheduler_interrupt(true);
        __asm__ volatile("stmxcsr %0; fnstcw %1" : "=m"(mxcsr), "=m"(control));
        assert(mxcsr == expected_mxcsr && control == expected_control);
        assert(fs_base == 0x1000 + id && gs_base == 0x2000 + id);
        assert(jihoo_task_current() == id);
    }
}
static void drain(uint64_t first, uint64_t second) {
    for (unsigned tries = 0; tries < 1000 && (jihoo_task_status(first) != 2 || jihoo_task_status(second) != 2); tries++)
        jihoo_task_schedule();
    assert(jihoo_task_status(first) == 2 && jihoo_task_status(second) == 2);
    jihoo_task_schedule(); // consume final retirement
    assert(cpu.current_task == UINT64_MAX && !enabled);
    assert(jihoo_task_current() == UINT64_MAX && !fs_base && !gs_base);
}
static uint64_t backlog[132], spawned[2];
static bool cancelled;
// Use the kernel's real task frames and address spaces with a host continuation
// in place of IRET. The shell waits for pipeline children in launch order.
static void simulated_user(uint64_t role) {
    assert(!jihoo_task_interrupted());
    assert(jihoo_task_foreground() == (role == 0 || role == 1 || role == 3));
    if (role == 1) {
        jihoo_task_interrupt();
        cancelled = true;
    }
    while (!cancelled) jihoo_task_schedule();
    assert(jihoo_task_interrupted() == (role <= 1));
    jihoo_task_exit(role <= 1 ? 130 : 0);
}
static void pipeline(void) {
    uint64_t first = jihoo_task_user((uintptr_t)kernel, 0, true);
    uint64_t second = jihoo_task_user((uintptr_t)kernel, 1, true);
    uint64_t native = jihoo_task_user((uintptr_t)kernel, 2, false);
    assert(jihoo_task_wait(first) == 130 && jihoo_task_wait(second) == 130);
    assert(jihoo_task_wait(native) == 0);
    uint64_t next = jihoo_task_user((uintptr_t)kernel, 3, true);
    assert(jihoo_task_wait(next) == 0);
}
static void test_interrupt(void) {
    uint64_t caller = add(pipeline);
    uint64_t other = jihoo_task_user((uintptr_t)kernel, 4, true);
    drain(caller, other);
    assert(cancelled && !frames && !jihoo_task_foreground() && !jihoo_task_interrupted());
}
static void brief(void) {
    assert(!fs_base && !gs_base && !jihoo_task_interrupted());
    jihoo_task_exit(0x10000 + jihoo_task_current());
}
static void delayed_child(void) {
    kaguya_wait_event(0x10000, 0, kaguya_event_generation(0x10000));
    kaguya_forget_event(0x10000);
    jihoo_task_exit(73);
}
static void first_waiter(void) {
    assert(jihoo_task_wait(child) == 73);
    for (unsigned i = 0; i < 132; i++) assert(jihoo_task_wait(backlog[i]) == 0x10000 + backlog[i]);
    // Age the result out of history before the other waiter can resume.
    spawned[0] = add(brief);
    spawned[1] = add(brief);
}
static void second_waiter(void) {
    assert(jihoo_task_wait(child) == 73);
    assert(spawned[1] != 0);
}
static void test_retirement(void) {
    child = add(delayed_child);
    waiter = add(first_waiter);
    waker = add(second_waiter);
    jihoo_task_schedule();
    assert(jihoo_task_status(child) == 4 && jihoo_task_status(waiter) == 4 && jihoo_task_status(waker) == 4);
    for (unsigned i = 0; i < 132; i++) {
        backlog[i] = add(brief);
        drain(backlog[i], backlog[i]);
    }
    kaguya_wake_event(0x10000);
    drain(waiter, waker);
    drain(spawned[0], spawned[1]);
    uint64_t previous = spawned[1], stable = 0;
    for (unsigned i = 0; i < 1024; i++) {
        uint64_t id = add(brief);
        assert(id > previous);
        drain(id, id);
        assert(jihoo_task_wait(id) == 0x10000 + id);
        assert(jihoo_task_wait(id) == 0x10000 + id);
        if (i >= 128) assert(jihoo_task_code(id - 127) == 0x10000 + id - 127);
        if (i == 256) stable = allocations;
        if (i > 256) assert(allocations == stable);
        previous = id;
    }
    assert(jihoo_task_wait(child) == UINT64_MAX);
    assert(jihoo_task_wait(spawned[0]) == 0x10000 + spawned[0]); // never waited
}
int main(void) {
    alarm(20);
    assert(jihoo_task_current() == UINT64_MAX);
    jihoo_task_init();
    assert(jihoo_task_add((uintptr_t)cooperative, 1, 512) == UINT64_MAX);
    child = add(cooperative); waiter = add(waiting);
    drain(child, waiter);
    assert(steps == 31 && jihoo_task_code(child) == 17);
    sleeper = add(sleeping); waker = add(waking);
    drain(sleeper, waker);
    assert(steps == 32 && jihoo_task_code(waker) == 23);
    waiter = add(event_waiter); waker = add(event_waker);
    drain(waiter, waker);
    assert(steps == 33);
    child = add(preempted); waiter = add(preempted);
    drain(child, waiter);
    assert(steps == 93 && freed >= 8 && retired == 8);
    test_interrupt();
    test_retirement();
    puts("jihoo scheduler: stack, TLS and x87/SSE switches, waits, sleep, Ctrl-C groups, timer quanta and retirement passed");
}
