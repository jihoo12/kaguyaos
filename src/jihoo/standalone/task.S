.text
.globl kaguya_context_switch
kaguya_context_switch:
    movq 40(%rsp), %r10
    movq 48(%rsp), %r11
    movq 56(%rsp), %rax
    pushq %r15
    pushq %r14
    pushq %r13
    pushq %r12
    pushq %rbx
    pushq %rbp
    pushq %rdi
    pushq %rsi
    # Save x87 and SSE below the integer frame before releasing this task.
    movq %rsp, %rsi
    subq $520, %rsp
    andq $-16, %rsp
    movq %rsi, 512(%rsp)
    fxsave64 (%rsp)
    movq %rsp, (%rcx)
    movq %rdx, %rsp
    testq %rax, %rax
    jz 9f
    movb $0, (%rax)
9:
    testq %r9, %r9
    jz 1f
    xchgq %r9, (%r8)
1:
    testq %r11, %r11
    jz 3f
    movq $64, %rcx
2:
    xorq %rax, %rax
    lock cmpxchgq %r11, (%r10)
    jz 3f
    addq $8, %r10
    decq %rcx
    jnz 2b
3:
    fxrstor64 (%rsp)
    movq 512(%rsp), %rsp
    popq %rsi
    popq %rdi
    popq %rbp
    popq %rbx
    popq %r12
    popq %r13
    popq %r14
    popq %r15
    ret

.globl jihoo_user_trampoline_address
jihoo_user_trampoline_address:
    leaq jihoo_user_trampoline(%rip), %rax
    ret
jihoo_user_trampoline:
    # Only rdi and rsi may carry startup data. In particular, Linux uses
    # rdx for the dynamic linker's finalizer, absent in a static image.
    xorl %eax, %eax
    xorl %ecx, %ecx
    xorl %edx, %edx
    xorl %r8d, %r8d
    xorl %r9d, %r9d
    xorl %r10d, %r10d
    xorl %r11d, %r11d
    swapgs
    iretq

.globl jihoo_kernel_return_address
jihoo_kernel_return_address:
    leaq jihoo_kernel_return(%rip), %rax
    ret
jihoo_kernel_return:
    subq $32, %rsp
    call jihoo_kernel_task_return
    ud2
